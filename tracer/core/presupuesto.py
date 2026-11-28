"""Presupuesto = metrado × APU. GG 10 %, utilidad 8 %, IGV 18 % [porcentajes de ejemplo]."""
from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from tracer.contratos import Apu, Diferencia, Insumo, LineaMetrado, Partida, Presupuesto

DOS = Decimal("0.01")
GG, UTIL, IGV = Decimal("0.10"), Decimal("0.08"), Decimal("0.18")


def r(x: Decimal) -> Decimal:
    return x.quantize(DOS, rounding=ROUND_HALF_UP)


def cargar_apu(ruta: str | Path, estricto: bool = True) -> tuple[dict[str, Apu], dict[str, Decimal]]:
    """`estricto=False` (precios de expedientes reales): los parciales impresos vienen redondeados, así que
    la suma de insumos puede diferir unos céntimos del precio unitario impreso; manda el P.U. impreso
    (la verificación de tolerancia se hace al confirmar, en tracer/ia/seace.py)."""
    data = json.loads(Path(ruta).read_text(encoding="utf-8"))
    apus = {}
    for a in data["apu"]:
        insumos = tuple(Insumo(i["codigo"], i["descripcion"], i["unidad"], i["tipo"], Decimal(i["cantidad"]),
                               Decimal(i["precio"]), i["fuente"]) for i in a.get("insumos", []))
        apu = Apu(a["item"], a["descripcion"], a["unidad"], Decimal(a["precio_unitario"]), insumos, a.get("fuente", "[por confirmar]"))
        if estricto and insumos and sum(i.parcial for i in insumos) != apu.precio_unitario:
            raise ValueError(f"APU {apu.item}: la suma de insumos no da el precio unitario")
        apus[apu.item] = apu
    manuales = {m["item"]: Decimal(m["metrado"]) for m in data.get("manuales", [])}
    return apus, manuales


def armar(version: int, metrados: dict[str, list[LineaMetrado]], apus: dict[str, Apu],
          manuales: dict[str, Decimal], origenes: dict[str, str] | None = None) -> Presupuesto:
    origenes = origenes or {}
    partidas = []
    for item in sorted(set(metrados) | set(manuales)):
        apu = apus[item]
        lineas = tuple(metrados.get(item, ()))
        metrado = r(sum((l.parcial for l in lineas), Decimal(0))) if lineas else manuales[item]
        partidas.append(Partida(item, apu.descripcion, apu.unidad, metrado, apu.precio_unitario,
                                r(metrado * apu.precio_unitario),
                                "manual" if not lineas else origenes.get(item, "regla"), lineas))
    cd = r(sum((p.parcial for p in partidas), Decimal(0)))
    gg, ut = r(cd * GG), r(cd * UTIL)
    igv = r((cd + gg + ut) * IGV)
    return Presupuesto(version, tuple(partidas), cd, gg, ut, igv, cd + gg + ut + igv)


def comparar(antes: Presupuesto, despues: Presupuesto) -> list[Diferencia]:
    a = {p.item: p for p in antes.partidas}
    b = {p.item: p for p in despues.partidas}
    out = []
    for item in sorted(set(a) | set(b)):
        pa, pb = a.get(item), b.get(item)
        ref = pb or pa
        ma = pa.metrado if pa else Decimal("0.00")
        mb = pb.metrado if pb else Decimal("0.00")
        va = pa.parcial if pa else Decimal("0.00")
        vb = pb.parcial if pb else Decimal("0.00")
        if va == vb and ma == mb:
            continue
        ga = {(l.guid, l.parcial) for l in (pa.lineas if pa else ())}
        gb = {(l.guid, l.parcial) for l in (pb.lineas if pb else ())}
        guids = tuple(sorted({g for g, _ in ga ^ gb if g}))
        out.append(Diferencia(item, ref.descripcion, ref.unidad, ma, mb, ref.precio_unitario, vb - va, guids))
    return out
