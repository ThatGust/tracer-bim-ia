"""Precios SEACE con Gemini, sin red ni clave ni google-genai: un cliente falso devuelve lo que devolvería
Gemini. SEACE es solo contraste: los precios confirmados se leen con precios_referencia y nunca entran al motor."""
import json
import shutil
from decimal import Decimal
from types import SimpleNamespace

import pytest

from tracer.core.motor import DATA, Motor
from tracer.ia import seace

# APU "transcrito" de un expediente (números redondeados como vienen impresos).
APU_MURO = {
    "item_tracer": "05.01.01", "item_expediente": "04.02.01",
    "descripcion": "MURO DE LADRILLO KK DE ARCILLA DE CABEZA C:A 1:4 JUNTA 1.5 CM", "unidad": "m2",
    "rendimiento": "8.0000 m2/DIA", "precio_unitario": "118.37",
    "insumos": [
        {"codigo": "0147010002", "descripcion": "OPERARIO", "unidad": "hh", "tipo": "mano_obra",
         "cantidad": "1.0000", "precio": "26.85", "parcial": "26.85"},
        {"codigo": "0147010004", "descripcion": "PEON", "unidad": "hh", "tipo": "mano_obra",
         "cantidad": "0.5000", "precio": "19.36", "parcial": "9.68"},
        {"codigo": "0217010021", "descripcion": "LADRILLO KK 18 HUECOS 9X13X24 CM", "unidad": "und",
         "tipo": "material", "cantidad": "68.0000", "precio": "1.05", "parcial": "71.40"},
        {"codigo": "0221000001", "descripcion": "CEMENTO PORTLAND TIPO I (42.5 KG)", "unidad": "bol",
         "tipo": "material", "cantidad": "0.3800", "precio": "24.50", "parcial": "9.31"},
        {"codigo": "0337010001", "descripcion": "HERRAMIENTAS MANUALES", "unidad": "%MO", "tipo": "equipo",
         "cantidad": "3.0000", "precio": "0.3653", "parcial": "1.10"},
    ],
    "pagina_pdf": 143, "texto_fuente": "Partida 04.02.01 MURO DE LADRILLO KK DE ARCILLA DE CABEZA",
}
EXPEDIENTE = {"entidad": "MUNICIPALIDAD DISTRITAL DE EJEMPLO", "procedimiento": "LP-SM-3-2026-MDE-1",
              "obra": "Vivienda de ejemplo", "fecha_precios": "08/2026", "lugar": "Arequipa",
              "apus": [APU_MURO], "advertencias": []}


class GeminiFalso:
    def __init__(self, respuesta: dict):
        self.respuesta, self.pedido = respuesta, None
        self.interactions = self

    def create(self, **pedido):
        self.pedido = pedido
        return SimpleNamespace(output_text=json.dumps(self.respuesta))


@pytest.fixture
def pdf(tmp_path):
    ruta = tmp_path / "expediente.pdf"
    ruta.write_bytes(b"%PDF-1.4\n% pdf de prueba\n")
    return ruta


def test_extraer_arma_el_pedido_y_valida(pdf):
    falso = GeminiFalso(EXPEDIENTE)
    ext = seace.extraer(pdf, [("05.01.01", "Muro de ladrillo KK de cabeza, mezcla 1:4", "m²")],
                        paginas=(120, 190), modelo="gemini-prueba", cliente=falso)
    assert ext.apus[0].item_tracer == "05.01.01" and ext.fecha_precios == "08/2026"
    doc, texto = falso.pedido["input"]
    assert doc["type"] == "document" and doc["mime_type"] == "application/pdf"
    assert doc["processing"]["page_options"] == {"start_page": 120, "end_page": 190,
                                                 "content_layers": ["page_image", "page_text"]}
    assert texto["type"] == "text" and "05.01.01 | Muro de ladrillo" in texto["text"]
    assert "No sumes" in texto["text"] and "páginas 120 a 190" in texto["text"]
    assert falso.pedido["model"] == "gemini-prueba"
    assert falso.pedido["response_format"]["schema"]["title"] == "ExtraccionSeace"


def test_verificar_tolera_redondeo_y_detecta_errores():
    apu = seace.ApuSeace.model_validate(APU_MURO)
    assert seace.verificar(apu) == []  # Σ parciales 118.34 vs 118.37: dentro de tolerancia
    malo = seace.ApuSeace.model_validate({**APU_MURO, "precio_unitario": "128.37"})
    assert any("Σ parciales" in p for p in seace.verificar(malo))
    insumos = [dict(APU_MURO["insumos"][0], parcial="36.85")] + APU_MURO["insumos"][1:]
    mal_insumo = seace.ApuSeace.model_validate({**APU_MURO, "insumos": insumos})
    assert any("OPERARIO" in p for p in seace.verificar(mal_insumo))
    ilegible = seace.ApuSeace.model_validate({**APU_MURO, "precio_unitario": "1l8.37"})
    assert seace.verificar(ilegible) == ["precio unitario ilegible: '1l8.37'"]


