"""Maqueta virtual con las 5 ranuras del Desafío 3: detectar() y Captura leen bien sus cuadros y su video."""
import time
from collections import Counter

import cv2
import pytest

from tracer.captura import deteccion, simulador
from tracer.captura.camara import Captura
from tracer.captura.diagnostico import NO_VISTA, Diagnostico
from test_captura import MotorFalso, todas

CFG = simulador.cargar_cfg()
V01 = simulador.estado_inicial(CFG)


@pytest.fixture
def motor():
    return MotorFalso()


def esperado(estado):
    return {r: (v, CFG["ranuras"][r]["variantes"][v]) for r, v in estado.items()}


@pytest.mark.parametrize("estado", [V01, todas(R1="v02"), todas(R2="v02", R4="v02"),
                                    {r: "v02" for r in CFG["ranuras"]}])
def test_detectar_lee_la_maqueta_virtual(estado):
    for t, semilla in [(0.0, 1), (1.6, 2), (3.3, 3)]:  # perspectiva con temblor y ruido distintos
        img = simulador.camara(simulador.plano(CFG, estado), t, semilla)
        assert deteccion.detectar(img, CFG) == esperado(estado)
        assert {0, 1, 2, 3} <= set(deteccion.marcadores_visibles(img))


def test_mano_tapa_la_pieza():
    img = simulador.camara(simulador.plano(CFG, todas(R1="v02"), {"R1"}), 2.0, 5)
    sin_r1 = {r: v for r, v in V01.items() if r != "R1"}
    assert deteccion.detectar(img, CFG) == esperado(sin_r1)


def test_posiciones_no_se_tocan():
    pos = list(simulador.posiciones_ranuras(CFG).values())
    assert len(pos) == 5
    assert min(abs(a[0] - b[0]) + abs(a[1] - b[1]) for i, a in enumerate(pos) for b in pos[i + 1:]) > 150


def test_teclas_en_orden_de_ranuras():
    t = simulador.teclas(CFG)
    assert t[ord("1")] == ("R1", "v01") and t[ord("2")] == ("R1", "v02")
    assert t[ord("9")] == ("R5", "v01") and t[ord("0")] == ("R5", "v02") and len(t) == 10


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return simulador.generar_video(tmp_path_factory.mktemp("sim") / "salida.mp4", CFG, segundos=10, fps=10)


def cuadros_de(ruta):
    cap = cv2.VideoCapture(str(ruta))
    try:
        while True:
            ok, c = cap.read()
            if not ok:
                return
            yield c
    finally:
        cap.release()


def test_video_sigue_el_guion(video):
    d = Diagnostico(CFG)
    for c in cuadros_de(video):
        d.procesar(c)
    assert d.cuadros == 100 and d.cuadros_base == 100
    r1 = d.por_ranura["R1"]
    # 0–4 s v01 (40), 4–7 s y 9–10 s v02 (40), 7–9 s tapada (20); tolerancia por compresión.
    assert abs(r1["v01"] - 40) <= 2 and abs(r1["v02"] - 40) <= 2 and abs(r1[NO_VISTA] - 20) <= 2
    for r in ("R2", "R3", "R4", "R5"):
        assert d.por_ranura[r] == Counter({"v01": 100})


def test_video_con_motor_crea_una_sola_version(video, motor):
    cap = Captura(motor, n=10, abrir=lambda: None)
    nuevas = [v for c in cuadros_de(video) if (v := cap.procesar(c)) is not None]
    assert [(v.version, v.ranuras["R1"], v.fuente) for v in nuevas] == [(2, "v02", "camara")]


def test_captura_reproduce_archivo_y_para_al_final(tmp_path, motor, monkeypatch):
    ruta = simulador.generar_video(tmp_path / "corto.mp4", CFG, segundos=1.5, fps=20,
                                   guion=lambda t, cfg: (todas(R1="v02"), set()))
    monkeypatch.setenv("TRACER_CAMARA", str(ruta))
    cap = Captura(motor)  # como la app: sin índice, toma TRACER_CAMARA
    assert cap.fuente == str(ruta) and cap.archivo
    inicio = time.monotonic()
    cap.iniciar()
    while cap.activa and time.monotonic() - inicio < 15:
        time.sleep(0.05)
    assert cap.fin_video and not cap.activa
    assert time.monotonic() - inicio >= 1.2  # a velocidad real, no de golpe
    assert cap.ultimo_cuadro() is not None  # se queda el último cuadro
    assert [v.version for v in motor.versiones] == [1, 2]  # sin bucle: una sola versión


def test_tracer_camara_indice(monkeypatch, motor):
    monkeypatch.setenv("TRACER_CAMARA", "2")
    cap = Captura(motor)
    assert cap.fuente == "2" and not cap.archivo and cap._en_vivo
    monkeypatch.delenv("TRACER_CAMARA")
    assert Captura(motor).fuente == 0
