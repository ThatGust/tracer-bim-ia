"""Pruebas headless del visor 3D (sin pantalla: offscreen)."""
from __future__ import annotations

import os
from pathlib import Path
from time import perf_counter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYVISTA_OFF_SCREEN", "true")

import numpy as np
import pytest
import pyvista as pv
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tracer.core import ifc_reader
from tracer.visor.visor3d import COLORES_RESALTADO, Visor3D, _VentanaDemoVisor, cargar_mallas

pv.OFF_SCREEN = True

RUTA_IFC = Path(__file__).resolve().parents[1] / "data" / "vivienda_demo.ifc"


def _elementos_por_nombre():
    return {el.nombre: el for el in ifc_reader.leer(RUTA_IFC)}


def test_cargar_mallas_sin_ventana():
    inicio = perf_counter()
    mallas = cargar_mallas(RUTA_IFC)
    duracion = perf_counter() - inicio

    assert duracion < 3.0, f"La carga del IFC demoró {duracion:.2f}s (límite 3s)"
    assert isinstance(mallas, dict)
    assert len(mallas) > 0

    elementos = ifc_reader.leer(RUTA_IFC)
    por_nombre = {el.nombre: el for el in elementos}

    # Todas las mallas deben ser PolyData válidas con vértices y celdas.
    for guid, malla in mallas.items():
        assert isinstance(guid, str) and guid
        assert isinstance(malla, pv.PolyData)
        assert malla.n_points > 0
        assert malla.n_cells > 0

    # Todos los muros del modelo deben tener malla.
    muros = [el for el in elementos if el.clase == "IfcWall"]
    assert len(muros) >= 5
    for muro in muros:
        assert muro.guid in mallas, f"Falta malla para el muro {muro.nombre}"

    # Ambas variantes de la ventana V-2 (ranura R1) deben existir como mallas independientes.
    v2_normal = por_nombre["Ventana V-2 (sala)"]
    v2_ancha = por_nombre["Ventana V-2 ancha (sala)"]
    assert v2_normal.guid in mallas
    assert v2_ancha.guid in mallas

    # Ambas variantes de piso (ranura R2) deben existir.
    piso_vinilico = por_nombre["Piso (Piso vinílico)"]
    piso_ceramico = por_nombre["Piso (Cerámico 45 × 45)"]
    assert piso_vinilico.guid in mallas
    assert piso_ceramico.guid in mallas

    # No deben incluirse IfcOpeningElement como mallas.
    guids_elementos = {el.guid for el in elementos}
    assert set(mallas.keys()) <= guids_elementos


@pytest.fixture
def visor():
    app = QApplication.instance() or QApplication([])
    widget = Visor3D(str(RUTA_IFC))
    yield widget
    widget.close()
    app.processEvents()


def test_mostrar_estado_alterna_variantes(visor):
    por_nombre = _elementos_por_nombre()
    guid_normal = por_nombre["Ventana V-2 (sala)"].guid
    guid_ancha = por_nombre["Ventana V-2 ancha (sala)"].guid
    guid_vinilico = por_nombre["Piso (Piso vinílico)"].guid
    guid_ceramico = por_nombre["Piso (Cerámico 45 × 45)"].guid
    guid_muro = por_nombre["Muro eje A (1–3)"].guid

    visor.mostrar_estado({"R1": "normal", "R2": "ceramico"})
    assert bool(visor._actores[guid_normal].GetVisibility()) is True
    assert bool(visor._actores[guid_ancha].GetVisibility()) is False
    assert bool(visor._actores[guid_ceramico].GetVisibility()) is True
    assert bool(visor._actores[guid_vinilico].GetVisibility()) is False
    assert bool(visor._actores[guid_muro].GetVisibility()) is True

    # Al cambiar solo R1, se actualiza V-2 y se mantiene el estado activo de R2.
    visor.mostrar_estado({"R1": "ancha"})
    assert bool(visor._actores[guid_normal].GetVisibility()) is False
    assert bool(visor._actores[guid_ancha].GetVisibility()) is True
    assert bool(visor._actores[guid_ceramico].GetVisibility()) is True
    assert bool(visor._actores[guid_vinilico].GetVisibility()) is False


