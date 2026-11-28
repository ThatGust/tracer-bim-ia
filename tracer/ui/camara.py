"""Previsualización Qt de los cuadros BGR entregados por Captura."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy


class PanelCamara(QLabel):
    def __init__(self, captura):
        super().__init__()
        self.captura = captura
        self.setObjectName("vista_camara")
        self.setAccessibleName("Vista de la cámara de obra")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.reloj = QTimer(self)
        self.reloj.setInterval(67)
        self.reloj.timeout.connect(self._actualizar_cuadro)

    def iniciar(self):
        self.setText("Esperando señal de la cámara de obra…")
        try:
            self.captura.iniciar()
        except Exception as error:
            self.setText(f"⛔ Error al iniciar la cámara\n{error}")
            return
        self.reloj.start()

    def detener(self):
        self.reloj.stop()
        self.captura.detener()
        self.clear()

    def _actualizar_cuadro(self):
        cuadro = self.captura.ultimo_cuadro()
        if cuadro is None:
            return
        alto, ancho = cuadro.shape[:2]
        imagen = QImage(cuadro.tobytes(), ancho, alto, ancho * 3, QImage.Format.Format_BGR888)
        self.setPixmap(QPixmap.fromImage(imagen).scaled(
            self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        ))
