"""Flujos de escritorio con el motor real y sin pantalla."""
import os

import pytest
from PySide6.QtWidgets import QApplication

from tracer.core.motor import Motor
from tracer.ui.ventana import VentanaPrincipal

os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    aplicacion = QApplication.instance() or QApplication([])
    ventana = VentanaPrincipal(Motor(versiones=tmp_path / "versiones.jsonl"))
    yield ventana
    ventana.close()
    aplicacion.processEvents()


def test_presupuesto_abre_en_el_contrato(ventana):
    assert ventana.selector_version.currentData() == 3
    assert "48,244.32" in ventana.costo_directo.text()
    assert ventana.tabla.rowCount() == len(ventana.motor.presupuesto(3).partidas)
