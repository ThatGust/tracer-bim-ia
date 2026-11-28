"""Comparación escaneo ↔ IFC por elemento y detección de la variante construida (D-13).

    resultado = comparar(nube_alineada, mallas, elementos, estado)   # escaneo ya en metros de obra
    resultado.ranuras_detectadas      # {"R1": "ancha"} -> motor.aplicar_ranuras(EventoRanuras(..., {}, "escaneo"))

El escaneo NO calcula montos: solo dice qué está construido; el motor valoriza.

Cómo decide cada cosa
- Cobertura de un elemento: fracción de puntos muestreados en su superficie (sin caras que miran al
  suelo) con un punto del escaneo a menos del radio de cobertura = max(tolerancia, 2,5 × espaciado
  típico del escaneo). Con un escaneo ralo, exigir solo la tolerancia daría coberturas bajas aunque
  esté todo escaneado.
- Desviación media: distancia exacta punto–superficie de los puntos del escaneo asignados al elemento
  (el elemento activo más cercano).
- Variante de una ranura: para cada variante se cuentan los puntos del escaneo de la zona de la ranura
  que NO explica el modelo con esa variante (más lejos que la tolerancia de la variante y de los
  demás elementos). Gana la que deja menos puntos sin explicar, si la diferencia es clara. Si las
  variantes tienen la misma geometría (p. ej. dos acabados de piso) no hay diferencia y la ranura NO
  se informa: el escaneo no puede verlo y el motor conserva lo que tenía.
"""
from __future__ import annotations

import numpy as np
import pyvista as pv

from tracer.contratos import Elemento, ElementoEscaneado, EstadoRanuras, ResultadoEscaneo
from tracer.core import ifc_reader
from tracer.escaneo import geometria

TOLERANCIA = 0.03          # m de obra
UMBRAL_COBERTURA = 0.5     # para cobertura_total (encargo)
UMBRAL_PRESENTE = 0.3      # evidencia mínima de que el elemento existe
MARGEN_ZONA = 0.10         # m alrededor de las variantes de una ranura
MARGEN_ASIGNACION = 0.25   # m: puntos más lejos que esto de todo elemento son ruido/entorno
MIN_DIFERENCIA = 8         # puntos sin explicar de diferencia mínima para decidir una variante


def comparar(escaneo: pv.PolyData | np.ndarray, mallas: dict[str, pv.PolyData], elementos: list[Elemento],
             estado: EstadoRanuras, tolerancia: float = TOLERANCIA, escala: float = 1.0,
             error_alineacion: float = 0.0) -> ResultadoEscaneo:
    """Escaneo YA alineado (metros de obra) frente al modelo. `estado`: ranuras vigentes en el motor;
    las ranuras que el escaneo detecta lo reemplazan para decidir qué elementos se esperan."""
    resultado, _ = analizar(escaneo, mallas, elementos, estado, tolerancia, escala, error_alineacion)
    return resultado


def analizar(escaneo, mallas, elementos, estado, tolerancia=TOLERANCIA, escala=1.0, error_alineacion=0.0
             ) -> tuple[ResultadoEscaneo, np.ndarray]:
    """Igual que comparar() y además la distancia de cada punto del escaneo al modelo (NaN si no se
    asigna a ningún elemento): sirve para pintar la nube en el visor (verde/rojo/gris)."""
    puntos = np.asarray(escaneo.points if isinstance(escaneo, pv.DataSet) else escaneo, dtype=np.float64)
    elementos = [e for e in elementos if e.guid in mallas]
    detectadas = detectar_ranuras(puntos, mallas, elementos, estado, tolerancia)
    estado_obra = {**estado, **detectadas}
    activos = [e for e in elementos if ifc_reader.activo(e, estado_obra)]

    distancias, asignado = _asignar(puntos, mallas, activos)
    radio = max(tolerancia, 2.5 * geometria.espaciado(puntos))
    vecinos = geometria.Vecinos(puntos)
    rng = np.random.default_rng(0)
    resultado = []
    for i, e in enumerate(activos):
        malla = mallas[e.guid]
        n = int(np.clip(geometria.area_visible(malla) / (radio / 2) ** 2, 60, 3000))
        muestras = geometria.muestrear_superficie(malla, n, rng)
        cobertura = float((vecinos.distancias(muestras) <= radio).mean()) if len(muestras) else 0.0
        propios = distancias[asignado == i]
        desviacion = float(propios.mean()) if len(propios) else None
        resultado.append(ElementoEscaneado(
            guid=e.guid, cobertura=round(cobertura, 4),
            desviacion_media=None if desviacion is None else round(desviacion, 4),
            dentro_tolerancia=desviacion is not None and desviacion <= tolerancia,
            presente=cobertura >= UMBRAL_PRESENTE))
    cubiertos = sum(r.cobertura >= UMBRAL_COBERTURA for r in resultado)
    return ResultadoEscaneo(
        elementos=tuple(resultado),
        cobertura_total=round(cubiertos / len(resultado), 4) if resultado else 0.0,
        tolerancia=tolerancia, ranuras_detectadas=detectadas,
        escala=escala, error_alineacion=error_alineacion,
    ), np.where(asignado >= 0, distancias, np.nan)


