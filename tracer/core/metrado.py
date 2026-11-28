"""Metrado por plantillas. Todo cálculo es determinista: mismo IFC + mismo estado = mismo resultado."""
from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from tracer.contratos import Elemento, EstadoRanuras, LineaMetrado
from tracer.core.ifc_reader import activo

DOS = Decimal("0.01")
VANO_MINIMO = Decimal("0.25")  # m²: vanos menores no se descuentan [regla por confirmar con la Norma de Metrados]


def d(x: float | int | str | None) -> Decimal | None:
    return None if x is None else Decimal(str(x)).quantize(DOS)


def cargar_plantillas(ruta: str | Path) -> list[dict]:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))["plantillas"]


def plantilla_de(el: Elemento, plantillas: list[dict]) -> list[dict]:
    mat = (el.material or "").lower()
    return [p for p in plantillas if p["clase"] == el.clase and p["material_contiene"].lower() in mat]


def _vanos(muro: Elemento, elementos: list[Elemento], estado: EstadoRanuras) -> list[Elemento]:
    return [e for e in elementos if e.anfitrion == muro.guid and activo(e, estado)]


def _linea(item, desc, guid, veces, largo, ancho, alto, regla) -> LineaMetrado:
    dims = [x for x in (largo, ancho, alto) if x is not None]
    parcial = Decimal(veces)
    for x in dims:
        parcial *= x
    return LineaMetrado(item, desc, guid, Decimal(veces), largo, ancho, alto, parcial.quantize(DOS), regla)


def _lineas_muro(muro, elementos, estado, item, regla, factor=1):
    q = muro.cantidades
    lineas = [_linea(item, muro.nombre, muro.guid, factor, d(q.get("Length")), None, d(q.get("Height")), regla)]
    for v in _vanos(muro, elementos, estado):
        ancho, alto = d(v.cantidades.get("Width")), d(v.cantidades.get("Height"))
        if ancho * alto >= VANO_MINIMO:
            lineas.append(_linea(item, f"Vano {v.nombre}", v.guid, -factor, ancho, None, alto, regla))
    return lineas


def calcular(elementos: list[Elemento], estado: EstadoRanuras, plantillas: list[dict]) -> dict[str, list[LineaMetrado]]:
    """Devuelve item -> líneas de metrado (positivas y descuentos)."""
    out: dict[str, list[LineaMetrado]] = defaultdict(list)
    for el in elementos:
        if not activo(el, estado):
            continue
        for p in plantilla_de(el, plantillas):
            item, regla, q = p["item"], p["regla"], el.cantidades
            if regla == "muro_area_neta":
                out[item] += _lineas_muro(el, elementos, estado, item, regla)
            elif regla == "tarrajeo_dos_caras":
                out[item] += _lineas_muro(el, elementos, estado, item, regla, factor=2)
            elif regla == "vano_area":
                out[item].append(_linea(item, el.nombre, el.guid, 1, d(q.get("Width")), None, d(q.get("Height")), regla))
            elif regla == "area_neta":
                out[item].append(_linea(item, el.nombre, el.guid, 1, d(q.get("NetArea")), None, None, regla))
            elif regla == "conteo":
                out[item].append(_linea(item, el.nombre, el.guid, 1, None, None, None, regla))
            else:
                raise ValueError(f"Regla desconocida: {regla}")
    return dict(out)


def sin_plantilla(elementos: list[Elemento], estado: EstadoRanuras, plantillas: list[dict]) -> list[Elemento]:
    """Elementos activos que ninguna plantilla cubre: van a la cola de la IA."""
    return [e for e in elementos if activo(e, estado) and not plantilla_de(e, plantillas)]
