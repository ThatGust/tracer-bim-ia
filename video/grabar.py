"""Grabación reproducible de las tomas de la app para el video de demostración.

    python video/grabar.py --lista                         # escenas y qué hace cada una
    python video/grabar.py --escena 04_tracer_escaneo      # una toma -> video/tomas/04_tracer_escaneo.mp4
    python video/grabar.py --todas                         # 04, 05 y 06 (las que no necesitan a Miguel)
    python video/grabar.py --escena 03_cargar_escaneo --malla data/escaneos/maqueta.obj   # escaneo real
    python video/grabar.py --escena 05_camara --camara 0   # cámara real: Miguel cambia la pieza 12 por la 13
    python video/grabar.py --escritorio 15 --salida video/tomas/03_puntos.mp4   # graba el escritorio 15 s

Cada toma de la app:
1. Borra el estado de la demo (data/versiones.jsonl y data/plantillas_confirmadas.json): arranca en v3.
2. Abre Tracer maximizado y graba SOLO la ventana con ffmpeg (gdigrab), escalada a 1920×1080 a 30 fps.
3. "Maneja" la app como una persona: mueve el cursor y hace clic en los botones reales (QtTest), con los
   mismos tiempos siempre. Las cifras que salen en pantalla las calcula la app; aquí no se escribe ninguna.
No mover el mouse ni tocar el teclado mientras graba. Las tomas (.mp4) NO van a git (video/.gitignore).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
TOMAS = RAIZ / "video" / "tomas"
FPS = 30
FILTRO = ("scale=1920:1080:force_original_aspect_ratio=decrease,"
          "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x13233A,format=yuv420p")
ESCENAS_APP = ("03_cargar_escaneo", "04_tracer_escaneo", "05_camara", "06_trazabilidad")
DESCRIPCION = {
    "02_escaneo_celular": "MANUAL (Miguel): grabación de pantalla del celular con RealityScan. Ver video/guion.md.",
    "03_cargar_escaneo": "App: Escaneo de obra -> Cargar escaneo con --malla (escaneo real); nube, barra, v4.",
    "04_tracer_escaneo": "App: Escaneo de obra -> Escaneo sintético (demo); nube, barra, v4, filas ▲▼ y giro del visor.",
    "05_camara": "App: Cámara de obra con el video de la maqueta virtual (o --camara 0); etiqueta AR y cian.",
    "06_trazabilidad": "App: parte de la v4 (escaneo sintético aplicado antes de grabar); doble clic en 08.01.01.",
}


def reiniciar_estado() -> None:
    for nombre in ("versiones.jsonl", "plantillas_confirmadas.json"):
        (RAIZ / "data" / nombre).unlink(missing_ok=True)


class Grabador:
    """ffmpeg gdigrab: escritorio completo o una región (en píxeles físicos)."""

    def __init__(self, salida: Path, region: tuple[int, int, int, int] | None = None, fps: int = FPS):
        self.salida, self.region, self.fps = Path(salida), region, fps
        self.proceso: subprocess.Popen | None = None

    def iniciar(self) -> None:
        self.salida.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "gdigrab",
               "-framerate", str(self.fps), "-draw_mouse", "1"]
        if self.region:
            x, y, w, h = self.region
            cmd += ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w - w % 2}x{h - h % 2}"]
        cmd += ["-i", "desktop", "-vf", FILTRO, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-movflags", "+faststart", str(self.salida)]
        self.proceso = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def detener(self) -> None:
        if self.proceso is None:
            return
        try:
            self.proceso.stdin.write(b"q")
            self.proceso.stdin.flush()
            self.proceso.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            self.proceso.kill()
        self.proceso = None


class Guion:
    """Agenda acciones sobre la app en tiempos absolutos (QTimer). Funciona aunque una acción abra un
    menú o diálogo modal, porque los siguientes pasos ya están agendados."""

    def __init__(self):
        self.t = 0  # ms desde el inicio de la grabación

    def esperar(self, ms: int) -> "Guion":
        self.t += ms
        return self

    def hacer(self, fn, ms: int = 0) -> "Guion":
        from PySide6.QtCore import QTimer
        QTimer.singleShot(self.t, fn)
        self.t += ms
        return self

    def mover_a(self, destino, ms: int = 600) -> "Guion":
        """Mueve el cursor suavemente hasta `destino` (widget, QPoint o función que devuelva uno de ellos)."""
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QCursor
        pasos = max(1, ms // 16)

        def empezar():
            objetivo = _punto(destino)
            if objetivo is None:
                return
            inicio = QCursor.pos()
            for i in range(1, pasos + 1):
                f = i / pasos
                f = f * f * (3 - 2 * f)  # suavizado
                x = round(inicio.x() + (objetivo.x() - inicio.x()) * f)
                y = round(inicio.y() + (objetivo.y() - inicio.y()) * f)
                QTimer.singleShot(i * 16, lambda x=x, y=y: QCursor.setPos(x, y))

        QTimer.singleShot(self.t, empezar)
        self.t += ms + 100
        return self

    def clic(self, widget, ms: int = 400) -> "Guion":
        def hacer():
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest
            w = widget() if callable(widget) else widget
            QTest.mouseClick(w, Qt.MouseButton.LeftButton)
        return self.hacer(hacer, ms)


def _punto(destino):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget
    d = destino() if callable(destino) and not isinstance(destino, QWidget) else destino
    if d is None:
        return None
    if isinstance(d, QWidget):
        return d.mapToGlobal(d.rect().center())
    return d if isinstance(d, QPoint) else QPoint(*d)


# --- ayudas sobre la ventana de Tracer ---
def fila_de(v, item: str) -> int | None:
    for r in range(v.tabla.rowCount()):
        if v.tabla.item(r, 0) is not None and v.tabla.item(r, 0).text() == item:
            return r
    return None


def centro_fila(v, item: str):
    def punto():
        r = fila_de(v, item)
        if r is None:
            return None
        celda = v.tabla.item(r, 1)
        v.tabla.scrollToItem(celda)
        rect = v.tabla.visualItemRect(celda)
        return v.tabla.viewport().mapToGlobal(rect.center())
    return punto


def seleccionar(g: Guion, v, item: str, espera: int = 1600) -> None:
    g.mover_a(centro_fila(v, item), 700)
    g.hacer(lambda: fila_de(v, item) is not None and v.tabla.selectRow(fila_de(v, item)), espera)


def menu_escaneo(g: Guion, v, indice: int, accion=None) -> None:
    """Abre el menú de 'Escaneo de obra' y elige la opción `indice` (o ejecuta `accion` en su lugar)."""
    menu = v.boton_escaneo.menu()
    g.mover_a(v.boton_escaneo, 800)
    g.clic(v.boton_escaneo, 700)  # abre el menú (bloquea en un bucle anidado; los pasos siguen agendados)

    def punto_opcion():
        a = menu.actions()[indice]
        return menu.mapToGlobal(menu.actionGeometry(a).center())

    g.mover_a(punto_opcion, 600)

    def elegir():
        a = menu.actions()[indice]
        menu.setActiveAction(a)
        menu.hide()
        (accion or a.trigger)()

    g.hacer(elegir, 300)


def girar_visor(g: Guion, v, grados: float = 50, ms: int = 5000) -> None:
    plotter = getattr(getattr(v, "visor", None), "_plotter", None)
    if plotter is None:
        g.esperar(ms)
        return
    pasos = max(1, ms // 40)
    for _ in range(pasos):
        g.hacer(lambda: (plotter.camera.Azimuth(grados / pasos), plotter.render()), 40)


# --- escenas ---
def escena_escaneo(g: Guion, v, args, real: bool) -> None:
    g.esperar(1200)
    if real:
        ruta = str(Path(args.malla).resolve())
        menu_escaneo(g, v, 1, accion=lambda: v._ejecutar_escaneo(ruta))  # el diálogo de archivo no se graba
    else:
        menu_escaneo(g, v, 0)
    g.esperar(4800)                       # análisis + barra de cobertura animada
    girar_visor(g, v, 60, 5000)           # la nube verde/roja sobre el modelo
    for item in ("08.01.01", "05.01.01", "06.01.01"):
        seleccionar(g, v, item)
    g.mover_a(v.selector_version, 800).esperar(2500)


def escena_camara(g: Guion, v, args) -> None:
    g.esperar(1200)
    g.mover_a(v.boton_camara, 800)
    g.clic(v.boton_camara, args.segundos_camara * 1000)  # el video simulado cambia 12 -> 13 a los 4 s
    g.mover_a(v.boton_camara, 500)
    g.clic(v.boton_camara, 500)                          # apagar: vuelve el visor con la ventana en cian
    girar_visor(g, v, 30, 3000)


def escena_trazabilidad(g: Guion, v, args) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    g.esperar(1200)
    seleccionar(g, v, "08.01.01", 600)

    def doble_clic():
        r = fila_de(v, "08.01.01")
        rect = v.tabla.visualItemRect(v.tabla.item(r, 1))
        QTest.mouseDClick(v.tabla.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                          rect.center())

    def dialogo():
        return next((w for w in QApplication.topLevelWidgets()
                     if w.isVisible() and w.windowTitle() == "Tracer · Trazabilidad de partida"), None)

    def asegurar():
        if dialogo() is None:  # si el doble clic sintético no activó la fila
            v._abrir_trazabilidad_tabla(fila_de(v, "08.01.01"), 0)

    g.hacer(doble_clic, 300).hacer(asegurar, 3500)
    g.mover_a(lambda: getattr(dialogo(), "boton_visor", None), 900)
    g.clic(lambda: dialogo().boton_visor, 3500)


def preparar(escena: str, motor) -> None:
    """Estado previo de la toma (fuera de cámara)."""
    if escena == "06_trazabilidad":
        from tracer.escaneo import flujo  # la misma función que usa el botón: el motor valoriza
        actual = motor.versiones[-1].ranuras
        flujo.aplicar(motor, flujo.analizar_sintetico(motor, {**actual, "R1": "ancha"}).resultado)


def grabar_escena(escena: str, args) -> Path:
    if escena not in ESCENAS_APP:
        raise SystemExit(f"{escena}: {DESCRIPCION.get(escena, 'escena desconocida')}")
    if escena == "03_cargar_escaneo" and not args.malla:
        raise SystemExit("03_cargar_escaneo necesita --malla data/escaneos/<archivo>.obj (con su .puntos.json)")
    reiniciar_estado()
    if escena == "05_camara":
        os.environ["TRACER_CAMARA"] = str(args.camara if args.camara is not None else video_simulador())
    else:
        os.environ.pop("TRACER_CAMARA", None)

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from tracer.core.motor import Motor
    from tracer.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Tracer")
    fuente = QFont()
    fuente.setFamilies(["Inter", "Segoe UI", "DejaVu Sans"])
    app.setFont(fuente)
    motor = Motor()
    preparar(escena, motor)
    v = VentanaPrincipal(motor)
    v.showMaximized()
    salida = Path(args.salida) if args.salida else TOMAS / f"{escena}.mp4"
    estado = {}

    def arrancar():
        v.raise_()
        v.activateWindow()
        grabador = None if args.sin_grabar else Grabador(salida, None if args.escritorio_completo else region(v))
        estado["grabador"] = grabador
        if grabador:
            grabador.iniciar()
        g = Guion().esperar(800)  # ffmpeg tarda un momento en arrancar
        {"03_cargar_escaneo": lambda: escena_escaneo(g, v, args, real=True),
         "04_tracer_escaneo": lambda: escena_escaneo(g, v, args, real=False),
         "05_camara": lambda: escena_camara(g, v, args),
         "06_trazabilidad": lambda: escena_trazabilidad(g, v, args)}[escena]()
        g.esperar(1000).hacer(terminar)
        print(f"Grabando {escena} (~{g.t / 1000:.0f} s). No toques el mouse.", flush=True)

    def terminar():
        if estado.get("grabador"):
            estado["grabador"].detener()
        ultima = motor.versiones[-1]
        abiertas = [w.windowTitle() for w in QApplication.topLevelWidgets() if w.isVisible() and w is not v]
        cd = motor.presupuesto(ultima.version).costo_directo
        print(f"Resumen {escena}: v{ultima.version} ({ultima.fuente}) {ultima.ranuras} · CD {cd:,.2f}"
              f" · ventanas abiertas: {abiertas or '-'}", flush=True)
        for w in QApplication.topLevelWidgets():
            w.close()
        app.quit()

    QTimer.singleShot(2500, arrancar)  # deja que la ventana y el visor terminen de dibujarse
    app.exec()
    if not args.sin_grabar:
        print(f"Listo: {salida}", flush=True)
    return salida


def region(v) -> tuple[int, int, int, int]:
    """Área de contenido de la ventana (sin barra de título) en píxeles físicos, recortada a su pantalla:
    gdigrab trabaja en píxeles físicos y Qt en lógicos (escalado de Windows)."""
    escala = v.screen().devicePixelRatio()
    pantalla = v.screen().geometry()
    esquina = v.mapToGlobal(v.rect().topLeft())
    # Coordenadas lógicas -> físicas respecto del origen de la pantalla de la ventana.
    x0 = pantalla.x() + (esquina.x() - pantalla.x()) * escala
    y0 = pantalla.y() + (esquina.y() - pantalla.y()) * escala
    x1 = min(x0 + v.width() * escala, pantalla.x() + pantalla.width() * escala)
    y1 = min(y0 + v.height() * escala, pantalla.y() + pantalla.height() * escala)
    x0, y0 = max(x0, pantalla.x()), max(y0, pantalla.y())
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


def video_simulador() -> Path:
    ruta = TOMAS / "maqueta_virtual.mp4"
    if not ruta.exists():
        from tracer.captura.simulador import generar_video
        ruta = generar_video(ruta)
    return ruta


def grabar_escritorio(segundos: float, salida: Path) -> None:
    grabador = Grabador(salida)
    print(f"Grabando el escritorio {segundos:.0f} s en {salida}…", flush=True)
    grabador.iniciar()
    try:
        time.sleep(segundos)
    except KeyboardInterrupt:
        pass
    grabador.detener()
    print(f"Listo: {salida}")


def main() -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Graba las tomas de la app para el video de demostración")
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument("--lista", action="store_true")
    modo.add_argument("--escena", choices=sorted(DESCRIPCION))
    modo.add_argument("--todas", action="store_true", help="04, 05 y 06 (no necesitan a Miguel)")
    modo.add_argument("--escritorio", type=float, metavar="SEG", help="grabar el escritorio N segundos")
    ap.add_argument("--malla", help="escaneo real (03_cargar_escaneo)")
    ap.add_argument("--camara", default=None, help="05_camara con cámara real: índice o URL")
    ap.add_argument("--segundos_camara", type=int, default=11, help="tiempo con la cámara encendida")
    ap.add_argument("--salida", help="archivo de salida (por defecto video/tomas/<escena>.mp4)")
    ap.add_argument("--escritorio_completo", action="store_true", help="grabar todo el escritorio, no la ventana")
    ap.add_argument("--sin_grabar", action="store_true", help="ensayo: maneja la app sin grabar")
    args = ap.parse_args()

    if args.lista:
        for k, d in DESCRIPCION.items():
            print(f"{k:20} {d}")
        return 0
    if args.escritorio:
        grabar_escritorio(args.escritorio, Path(args.salida or TOMAS / "escritorio.mp4"))
        return 0
    if args.todas:  # un proceso por toma: estado y Qt limpios
        for escena in ("04_tracer_escaneo", "05_camara", "06_trazabilidad"):
            extra = ["--sin_grabar"] if args.sin_grabar else []
            subprocess.run([sys.executable, __file__, "--escena", escena, *extra], check=True)
        reiniciar_estado()
        return 0
    if args.escena == "05_camara" and args.camara is not None:
        print("Cámara real: cuando se encienda, cambia la pieza 12 por la 13 en la maqueta.", flush=True)
    grabar_escena(args.escena, args)
    reiniciar_estado()
    return 0


if __name__ == "__main__":
    sys.exit(main())
