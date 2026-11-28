"""Captura sin cámara: imágenes sintéticas con cv2.aruco.generateImageMarker (corre en la CI).

Ranuras del Desafío 3 (data/ranuras.json): R1 ventana W01, R2 piso P01, R3 columnas, R4 losas,
R5 tomacorrientes; variantes v01/v02 con marcadores 10–19. La captura se prueba contra un motor
falso con la misma interfaz que Motor (ranuras, versiones, aplicar_ranuras, suscribir, comparar):
así no depende de los precios del núcleo, que se trabajan aparte.
"""
import json
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
import pytest

from tracer.captura import deteccion, overlay
from tracer.captura.camara import Captura, LectorUltimoCuadro, etiqueta_de_version, texto_variante
from tracer.captura.estabilizador import Estabilizador
from tracer.captura.generar_marcadores import generar, lado_px
from tracer.contratos import Diferencia, EventoRanuras, Version

CFG = json.loads((Path(__file__).resolve().parents[1] / "data" / "ranuras.json").read_text(encoding="utf-8"))
ESQUINAS = {0: (60, 60), 1: (900, 60), 2: (900, 640), 3: (60, 640)}  # centros, base 840×580
POS = {"R1": (300, 250), "R2": (650, 250), "R3": (300, 470), "R4": (650, 470), "R5": (480, 360)}
V01 = {r: "v01" for r in CFG["ranuras"]}
# Variación (S/) que el motor falso asigna a pasar cada ranura de v01 a v02. Montos inventados para la
# prueba: lo que se prueba es que la captura muestre lo que diga el motor, no estos valores.
VARIACION = {"R1": Decimal("531.36"), "R2": Decimal("-672.00"), "R3": Decimal("100.00"),
             "R4": Decimal("50.00"), "R5": Decimal("25.00")}


class MotorFalso:
    """Mismo contrato que tracer.core.motor.Motor para lo que usa la captura."""

    def __init__(self, estado=None):
        self.ranuras = CFG
        self._versiones = [Version(1, "2026-11-28T09:00:00-05:00", {}, "contrato", dict(estado or V01))]
        self._oyentes = []

    @property
    def versiones(self):
        return list(self._versiones)

    def suscribir(self, fn):
        self._oyentes.append(fn)

    def aplicar_ranuras(self, evento: EventoRanuras):
        for r, v in evento.ranuras.items():
            if r not in CFG["ranuras"] or v not in CFG["ranuras"][r]["variantes"]:
                raise ValueError(f"Ranura o variante desconocida: {r}={v}")
        estado = {**self._versiones[-1].ranuras, **evento.ranuras}
        if estado == self._versiones[-1].ranuras:
            return None
        v = Version(self._versiones[-1].version + 1, datetime.now().isoformat(), dict(evento.piezas),
                    evento.fuente, estado)
        self._versiones.append(v)
        for fn in self._oyentes:
            fn(v)
        return v

    def comparar(self, a: int, b: int):
        ea = next(v.ranuras for v in self._versiones if v.version == a)
        eb = next(v.ranuras for v in self._versiones if v.version == b)
        difs = []
        for r in CFG["ranuras"]:
            if ea.get(r) != eb.get(r):
                signo = 1 if eb[r] == "v02" else -1
                difs.append(Diferencia(r, r, "glb", Decimal(0), Decimal(1), Decimal(0), signo * VARIACION[r]))
        return difs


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


def marcador(ranura: str, variante: str) -> int:
    return CFG["ranuras"][ranura]["variantes"][variante]


def maqueta(**piezas) -> np.ndarray:
    """Escena con las 4 esquinas y las piezas dadas, p. ej. maqueta(R1="v02", R2="v01")."""
    return escena({**ESQUINAS, **{marcador(r, v): POS[r] for r, v in piezas.items()}})


def todas(**cambios) -> dict:
    return {**V01, **cambios}


# --- contrato de ranuras del Desafío 3 ---
def test_ranuras_del_desafio():
    assert list(CFG["ranuras"]) == ["R1", "R2", "R3", "R4", "R5"]
    assert CFG["esquinas"] == [0, 1, 2, 3]
    assert deteccion.indice_marcadores(CFG) == {
        10: ("R1", "v01"), 11: ("R1", "v02"), 12: ("R2", "v01"), 13: ("R2", "v02"), 14: ("R3", "v01"),
        15: ("R3", "v02"), 16: ("R4", "v01"), 17: ("R4", "v02"), 18: ("R5", "v01"), 19: ("R5", "v02")}
    assert texto_variante(CFG, "R1", "v02") == "1.80×1.50 m"
    assert texto_variante(CFG, "R2", "v02") == "porcelanato ARQ-007"
    assert texto_variante({"ranuras": {}}, "R9", "v02") == "v02"


