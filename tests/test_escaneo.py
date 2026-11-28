"""Escaneo de obra (D-13) sin cámara ni celular: escaneo sintético desde el IFC."""
from decimal import Decimal

import numpy as np
import pyvista as pv
import pytest

from tracer.core import ifc_reader
from tracer.core.motor import DATA, Motor
from tracer.escaneo import comparacion, flujo, geometria, sintetico
from tracer.escaneo.alineacion import alinear, aplicar, similitud
from tracer.escaneo.puntos import Marcador

IFC = DATA / "vivienda_demo.ifc"
CONTRATO = {"R1": "normal", "R2": "ceramico"}


@pytest.fixture(scope="module")
def mallas():
    return sintetico._mallas_ifc(IFC)


@pytest.fixture(scope="module")
def elementos():
    return ifc_reader.leer(IFC)


@pytest.fixture
def motor(tmp_path):
    return Motor(versiones=tmp_path / "versiones.jsonl")


def alineado(nube, mallas):
    m, escala, error = alinear(nube.field_data["puntos_control"], geometria.puntos_control_modelo(mallas))
    return aplicar(m, nube.points), escala, error


# --- alineación ---
def test_umeyama_recupera_similitud_exacta():
    rng = np.random.default_rng(3)
    modelo = rng.uniform(0, 10, (6, 3))
    m = similitud(1 / 50, (0.3, -1.1, 2.0), (1.5, -0.2, 0.7))
    escaneo = aplicar(m, modelo)
    matriz, escala, error = alinear(escaneo, modelo)
    assert escala == pytest.approx(50, rel=1e-9) and error < 1e-9
    assert np.allclose(aplicar(matriz, escaneo), modelo)


def test_umeyama_errores():
    with pytest.raises(ValueError):
        alinear(np.zeros((2, 3)), np.zeros((2, 3)))
    with pytest.raises(ValueError):
        alinear(np.zeros((4, 3)), np.ones((4, 3)))  # puntos del escaneo coincidentes


def test_alineacion_del_sintetico_escala_50_error_menor_1cm(mallas):
    nube = sintetico.generar(IFC, CONTRATO, mallas=mallas)
    _, escala, error = alineado(nube, mallas)
    assert escala == pytest.approx(50, rel=0.01) and error < 0.01


# --- sintético + comparación ---
@pytest.mark.parametrize("r1", ["ancha", "normal"])
@pytest.mark.parametrize("semilla", [0, 1, 2])
def test_detecta_variante_de_r1(r1, semilla, mallas, elementos):
    nube = sintetico.generar(IFC, {"R1": r1, "R2": "ceramico"}, semilla=semilla, mallas=mallas)
    puntos, escala, error = alineado(nube, mallas)
    r = comparacion.comparar(puntos, mallas, elementos, CONTRATO, escala=escala, error_alineacion=error)
    # R2 (dos acabados con la misma geometría) no se puede ver: no se informa.
    assert r.ranuras_detectadas == {"R1": r1}


def test_cobertura_y_desviacion(mallas, elementos):
    con_huecos = sintetico.generar(IFC, {"R1": "ancha", "R2": "ceramico"}, huecos=0.15, mallas=mallas)
    sin_huecos = sintetico.generar(IFC, {"R1": "ancha", "R2": "ceramico"}, huecos=0.0, mallas=mallas)
    r_h = comparacion.comparar(alineado(con_huecos, mallas)[0], mallas, elementos, CONTRATO)
    r_0 = comparacion.comparar(alineado(sin_huecos, mallas)[0], mallas, elementos, CONTRATO)
    assert 0.3 < r_h.cobertura_total < 1
    assert r_h.cobertura_total < r_0.cobertura_total
    por_guid = {e.guid: e for e in r_0.elementos}
    nombres = {e.guid: e for e in elementos}
    ancha = next(g for g, e in nombres.items() if e.ranura == "R1" and e.variante == "ancha")
    normal = next(g for g, e in nombres.items() if e.ranura == "R1" and e.variante == "normal")
    # Se evalúa el estado construido: la ventana ancha está, la normal no se espera.
    assert ancha in por_guid and normal not in por_guid
    assert por_guid[ancha].presente and por_guid[ancha].dentro_tolerancia and por_guid[ancha].cobertura > 0.9
    losa = next(g for g, e in nombres.items() if e.clase == "IfcSlab")
    assert not por_guid[losa].presente and por_guid[losa].cobertura < 0.2  # la maqueta no tiene techo
    medidos = [e.desviacion_media for e in r_0.elementos if e.desviacion_media is not None]
    assert max(medidos) < 0.03


