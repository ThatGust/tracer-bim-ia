"""Auditoría del presupuesto con errores del Desafío 3 (07_Presupuesto_con_Errores.xlsx = JSON auditoria.registros).

    obs, resumen = auditar(datos)

Por registro: duplicado (mismo id y partida), código nulo o inexistente, unidad o P.U. distintos al
catálogo, parcial ≠ cantidad × P.U., cantidad ≠ metrado propio del elemento según las reglas (±0.01).
El parcial correcto lo calcula el código: metrado propio × P.U. del catálogo, redondeado a 2 decimales.
Impacto = parcial declarado − parcial correcto (positivo: el presupuesto declarado cobra de más).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from tracer.desafio import reglas
from tracer.desafio.cargar import DatosDesafio, dec

TOL_CANTIDAD = Decimal("0.01")
DOS = Decimal("0.01")
# Partida que corresponde a cada familia cuando el registro no trae código (para proponer el correcto).
PARTIDA_POR_FAMILIA = {"Muro exterior": "ARQ-001", "Columna": "EST-003", "Viga X": "EST-004", "Viga Y": "EST-004",
                       "Losa": "EST-005", "Puerta": "ARQ-009", "Ventana": "ARQ-010",
                       **reglas.TUBERIAS, **reglas.APARATOS, **reglas.ELECTRICAS}


@dataclass(frozen=True)
class Observacion:
    fila: int            # fila del .xlsx (la 1 es el encabezado)
    id: str
    tipo: str
    declarado: str
    esperado: str
    justificacion: str


@dataclass(frozen=True)
class ResumenRegistro:
    fila: int
    id: str
    codigo: str | None
    estado: str          # "control correcto" | "con errores"
    parcial_declarado: Decimal
    parcial_correcto: Decimal
    impacto: Decimal     # declarado − correcto


def _r2(x: Decimal) -> Decimal:
    return x.quantize(DOS, rounding=ROUND_HALF_UP)


def auditar(datos: DatosDesafio, version: str = "V01") -> tuple[list[Observacion], list[ResumenRegistro]]:
    registros = datos.registros[version]
    por_id = {r["id"]: r for r in registros}
    metrados, _ = reglas.metrar(registros)

    def metrado_propio(rid: str, item: str) -> Decimal | None:
        lineas = [ln for ln in metrados.get(item, [])
                  if ln.guid == rid or ln.descripcion.startswith(f"Muro {rid} ")]
        return sum((ln.parcial for ln in lineas), Decimal(0)) if lineas else None

    obs: list[Observacion] = []
    resumen: list[ResumenRegistro] = []
    vistos: set[tuple] = set()
    for i, reg in enumerate(datos.auditoria):
        fila, rid, codigo = i + 2, reg["id"], reg.get("codigo")
        cant, pu, parcial = dec(reg["cantidad"]), dec(reg["precio"]), dec(reg["parcial_declarado"])
        unidad = reg.get("unidad")
        errores_antes = len(obs)

        def o(tipo, declarado, esperado, por_que):
            obs.append(Observacion(fila, rid, tipo, str(declarado), str(esperado), por_que))

        elemento = por_id.get(rid)
        if elemento is None:
            o("elemento inexistente", rid, "id del 04_Elementos_BIM.csv", "El id no existe en los registros del proyecto.")
        if (rid, codigo) in vistos:
            o("duplicado", f"{rid} / {codigo}", "una sola vez",
              "Mismo elemento y misma partida ya registrados: se cobra dos veces.")
            resumen.append(ResumenRegistro(fila, rid, codigo, "con errores", parcial, Decimal("0.00"), parcial))
            continue
        vistos.add((rid, codigo))

        codigo_ok = codigo
        if not codigo:
            codigo_ok = PARTIDA_POR_FAMILIA.get(elemento["familia"]) if elemento else None
            o("código nulo", "(vacío)", codigo_ok or "?",
              f"Sin código de partida; por su familia ({elemento['familia'] if elemento else '?'}) corresponde "
              f"{codigo_ok}." if codigo_ok else "Sin código de partida.")
        elif codigo not in datos.catalogo:
            o("código inexistente", codigo, "código del catálogo", "El código no está en el catálogo oficial.")
            codigo_ok = None
        cat = datos.catalogo.get(codigo_ok) if codigo_ok else None

        if cat:
            if unidad != cat.unidad:
                o("unidad distinta al catálogo", unidad, cat.unidad,
                  f"{cat.codigo} ({cat.descripcion}) se mide en {cat.unidad}.")
            if pu != cat.precio:
                o("P.U. distinto al catálogo", pu, cat.precio, f"P.U. oficial de {cat.codigo} = S/ {cat.precio}.")
        if _r2(cant * pu) != parcial:
            o("parcial mal multiplicado", parcial, _r2(cant * pu),
              f"{cant} × {pu} = {_r2(cant * pu)}, no {parcial}.")
        propio = metrado_propio(rid, codigo_ok) if (cat and elemento) else None
        if propio is not None and abs(propio - cant) > TOL_CANTIDAD:
            o("cantidad distinta al metrado propio", cant, propio,
              f"Según la regla de {cat.codigo} para {rid}, el metrado es {propio}.")
        correcto = _r2((propio if propio is not None else cant) * cat.precio) if cat else Decimal("0.00")
        estado = "con errores" if len(obs) > errores_antes else "control correcto"
        resumen.append(ResumenRegistro(fila, rid, codigo, estado, parcial, correcto, parcial - correcto))
    return obs, resumen