def test_confirmada_queda_como_precio_de_referencia(tmp_path, pdf):
    assert seace.precios_referencia(tmp_path) == {}  # sin archivo: nada
    ext = seace.ExtraccionSeace.model_validate(EXPEDIENTE)
    [p] = seace.guardar_propuestas(ext, pdf, data=tmp_path)
    assert p["estado"] == "propuesta" and p["problemas"] == []
    fuente = "SEACE · MUNICIPALIDAD DISTRITAL DE EJEMPLO · LP-SM-3-2026-MDE-1 · precios 08/2026 · expediente.pdf p. 143"
    assert p["fuente"] == fuente
    assert seace.precios_referencia(tmp_path) == {}  # propuesta sin confirmar: no es referencia

    seace.cambiar_estado("05.01.01", "confirmada", data=tmp_path)
    ref = seace.precios_referencia(str(tmp_path))  # acepta str o Path
    assert ref == {"05.01.01": (Decimal("118.37"), fuente)}
    assert isinstance(ref["05.01.01"][0], Decimal)


def test_precios_referencia_no_cambian_el_motor(tmp_path, pdf):
    """Aunque data/precios_confirmados.json exista, el motor sigue con el catálogo y los APU de apu.json."""
    data = tmp_path / "data"
    shutil.copytree(DATA, data, ignore=shutil.ignore_patterns("versiones.jsonl", "plantillas_confirmadas.json",
                                                               "precios_confirmados.json", "seace"))
    seace.guardar_propuestas(seace.ExtraccionSeace.model_validate(EXPEDIENTE), pdf, data=data)
    seace.cambiar_estado("05.01.01", "confirmada", data=data)
    assert seace.precios_referencia(data)["05.01.01"][0] == Decimal("118.37")

    motor = Motor(data=data, versiones=tmp_path / "versiones.jsonl")
    assert motor.apu("05.01.01").precio_unitario == Decimal("95.00")  # sigue el precio de apu.json
    assert not motor.apu("05.01.01").fuente.startswith("SEACE")
    assert motor.presupuesto(3).costo_directo == Decimal("48244.32")  # números dorados intactos


def test_precios_referencia_omite_precios_ilegibles(tmp_path):
    seace.ruta_confirmados(tmp_path).write_text(json.dumps({"apu": [
        {"item": "05.01.01", "precio_unitario": "None", "fuente": "SEACE · x.pdf p. 1"},
        {"item": "08.01.01", "precio_unitario": "12.50", "fuente": "SEACE · x.pdf p. 2"}]}), encoding="utf-8")
    assert seace.precios_referencia(tmp_path) == {"08.01.01": (Decimal("12.50"), "SEACE · x.pdf p. 2")}


def test_importa_sin_google_genai():
    import subprocess
    import sys
    # En un proceso aparte, con google bloqueado: el módulo carga, verifica y lee referencias sin google-genai.
    codigo = ("import sys; sys.modules['google'] = None; sys.modules['google.genai'] = None\n"
              "from tracer.ia import seace\n"
              "assert seace.precios_referencia('no-existe') == {}\n"
              "try:\n    seace._cliente()\nexcept SystemExit as e:\n    assert 'google-genai' in str(e), e\n")
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, cwd=DATA.parent)
    assert r.returncode == 0, r.stderr


def test_no_confirma_con_problemas_salvo_forzar(tmp_path, pdf):
    malo = {**EXPEDIENTE, "apus": [{**APU_MURO, "precio_unitario": "128.37"}]}
    seace.guardar_propuestas(seace.ExtraccionSeace.model_validate(malo), pdf, data=tmp_path)
    with pytest.raises(SystemExit, match="problemas de verificación"):
        seace.cambiar_estado("05.01.01", "confirmada", data=tmp_path)
    seace.cambiar_estado("05.01.01", "rechazada", data=tmp_path)
    assert not seace.ruta_confirmados(tmp_path).exists()
    with pytest.raises(SystemExit, match="No hay propuesta pendiente"):
        seace.cambiar_estado("05.01.01", "confirmada", data=tmp_path)


def test_sin_precios_confirmados_los_numeros_dorados_no_cambian(tmp_path):
    motor = Motor(versiones=tmp_path / "versiones.jsonl")
    assert motor.presupuesto(3).costo_directo == Decimal("48244.32")


def test_cliente_sin_clave_avisa(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    with pytest.raises(SystemExit, match="google-genai|GEMINI_API_KEY"):
        seace._cliente()
