"""Importador del Desafío 3.

- Pruebas con un mini-proyecto sintético (siempre corren, también en la CI): reglas de metrado,
  redondeo, efectos cantidad/precio, cambios y auditoría.
- Pruebas con los datos oficiales (data/desafio3/, fuera de git): se saltan si no están.
"""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from tracer.contratos import EventoRanuras
from tracer.desafio import auditoria, cargar, reglas
from tracer.desafio.motor_desafio import V01, V02, crear_motor_desafio

OFICIAL = Path(__file__).resolve().parents[1] / "data" / "desafio3"
D = Decimal


def reg(id, familia, v="V01", **kw):
    base = {"id": id, "version": v, "especialidad": "X", "familia": familia, "nivel": 1, "departamento": None,
            "tipo": None, "x1_m": None, "y1_m": None, "z1_m": None, "x2_m": None, "y2_m": None, "z2_m": None,
            "longitud_m": None, "ancho_m": None, "altura_m": None, "espesor_m": None, "area_bruta_m2": None,
            "area_huecos_m2": None, "cantidad": None, "unidad_cantidad": None, "id_anfitrion": None,
            "material": None, "origen": "prueba"}
    base.update(kw)
    return base


def mini_proyecto(carpeta: Path) -> Path:
    """1 columna, 1 viga, 1 losa, muro M01 con puerta y ventana, piso P01, tomacorrientes (V01 y V02)."""
    def version(v, col, alt, esp, luz, w, mat, tomas):
        return [
            reg("C-N1-A1", "Columna", v, longitud_m=col, ancho_m=col, altura_m=alt, z2_m=alt),
            reg("VX-N1-A1-B1", "Viga X", v, longitud_m=luz, ancho_m=0.3, altura_m=0.6, espesor_m=esp),
            reg("L-N1", "Losa", v, area_bruta_m2=360, area_huecos_m2=17.2, espesor_m=esp),
            reg("N1-D01-M01", "Muro exterior", v, longitud_m=5, altura_m=2.6, espesor_m=0.15),
            reg("N1-D01-D01", "Puerta", v, ancho_m=0.9, altura_m=2.1, cantidad=1, id_anfitrion="N1-D01-M01"),
            reg("N1-D01-W01", "Ventana", v, ancho_m=w[0], altura_m=w[1], id_anfitrion="N1-D01-M01"),
            reg("N1-D01-P01", "Piso sala-comedor", v, area_bruta_m2=20, material=mat),
            reg("N1-D01-E02", "Salida de tomacorriente", v, cantidad=tomas),
        ]
    catalogo = [{"codigo": c, "descripcion": d, "unidad": u, "precio": p} for c, d, u, p in [
        ("EST-003", "Concreto en columnas", "m³", 510.0), ("EST-004", "Concreto en vigas", "m³", 490.0),
        ("EST-005", "Concreto en losas", "m³", 470.0), ("EST-006", "Acero de refuerzo", "kg", 6.5),
        ("EST-007", "Encofrado de columnas", "m²", 85.0), ("EST-008", "Encofrado de vigas", "m²", 80.0),
        ("EST-009", "Encofrado de losas", "m²", 65.0), ("ARQ-001", "Muro de ladrillo de 15 cm", "m²", 95.0),
        ("ARQ-002", "Tarrajeo interior", "m²", 38.0), ("ARQ-003", "Tarrajeo exterior", "m²", 45.0),
        ("ARQ-004", "Pintura interior", "m²", 18.0), ("ARQ-005", "Pintura exterior", "m²", 24.0),
        ("ARQ-006", "Piso cerámico", "m²", 85.0), ("ARQ-007", "Piso porcelanato", "m²", 125.0),
        ("ARQ-009", "Puerta de madera", "und.", 650.0), ("ARQ-010", "Ventana de aluminio y vidrio", "m²", 380.0),
        ("ARQ-011", "Impermeabilización de cubierta", "m²", 55.0), ("ELE-002", "Salida de tomacorriente", "pto.", 125.0)]]
    datos = {
        "naturaleza": "Mini-proyecto de prueba", "catalogo": catalogo,
        "apu": [{"codigo": "ARQ-001", "descripcion": "Muro", "unidad": "m²", "origen": "prueba", "recursos": [
            {"recurso": "Operario", "unidad": "hh", "consumo": 0.8, "precio": 25},
            {"recurso": "Peón", "unidad": "hh", "consumo": 0.8, "precio": 20},
            {"recurso": "Ladrillo", "unidad": "und.", "consumo": 40, "precio": 1.1},
            {"recurso": "Mortero", "unidad": "m³", "consumo": 0.03, "precio": 400},
            {"recurso": "Herramientas", "unidad": "% MO", "consumo": 0.08333333333333333, "precio": 36}]}],
        "versiones": {"V01": version("V01", 0.4, 2.8, 0.2, 4.35, (1.5, 1.2), "Cerámico", 8),
                      "V02": version("V02", 0.45, 2.75, 0.25, 4.3, (1.8, 1.5), "Porcelanato", 12)},
        "cambios": [{"elemento": "Acero", "alcance": "EST-006", "variable": "S/ por kg", "V01": 6.5, "V02": 7.2},
                    {"elemento": "Cemento", "alcance": "Opcional", "variable": "S/ por bolsa", "V01": 30, "V02": 34}],
        "economia": {"gastos_generales_pct_cd": 10, "utilidad_pct_cd": 8, "igv_pct_subtotal": 18},
        "reglas": {}, "notas_datos": [],
        "auditoria": {"advertencia": "prueba", "registros": [
            {"id": "N1-D01-M01", "codigo": "ARQ-001", "unidad": "m²", "cantidad": 9.31, "precio": 95, "parcial_declarado": 884.45},
            {"id": "N1-D01-M01", "codigo": "ARQ-001", "unidad": "m²", "cantidad": 9.31, "precio": 95, "parcial_declarado": 884.45},
            {"id": "C-N1-A1", "codigo": "EST-003", "unidad": "m²", "cantidad": 0.448, "precio": 510, "parcial_declarado": 228.48},
            {"id": "N1-D01-P01", "codigo": "ARQ-006", "unidad": "m²", "cantidad": 20, "precio": 850, "parcial_declarado": 17000},
            {"id": "N1-D01-D01", "codigo": "ARQ-009", "unidad": "und.", "cantidad": 1, "precio": 650, "parcial_declarado": 560},
            {"id": "N1-D01-E02", "codigo": None, "unidad": "pto.", "cantidad": 9, "precio": 125, "parcial_declarado": 1125}]},
    }
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / cargar.ARCHIVO_JSON).write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return carpeta


