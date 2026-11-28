"""Cálculo determinista de escenarios de contratación sobre el presupuesto de Motor."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from math import asin, cos, radians, sin, sqrt

from tracer.contratos import Apu, Partida


LADRILLOS_POR_M2 = 40


def redondear(monto: Decimal) -> Decimal:
    return monto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def base_del_apu(apu: Apu, desglose_demo: dict | None = None) -> tuple[Decimal, Decimal]:
    if desglose_demo is not None:
        base = sum(redondear(i["cantidad"] * i["precio"]) for i in desglose_demo["materiales"])
        return base, desglose_demo["fraccion_herramientas_mo"]
    base = sum((i.parcial for i in apu.insumos if i.tipo != "mano_obra" and i.unidad != "% MO"), Decimal(0))
    fraccion = sum((i.cantidad for i in apu.insumos if i.unidad == "% MO"), Decimal(0))
    return base, fraccion


def calcular_profesional(maestro: dict, partida: Partida, base: Decimal, fraccion_mo: Decimal) -> dict:
    hh = Decimal(8) / maestro["rendimiento"]
    operario = redondear(hh * maestro["operario_hh"])
    peon = redondear(hh * maestro["peon_hh"])
    mano_obra = operario + peon
    herramientas = redondear(mano_obra * fraccion_mo)
    precio_unitario = base + mano_obra + herramientas
    total = redondear(partida.metrado * precio_unitario)
    return {**maestro, "hh_m2": hh, "mano_obra": mano_obra, "herramientas": herramientas,
            "precio_unitario": precio_unitario, "total": total, "diferencia": total - partida.parcial}


def preseleccionar(profesionales: list[dict]) -> list[dict]:
    verificados = sorted((p for p in profesionales if p["obras_tracer"] > 0), key=lambda p: p["total"])
    if len(verificados) < 3:
        return verificados
    return [verificados[0], verificados[len(verificados) // 2], verificados[-1]]


def cantidad_ladrillos(metrado: Decimal) -> Decimal:
    return (metrado * LADRILLOS_POR_M2).to_integral_value(rounding=ROUND_CEILING)


def distancia_km(origen: dict, destino: dict) -> Decimal:
    latitud_a, latitud_b = radians(origen["latitud"]), radians(destino["latitud"])
    delta_longitud = radians(destino["longitud"] - origen["longitud"])
    a = sin((latitud_b - latitud_a) / 2) ** 2 + cos(latitud_a) * cos(latitud_b) * sin(delta_longitud / 2) ** 2
    return redondear(Decimal(str(6371 * 2 * asin(sqrt(min(a, 1.0))))))


def calcular_proveedor(proveedor: dict, obra: dict, ladrillos: Decimal) -> dict:
    distancia = distancia_km(obra, proveedor)
    viajes = (ladrillos / proveedor["capacidad"]).to_integral_value(rounding=ROUND_CEILING)
    flete = redondear(distancia * viajes * proveedor["flete_km"])
    material = redondear(ladrillos * proveedor["precio_millar"] / 1000)
    return {**proveedor, "distancia_km": distancia, "viajes": viajes, "flete": flete,
            "material": material, "total": material + flete}
