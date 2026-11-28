"""Generación de mallas 3D (cajas) para el Desafío 3 sin archivo IFC.

Construye un diccionario ``{id_elemento: pyvista.PolyData}`` a partir de los
registros del JSON del Desafío 3 (``09_Datos_del_Proyecto.json``), usando el
mismo ``id`` como ``guid`` para que ``Visor3D.resaltar()`` pinte de cian los
elementos modificados (p. ej. columnas, losas, ventanas W01 y pisos P01).

Fiel a los planos oficiales (``02_Planos_Arquitectonicos.pdf`` y
``03_Planos_Estructurales.pdf``):
- Columnas en ejes A–D × 1–5 (80).
- Vigas eje a eje con cara superior en ``z`` y peralte ``altura − espesor`` (116).
- Losas 15 × 24 m con los huecos reales de escalera (X 5.8–8.0, Y 9–15) y
  ascensor (X 5.8–7.8, Y 17.2–19.2).
- Muros exteriores, ventanas W01, puertas D01 y pisos P01/P02 en los cuadrantes
  exactos de los departamentos D01–D04 (o en sus coordenadas explícitas si el
  JSON las trae).

No depende de ``tracer.core`` ni de ``tracer.desafio``; tampoco calcula montos
ni metrados.
"""
from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np
import pyvista as pv

CLASE_POR_FAMILIA: dict[str, str] = {
    "Columna": "IfcColumn",
    "Viga X": "IfcBeam",
    "Viga Y": "IfcBeam",
    "Viga": "IfcBeam",
    "Losa": "IfcSlab",
    "Muro exterior": "IfcWall",
    "Muro": "IfcWall",
    "Ventana": "IfcWindow",
    "Puerta": "IfcDoor",
    "Piso sala-comedor": "IfcCovering",
    "Piso dormitorio": "IfcCovering",
}

ALTURA_PISO_DEFECTO = 3.0
ESPESOR_MURO_DEFECTO = 0.15
ESPESOR_VENTANA_DEFECTO = 0.22
ESPESOR_PUERTA_DEFECTO = 0.19
ESPESOR_PISO_ACABADO = 0.05
ALFEIZAR_DEFECTO = 1.0

# Huecos oficiales de losa (03_Planos_Estructurales.pdf p. 4 y 09_Datos_del_Proyecto.json).
HUECOS_LOSA_DEFECTO: tuple[tuple[float, float, float, float], ...] = (
    (5.8, 8.0, 9.0, 15.0),     # Escalera (2.20 × 6.00 m = 13.2 m²)
    (5.8, 7.8, 17.2, 19.2),    # Ascensor (2.00 × 2.00 m = 4.0 m²)
)

# Fachada exterior por departamento (edificio 15 × 24 m, 4 dptos/nivel):
# D01/D03 en fachada oeste (x = 0.25), D02/D04 en fachada este (x = 14.75).
_FACHADA_DPTO: dict[str, tuple[float, float]] = {
    "D01": (0.25, 0.6),
    "D02": (14.75, 0.6),
    "D03": (0.25, 12.6),
    "D04": (14.75, 12.6),
}

# Cuadrantes arquitectónicos exactos (02_Planos_Arquitectonicos.pdf p. 4 y p. 6):
# D01 SW: X 0–5.8, Y 0–12 | D02 SE: X 9.2–15, Y 0–12
# D03 NW: X 0–5.8, Y 12–24 | D04 NE: X 9.2–15, Y 12–24
_PISOS_DPTO: dict[str, dict[str, tuple[float, float, float, float]]] = {
    "D01": {"Piso dormitorio": (0.40, 5.65, 0.40, 3.55), "Piso sala-comedor": (0.40, 5.65, 3.70, 7.55)},
    "D02": {"Piso dormitorio": (9.35, 14.60, 0.40, 3.55), "Piso sala-comedor": (9.35, 14.60, 3.70, 7.55)},
    "D03": {"Piso sala-comedor": (0.40, 5.65, 16.45, 20.30), "Piso dormitorio": (0.40, 5.65, 20.45, 23.60)},
    "D04": {"Piso sala-comedor": (9.35, 14.60, 16.45, 20.30), "Piso dormitorio": (9.35, 14.60, 20.45, 23.60)},
}


