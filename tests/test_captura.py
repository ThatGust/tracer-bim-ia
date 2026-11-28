"""Captura sin cámara: imágenes sintéticas con cv2.aruco.generateImageMarker (corre en la CI)."""
import json
import time
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
import pytest

from tracer.captura import deteccion, overlay
from tracer.captura.camara import Captura, etiqueta_de_version
from tracer.captura.estabilizador import Estabilizador
from tracer.captura.generar_marcadores import generar, lado_px
from tracer.contratos import EventoRanuras
from tracer.core.motor import Motor

CFG = json.loads((Path(__file__).resolve().parents[1] / "data" / "ranuras.json").read_text(encoding="utf-8"))
ESQUINAS = {0: (60, 60), 1: (900, 60), 2: (900, 640), 3: (60, 640)}  # centros, base 840×580


def escena(ids_pos: dict[int, tuple[int, int]], lado: int = 70, tam=(720, 960)) -> np.ndarray:
    """Fondo gris claro con cada marcador (y su margen blanco) centrado en su posición."""
    img = np.full((*tam, 3), 200, np.uint8)
    for marcador, (cx, cy) in ids_pos.items():
        m = cv2.aruco.generateImageMarker(deteccion.diccionario(), marcador, lado)
        borde = lado // 4
        m = cv2.copyMakeBorder(m, borde, borde, borde, borde, cv2.BORDER_CONSTANT, value=255)
        h = m.shape[0]
        x0, y0 = cx - h // 2, cy - h // 2
        img[y0:y0 + h, x0:x0 + h] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
    return img


def maqueta(**piezas) -> np.ndarray:
    """Escena con las 4 esquinas y las piezas dadas, p. ej. maqueta(R1=13, R2=15)."""
    pos = {"R1": (300, 300), "R2": (650, 400)}
    return escena({**ESQUINAS, **{m: pos[r] for r, m in piezas.items()}})


# --- detectar() ---
def test_detectar_piezas_sin_esquinas():
    assert deteccion.detectar(escena({13: (200, 200), 15: (600, 400)}), CFG) == {"R1": ("ancha", 13), "R2": ("ceramico", 15)}


def test_detectar_ignora_esquinas_e_ids_ajenos():
    img = escena({**ESQUINAS, 12: (300, 300), 20: (500, 300), 7: (600, 500)})
    assert deteccion.detectar(img, CFG) == {"R1": ("normal", 12)}


def test_detectar_sin_marcadores():
    assert deteccion.detectar(np.full((480, 640, 3), 255, np.uint8), CFG) == {}


def test_dos_variantes_de_la_misma_ranura_es_ambiguo():
    img = escena({12: (200, 200), 13: (500, 200), 14: (400, 450)})
    assert deteccion.detectar(img, CFG) == {"R2": ("vinilico", 14)}


def test_pieza_fuera_de_la_base_no_cuenta():
    # La base va de x=60 a 900 dentro de una imagen más ancha; la pieza 13 de repuesto está fuera.
    img = escena({**ESQUINAS, 12: (300, 300), 13: (1150, 300)}, tam=(720, 1280))
    assert deteccion.detectar(img, CFG) == {"R1": ("normal", 12)}
    # Sin esquinas visibles no hay base: cuentan todas, y R1 queda ambigua.
    img = escena({12: (300, 300), 13: (1150, 300)}, tam=(720, 1280))
    assert deteccion.detectar(img, CFG) == {}


def test_detectar_con_perspectiva():
    img = maqueta(R1=13, R2=14)
    h, w = img.shape[:2]
    origen = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    destino = np.float32([[80, 40], [w - 60, 0], [w, h], [0, h - 30]])
    girada = cv2.warpPerspective(img, cv2.getPerspectiveTransform(origen, destino), (w, h), borderValue=(200, 200, 200))
    assert deteccion.detectar(girada, CFG) == {"R1": ("ancha", 13), "R2": ("vinilico", 14)}


def test_indice_de_ranuras_json():
    assert deteccion.indice_marcadores(CFG) == {12: ("R1", "normal"), 13: ("R1", "ancha"),
                                               14: ("R2", "vinilico"), 15: ("R2", "ceramico")}


# --- Estabilizador ---
def test_estabilizador_confirma_tras_10_cuadros():
    e = Estabilizador(10, {"R1": "normal"}, {"R1": 12})
    for _ in range(9):
        assert e.actualizar({"R1": ("ancha", 13)}) is False
    assert e.ranuras == {"R1": "normal"}
    assert e.en_espera() == {"R1": ("ancha", 9)}
    assert e.actualizar({"R1": ("ancha", 13)}) is True
    assert e.ranuras == {"R1": "ancha"} and e.piezas == {"R1": 13}
    assert e.en_espera() == {}