# --- detectar() ---
def test_detectar_todas_las_ranuras():
    img = maqueta(**todas(R1="v02", R4="v02"))
    assert deteccion.detectar(img, CFG) == {"R1": ("v02", 11), "R2": ("v01", 12), "R3": ("v01", 14),
                                            "R4": ("v02", 17), "R5": ("v01", 18)}


def test_detectar_ignora_esquinas_e_ids_ajenos():
    img = escena({**ESQUINAS, 10: (300, 300), 20: (500, 300), 7: (600, 500)})
    assert deteccion.detectar(img, CFG) == {"R1": ("v01", 10)}


def test_detectar_sin_marcadores():
    assert deteccion.detectar(np.full((480, 640, 3), 255, np.uint8), CFG) == {}


def test_dos_variantes_de_la_misma_ranura_es_ambiguo():
    img = escena({10: (200, 200), 11: (500, 200), 12: (400, 450)})
    assert deteccion.detectar(img, CFG) == {"R2": ("v01", 12)}


def test_pieza_fuera_de_la_base_no_cuenta():
    # La base va de x=60 a 900 dentro de una imagen más ancha; la pieza 11 de repuesto está fuera.
    img = escena({**ESQUINAS, 10: (300, 300), 11: (1150, 300)}, tam=(720, 1280))
    assert deteccion.detectar(img, CFG) == {"R1": ("v01", 10)}
    # Sin esquinas visibles no hay base: cuentan todas, y R1 queda ambigua.
    img = escena({10: (300, 300), 11: (1150, 300)}, tam=(720, 1280))
    assert deteccion.detectar(img, CFG) == {}


def test_detectar_con_perspectiva():
    img = maqueta(R1="v02", R2="v01", R5="v02")
    h, w = img.shape[:2]
    origen = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    destino = np.float32([[80, 40], [w - 60, 0], [w, h], [0, h - 30]])
    girada = cv2.warpPerspective(img, cv2.getPerspectiveTransform(origen, destino), (w, h), borderValue=(200, 200, 200))
    assert deteccion.detectar(girada, CFG) == {"R1": ("v02", 11), "R2": ("v01", 12), "R5": ("v02", 19)}


# --- Estabilizador ---
def test_estabilizador_confirma_tras_10_cuadros():
    e = Estabilizador(10, {"R1": "v01"}, {"R1": 10})
    for _ in range(9):
        assert e.actualizar({"R1": ("v02", 11)}) is False
    assert e.ranuras == {"R1": "v01"}
    assert e.en_espera() == {"R1": ("v02", 9)}
    assert e.actualizar({"R1": ("v02", 11)}) is True
    assert e.ranuras == {"R1": "v02"} and e.piezas == {"R1": 11}
    assert e.en_espera() == {}


def test_estabilizador_marcador_tapado_mantiene_variante():
    e = Estabilizador(10)
    for _ in range(10):
        e.actualizar({"R1": ("v02", 11), "R2": ("v02", 13)})
    for _ in range(50):  # mano encima de todo
        assert e.actualizar({}) is False
    assert e.ranuras == {"R1": "v02", "R2": "v02"}
    for _ in range(50):  # solo R2 tapada
        assert e.actualizar({"R1": ("v02", 11)}) is False
    assert e.ranuras == {"R1": "v02", "R2": "v02"}


def test_estabilizador_cuadros_deben_ser_seguidos():
    e = Estabilizador(10, {"R1": "v01"})
    for _ in range(9):
        e.actualizar({"R1": ("v02", 11)})
    e.actualizar({})  # un cuadro tapado reinicia la cuenta
    for _ in range(9):
        assert e.actualizar({"R1": ("v02", 11)}) is False
    assert e.actualizar({"R1": ("v02", 11)}) is True


def test_estabilizador_misma_variante_no_cambia():
    e = Estabilizador(3, {"R1": "v01"}, {"R1": 10})
    assert not any(e.actualizar({"R1": ("v01", 10)}) for _ in range(20))


# --- Captura (sin cámara: se le pasan cuadros) ---
@pytest.fixture
def motor():
    return MotorFalso()