def _asignar(puntos: np.ndarray, mallas, activos: list[Elemento]) -> tuple[np.ndarray, np.ndarray]:
    """Distancia mínima de cada punto a los elementos activos y el índice del más cercano (-1: ninguno)."""
    mejor = np.full(len(puntos), np.inf)
    indice = np.full(len(puntos), -1)
    for i, e in enumerate(activos):
        cerca = np.flatnonzero(geometria.dentro_de_caja(puntos, mallas[e.guid].bounds, MARGEN_ASIGNACION))
        if not len(cerca):
            continue
        d = geometria.distancia_superficie(puntos[cerca], mallas[e.guid])
        mejora = d < mejor[cerca]
        mejor[cerca[mejora]] = d[mejora]
        indice[cerca[mejora]] = i
    indice[mejor > MARGEN_ASIGNACION] = -1
    return mejor, indice


def detectar_ranuras(puntos: np.ndarray, mallas, elementos: list[Elemento], estado: EstadoRanuras,
                     tolerancia: float = TOLERANCIA) -> EstadoRanuras:
    """{ranura: variante} que mejor explica el escaneo; omite las ranuras sin diferencia clara."""
    detectadas = {}
    for ranura, (variante, _) in puntajes_ranuras(puntos, mallas, elementos, estado, tolerancia).items():
        if variante is not None:
            detectadas[ranura] = variante
    return detectadas


def puntajes_ranuras(puntos, mallas, elementos, estado, tolerancia=TOLERANCIA
                     ) -> dict[str, tuple[str | None, dict[str, int]]]:
    """{ranura: (variante ganadora o None, {variante: puntos sin explicar})} para depurar y mostrar."""
    por_ranura: dict[str, dict[str, list[Elemento]]] = {}
    for e in elementos:
        if e.ranura and e.variante:
            por_ranura.setdefault(e.ranura, {}).setdefault(e.variante, []).append(e)
    salida = {}
    for ranura, variantes in por_ranura.items():
        piezas = [e for vs in variantes.values() for e in vs]
        caja = np.array([mallas[e.guid].bounds for e in piezas])
        zona = (caja[:, 0].min(), caja[:, 1].max(), caja[:, 2].min(), caja[:, 3].max(),
                caja[:, 4].min(), caja[:, 5].max())
        en_zona = puntos[geometria.dentro_de_caja(puntos, zona, MARGEN_ZONA)]
        # Lo que no es de esta ranura y está cerca: muros anfitriones, otros elementos activos.
        fijos = [e for e in elementos if e.ranura != ranura and ifc_reader.activo(e, estado)
                 and _se_tocan(mallas[e.guid].bounds, zona, MARGEN_ZONA)]
        d_fijos = np.full(len(en_zona), np.inf)
        for e in fijos:
            d_fijos = np.minimum(d_fijos, geometria.distancia_superficie(en_zona, mallas[e.guid]))
        sin_explicar = {}
        for variante, vs in variantes.items():
            d = d_fijos.copy()
            for e in vs:
                d = np.minimum(d, geometria.distancia_superficie(en_zona, mallas[e.guid]))
            sin_explicar[variante] = int((d > tolerancia).sum())
        orden = sorted(sin_explicar, key=sin_explicar.get)
        ganador = None
        if len(orden) >= 2:
            mejor, segundo = sin_explicar[orden[0]], sin_explicar[orden[1]]
            if segundo - mejor >= max(MIN_DIFERENCIA, 0.01 * len(en_zona)) and mejor <= 0.5 * segundo:
                ganador = orden[0]
        elif orden and len(en_zona):
            ganador = orden[0]
        salida[ranura] = (ganador, sin_explicar)
    return salida


def _se_tocan(a, b, margen: float) -> bool:
    return all(a[2 * k] <= b[2 * k + 1] + margen and b[2 * k] <= a[2 * k + 1] + margen for k in range(3))