@pytest.fixture
def mini(tmp_path):
    return crear_motor_desafio(mini_proyecto(tmp_path / "mini"))


def partida(p, item):
    return next(x for x in p.partidas if x.item == item)


# --- reglas de metrado (SUPUESTOS.md) ---
def test_reglas_estructura(mini):
    p = mini.presupuesto(1)
    assert partida(p, "EST-003").metrado == D("0.448")                    # 0.40 × 0.40 × 2.80
    assert partida(p, "EST-007").metrado == D("4.48")                     # 2 × (0.40 + 0.40) × 2.80
    assert partida(p, "EST-004").metrado == D("0.522")                    # 4.35 × 0.30 × (0.60 − 0.20)
    assert partida(p, "EST-008").metrado == D("4.785")                    # 4.35 × (0.30 + 2 × 0.40)
    assert partida(p, "EST-005").metrado == D("68.56")                    # (360 − 17.2) × 0.20
    assert partida(p, "EST-009").metrado == D("342.8") - D("1.305") - D("0.16")  # neta − vigas − columnas
    acero = D("0.448") * 120 + D("0.522") * 140 + D("68.56") * 90
    assert partida(p, "EST-006").metrado == acero


def test_reglas_arquitectura_y_vanos(mini):
    p = mini.presupuesto(1)
    for item in ("ARQ-001", "ARQ-002", "ARQ-003", "ARQ-004", "ARQ-005"):
        assert partida(p, item).metrado == D("9.31")                      # 5 × 2.6 − 0.9 × 2.1 − 1.5 × 1.2
    assert partida(p, "ARQ-010").metrado == D("1.80")
    assert partida(p, "ARQ-006").metrado == 20 and partida(p, "ARQ-007").metrado == 0
    assert partida(p, "ARQ-009").metrado == 1 and partida(p, "ELE-002").metrado == 8
    assert partida(p, "ARQ-011").metrado == 0 and partida(p, "ARQ-011").origen == "manual"  # fuera de alcance
    lineas = partida(p, "ARQ-001").lineas
    assert {ln.guid for ln in lineas} == {"N1-D01-M01", "N1-D01-D01", "N1-D01-W01"}       # trazable a elementos
    assert all(ln.regla == "muros" for ln in lineas)