def test_captura_crea_version_con_motor(motor):
    cap = Captura(motor, n=10)  # parte de V01 en las 5 ranuras
    avisos = []
    motor.suscribir(avisos.append)
    assert all(cap.procesar(maqueta(**V01)) is None for _ in range(30))  # igual al contrato
    assert all(cap.procesar(maqueta()) is None for _ in range(30))       # todo tapado
    versiones = [cap.procesar(maqueta(**todas(R1="v02"))) for _ in range(10)]
    assert versiones[:9] == [None] * 9
    v = versiones[9]
    assert v.version == 2 and v.fuente == "camara"
    assert v.ranuras == todas(R1="v02") and v.piezas == {"R1": 11}  # solo lo que cambió
    assert avisos == [v]
    assert cap.procesar(maqueta(**todas(R1="v02"))) is None
    assert cap.ultimo_cuadro().shape == (720, 960, 3)


def test_varias_ranuras_cambian_a_la_vez(motor):
    cap = Captura(motor, n=10)
    for _ in range(10):
        v = cap.procesar(maqueta(**todas(R3="v02", R4="v02", R5="v02")))
    assert v.ranuras == todas(R3="v02", R4="v02", R5="v02") and v.piezas == {"R3": 15, "R4": 17, "R5": 19}


def test_camara_no_revierte_cambio_del_plan_b(motor):
    cap = Captura(motor, n=10)  # la cámara cree R2 = v01
    motor.aplicar_ranuras(EventoRanuras({"R2": "v02"}, {"R2": 13}, "manual"))  # desde la UI
    sin_r2 = {r: v for r, v in todas(R1="v02").items() if r != "R2"}
    for _ in range(10):
        v = cap.procesar(maqueta(**sin_r2))  # la cámara confirma R1 y no ve R2
    assert v.version == 3 and v.ranuras == todas(R1="v02", R2="v02") and v.piezas == {"R1": 11}


def test_captura_usa_ultima_base_si_tapan_una_esquina(motor):
    cap = Captura(motor, n=3)
    cap.procesar(maqueta(**V01))  # ve las 4 esquinas
    sin_esquina = escena({1: ESQUINAS[1], 2: ESQUINAS[2], 3: ESQUINAS[3], 10: (300, 300), 11: (1150, 300)},
                         tam=(720, 1280))
    assert all(cap.procesar(sin_esquina) is None for _ in range(10))  # la 11 sigue fuera de la base
    assert cap.estado()["ranuras"] == V01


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

    def get(self, _prop):
        return 0


def test_captura_hilo_propio(motor):
    cuadros = [maqueta(**V01)] * 5 + [maqueta(**todas(R1="v02", R2="v02"))]
    cap = Captura(motor, n=10, abrir=lambda: VideoFalso(cuadros)).iniciar()
    try:
        limite = time.monotonic() + 20
        while cap.ultima_version is None and time.monotonic() < limite:
            time.sleep(0.02)
        time.sleep(0.1)
        assert cap.ultimo_cuadro() is not None
        # AR automática: el monto es el neto que da motor.comparar (531.36 − 672.00)
        assert cap.etiquetas_activas() == {
            "R1": "▼ -S/ 140.64 · Ventana W01 1.80×1.50 m, Piso porcelanato ARQ-007"}
    finally:
        cap.detener()
    assert not cap.activa
    assert cap.ultima_version.ranuras == todas(R1="v02", R2="v02")
    assert motor.versiones[-1].fuente == "camara"
    assert len(motor.versiones) == 2  # una sola versión nueva aunque siga viendo lo mismo


def test_captura_sin_camara_no_se_cae(motor):
    class Cerrada(VideoFalso):
        def isOpened(self):
            return False
    cap = Captura(motor, abrir=lambda: Cerrada([])).iniciar()
    time.sleep(0.2)
    assert cap.activa and not cap.conectada and cap.error
    cap.detener()
    assert not cap.activa


def test_lector_ultimo_cuadro_descarta_atrasados():
    class Rapido(VideoFalso):
        def read(self):
            time.sleep(0.001)
            self.i += 1
            if self.i > 200:
                return False, None
            return True, np.full((4, 4, 3), self.i % 256, np.uint8)

    lector = LectorUltimoCuadro(Rapido([]))
    ok, primero = lector.read()
    time.sleep(0.05)  # mientras "procesamos", la cámara sigue mandando cuadros
    ok2, segundo = lector.read()
    assert ok and ok2 and int(segundo[0, 0, 0]) - int(primero[0, 0, 0]) > 5  # saltó a lo más reciente
    time.sleep(0.3)
    while lector.read(espera=0.1)[0]:
        pass
    assert lector.read(espera=0.1) == (False, None)  # la cámara se cayó: el bucle de Captura reconecta
    lector.release()


