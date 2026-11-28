"""Pruebas headless (offscreen) de la visualización del escaneo y la barra de cobertura (D-13)."""
from __future__ import annotations

import os
from pathlib import Path
from time import monotonic

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYVISTA_OFF_SCREEN", "true")

import numpy as np
import pytest
import pyvista as pv
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tracer.visor.cobertura import COLOR_AMBAR, COLOR_AZUL_MARINO, BarraCobertura
from tracer.visor.visor3d import (
    COLOR_ESCANEO_FUERA,
    COLOR_ESCANEO_OK,
    COLOR_ESCANEO_SIN_DATO,
    Visor3D,
    colorear_puntos_escaneo,
)

pv.OFF_SCREEN = True

RUTA_IFC = Path(__file__).resolve().parents[1] / "data" / "vivienda_demo.ifc"


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _rgb(color_hex: str) -> np.ndarray:
    return np.asarray(pv.Color(color_hex).int_rgb, dtype=np.uint8)


def test_colorear_puntos_escaneo_reglas():
    distancias = np.array([0.0, 0.03, -0.02, 0.031, -0.08, np.nan, np.inf])
    colores = colorear_puntos_escaneo(len(distancias), distancias, tolerancia=0.03)

    assert colores.shape == (7, 3)
    assert colores.dtype == np.uint8

    verde = _rgb(COLOR_ESCANEO_OK)
    rojo = _rgb(COLOR_ESCANEO_FUERA)
    gris = _rgb(COLOR_ESCANEO_SIN_DATO)

    assert np.array_equal(colores[0], verde)
    assert np.array_equal(colores[1], verde)
    assert np.array_equal(colores[2], verde)
    assert np.array_equal(colores[3], rojo)
    assert np.array_equal(colores[4], rojo)
    assert np.array_equal(colores[5], gris)
    assert np.array_equal(colores[6], gris)

    sin_datos = colorear_puntos_escaneo(4, None, tolerancia=0.03)
    assert np.all(sin_datos == gris)

    with pytest.raises(ValueError):
        colorear_puntos_escaneo(3, np.array([0.01, 0.02]), tolerancia=0.03)


def test_visor_mostrar_y_ocultar_escaneo():
    app = _app()
    visor = Visor3D(str(RUTA_IFC))
    try:
        assert visor.escaneo_visible is False

        puntos = pv.PolyData(
            np.array(
                [
                    [0.15, 1.0, 1.0],
                    [0.15, 2.0, 1.0],
                    [0.15, 3.0, 1.0],
                    [0.15, 4.0, 1.0],
                ],
                dtype=np.float64,
            )
        )
        distancias = np.array([0.01, 0.05, -0.02, np.nan], dtype=np.float64)

        visor.mostrar_escaneo(puntos, distancias, tolerancia=0.03)

        assert visor.escaneo_visible is True
        assert visor._actor_escaneo is not None
        assert visor._actor_escaneo.GetPickable() == 0
        assert visor._leyenda_escaneo_texto == "Escaneo · tolerancia ±3 cm"
        assert visor._nube_escaneo is not None

        colores = visor._nube_escaneo.point_data["escaneo_rgb"]
        assert np.array_equal(colores[0], _rgb(COLOR_ESCANEO_OK))
        assert np.array_equal(colores[1], _rgb(COLOR_ESCANEO_FUERA))
        assert np.array_equal(colores[2], _rgb(COLOR_ESCANEO_OK))
        assert np.array_equal(colores[3], _rgb(COLOR_ESCANEO_SIN_DATO))

        # Reemplazar escaneo con distancias=None (todos gris) y tolerancia decimal.
        visor.mostrar_escaneo(puntos, None, tolerancia=0.025)
        assert visor.escaneo_visible is True
        assert visor._leyenda_escaneo_texto == "Escaneo · tolerancia ±2.5 cm"
        assert np.all(visor._nube_escaneo.point_data["escaneo_rgb"] == _rgb(COLOR_ESCANEO_SIN_DATO))

        # Ocultar escaneo limpia nube y leyenda (y es idempotente).
        visor.ocultar_escaneo()
        assert visor.escaneo_visible is False
        assert visor._actor_escaneo is None
        assert visor._actor_leyenda_escaneo is None
        assert visor._leyenda_escaneo_texto == ""

        visor.ocultar_escaneo()
        assert visor.escaneo_visible is False
    finally:
        visor.close()
        app.processEvents()


def test_barra_cobertura_set_valor_y_estilo():
    app = _app()
    barra = BarraCobertura()
    try:
        assert COLOR_AMBAR in barra.styleSheet()
        assert COLOR_AZUL_MARINO in barra.styleSheet()

        barra.set_valor(0.82, "17 de 21 elementos")
        assert barra.fraccion == pytest.approx(0.82)
        assert barra.detalle == "17 de 21 elementos"
        assert barra.texto == "Cobertura del escaneo: 82 % · 17 de 21 elementos"
        assert barra.barra.value() == 820

        # Sin detalle omite el separador.
        barra.set_valor(0.5, "")
        assert barra.texto == "Cobertura del escaneo: 50 %"

        # Acota valores fuera de [0, 1].
        barra.set_valor(-0.4, "sin datos")
        assert barra.fraccion == 0.0
        assert barra.texto == "Cobertura del escaneo: 0 % · sin datos"

        barra.set_valor(1.8, "completo")
        assert barra.fraccion == 1.0
        assert barra.texto == "Cobertura del escaneo: 100 % · completo"
    finally:
        barra.close()
        app.processEvents()


def test_barra_cobertura_animar_hasta():
    app = _app()
    barra = BarraCobertura()
    terminada: list[bool] = []
    barra.animacion_terminada.connect(lambda: terminada.append(True))
    try:
        barra.set_valor(0.0, "17 de 21 elementos")
        barra.animar_hasta(0.82, 80)

        limite = monotonic() + 2.0
        while not terminada and monotonic() < limite:
            QTest.qWait(10)

        assert terminada == [True]
        assert barra.fraccion == pytest.approx(0.82)
        assert barra.texto == "Cobertura del escaneo: 82 % · 17 de 21 elementos"

        # Duración 0 aplica de inmediato.
        barra.animar_hasta(0.45, 0, detalle="9 de 20 elementos")
        assert barra.fraccion == pytest.approx(0.45)
        assert barra.texto == "Cobertura del escaneo: 45 % · 9 de 20 elementos"
    finally:
        barra.close()
        app.processEvents()
