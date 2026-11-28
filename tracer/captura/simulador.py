"""Maqueta virtual: imágenes tipo cámara cenital con la base, las esquinas 0–3 y una pieza por ranura.

Sirve para probar TODO sin maqueta física ni impresora.

    python -m tracer.captura.simulador --video salida.mp4      # ~10 s: todo v01; a los 4 s R1 pasa a v02; 7–9 s mano sobre R1
    python -m tracer.captura.diagnostico --camara salida.mp4 --esperado R1=v02,R2=v01
    set TRACER_CAMARA=salida.mp4  &&  python -m tracer          # la app usa el video como "cámara de obra"
                                                               # (PowerShell: $env:TRACER_CAMARA="salida.mp4")

    python -m tracer.captura.simulador --ventana               # maqueta en pantalla completa para apuntarle la webcam
        teclas (Desafío 3): 1/2 = R1 ventana W01 v01/v02 · 3/4 = R2 piso P01 · 5/6 = R3 columnas ·
        7/8 = R4 losas · 9/0 = R5 tomacorrientes · h = mano encima de R1 · q/Esc = salir

Las teclas se asignan en el orden de data/ranuras.json (ranura por ranura, variante por variante: 1…9, 0).
"""
from __future__ import annotations

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from tracer.captura.deteccion import diccionario, esquinas_de
from tracer.captura.overlay import ascii_cv

RAIZ = Path(__file__).resolve().parents[2]
ANCHO, ALTO = 1280, 720
BASE = (190, 70, 1090, 650)          # x0, y0, x1, y1 de la base en la imagen (antes de la perspectiva)
LADO_ESQUINA, LADO_PIEZA = 84, 52    # px: proporción 4 cm / 2 cm con algo de margen de resolución
MESA, CARTON, MURO, PISO = (62, 88, 120), (214, 222, 226), (150, 160, 170), (196, 206, 214)
PIEL = (120, 160, 215)


def cargar_cfg(ruta: str | Path | None = None) -> dict:
    return json.loads(Path(ruta or RAIZ / "data" / "ranuras.json").read_text(encoding="utf-8"))