# --- AR nivel 1 automática ---
def hay_color(img, color, x0, y0, x1, y1) -> bool:
    return bool((img[y0:y1, x0:x1] == np.array(color, np.uint8)).all(axis=2).any())


def test_etiqueta_automatica_sobre_la_pieza(motor):
    cap = Captura(motor, n=10)
    for _ in range(10):
        v = cap.procesar(maqueta(**todas(R1="v02")))
    assert v.version == 2
    assert cap.etiquetas_activas() == {"R1": "▲ +S/ 531.36 · Ventana W01 1.80×1.50 m"}
    img = cap.ultimo_cuadro()
    # Globo rojo (#B42318) encima del marcador de R1 (centro 300,250), nada en la esquina libre de abajo.
    assert hay_color(img, overlay.SUBE, 120, 100, 500, 250)
    assert not hay_color(img, overlay.SUBE, 0, 560, 140, 700)


def test_etiqueta_plan_b_y_pieza_no_vista(motor):
    cap = Captura(motor, n=10)
    motor.aplicar_ranuras(EventoRanuras({"R1": "v02"}, {"R1": 11}, "manual"))
    assert cap.etiquetas_activas() == {"R1": "▲ +S/ 531.36 · Ventana W01 1.80×1.50 m"}
    cap.procesar(maqueta())  # la pieza de R1 no se ve: etiqueta arriba a la izquierda, bajo el panel
    img = cap.ultimo_cuadro()
    alto_panel = 10 + 24 * (1 + len(CFG["ranuras"]))
    assert hay_color(img, overlay.SUBE, 0, alto_panel, 520, alto_panel + 60)
    motor.aplicar_ranuras(EventoRanuras({"R1": "v01"}, {"R1": 10}, "manual"))
    assert cap.etiquetas_activas() == {"R1": "▼ -S/ 531.36 · Ventana W01 1.50×1.20 m"}
    cap.procesar(maqueta())
    assert hay_color(cap.ultimo_cuadro(), overlay.BAJA, 0, alto_panel, 520, alto_panel + 60)


def test_etiqueta_vence(motor):
    cap = Captura(motor)
    cap.mostrar_etiqueta("R1", "hola", segundos=0.05)
    assert cap.etiquetas_activas() == {"R1": "hola"}
    time.sleep(0.1)
    assert cap.etiquetas_activas() == {}


def test_etiqueta_de_version_montos_del_motor(motor):
    v = motor.aplicar_ranuras(EventoRanuras({"R2": "v02"}, {"R2": 13}, "manual"))
    texto, color, cambiadas = etiqueta_de_version(motor, v, motor.ranuras)
    assert texto == "▼ -S/ 672.00 · Piso porcelanato ARQ-007" and color == overlay.BAJA and cambiadas == ["R2"]
    assert etiqueta_de_version(motor, motor.versiones[0], motor.ranuras) is None  # primera versión


def test_oyente_que_falla_no_rompe_al_motor(motor, monkeypatch):
    cap = Captura(motor)
    monkeypatch.setattr(motor, "comparar", lambda a, b: 1 / 0)
    v = motor.aplicar_ranuras(EventoRanuras({"R1": "v02"}, {"R1": 11}, "manual"))
    assert v.version == 2 and cap.etiquetas_activas() == {}


# --- overlay y marcadores imprimibles ---
def test_dibujar_etiqueta():
    img = np.zeros((480, 640, 3), np.uint8)
    for centro in [(320, 240), (5, 5), (635, 475)]:  # centro y bordes
        overlay.dibujar_etiqueta(img, centro, "▲ +S/ 748.80 · W01", overlay.ROJO)
    overlay.dibujar_etiqueta(img, (320, 240), "▼ −S/ 136.80 · tabiquería", overlay.VERDE)
    assert img.any()
    assert overlay.ascii_cv("−S/ 1 · ñandú") == "-S/ 1 | nandu"


def test_generar_marcadores(tmp_path):
    rutas = generar(CFG, tmp_path)
    nombres = {r.name for r in rutas}
    assert {"esquina_00.png", "esquina_03.png", "pieza_10.png", "pieza_19.png", "hoja_A4.png", "hoja_A4.pdf"} <= nombres
    assert lado_px(4) == 474 and lado_px(2) == 234  # ≈4 cm y ≈2 cm a 300 dpi
    hoja = cv2.imread(str(tmp_path / "hoja_A4.png"))
    assert hoja.shape[:2] == (3508, 2480)  # A4 a 300 dpi
    assert set(deteccion.marcadores_visibles(cv2.resize(hoja, None, fx=0.5, fy=0.5))) == {0, 1, 2, 3, *range(10, 20)}