def test_estabilizador_marcador_tapado_mantiene_variante():
    e = Estabilizador(10)
    for _ in range(10):
        e.actualizar({"R1": ("ancha", 13), "R2": ("ceramico", 15)})
    for _ in range(50):  # mano encima de todo
        assert e.actualizar({}) is False
    assert e.ranuras == {"R1": "ancha", "R2": "ceramico"}
    for _ in range(50):  # solo R2 tapada
        assert e.actualizar({"R1": ("ancha", 13)}) is False
    assert e.ranuras == {"R1": "ancha", "R2": "ceramico"}


def test_estabilizador_cuadros_deben_ser_seguidos():
    e = Estabilizador(10, {"R1": "normal"})
    for _ in range(9):
        e.actualizar({"R1": ("ancha", 13)})
    e.actualizar({})  # un cuadro tapado reinicia la cuenta
    for _ in range(9):
        assert e.actualizar({"R1": ("ancha", 13)}) is False
    assert e.actualizar({"R1": ("ancha", 13)}) is True


def test_estabilizador_misma_variante_no_cambia():
    e = Estabilizador(3, {"R1": "normal"}, {"R1": 12})
    assert not any(e.actualizar({"R1": ("normal", 12)}) for _ in range(20))


# --- Captura (sin cámara: se le pasan cuadros) ---
@pytest.fixture
def motor(tmp_path):
    return Motor(versiones=tmp_path / "versiones.jsonl")


def test_captura_crea_version_con_motor(motor):
    cap = Captura(motor, n=10)  # parte de v3: R1 normal, R2 cerámico
    avisos = []
    motor.suscribir(avisos.append)
    assert all(cap.procesar(maqueta(R1=12, R2=15)) is None for _ in range(30))  # igual a v3
    assert all(cap.procesar(maqueta()) is None for _ in range(30))  # todo tapado
    versiones = [cap.procesar(maqueta(R1=13, R2=15)) for _ in range(10)]
    assert versiones[:9] == [None] * 9
    v = versiones[9]
    assert v.version == 4 and v.fuente == "camara"
    assert v.ranuras == {"R1": "ancha", "R2": "ceramico"} and v.piezas == {"R1": 13}  # solo lo que cambió
    assert avisos == [v]
    assert sum(d.variacion for d in motor.comparar(3, 4)) == Decimal("531.36")
    assert cap.procesar(maqueta(R1=13, R2=15)) is None
    assert cap.ultimo_cuadro().shape == (720, 960, 3)


def test_camara_no_revierte_cambio_del_plan_b(motor):
    cap = Captura(motor, n=10)  # la cámara cree R2 = cerámico (v3)
    motor.aplicar_ranuras(EventoRanuras({"R2": "vinilico"}, {"R2": 14}, "manual"))  # v4 desde la UI
    for _ in range(10):
        v = cap.procesar(maqueta(R1=13))  # la cámara confirma R1 y no ve R2
    assert v.version == 5 and v.ranuras == {"R1": "ancha", "R2": "vinilico"} and v.piezas == {"R1": 13}


def test_captura_usa_ultima_base_si_tapan_una_esquina(motor):
    cap = Captura(motor, n=3)
    cap.procesar(maqueta(R1=12, R2=15))  # ve las 4 esquinas
    sin_esquina = escena({1: ESQUINAS[1], 2: ESQUINAS[2], 3: ESQUINAS[3], 12: (300, 300), 13: (1150, 300)},
                         tam=(720, 1280))
    assert all(cap.procesar(sin_esquina) is None for _ in range(10))  # la 13 sigue fuera de la base
    assert cap.estado()["ranuras"] == {"R1": "normal", "R2": "ceramico"}


class VideoFalso:
    def __init__(self, cuadros):
        self.cuadros, self.i = cuadros, 0

    def isOpened(self):
        return True

    def read(self):
        time.sleep(0.002)
        c = self.cuadros[min(self.i, len(self.cuadros) - 1)]
        self.i += 1
        return True, c

    def release(self):
        pass


def test_captura_hilo_propio(motor):
    cuadros = [maqueta(R1=12, R2=15)] * 5 + [maqueta(R1=13, R2=14)]
    cap = Captura(motor, n=10, abrir=lambda: VideoFalso(cuadros)).iniciar()
    try:
        limite = time.monotonic() + 20
        while cap.ultima_version is None and time.monotonic() < limite:
            time.sleep(0.02)
        time.sleep(0.1)
        assert cap.ultimo_cuadro() is not None
        # AR automática: v3 -> v4 cambia R1 (+531.36) y R2 cerámico -> vinílico (-672.00)
        assert cap.etiquetas_activas() == {"R1": "▼ -S/ 140.64 · Ventana V-2 ancha, Piso vinilico"}
    finally:
        cap.detener()
    assert not cap.activa
    assert cap.ultima_version.ranuras == {"R1": "ancha", "R2": "vinilico"}
    assert motor.versiones[-1].fuente == "camara"
    assert len(motor.versiones) == 4  # una sola versión nueva aunque siga viendo lo mismo


