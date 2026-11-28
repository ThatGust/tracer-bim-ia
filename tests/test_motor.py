"""Números dorados: si alguno falla, la demo muestra cifras distintas a las de la maqueta."""
from decimal import Decimal

import pytest

from tracer.contratos import EventoRanuras
from tracer.core.motor import Motor


@pytest.fixture
def motor(tmp_path):
    return Motor(versiones=tmp_path / "versiones.jsonl")


def partida(p, item):
    return next(x for x in p.partidas if x.item == item)


def test_contrato_v3(motor):
    p = motor.presupuesto(3)
    assert partida(p, "05.01.01").metrado == Decimal("112.32")
    assert partida(p, "06.01.01").metrado == Decimal("224.64")
    assert partida(p, "08.01.01").metrado == Decimal("5.76")
    assert partida(p, "08.02.01").metrado == Decimal("6.00")
    assert p.costo_directo == Decimal("48244.32")
    assert p.total == Decimal("67175.39")


def test_v1_v2_piso(motor):
    assert motor.presupuesto(1).costo_directo == Decimal("47572.32")
    difs = motor.comparar(1, 2)
    assert sum(d.variacion for d in difs) == Decimal("672.00")


def test_adicional_ventana_ancha(motor):
    v = motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "camara"))
    assert v.version == 4
    difs = {d.item: d.variacion for d in motor.comparar(3, 4)}
    assert difs == {"08.01.01": Decimal("748.80"), "05.01.01": Decimal("-136.80"), "06.01.01": Decimal("-80.64")}
    assert motor.presupuesto(4).costo_directo == Decimal("48775.68")


def test_sin_cambio_no_crea_version(motor):
    assert motor.aplicar_ranuras(EventoRanuras({"R1": "normal"}, {}, "manual")) is None


def test_ranura_desconocida(motor):
    with pytest.raises(ValueError):
        motor.aplicar_ranuras(EventoRanuras({"R9": "x"}))


def test_oyentes(motor):
    vistos = []
    motor.suscribir(lambda v: vistos.append(v.version))
    motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "manual"))
    assert vistos == [4]


def test_apu_cuadra():
    m = Motor()
    a = m.apu("08.01.01")
    assert sum(i.parcial for i in a.insumos) == a.precio_unitario == Decimal("520.00")


def test_ia_no_da_montos(motor):
    props = motor.pendientes_ia()
    assert {p.confianza for p in props} >= {91, 71, 54, 31}
    assert all(not hasattr(p, "parcial") for p in props)


def test_explicacion_usa_numeros_del_motor(motor, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "camara"))
    informe, texto, origen = motor.explicar(3, 4)
    assert origen == "plantilla" and "531.36" in texto and len(informe) == 3


def test_confirmar_no_toca_plantillas_versionadas(tmp_path):
    from pathlib import Path
    original = (Path(__file__).parents[1] / "data" / "plantillas.json").read_text(encoding="utf-8")
    m = Motor(versiones=tmp_path / "versiones.jsonl")
    m.confirmar_plantilla("08.01.01")
    assert (Path(__file__).parents[1] / "data" / "plantillas.json").read_text(encoding="utf-8") == original
    assert Motor(versiones=tmp_path / "versiones.jsonl").presupuesto(3).partidas[-2].origen == "regla"
