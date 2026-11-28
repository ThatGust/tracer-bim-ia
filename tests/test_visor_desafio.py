"""Pruebas del visor 3D para el Desafío 3 (mallas_desafio sin archivo IFC)."""
from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYVISTA_OFF_SCREEN", "true")

import numpy as np
import pytest
import pyvista as pv
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tracer.visor import mallas_desafio
from tracer.visor.visor3d import (
    COLOR_MURO_ACABADO_BLANCO,
    COLORES_RESALTADO,
    ESTILO_CLASE,
    Visor3D,
)

pv.OFF_SCREEN = True


def _muestra_v01() -> list[dict]:
    return [
        {
            "id": "C-N1-A1",
            "familia": "Columna",
            "nivel": 1,
            "x1_m": 0.25,
            "y1_m": 0.25,
            "z1_m": 0.0,
            "x2_m": 0.25,
            "y2_m": 0.25,
            "z2_m": 2.8,
            "longitud_m": 0.4,
            "ancho_m": 0.4,
            "altura_m": 2.8,
        },
        {
            "id": "VX-N1-A1-B1",
            "familia": "Viga X",
            "nivel": 1,
            "x1_m": 0.25,
            "y1_m": 0.25,
            "z1_m": 3.0,
            "x2_m": 5.0,
            "y2_m": 0.25,
            "z2_m": 3.0,
            "longitud_m": 4.35,
            "ancho_m": 0.3,
            "altura_m": 0.6,
            "espesor_m": 0.2,
        },
        {
            "id": "VY-N1-A1-A2",
            "familia": "Viga Y",
            "nivel": 1,
            "x1_m": 0.25,
            "y1_m": 0.25,
            "z1_m": 3.0,
            "x2_m": 0.25,
            "y2_m": 6.0,
            "z2_m": 3.0,
            "longitud_m": 5.35,
            "ancho_m": 0.3,
            "altura_m": 0.6,
            "espesor_m": 0.2,
        },
        {
            "id": "L-N1",
            "familia": "Losa",
            "nivel": 1,
            "z1_m": 3.0,
            "longitud_m": 24.0,
            "ancho_m": 15.0,
            "espesor_m": 0.2,
            "area_bruta_m2": 360.0,
            "area_huecos_m2": 17.2,
        },
        {
            "id": "N1-D01-M01",
            "familia": "Muro exterior",
            "nivel": 1,
            "departamento": "D01",
            "longitud_m": 5.0,
            "altura_m": 2.6,
            "espesor_m": 0.15,
        },
        {
            "id": "N1-D01-D01",
            "familia": "Puerta",
            "nivel": 1,
            "departamento": "D01",
            "ancho_m": 0.9,
            "altura_m": 2.1,
            "id_anfitrion": "N1-D01-M01",
        },
        {
            "id": "N1-D01-W01",
            "familia": "Ventana",
            "nivel": 1,
            "departamento": "D01",
            "ancho_m": 1.5,
            "altura_m": 1.2,
            "id_anfitrion": "N1-D01-M01",
        },
        {
            "id": "N1-D01-P01",
            "familia": "Piso sala-comedor",
            "nivel": 1,
            "departamento": "D01",
            "area_bruta_m2": 20.0,
            "material": "Cerámico",
        },
        {
            "id": "N1-D01-E02",
            "familia": "Salida de tomacorriente",
            "nivel": 1,
            "departamento": "D01",
            "cantidad": 8,
        },
    ]