def test_captura_sin_camara_no_se_cae(motor):
    class Cerrada(VideoFalso):
        def isOpened(self):
            return False
    cap = Captura(motor, abrir=lambda: Cerrada([])).iniciar()
    time.sleep(0.2)
    assert cap.activa and not cap.conectada and cap.error
    cap.detener()
    assert not cap.activa


# --- AR nivel 1 automática ---
def hay_color(img, color, x0, y0, x1, y1) -> bool:
    return bool((img[y0:y1, x0:x1] == np.array(color, np.uint8)).all(axis=2).any())


def test_etiqueta_automatica_sobre_la_pieza(motor):
    cap = Captura(motor, n=10)
    for _ in range(10):
        v = cap.procesar(maqueta(R1=13, R2=15))
    assert v.version == 4
    assert cap.etiquetas_activas() == {"R1": "▲ +S/ 531.36 · Ventana V-2 ancha"}
    img = cap.procesar(maqueta(R1=13, R2=15)) or cap.ultimo_cuadro()
    # Globo rojo (#B42318) encima del marcador de R1 (centro 300,300), nada en la esquina libre.
    assert hay_color(img, overlay.SUBE, 150, 150, 460, 300)
    assert not hay_color(img, overlay.SUBE, 0, 100, 140, 200)


def test_etiqueta_plan_b_y_pieza_no_vista(motor):
    cap = Captura(motor, n=10)
    motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "manual"))
    assert cap.etiquetas_activas() == {"R1": "▲ +S/ 531.36 · Ventana V-2 ancha"}
    cap.procesar(maqueta())  # la pieza de R1 no se ve: etiqueta arriba a la izquierda, bajo el panel
    img = cap.ultimo_cuadro()
    assert hay_color(img, overlay.SUBE, 0, 80, 450, 150)
    assert not hay_color(img, overlay.SUBE, 150, 150, 460, 300)
    motor.aplicar_ranuras(EventoRanuras({"R1": "normal"}, {"R1": 12}, "manual"))
    assert cap.etiquetas_activas() == {"R1": "▼ -S/ 531.36 · Ventana V-2 normal"}
    cap.procesar(maqueta())
    assert hay_color(cap.ultimo_cuadro(), overlay.BAJA, 0, 80, 450, 150)


def test_etiqueta_vence(motor):
    cap = Captura(motor)
    cap.mostrar_etiqueta("R1", "hola", segundos=0.05)
    assert cap.etiquetas_activas() == {"R1": "hola"}
    time.sleep(0.1)
    assert cap.etiquetas_activas() == {}


def test_etiqueta_de_version_montos_del_motor(motor):
    v = motor.aplicar_ranuras(EventoRanuras({"R2": "vinilico"}, {"R2": 14}, "manual"))
    texto, color, cambiadas = etiqueta_de_version(motor, v, motor.ranuras)
    assert texto == "▼ -S/ 672.00 · Piso vinilico" and color == overlay.BAJA and cambiadas == ["R2"]
    assert etiqueta_de_version(motor, motor.versiones[0], motor.ranuras) is None  # primera versión


def test_oyente_que_falla_no_rompe_al_motor(motor, monkeypatch):
    cap = Captura(motor)
    monkeypatch.setattr(motor, "comparar", lambda a, b: 1 / 0)
    v = motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "manual"))
    assert v.version == 4 and cap.etiquetas_activas() == {}


# --- overlay y marcadores imprimibles ---
def test_dibujar_etiqueta():
    img = np.zeros((480, 640, 3), np.uint8)
    for centro in [(320, 240), (5, 5), (635, 475)]:  # centro y bordes
        overlay.dibujar_etiqueta(img, centro, "▲ +S/ 748.80 · V-2", overlay.ROJO)
    overlay.dibujar_etiqueta(img, (320, 240), "▼ −S/ 136.80 · tabiquería", overlay.VERDE)
    assert img.any()
    assert overlay.ascii_cv("−S/ 1 · ñandú") == "-S/ 1 | nandu"


def test_generar_marcadores(tmp_path):
    rutas = generar(CFG, tmp_path)
    nombres = {r.name for r in rutas}
    assert {"esquina_00.png", "esquina_03.png", "pieza_12.png", "pieza_15.png", "hoja_A4.png"} <= nombres
    assert lado_px(4) == 474 and lado_px(2) == 234  # ≈4 cm y ≈2 cm a 300 dpi
    hoja = cv2.imread(str(tmp_path / "hoja_A4.png"))
    assert hoja.shape[:2] == (3508, 2480)  # A4 a 300 dpi
    assert set(deteccion.marcadores_visibles(cv2.resize(hoja, None, fx=0.5, fy=0.5))) == {0, 1, 2, 3, 12, 13, 14, 15}
