"""Integración D-13: el escaneo sintético desde la ventana crea la v4 y el motor valoriza +531.36."""
import os
import time
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tracer.core.motor import Motor
from tracer.ui.ventana import VentanaPrincipal


def test_escaneo_sintetico_desde_la_ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    motor = Motor(versiones=tmp_path / "versiones.jsonl")
    ventana = VentanaPrincipal(motor)
    ventana._ejecutar_escaneo(None)
    limite = time.time() + 120
    while not ventana.boton_escaneo.isEnabled() and time.time() < limite:
        app.processEvents()
        time.sleep(0.05)
    for _ in range(20):
        app.processEvents()
    assert ventana.boton_escaneo.isEnabled(), "el escaneo no terminó"
    actual = motor.registro.actual
    assert actual.fuente == "escaneo" and actual.ranuras["R1"] == "ancha"
    assert motor.presupuesto().costo_directo == Decimal("48775.68")
    if ventana.barra_cobertura is not None:
        assert ventana.barra_cobertura.isVisibleTo(ventana)
    ventana.close()
