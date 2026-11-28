"""Motor del Desafío 3, compatible con la fachada que usa la UI (tracer.core.motor.Motor).

    m = crear_motor_desafio("data/desafio3")
    m.presupuesto(1)            # V01 · m.presupuesto(2) = V02
    m.comparar(1, 2)            # Diferencias por partida (tracer.contratos.Diferencia)
    m.efectos(1, 2)             # por partida: efecto cantidad / efecto precio (indicador "Actualización")
    m.variacion_por_cambio()    # V01 → V02 separado por cambio (ventana, piso, columnas, losas, tomas, acero)

Cada cambio V01→V02 del desafío es una "ranura" con variantes v01/v02 (R1–R5 son las piezas de la maqueta,
con los mismos marcadores que la cámara; R6 es el precio del acero). Un estado de ranuras define un
escenario: registros de V01 con los campos de V02 de los cambios activos. Todo número sale de aquí
(Decimal); supuestos en docs/desafio3/SUPUESTOS.md. El cambio de cemento NO se aplica.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from tracer.contratos import Apu, Diferencia, Elemento, EventoRanuras, Partida, Presupuesto, Propuesta, Version
from tracer.core import presupuesto as core_presupuesto
from tracer.desafio import cargar as carga
from tracer.desafio import reglas

DOS = Decimal("0.01")

# Ranura -> qué campos se toman de V02 (familia: campos) y descripción. R6 es un precio, no una pieza.
CAMBIOS = {
    "R1": {"nombre": "Ventana W01 (16 dptos)", "variantes": {"v01": 10, "v02": 11},
           "descripciones": {"v01": "1.50×1.20 m", "v02": "1.80×1.50 m"},
           "campos": {"Ventana": ("ancho_m", "altura_m")}},
    "R2": {"nombre": "Piso P01 sala-comedor (16 dptos)", "variantes": {"v01": 12, "v02": 13},
           "descripciones": {"v01": "cerámico ARQ-006", "v02": "porcelanato ARQ-007"},
           "campos": {"Piso sala-comedor": ("material",)}},
    "R3": {"nombre": "Columnas (todas)", "variantes": {"v01": 14, "v02": 15},
           "descripciones": {"v01": "0.40×0.40 m", "v02": "0.45×0.45 m"},
           # la luz libre de las vigas depende del ancho de columna: es efecto de este cambio
           "campos": {"Columna": ("longitud_m", "ancho_m"), "Viga X": ("longitud_m",), "Viga Y": ("longitud_m",)}},
    "R4": {"nombre": "Losas (todas)", "variantes": {"v01": 16, "v02": 17},
           "descripciones": {"v01": "e = 0.20 m", "v02": "e = 0.25 m"},
           # el espesor de losa reduce la altura libre de columnas y el peralte libre de vigas
           "campos": {"Losa": ("espesor_m",), "Viga X": ("espesor_m",), "Viga Y": ("espesor_m",),
                      "Columna": ("altura_m", "z2_m")}},
    "R5": {"nombre": "Tomacorrientes por dpto.", "variantes": {"v01": 18, "v02": 19},
           "descripciones": {"v01": "8 puntos", "v02": "12 puntos"},
           "campos": {"Salida de tomacorriente": ("cantidad",)}},
    "R6": {"nombre": "Precio del acero (EST-006)", "variantes": {"v01": 20, "v02": 21},
           "descripciones": {"v01": "S/ 6.50/kg", "v02": "S/ 7.20/kg"}, "campos": {}},
}
ESQUINAS = [0, 1, 2, 3]
V01 = {r: "v01" for r in CAMBIOS}
V02 = {r: "v02" for r in CAMBIOS}


def r2(x: Decimal) -> Decimal:
    return x.quantize(DOS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Efecto:
    item: str
    descripcion: str
    unidad: str
    cantidad_antes: Decimal
    cantidad_despues: Decimal
    precio_antes: Decimal
    precio_despues: Decimal
    efecto_cantidad: Decimal   # (q2 − q1) × p1, redondeado
    efecto_precio: Decimal     # Δ − efecto cantidad (= (p2 − p1) × q2 salvo el redondeo)
    variacion: Decimal         # parcial2 − parcial1


class _Registro:
    def __init__(self, motor: "MotorDesafio"):
        self._m = motor

    @property
    def actual(self) -> Version:
        return self._m.versiones[-1]


class MotorDesafio:
    """Fachada como tracer.core.motor.Motor, sobre los datos oficiales del Desafío 3."""

    def __init__(self, carpeta: str | Path, desde: str = "V02"):
        """`desde="V01"`: arranca solo con V01 (para la demo en vivo: cada pieza que se cambia en la maqueta
        crea una versión y la etiqueta AR muestra su efecto en todo el edificio, con el signo de V01→V02)."""
        if desde not in ("V01", "V02"):
            raise ValueError("desde debe ser 'V01' o 'V02'")
        self.datos = carga.cargar(carpeta)
        self.data = self.datos.carpeta
        self.ruta_ifc = self.data / "sin_ifc_el_desafio_trae_registros.ifc"  # el visor 3D lo informa y sigue
        self.ranuras = {"_nota": "Cambios V01→V02 del Desafío 3 como ranuras (R6 = precio del acero).",
                        "esquinas": ESQUINAS,
                        "ranuras": {k: {c: v[c] for c in ("nombre", "variantes", "descripciones")}
                                    for k, v in CAMBIOS.items()}}
        self._v01 = {r["id"]: r for r in self.datos.registros["V01"]}
        self._v02 = {r["id"]: r for r in self.datos.registros["V02"]}
        self.elementos: list[Elemento] = [carga.a_elemento(r) for r in self.datos.registros["V01"]]
        self._por_guid = {e.guid: e for e in self.elementos}
        self._precio_acero_v02 = self._precio_cambio("Acero")
        self.plantillas: list = []
        self.registro = _Registro(self)
        ahora = datetime.now().astimezone().isoformat(timespec="seconds")
        self._versiones = [
            Version(1, ahora, {}, "contrato", dict(V01), "V01 · proyecto original (Desafío 3)"),
            Version(2, ahora, {}, "modelo", dict(V02), "V02 · modificaciones del proyecto (sin cemento)"),
        ][: 1 if desde == "V01" else 2]
        self._oyentes: list[Callable[[Version], None]] = []
        self._cache: dict[tuple, tuple] = {}

    # --- escenarios ---
    def _precio_cambio(self, elemento: str) -> Decimal:
        c = next((c for c in self.datos.cambios if c.get("elemento") == elemento), None)
        if c is None:
            raise ValueError(f"El JSON no trae el cambio '{elemento}'")
        return carga.dec(c["V02"])

    def registros(self, estado: dict[str, str]) -> list[dict]:
        """Registros de V01 con los campos de V02 de cada ranura en v02."""
        salida = []
        for rid, r in self._v01.items():
            nuevo = dict(r)
            for ranura, variante in estado.items():
                if variante != "v02":
                    continue
                campos = CAMBIOS[ranura]["campos"].get(r["familia"], ())
                for c in campos:
                    nuevo[c] = self._v02[rid][c]
            salida.append(nuevo)
        return salida

    def precios(self, estado: dict[str, str]) -> dict[str, Decimal]:
        p = {k: v.precio for k, v in self.datos.catalogo.items()}
        if estado.get("R6") == "v02":
            p["EST-006"] = self._precio_acero_v02
        return p

    def _calcular(self, estado: dict[str, str]):
        clave = tuple(sorted(estado.items()))
        if clave not in self._cache:
            metrados, sin_regla = reglas.metrar(self.registros(estado))
            self._cache[clave] = (metrados, sin_regla, self.precios(estado))
        return self._cache[clave]

    def armar(self, version: int, estado: dict[str, str]) -> Presupuesto:
        metrados, _, precios = self._calcular(estado)
        partidas = []
        for item, cat in self.datos.catalogo.items():
            lineas = tuple(metrados.get(item, ()))
            metrado = sum((ln.parcial for ln in lineas), Decimal(0))   # sin redondear (SUPUESTOS.md)
            origen = "regla" if lineas else "manual"                    # fuera de alcance: metrado 0, declarado
            partidas.append(Partida(item, cat.descripcion, cat.unidad, metrado, precios[item],
                                    r2(metrado * precios[item]), origen, lineas))
        cd = sum((p.parcial for p in partidas), Decimal(0))
        e = self.datos.economia
        gg = r2(cd * Decimal(str(e.get("gastos_generales_pct_cd", 10))) / 100)
        ut = r2(cd * Decimal(str(e.get("utilidad_pct_cd", 8))) / 100)
        igv = r2((cd + gg + ut) * Decimal(str(e.get("igv_pct_subtotal", 18))) / 100)
        return Presupuesto(version, tuple(partidas), cd, gg, ut, igv, cd + gg + ut + igv)

    # --- fachada (mismo uso que Motor) ---
    @property
    def versiones(self) -> list[Version]:
        return list(self._versiones)

    def _version(self, n: int | None) -> Version:
        return self._versiones[-1] if n is None else next(v for v in self._versiones if v.version == n)

    def presupuesto(self, version: int | None = None) -> Presupuesto:
        v = self._version(version)
        return self.armar(v.version, v.ranuras)

    def comparar(self, antes: int, despues: int) -> list[Diferencia]:
        return core_presupuesto.comparar(self.presupuesto(antes), self.presupuesto(despues))

    def explicar(self, antes: int, despues: int) -> tuple[list[str], str, str]:
        from tracer.ia import explicador
        difs = self.comparar(antes, despues)
        texto, origen = explicador.explicar(difs, self._version(despues).nota)
        return explicador.informe_tecnico(difs), texto, origen

    def efectos(self, antes: int, despues: int) -> list[Efecto]:
        a = {p.item: p for p in self.presupuesto(antes).partidas}
        b = {p.item: p for p in self.presupuesto(despues).partidas}
        salida = []
        for item in a:
            pa, pb = a[item], b[item]
            delta = pb.parcial - pa.parcial
            if not delta and pa.metrado == pb.metrado:
                continue
            ec = r2((pb.metrado - pa.metrado) * pa.precio_unitario)
            salida.append(Efecto(item, pa.descripcion, pa.unidad, pa.metrado, pb.metrado, pa.precio_unitario,
                                 pb.precio_unitario, ec, delta - ec, delta))
        return salida

    def variacion_por_cambio(self, base: dict | None = None, final: dict | None = None) -> dict:
        """Variación separada por cambio, con la misma convención que efectos() (SUPUESTOS.md):
        - cambios de CANTIDAD (geometría, material, puntos): efecto aislado sobre la base, a precios base;
        - cambios de PRECIO (R6 acero): (p₂ − p₁) × q₂, es decir, sobre las cantidades finales;
        - interacción = total − Σ (lo que no es atribuible a un solo cambio; p. ej. columnas × losas)."""
        base, final = dict(base or V01), dict(final or V02)
        cd = lambda est: self.armar(0, est).costo_directo  # noqa: E731
        parciales = lambda est: {p.item: p.parcial for p in self.armar(0, est).partidas}  # noqa: E731
        cd_base, cd_final = cd(base), cd(final)
        por_cambio = {}
        for r in CAMBIOS:
            if base.get(r) == final.get(r):
                continue
            if CAMBIOS[r]["campos"]:          # cambio de cantidad: base + solo este cambio
                antes, despues = base, {**base, r: final[r]}
            else:                             # cambio de precio: final con y sin este precio
                antes, despues = {**final, r: base[r]}, final
            pa, pd = parciales(antes), parciales(despues)
            partidas = {k: pd[k] - pa[k] for k in pd if pd[k] != pa[k]}
            por_cambio[r] = {"nombre": CAMBIOS[r]["nombre"], "tipo": "cantidad" if CAMBIOS[r]["campos"] else "precio",
                             "de": CAMBIOS[r]["descripciones"][base[r]], "a": CAMBIOS[r]["descripciones"][final[r]],
                             "variacion_cd": cd(despues) - cd(antes), "partidas": partidas}
        aislados = sum((c["variacion_cd"] for c in por_cambio.values()), Decimal(0))
        return {"cd_base": cd_base, "cd_final": cd_final, "variacion_cd": cd_final - cd_base,
                "cambios": por_cambio, "interaccion": cd_final - cd_base - aislados,
                "cemento": "No aplicado: los APU no desagregan cemento (PDF D3 p. 10; 06_APU.xlsx)."}

    def sin_regla(self, version: int | None = None) -> list[dict]:
        return self._calcular(self._version(version).ranuras)[1]

    def elemento(self, guid: str) -> Elemento:
        return self._por_guid[guid]

    def apu(self, item: str) -> Apu:
        apu = self.datos.apus[item]
        precio = self.precios(self.registro.actual.ranuras)[item]
        if precio != apu.precio_unitario:  # acero en V02
            return Apu(apu.item, apu.descripcion, apu.unidad, precio, apu.insumos,
                       f"{apu.fuente} · precio V02 (08_Modificaciones_del_Proyecto)")
        return apu

    def pendientes_ia(self) -> list[Propuesta]:
        return []  # todas las familias del desafío tienen regla; las que no, salen en sin_regla()

    def confirmar_plantilla(self, item: str) -> None:
        return None

    def suscribir(self, fn: Callable[[Version], None]) -> None:
        self._oyentes.append(fn)

    def aplicar_ranuras(self, evento: EventoRanuras, nota: str = "") -> Version | None:
        """Cámara o plan B: crea una versión (en memoria) con el estado nuevo de los cambios."""
        malas = {r: v for r, v in evento.ranuras.items() if r not in CAMBIOS or v not in CAMBIOS[r]["variantes"]}
        if malas:
            raise ValueError(f"Ranura o variante desconocida: {malas}")
        estado = {**self._versiones[-1].ranuras, **evento.ranuras}
        if estado == self._versiones[-1].ranuras:
            return None
        v = Version(self._versiones[-1].version + 1, datetime.now().astimezone().isoformat(timespec="seconds"),
                    dict(evento.piezas), evento.fuente, estado, nota)
        self._versiones.append(v)
        for fn in self._oyentes:
            fn(v)
        return v


def crear_motor_desafio(carpeta: str | Path = "data/desafio3", desde: str = "V02") -> MotorDesafio:
    return MotorDesafio(carpeta, desde)