def test_mallas_desafio_geometria_estructura():
    mallas = mallas_desafio(_muestra_v01())

    # Sin coordenadas ni geometría 3D: se omiten tomacorrientes.
    assert "N1-D01-E02" not in mallas

    # Columna C-N1-A1: (0.25, 0.25, 0 -> 2.8) con 0.40 x 0.40.
    col = mallas["C-N1-A1"]
    assert isinstance(col, pv.PolyData) and col.n_cells > 0
    assert np.allclose(col.bounds, [0.05, 0.45, 0.05, 0.45, 0.0, 2.8], atol=1e-6)
    assert str(col.field_data["clase_ifc"][0]) == "IfcColumn"

    # Viga X de eje a eje (0.25 -> 5.0), ancho 0.30, altura - espesor = 0.40, cara superior en z = 3.0.
    vx = mallas["VX-N1-A1-B1"]
    assert np.allclose(vx.bounds, [0.25, 5.0, 0.10, 0.40, 2.6, 3.0], atol=1e-6)
    assert str(vx.field_data["clase_ifc"][0]) == "IfcBeam"

    # Viga Y de eje a eje (0.25 -> 6.0), ancho 0.30, peralte 0.40, cara superior en z = 3.0.
    vy = mallas["VY-N1-A1-A2"]
    assert np.allclose(vy.bounds, [0.10, 0.40, 0.25, 6.0, 2.6, 3.0], atol=1e-6)

    # Losa 15 x 24 m con espesor 0.20, cara superior en z = 3.0, y huecos reales (escalera + ascensor = 17.2 m²).
    losa = mallas["L-N1"]
    assert np.allclose(losa.bounds, [0.0, 15.0, 0.0, 24.0, 2.8, 3.0], atol=1e-6)
    assert str(losa.field_data["clase_ifc"][0]) == "IfcSlab"
    assert np.isclose(losa.volume, (360.0 - 17.2) * 0.2, atol=1e-2)
    # Piso P01 presente con su id para resaltar R2; puerta D01 en el pasadizo interior (nunca fachada exterior).
    assert "N1-D01-P01" in mallas and str(mallas["N1-D01-P01"].field_data["clase_ifc"][0]) == "IfcCovering"
    assert "N1-D01-D01" in mallas and str(mallas["N1-D01-D01"].field_data["clase_ifc"][0]) == "IfcDoor"
    puerta_b = mallas["N1-D01-D01"].bounds
    assert 5.5 < (puerta_b[0] + puerta_b[1]) / 2.0 < 6.1  # pasadizo interior x = 5.80, no fachada x = 0.25
    assert "__cerramiento_N1" in mallas


def test_mallas_desafio_opciones_losas_y_esquematicos():
    elementos = _muestra_v01()

    # Con esquemáticos (por defecto): M01 y W01 existen y W01 queda dentro del tramo de M01.
    con_esq = mallas_desafio(elementos)
    assert "N1-D01-M01" in con_esq and "N1-D01-W01" in con_esq
    muro_b = con_esq["N1-D01-M01"].bounds
    vent_b = con_esq["N1-D01-W01"].bounds
    assert vent_b[2] >= muro_b[2] and vent_b[3] <= muro_b[3]
    assert np.isclose(vent_b[3] - vent_b[2], 1.5, atol=1e-5)
    assert np.isclose(vent_b[5] - vent_b[4], 1.2, atol=1e-5)
    assert str(con_esq["N1-D01-W01"].field_data["clase_ifc"][0]) == "IfcWindow"

    # Sin losas y sin esquemáticos: solo elementos con coordenadas explícitas.
    estricto = mallas_desafio(elementos, incluir_losas=False, incluir_esquematicos=False)
    assert set(estricto.keys()) == {"C-N1-A1", "VX-N1-A1-B1", "VY-N1-A1-A2"}


def test_mallas_desafio_muros_y_ventanas_con_coordenadas_explicitas():
    elementos = [
        {
            "id": "M-COORD",
            "familia": "Muro exterior",
            "x1_m": 1.0,
            "y1_m": 2.0,
            "z1_m": 0.0,
            "x2_m": 6.0,
            "y2_m": 2.0,
            "altura_m": 2.6,
            "espesor_m": 0.2,
        },
        {
            "id": "W-COORD",
            "familia": "Ventana",
            "x1_m": 3.5,
            "y1_m": 2.0,
            "z1_m": 1.0,
            "ancho_m": 1.8,
            "altura_m": 1.5,
        },
    ]
    mallas = mallas_desafio(elementos, incluir_esquematicos=False)
    assert set(mallas.keys()) == {"M-COORD", "W-COORD"}
    assert np.allclose(mallas["M-COORD"].bounds, [1.0, 6.0, 1.9, 2.1, 0.0, 2.6], atol=1e-6)
    assert np.allclose(mallas["W-COORD"].bounds, [2.6, 4.4, 1.89, 2.11, 1.0, 2.5], atol=1e-6)