def test_redondeo_al_final_y_economia(mini):
    p = mini.presupuesto(1)
    ec = partida(p, "EST-008")
    assert ec.parcial == D("382.80")                                      # 4.785 × 80 sin redondear el metrado
    cd = sum(x.parcial for x in p.partidas)
    assert p.costo_directo == cd
    assert p.gastos_generales == (cd * D("0.10")).quantize(D("0.01"))
    assert p.utilidad == (cd * D("0.08")).quantize(D("0.01"))
    assert p.igv == ((cd + p.gastos_generales + p.utilidad) * D("0.18")).quantize(D("0.01"))
    assert p.total == cd + p.gastos_generales + p.utilidad + p.igv


def test_escenario_v02_reproduce_los_registros_v02(mini):
    esc = {r["id"]: r for r in mini.registros(V02)}
    for r in mini.datos.registros["V02"]:
        assert {k: v for k, v in esc[r["id"]].items() if k != "version"} == {k: v for k, v in r.items() if k != "version"}


def test_efectos_cantidad_y_precio(mini):
    efectos = {e.item: e for e in mini.efectos(1, 2)}
    acero = efectos["EST-006"]
    assert acero.precio_antes == D("6.5") and acero.precio_despues == D("7.2")
    assert acero.efecto_precio + acero.efecto_cantidad == acero.variacion
    assert abs(acero.efecto_precio - (D("0.7") * acero.cantidad_despues)) <= D("0.01")
    assert efectos["ARQ-010"].efecto_precio == 0 and efectos["ARQ-010"].efecto_cantidad == D("342.00")  # 0.9 m² × 380


def test_variacion_por_cambio_suma_el_total(mini):
    vc = mini.variacion_por_cambio()
    suma = sum(c["variacion_cd"] for c in vc["cambios"].values()) + vc["interaccion"]
    assert suma == vc["variacion_cd"] == mini.presupuesto(2).costo_directo - mini.presupuesto(1).costo_directo
    ventana = vc["cambios"]["R1"]["partidas"]
    assert ventana["ARQ-010"] == D("342.00") and ventana["ARQ-001"] == D("-85.50")  # −0.9 m² × 95
    assert vc["cambios"]["R5"]["variacion_cd"] == D("500.00")                       # +4 tomas × 125
    assert set(vc["cambios"]) == {"R1", "R2", "R3", "R4", "R5", "R6"} and "No aplicado" in vc["cemento"]
    # el precio del acero se valora sobre las cantidades finales, igual que el efecto precio por partida
    acero = next(e for e in mini.efectos(1, 2) if e.item == "EST-006")
    assert vc["cambios"]["R6"]["tipo"] == "precio" and vc["cambios"]["R6"]["variacion_cd"] == acero.efecto_precio


