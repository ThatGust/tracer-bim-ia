"""Detección de piezas de la maqueta con ArUco (DICT_4X4_50). Funciones puras: sin cámara ni estado.

    cfg = motor.ranuras                       # o json de data/ranuras.json
    detectar(cuadro, cfg)                     # {"R1": ("ancha", 13), "R2": ("ceramico", 15)}

- El ID del marcador basta para saber ranura y variante (tabla de data/ranuras.json).
- Las esquinas (IDs 0–3: 0 arriba-izq, 1 arriba-der, 2 abajo-der, 3 abajo-izq) no son piezas:
  si se ven las cuatro, solo cuentan las piezas cuyo centro cae dentro de la base
  (así una pieza de repuesto dejada al lado de la maqueta no se cuenta).
- Si en un cuadro se ven dos variantes de la misma ranura dentro de la base, esa ranura
  se omite (cuadro ambiguo); el Estabilizador la trata como "no vista".
"""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

DICCIONARIO = cv2.aruco.DICT_4X4_50
ESQUINAS_POR_DEFECTO = (0, 1, 2, 3)
# Coordenadas normalizadas de la base: (0,0) arriba-izquierda, (1,1) abajo-derecha.
_DESTINO_BASE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
MARGEN_BASE = 0.05  # tolerancia del borde de la base (fracción del lado)


@lru_cache(maxsize=1)
def diccionario() -> cv2.aruco.Dictionary:
    return cv2.aruco.getPredefinedDictionary(DICCIONARIO)


@lru_cache(maxsize=1)
def _detector() -> cv2.aruco.ArucoDetector:
    parametros = cv2.aruco.DetectorParameters()
    parametros.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(diccionario(), parametros)


def indice_marcadores(cfg_ranuras: dict) -> dict[int, tuple[str, str]]:
    """{marcador: (ranura, variante)} a partir de la tabla de ranuras.json."""
    indice: dict[int, tuple[str, str]] = {}
    for ranura, datos in cfg_ranuras["ranuras"].items():
        for variante, marcador in datos["variantes"].items():
            marcador = int(marcador)
            if marcador in indice:
                raise ValueError(f"Marcador {marcador} repetido en ranuras.json")
            indice[marcador] = (ranura, variante)
    return indice


def esquinas_de(cfg_ranuras: dict) -> tuple[int, ...]:
    return tuple(int(i) for i in cfg_ranuras.get("esquinas", ESQUINAS_POR_DEFECTO))


def marcadores_visibles(frame_bgr: np.ndarray) -> dict[int, np.ndarray]:
    """{id: esquinas del marcador (4×2, píxeles)} de todos los ArUco del cuadro."""
    gris = frame_bgr if frame_bgr.ndim == 2 else cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    esquinas, ids, _ = _detector().detectMarkers(gris)
    if ids is None:
        return {}
    return {int(i): e.reshape(4, 2) for i, e in zip(ids.flatten(), esquinas)}


def centro(esquinas: np.ndarray) -> tuple[int, int]:
    x, y = np.asarray(esquinas).reshape(-1, 2).mean(axis=0)
    return int(round(x)), int(round(y))


def lado_px(esquinas: np.ndarray) -> float:
    """Lado promedio del marcador en píxeles (si es muy chico, la cámara está lejos o con poca resolución)."""
    e = np.asarray(esquinas, dtype=np.float32).reshape(4, 2)
    return float(np.linalg.norm(e - np.roll(e, -1, axis=0), axis=1).mean())


def homografia_base(marcadores: dict[int, np.ndarray], ids_esquinas=ESQUINAS_POR_DEFECTO) -> np.ndarray | None:
    """Homografía imagen → base normalizada [0,1]². None si no se ven las cuatro esquinas."""
    if not all(i in marcadores for i in ids_esquinas):
        return None
    origen = np.array([np.asarray(marcadores[i]).mean(axis=0) for i in ids_esquinas], dtype=np.float32)
    return cv2.getPerspectiveTransform(origen, _DESTINO_BASE)


def dentro_de_base(homografia: np.ndarray, punto, margen: float = MARGEN_BASE) -> bool:
    p = cv2.perspectiveTransform(np.asarray(punto, dtype=np.float32).reshape(1, 1, 2), homografia).reshape(2)
    return bool(-margen <= p[0] <= 1 + margen and -margen <= p[1] <= 1 + margen)


def piezas_de(marcadores: dict[int, np.ndarray], cfg_ranuras: dict,
              homografia: np.ndarray | None = None) -> dict[str, tuple[str, int]]:
    """Igual que detectar(), pero a partir de marcadores ya detectados (para no detectar dos veces)."""
    indice = indice_marcadores(cfg_ranuras)
    if homografia is None:
        homografia = homografia_base(marcadores, esquinas_de(cfg_ranuras))
    por_ranura: dict[str, set[tuple[str, int]]] = {}
    for marcador, esq in marcadores.items():
        if marcador not in indice:  # esquinas e IDs ajenos
            continue
        if homografia is not None and not dentro_de_base(homografia, np.asarray(esq).mean(axis=0)):
            continue
        ranura, variante = indice[marcador]
        por_ranura.setdefault(ranura, set()).add((variante, marcador))
    return {r: next(iter(v)) for r, v in por_ranura.items() if len(v) == 1}


def detectar(frame_bgr: np.ndarray, cfg_ranuras: dict,
             homografia: np.ndarray | None = None) -> dict[str, tuple[str, int]]:
    """Devuelve {ranura: (variante, marcador)} para los marcadores de pieza visibles.

    `homografia` (opcional) es la última base buena conocida; si no se pasa y se ven las
    cuatro esquinas, se calcula en este cuadro. Sin base, cuenta todas las piezas visibles.
    """
    return piezas_de(marcadores_visibles(frame_bgr), cfg_ranuras, homografia)