def test_escaneo_desplazado_queda_fuera_de_tolerancia(mallas, elementos):
    nube = sintetico.generar(IFC, CONTRATO, huecos=0.0, mallas=mallas)
    # 8 cm de error sistemático en cada eje (solo en z los puntos se deslizarían sobre los muros).
    puntos = alineado(nube, mallas)[0] + np.array([0.08, 0.08, 0.08])
    r = comparacion.comparar(puntos, mallas, elementos, CONTRATO)
    fuera = [e for e in r.elementos if e.desviacion_media is not None and not e.dentro_tolerancia]
    assert len(fuera) >= len(r.elementos) // 2


def test_analizar_da_distancias_por_punto(mallas, elementos):
    nube = sintetico.generar(IFC, CONTRATO, mallas=mallas)
    puntos = alineado(nube, mallas)[0]
    _, d = comparacion.analizar(puntos, mallas, elementos, CONTRATO)
    assert d.shape == (len(puntos),) and np.nanmedian(d) < 0.02 and np.isnan(d).mean() < 0.05


# --- flujo y motor: el escaneo no calcula montos ---
def test_aplicar_escaneo_ancho_da_531_36(motor):
    analisis = flujo.analizar_sintetico(motor, {"R1": "ancha", "R2": "ceramico"})
    assert analisis.sintetico and analisis.resultado.ranuras_detectadas == {"R1": "ancha"}
    v = flujo.aplicar(motor, analisis.resultado)
    assert v.version == 4 and v.fuente == "escaneo" and v.ranuras == {"R1": "ancha", "R2": "ceramico"}
    assert sum(d.variacion for d in motor.comparar(3, 4)) == Decimal("531.36")
    assert motor.presupuesto(4).costo_directo == Decimal("48775.68")


def test_escaneo_igual_al_contrato_no_crea_version(motor):
    analisis = flujo.analizar_sintetico(motor, CONTRATO)
    assert flujo.aplicar(motor, analisis.resultado) is None and len(motor.versiones) == 3


def test_archivo_ply_con_puntos_y_cli(tmp_path, motor, mallas, capsys):
    nube = sintetico.generar(IFC, {"R1": "ancha", "R2": "ceramico"}, mallas=mallas)
    ruta, ruta_puntos = sintetico.guardar(nube, tmp_path / "maqueta.ply")
    assert ruta_puntos == flujo.ruta_puntos_de(ruta) and ruta_puntos.exists()
    analisis = flujo.analizar_archivo(ruta, motor)
    assert analisis.sintetico and analisis.resultado.ranuras_detectadas == {"R1": "ancha"}
    from tracer.escaneo.__main__ import main
    assert main(["--malla", str(ruta), "--aplicar", "--versiones", str(tmp_path / "v.jsonl")]) == 0
    salida = capsys.readouterr().out
    assert "ESCANEO SINTÉTICO" in salida and "Variante detectada: {'R1': 'ancha'}" in salida
    assert "Versión 4 (escaneo)" in salida and "+S/ 531.36" in salida


def test_archivo_sin_puntos_explica_que_hacer(tmp_path, motor):
    ruta = tmp_path / "sin.ply"
    pv.PolyData(np.random.default_rng(0).random((50, 3))).save(str(ruta))
    with pytest.raises(FileNotFoundError, match="tracer.escaneo.puntos"):
        flujo.analizar_archivo(ruta, motor)


def test_malla_se_muestrea_por_area():
    caja = pv.Box(bounds=(0, 2, 0, 1, 0, 1)).triangulate()
    p = geometria.nube_de(caja, max_puntos=5000)
    assert p.shape == (5000, 3)
    assert np.all(geometria.dentro_de_caja(p, caja.bounds, 1e-9))


def test_marcador_de_puntos():
    m = Marcador()
    assert "0 arriba-izquierda" in m.siguiente()
    for i in range(5):
        m.agregar((i, 0, 0))
    assert m.completo and len(m.puntos) == 4 and "Listo" in m.siguiente()
    m.deshacer()
    assert not m.completo and "3 abajo-izquierda" in m.siguiente()
