"""Flujos de escritorio con el motor real y sin pantalla."""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tracer.contratos import EventoRanuras
from tracer.core.motor import Motor
from tracer.ui.ventana import VentanaPrincipal

os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "tracer.visor.visor3d", None)
    aplicacion = QApplication.instance() or QApplication([])
    ventana = VentanaPrincipal(Motor(versiones=tmp_path / "versiones.jsonl"))
    yield ventana
    ventana.close()
    aplicacion.processEvents()


def test_presupuesto_abre_en_el_contrato(ventana):
    assert ventana.selector_version.currentData() == 3
    assert "48,244.32" in ventana.costo_directo.text()
    assert ventana.tabla.rowCount() == len(ventana.motor.presupuesto(3).partidas)


def test_plan_b_ventana_ancha_actualiza_presupuesto(ventana):
    ventana.botones_ranuras["R1"]["ancha"].click()
    QApplication.processEvents()

    assert ventana.selector_version.currentData() == 4
    assert "48,775.68" in ventana.costo_directo.text()
    fila = next(f for f in range(ventana.tabla.rowCount()) if ventana.tabla.item(f, 0).text() == "08.01.01")
    assert ventana.tabla.item(fila, 6).text() == "▲ +748.80"
    assert ventana.motor.versiones[-1].fuente == "manual"

    ventana.selector_version.setCurrentIndex(ventana.selector_version.findData(3))
    assert "48,244.32" in ventana.costo_directo.text()
    assert ventana.botones_ranuras["R1"]["ancha"].isChecked()


def test_evento_de_camara_se_entrega_por_el_hilo_qt(ventana):
    with ThreadPoolExecutor(max_workers=1) as ejecutor:
        futuro = ejecutor.submit(ventana.motor.aplicar_ranuras, EventoRanuras({"R1": "ancha"}, {}, "camara"))
        assert futuro.result().version == 4

    assert ventana.selector_version.currentData() == 3
    QApplication.processEvents()
    assert ventana.selector_version.currentData() == 4
    assert "48,775.68" in ventana.costo_directo.text()


def test_informe_abierto_sigue_la_version(ventana):
    ventana.boton_informe.click()
    assert ventana.informe.isVisible()
    ventana.botones_ranuras["R1"]["ancha"].click()

    limite = monotonic() + 2
    while "531.36" not in ventana.informe.explicacion.toPlainText() and monotonic() < limite:
        QTest.qWait(10)

    assert "531.36" in ventana.informe.explicacion.toPlainText()
    assert "plantilla" in ventana.informe.origen.text()
    assert ventana.informe.tabla.rowCount() == 3
    assert "748.80" in ventana.informe.tecnico.toPlainText()


def test_trazabilidad_enlaza_apu_metrado_y_elemento(ventana):
    ventana.botones_ranuras["R1"]["ancha"].click()
    QApplication.processEvents()
    fila = next(f for f in range(ventana.tabla.rowCount()) if ventana.tabla.item(f, 0).text() == "08.01.01")
    ventana.tabla.cellActivated.emit(fila, 0)

    from tracer.ui.trazabilidad import Trazabilidad

    dialogo = ventana.findChild(Trazabilidad)
    assert "748.80" in dialogo.variacion.text()
    assert "520.00" in dialogo.precio.text()
    assert dialogo.insumos.rowCount() == len(ventana.motor.apu("08.01.01").insumos)
    assert dialogo.insumos.item(0, 7).text() == ventana.motor.apu("08.01.01").insumos[0].fuente
    assert "IfcWindow" in dialogo.elemento.text()
    assert dialogo.guid in ventana.diferencias["08.01.01"].guids
    assert not dialogo.boton_visor.isEnabled()
