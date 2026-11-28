"""Aviso superpuesto para proyectar el cambio de costo directo."""
from decimal import Decimal

from PySide6.QtCore import QPropertyAnimation, QSequentialAnimationGroup, Qt, QVariantAnimation
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QVBoxLayout

from tracer.ui.componentes import etiqueta
from tracer.ui.contratacion import soles


class AvisoCosto(QFrame):
    DURACION_CONTEO_MS = 1200

    def __init__(self, cabecera):
        super().__init__(cabecera.parentWidget())
        self._cabecera = cabecera
        self.setObjectName("aviso_costo")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet("""
            QFrame#aviso_costo { background: #13233A; border: 3px solid #E8A33D; border-radius: 10px; }
            QLabel { color: white; font-size: 34pt; font-weight: 700; }
            QLabel#aviso_cambio { font-size: 16pt; font-weight: 500; }
        """)
        distribucion = QVBoxLayout(self)
        distribucion.setContentsMargins(20, 12, 20, 12)
        distribucion.setSpacing(4)
        self._costo = etiqueta(nombre="aviso_costo_directo")
        self._variacion = etiqueta(nombre="aviso_variacion")
        self._cambio = etiqueta(nombre="aviso_cambio")
        for rotulo in (self._costo, self._variacion, self._cambio):
            rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rotulo.setWordWrap(True)
            distribucion.addWidget(rotulo)

        self._opacidad = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacidad)
        self.animacion = QSequentialAnimationGroup(self)
        conteo = QVariantAnimation()
        conteo.setDuration(self.DURACION_CONTEO_MS)
        conteo.setStartValue(0)
        conteo.setEndValue(self.DURACION_CONTEO_MS)
        conteo.valueChanged.connect(self._actualizar_costo)
        self.animacion.addAnimation(conteo)
        self.animacion.addPause(4000)
        fundido = QPropertyAnimation(self._opacidad, b"opacity")
        fundido.setStartValue(1.0)
        fundido.setEndValue(0.0)
        fundido.setDuration(350)
        self.animacion.addAnimation(fundido)
        self.animacion.finished.connect(self.hide)
        self.hide()

    def mostrar(self, cd_antes: Decimal, cd_despues: Decimal, texto: str):
        self.animacion.stop()
        self._cd_antes = cd_antes
        self._delta = cd_despues - cd_antes
        if self._delta > 0:
            signo, color = "▲ +", "#FF6B5E"
        elif self._delta < 0:
            signo, color = "▼ −", "#77E3A1"
        else:
            signo, color = "= ", "white"
        self._variacion.setText(f"{signo}{soles(abs(self._delta))}")
        self._variacion.setStyleSheet(f"color: {color};")
        self._cambio.setText(texto)
        self._opacidad.setOpacity(1.0)
        self.show()
        self.raise_()
        self._actualizar_costo(0)
        self.animacion.start()

    def ubicar(self):
        ancho_central = self.parentWidget().width()
        ancho = min(ancho_central - 32, 1240)
        alto = self.layout().totalHeightForWidth(ancho)
        self.setGeometry((ancho_central - ancho) // 2, self._cabecera.geometry().bottom() + 10, ancho, alto)

    def _actualizar_costo(self, tiempo):
        cd = self._cd_antes + self._delta * tiempo / self.DURACION_CONTEO_MS
        self._costo.setText(f"Costo directo  {soles(self._cd_antes)} → {soles(cd)}")
        self.ubicar()
