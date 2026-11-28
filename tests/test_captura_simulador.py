"""Maqueta virtual: detectar() y Captura leen bien sus cuadros y su video (sin cámara, corre en la CI)."""
import time
from collections import Counter

import cv2
import pytest

from tracer.captura import deteccion, simulador
from tracer.captura.camara import Captura
from tracer.captura.diagnostico import NO_VISTA, Diagnostico
from tracer.core.motor import Motor

CFG = simulador.cargar_cfg()


@pytest.fixture
def motor(tmp_path):
    return Motor(versiones=tmp_path / "versiones.jsonl")


@pytest.mark.parametrize("r1,r2", [("normal", "vinilico"), ("normal", "ceramico"),
                                   ("ancha", "vinilico"), ("ancha", "ceramico")])
def test_detectar_lee_la_maqueta_virtual(r1, r2):
    for t, semilla in [(0.0, 1), (1.6, 2), (3.3, 3)]:  # perspectiva con temblor y ruido distintos
        img = simulador.camara(simulador.plano(CFG, {"R1": r1, "R2": r2}), t, semilla)
        esperado = {"R1": (r1, CFG["ranuras"]["R1"]["variantes"][r1]),
                    "R2": (r2, CFG["ranuras"]["R2"]["variantes"][r2])}
        assert deteccion.detectar(img, CFG) == esperado
        assert {0, 1, 2, 3} <= set(deteccion.marcadores_visibles(img))


def test_mano_tapa_la_pieza():
    img = simulador.camara(simulador.plano(CFG, {"R1": "ancha", "R2": "ceramico"}, {"R1"}), 2.0, 5)
    assert deteccion.detectar(img, CFG) == {"R2": ("ceramico", 15)}


def test_teclas_en_orden_de_ranuras():
    assert simulador.teclas(CFG) == {ord("1"): ("R1", "normal"), ord("2"): ("R1", "ancha"),
                                     ord("3"): ("R2", "vinilico"), ord("4"): ("R2", "ceramico")}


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
    # 0–4 s normal (40), 4–7 s y 9–10 s ancha (40), 7–9 s tapada (20); tolerancia por compresión.
    assert abs(r1["normal"] - 40) <= 2 and abs(r1["ancha"] - 40) <= 2 and abs(r1[NO_VISTA] - 20) <= 2
    assert d.por_ranura["R2"] == Counter({"ceramico": 100})


def test_video_con_motor_crea_una_sola_version(video, motor):
    cap = Captura(motor, n=10, abrir=lambda: None)
    nuevas = [v for c in cuadros_de(video) if (v := cap.procesar(c)) is not None]
    assert [(v.version, v.ranuras["R1"], v.fuente) for v in nuevas] == [(4, "ancha", "camara")]


def test_captura_reproduce_archivo_y_para_al_final(tmp_path, motor, monkeypatch):
    ruta = simulador.generar_video(tmp_path / "corto.mp4", CFG, segundos=1.5, fps=20,
                                   guion=lambda t, cfg: ({"R1": "ancha", "R2": "ceramico"}, set()))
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
    assert [v.version for v in motor.versiones] == [1, 2, 3, 4]  # sin bucle: una sola versión


def test_tracer_camara_indice(monkeypatch, motor):
    monkeypatch.setenv("TRACER_CAMARA", "2")
    cap = Captura(motor)
    assert cap.fuente == "2" and not cap.archivo
    monkeypatch.delenv("TRACER_CAMARA")
    assert Captura(motor).fuente == 0