def posiciones_ranuras(cfg: dict) -> dict[str, tuple[int, int]]:
    """Centro de cada ranura dentro de la base, en una grilla de hasta 3 columnas (en el orden de ranuras.json),
    lejos de las esquinas."""
    x0, y0, x1, y1 = BASE
    ranuras = list(cfg["ranuras"])
    columnas = min(3, max(1, len(ranuras)))
    filas = -(-len(ranuras) // columnas)
    xs = [0.5] if columnas == 1 else [0.22 + 0.56 * c / (columnas - 1) for c in range(columnas)]
    ys = [0.5] if filas == 1 else [0.33 + 0.36 * f / (filas - 1) for f in range(filas)]
    return {r: (x0 + int(xs[i % columnas] * (x1 - x0)), y0 + int(ys[i // columnas] * (y1 - y0)))
            for i, r in enumerate(ranuras)}


def _pegar_marcador(img: np.ndarray, marcador: int, centro: tuple[int, int], lado: int) -> None:
    m = cv2.aruco.generateImageMarker(diccionario(), marcador, lado, borderBits=1)
    borde = max(6, lado // 5)  # margen blanco (zona de silencio)
    m = cv2.copyMakeBorder(m, borde, borde, borde, borde, cv2.BORDER_CONSTANT, value=255)
    h = m.shape[0]
    x, y = centro[0] - h // 2, centro[1] - h // 2
    img[y:y + h, x:x + h] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)


def _texto(img, texto, xy, escala=0.6, color=(40, 40, 40), grosor=1):
    cv2.putText(img, texto, xy, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def plano(cfg: dict, estado: dict[str, str], tapar: set[str] = frozenset(), ayuda: str = "") -> np.ndarray:
    """Vista cenital ideal (sin perspectiva ni ruido). `estado`: {ranura: variante}; las ranuras que
    no están en `estado` quedan vacías; las de `tapar` llevan una "mano" encima."""
    img = np.full((ALTO, ANCHO, 3), MESA, np.uint8)
    x0, y0, x1, y1 = BASE
    cv2.rectangle(img, (x0, y0), (x1, y1), CARTON, -1)
    # Planta simple: muros perimetrales y piso (las piezas de cada ranura van en una grilla adentro).
    m = 70
    cv2.rectangle(img, (x0 + m, y0 + m), (x1 - m, y1 - m), PISO, -1)
    cv2.rectangle(img, (x0 + m, y0 + m), (x1 - m, y1 - m), MURO, 14)
    _texto(img, "DATOS DE EJEMPLO - maqueta virtual (Desafio 3)", (x0 + 120, y1 - m - 12), 0.55, (90, 90, 90))

    esquinas = esquinas_de(cfg)
    pos_esq = [(x0 + 50, y0 + 50), (x1 - 50, y0 + 50), (x1 - 50, y1 - 50), (x0 + 50, y1 - 50)]
    for marcador, centro in zip(esquinas, pos_esq):
        _pegar_marcador(img, marcador, centro, LADO_ESQUINA)

    for ranura, centro in posiciones_ranuras(cfg).items():
        datos = cfg["ranuras"][ranura]
        nombre = ascii_cv(f"{ranura} {datos.get('nombre', ranura).split('(')[0].strip()}")[:22]
        _texto(img, nombre, (centro[0] - 4 * len(nombre), centro[1] - 46), 0.45, (70, 70, 70))
        variante = estado.get(ranura)
        if variante is not None:
            _pegar_marcador(img, int(datos["variantes"][variante]), centro, LADO_PIEZA)
            desc = ascii_cv(f"{variante} {datos.get('descripciones', {}).get(variante, '')}".strip())[:22]
            _texto(img, desc, (centro[0] - 4 * len(desc), centro[1] + 56), 0.45, (70, 70, 70))
        else:
            cv2.rectangle(img, (centro[0] - 30, centro[1] - 30), (centro[0] + 30, centro[1] + 30), MURO, 2)
        if ranura in tapar:
            cv2.ellipse(img, (centro[0] + 10, centro[1] + 25), (70, 48), -20, 0, 360, PIEL, -1, cv2.LINE_AA)
            for k in range(4):  # dedos
                cv2.ellipse(img, (centro[0] - 40 + 22 * k, centro[1] - 25), (11, 34), 0, 0, 360, PIEL, -1, cv2.LINE_AA)
    if ayuda:
        for i, linea in enumerate(ayuda.splitlines()):
            _texto(img, linea, (10, 22 + 22 * i), 0.55, (235, 235, 235))
    return img


def camara(img: np.ndarray, t: float = 0.0, semilla: int = 0, perspectiva: float = 1.0,
           ruido: float = 6.0) -> np.ndarray:
    """Le da aspecto de cámara real: perspectiva leve (con un temblor lento según `t`), desenfoque,
    viñeteado y ruido."""
    h, w = img.shape[:2]
    rng = np.random.default_rng(semilla)
    origen = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    temblor = 3 * np.sin(2 * np.pi * 0.3 * t)
    destino = origen + perspectiva * np.float32([[40 + temblor, 22], [-28, 8 - temblor], [-8, -6], [18, -26 + temblor]])
    salida = cv2.warpPerspective(img, cv2.getPerspectiveTransform(origen, destino), (w, h),
                                 borderMode=cv2.BORDER_REPLICATE)
    salida = cv2.GaussianBlur(salida, (3, 3), 0.8)
    salida = salida.astype(np.float32) * _vineta(h, w)
    if ruido:
        salida += rng.standard_normal(salida.shape, dtype=np.float32) * ruido
    return np.clip(salida, 0, 255).astype(np.uint8)


@lru_cache(maxsize=4)
def _vineta(h: int, w: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return (1 - 0.125 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2))[..., None]


def estado_inicial(cfg: dict) -> dict[str, str]:
    """Punto de partida de la maqueta: la primera variante de cada ranura (v01 en el Desafío 3) y, si
    data/versiones_inicial.jsonl trae un estado válido para estas ranuras (demo: contrato v3), ese estado."""
    estado = {r: next(iter(d["variantes"])) for r, d in cfg["ranuras"].items()}
    ruta = RAIZ / "data" / "versiones_inicial.jsonl"
    if ruta.exists():
        lineas = [ln for ln in ruta.read_text(encoding="utf-8").splitlines() if ln.strip()]
        contrato = json.loads(lineas[-1]).get("ranuras", {}) if lineas else {}
        validas = {r: v for r, v in contrato.items() if v in cfg["ranuras"].get(r, {}).get("variantes", {})}
        if len(validas) == len(contrato):  # solo si encaja entero con esta configuración
            estado.update(validas)
    return estado


def cfg_desafio() -> dict:
    """Ranuras FÍSICAS del Desafío 3 (R1–R5, marcadores 10–19; sin R6, que es un precio), desde MotorDesafio."""
    from tracer.desafio.motor_desafio import CAMBIOS, ESQUINAS
    return {"esquinas": list(ESQUINAS),
            "ranuras": {k: {c: v[c] for c in ("nombre", "variantes", "descripciones")}
                        for k, v in CAMBIOS.items() if v["campos"]}}


def linea_tiempo_demo(t: float, cfg: dict) -> tuple[dict[str, str], set[str]]:
    """Guion del video: 0–4 s todo v01; a los 4 s la primera ranura (R1, ventana W01) pasa a su segunda
    variante (v02); de 7 a 9 s una mano la tapa (no debe cambiar nada)."""
    estado = estado_inicial(cfg)
    primera = next(iter(cfg["ranuras"]))
    if t >= 4:
        estado[primera] = list(cfg["ranuras"][primera]["variantes"])[-1]
    return estado, ({primera} if 7 <= t < 9 else set())


def generar_video(ruta: str | Path, cfg: dict | None = None, segundos: float = 10.0, fps: int = 20,
                  guion=linea_tiempo_demo) -> Path:
    """Escribe el video de la maqueta virtual. .mp4 (mp4v); si el códec no está, cae a .avi (MJPG)."""
    cfg = cfg or cargar_cfg()
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    escritor = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"mp4v"), fps, (ANCHO, ALTO))
    if not escritor.isOpened():
        ruta = ruta.with_suffix(".avi")
        escritor = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"MJPG"), fps, (ANCHO, ALTO))
    if not escritor.isOpened():
        raise RuntimeError(f"No se pudo crear el video {ruta}")
    try:
        for i in range(int(segundos * fps)):
            t = i / fps
            estado, tapar = guion(t, cfg)
            escritor.write(camara(plano(cfg, estado, tapar), t, semilla=i))
    finally:
        escritor.release()
    return ruta


def teclas(cfg: dict) -> dict[int, tuple[str, str]]:
    """{código de tecla: (ranura, variante)}: '1'…'9' y '0' (10 variantes) en el orden de ranuras.json."""
    pares = [(r, v) for r, d in cfg["ranuras"].items() for v in d["variantes"]]
    return {ord("1234567890"[i]): par for i, par in enumerate(pares[:10])}


def ventana(cfg: dict | None = None, pantalla_completa: bool = True) -> None:
    """Muestra la maqueta virtual en una ventana para apuntarle la webcam real."""
    cfg = cfg or cargar_cfg()
    mapa = teclas(cfg)
    estado = estado_inicial(cfg)  # el proyecto original (V01)
    primera = next(iter(cfg["ranuras"]))
    tapar: set[str] = set()
    pares = [f"{chr(k)}={r} {v}" for k, (r, v) in mapa.items()]
    ayuda = "  ".join(pares[:6]) + "\n" + "  ".join(pares[6:]) + f"  h=mano sobre {primera}  q=salir"
    nombre = "Tracer - maqueta virtual (q para salir)"
    cv2.namedWindow(nombre, cv2.WINDOW_NORMAL)
    if pantalla_completa:
        cv2.setWindowProperty(nombre, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    while True:
        cv2.imshow(nombre, plano(cfg, estado, tapar, ayuda))
        tecla = cv2.waitKey(50) & 0xFF
        if tecla in (ord("q"), 27):
            break
        if tecla in mapa:
            ranura, variante = mapa[tecla]
            estado[ranura] = variante
            print(f"{ranura} -> {variante}", flush=True)
        elif tecla == ord("h"):
            tapar ^= {primera}
            print(f"mano sobre {primera}: {'sí' if tapar else 'no'}", flush=True)
        if cv2.getWindowProperty(nombre, cv2.WND_PROP_VISIBLE) < 1:
            break
    cv2.destroyAllWindows()


def main() -> None:
    ap = argparse.ArgumentParser(description="Maqueta virtual para probar la captura sin maqueta física")
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument("--video", help="ruta del video a generar, p. ej. salida.mp4")
    modo.add_argument("--ventana", action="store_true", help="maqueta en pantalla completa (teclas 1-4, h, q)")
    ap.add_argument("--segundos", type=float, default=10.0)
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--en_ventana", action="store_true", help="con --ventana: no usar pantalla completa")
    ap.add_argument("--ranuras", default=None, help="ranuras.json (por defecto data/ranuras.json)")
    ap.add_argument("--desafio", action="store_true", help="maqueta con las ranuras del Desafío 3 (R1–R5)")
    args = ap.parse_args()
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    cfg = cfg_desafio() if args.desafio else cargar_cfg(args.ranuras)
    if args.ventana:
        ventana(cfg, pantalla_completa=not args.en_ventana)
        return
    ruta = generar_video(args.video, cfg, args.segundos, args.fps)
    print(f"Listo: {ruta} ({args.segundos:.0f} s a {args.fps} fps)")
    print("Guion: 0-4 s todo v01 | 4 s R1 (ventana W01) pasa a v02 | 7-9 s mano sobre la ventana")
    print(f"Probar: python -m tracer.captura.diagnostico --camara {ruta} --esperado R1=v02,R2=v01")


if __name__ == "__main__":
    main()
