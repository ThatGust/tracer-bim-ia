"""Utilidades geométricas del escaneo: muestreo de superficies, vecinos más cercanos y distancias.

Sin scipy: vecinos con FLANN de OpenCV (k-d tree) y distancia punto–superficie con VTK
(vtkImplicitPolyDataDistance vía pyvista).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pyvista as pv

ABAJO = -0.7  # caras con normal z por debajo de esto miran al suelo: ningún escáner las ve


def triangulos(malla: pv.PolyData) -> np.ndarray:
    """(m, 3, 3) vértices de cada triángulo."""
    tri = malla if malla.is_all_triangles else malla.triangulate()
    caras = np.asarray(tri.faces).reshape(-1, 4)[:, 1:]
    return np.asarray(tri.points, dtype=np.float64)[caras]


def muestrear_superficie(malla: pv.PolyData, n: int, rng: np.random.Generator,
                         sin_caras_abajo: bool = True) -> np.ndarray:
    """`n` puntos uniformes por área sobre la superficie (n×3). Sin caras mirando al suelo."""
    t = triangulos(malla)
    if not len(t) or n <= 0:
        return np.zeros((0, 3))
    cruz = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    areas = 0.5 * np.linalg.norm(cruz, axis=1)
    if sin_caras_abajo:
        nz = np.divide(cruz[:, 2], 2 * areas, out=np.zeros_like(areas), where=areas > 0)
        areas = np.where(nz < ABAJO, 0.0, areas)
    total = areas.sum()
    if total <= 0:
        return np.zeros((0, 3))
    elegidos = rng.choice(len(t), size=n, p=areas / total)
    u, v = rng.random(n), rng.random(n)
    fuera = u + v > 1
    u[fuera], v[fuera] = 1 - u[fuera], 1 - v[fuera]
    a, b, c = t[elegidos, 0], t[elegidos, 1], t[elegidos, 2]
    return a + u[:, None] * (b - a) + v[:, None] * (c - a)


def area_visible(malla: pv.PolyData) -> float:
    t = triangulos(malla)
    if not len(t):
        return 0.0
    cruz = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    areas = 0.5 * np.linalg.norm(cruz, axis=1)
    nz = np.divide(cruz[:, 2], 2 * areas, out=np.zeros_like(areas), where=areas > 0)
    return float(areas[nz >= ABAJO].sum())


class Vecinos:
    """Vecino más cercano en una nube fija (FLANN k-d tree de OpenCV)."""

    def __init__(self, nube: np.ndarray):
        self.nube = np.ascontiguousarray(nube, dtype=np.float32)
        self._indice = cv2.flann_Index(self.nube, dict(algorithm=1, trees=4)) if len(self.nube) else None

    def distancias(self, consultas: np.ndarray, k: int = 1) -> np.ndarray:
        """Distancia al k-ésimo vecino (k=1: el más cercano). inf si la nube está vacía."""
        consultas = np.ascontiguousarray(consultas, dtype=np.float32).reshape(-1, 3)
        if self._indice is None or not len(consultas):
            return np.full(len(consultas), np.inf)
        _, d2 = self._indice.knnSearch(consultas, k, params=dict(checks=64))
        return np.sqrt(np.maximum(d2[:, k - 1], 0)).astype(np.float64)


def espaciado(nube: np.ndarray, muestra: int = 3000, semilla: int = 0) -> float:
    """Mediana de la distancia al vecino más cercano (resolución típica del escaneo)."""
    if len(nube) < 2:
        return 0.0
    rng = np.random.default_rng(semilla)
    sub = nube[rng.choice(len(nube), size=min(muestra, len(nube)), replace=False)]
    return float(np.median(Vecinos(nube).distancias(sub, k=2)))


def distancia_superficie(puntos: np.ndarray, malla: pv.PolyData) -> np.ndarray:
    """|distancia| de cada punto a la superficie de `malla` (exacta, VTK)."""
    if not len(puntos):
        return np.zeros(0)
    nube = pv.PolyData(np.asarray(puntos, dtype=np.float64))
    return np.abs(np.asarray(nube.compute_implicit_distance(malla)["implicit_distance"], dtype=np.float64))


def dentro_de_caja(puntos: np.ndarray, bounds, margen: float = 0.0) -> np.ndarray:
    x0, x1, y0, y1, z0, z1 = bounds
    p = puntos
    return ((p[:, 0] >= x0 - margen) & (p[:, 0] <= x1 + margen) & (p[:, 1] >= y0 - margen)
            & (p[:, 1] <= y1 + margen) & (p[:, 2] >= z0 - margen) & (p[:, 2] <= z1 + margen))


def puntos_control_modelo(mallas: dict[str, pv.PolyData]) -> np.ndarray:
    """Esquinas de la base en coordenadas del modelo (4×3), en el orden de los marcadores 0–3
    vistos desde arriba: 0 arriba-izq (xmin, ymax), 1 arriba-der, 2 abajo-der, 3 abajo-izq (xmin, ymin),
    a nivel del piso (z mínima). Son las esquinas exteriores de la vivienda."""
    p = np.vstack([np.asarray(m.points) for m in mallas.values()])
    (x0, y0, z0), (x1, y1, _) = p.min(axis=0), p.max(axis=0)
    return np.array([[x0, y1, z0], [x1, y1, z0], [x1, y0, z0], [x0, y0, z0]], dtype=np.float64)


def leer_malla(ruta: str | Path) -> pv.PolyData:
    """Lee OBJ / PLY / STL / VTK / GLB (RealityScan, Polycam, Scaniverse) como PolyData."""
    datos = pv.read(str(ruta))
    if isinstance(datos, pv.MultiBlock):
        datos = datos.combine()
    if not isinstance(datos, pv.PolyData):
        datos = datos.extract_surface()
    return datos


def nube_de(malla: pv.PolyData, max_puntos: int = 80000, semilla: int = 0) -> np.ndarray:
    """Puntos de trabajo de un escaneo: si es malla, muestreo uniforme por área (densidad pareja);
    si es nube de puntos, sus puntos (submuestreados a `max_puntos`)."""
    rng = np.random.default_rng(semilla)
    if np.asarray(malla.faces).size > 0:  # tiene polígonos: es una malla, no solo puntos
        return muestrear_superficie(malla, max_puntos, rng, sin_caras_abajo=False)
    p = np.asarray(malla.points, dtype=np.float64)
    if len(p) > max_puntos:
        p = p[rng.choice(len(p), size=max_puntos, replace=False)]
    return p
