"""Diagnóstico sin cámara: cuadros sintéticos con las ranuras del Desafío 3 (corre en la CI)."""
import pytest

from tracer.captura.diagnostico import AMBIGUA, NO_VISTA, Diagnostico, _parsear_esperado
from test_captura import CFG, ESQUINAS, V01, escena, maqueta, todas


def test_porcentaje_correcto_con_esperado():
    d = Diagnostico(CFG, {"R1": "v02", "R2": "v01"})
    cuadros = [maqueta(**todas(R1="v02"))] * 3 + [maqueta(**V01), maqueta()]
    for c in cuadros:
        info = d.procesar(c)
    assert info["base_completa"] and set(info["ranuras"].values()) == {NO_VISTA}
    assert d.porcentaje_correcto("R1") == pytest.approx(60.0)
    assert d.porcentaje_correcto("R2") == pytest.approx(80.0)
    assert d.porcentaje_correcto("R5") == pytest.approx(80.0)  # sin esperado: cualquier detección clara
    r = d.resumen(1.0)
    assert "5 cuadros" in r and "Base completa (0-3): 100.0 %" in r
    assert "R1: correcta (= v02) 60.0 %" in r and "R2: correcta (= v01) 80.0 %" in r


def test_sin_esperado_cuenta_detecciones_sin_ambiguedad():
    d = Diagnostico(CFG)
    info = d.procesar(escena({**ESQUINAS, 10: (300, 300), 11: (500, 300), 12: (650, 450)}))
    assert info["ranuras"]["R1"] == AMBIGUA and info["ranuras"]["R2"] == "v01" and info["ranuras"]["R3"] == NO_VISTA
    assert d.porcentaje_correcto("R1") == 0 and d.porcentaje_correcto("R2") == 100


def test_base_incompleta_y_tamanos():
    d = Diagnostico(CFG, min_px=100)  # los marcadores sintéticos miden ~70 px: todos "chicos"
    info = d.procesar(escena({0: ESQUINAS[0], 1: ESQUINAS[1], 11: (300, 300)}))
    assert not info["base_completa"] and info["faltan_esquinas"] == [2, 3]
    assert info["tamanos"][11] == pytest.approx(70, abs=3)
    assert info["chicos"] == [11]
    img = d.dibujar(maqueta(R1="v02"), info, fps=25)
    assert img.shape == (720, 960, 3)
    r = d.resumen()
    assert "MUY CHICO" in r and "nunca vistos: [10, 12, 13" in r and "Base completa (0-3): 0.0 %" in r


def test_resumen_sin_cuadros_y_esperado_invalido():
    assert "no llegó ningún cuadro" in Diagnostico(CFG).resumen()
    with pytest.raises(ValueError):
        Diagnostico(CFG, {"R1": "ancha"})  # variante antigua: ya no existe
    assert _parsear_esperado("R1=v02, R2=v01") == {"R1": "v02", "R2": "v01"}
    with pytest.raises(SystemExit):
        _parsear_esperado("R1v02")
