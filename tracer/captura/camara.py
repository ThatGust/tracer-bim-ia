"""Captura: la cámara mira la maqueta y avisa al núcleo cuando cambia una pieza (D-09).

    cap = Captura(motor, indice_camara=0)    # 0, 1…, URL de cámara IP (celular) o archivo de video
                                             # sin indice_camara usa la variable TRACER_CAMARA (o 0)
    cap.iniciar()                            # hilo propio
    img = cap.ultimo_cuadro()                # BGR con overlay, para que la UI lo muestre
    cap.detener()

Única salida hacia el núcleo: motor.aplicar_ranuras(EventoRanuras(ranuras, piezas, "camara")).
Sin Qt: `motor.suscribir` avisa desde ESTE hilo; en Qt reenvía con una señal.

AR nivel 1 automática: Captura se suscribe al motor y, con cada versión nueva (de la cámara o
del plan B), dibuja en ultimo_cuadro() la variación neta que da motor.comparar (p. ej.
"▲ +S/ … · Ventana W01 1.80×1.50 m") sobre el marcador de la pieza que cambió durante ~8 s;
si esa pieza no se ve, la etiqueta va arriba a la izquierda. Los montos salen SOLO del motor.

Un archivo de video (p. ej. el de `python -m tracer.captura.simulador --video salida.mp4`) se
reproduce a su velocidad real y se detiene al final, dejando el último cuadro (no se repite,
para no crear versiones en bucle). En la app: $env:TRACER_CAMARA="salida.mp4"; python -m tracer

Prueba manual: python -m tracer.captura.camara [--camara 1]
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from decimal import Decimal

import cv2
import numpy as np

from tracer.captura import deteccion, overlay
from tracer.captura.estabilizador import Estabilizador
from tracer.contratos import EventoRanuras, Version

log = logging.getLogger(__name__)
SEGUNDOS_ETIQUETA = 8.0


def nombre_corto(cfg_ranuras: dict, ranura: str) -> str:
    """"Ventana W01 (16 dptos)" -> "Ventana W01"; nombres largos se quedan en la primera palabra."""
    nombre = cfg_ranuras["ranuras"].get(ranura, {}).get("nombre", ranura).split("(")[0].strip()
    return nombre if len(nombre) <= 16 else nombre.split()[0]


def texto_variante(cfg_ranuras: dict, ranura: str, variante: str) -> str:
    """Descripción legible de una variante ("1.80×1.50 m") si ranuras.json la trae; si no, su clave ("v02")."""
    return cfg_ranuras["ranuras"].get(ranura, {}).get("descripciones", {}).get(variante, variante)


def etiqueta_de_version(motor, version: Version, cfg_ranuras: dict) -> tuple[str, tuple, list[str]] | None:
    """(texto, color BGR, ranuras que cambiaron) para la etiqueta AR de una versión nueva.

    El monto es la suma de variaciones de motor.comparar(anterior, nueva): no se calcula nada aquí.
    None si es la primera versión o ninguna ranura cambió.
    """
    previas = [v for v in motor.versiones if v.version < version.version]
    if not previas:
        return None
    anterior = previas[-1]
    cambiadas = [r for r, var in version.ranuras.items() if anterior.ranuras.get(r) != var]
    if not cambiadas:
        return None
    neto = sum((d.variacion for d in motor.comparar(anterior.version, version.version)), Decimal("0"))
    if neto > 0:
        inicio, color = f"▲ +S/ {neto:,.2f}", overlay.SUBE
    elif neto < 0:
        inicio, color = f"▼ -S/ {-neto:,.2f}", overlay.BAJA
    else:
        inicio, color = "S/ 0.00", overlay.GRIS
    piezas = ", ".join(f"{nombre_corto(cfg_ranuras, r)} {texto_variante(cfg_ranuras, r, version.ranuras[r])}"
                       for r in cambiadas)
    return f"{inicio} · {piezas}", color, cambiadas


def es_archivo(fuente) -> bool:
    """True si la fuente es un archivo de video en disco (no un índice ni una URL)."""
    return isinstance(fuente, (str, os.PathLike)) and not str(fuente).isdigit() and os.path.isfile(fuente)


class LectorUltimoCuadro:
    """Lee una cámara en vivo en su propio hilo y guarda SOLO el último cuadro (de tracer-camara).

    Con cámaras IP (DroidCam, IP Webcam) OpenCV acumula cuadros si el procesamiento va más lento que
    la cámara, y la imagen se queda segundos atrás. Así siempre se procesa lo más reciente.
    Misma interfaz que cv2.VideoCapture (isOpened / read / release / get)."""

    def __init__(self, video):
        self.video = video
        self._cond = threading.Condition()
        self._cuadro, self._numero, self._leido, self._fallo = None, 0, 0, False
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="tracer-lector", daemon=True)
        self._hilo.start()

    def _bucle(self) -> None:
        while not self._parar.is_set():
            ok, cuadro = self.video.read()
            with self._cond:
                if not ok or cuadro is None:
                    self._fallo = True
                    self._cond.notify_all()
                    return
                self._cuadro, self._numero = cuadro, self._numero + 1
                self._cond.notify_all()

    def isOpened(self) -> bool:
        return self.video.isOpened()

    def get(self, prop):
        return self.video.get(prop)

    def read(self, espera: float = 2.0):
        """Devuelve un cuadro más nuevo que el anterior (espera hasta `espera` s); (False, None) si se cayó."""
        with self._cond:
            self._cond.wait_for(lambda: self._numero > self._leido or self._fallo, timeout=espera)
            if self._numero > self._leido:
                self._leido = self._numero
                return True, self._cuadro
            return False, None

    def release(self) -> None:
        self._parar.set()
        self._hilo.join(1.0)
        self.video.release()


def abrir_camara(fuente: int | str, ancho: int = 1280, alto: int = 720):
    """cv2.VideoCapture para un índice (0, 1…) o una URL. En Windows DirectShow abre más rápido."""
    if isinstance(fuente, str) and fuente.isdigit():
        fuente = int(fuente)
    if isinstance(fuente, int):
        cap = cv2.VideoCapture(fuente, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, ancho)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, alto)
    else:
        cap = cv2.VideoCapture(fuente)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


class Captura:
    def __init__(self, motor, indice_camara: int | str | None = None, n: int = 10,
                 abrir: Callable[[], object] | None = None):
        """`indice_camara`: 0, 1…, URL o archivo de video; None = variable TRACER_CAMARA (o 0).
        `abrir` (opcional) devuelve un objeto tipo cv2.VideoCapture (read/release/isOpened); sirve para pruebas."""
        self.motor = motor
        self.cfg = motor.ranuras
        if indice_camara is None:
            indice_camara = os.getenv("TRACER_CAMARA", "").strip() or 0
        self.fuente = indice_camara
        self.archivo = abrir is None and es_archivo(indice_camara)
        self._en_vivo = abrir is None and not self.archivo
        self.fin_video = False
        self._abrir = abrir or (lambda: abrir_camara(indice_camara))
        self._indice = deteccion.indice_marcadores(self.cfg)
        self._esquinas = deteccion.esquinas_de(self.cfg)
        versiones = motor.versiones
        actual = versiones[-1] if versiones else None
        # Parte del estado actual del motor: si la maqueta ya coincide, no se crea versión.
        self.estabilizador = Estabilizador(n, actual.ranuras if actual else None, actual.piezas if actual else None)

        self._candado = threading.Lock()
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self._cuadro: np.ndarray | None = None
        self._homografia: np.ndarray | None = None   # última base buena (si una mano tapa una esquina)
        self._centros: dict[str, tuple[int, int]] = {}  # ranura -> centro en el ÚLTIMO cuadro (para la etiqueta)
        self._etiquetas: dict[str, tuple[str, tuple, float]] = {}  # ranura -> (texto, color, vence)
        self.conectada = False
        self.fps = 0.0
        self.error: str | None = None
        self.ultima_version: Version | None = None
        motor.suscribir(self._al_crear_version)

    # --- ciclo de vida ---
    def iniciar(self) -> "Captura":
        if self._hilo and self._hilo.is_alive():
            if not self._parar.is_set():
                return self
            self._hilo.join(2.0)  # se estaba deteniendo: esperar antes de abrir otra captura
            if self._hilo.is_alive():
                return self  # sigue bloqueado en read(): nunca dos hilos sobre la misma cámara
        self._parar.clear()
        self._hilo = threading.Thread(target=self._bucle, name="tracer-captura", daemon=True)
        self._hilo.start()
        return self

    def detener(self, espera: float = 0.5) -> None:
        # Espera corta para no congelar Qt; si el hilo sigue en read(), se conserva la referencia
        # para que iniciar() no arranque un segundo hilo. El hilo sale solo al volver de read().
        self._parar.set()
        if self._hilo:
            self._hilo.join(espera)
            if not self._hilo.is_alive():
                self._hilo = None

    @property
    def activa(self) -> bool:
        return bool(self._hilo and self._hilo.is_alive())

    # --- para la UI ---
    def ultimo_cuadro(self) -> np.ndarray | None:
        """Último cuadro BGR con overlay (copia), o None si aún no hay cámara."""
        with self._candado:
            return None if self._cuadro is None else self._cuadro.copy()

    def mostrar_etiqueta(self, ranura: str, texto: str, color=overlay.VERDE,
                         segundos: float = SEGUNDOS_ETIQUETA) -> None:
        """Etiqueta AR sobre el marcador de `ranura` durante `segundos` (se llama sola con cada versión nueva)."""
        with self._candado:
            self._etiquetas[ranura] = (texto, color, time.monotonic() + segundos)

    def etiquetas_activas(self) -> dict[str, str]:
        """{ranura: texto} de las etiquetas AR vigentes."""
        ahora = time.monotonic()
        with self._candado:
            return {r: t for r, (t, _, vence) in self._etiquetas.items() if vence > ahora}

    def _al_crear_version(self, version: Version) -> None:
        """Oyente de motor.suscribir (puede llegar desde cualquier hilo). Nunca lanza: no debe romper al motor."""
        try:
            etiqueta = etiqueta_de_version(self.motor, version, self.cfg)
        except Exception:
            log.exception("No se pudo armar la etiqueta AR de la versión %s", version.version)
            return
        if etiqueta is not None:
            texto, color, cambiadas = etiqueta
            self.mostrar_etiqueta(cambiadas[0], texto, color)

    def estado(self) -> dict:
        """Resumen para mostrar: ranuras confirmadas, cambios en espera, cámara y errores."""
        return {"conectada": self.conectada, "fps": round(self.fps, 1), "ranuras": self.estabilizador.ranuras,
                "piezas": self.estabilizador.piezas, "en_espera": self.estabilizador.en_espera(),
                "error": self.error}

    # --- un cuadro (lo usa el hilo; público para pruebas o para alimentar cuadros a mano) ---
    def procesar(self, cuadro: np.ndarray) -> Version | None:
        marcadores = deteccion.marcadores_visibles(cuadro)
        nueva = deteccion.homografia_base(marcadores, self._esquinas)
        if nueva is not None:
            self._homografia = nueva
        detectado = deteccion.piezas_de(marcadores, self.cfg, self._homografia)
        self._centros = {r: deteccion.centro(marcadores[m]) for r, (_, m) in detectado.items()}

        version = None
        antes = self.estabilizador.ranuras
        if self.estabilizador.actualizar(detectado):
            # Solo las ranuras que la cámara acaba de confirmar: el motor conserva el resto, así un
            # cambio hecho con el plan B en otra ranura no se revierte por accidente.
            ranuras = {r: v for r, v in self.estabilizador.ranuras.items() if antes.get(r) != v}
            piezas = {r: m for r, m in self.estabilizador.piezas.items() if r in ranuras}
            evento = EventoRanuras(ranuras, piezas, "camara")
            try:
                version = self.motor.aplicar_ranuras(evento)
                self.error = None
            except Exception as e:  # un oyente de la UI que falla no debe matar la cámara
                self.error = f"aplicar_ranuras: {e}"
                log.exception("Fallo al aplicar ranuras %s", evento)
            if version is not None:
                self.ultima_version = version
                log.info("Versión %s desde cámara: %s", version.version, version.ranuras)

        lienzo = self._dibujar(cuadro, marcadores, detectado)
        with self._candado:
            self._cuadro = lienzo
        return version

    # --- internos ---
    def _dibujar(self, cuadro, marcadores, detectado) -> np.ndarray:
        lienzo = cuadro.copy()
        if self._homografia is not None:
            overlay.dibujar_base(lienzo, self._homografia)
        contados = {m for _, m in detectado.values()}
        colores = {i: overlay.AMARILLO for i in self._esquinas}
        colores.update({m: (overlay.VERDE if m in contados else overlay.GRIS) for m in self._indice})
        overlay.dibujar_marcadores(lienzo, marcadores, colores)

        espera = self.estabilizador.en_espera()
        esquinas = sum(i in marcadores for i in self._esquinas)
        origen = "VIDEO (maqueta virtual)" if self.archivo else "CAMARA (simula escaner de obra)"
        lineas = [f"{origen} | esquinas {esquinas}/4 | {self.fps:.0f} fps"]
        for ranura, datos in self.cfg["ranuras"].items():
            actual = self.estabilizador.ranuras.get(ranura)
            linea = (f"{ranura} {datos.get('nombre', '')}: "
                     f"{texto_variante(self.cfg, ranura, actual) if actual else '-'}")
            if ranura in espera:
                variante, cuenta = espera[ranura]
                linea += f"  -> {texto_variante(self.cfg, ranura, variante)} ({cuenta}/{self.estabilizador.n})"
            lineas.append(linea)
        if self.error:
            lineas.append(f"ERROR {self.error}"[:90])
        abajo = overlay.dibujar_panel(lienzo, lineas)

        ahora = time.monotonic()
        with self._candado:
            self._etiquetas = {r: e for r, e in self._etiquetas.items() if e[2] > ahora}
            etiquetas = dict(self._etiquetas)
        y_fija = abajo + 12
        for ranura, (texto, color, _) in sorted(etiquetas.items()):
            if ranura in self._centros:
                overlay.dibujar_etiqueta(lienzo, self._centros[ranura], texto, color)
            else:  # la pieza no se ve: arriba a la izquierda, bajo el panel
                overlay.dibujar_etiqueta_fija(lienzo, (8, y_fija), texto, color)
                y_fija += 48
        return lienzo

    def _bucle(self) -> None:
        video = None
        cuadros, t0 = 0, time.monotonic()
        periodo, siguiente = 0.0, 0.0  # ritmo de reproducción para archivos de video
        self.fin_video = False
        while not self._parar.is_set():
            if video is None:
                try:
                    video = self._abrir()
                except Exception as e:
                    log.warning("No se pudo abrir la cámara %r: %s", self.fuente, e)
                    video = None
                if video is None or not video.isOpened():
                    if video is not None:
                        video.release()
                    video, self.conectada = None, False
                    self.error = f"sin camara {self.fuente!r}; reintentando"
                    self._parar.wait(2)
                    continue
                self.conectada, self.error = True, None
                if self._en_vivo:  # cámara real o IP: procesar siempre el cuadro más reciente
                    video = LectorUltimoCuadro(video)
                if self.archivo:
                    fps_video = video.get(cv2.CAP_PROP_FPS) or 0
                    periodo = 1 / fps_video if 1 <= fps_video <= 120 else 1 / 20
                    siguiente = time.monotonic()
            if periodo:  # archivo: no ir más rápido que el video
                self._parar.wait(max(0.0, siguiente - time.monotonic()))
                siguiente = max(siguiente + periodo, time.monotonic() - periodo)
            ok, cuadro = video.read()
            if not ok or cuadro is None:
                if self.archivo:  # fin del video: se queda el último cuadro, sin repetir
                    log.info("Fin del video %r", self.fuente)
                    self.fin_video = True
                    break
                log.warning("Se perdió la cámara %r; reintentando", self.fuente)
                video.release()
                video, self.conectada = None, False
                self._parar.wait(1)
                continue
            try:
                self.procesar(cuadro)
            except Exception as e:
                self.error = str(e)
                log.exception("Fallo procesando cuadro")
            cuadros += 1
            dt = time.monotonic() - t0
            if dt >= 1:
                self.fps, cuadros, t0 = cuadros / dt, 0, time.monotonic()
        if video is not None:
            video.release()
        self.conectada = False


def main() -> None:
    import argparse
    import tempfile
    from pathlib import Path

    from tracer.core.motor import Motor

    ap = argparse.ArgumentParser(description="Prueba manual de la captura (ventana OpenCV)")
    ap.add_argument("--camara", default="0", help="índice (0, 1…) o URL de cámara IP")
    ap.add_argument("--n", type=int, default=10, help="cuadros seguidos para confirmar un cambio")
    ap.add_argument("--versiones", default=None,
                    help="versiones.jsonl a usar (por defecto uno temporal, para no tocar data/)")
    args = ap.parse_args()
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")

    versiones = args.versiones or Path(tempfile.mkdtemp(prefix="tracer_")) / "versiones.jsonl"
    motor = Motor(versiones=versiones)
    cap = Captura(motor, args.camara, n=args.n)

    def al_crear(v: Version) -> None:
        etiqueta = etiqueta_de_version(motor, v, motor.ranuras)
        print(f"Versión {v.version} ({v.fuente}): {v.ranuras} piezas={v.piezas} · "
              f"{etiqueta[0] if etiqueta else ''}", flush=True)

    motor.suscribir(al_crear)
    print(f"Versiones en {versiones} · actual v{motor.versiones[-1].version}: {motor.versiones[-1].ranuras}")
    print("q o Esc para salir")
    cap.iniciar()
    ventana = "Tracer - captura (q para salir)"
    cv2.namedWindow(ventana, cv2.WINDOW_NORMAL)
    try:
        while True:
            img = cap.ultimo_cuadro()
            if img is None:
                img = np.zeros((360, 640, 3), np.uint8)
                overlay.dibujar_panel(img, [cap.error or "abriendo camara..."])
            cv2.imshow(ventana, img)
            if cv2.waitKey(30) & 0xFF in (ord("q"), 27):
                break
    except KeyboardInterrupt:
        pass
    finally:
        cap.detener()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