def test_fachada_como_motor(mini):
    avisos = []
    mini.suscribir(avisos.append)
    assert [v.fuente for v in mini.versiones] == ["contrato", "modelo"]
    v = mini.aplicar_ranuras(EventoRanuras({"R1": "v01"}, {"R1": 10}, "camara"))  # cámara: vuelve la ventana V01
    assert v.version == 3 and avisos == [v] and mini.registro.actual is v
    # ventana 2.70 → 1.80 m²: −0.9 × 380 en ARQ-010 y +0.9 m² de muro, tarrajeo y pintura (95+38+45+18+24)
    assert mini.presupuesto(3).costo_directo == mini.presupuesto(2).costo_directo - D("342.00") + D("198.00")
    assert mini.aplicar_ranuras(EventoRanuras({"R1": "v01"}, {}, "camara")) is None
    with pytest.raises(ValueError):
        mini.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {}, "manual"))
    assert mini.apu("ARQ-001").precio_unitario == D("95.0") and len(mini.apu("ARQ-001").insumos) == 5
    assert sum(i.parcial for i in mini.apu("ARQ-001").insumos) == D("95.00")
    assert mini.apu("EST-006").precio_unitario == D("7.2")                  # precio de la versión actual
    assert mini.elemento("N1-D01-W01").anfitrion == "N1-D01-M01" and mini.pendientes_ia() == []
    assert any("ARQ-010" in linea for linea in mini.explicar(1, 2)[0])


def test_auditoria(mini):
    obs, res = auditoria.auditar(mini.datos)
    tipos = {(o.fila, o.tipo) for o in obs}
    assert (3, "duplicado") in tipos
    assert (4, "unidad distinta al catálogo") in tipos
    assert (5, "P.U. distinto al catálogo") in tipos
    assert (6, "parcial mal multiplicado") in tipos
    assert (7, "código nulo") in tipos and (7, "cantidad distinta al metrado propio") in tipos
    estado = {r.fila: (r.estado, r.impacto) for r in res}
    assert estado[2] == ("control correcto", D("0.00"))
    assert estado[3] == ("con errores", D("884.45"))
    assert estado[5] == ("con errores", D("15300.00"))
    assert estado[6] == ("con errores", D("-90.00"))
    assert estado[7] == ("con errores", D("125.00"))  # 9 tomas declaradas, el elemento tiene 8


def test_xlsx_estandar(tmp_path):
    import zipfile
    ruta = tmp_path / "mini.xlsx"
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="Hoja" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<si><t>Código</t></si><si><t>ARQ-001</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>P.U.</t></is></c></row>'
                   '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>95</v></c></row></sheetData></worksheet>')
    from tracer.desafio import xlsx
    assert xlsx.tabla(xlsx.hojas(ruta)["Hoja"]) == [{"Código": "ARQ-001", "P.U.": "95"}]


# --- datos oficiales (se saltan si no están: el repo es público y no los incluye) ---
oficial = pytest.mark.skipif(not (OFICIAL / cargar.ARCHIVO_JSON).exists(),
                             reason="faltan los datos oficiales en data/desafio3/")


@pytest.fixture(scope="module")
def motor_oficial():
    return crear_motor_desafio(OFICIAL)


@oficial
def test_oficial_datos_consistentes(motor_oficial):
    assert cargar.verificar(motor_oficial.datos) == []
    assert len(motor_oficial.datos.registros["V01"]) == len(motor_oficial.datos.registros["V02"]) == 520
    assert motor_oficial.sin_regla(1) == motor_oficial.sin_regla(2) == []
    esc = {r["id"]: r for r in motor_oficial.registros(V02)}
    assert all({k: v for k, v in esc[r["id"]].items() if k != "version"} == {k: v for k, v in r.items() if k != "version"}
               for r in motor_oficial.datos.registros["V02"])


@oficial
def test_oficial_totales(motor_oficial):
    # Números de referencia para el contraste de Precisión (SUPUESTOS.md). Si cambian, cambió un supuesto.
    p1, p2 = motor_oficial.presupuesto(1), motor_oficial.presupuesto(2)
    assert (p1.costo_directo, p1.total) == (D("832093.00"), D("1158606.29"))
    assert (p2.costo_directo, p2.total) == (D("954969.80"), D("1329699.94"))
    assert partida(p1, "ARQ-001").metrado == D("307.04") and partida(p2, "ARQ-001").metrado == D("292.64")
    assert partida(p1, "EST-003").metrado == D("35.84") and partida(p2, "EST-005").metrado == D("342.80")