def test_resaltar_modos_y_limpiar(visor):
    por_nombre = _elementos_por_nombre()
    guid_v2 = por_nombre["Ventana V-2 (sala)"].guid
    guid_muro = por_nombre["Muro eje 1 (A–C)"].guid

    color_base_v2 = np.array(pv.Color(visor._estilo_base[guid_v2][0]).float_rgb)

    for modo, hex_esperado in COLORES_RESALTADO.items():
        visor.resaltar([guid_v2], modo)
        color_actual = np.array(visor._actores[guid_v2].GetProperty().GetColor())
        assert np.allclose(color_actual, pv.Color(hex_esperado).float_rgb, atol=1e-2)
        assert visor._resaltados[guid_v2] == modo

    # Al resaltar otro elemento en 'seleccion', limpia el resaltado previo del mismo modo.
    visor.resaltar([guid_v2], "seleccion")
    visor.resaltar([guid_muro], "seleccion")
    assert guid_v2 not in visor._resaltados
    assert visor._resaltados[guid_muro] == "seleccion"

    # Limpiar todos restaura el estilo base.
    visor.resaltar([], "limpiar")
    assert visor._resaltados == {}
    color_restaurado = np.array(visor._actores[guid_v2].GetProperty().GetColor())
    assert np.allclose(color_restaurado, color_base_v2, atol=1e-2)

    with pytest.raises(ValueError):
        visor.resaltar([guid_v2], "modo_desconocido")


def test_encuadrar_y_senal_clic(visor):
    por_nombre = _elementos_por_nombre()
    guid_v2 = por_nombre["Ventana V-2 (sala)"].guid

    # Encuadrar centra el punto focal en la malla y resalta el elemento.
    visor.encuadrar(guid_v2)
    xmin, xmax, ymin, ymax, zmin, zmax = visor._mallas[guid_v2].bounds
    centro_esperado = np.array([(xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0])
    foco_actual = np.array(visor._plotter.camera.focal_point)
    assert np.allclose(foco_actual, centro_esperado, atol=1e-3)
    assert visor._resaltados.get(guid_v2) == "seleccion"

    # Un GlobalId inexistente no debe lanzar error.
    visor.encuadrar("GUID_QUE_NO_EXISTE")

    # El picking sobre un actor emite la señal elemento_clic con el GlobalId correcto.
    recibidos: list[str] = []
    visor.elemento_clic.connect(recibidos.append)
    visor._al_seleccionar_actor(visor._actores[guid_v2])
    assert recibidos == [guid_v2]


def test_ventana_demo_teclas_alternan_r1():
    app = QApplication.instance() or QApplication([])
    por_nombre = _elementos_por_nombre()
    guid_normal = por_nombre["Ventana V-2 (sala)"].guid
    guid_ancha = por_nombre["Ventana V-2 ancha (sala)"].guid

    ventana = _VentanaDemoVisor(RUTA_IFC)
    try:
        assert bool(ventana.visor._actores[guid_normal].GetVisibility()) is True
        assert bool(ventana.visor._actores[guid_ancha].GetVisibility()) is False

        QTest.keyClick(ventana, Qt.Key.Key_2)
        assert bool(ventana.visor._actores[guid_normal].GetVisibility()) is False
        assert bool(ventana.visor._actores[guid_ancha].GetVisibility()) is True

        QTest.keyClick(ventana, Qt.Key.Key_1)
        assert bool(ventana.visor._actores[guid_normal].GetVisibility()) is True
        assert bool(ventana.visor._actores[guid_ancha].GetVisibility()) is False
    finally:
        ventana.close()
        app.processEvents()
