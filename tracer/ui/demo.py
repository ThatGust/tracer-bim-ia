"""Botón Demo: recorrido automático por lo más resaltante de Tracer + pantalla de referencia del escaneo de obra."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

REF = Path(__file__).parent / "recursos" / "escaneo_ref"
# Imágenes de terceros con licencia libre (créditos en pantalla); no son capturas de Tracer.
DIAPOS = [
    ("captura.jpg", "1 · Se toman fotos de la obra con celular o dron",
     "Foto: «Archaeologists capturing the object», Sasha Bu · CC BY-SA 4.0 · Wikimedia Commons"),
    ("malla.jpg", "2 · La fotogrametría (p. ej. RealityScan) arma la malla 3D",
     "Imagen: «3D Map Render of Humber Lakeshore Campus», LeoTor · CC BY 4.0 · Wikimedia Commons"),
    ("nube.jpg", "3 · Tracer alinea la malla con el modelo BIM y mide cada elemento con tolerancia",
     "Imagen: «3D point cloud statue…», Jorma Palmén · CC BY-SA 4.0 · Wikimedia Commons"),
]


class EscaneoReferencia(QDialog):
    """Cómo entra el escaneo de obra (RealityScan) a Tracer: referencia visual, integración en desarrollo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tracer · Escaneo de obra (RealityScan)")
        self.resize(1100, 760)
        lay = QVBoxLayout(self)
        aviso = QLabel("REFERENCIA · imágenes de terceros · integración con RealityScan en desarrollo")
        aviso.setStyleSheet("font-weight:700; color:#C2410C;")
        self.titulo = QLabel(); self.titulo.setStyleSheet("font-size:22pt; font-weight:700; color:#13233A;")
        self.titulo.setWordWrap(True)
        self.imagen = QLabel(); self.imagen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.credito = QLabel(); self.credito.setStyleSheet("color:#4A5A70;")
        pie = QLabel("En Tracer hoy: escaneo sintético alineado (Umeyama), coloreado por tolerancia y valorizado "
                     "→ menú «Escaneo de obra». Siguiente paso: cargar la malla exportada de RealityScan por fase.")
        pie.setWordWrap(True); pie.setStyleSheet("color:#0F766E; font-weight:600;")
        for w in (aviso, self.titulo, self.imagen, self.credito, pie):
            lay.addWidget(w)
        self.i = -1
        self.siguiente()
        self.reloj = QTimer(self); self.reloj.timeout.connect(self.siguiente); self.reloj.start(4000)

    def siguiente(self):
        self.i = (self.i + 1) % len(DIAPOS)
        archivo, titulo, credito = DIAPOS[self.i]
        self.titulo.setText(titulo)
        self.credito.setText(credito)
        self.imagen.setPixmap(QPixmap(str(REF / archivo)).scaled(1040, 520, Qt.AspectRatioMode.KeepAspectRatio,
                                                                  Qt.TransformationMode.SmoothTransformation))


def iniciar_demo(v):
    """Recorrido automático (~50 s) sobre la ventana principal `v`. Cada paso es una acción real de la app."""
    def cerrar_dialogos():
        for w in v.findChildren(QDialog):
            if w.isVisible():
                w.close()

    def ranura(r, var):
        if r in getattr(v, "botones_ranuras", {}) and var in v.botones_ranuras[r]:
            v.botones_ranuras[r][var].click()

    def informe():
        v._abrir_informe()

    def trazabilidad():
        item = "ARQ-010" if "ARQ-010" in v.partidas else next(iter(v.diferencias), None)
        if item:
            v._abrir_trazabilidad(item, v.informe or v)

    def contratacion(paso):
        if not hasattr(v, "boton_contratacion"):
            return
        if paso == 0:
            v.boton_contratacion.click(); v.dialogo_contratacion.pestanas.setCurrentIndex(0)
        elif paso == 1:
            v.dialogo_contratacion.confirmar_profesionales()
        elif paso == 2:
            v.dialogo_contratacion.pestanas.setCurrentIndex(1)
        else:
            v.dialogo_contratacion.confirmar_proveedor()

    def escaneo():
        cerrar_dialogos()
        EscaneoReferencia(v).show()

    pasos = [(0, lambda: ranura("R1", "v02")), (7000, informe), (13000, trazabilidad), (19000, cerrar_dialogos),
             (19500, lambda: contratacion(0)), (23000, lambda: contratacion(1)), (26000, lambda: contratacion(2)),
             (29500, lambda: contratacion(3)), (33000, escaneo), (46000, cerrar_dialogos)]
    for ms, accion in pasos:
        QTimer.singleShot(ms, accion)