def _num(reg: Mapping[str, Any], *claves: str) -> float | None:
    for clave in claves:
        valor = reg.get(clave)
        if valor is not None and valor != "":
            try:
                f = float(valor)
            except (TypeError, ValueError):
                continue
            if math.isfinite(f):
                return f
    return None


def _ascii(texto: str) -> str:
    """VTK string arrays en field_data solo aceptan ASCII."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def _etiquetar_malla(malla: pv.PolyData, clase: str, nombre: str, material: str = "") -> pv.PolyData:
    malla.field_data["clase_ifc"] = np.array([_ascii(clase)])
    malla.field_data["nombre"] = np.array([_ascii(nombre)])
    if material:
        malla.field_data["material"] = np.array([_ascii(material)])
    return malla


def _caja(
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    zmin: float,
    zmax: float,
    clase: str,
    nombre: str,
    material: str = "",
) -> pv.PolyData | None:
    if xmax <= xmin or ymax <= ymin or zmax <= zmin:
        return None
    malla = pv.Box(bounds=(xmin, xmax, ymin, ymax, zmin, zmax))
    return _etiquetar_malla(malla, clase, nombre, material)


def _caja_segmento_xy(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    ancho: float,
    zmin: float,
    zmax: float,
    clase: str,
    nombre: str,
    material: str = "",
) -> pv.PolyData | None:
    """Caja horizontal de eje a eje entre (x1, y1) y (x2, y2), de ancho `ancho` y Z en [zmin, zmax]."""
    if ancho <= 0 or zmax <= zmin:
        return None
    dx, dy = x2 - x1, y2 - y1
    largo = math.hypot(dx, dy)
    if largo <= 1e-9:
        return None

    mitad = ancho / 2.0
    if abs(dy) <= 1e-9:
        return _caja(min(x1, x2), max(x1, x2), y1 - mitad, y1 + mitad, zmin, zmax, clase, nombre, material)
    if abs(dx) <= 1e-9:
        return _caja(x1 - mitad, x1 + mitad, min(y1, y2), max(y1, y2), zmin, zmax, clase, nombre, material)

    malla = pv.Box(bounds=(-largo / 2.0, largo / 2.0, -mitad, mitad, zmin, zmax))
    angulo = math.degrees(math.atan2(dy, dx))
    malla.rotate_z(angulo, inplace=True)
    malla.translate(((x1 + x2) / 2.0, (y1 + y2) / 2.0, 0.0), inplace=True)
    return _etiquetar_malla(malla, clase, nombre, material)


def _malla_columna(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    z2 = _num(reg, "z2_m", "z2")
    longitud = _num(reg, "longitud_m", "longitud")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")

    if x1 is None or y1 is None or z1 is None or longitud is None or ancho is None:
        return None
    if z2 is None:
        if altura is None:
            return None
        z2 = z1 + altura
    zmin, zmax = (z1, z2) if z1 <= z2 else (z2, z1)
    return _caja(
        x1 - longitud / 2.0,
        x1 + longitud / 2.0,
        y1 - ancho / 2.0,
        y1 + ancho / 2.0,
        zmin,
        zmax,
        "IfcColumn",
        nombre,
        str(reg.get("material") or ""),
    )


def _malla_viga(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or 0.0

    if None in (x1, y1, z1, x2, y2, ancho, altura):
        return None
    peralte = altura - espesor if altura > espesor else altura
    z_sup = max(z1, z2) if z2 is not None else z1
    return _caja_segmento_xy(
        x1, y1, x2, y2, ancho, z_sup - peralte, z_sup, "IfcBeam", nombre, str(reg.get("material") or "")
    )


def _malla_losa(
    reg: Mapping[str, Any],
    nombre: str,
    huecos: Sequence[tuple[float, float, float, float]] | None = None,
) -> pv.PolyData | None:
    z1 = _num(reg, "z1_m", "z1")
    ancho = _num(reg, "ancho_m", "ancho")
    longitud = _num(reg, "longitud_m", "longitud")
    espesor = _num(reg, "espesor_m", "espesor")
    if z1 is None:
        nivel = _num(reg, "nivel")
        if nivel is not None:
            z1 = nivel * ALTURA_PISO_DEFECTO
    if None in (z1, ancho, longitud, espesor) or ancho <= 0 or longitud <= 0 or espesor <= 0:
        return None
    x0 = _num(reg, "x1_m", "x1")
    y0 = _num(reg, "y1_m", "y1")
    x0 = 0.0 if x0 is None else x0
    y0 = 0.0 if y0 is None else y0
    x1_lim, y1_lim = x0 + ancho, y0 + longitud
    zmin, zmax = z1 - espesor, z1
    material = str(reg.get("material") or "")

    # Recorte exacto de huecos (escalera + ascensor) mediante partición rectilínea sin artefactos CSG.
    huecos_activos: list[tuple[float, float, float, float]] = []
    if huecos:
        for hx0, hx1, hy0, hy1 in huecos:
            cx0, cx1 = max(x0, hx0), min(x1_lim, hx1)
            cy0, cy1 = max(y0, hy0), min(y1_lim, hy1)
            if cx1 > cx0 + 1e-6 and cy1 > cy0 + 1e-6:
                huecos_activos.append((cx0, cx1, cy0, cy1))

    if not huecos_activos:
        return _caja(x0, x1_lim, y0, y1_lim, zmin, zmax, "IfcSlab", nombre, material)

    xs = sorted({x0, x1_lim, *(v for h in huecos_activos for v in (h[0], h[1]))})
    ys = sorted({y0, y1_lim, *(v for h in huecos_activos for v in (h[2], h[3]))})
    bloques: list[pv.PolyData] = []
    for i in range(len(xs) - 1):
        xa, xb = xs[i], xs[i + 1]
        if xb - xa <= 1e-6:
            continue
        mx = (xa + xb) / 2.0
        for j in range(len(ys) - 1):
            ya, yb = ys[j], ys[j + 1]
            if yb - ya <= 1e-6:
                continue
            my = (ya + yb) / 2.0
            if any(hx0 < mx < hx1 and hy0 < my < hy1 for hx0, hx1, hy0, hy1 in huecos_activos):
                continue
            bloques.append(pv.Box(bounds=(xa, xb, ya, yb, zmin, zmax)))

    if not bloques:
        return None
    malla = bloques[0] if len(bloques) == 1 else pv.merge(bloques)
    return _etiquetar_malla(malla, "IfcSlab", nombre, material)


def _muro_desde_coordenadas(
    reg: Mapping[str, Any], nombre: str
) -> tuple[pv.PolyData | None, dict[str, float] | None]:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    longitud = _num(reg, "longitud_m", "longitud")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_MURO_DEFECTO

    if x1 is None or y1 is None:
        return None, None
    if z1 is None:
        nivel = _num(reg, "nivel")
        z1 = (nivel - 1.0) * ALTURA_PISO_DEFECTO if nivel is not None else 0.0
    if z2 is None or z2 <= z1:
        if altura is None:
            return None, None
        z2 = z1 + altura
    if x2 is None or y2 is None:
        if longitud is None:
            return None, None
        x2, y2 = x1 + longitud, y1

    malla = _caja_segmento_xy(
        x1, y1, x2, y2, espesor, z1, z2, "IfcWall", nombre, str(reg.get("material") or "")
    )
    if malla is None:
        return None, None
    info = {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "z1": z1, "z2": z2, "espesor": espesor}
    return malla, info


def _muro_esquematico(
    reg: Mapping[str, Any], nombre: str, indice_en_dpto: int
) -> tuple[pv.PolyData | None, dict[str, float] | None]:
    dpto = reg.get("departamento")
    nivel = _num(reg, "nivel")
    longitud = _num(reg, "longitud_m", "longitud")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_MURO_DEFECTO
    if dpto not in _FACHADA_DPTO or nivel is None or nivel < 1 or longitud is None or altura is None:
        return None, None

    x_fachada, y_base = _FACHADA_DPTO[str(dpto)]
    y1 = y_base + indice_en_dpto * 6.0
    y2 = y1 + longitud
    z1 = (nivel - 1.0) * ALTURA_PISO_DEFECTO
    z2 = z1 + altura
    malla = _caja_segmento_xy(
        x_fachada, y1, x_fachada, y2, espesor, z1, z2, "IfcWall", nombre, str(reg.get("material") or "")
    )
    if malla is None:
        return None, None
    info = {"x1": x_fachada, "y1": y1, "x2": x_fachada, "y2": y2, "z1": z1, "z2": z2, "espesor": espesor}
    return malla, info


def _ventana_desde_coordenadas(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_VENTANA_DEFECTO
    material = str(reg.get("material") or "")

    if x1 is None or y1 is None:
        return None
    if z1 is None:
        nivel = _num(reg, "nivel")
        z1 = ((nivel - 1.0) * ALTURA_PISO_DEFECTO + ALFEIZAR_DEFECTO) if nivel is not None else ALFEIZAR_DEFECTO
    if z2 is None or z2 <= z1:
        if altura is None:
            return None
        z2 = z1 + altura
    if x2 is not None and y2 is not None and math.hypot(x2 - x1, y2 - y1) > 1e-9:
        return _caja_segmento_xy(x1, y1, x2, y2, espesor, z1, z2, "IfcWindow", nombre, material)
    if ancho is None:
        return None
    return _caja(
        x1 - ancho / 2.0,
        x1 + ancho / 2.0,
        y1 - espesor / 2.0,
        y1 + espesor / 2.0,
        z1,
        z2,
        "IfcWindow",
        nombre,
        material,
    )


def _ventana_en_anfitrion(
    reg: Mapping[str, Any], nombre: str, muro: dict[str, float], tiene_puerta: bool = False
) -> pv.PolyData | None:
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    if ancho is None or altura is None or ancho <= 0 or altura <= 0:
        return None

    x1, y1, x2, y2 = muro["x1"], muro["y1"], muro["x2"], muro["y2"]
    dx, dy = x2 - x1, y2 - y1
    largo_muro = math.hypot(dx, dy)
    if largo_muro <= 1e-9:
        return None

    ux, uy = dx / largo_muro, dy / largo_muro
    # Si el muro aloja puerta, desplaza la ventana al tramo libre (evita solapamiento puerta-ventana).
    despl = largo_muro * (0.64 if tiene_puerta and largo_muro >= 3.5 else 0.5)
    medio = min(ancho, largo_muro * 0.9) / 2.0
    if despl + medio > largo_muro - 0.15:
        despl = largo_muro - 0.15 - medio
    if despl - medio < 0.15:
        despl = max(medio, largo_muro / 2.0)

    wx1, wy1 = x1 + ux * (despl - medio), y1 + uy * (despl - medio)
    wx2, wy2 = x1 + ux * (despl + medio), y1 + uy * (despl + medio)

    # Sobresale levemente de ambas caras del muro para evitar z-fighting al resaltar.
    espesor = max(muro["espesor"] + 0.07, ESPESOR_VENTANA_DEFECTO)
    z_base = muro["z1"] + ALFEIZAR_DEFECTO
    z_top = min(muro["z2"] - 0.05, z_base + altura)
    if z_top <= z_base:
        z_base = muro["z1"] + max(0.0, (muro["z2"] - muro["z1"] - altura) / 2.0)
        z_top = min(muro["z2"], z_base + altura)
    return _caja_segmento_xy(
        wx1, wy1, wx2, wy2, espesor, z_base, z_top, "IfcWindow", nombre, str(reg.get("material") or "")
    )


def _puerta_en_anfitrion(
    reg: Mapping[str, Any], nombre: str, muro: dict[str, float]
) -> pv.PolyData | None:
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    if ancho is None or altura is None or ancho <= 0 or altura <= 0:
        return None
    x1, y1, x2, y2 = muro["x1"], muro["y1"], muro["x2"], muro["y2"]
    dx, dy = x2 - x1, y2 - y1
    largo_muro = math.hypot(dx, dy)
    if largo_muro < ancho + 0.4:
        return None

    ux, uy = dx / largo_muro, dy / largo_muro
    inicio = 0.35
    px1, py1 = x1 + ux * inicio, y1 + uy * inicio
    px2, py2 = x1 + ux * (inicio + ancho), y1 + uy * (inicio + ancho)
    espesor = max(muro["espesor"] + 0.04, ESPESOR_PUERTA_DEFECTO)
    z_base = muro["z1"]
    z_top = min(muro["z2"] - 0.05, z_base + altura)
    return _caja_segmento_xy(
        px1, py1, px2, py2, espesor, z_base, z_top, "IfcDoor", nombre, str(reg.get("material") or "")
    )


def _piso_esquematico(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    dpto = str(reg.get("departamento") or "")
    fam = str(reg.get("familia") or "")
    nivel = _num(reg, "nivel")
    if dpto not in _PISOS_DPTO or fam not in _PISOS_DPTO[dpto] or nivel is None or nivel < 1:
        return None
    xmin, xmax, ymin, ymax = _PISOS_DPTO[dpto][fam]
    z_base = (nivel - 1.0) * ALTURA_PISO_DEFECTO + 0.01
    return _caja(
        xmin,
        xmax,
        ymin,
        ymax,
        z_base,
        z_base + ESPESOR_PISO_ACABADO,
        "IfcCovering",
        nombre,
        str(reg.get("material") or ""),
    )


def mallas_desafio(
    elementos: Iterable[Mapping[str, Any]],
    *,
    incluir_losas: bool = True,
    incluir_huecos: bool = True,
    incluir_esquematicos: bool = True,
    huecos_losa: Sequence[tuple[float, float, float, float]] | None = None,
) -> dict[str, pv.PolyData]:
    """Construye mallas 3D (cajas) desde los registros JSON del Desafío 3.

    Parámetros
    ----------
    elementos:
        Iterable de diccionarios de elemento (p. ej. ``datos.registros["V01"]``
        o ``motor.registros(estado)``). Cada elemento debe traer ``id`` y ``familia``.
    incluir_losas:
        Si es ``True`` (por defecto), incluye las losas ``ancho × longitud × espesor``.
    incluir_huecos:
        Si es ``True`` (por defecto), recorta los huecos de escalera y ascensor
        en las losas que declaran ``area_huecos_m2 > 0`` (o si se pasa ``huecos_losa``).
    incluir_esquematicos:
        Si es ``True`` (por defecto), ubica muros exteriores, ventanas W01,
        puertas D01 y pisos P01/P02 sin ``x1_m/y1_m`` en los cuadrantes oficiales
        del edificio (``D01..D04``) para resaltar también W01 y P01 en cian.
        Si es ``False``, omite elementos sin coordenadas explícitas.
    huecos_losa:
        Lista opcional de rectángulos ``(x_min, x_max, y_min, y_max)`` a recortar
        de las losas; por defecto usa los huecos oficiales (escalera y ascensor).

    Retorna
    -------
    dict[str, pv.PolyData]
        Mapa ``guid -> PolyData``, donde ``guid`` es exactamente ``elemento["id"]``.
        Cada malla lleva ``field_data["clase_ifc"]`` y ``field_data["nombre"]``
        para que ``Visor3D(mallas=...)`` aplique la paleta y las fases Gris/Rojo/Blanco.
    """
    registros = list(elementos)
    mallas: dict[str, pv.PolyData] = {}
    muros_info: dict[str, dict[str, float]] = {}
    conteo_muro_dpto: dict[tuple[int, str], int] = {}
    ventanas_pendientes: list[Mapping[str, Any]] = []
    puertas_pendientes: list[Mapping[str, Any]] = []
    muros_con_puerta: set[str] = set()

    for reg in registros:
        guid = reg.get("id")
        familia = reg.get("familia")
        if not guid or not familia:
            continue
        guid_str = str(guid)
        fam_str = str(familia)
        nombre = f"{fam_str} {guid_str}"

        if fam_str == "Columna":
            malla = _malla_columna(reg, nombre)
            if malla is not None:
                mallas[guid_str] = malla
        elif fam_str in ("Viga X", "Viga Y", "Viga") or fam_str.startswith("Viga "):
            malla = _malla_viga(reg, nombre)
            if malla is not None:
                mallas[guid_str] = malla
        elif fam_str == "Losa":
            if incluir_losas:
                usar_huecos = None
                if incluir_huecos:
                    if huecos_losa is not None:
                        usar_huecos = huecos_losa
                    elif (_num(reg, "area_huecos_m2") or 0.0) > 0.0:
                        usar_huecos = HUECOS_LOSA_DEFECTO
                malla = _malla_losa(reg, nombre, huecos=usar_huecos)
                if malla is not None:
                    mallas[guid_str] = malla
        elif fam_str in ("Muro exterior", "Muro") or fam_str.startswith("Muro "):
            malla, info = _muro_desde_coordenadas(reg, nombre)
            if malla is None and incluir_esquematicos:
                nivel_n = _num(reg, "nivel")
                dpto = str(reg.get("departamento") or "")
                clave_dpto = (int(nivel_n) if nivel_n is not None else 0, dpto)
                idx = conteo_muro_dpto.get(clave_dpto, 0)
                malla, info = _muro_esquematico(reg, nombre, idx)
                if malla is not None:
                    conteo_muro_dpto[clave_dpto] = idx + 1
            if malla is not None and info is not None:
                mallas[guid_str] = malla
                muros_info[guid_str] = info
        elif fam_str == "Ventana":
            ventanas_pendientes.append(reg)
        elif fam_str == "Puerta":
            puertas_pendientes.append(reg)
            if reg.get("id_anfitrion"):
                muros_con_puerta.add(str(reg["id_anfitrion"]))
        elif fam_str in ("Piso sala-comedor", "Piso dormitorio") and incluir_esquematicos:
            malla = _piso_esquematico(reg, nombre)
            if malla is not None:
                mallas[guid_str] = malla

    for reg in puertas_pendientes:
        if not incluir_esquematicos:
            continue
        guid_str = str(reg["id"])
        nombre = f"{reg['familia']} {guid_str}"
        anfitrion = reg.get("id_anfitrion")
        if anfitrion is not None and str(anfitrion) in muros_info:
            malla = _puerta_en_anfitrion(reg, nombre, muros_info[str(anfitrion)])
            if malla is not None:
                mallas[guid_str] = malla

    for reg in ventanas_pendientes:
        guid_str = str(reg["id"])
        nombre = f"{reg['familia']} {guid_str}"
        malla = _ventana_desde_coordenadas(reg, nombre)
        if malla is None and incluir_esquematicos:
            anfitrion = reg.get("id_anfitrion")
            if anfitrion is not None and str(anfitrion) in muros_info:
                aid = str(anfitrion)
                malla = _ventana_en_anfitrion(
                    reg, nombre, muros_info[aid], tiene_puerta=(aid in muros_con_puerta)
                )
        if malla is not None:
            mallas[guid_str] = malla

    return mallas
