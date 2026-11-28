"""Visor 3D de modelos IFC para Tracer basado en IfcOpenShell + PyVistaQt."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as ue
import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from pyvistaqt import QtInteractor

from tracer.visor.desafio3d import mallas_desafio

# Degradado claro del fondo del visor (encargo).
FONDO_SUPERIOR = "#F4F6F9"
FONDO_INFERIOR = "#DCE3EB"

# Colores semánticos de resaltado (encargo).
COLORES_RESALTADO: dict[str, str] = {
    "seleccion": "#E8A33D",  # ámbar
    "ia": "#5B21B6",         # violeta
    "obra": "#0369A1",       # cian
}

# Colores semánticos de la nube de puntos del escaneo (D-13).
COLOR_ESCANEO_OK = "#1E6B3A"        # verde: dentro de tolerancia
COLOR_ESCANEO_FUERA = "#B42318"     # rojo: fuera de tolerancia
COLOR_ESCANEO_SIN_DATO = "#64748B"  # gris: sin distancia asociada

NOMBRE_ACTOR_ESCANEO = "__escaneo__"
NOMBRE_LEYENDA_ESCANEO = "__leyenda_escaneo__"

# Colores base (hex, opacidad) por clase IFC — lectura constructiva Gris / Rojo / Blanco.
ESTILO_CLASE: dict[str, tuple[str, float]] = {
    "IfcWall": ("#C46D52", 1.0),              # Rojo ladrillo (obra gruesa / albañilería)
    "IfcWallStandardCase": ("#C46D52", 1.0),
    "IfcSlab": ("#BDC6D0", 1.0),              # Gris claro (losa de concreto)
    "IfcWindow": ("#59AEE6", 0.50),           # Vidrio arquitectónico (acabados)
    "IfcDoor": ("#9B6740", 1.0),              # Carpintería madera (acabados)
    "IfcCovering": ("#F3EFE7", 1.0),          # Blanco cálido (acabados / pisos / enchapes)
    "IfcColumn": ("#8D99A6", 1.0),            # Gris concreto (estructura)
    "IfcBeam": ("#96A2AF", 1.0),              # Gris concreto (estructura)
    "IfcFooting": ("#7F8C99", 1.0),
    "IfcStair": ("#A8B3BE", 1.0),
    "IfcRailing": ("#64748B", 1.0),
    "IfcBuildingElementProxy": ("#94A3B8", 1.0),
}
ESTILO_POR_DEFECTO: tuple[str, float] = ("#CBD5E1", 1.0)

# Fases constructivas (arquitectura: Gris = estructura, Rojo = albañilería, Blanco = acabados).
FASES_CONSTRUCTIVAS: tuple[str, ...] = ("completo", "gris", "rojo", "blanco")
CLASES_FASE_GRIS: frozenset[str] = frozenset(
    {"IfcColumn", "IfcBeam", "IfcSlab", "IfcFooting", "IfcStair"}
)
CLASES_FASE_ROJO: frozenset[str] = frozenset({"IfcWall", "IfcWallStandardCase"})
CLASES_FASE_BLANCO: frozenset[str] = frozenset({"IfcCovering", "IfcWindow", "IfcDoor", "IfcRailing"})
COLOR_MURO_ACABADO_BLANCO = "#F8F7F4"
COLOR_PORCELANATO_BLANCO = "#FFFFFF"
AMBIENTE_BLANCO = 0.50
ETIQUETA_FASE: dict[str, str] = {
    "completo": "Fases: Completo (Gris · Rojo · Blanco)",
    "gris": "Fase: GRIS · Estructura (concreto)",
    "rojo": "Fase: ROJO · Albañilería y muros",
    "blanco": "Fase: BLANCO · Acabados y enchapes",
}

CLASES_EXCLUIDAS = ("IfcOpeningElement", "IfcSpace")

AMBIENTE_BASE = 0.32
AMBIENTE_RESALTADO = 0.50


@dataclass(frozen=True)
class _MetaElemento:
    """Metadatos mínimos de un elemento IFC relevantes para el visor."""

    guid: str
    clase: str
    nombre: str
    ranura: str | None = None
    variante: str | None = None
    marcador: int | None = None
    material: str = ""


def _extraer_mallas_modelo(modelo: ifcopenshell.file) -> dict[str, pv.PolyData]:
    """Construye una malla pyvista.PolyData por GlobalId a partir de un modelo IFC abierto."""
    config = ifcopenshell.geom.settings()
    try:
        config.set("use-world-coords", True)
    except Exception:
        config.set(config.USE_WORLD_COORDS, True)
    # Integración: el muro aloja los vanos de ambas variantes de V-2; sin restar aberturas,
    # el muro se ve continuo y la ventana activa (más gruesa que el muro) sobresale en las dos caras.
    try:
        config.set("disable-opening-subtractions", True)
    except Exception:
        pass

    iterador = ifcopenshell.geom.iterator(config, modelo, exclude=list(CLASES_EXCLUIDAS))
    mallas: dict[str, pv.PolyData] = {}
    if not iterador.initialize():
        return mallas

    while True:
        forma = iterador.get()
        geometria = forma.geometry
        verts = np.asarray(geometria.verts, dtype=np.float64)
        faces = np.asarray(geometria.faces, dtype=np.int64)
        if verts.size > 0 and faces.size > 0:
            puntos = verts.reshape(-1, 3)
            triangulos = faces.reshape(-1, 3)
            caras_vtk = np.hstack(
                (np.full((triangulos.shape[0], 1), 3, dtype=np.int64), triangulos)
            ).ravel()
            malla = pv.PolyData(puntos, caras_vtk)
            guid = forma.guid
            if guid in mallas:
                mallas[guid] = mallas[guid].merge(malla)
            else:
                mallas[guid] = malla
        if not iterador.next():
            break

    return mallas


def _extraer_metadatos_modelo(modelo: ifcopenshell.file, guids: set[str]) -> dict[str, _MetaElemento]:
    """Lee clase, nombre y Pset Tracer_Variante de los elementos presentes en la escena."""
    metadatos: dict[str, _MetaElemento] = {}
    for guid in guids:
        elemento = modelo.by_guid(guid)
        if elemento is None:
            continue
        psets = ue.get_psets(elemento)
        var = psets.get("Tracer_Variante", {})
        metadatos[guid] = _MetaElemento(
            guid=guid,
            clase=elemento.is_a(),
            nombre=getattr(elemento, "Name", None) or "",
            ranura=var.get("Ranura"),
            variante=var.get("Variante"),
            marcador=var.get("Marcador"),
        )
    return metadatos


def cargar_mallas(ruta: str | Path) -> dict[str, pv.PolyData]:
    """Carga un archivo IFC y devuelve un diccionario GlobalId -> pyvista.PolyData sin abrir ventana."""
    modelo = ifcopenshell.open(str(ruta))
    return _extraer_mallas_modelo(modelo)


def _cargar_escena(ruta: str | Path) -> tuple[dict[str, pv.PolyData], dict[str, _MetaElemento]]:
    """Abre el IFC una sola vez y obtiene tanto las mallas como sus metadatos."""
    modelo = ifcopenshell.open(str(ruta))
    mallas = _extraer_mallas_modelo(modelo)
    metadatos = _extraer_metadatos_modelo(modelo, set(mallas.keys()))
    return mallas, metadatos


def _es_offscreen() -> bool:
    return (
        bool(pv.OFF_SCREEN)
        or os.environ.get("PYVISTA_OFF_SCREEN", "").strip().lower() in {"1", "true", "yes"}
        or os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen"
    )


def _rgb_u8(color_hex: str) -> np.ndarray:
    return np.asarray(pv.Color(color_hex).int_rgb, dtype=np.uint8)


def colorear_puntos_escaneo(
    n_puntos: int,
    distancias: np.ndarray | None,
    tolerancia: float,
) -> np.ndarray:
    """Asigna RGB uint8 (n×3) a cada punto: verde en tolerancia, rojo fuera, gris sin dato."""
    rgb_gris = _rgb_u8(COLOR_ESCANEO_SIN_DATO)
    colores = np.tile(rgb_gris, (n_puntos, 1))
    if n_puntos == 0 or distancias is None:
        return colores

    valores = np.asarray(distancias, dtype=np.float64).ravel()
    if valores.size != n_puntos:
        raise ValueError(
            f"La cantidad de distancias ({valores.size}) no coincide con los puntos ({n_puntos})."
        )

    tol = abs(float(tolerancia))
    validos = np.isfinite(valores)
    dentro = validos & (np.abs(valores) <= tol)
    fuera = validos & ~dentro

    colores[dentro] = _rgb_u8(COLOR_ESCANEO_OK)
    colores[fuera] = _rgb_u8(COLOR_ESCANEO_FUERA)
    return colores


def _texto_leyenda_escaneo(tolerancia: float) -> str:
    cm = abs(float(tolerancia)) * 100.0
    if abs(cm - round(cm)) < 1e-6:
        valor = str(int(round(cm)))
    else:
        valor = f"{cm:.2f}".rstrip("0").rstrip(".")
    return f"Escaneo · tolerancia ±{valor} cm"


def _metadatos_desde_mallas(
    mallas: dict[str, pv.PolyData],
    clases: dict[str, str] | None = None,
) -> dict[str, _MetaElemento]:
    """Construye metadatos mínimos para mallas directas (p. ej. mallas_desafio)."""
    metadatos: dict[str, _MetaElemento] = {}
    for guid, malla in mallas.items():
        clase = (clases or {}).get(guid, "")
        nombre = ""
        material = ""
        if not clase and "clase_ifc" in malla.field_data and len(malla.field_data["clase_ifc"]) > 0:
            clase = str(malla.field_data["clase_ifc"][0])
        if "nombre" in malla.field_data and len(malla.field_data["nombre"]) > 0:
            nombre = str(malla.field_data["nombre"][0])
        if "material" in malla.field_data and len(malla.field_data["material"]) > 0:
            material = str(malla.field_data["material"][0])
        metadatos[guid] = _MetaElemento(guid=guid, clase=clase, nombre=nombre or guid, material=material)
    return metadatos


class Visor3D(QWidget):
    """Widget Qt que renderiza un modelo IFC (o mallas directas) en 3D y permite resaltar por GlobalId."""

    elemento_clic = Signal(str)

    def __init__(
        self,
        ruta_ifc: str | Path | None = None,
        parent: QWidget | None = None,
        *,
        mallas: dict[str, pv.PolyData] | None = None,
        clases: dict[str, str] | None = None,
    ):
        super().__init__(parent)
        self.ruta_ifc = Path(ruta_ifc) if ruta_ifc is not None else None
        offscreen = _es_offscreen()
        if offscreen:
            pv.OFF_SCREEN = True

        if mallas is not None:
            self._mallas = dict(mallas)
            self._metadatos = _metadatos_desde_mallas(self._mallas, clases)
        elif self.ruta_ifc is not None:
            self._mallas, self._metadatos = _cargar_escena(self.ruta_ifc)
        else:
            self._mallas, self._metadatos = {}, {}
        self._actores: dict[str, object] = {}
        self._actor_a_guid: dict[int, str] = {}
        self._estilo_base: dict[str, tuple[str, float]] = {}
        self._resaltados: dict[str, str] = {}
        self._visibles: dict[str, bool] = {}
        self._estado_ranuras: dict[str, str] = {}
        self._fase_actual: str = "completo"
        self._nivel_corte: int | None = None
        self._actor_base_suelo: object | None = None
        self._actor_etiqueta_fase: object | None = None
        self._actor_escaneo: object | None = None
        self._actor_leyenda_escaneo: object | None = None
        self._nube_escaneo: pv.PolyData | None = None
        self._leyenda_escaneo_texto: str = ""
        self._cerrado = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._plotter = QtInteractor(self, off_screen=offscreen, auto_update=False)
        self._plotter.interactor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._plotter.interactor.installEventFilter(self)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self._plotter.interactor)
        self._plotter.set_background(FONDO_INFERIOR, top=FONDO_SUPERIOR)

        self._construir_escena()
        self._configurar_navegacion()
        self._configurar_picking()
        self._ajustar_vista_inicial()

    @classmethod
    def desde_mallas(
        cls,
        mallas: dict[str, pv.PolyData],
        parent: QWidget | None = None,
        *,
        clases: dict[str, str] | None = None,
    ) -> "Visor3D":
        """Crea un Visor3D directamente desde un diccionario guid -> PolyData (sin archivo IFC)."""
        return cls(ruta_ifc=None, parent=parent, mallas=mallas, clases=clases)

    def actualizar_mallas(
        self,
        mallas: dict[str, pv.PolyData],
        *,
        clases: dict[str, str] | None = None,
        reencuadrar: bool = False,
    ) -> None:
        """Reemplaza las mallas mostradas (útil al cambiar V01↔V02 en el Desafío 3)."""
        estaba_vacio = not self._mallas
        resaltados_previos = dict(self._resaltados)
        for actor in list(self._actores.values()):
            try:
                self._plotter.remove_actor(actor, render=False)
            except Exception:
                pass
        self._actores.clear()
        self._actor_a_guid.clear()
        self._estilo_base.clear()
        self._resaltados.clear()
        self._visibles.clear()

        self._mallas = dict(mallas)
        self._metadatos = _metadatos_desde_mallas(self._mallas, clases)
        self._construir_escena()

        por_modo: dict[str, list[str]] = {}
        for guid, modo in resaltados_previos.items():
            if guid in self._actores:
                por_modo.setdefault(modo, []).append(guid)
        for modo, guids in por_modo.items():
            self.resaltar(guids, modo)

        if estaba_vacio or reencuadrar:
            self._ajustar_vista_inicial()
        else:
            self._renderizar()

    def _estilo_elemento(self, meta: _MetaElemento | None) -> tuple[str, float]:
        clase = meta.clase if meta is not None else ""
        color, opacidad = ESTILO_CLASE.get(clase, ESTILO_POR_DEFECTO)
        if meta is not None and clase == "IfcCovering" and "porcelanato" in meta.material.lower():
            return COLOR_PORCELANATO_BLANCO, opacidad
        return color, opacidad

    def _construir_escena(self) -> None:
        if self._actor_base_suelo is not None:
            try:
                self._plotter.remove_actor(self._actor_base_suelo, render=False)
            except Exception:
                pass
            self._actor_base_suelo = None

        # Base sutil del terreno (z = -0.08..0) para asentar visualmente el volumen en 3D.
        if self._mallas:
            xs, ys, zs = [], [], []
            for m in self._mallas.values():
                b = m.bounds
                xs.extend((b[0], b[1]))
                ys.extend((b[2], b[3]))
                zs.append(b[4])
            if xs and ys and zs:
                margen = 2.0
                z0 = min(zs)
                suelo = pv.Box(
                    bounds=(min(xs) - margen, max(xs) + margen, min(ys) - margen, max(ys) + margen, z0 - 0.08, z0 - 0.005)
                )
                actor_suelo = self._plotter.add_mesh(
                    suelo,
                    name="__suelo_base__",
                    color="#E3E9F0",
                    opacity=0.85,
                    smooth_shading=False,
                    ambient=0.45,
                    diffuse=0.55,
                    specular=0.05,
                    reset_camera=False,
                    pickable=False,
                )
                if hasattr(actor_suelo, "SetPickable"):
                    actor_suelo.SetPickable(False)
                self._actor_base_suelo = actor_suelo

        for guid, malla in self._mallas.items():
            meta = self._metadatos.get(guid)
            color, opacidad = self._estilo_elemento(meta)
            actor = self._plotter.add_mesh(
                malla,
                name=guid,
                color=color,
                opacity=opacidad,
                smooth_shading=False,
                ambient=AMBIENTE_BASE,
                diffuse=0.72,
                specular=0.16,
                reset_camera=False,
            )
            self._actores[guid] = actor
            self._actor_a_guid[id(actor)] = guid
            self._estilo_base[guid] = (color, opacidad)
            self._visibles[guid] = True

        if self._fase_actual != "completo" or self._nivel_corte is not None:
            self._aplicar_fase_escena()

    def _configurar_navegacion(self) -> None:
        """Navegación arquitectónica con Z vertical fijo y desplazamiento libre (interior/exterior).

        - Arrastrar izq.: girar manteniendo siempre Z arriba (sin inclinación lateral).
        - Arrastrar der., rueda central o Shift+izq.: desplazar libremente (pan).
        - Rueda del ratón / WASD / flechas / Q-E: avanzar y volar libremente dentro o fuera del edificio.
        - Tecla R: volver a la vista general isométrica.
        """
        try:
            self._plotter.enable_terrain_style(mouse_wheel_zooms=False, shift_pans=True)
            style = self._plotter.iren.style if self._plotter.iren is not None else None
            if style is not None and hasattr(style, "add_observer"):
                def _der_presionar(_obj, _ev):
                    if hasattr(style, "EndDolly"):
                        style.EndDolly()
                    if hasattr(style, "StartPan"):
                        style.StartPan()

                def _der_soltar(_obj, _ev):
                    if hasattr(style, "EndPan"):
                        style.EndPan()

                style.add_observer("RightButtonPressEvent", _der_presionar)
                style.add_observer("RightButtonReleaseEvent", _der_soltar)
        except Exception:
            pass

        try:
            self._plotter.add_text(
                "Izq.: girar · Der.: mover · Rueda: zoom/entrar · WASD/QE: volar · P: corte piso · I: interior · F: fases · R: centrar",
                position="lower_right",
                font_size=8,
                color="#4A5A70",
                name="__ayuda_navegacion__",
            )
        except Exception:
            pass

    @property
    def fase_actual(self) -> str:
        """Fase constructiva activa: 'completo', 'gris', 'rojo' o 'blanco'."""
        return self._fase_actual

    @property
    def nivel_corte(self) -> int | None:
        """Nivel activo del corte en planta (1..N), o None si se ven todos los pisos."""
        return self._nivel_corte

    def _total_niveles(self) -> int:
        if not self._mallas:
            return 1
        principales = [m.bounds[5] for g, m in self._mallas.items() if not g.startswith("__")]
        z_max = max(principales) if principales else max(m.bounds[5] for m in self._mallas.values())
        return max(1, int(round(z_max / 3.0)))

    def _visibilidad_por_fase(self, guid: str) -> bool:
        meta = self._metadatos.get(guid)
        if meta is not None and meta.ranura is not None and meta.ranura in self._estado_ranuras:
            if meta.variante != self._estado_ranuras[meta.ranura]:
                return False
        if self._nivel_corte is not None:
            malla = self._mallas.get(guid)
            z_limite = self._nivel_corte * 3.0 - 0.45
            if malla is not None and malla.bounds[4] >= z_limite:
                return False
        clase = meta.clase if meta is not None else ""
        if self._fase_actual == "gris":
            return clase in CLASES_FASE_GRIS
        if self._fase_actual == "rojo":
            return clase in CLASES_FASE_GRIS or clase in CLASES_FASE_ROJO
        return True

    def _aplicar_fase_escena(self) -> None:
        for guid, actor in self._actores.items():
            visible = self._visibilidad_por_fase(guid)
            actor.SetVisibility(visible)
            self._visibles[guid] = visible
            if guid in self._resaltados:
                continue
            meta = self._metadatos.get(guid)
            clase = meta.clase if meta is not None else ""
            color_base, opacidad = self._estilo_base[guid]
            if self._fase_actual == "blanco" and clase in CLASES_FASE_ROJO:
                self._aplicar_estilo_actor(guid, COLOR_MURO_ACABADO_BLANCO, opacidad, AMBIENTE_BLANCO)
            elif self._fase_actual == "blanco" and clase == "IfcCovering":
                self._aplicar_estilo_actor(guid, color_base, opacidad, AMBIENTE_BLANCO)
            else:
                self._aplicar_estilo_actor(guid, color_base, opacidad, AMBIENTE_BASE)

        partes_estado: list[str] = []
        if self._fase_actual != "completo":
            partes_estado.append(ETIQUETA_FASE[self._fase_actual])
        if self._nivel_corte is not None:
            partes_estado.append(f"Corte interior: Nivel {self._nivel_corte} (P para cambiar)")
        texto_estado = "  |  ".join(partes_estado)

        try:
            if self._actor_etiqueta_fase is not None:
                self._plotter.remove_actor(self._actor_etiqueta_fase, render=False)
                self._actor_etiqueta_fase = None
            if texto_estado:
                self._actor_etiqueta_fase = self._plotter.add_text(
                    texto_estado,
                    position="upper_left",
                    font_size=9,
                    color="#13233A",
                    name="__etiqueta_fase__",
                )
        except Exception:
            self._actor_etiqueta_fase = None

    def mostrar_fase(self, fase: str) -> None:
        """Cambia la lectura constructiva: 'completo', 'gris' (estructura), 'rojo' (albañilería) o 'blanco' (acabados)."""
        if fase not in FASES_CONSTRUCTIVAS:
            raise ValueError(f"Fase no válida: {fase!r}. Usa una de: {', '.join(FASES_CONSTRUCTIVAS)}.")
        self._fase_actual = fase
        self._aplicar_fase_escena()
        self._renderizar()

    def alternar_fase(self) -> str:
        """Cicla completo → gris → rojo → blanco → completo y devuelve la nueva fase."""
        idx = (FASES_CONSTRUCTIVAS.index(self._fase_actual) + 1) % len(FASES_CONSTRUCTIVAS)
        self.mostrar_fase(FASES_CONSTRUCTIVAS[idx])
        return self._fase_actual

    def cortar_nivel(self, nivel: int | None) -> None:
        """Aplica un corte horizontal por piso para ver interiores sin techo/niveles superiores."""
        if nivel is not None and nivel < 1:
            raise ValueError("El nivel de corte debe ser >= 1 o None.")
        self._nivel_corte = nivel
        self._aplicar_fase_escena()
        self._renderizar()

    def alternar_corte_nivel(self) -> int | None:
        """Cicla Todos → Nivel 1 → Nivel 2 → ... → Todos para inspeccionar interiores."""
        total = self._total_niveles()
        if self._nivel_corte is None:
            siguiente: int | None = 1
        elif self._nivel_corte < total:
            siguiente = self._nivel_corte + 1
        else:
            siguiente = None
        self.cortar_nivel(siguiente)
        return siguiente

    def entrar_interior(self, nivel: int | None = None) -> None:
        """Sitúa la cámara a altura de ojos dentro del pasadizo central con foco corto para girar cómodo."""
        if self._cerrado or not self._mallas:
            return
        try:
            xs, ys, zs = [], [], []
            for m in self._mallas.values():
                b = m.bounds
                xs.extend((b[0], b[1]))
                ys.extend((b[2], b[3]))
                zs.append(b[4])
            cx = (min(xs) + max(xs)) / 2.0
            ymin = min(ys)
            n = nivel if nivel is not None else (self._nivel_corte or 1)
            z_ojo = min(zs) + (n - 1) * 3.0 + 1.60
            camara = self._plotter.camera
            camara.position = (cx, ymin + 0.9, z_ojo)
            camara.focal_point = (cx, ymin + 4.4, z_ojo - 0.1)
            camara.up = (0.0, 0.0, 1.0)
            self._ajustar_clipping()
        except Exception:
            return
        self._renderizar()

    def _ajustar_clipping(self) -> None:
        """Mantiene un plano cercano corto (0.05 m) para que los muros interiores no se recorten al acercarse."""
        try:
            self._plotter.reset_camera_clipping_range()
            camara = self._plotter.camera
            cerca, lejos = camara.clipping_range
            camara.clipping_range = (min(cerca, 0.05), max(lejos, 160.0))
        except Exception:
            pass

    def _paso_vuelo(self) -> float:
        """Paso fino de desplazamiento (en metros) cómodo tanto en exteriores como dentro de cuartos."""
        if not self._mallas:
            return 0.65
        try:
            camara = self._plotter.camera
            dist = float(np.linalg.norm(np.array(camara.focal_point) - np.array(camara.position)))
            if np.isfinite(dist) and dist > 0:
                return float(np.clip(dist * 0.08, 0.45, 1.5))
        except Exception:
            pass
        return 0.65

    def _punto_bajo_cursor(self, x_vtk: float, y_vtk: float) -> np.ndarray | None:
        """Devuelve el punto 3D de la escena bajo el puntero del ratón, o None si apunta al fondo."""
        try:
            from vtkmodules.vtkRenderingCore import vtkCellPicker

            picker = vtkCellPicker()
            picker.SetTolerance(0.005)
            if picker.Pick(float(x_vtk), float(y_vtk), 0.0, self._plotter.renderer):
                if picker.GetCellId() >= 0:
                    p = np.array(picker.GetPickPosition(), dtype=np.float64)
                    if np.all(np.isfinite(p)):
                        return p
        except Exception:
            pass
        return None

    def zoom_inteligente(
        self,
        pasos: float,
        punto_pantalla: tuple[float, float] | None = None,
    ) -> None:
        """Zoom proporcional controlado hacia el cursor (re-centra suavemente el eje de giro).

        Al acercarse (< 3 m) pasa automáticamente a avance fino hacia el interior.
        """
        if self._cerrado or not pasos:
            return
        try:
            camara = self._plotter.camera
            pos = np.array(camara.position, dtype=np.float64)
            foco = np.array(camara.focal_point, dtype=np.float64)

            # Al hacer zoom in sobre una zona del modelo, desplaza suavemente el foco hacia el punto bajo el cursor.
            if pasos > 0 and punto_pantalla is not None:
                objetivo = self._punto_bajo_cursor(punto_pantalla[0], punto_pantalla[1])
                if objetivo is not None:
                    mezcla = min(0.45, 0.28 * abs(pasos))
                    despl_foco = (objetivo - foco) * mezcla
                    foco = foco + despl_foco
                    pos = pos + despl_foco * 0.35

            vec = foco - pos
            dist = float(np.linalg.norm(vec))
            if dist <= 1e-9:
                vec = np.array([0.0, 1.0, 0.0])
                dist = 1.0
            frente = vec / dist

            if pasos > 0:
                if dist > 3.0:
                    nueva_dist = max(2.5, dist * (0.86 ** pasos))
                    camara.position = tuple((foco - frente * nueva_dist).tolist())
                    camara.focal_point = tuple(foco.tolist())
                else:
                    avance = 0.55 * pasos
                    camara.position = tuple((pos + frente * avance).tolist())
                    camara.focal_point = tuple((foco + frente * avance).tolist())
            else:
                nueva_dist = min(220.0, max(dist + 0.55, dist * ((1.0 / 0.86) ** (-pasos))))
                camara.position = tuple((foco - frente * nueva_dist).tolist())
                camara.focal_point = tuple(foco.tolist())

            camara.up = (0.0, 0.0, 1.0)
            self._ajustar_clipping()
        except Exception:
            return
        self._renderizar()

    def mover_camara(self, adelante: float = 0.0, derecha: float = 0.0, arriba: float = 0.0) -> None:
        """Desplaza cámara y punto focal juntos para recorrer libremente el exterior o interior."""
        if self._cerrado:
            return
        try:
            camara = self._plotter.camera
            pos = np.array(camara.position, dtype=np.float64)
            foco = np.array(camara.focal_point, dtype=np.float64)
            frente = foco - pos
            norma_f = float(np.linalg.norm(frente))
            frente = (frente / norma_f) if norma_f > 1e-9 else np.array([0.0, 1.0, 0.0])

            z_arriba = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            lado = np.cross(frente, z_arriba)
            norma_l = float(np.linalg.norm(lado))
            lado = (lado / norma_l) if norma_l > 1e-9 else np.array([1.0, 0.0, 0.0])

            delta = frente * float(adelante) + lado * float(derecha) + z_arriba * float(arriba)
            camara.position = tuple((pos + delta).tolist())
            camara.focal_point = tuple((foco + delta).tolist())
            camara.up = (0.0, 0.0, 1.0)
            self._ajustar_clipping()
        except Exception:
            return
        self._renderizar()

    def _procesar_tecla_navegacion(self, evento: QKeyEvent) -> bool:
        tecla = evento.key()
        paso = self._paso_vuelo()
        if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            paso *= 2.8
        if tecla in (Qt.Key.Key_W, Qt.Key.Key_Up):
            self.mover_camara(adelante=paso)
            return True
        if tecla in (Qt.Key.Key_S, Qt.Key.Key_Down):
            self.mover_camara(adelante=-paso)
            return True
        if tecla in (Qt.Key.Key_D, Qt.Key.Key_Right):
            self.mover_camara(derecha=paso)
            return True
        if tecla in (Qt.Key.Key_A, Qt.Key.Key_Left):
            self.mover_camara(derecha=-paso)
            return True
        if tecla in (Qt.Key.Key_E, Qt.Key.Key_PageUp):
            self.mover_camara(arriba=paso)
            return True
        if tecla in (Qt.Key.Key_Q, Qt.Key.Key_PageDown):
            self.mover_camara(arriba=-paso)
            return True
        if tecla == Qt.Key.Key_P:
            self.alternar_corte_nivel()
            return True
        if tecla == Qt.Key.Key_I:
            self.entrar_interior()
            return True
        if tecla == Qt.Key.Key_F:
            self.alternar_fase()
            return True
        if tecla == Qt.Key.Key_R:
            if self._nivel_corte is not None:
                self.cortar_nivel(None)
            self._ajustar_vista_inicial()
            return True
        return False

    def eventFilter(self, obj, evento) -> bool:
        if obj is self._plotter.interactor:
            tipo = evento.type()
            if tipo == QEvent.Type.MouseButtonPress:
                self._plotter.interactor.setFocus()
            elif tipo == QEvent.Type.Wheel:
                delta_y = evento.angleDelta().y()
                if delta_y:
                    punto_pantalla = None
                    try:
                        p = evento.position()
                        dpr = float(self._plotter.interactor.devicePixelRatioF())
                        alto = float(self._plotter.interactor.height())
                        punto_pantalla = (float(p.x()) * dpr, (alto - float(p.y())) * dpr)
                    except Exception:
                        punto_pantalla = None
                    self.zoom_inteligente(delta_y / 120.0, punto_pantalla=punto_pantalla)
                    evento.accept()
                    return True
            elif tipo == QEvent.Type.KeyPress and self._procesar_tecla_navegacion(evento):
                evento.accept()
                return True
        return super().eventFilter(obj, evento)

    def keyPressEvent(self, evento: QKeyEvent) -> None:
        if self._procesar_tecla_navegacion(evento):
            evento.accept()
            return
        super().keyPressEvent(evento)

    def _configurar_picking(self) -> None:
        try:
            self._plotter.enable_mesh_picking(
                callback=self._al_seleccionar_actor,
                show=False,
                use_actor=True,
                left_clicking=True,
                show_message=False,
                picker="cell",
            )
        except Exception:
            # En entornos sin soporte completo de picking interactivo mantenemos el visor operativo.
            pass

    def _al_seleccionar_actor(self, actor: object | None) -> None:
        if actor is None:
            return
        guid = self._actor_a_guid.get(id(actor))
        if guid is None:
            nombre = getattr(actor, "name", None)
            if isinstance(nombre, str) and nombre in self._actores:
                guid = nombre
        if guid is not None and self._visibles.get(guid, True):
            self.elemento_clic.emit(guid)

    def _ajustar_vista_inicial(self) -> None:
        if not self._mallas:
            return
        try:
            self._plotter.view_isometric()
            self._plotter.camera.up = (0.0, 0.0, 1.0)
            self._plotter.reset_camera()
        except Exception:
            pass
        self._renderizar()

    def _renderizar(self) -> None:
        if self._cerrado:
            return
        try:
            self._plotter.render()
        except Exception:
            pass

    def _aplicar_estilo_actor(self, guid: str, color: str, opacidad: float, ambiente: float) -> None:
        actor = self._actores[guid]
        prop = actor.prop if hasattr(actor, "prop") else actor.GetProperty()
        rgb = pv.Color(color).float_rgb
        if hasattr(prop, "SetColor"):
            prop.SetColor(*rgb)
            prop.SetOpacity(opacidad)
            prop.SetAmbient(ambiente)
        else:
            prop.color = rgb
            prop.opacity = opacidad
            prop.ambient = ambiente

    def _restaurar_actor(self, guid: str) -> None:
        if guid not in self._actores:
            return
        color, opacidad = self._estilo_base[guid]
        meta = self._metadatos.get(guid)
        ambiente = AMBIENTE_BASE
        if self._fase_actual == "blanco" and meta is not None and meta.clase in CLASES_FASE_ROJO:
            color = COLOR_MURO_ACABADO_BLANCO
            ambiente = AMBIENTE_BLANCO
        elif self._fase_actual == "blanco" and meta is not None and meta.clase == "IfcCovering":
            ambiente = AMBIENTE_BLANCO
        self._aplicar_estilo_actor(guid, color, opacidad, ambiente)
        self._resaltados.pop(guid, None)

    def mostrar_estado(self, ranuras: dict[str, str]) -> None:
        """Oculta las variantes inactivas (Pset Tracer_Variante) y muestra las activas."""
        self._estado_ranuras.update(ranuras)
        for guid, actor in self._actores.items():
            meta = self._metadatos.get(guid)
            if meta is None or meta.ranura is None:
                continue
            if meta.ranura not in self._estado_ranuras:
                continue
            visible = meta.variante == self._estado_ranuras[meta.ranura]
            actor.SetVisibility(visible)
            self._visibles[guid] = visible
        self._renderizar()

    def resaltar(self, guids: list[str], modo: str = "seleccion") -> None:
        """Resalta los elementos indicados según el modo semántico.

        Modos soportados:
        - 'seleccion': ámbar (#E8A33D)
        - 'ia': violeta (#5B21B6)
        - 'obra': cian (#0369A1)
        - 'limpiar': restaura los guids indicados (o todos si la lista está vacía)
        """
        if modo == "limpiar":
            objetivos = list(guids) if guids else list(self._resaltados.keys())
            for guid in objetivos:
                self._restaurar_actor(guid)
            self._renderizar()
            return

        if modo not in COLORES_RESALTADO:
            modos_validos = ", ".join((*COLORES_RESALTADO.keys(), "limpiar"))
            raise ValueError(f"Modo de resaltado no válido: '{modo}'. Usa uno de: {modos_validos}.")

        # Limpia resaltados anteriores del mismo modo antes de aplicar los nuevos.
        previos_mismo_modo = [g for g, m in self._resaltados.items() if m == modo]
        for guid in previos_mismo_modo:
            self._restaurar_actor(guid)

        color_resaltado = COLORES_RESALTADO[modo]
        for guid in guids:
            if guid not in self._actores:
                continue
            _, opacidad_base = self._estilo_base[guid]
            self._aplicar_estilo_actor(
                guid,
                color_resaltado,
                max(opacidad_base, 0.85),
                AMBIENTE_RESALTADO,
            )
            self._resaltados[guid] = modo

        self._renderizar()

    def encuadrar(self, guid: str) -> None:
        """Centra la cámara en el elemento indicado y lo resalta como selección."""
        malla = self._mallas.get(guid)
        if malla is None:
            return

        self.resaltar([guid], "seleccion")

        xmin, xmax, ymin, ymax, zmin, zmax = malla.bounds
        centro = np.array(
            [(xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0],
            dtype=np.float64,
        )
        diagonal = float(np.linalg.norm([xmax - xmin, ymax - ymin, zmax - zmin]))
        distancia = max(diagonal * 2.5, 0.5)
        direccion = np.array([1.0, -1.0, 0.8], dtype=np.float64)
        direccion /= np.linalg.norm(direccion)
        posicion = centro + direccion * distancia

        try:
            camara = self._plotter.camera
            camara.focal_point = tuple(centro.tolist())
            camara.position = tuple(posicion.tolist())
            camara.up = (0.0, 0.0, 1.0)
            self._plotter.reset_camera_clipping_range()
        except Exception:
            pass
        self._renderizar()

    @property
    def escaneo_visible(self) -> bool:
        """Indica si hay una nube de escaneo actualmente mostrada sobre el modelo."""
        return self._actor_escaneo is not None

    def _limpiar_escaneo(self) -> None:
        if self._actor_escaneo is not None:
            try:
                self._plotter.remove_actor(self._actor_escaneo, render=False)
            except Exception:
                pass
            self._actor_escaneo = None
        if self._actor_leyenda_escaneo is not None:
            try:
                self._plotter.remove_actor(self._actor_leyenda_escaneo, render=False)
            except Exception:
                pass
            self._actor_leyenda_escaneo = None
        self._nube_escaneo = None
        self._leyenda_escaneo_texto = ""

    def mostrar_escaneo(
        self,
        puntos: pv.PolyData,
        distancias: np.ndarray | None = None,
        tolerancia: float = 0.03,
    ) -> None:
        """Dibuja la nube de escaneo alineada encima del modelo IFC y su leyenda de tolerancia.

        Colores por punto:
        - Verde (#1E6B3A): |distancia| <= tolerancia
        - Rojo (#B42318): |distancia| > tolerancia
        - Gris (#64748B): sin dato (distancias is None o valor no finito)
        """
        self._limpiar_escaneo()

        coords = np.asarray(puntos.points, dtype=np.float64)
        n_puntos = coords.shape[0]
        if n_puntos == 0:
            self._renderizar()
            return

        colores = colorear_puntos_escaneo(n_puntos, distancias, tolerancia)
        nube = pv.PolyData(coords.copy())
        nube.point_data["escaneo_rgb"] = colores

        actor = self._plotter.add_points(
            nube,
            name=NOMBRE_ACTOR_ESCANEO,
            scalars="escaneo_rgb",
            rgb=True,
            point_size=5.0,
            render_points_as_spheres=False,
            reset_camera=False,
            pickable=False,
        )
        if hasattr(actor, "SetPickable"):
            actor.SetPickable(False)

        self._nube_escaneo = nube
        self._actor_escaneo = actor
        self._leyenda_escaneo_texto = _texto_leyenda_escaneo(tolerancia)

        try:
            self._actor_leyenda_escaneo = self._plotter.add_text(
                self._leyenda_escaneo_texto,
                position="lower_left",
                font_size=9,
                color="#13233A",
                name=NOMBRE_LEYENDA_ESCANEO,
            )
        except Exception:
            self._actor_leyenda_escaneo = None

        self._renderizar()

    def ocultar_escaneo(self) -> None:
        """Elimina la nube de escaneo y su leyenda del visor."""
        self._limpiar_escaneo()
        self._renderizar()

    def closeEvent(self, evento) -> None:
        if not self._cerrado:
            self._cerrado = True
            try:
                self._plotter.close()
            except Exception:
                pass
        super().closeEvent(evento)


class _VentanaDemoVisor(QWidget):
    """Ventana auxiliar para prueba manual (`python -m tracer.visor.visor3d`)."""

    def __init__(self, ruta_ifc: Path):
        super().__init__()
        self.visor = Visor3D(ruta_ifc, self)
        self._estado = {"R1": "normal", "R2": "ceramico"}
        self.visor.mostrar_estado(self._estado)
        self.visor.elemento_clic.connect(self._al_clicar)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.visor)

        self.resize(1024, 680)
        self._actualizar_titulo()

    def _actualizar_titulo(self, extra: str = "") -> None:
        r1 = self._estado.get("R1", "?")
        r2 = self._estado.get("R2", "?")
        sufijo = f" · {extra}" if extra else ""
        self.setWindowTitle(
            f"Tracer · Visor 3D [R1={r1}, R2={r2}] (1: R1 normal | 2: R1 ancha | 0: limpiar){sufijo}"
        )

    def _al_clicar(self, guid: str) -> None:
        self.visor.resaltar([guid], "seleccion")
        meta = self.visor._metadatos.get(guid)
        nombre = meta.nombre if meta and meta.nombre else guid
        print(f"Clic en elemento: {nombre} ({guid})")
        self._actualizar_titulo(f"Seleccionado: {nombre}")

    def keyPressEvent(self, evento: QKeyEvent) -> None:
        tecla = evento.key()
        if tecla == Qt.Key.Key_1:
            self._estado["R1"] = "normal"
            self.visor.mostrar_estado(self._estado)
            self._actualizar_titulo()
        elif tecla == Qt.Key.Key_2:
            self._estado["R1"] = "ancha"
            self.visor.mostrar_estado(self._estado)
            self._actualizar_titulo()
        elif tecla == Qt.Key.Key_3:
            self._estado["R2"] = "vinilico"
            self.visor.mostrar_estado(self._estado)
            self._actualizar_titulo()
        elif tecla == Qt.Key.Key_4:
            self._estado["R2"] = "ceramico"
            self.visor.mostrar_estado(self._estado)
            self._actualizar_titulo()
        elif tecla in (Qt.Key.Key_0, Qt.Key.Key_Escape):
            self.visor.resaltar([], "limpiar")
            self.visor._ajustar_vista_inicial()
            self._actualizar_titulo()
        else:
            super().keyPressEvent(evento)


def main() -> int:
    ruta_defecto = Path(__file__).resolve().parents[2] / "data" / "vivienda_demo.ifc"
    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else ruta_defecto
    app = QApplication.instance() or QApplication(sys.argv)
    ventana = _VentanaDemoVisor(ruta)
    ventana.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