def test_visor3d_desde_mallas_resaltar_obra_y_actualizar():
    app = QApplication.instance() or QApplication([])
    mallas_v01 = mallas_desafio(_muestra_v01())
    visor = Visor3D.desde_mallas(mallas_v01)
    try:
        assert set(visor._actores.keys()) == set(mallas_v01.keys())

        # Aplica paleta de clases IFC automáticamente desde field_data.
        assert visor._estilo_base["C-N1-A1"] == ESTILO_CLASE["IfcColumn"]
        assert visor._estilo_base["N1-D01-W01"] == ESTILO_CLASE["IfcWindow"]

        # Resaltar en modo "obra" pinta de cian tanto W01 como columnas usando el id del JSON.
        visor.resaltar(["N1-D01-W01", "C-N1-A1"], "obra")
        cian = pv.Color(COLORES_RESALTADO["obra"]).float_rgb
        for guid in ("N1-D01-W01", "C-N1-A1"):
            color = np.array(visor._actores[guid].GetProperty().GetColor())
            assert np.allclose(color, cian, atol=1e-2)
            assert visor._resaltados[guid] == "obra"

        # Encuadrar y clic por guid funcionan sin IFC.
        recibidos: list[str] = []
        visor.elemento_clic.connect(recibidos.append)
        visor.encuadrar("N1-D01-W01")
        visor._al_seleccionar_actor(visor._actores["N1-D01-W01"])
        assert recibidos == ["N1-D01-W01"]

        # Actualizar mallas a V02 (columna 0.45x0.45, ventana 1.80x1.50) conserva el resaltado.
        v02 = _muestra_v01()
        v02[0]["longitud_m"] = 0.45
        v02[0]["ancho_m"] = 0.45
        v02[0]["z2_m"] = 2.75
        w01 = next(e for e in v02 if e["id"] == "N1-D01-W01")
        w01["ancho_m"] = 1.8
        w01["altura_m"] = 1.5
        visor.actualizar_mallas(mallas_desafio(v02))
        assert np.allclose(visor._mallas["C-N1-A1"].bounds, [0.025, 0.475, 0.025, 0.475, 0.0, 2.75], atol=1e-6)
        assert visor._resaltados.get("C-N1-A1") == "obra"
    finally:
        visor.close()
        app.processEvents()


