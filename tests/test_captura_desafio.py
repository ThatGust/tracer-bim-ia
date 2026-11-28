"""Captura con las ranuras del Desafío 3 (R1 ventana W01, R2 piso P01, R3 columnas, R4 losas, R5 tomas;
marcadores 10–19) sin cámara: maqueta virtual + MotorDesafio sobre un mini-proyecto sintético."""
import time

import cv2
import numpy as np
import pytest

from tracer.captura import deteccion, simulador
from tracer.captura.camara import Captura, LectorUltimoCuadro, texto_variante
from tracer.captura.generar_marcadores import generar
from tracer.desafio.motor_desafio import crear_motor_desafio
from test_desafio import mini_proyecto

CFG = simulador.cfg_desafio()
V01 = {r: "v01" for r in CFG["ranuras"]}
V02 = {r: "v02" for r in CFG["ranuras"]}


def esperado(estado):
    return {r: (v, CFG["ranuras"][r]["variantes"][v]) for r, v in estado.items()}


def test_config_del_desafio():
    assert list(CFG["ranuras"]) == ["R1", "R2", "R3", "R4", "R5"]  # R6 (precio del acero) no es una pieza
    assert deteccion.indice_marcadores(CFG) == {
        10: ("R1", "v01"), 11: ("R1", "v02"), 12: ("R2", "v01"), 13: ("R2", "v02"), 14: ("R3", "v01"),
        15: ("R3", "v02"), 16: ("R4", "v01"), 17: ("R4", "v02"), 18: ("R5", "v01"), 19: ("R5", "v02")}
    assert set(CFG["esquinas"]).isdisjoint(deteccion.indice_marcadores(CFG))
    assert texto_variante(CFG, "R1", "v02") == "1.80×1.50 m"
    assert texto_variante({"ranuras": {}}, "R1", "ancha") == "ancha"  # config de la demo: sin descripciones
    assert simulador.estado_inicial(CFG) == V01                        # versiones_inicial es de la demo: no aplica


@pytest.mark.parametrize("estado", [V01, V02, {**V01, "R1": "v02", "R4": "v02"}])
def test_maqueta_virtual_del_desafio(estado):
    for t, semilla in [(0.0, 1), (2.2, 2)]:
        img = simulador.camara(simulador.plano(CFG, estado), t, semilla)
        assert deteccion.detectar(img, CFG) == esperado(estado)


def test_teclas_para_10_variantes():
    t = simulador.teclas(CFG)
    assert len(t) == 10 and t[ord("1")] == ("R1", "v01") and t[ord("0")] == ("R5", "v02")


def test_marcadores_imprimibles_del_desafio(tmp_path):
    generar(CFG, tmp_path)
    hoja = cv2.imread(str(tmp_path / "hoja_A4.png"))
    assert set(deteccion.marcadores_visibles(cv2.resize(hoja, None, fx=0.5, fy=0.5))) == {0, 1, 2, 3, *range(10, 20)}


def test_camara_con_motor_desafio(tmp_path):
    motor = crear_motor_desafio(mini_proyecto(tmp_path / "mini"))  # arranca en V02 (todo v02, acero 7.20)
    cap = Captura(motor, n=10)
    assert all(cap.procesar(simulador.plano(CFG, V02)) is None for _ in range(15))  # la maqueta = V02
    for _ in range(10):
        v = cap.procesar(simulador.plano(CFG, {**V02, "R1": "v01"}))  # vuelve la ventana 1.50×1.20
    assert v.version == 3 and v.fuente == "camara" and v.ranuras["R1"] == "v01" and v.piezas == {"R1": 10}
    # El monto lo da el motor: −0.9 m² × 380 en la ventana y +0.9 m² × 220 en muro, tarrajeo y pintura
    assert cap.etiquetas_activas() == {"R1": "▼ -S/ 144.00 · Ventana W01 1.50×1.20 m"}
    assert motor.presupuesto(3).costo_directo == motor.presupuesto(2).costo_directo - 144


def test_lector_ultimo_cuadro_descarta_atrasados():
    class Rapido:
        def __init__(self):
            self.i = 0

        def isOpened(self):
            return True

        def get(self, _p):
            return 0

        def release(self):
            pass

        def read(self):
            time.sleep(0.001)
            self.i += 1
            if self.i > 200:
                return False, None
            return True, np.full((4, 4, 3), self.i % 256, np.uint8)

    lector = LectorUltimoCuadro(Rapido())
    ok, primero = lector.read()
    time.sleep(0.05)  # mientras "procesamos", la cámara sigue mandando cuadros
    ok2, segundo = lector.read()
    assert ok and ok2 and int(segundo[0, 0, 0]) - int(primero[0, 0, 0]) > 5  # saltó a lo más reciente
    time.sleep(0.3)
    while lector.read(espera=0.1)[0]:
        pass
    assert lector.read(espera=0.1) == (False, None)  # cámara caída: Captura reconecta
    lector.release()
