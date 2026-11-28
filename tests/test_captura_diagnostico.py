"""Diagnóstico sin cámara: cuadros sintéticos (corre en la CI)."""
import pytest

from tracer.captura.diagnostico import AMBIGUA, NO_VISTA, Diagnostico, _parsear_esperado
from test_captura import CFG, ESQUINAS, escena, maqueta


def test_porcentaje_correcto_con_esperado():
    d = Diagnostico(CFG, {"R1": "ancha", "R2": "ceramico"})
    cuadros = [maqueta(R1=13, R2=15)] * 3 + [maqueta(R1=12, R2=15), maqueta()]
    for c in cuadros:
        info = d.procesar(c)
    assert info["base_completa"] and info["ranuras"] == {"R1": NO_VISTA, "R2": NO_VISTA}
    assert d.porcentaje_correcto("R1") == pytest.approx(60.0)
    assert d.porcentaje_correcto("R2") == pytest.approx(80.0)
    r = d.resumen(1.0)
    assert "5 cuadros" in r and "Base completa (0-3): 100.0 %" in r
    assert "R1: correcta (= ancha) 60.0 %" in r and "R2: correcta (= ceramico) 80.0 %" in r


def test_sin_esperado_cuenta_detecciones_sin_ambiguedad():
    d = Diagnostico(CFG)
    info = d.procesar(escena({**ESQUINAS, 12: (300, 300), 13: (500, 300), 14: (650, 450)}))
    assert info["ranuras"] == {"R1": AMBIGUA, "R2": "vinilico"}
    assert d.porcentaje_correcto("R1") == 0 and d.porcentaje_correcto("R2") == 100


def test_base_incompleta_y_tamanos():
    d = Diagnostico(CFG, min_px=100)  # los marcadores sintéticos miden ~70 px: todos "chicos"
    info = d.procesar(escena({0: ESQUINAS[0], 1: ESQUINAS[1], 13: (300, 300)}))
    assert not info["base_completa"] and info["faltan_esquinas"] == [2, 3]
    assert info["tamanos"][13] == pytest.approx(70, abs=3)
    assert info["chicos"] == [13]
    img = d.dibujar(maqueta(R1=13), info, fps=25)
    assert img.shape == (720, 960, 3)
    r = d.resumen()
    assert "MUY CHICO" in r and "nunca vistos: [12, 14, 15]" in r and "Base completa (0-3): 0.0 %" in r


def test_resumen_sin_cuadros_y_esperado_invalido():
    assert "no llegó ningún cuadro" in Diagnostico(CFG).resumen()
    with pytest.raises(ValueError):
        Diagnostico(CFG, {"R1": "gigante"})
    assert _parsear_esperado("R1=ancha, R2=ceramico") == {"R1": "ancha", "R2": "ceramico"}
    with pytest.raises(SystemExit):
        _parsear_esperado("R1ancha")