def test_visor3d_navegacion_libre_con_z_fijo():
    app = QApplication.instance() or QApplication([])
    visor = Visor3D.desde_mallas(mallas_desafio(_muestra_v01()))
    try:
        # Estilo terreno (Z vertical fijo) activo cuando el interactor es interactivo.
        if visor._plotter.iren is not None:
            assert "Terrain" in type(visor._plotter.iren.style).__name__

        pos0 = np.array(visor._plotter.camera.position, dtype=np.float64)
        foco0 = np.array(visor._plotter.camera.focal_point, dtype=np.float64)
        vec0 = foco0 - pos0

        # mover_camara traslada cámara y punto focal juntos (sin anclarse al centro) y mantiene Z arriba.
        visor.mover_camara(adelante=2.0, derecha=1.0, arriba=1.5)
        pos1 = np.array(visor._plotter.camera.position, dtype=np.float64)
        foco1 = np.array(visor._plotter.camera.focal_point, dtype=np.float64)
        assert np.allclose(foco1 - pos1, vec0, atol=1e-5)
        assert not np.allclose(foco1, foco0, atol=1e-3)
        assert np.allclose(visor._plotter.camera.up, (0.0, 0.0, 1.0), atol=1e-6)

        # Teclas WASD/QE desplazan libremente sin cerrar el visor (E/Q no disparan salida de VTK).
        z_antes = visor._plotter.camera.position[2]
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_E)
        assert not visor._cerrado
        assert visor._plotter.camera.position[2] > z_antes
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_Q)
        assert not visor._cerrado
        assert np.isclose(visor._plotter.camera.position[2], z_antes, atol=1e-5)

        # R vuelve a centrar la vista general.
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_R)
        assert np.allclose(visor._plotter.camera.up, (0.0, 0.0, 1.0), atol=1e-6)

        # Fases constructivas Gris / Rojo / Blanco (tecla F y API mostrar_fase).
        assert visor.fase_actual == "completo"
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_F)
        assert visor.fase_actual == "gris"
        assert bool(visor._actores["C-N1-A1"].GetVisibility()) is True
        assert bool(visor._actores["N1-D01-M01"].GetVisibility()) is False
        assert bool(visor._actores["N1-D01-W01"].GetVisibility()) is False
        assert bool(visor._actores["N1-D01-P01"].GetVisibility()) is False

        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_F)
        assert visor.fase_actual == "rojo"
        assert bool(visor._actores["C-N1-A1"].GetVisibility()) is True
        assert bool(visor._actores["N1-D01-M01"].GetVisibility()) is True
        assert bool(visor._actores["N1-D01-W01"].GetVisibility()) is False

        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_F)
        assert visor.fase_actual == "blanco"
        assert bool(visor._actores["N1-D01-W01"].GetVisibility()) is True
        assert bool(visor._actores["N1-D01-P01"].GetVisibility()) is True
        color_muro = np.array(visor._actores["N1-D01-M01"].GetProperty().GetColor())
        assert np.allclose(color_muro, pv.Color(COLOR_MURO_ACABADO_BLANCO).float_rgb, atol=1e-2)

        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_F)
        assert visor.fase_actual == "completo"

        # Zoom inteligente: acerca al foco y al estar cerca (<3 m) avanza libremente sin atascarse.
        dist_antes = float(
            np.linalg.norm(
                np.array(visor._plotter.camera.focal_point) - np.array(visor._plotter.camera.position)
            )
        )
        visor.zoom_inteligente(2.0)
        dist_despues = float(
            np.linalg.norm(
                np.array(visor._plotter.camera.focal_point) - np.array(visor._plotter.camera.position)
            )
        )
        assert dist_despues < dist_antes

        # Corte por nivel (tecla P) oculta la losa superior para ver el interior y R lo restaura.
        assert visor.nivel_corte is None
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_P)
        assert visor.nivel_corte == 1
        assert bool(visor._actores["L-N1"].GetVisibility()) is False
        assert bool(visor._actores["N1-D01-P01"].GetVisibility()) is True

        # Vista interior (tecla I) coloca foco corto dentro del edificio a altura de ojos.
        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_I)
        dist_int = float(
            np.linalg.norm(
                np.array(visor._plotter.camera.focal_point) - np.array(visor._plotter.camera.position)
            )
        )
        assert dist_int < 5.0

        QTest.keyClick(visor._plotter.interactor, Qt.Key.Key_R)
        assert visor.nivel_corte is None
        assert bool(visor._actores["L-N1"].GetVisibility()) is True
    finally:
        visor.close()
        app.processEvents()


def test_mallas_desafio_con_json_oficial_si_existe():
    ruta = Path(__file__).resolve().parents[1] / "data" / "desafio3" / "09_Datos_del_Proyecto.json"
    if not ruta.exists():
        pytest.skip("Datos oficiales del Desafío 3 no presentes en data/desafio3/")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    v01 = datos["versiones"]["V01"]
    mallas = mallas_desafio(v01)
    # 80 col + 52 vx + 64 vy + 4 losas + 32 muros + 16 ventanas + 16 puertas + 32 pisos
    # + 4 cerramientos + 4 fachadas N/S + 1 acceso sur + 1 remate azotea = 306.
    assert len(mallas) == 306
    assert "__acceso_sur" in mallas and "__azotea_remate" in mallas
    assert "C-N1-A1" in mallas and "N1-D01-W01" in mallas and "N1-D01-P01" in mallas and "L-N4" in mallas
    estricto = mallas_desafio(v01, incluir_esquematicos=False)
    assert len(estricto) == 200
