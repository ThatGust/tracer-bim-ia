"""Widget de barra de cobertura del escaneo de obra (D-13)."""
from __future__ import annotations

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, Qt, QVariantAnimation, Signal
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget

COLOR_AMBAR = "#E8A33D"
COLOR_AZUL_MARINO = "#13233A"
COLOR_PISTA = "#243B59"
COLOR_TEXTO = "#F4F6F9"

_ESCALA_BARRA = 1000

_ESTILO_COBERTURA = f"""
QFrame#panel_cobertura {{
    background: {COLOR_AZUL_MARINO};
    border-radius: 6px;
}}
QLabel#texto_cobertura {{
    color: {COLOR_TEXTO};
    font-size: 13px;
    font-weight: 700;
}}
QProgressBar#barra_cobertura {{
    background: {COLOR_PISTA};
    border: 1px solid #334E70;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
}}
QProgressBar#barra_cobertura::chunk {{
    background: {COLOR_AMBAR};
    border-radius: 4px;
}}
"""


def _acotar_fraccion(fraccion: float) -> float:
    return max(0.0, min(1.0, float(fraccion)))


def formatear_texto_cobertura(fraccion: float, detalle: str = "") -> str:
    """Devuelve el rótulo legible de cobertura, p. ej. 'Cobertura del escaneo: 82 % · 17 de 21 elementos'."""
    porcentaje = round(_acotar_fraccion(fraccion) * 100)
    base = f"Cobertura del escaneo: {porcentaje} %"
    detalle_limpio = detalle.strip()
    return f"{base} · {detalle_limpio}" if detalle_limpio else base


class BarraCobertura(QWidget):
    """Barra de cobertura del escaneo (ámbar #E8A33D sobre azul marino #13233A) con animación suave."""

    animacion_terminada = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._fraccion: float = 0.0
        self._detalle: str = ""

        self.setStyleSheet(_ESTILO_COBERTURA)

        exterior = QVBoxLayout(self)
        exterior.setContentsMargins(0, 0, 0, 0)
        exterior.setSpacing(0)

        self._marco = QFrame(self)
        self._marco.setObjectName("panel_cobertura")
        exterior.addWidget(self._marco)

        interior = QVBoxLayout(self._marco)
        interior.setContentsMargins(12, 8, 12, 8)
        interior.setSpacing(6)

        self.etiqueta = QLabel(self._marco)
        self.etiqueta.setObjectName("texto_cobertura")
        self.etiqueta.setTextFormat(Qt.TextFormat.PlainText)
        interior.addWidget(self.etiqueta)

        self.barra = QProgressBar(self._marco)
        self.barra.setObjectName("barra_cobertura")
        self.barra.setRange(0, _ESCALA_BARRA)
        self.barra.setTextVisible(False)
        interior.addWidget(self.barra)

        self._animacion = QVariantAnimation(self)
        self._animacion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animacion.valueChanged.connect(self._al_actualizar_animacion)
        self._animacion.finished.connect(self.animacion_terminada.emit)

        self._aplicar_fraccion(0.0)

    @property
    def fraccion(self) -> float:
        return self._fraccion

    @property
    def detalle(self) -> str:
        return self._detalle

    @property
    def texto(self) -> str:
        return self.etiqueta.text()

    def _detener_animacion(self) -> None:
        if self._animacion.state() == QAbstractAnimation.State.Running:
            self._animacion.stop()

    def _aplicar_fraccion(self, fraccion: float) -> None:
        valor = _acotar_fraccion(fraccion)
        self._fraccion = valor
        self.barra.setValue(round(valor * _ESCALA_BARRA))
        rotulo = formatear_texto_cobertura(valor, self._detalle)
        self.etiqueta.setText(rotulo)
        self.setAccessibleName(rotulo)
        self.setToolTip(rotulo)

    def _al_actualizar_animacion(self, valor: object) -> None:
        self._aplicar_fraccion(float(valor))

    def set_valor(self, fraccion: float, detalle: str = "") -> None:
        """Fija inmediatamente la cobertura (0.0–1.0) y el texto de detalle."""
        self._detener_animacion()
        self._detalle = detalle
        self._aplicar_fraccion(fraccion)

    def animar_hasta(self, fraccion: float, ms: int = 800, detalle: str | None = None) -> None:
        """Anima suavemente la barra desde su valor actual hasta `fraccion` en `ms` milisegundos."""
        self._detener_animacion()
        if detalle is not None:
            self._detalle = detalle
        destino = _acotar_fraccion(fraccion)
        duracion = max(0, int(ms))
        if duracion == 0:
            self._aplicar_fraccion(destino)
            self.animacion_terminada.emit()
            return
        self._animacion.setStartValue(self._fraccion)
        self._animacion.setEndValue(destino)
        self._animacion.setDuration(duracion)
        self._animacion.start()

    def closeEvent(self, evento) -> None:
        self._detener_animacion()
        super().closeEvent(evento)
