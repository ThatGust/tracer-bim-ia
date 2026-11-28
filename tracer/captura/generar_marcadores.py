"""Genera los marcadores ArUco imprimibles (300 dpi) en data/marcadores/.

- Esquinas de la base (IDs de "esquinas" en ranuras.json, 0–3): 4 cm.
- Piezas (IDs de las variantes en ranuras.json, 10–19 en el Desafío 3): 2 cm.
- Un PNG por marcador (con margen blanco y línea de corte) y una hoja A4 (PNG y, si hay
  Pillow, PDF) con una barra de 5 cm para comprobar la escala.

Imprimir al 100 % ("tamaño real", sin "ajustar a la página"), en papel mate.

Uso: python -m tracer.captura.generar_marcadores [--esquinas_cm 4] [--piezas_cm 2] [--salida data/marcadores]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from tracer.captura.deteccion import diccionario, esquinas_de, indice_marcadores
from tracer.captura.overlay import ascii_cv

RAIZ = Path(__file__).resolve().parents[2]
DPI = 300
A4_MM = (210, 297)
MODULOS = 6  # 4×4 bits + 1 de borde negro a cada lado
NOMBRES_ESQUINA = ["esquina arriba-izq", "esquina arriba-der", "esquina abajo-der", "esquina abajo-izq"]


def mm_a_px(mm: float) -> int:
    return round(mm / 25.4 * DPI)


def lado_px(cm: float) -> int:
    """Lado del marcador en px, múltiplo de 6 para que cada módulo tenga bordes nítidos."""
    return max(MODULOS, round(mm_a_px(cm * 10) / MODULOS) * MODULOS)


def _texto(img, texto: str, xy: tuple[int, int], escala: float, color=(0, 0, 0), grosor: int = 2) -> None:
    cv2.putText(img, texto, xy, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def _punteada(img, x0: int, y0: int, x1: int, y1: int, paso: int = 16, color=(170, 170, 170)) -> None:
    for x in range(x0, x1, paso * 2):
        cv2.line(img, (x, y0), (min(x + paso, x1), y0), color, 2)
        cv2.line(img, (x, y1), (min(x + paso, x1), y1), color, 2)
    for y in range(y0, y1, paso * 2):
        cv2.line(img, (x0, y), (x0, min(y + paso, y1)), color, 2)
        cv2.line(img, (x1, y), (x1, min(y + paso, y1)), color, 2)


def tarjeta(marcador: int, cm: float, etiqueta: str) -> np.ndarray:
    """Marcador con margen blanco (zona de silencio), línea de corte y rótulo debajo. BGR."""
    lado = lado_px(cm)
    margen = max(lado // MODULOS, mm_a_px(4))   # al menos un módulo blanco alrededor
    alto_rotulo = mm_a_px(10)
    ancho = lado + 2 * margen
    img = np.full((ancho + alto_rotulo, ancho, 3), 255, np.uint8)
    img[margen:margen + lado, margen:margen + lado] = cv2.cvtColor(
        cv2.aruco.generateImageMarker(diccionario(), marcador, lado, borderBits=1), cv2.COLOR_GRAY2BGR)
    _punteada(img, 1, 1, ancho - 2, ancho - 2)
    escala = 1.4 if cm >= 3 else 1.0
    _texto(img, f"ID {marcador} - {lado / DPI * 2.54:.1f} cm", (8, ancho + mm_a_px(4)), escala, grosor=3)
    _texto(img, ascii_cv(etiqueta)[:24], (8, ancho + mm_a_px(8)), escala * 0.8 if cm >= 3 else 0.6, (90, 90, 90), 2)
    return img


def lista_marcadores(cfg: dict) -> list[tuple[int, str, str]]:
    """[(id, etiqueta, tipo)] con tipo "esquina" o "pieza"."""
    salida = [(i, NOMBRES_ESQUINA[k] if k < 4 else "esquina", "esquina") for k, i in enumerate(esquinas_de(cfg))]
    for marcador, (ranura, variante) in sorted(indice_marcadores(cfg).items()):
        desc = cfg["ranuras"][ranura].get("descripciones", {}).get(variante, "")
        salida.append((marcador, f"{ranura} {variante} {desc}".strip(), "pieza"))
    return salida


def hoja_a4(tarjetas: list[np.ndarray]) -> np.ndarray:
    ancho, alto = mm_a_px(A4_MM[0]), mm_a_px(A4_MM[1])
    hoja = np.full((alto, ancho, 3), 255, np.uint8)
    m = mm_a_px(12)
    _texto(hoja, "Tracer - marcadores ArUco DICT_4X4_50", (m, m + 40), 1.6, grosor=3)
    _texto(hoja, "Imprimir al 100% (tamano real) en papel mate. Recortar por la linea punteada.",
           (m, m + 95), 0.9, (90, 90, 90))
    x, y, alto_fila = m, m + 150, 0
    sep = mm_a_px(6)
    for t in tarjetas:
        h, w = t.shape[:2]
        if x + w > ancho - m:
            x, y, alto_fila = m, y + alto_fila + sep, 0
        if y + h > alto - m - mm_a_px(20):
            raise ValueError("Los marcadores no caben en una hoja A4; reduce el tamaño")
        hoja[y:y + h, x:x + w] = t
        x, alto_fila = x + w + sep, max(alto_fila, h)
    # Barra de calibración de 5 cm al pie.
    yb, x0, x1 = alto - m - mm_a_px(8), m, m + mm_a_px(50)
    cv2.rectangle(hoja, (x0, yb), (x1, yb + 24), (0, 0, 0), -1)
    for i in range(6):
        xi = x0 + mm_a_px(10 * i)
        cv2.line(hoja, (xi, yb - 14), (xi, yb + 24), (0, 0, 0), 3)
    _texto(hoja, "Esta barra debe medir 5 cm.", (x1 + 30, yb + 20), 0.9)
    return hoja


def _guardar_png(ruta: Path, img: np.ndarray) -> None:
    """PNG con 300 dpi en los metadatos si hay Pillow (si no, cv2 sin dpi)."""
    try:
        from PIL import Image
        Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).save(ruta, dpi=(DPI, DPI))
    except ImportError:
        cv2.imwrite(str(ruta), img)


def generar(cfg: dict, salida: Path, esquinas_cm: float = 4.0, piezas_cm: float = 2.0) -> list[Path]:
    salida.mkdir(parents=True, exist_ok=True)
    rutas, tarjetas = [], []
    for marcador, etiqueta, tipo in lista_marcadores(cfg):
        cm = esquinas_cm if tipo == "esquina" else piezas_cm
        t = tarjeta(marcador, cm, etiqueta)
        ruta = salida / f"{tipo}_{marcador:02d}.png"
        _guardar_png(ruta, t)
        rutas.append(ruta)
        tarjetas.append(t)
    hoja = hoja_a4(tarjetas)
    ruta = salida / "hoja_A4.png"
    _guardar_png(ruta, hoja)
    rutas.append(ruta)
    try:
        from PIL import Image
        ruta = salida / "hoja_A4.pdf"
        Image.fromarray(cv2.cvtColor(hoja, cv2.COLOR_BGR2RGB)).save(ruta, "PDF", resolution=DPI)
        rutas.append(ruta)
    except ImportError:
        pass
    return rutas


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera los marcadores ArUco imprimibles")
    ap.add_argument("--ranuras", default=str(RAIZ / "data" / "ranuras.json"))
    ap.add_argument("--desafio", action="store_true", help="marcadores del Desafío 3 (10–19) en data/marcadores/desafio3")
    ap.add_argument("--esquinas_cm", type=float, default=4.0)
    ap.add_argument("--piezas_cm", type=float, default=2.0)
    ap.add_argument("--salida", default=str(RAIZ / "data" / "marcadores"))
    args = ap.parse_args()
    if args.desafio:
        from tracer.captura.simulador import cfg_desafio
        cfg = cfg_desafio()
        if args.salida == str(RAIZ / "data" / "marcadores"):
            args.salida = str(RAIZ / "data" / "marcadores" / "desafio3")
    else:
        cfg = json.loads(Path(args.ranuras).read_text(encoding="utf-8"))
    rutas = generar(cfg, Path(args.salida), args.esquinas_cm, args.piezas_cm)
    print(f"Listo: {len(rutas)} archivos en {args.salida}")
    for r in rutas:
        print(f"  {r.name}")


if __name__ == "__main__":
    main()
