"""Contratación por la entrada de la app, con cálculos de referencia en Decimal."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path
import sys

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from tracer.core.motor import Motor
from tracer.desafio.cargar import ARCHIVO_JSON
from tracer.desafio.motor_desafio import crear_motor_desafio
from tracer.ui.ventana import VentanaPrincipal


OFICIAL = Path(__file__).resolve().parents[1] / "data" / "desafio3"
D = Decimal


@pytest.fixture(params=["demo", "desafio"] if (OFICIAL / ARCHIVO_JSON).is_file() else ["demo"])
def ventana(request, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "tracer.visor.visor3d", None)
    monkeypatch.setitem(sys.modules, "tracer.captura.camara", None)
    app = QApplication.instance() or QApplication([])
    motor = crear_motor_desafio(OFICIAL) if request.param == "desafio" else Motor(
        versiones=tmp_path / "versiones.jsonl"
    )
    ventana = VentanaPrincipal(motor)
    ventana.show()
    yield ventana
    ventana.close()
    app.processEvents()


def test_contratacion_desde_cabecera(ventana):
    ventana.boton_contratacion.click()
    dialogo = ventana.dialogo_contratacion
    assert dialogo.isVisible()
    assert dialogo.findChild(QLabel, "ejemplo").text() == "DATOS DE EJEMPLO · maestros y proveedores ficticios"
    assert [dialogo.pestanas.tabText(i) for i in range(2)] == ["Profesionales", "Proveedores"]
    assert dialogo.version == ventana.selector_version.currentData()
    partida = dialogo.partida
    assert partida in ventana.motor.presupuesto(dialogo.version).partidas
    es_desafio = hasattr(ventana.motor, "registros")
    assert partida.item == ("ARQ-001" if es_desafio else "05.01.01")

    maestro = dialogo.resultados_profesionales[0]
    assert dialogo.tabla_profesionales.rowCount() == 5
    assert maestro["nombre"] == "Maestro A"
    assert maestro["hh_m2"] == D(8) / 12
    assert maestro["mano_obra"] == D("28.00")  # 2/3 hh a S/ 24 y S/ 18
    assert maestro["herramientas"] == D("2.33" if es_desafio else "1.40")
    precio = D("86.33" if es_desafio else "88.10")
    assert maestro["precio_unitario"] == precio
    assert maestro["total"] == (partida.metrado * precio).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    assert maestro["diferencia"] == maestro["total"] - partida.parcial
    assert dialogo.tabla_profesionales.item(0, 9).text().startswith("▼ −")
    assert dialogo.tabla_profesionales.item(2, 9).text().startswith("▲ +")
    assert [m["nombre"] for m in dialogo.preseleccion] == ["Maestro A", "Maestro B", "Maestro C"]
    assert dialogo.resultados_profesionales[3]["total"] < maestro["total"]
    dialogo.boton_confirmar_profesionales.click()
    assert dialogo.confirmados_profesionales == ("Maestro A", "Maestro B", "Maestro C")
    assert dialogo.tabla_profesionales.item(0, 0).text() == "✓ Maestro A"

    dialogo.pestanas.setCurrentIndex(1)
    assert dialogo.mapa.isVisible()
    assert not dialogo.mapa.grab().isNull()
    assert dialogo.tabla_proveedores.rowCount() == 4
    proveedor = next(p for p in dialogo.resultados_proveedores if p["nombre"] == "Proveedor A")
    ladrillos = (partida.metrado * 40).to_integral_value(rounding=ROUND_CEILING)
    viajes = (ladrillos / 2800).to_integral_value(rounding=ROUND_CEILING)
    assert dialogo.ladrillos == ladrillos
    assert proveedor["distancia_km"] == D("4.87")
    assert proveedor["viajes"] == viajes
    flete = (D("4.87") * viajes * D("7.50")).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    assert proveedor["flete"] == flete
    assert proveedor["total"] == ladrillos * D("0.94") + flete
    costos = [p["total"] for p in dialogo.resultados_proveedores]
    assert costos == sorted(costos)
    dialogo.boton_confirmar_proveedor.click()
    assert dialogo.proveedor_confirmado == dialogo.resultados_proveedores[0]["nombre"]

    dialogo.close()
    assert ventana.abrir_contratacion() is dialogo
    dialogo.close()
    ventana.selector_version.setCurrentIndex(0)
    otro_dialogo = ventana.abrir_contratacion()
    assert otro_dialogo is not dialogo
    assert otro_dialogo.version == ventana.selector_version.currentData()
    assert not otro_dialogo.confirmados_profesionales
