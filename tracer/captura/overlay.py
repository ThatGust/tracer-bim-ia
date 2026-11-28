"""Dibujo sobre el cuadro de cámara (AR nivel 1). Solo dibuja: el texto lo da la UI/motor."""
from __future__ import annotations

import unicodedata

import cv2
import numpy as np

VERDE, GRIS, ROJO, AMARILLO, BLANCO, NEGRO = (60, 200, 60), (160, 160, 160), (40, 40, 230), (0, 210, 255), (255, 255, 255), (0, 0, 0)
# Colores de la etiqueta de variación (BGR): sube = rojo #B42318, baja = verde #1E6B3A.
SUBE, BAJA = (0x18, 0x23, 0xB4), (0x3A, 0x6B, 0x1E)
FUENTE = cv2.FONT_HERSHEY_SIMPLEX
_SUSTITUTOS = {"·": "|", "–": "-", "—": "-", "→": "->", "−": "-", "×": "x"}


def ascii_cv(texto: str) -> str:
    """OpenCV (Hershey) solo dibuja ASCII: quita tildes y cambia símbolos comunes."""
    for k, v in _SUSTITUTOS.items():
        texto = texto.replace(k, v)
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def _triangulo(frame, x: int, y_base: int, lado: int, arriba: bool, color) -> None:
    if arriba:
        pts = [(x, y_base), (x + lado, y_base), (x + lado // 2, y_base - lado)]
    else:
        pts = [(x, y_base - lado), (x + lado, y_base - lado), (x + lado // 2, y_base)]
    cv2.fillPoly(frame, [np.array(pts, dtype=np.int32)], color, cv2.LINE_AA)


def _medir(texto: str, escala: float):
    """(flecha, texto ascii, ancho, alto, alto_texto, grosor, pad, lado_triangulo) del globo."""
    flecha = None
    texto = texto.strip()
    if texto[:1] in ("▲", "▼"):
        flecha, texto = texto[0] == "▲", texto[1:].strip()
    texto = ascii_cv(texto)
    grosor = max(1, round(escala * 2))
    (ancho_t, alto_t), base = cv2.getTextSize(texto, FUENTE, escala, grosor)
    pad = int(8 * escala) + 2
    lado_tri = alto_t if flecha is not None else 0
    ancho = ancho_t + 2 * pad + (lado_tri + pad if flecha is not None else 0)
    return flecha, texto, ancho, alto_t + base + 2 * pad, alto_t, grosor, pad, lado_tri


def _globo(frame, x0: int, y0: int, medidas, color, escala: float) -> tuple[int, int, int, int]:
    """Recuadro semitransparente con borde del color, triángulo opcional y texto. Devuelve la caja."""
    flecha, texto, ancho, alto, alto_t, grosor, pad, lado_tri = medidas
    h, w = frame.shape[:2]
    x1, y1 = x0 + ancho, y0 + alto
    roi = frame[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
    if roi.size:
        roi[:] = cv2.addWeighted(roi, 0.25, np.zeros_like(roi), 0.75, 0)
    cv2.rectangle(frame, (x0, y0), (x1, y1), color, 2, cv2.LINE_AA)
    x_txt, y_txt = x0 + pad, y0 + pad + alto_t
    if flecha is not None:
        _triangulo(frame, x_txt, y_txt, lado_tri, flecha, color)
        x_txt += lado_tri + pad
    cv2.putText(frame, texto, (x_txt, y_txt), FUENTE, escala, BLANCO, grosor, cv2.LINE_AA)
    return x0, y0, x1, y1


def dibujar_etiqueta(frame: np.ndarray, centro_px: tuple[int, int], texto: str,
                     color=VERDE, escala: float = 0.8) -> np.ndarray:
    """Etiqueta tipo globo sobre `centro_px` (centro del marcador). Modifica y devuelve `frame`.

    Un "▲" o "▼" al inicio del texto se dibuja como triángulo (Hershey no tiene esos glifos).
    """
    medidas = _medir(texto, escala)
    ancho, alto = medidas[2], medidas[3]
    h, w = frame.shape[:2]
    cx, cy = int(centro_px[0]), int(centro_px[1])
    x0 = min(max(0, cx - ancho // 2), max(0, w - ancho))
    separacion = int(55 * escala)
    y0 = cy - alto - separacion  # el globo va encima del marcador
    if y0 < 0:
        y0 = min(h - alto, cy + separacion)  # si no cabe, debajo
    x0, y0, x1, y1 = _globo(frame, x0, y0, medidas, color, escala)
    cola = y1 if y0 < cy else y0
    cv2.line(frame, (cx, cy), (min(max(cx, x0), x1), cola), color, 2, cv2.LINE_AA)
    cv2.circle(frame, (cx, cy), 5, color, -1, cv2.LINE_AA)
    return frame


def dibujar_etiqueta_fija(frame: np.ndarray, esquina_px: tuple[int, int], texto: str,
                          color=VERDE, escala: float = 0.8) -> np.ndarray:
    """Misma etiqueta, sin cola, con su esquina superior izquierda en `esquina_px` (pieza no visible)."""
    _globo(frame, int(esquina_px[0]), int(esquina_px[1]), _medir(texto, escala), color, escala)
    return frame


def dibujar_marcadores(frame: np.ndarray, marcadores: dict[int, np.ndarray], colores: dict[int, tuple]) -> None:
    """Contorno + ID de cada marcador. `colores`: {id: color}; los demás en rojo (desconocidos)."""
    for marcador, esq in marcadores.items():
        color = colores.get(marcador, ROJO)
        pts = np.asarray(esq).reshape(-1, 2).astype(np.int32)
        cv2.polylines(frame, [pts], True, color, 2, cv2.LINE_AA)
        x, y = pts.min(axis=0)
        cv2.putText(frame, str(marcador), (int(x), max(15, int(y) - 6)), FUENTE, 0.55, color, 2, cv2.LINE_AA)


def dibujar_base(frame: np.ndarray, homografia: np.ndarray) -> None:
    """Contorno de la base (desde la homografía imagen→base)."""
    base = np.array([[[0, 0]], [[1, 0]], [[1, 1]], [[0, 1]]], dtype=np.float32)
    poligono = cv2.perspectiveTransform(base, np.linalg.inv(homografia)).astype(np.int32)
    cv2.polylines(frame, [poligono], True, AMARILLO, 2, cv2.LINE_AA)


def dibujar_panel(frame: np.ndarray, lineas: list[str], color_texto=BLANCO) -> int:
    """Recuadro negro arriba a la izquierda con líneas de estado. Devuelve su borde inferior (px)."""
    alto_linea = 24
    ancho = max([cv2.getTextSize(ascii_cv(l), FUENTE, 0.55, 1)[0][0] for l in lineas] + [100]) + 20
    abajo = 10 + alto_linea * len(lineas)
    cv2.rectangle(frame, (0, 0), (ancho, abajo), NEGRO, -1)
    for i, linea in enumerate(lineas):
        color = AMARILLO if linea.startswith("AVISO") else (ROJO if linea.startswith("ERROR") else color_texto)
        cv2.putText(frame, ascii_cv(linea), (10, 26 + i * alto_linea), FUENTE, 0.55, color, 1, cv2.LINE_AA)
    return abajo
