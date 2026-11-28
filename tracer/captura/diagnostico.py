"""Diagnóstico de la cámara frente a la maqueta real (no toca el motor ni crea versiones).

    python -m tracer.captura.diagnostico                       # webcam 0
    python -m tracer.captura.diagnostico --camara 1            # otra cámara (DroidCam USB suele ser 1 o 2)
    python -m tracer.captura.diagnostico --camara http://192.168.43.1:8080/video
    python -m tracer.captura.diagnostico --esperado R1=v02,R2=v01   # mide aciertos contra lo puesto

En pantalla: FPS, IDs vistos, si la base (0–3) está completa, tamaño en px de cada marcador de
pieza y un AVISO si alguno mide menos de ~20 px. Al cerrar (q / Esc / Ctrl+C) imprime un
resumen: % de cuadros con detección correcta por ranura.

Cómo probar con la maqueta
==========================
1. Marcadores: imprime data/marcadores/hoja_A4.pdf al 100 % ("tamaño real", sin "ajustar a la
   página") en papel MATE; comprueba con una regla que la barra mida 5 cm. Esquinas (4 cm) en las
   4 esquinas de la base: 0 arriba-izq, 1 arriba-der, 2 abajo-der, 3 abajo-izq vistas desde la
   cámara. Cada pieza lleva su marcador (2 cm) plano, mirando a la cámara, sin tapar el borde
   blanco (el margen blanco es parte del marcador).
2. Iluminación: luz difusa y pareja (techo o ventana lateral). Evita reflejos sobre los marcadores
   (papel brillante, mica, foco directo) y sombras fuertes de la propia cámara o del brazo.
3. Cámara: cenital (vista desde arriba) o con poca inclinación (< 30°), fija en un soporte.
   La base debe llenar la mayor parte del cuadro con las 4 esquinas siempre visibles.
4. Resolución y distancia: 1280×720 como mínimo, 1920×1080 si la PC aguanta ≥ 15 FPS.
   Referencia (webcam ~70° de campo): a 1280×720, a 50 cm un marcador de 2 cm mide ~35 px; a
   1 m, ~18 px (demasiado chico). Objetivo: piezas ≥ 30 px; con menos de 20 px sale el AVISO.
   Si sale el aviso, acerca la cámara o sube la resolución (--ancho 1920 --alto 1080).
5. Celular como cámara: app "IP Webcam" (Android) → "Iniciar servidor" → usa la URL que muestra
   más /video, p. ej. --camara http://192.168.43.1:8080/video (PC y celular en la misma red o
   hotspot del celular). Con DroidCam por USB/wifi el celular aparece como cámara 1 o 2.
6. Prueba: con --esperado puesto, deja la maqueta quieta ~30 s → cada ranura debería estar
   ≥ 95 % "correcta". Luego cambia una pieza, pasa la mano por encima y tapa una esquina un
   momento: en la app real el Estabilizador pide 10 cuadros seguidos (≈ 0,5 s a 20 FPS) y tapar
   un marcador NO cambia nada.
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import Counter

import cv2
import numpy as np

from tracer.captura import deteccion, overlay

MIN_PX = 20.0
NO_VISTA, AMBIGUA = "(no vista)", "(ambigua)"


class Diagnostico:
    """Acumula estadísticas cuadro a cuadro. Sin cámara: se le pasan cuadros (sirve para pruebas)."""

    def __init__(self, cfg_ranuras: dict, esperado: dict[str, str] | None = None, min_px: float = MIN_PX):
        self.cfg = cfg_ranuras
        self.esperado = dict(esperado or {})
        desconocidas = {r: v for r, v in self.esperado.items()
                        if v not in cfg_ranuras["ranuras"].get(r, {}).get("variantes", {})}
        if desconocidas:
            raise ValueError(f"--esperado con ranura o variante desconocida: {desconocidas}")
        self.min_px = min_px
        self.indice = deteccion.indice_marcadores(cfg_ranuras)
        self.esquinas = deteccion.esquinas_de(cfg_ranuras)
        self.cuadros = 0
        self.cuadros_base = 0
        self.por_ranura: dict[str, Counter] = {r: Counter() for r in cfg_ranuras["ranuras"]}
        self.tamanos: dict[int, list[float]] = {}
        self._homografia: np.ndarray | None = None

    def procesar(self, cuadro: np.ndarray) -> dict:
        marcadores = deteccion.marcadores_visibles(cuadro)
        h = deteccion.homografia_base(marcadores, self.esquinas)
        base_completa = h is not None
        if base_completa:
            self._homografia = h
        # Variantes vistas por ranura (dentro de la base si se conoce), para distinguir ambigua de no vista.
        vistas: dict[str, set[str]] = {r: set() for r in self.por_ranura}
        tamanos = {}
        for marcador, esq in marcadores.items():
            if marcador not in self.indice:
                continue
            tamanos[marcador] = deteccion.lado_px(esq)
            self.tamanos.setdefault(marcador, []).append(tamanos[marcador])
            if self._homografia is None or deteccion.dentro_de_base(self._homografia, np.asarray(esq).mean(axis=0)):
                ranura, variante = self.indice[marcador]
                vistas[ranura].add(variante)
        resultado = {}
        for ranura, vs in vistas.items():
            resultado[ranura] = NO_VISTA if not vs else (next(iter(vs)) if len(vs) == 1 else AMBIGUA)
            self.por_ranura[ranura][resultado[ranura]] += 1
        self.cuadros += 1
        self.cuadros_base += base_completa
        return {"marcadores": marcadores, "base_completa": base_completa,
                "faltan_esquinas": [i for i in self.esquinas if i not in marcadores],
                "ranuras": resultado, "tamanos": tamanos,
                "chicos": sorted(i for i, px in tamanos.items() if px < self.min_px)}

    def correcta(self, ranura: str, resultado: str) -> bool:
        """Con --esperado: la variante esperada. Sin él: cualquier detección no ambigua."""
        if ranura in self.esperado:
            return resultado == self.esperado[ranura]
        return resultado not in (NO_VISTA, AMBIGUA)

    def porcentaje_correcto(self, ranura: str) -> float:
        conteo = self.por_ranura[ranura]
        total = sum(conteo.values())
        return 100.0 * sum(n for r, n in conteo.items() if self.correcta(ranura, r)) / total if total else 0.0

    def dibujar(self, cuadro: np.ndarray, info: dict, fps: float = 0.0) -> np.ndarray:
        lienzo = cuadro.copy()
        if self._homografia is not None:
            overlay.dibujar_base(lienzo, self._homografia)
        colores = {i: overlay.AMARILLO for i in self.esquinas}
        colores.update({i: (overlay.ROJO if i in info["chicos"] else overlay.VERDE) for i in self.indice})
        overlay.dibujar_marcadores(lienzo, info["marcadores"], colores)
        for marcador, px in info["tamanos"].items():
            x, y = np.asarray(info["marcadores"][marcador]).reshape(-1, 2).max(axis=0).astype(int)
            cv2.putText(lienzo, f"{px:.0f}px", (int(x) + 4, int(y)), overlay.FUENTE, 0.55,
                        colores[marcador], 2, cv2.LINE_AA)
        base = "COMPLETA" if info["base_completa"] else f"incompleta, faltan {info['faltan_esquinas']}"
        lineas = [f"DIAGNOSTICO | {fps:.1f} fps | {lienzo.shape[1]}x{lienzo.shape[0]} | cuadros {self.cuadros}",
                  f"Base (0-3): {base}",
                  f"IDs vistos: {sorted(info['marcadores']) or '-'}"]
        for ranura, res in info["ranuras"].items():
            esperado = f" (esperado {self.esperado[ranura]})" if ranura in self.esperado else ""
            lineas.append(f"{ranura}: {res}{esperado} | correcta {self.porcentaje_correcto(ranura):.0f}%")
        if info["chicos"]:
            lineas.append(f"AVISO marcadores < {self.min_px:.0f}px: {info['chicos']} -> acerca la camara "
                          "o sube la resolucion")
        ajenos = sorted(i for i in info["marcadores"] if i not in self.indice and i not in self.esquinas)
        if ajenos:
            lineas.append(f"AVISO IDs que no estan en ranuras.json: {ajenos}")
        overlay.dibujar_panel(lienzo, lineas)
        return lienzo

    def resumen(self, segundos: float | None = None) -> str:
        out = [f"Resumen del diagnóstico: {self.cuadros} cuadros"
               + (f" en {segundos:.0f} s ({self.cuadros / segundos:.1f} FPS)" if segundos else "")]
        if not self.cuadros:
            return out[0] + " (no llegó ningún cuadro: revisa --camara)"
        out.append(f"  Base completa (0-3): {100 * self.cuadros_base / self.cuadros:.1f} % de los cuadros")
        for ranura, conteo in self.por_ranura.items():
            criterio = f"= {self.esperado[ranura]}" if ranura in self.esperado else "detección sin ambigüedad"
            detalle = ", ".join(f"{k} {100 * n / self.cuadros:.1f} %" for k, n in conteo.most_common())
            out.append(f"  {ranura}: correcta ({criterio}) {self.porcentaje_correcto(ranura):.1f} % · {detalle}")
        for marcador in sorted(self.tamanos):
            px = self.tamanos[marcador]
            aviso = "  <- MUY CHICO" if min(px) < self.min_px else ""
            out.append(f"  Marcador {marcador}: {np.median(px):.0f} px mediana, {min(px):.0f} px mínimo{aviso}")
        faltan = sorted(set(self.indice) - set(self.tamanos))
        if faltan:
            out.append(f"  Marcadores de pieza nunca vistos: {faltan}")
        return "\n".join(out)


def _parsear_esperado(texto: str | None) -> dict[str, str]:
    if not texto:
        return {}
    try:
        return dict(par.split("=", 1) for par in texto.replace(" ", "").split(",") if par)
    except ValueError:
        raise SystemExit("--esperado debe ser como R1=v02,R2=v01") from None


def main() -> None:
    import json
    from pathlib import Path

    from tracer.captura.camara import abrir_camara, es_archivo

    ap = argparse.ArgumentParser(description="Diagnóstico de la cámara con la maqueta")
    ap.add_argument("--camara", default="0", help="índice (0, 1…), URL de cámara IP o archivo de video")
    ap.add_argument("--esperado", help="variantes puestas en la maqueta, p. ej. R1=v02,R2=v01")
    ap.add_argument("--min_px", type=float, default=MIN_PX, help="tamaño mínimo aceptable de un marcador de pieza")
    ap.add_argument("--ancho", type=int, default=1280)
    ap.add_argument("--alto", type=int, default=720)
    ap.add_argument("--segundos", type=float, default=0, help="terminar solo tras N segundos (0 = hasta q/Esc)")
    ap.add_argument("--sin_ventana", action="store_true", help="solo consola (requiere --segundos)")
    ap.add_argument("--ranuras", default=str(Path(__file__).resolve().parents[2] / "data" / "ranuras.json"))
    ap.add_argument("--desafio", action="store_true", help="ranuras del Desafío 3 (R1–R5, marcadores 10–19)")
    args = ap.parse_args()
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    archivo = es_archivo(args.camara)
    if args.sin_ventana and not args.segundos and not archivo:
        ap.error("--sin_ventana necesita --segundos (salvo con un archivo de video)")

    if args.desafio:
        from tracer.captura.simulador import cfg_desafio
        cfg = cfg_desafio()
    else:
        cfg = json.loads(Path(args.ranuras).read_text(encoding="utf-8"))
    diag = Diagnostico(cfg, _parsear_esperado(args.esperado), args.min_px)
    video = abrir_camara(args.camara, args.ancho, args.alto)
    if not video.isOpened():
        raise SystemExit(f"No se pudo abrir la cámara {args.camara!r}. Prueba --camara 1, 2 o la URL del celular.")
    print(f"{'Video' if archivo else 'Cámara'} {args.camara!r} abierto ({int(video.get(cv2.CAP_PROP_FRAME_WIDTH))}x"
          f"{int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))}). q o Esc para terminar.", flush=True)
    ventana = "Tracer - diagnostico (q para salir)"
    if not args.sin_ventana:
        cv2.namedWindow(ventana, cv2.WINDOW_NORMAL)
    # Un video con ventana se muestra a su velocidad real; sin ventana se procesa lo más rápido posible.
    espera_ms = 1
    if archivo and not args.sin_ventana:
        fps_video = video.get(cv2.CAP_PROP_FPS) or 20
        espera_ms = max(1, int(1000 / fps_video) - 5)
    inicio = t0 = time.monotonic()
    fps, cuadros_fps, fallos = 0.0, 0, 0
    try:
        while not args.segundos or time.monotonic() - inicio < args.segundos:
            ok, cuadro = video.read()
            if not ok or cuadro is None:
                if archivo:
                    print("Fin del video.", flush=True)
                    break
                fallos += 1
                if fallos > 50:
                    print("Se perdió la cámara.", flush=True)
                    break
                time.sleep(0.05)
                continue
            fallos = 0
            info = diag.procesar(cuadro)
            cuadros_fps += 1
            if time.monotonic() - t0 >= 1:
                fps, cuadros_fps, t0 = cuadros_fps / (time.monotonic() - t0), 0, time.monotonic()
            if not args.sin_ventana:
                cv2.imshow(ventana, diag.dibujar(cuadro, info, fps))
                if cv2.waitKey(espera_ms) & 0xFF in (ord("q"), 27):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        video.release()
        cv2.destroyAllWindows()
        print(diag.resumen(time.monotonic() - inicio), flush=True)


if __name__ == "__main__":
    main()