@oficial
def test_oficial_variacion_por_cambio(motor_oficial):
    vc = motor_oficial.variacion_por_cambio()
    c = {r: x["variacion_cd"] for r, x in vc["cambios"].items()}
    assert c == {"R1": D("2304.00"), "R2": D("12800.00"), "R3": D("14496.10"), "R4": D("54152.80"),
                 "R5": D("8000.00"), "R6": D("31243.00")}  # acero: (7.20 − 6.50) × 44,632.86 kg (q₂)
    assert vc["interaccion"] == D("-119.10") and vc["variacion_cd"] == D("122876.80")  # columnas × losas
    # Coincide con el efecto precio por partida y con el cálculo independiente (SUPUESTOS.md)
    acero = next(e for e in motor_oficial.efectos(1, 2) if e.item == "EST-006")
    assert acero.efecto_precio == vc["cambios"]["R6"]["variacion_cd"]


@oficial
def test_oficial_auditoria(motor_oficial):
    obs, res = auditoria.auditar(motor_oficial.datos)
    assert [(o.fila, o.tipo) for o in obs] == [(3, "duplicado"), (4, "código nulo"), (5, "unidad distinta al catálogo"),
                                               (6, "P.U. distinto al catálogo"), (7, "parcial mal multiplicado")]
    assert [r.fila for r in res if r.estado == "control correcto"] == [2, 8, 9, 10]
    assert sum(r.impacto for r in res) == D("16094.45")


@oficial
def test_oficial_cli(capsys):
    from tracer.desafio.__main__ import main
    assert main([str(OFICIAL), "--version", "V02", "--comparar", "V01", "--auditar", "--sin_partidas"]) == 0
    salida = capsys.readouterr().out
    assert "1,329,699.94" in salida and "Δ 122,876.80" in salida
    assert "Interacción entre cambios" in salida and "Impacto total: 16,094.45" in salida


def test_reglas_metrado_de_elemento():
    regs = [reg("N1-D01-M02", "Muro exterior", longitud_m=3.8, altura_m=2.6, espesor_m=0.15)]
    assert reglas.metrado_de_elemento(regs, "N1-D01-M02", "ARQ-001") == D("9.88")
    assert reglas.metrado_de_elemento(regs, "N1-D01-M02", "ARQ-010") is None


def test_desde_v01_para_la_demo_en_vivo(tmp_path):
    m = crear_motor_desafio(mini_proyecto(tmp_path / "mini"), desde="V01")
    assert [v.version for v in m.versiones] == [1] and m.registro.actual.ranuras == V01
    v = m.aplicar_ranuras(EventoRanuras({"R1": "v02"}, {"R1": 11}, "camara"))
    assert v.version == 2 and m.presupuesto(2).costo_directo - m.presupuesto(1).costo_directo == D("144.00")
    with pytest.raises(ValueError):
        crear_motor_desafio(mini_proyecto(tmp_path / "otro"), desde="V03")


@oficial
def test_oficial_camara_suma_el_cambio_de_todo_el_edificio():
    # Pitch: arranca en V01; la cámara ve la ventana W01 de 1.80×1.50 en la maqueta -> +2,304.00 (16 dptos)
    from tracer.captura import simulador
    from tracer.captura.camara import Captura
    m = crear_motor_desafio(OFICIAL, desde="V01")
    cfg = simulador.cfg_desafio()
    base = {r: "v01" for r in cfg["ranuras"]}
    cap = Captura(m, n=10)
    for _ in range(10):
        v = cap.procesar(simulador.plano(cfg, {**base, "R1": "v02"}))
    assert v.version == 2 and cap.etiquetas_activas() == {"R1": "▲ +S/ 2,304.00 · Ventana W01 1.80×1.50 m"}
