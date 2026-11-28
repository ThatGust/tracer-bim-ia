"""Flujo completo del escaneo para la app (lo conecta el integrador; sin Qt).

    analisis = analizar_archivo("data/escaneos/maqueta.ply", motor=motor)
    analisis.resultado.ranuras_detectadas      # {"R1": "ancha"}
    visor.mostrar_escaneo(analisis.nube, analisis.distancias, analisis.resultado.tolerancia)
    version = aplicar(motor, analisis.resultado)   # motor.aplicar_ranuras(..., "escaneo"): el motor valoriza

    analisis = analizar_sintetico(motor, {"R1": "ancha", "R2": "ceramico"})   # plan B de la demo
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyvista as pv

from tracer.contratos import EventoRanuras, ResultadoEscaneo, Version
from tracer.escaneo import comparacion, geometria, sintetico
from tracer.escaneo.alineacion import alinear, aplicar as aplicar_matriz


@dataclass
class Analisis:
    resultado: ResultadoEscaneo
    nube: pv.PolyData            # escaneo alineado, en metros de obra (coordenadas del IFC)
    distancias: np.ndarray       # por punto de `nube`, metros; NaN = sin elemento cercano
    sintetico: bool              # True: mostrar "escaneo sintético" en pantalla
    ruta: Path | None = None


_MALLAS: dict[str, dict] = {}


def mallas_del_motor(motor) -> dict[str, pv.PolyData]:
    clave = str(Path(motor.ruta_ifc).resolve())
    if clave not in _MALLAS:
        _MALLAS[clave] = sintetico._mallas_ifc(motor.ruta_ifc)
    return _MALLAS[clave]


def ruta_puntos_de(ruta_malla: str | Path) -> Path:
    """data/escaneos/maqueta.obj -> data/escaneos/maqueta.puntos.json"""
    return Path(ruta_malla).with_suffix(".puntos.json")


def analizar_nube(motor, puntos_escaneo: np.ndarray, control_escaneo: np.ndarray,
                  tolerancia: float = comparacion.TOLERANCIA, es_sintetico: bool = False,
                  ruta: Path | None = None) -> Analisis:
    mallas = mallas_del_motor(motor)
    matriz, escala, error = alinear(control_escaneo, geometria.puntos_control_modelo(mallas))
    alineados = aplicar_matriz(matriz, puntos_escaneo)
    estado = motor.versiones[-1].ranuras if motor.versiones else {}
    resultado, distancias = comparacion.analizar(alineados, mallas, motor.elementos, estado, tolerancia,
                                                 escala=round(escala, 4), error_alineacion=round(error, 4))
    return Analisis(resultado, pv.PolyData(alineados), distancias, es_sintetico, ruta)


def analizar_archivo(ruta_malla: str | Path, motor, ruta_puntos: str | Path | None = None,
                     tolerancia: float = comparacion.TOLERANCIA) -> Analisis:
    """Malla u nube exportada del celular + sus 4 puntos de control (por defecto <malla>.puntos.json)."""
    ruta_malla = Path(ruta_malla)
    ruta_puntos = Path(ruta_puntos) if ruta_puntos else ruta_puntos_de(ruta_malla)
    if not ruta_puntos.exists():
        raise FileNotFoundError(f"Faltan los puntos de control: {ruta_puntos}. "
                                f"Márcalos con: python -m tracer.escaneo.puntos {ruta_malla}")
    control = sintetico.leer_puntos(ruta_puntos)
    nube = geometria.nube_de(geometria.leer_malla(ruta_malla))
    es_sintetico = "sintético" in ruta_puntos.read_text(encoding="utf-8")
    return analizar_nube(motor, nube, control, tolerancia, es_sintetico, ruta_malla)


def analizar_sintetico(motor, ranuras: dict[str, str], semilla: int = 0,
                       tolerancia: float = comparacion.TOLERANCIA) -> Analisis:
    """Plan B de la demo: genera el escaneo sintético en memoria y lo analiza (mismo flujo)."""
    nube = sintetico.generar(motor.ruta_ifc, ranuras, semilla=semilla, mallas=mallas_del_motor(motor))
    return analizar_nube(motor, np.asarray(nube.points), nube.field_data["puntos_control"], tolerancia, True)


def aplicar(motor, resultado: ResultadoEscaneo) -> Version | None:
    """Única salida hacia el núcleo. None si no se detectó ninguna ranura o no cambió nada."""
    if not resultado.ranuras_detectadas:
        return None
    return motor.aplicar_ranuras(EventoRanuras(dict(resultado.ranuras_detectadas), {}, "escaneo"))
