"""Alineación escaneo → modelo por Umeyama (similitud: rotación + traslación + escala uniforme).

    matriz, escala, error = alinear(puntos_escaneo, puntos_modelo)   # ≥ 3 pares, mismos índices
    nube_obra = aplicar(matriz, nube_escaneo)

El escaneo de la maqueta 1:50 sale en unidades arbitrarias (RealityScan: metros de maqueta);
la escala recuperada lo lleva a metros de obra. `error` es el RMS de los puntos de control en metros de obra.
"""
from __future__ import annotations

import numpy as np


def alinear(origen: np.ndarray, destino: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Similitud que lleva `origen` (n×3) sobre `destino` (n×3). Devuelve (matriz 4×4, escala, error_rms)."""
    a = np.asarray(origen, dtype=np.float64).reshape(-1, 3)
    b = np.asarray(destino, dtype=np.float64).reshape(-1, 3)
    if a.shape != b.shape:
        raise ValueError(f"Puntos de control con formas distintas: {a.shape} y {b.shape}")
    if len(a) < 3:
        raise ValueError("Hacen falta al menos 3 puntos de control")
    ma, mb = a.mean(axis=0), b.mean(axis=0)
    ca, cb = a - ma, b - mb
    var_a = (ca ** 2).sum() / len(a)
    if var_a <= 1e-18:
        raise ValueError("Los puntos de control del escaneo coinciden: márcalos separados")
    cov = cb.T @ ca / len(a)
    u, s, vt = np.linalg.svd(cov)
    d = np.ones(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        d[2] = -1  # evita reflexiones
    r = u @ np.diag(d) @ vt
    escala = float((s * d).sum() / var_a)
    t = mb - escala * r @ ma
    matriz = np.eye(4)
    matriz[:3, :3] = escala * r
    matriz[:3, 3] = t
    error = float(np.sqrt(((aplicar(matriz, a) - b) ** 2).sum(axis=1).mean()))
    return matriz, escala, error


def aplicar(matriz: np.ndarray, puntos: np.ndarray) -> np.ndarray:
    p = np.asarray(puntos, dtype=np.float64).reshape(-1, 3)
    return p @ matriz[:3, :3].T + matriz[:3, 3]


def similitud(escala: float, angulos_rad: tuple[float, float, float], traslacion) -> np.ndarray:
    """Matriz 4×4 de una similitud (rotación Z·Y·X). Útil para escaneos sintéticos y pruebas."""
    ax, ay, az = angulos_rad
    rx = np.array([[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]])
    ry = np.array([[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]])
    rz = np.array([[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]])
    m = np.eye(4)
    m[:3, :3] = escala * rz @ ry @ rx
    m[:3, 3] = np.asarray(traslacion, dtype=np.float64)
    return m
