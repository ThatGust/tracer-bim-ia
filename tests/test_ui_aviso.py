"""Aviso de costo con las entradas de Plan B y de cámara, sin pantalla."""
from pathlib import Path
import sys

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from tracer.contratos import EventoRanuras
from tracer.core.motor import Motor
from tracer.desafio.cargar import ARCHIVO_JSON
from tracer.desafio.motor_desafio import crear_motor_desafio
from tracer.ui.ventana import VentanaPrincipal


OFICIAL = Path(__file__).resolve().parents[1] / "data" / "desafio3"


@pytest.fixture(params=["demo", "desafio"] if (OFICIAL / ARCHIVO_JSON).is_file() else ["demo"])
def caso(request, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "tracer.visor.visor3d", None)
    monkeypatch.setitem(sys.modules, "tracer.captura.camara", None)
    app = QApplication.instance() or QApplication([])
    if request.param == "desafio":
        motor = crear_motor_desafio(OFICIAL, desde="V01")
        original, nueva = "v01", "v02"
    else:
        motor = Motor(versiones=tmp_path / "versiones.jsonl")
        original, nueva = "normal", "ancha"
    ventana = VentanaPrincipal(motor)
    ventana.show()
    yield ventana, original, nueva
    ventana.close()
    app.processEvents()


def test_aviso_de_costo_al_cambiar_r1(caso):
    ventana, original, nueva = caso
    aviso = ventana._aviso_costo
    costo = aviso.findChild(QLabel, "aviso_costo_directo")
    variacion = aviso.findChild(QLabel, "aviso_variacion")
    cambio = aviso.findChild(QLabel, "aviso_cambio")
    motor = ventana.motor
    cd_antes = motor.presupuesto(ventana.selector_version.currentData()).costo_directo
    assert not aviso.isVisible()

    ventana.botones_ranuras["R1"][nueva].click()
    QApplication.processEvents()
    cd_despues = motor.presupuesto(ventana.selector_version.currentData()).costo_directo
    assert aviso.isVisible()
    assert costo.font().pointSize() >= 34
    assert costo.text() == f"Costo directo  S/ {cd_antes:,.2f} → S/ {cd_antes:,.2f}"
    aviso.animacion.setCurrentTime(1200)
    assert costo.text() == f"Costo directo  S/ {cd_antes:,.2f} → S/ {cd_despues:,.2f}"
    assert variacion.text() == f"▲ +S/ {cd_despues - cd_antes:,.2f}"
    assert cambio.text() == f"R1 · {motor.ranuras['ranuras']['R1']['nombre']} → {nueva.upper()}"

    aviso.animacion.setCurrentTime(5350)
    assert 0 < aviso.graphicsEffect().opacity() < 1
    ventana.botones_ranuras["R1"][nueva].click()
    QApplication.processEvents()
    assert aviso.animacion.currentTime() >= 5350

    motor.aplicar_ranuras(EventoRanuras({"R1": original}, {}, "camara"))
    QApplication.processEvents()
    assert aviso.graphicsEffect().opacity() == 1
    aviso.animacion.setCurrentTime(1200)
    assert costo.text() == f"Costo directo  S/ {cd_despues:,.2f} → S/ {cd_antes:,.2f}"
    assert variacion.text() == f"▼ −S/ {cd_despues - cd_antes:,.2f}"
    aviso.animacion.setCurrentTime(aviso.animacion.duration())
    assert not aviso.isVisible()
