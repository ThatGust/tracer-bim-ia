"""Reglas de metrado del Desafío 3, tal como docs/desafio3/SUPUESTOS.md (fuente única de supuestos).

    metrados, sin_regla = metrar(registros)   # {partida: [LineaMetrado, ...]}, [registros sin regla]

Cada LineaMetrado lleva el id del elemento (guid) y el nombre de la regla: trazabilidad
elemento → regla → partida. Las cantidades se calculan con Decimal SIN redondear.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from tracer.contratos import LineaMetrado
from tracer.desafio.cargar import dec

ACERO_KG_M3 = {"Columna": Decimal(120), "Viga": Decimal(140), "Losa": Decimal(90)}
FUERA_DE_ALCANCE = {
    "EST-001": "Excavación: la fuente no incluye cimentaciones.",
    "EST-002": "Concreto en cimentaciones: la fuente no incluye cimentaciones.",
    "ARQ-008": "Contrazócalo: la fuente no da perímetros.",
    "ARQ-011": "Impermeabilización de cubierta: la fuente no da datos.",
}
TUBERIAS = {'Agua fría ½"': "SAN-001", 'Agua fría ¾"': "SAN-002", 'Desagüe 2"': "SAN-003", 'Desagüe 4"': "SAN-004"}
APARATOS = {"Inodoro": "SAN-005", "Lavatorio": "SAN-006", "Lavadero de cocina": "SAN-007", "Ducha": "SAN-008",
            "Puerta": "ARQ-009"}
ELECTRICAS = {"Salida de alumbrado": "ELE-001", "Salida de tomacorriente": "ELE-002",
              "Salida de interruptor": "ELE-003", "Tablero de distribución": "ELE-004",
              "Luminaria LED": "ELE-005", "Salida de comunicaciones": "ELE-006"}
PISOS = {"cerámico": "ARQ-006", "ceramico": "ARQ-006", "porcelanato": "ARQ-007"}
CARAS_MURO = (("ARQ-001", "muro"), ("ARQ-002", "tarrajeo interior"), ("ARQ-003", "tarrajeo exterior"),
              ("ARQ-004", "pintura interior"), ("ARQ-005", "pintura exterior"))


def _linea(item, desc, guid, parcial, regla, veces=Decimal(1), largo=None, ancho=None, alto=None) -> LineaMetrado:
    return LineaMetrado(item, desc, guid, veces, largo, ancho, alto, parcial, regla)


def metrar(registros: list[dict]) -> tuple[dict[str, list[LineaMetrado]], list[dict]]:
    """Aplica todas las reglas a los registros de UNA versión."""
    out: dict[str, list[LineaMetrado]] = defaultdict(list)
    sin_regla: list[dict] = []
    vanos = defaultdict(list)
    for r in registros:
        if r.get("id_anfitrion"):
            vanos[r["id_anfitrion"]].append(r)
    # Proyección en planta de vigas y columnas por nivel (para el encofrado de losas).
    proy_vigas, proy_cols = defaultdict(Decimal), defaultdict(Decimal)
    for r in registros:
        if r["familia"] in ("Viga X", "Viga Y"):
            proy_vigas[r["nivel"]] += dec(r["longitud_m"]) * dec(r["ancho_m"])
        elif r["familia"] == "Columna":
            proy_cols[r["nivel"]] += dec(r["longitud_m"]) * dec(r["ancho_m"])

    for r in registros:
        fam, rid = r["familia"], r["id"]
        L, A, H, E = (dec(r.get(k)) for k in ("longitud_m", "ancho_m", "altura_m", "espesor_m"))
        if fam == "Columna":
            vol = L * A * H
            out["EST-003"].append(_linea("EST-003", f"Columna {rid}", rid, vol, "columnas_concreto", largo=L, ancho=A, alto=H))
            out["EST-007"].append(_linea("EST-007", f"Columna {rid}", rid, 2 * (L + A) * H, "columnas_encofrado",
                                         veces=Decimal(2), largo=L + A, alto=H))
            out["EST-006"].append(_linea("EST-006", f"Acero estimado columna {rid} ({vol} m³ × 120 kg/m³)", rid,
                                         vol * ACERO_KG_M3["Columna"], "acero_estimado_kg_m3.columnas",
                                         veces=ACERO_KG_M3["Columna"]))
        elif fam in ("Viga X", "Viga Y"):
            h_libre = H - E
            vol = L * A * h_libre
            out["EST-004"].append(_linea("EST-004", f"{fam} {rid}", rid, vol, "vigas_concreto", largo=L, ancho=A, alto=h_libre))
            out["EST-008"].append(_linea("EST-008", f"{fam} {rid}", rid, L * (A + 2 * h_libre), "vigas_encofrado",
                                         largo=L, ancho=A + 2 * h_libre))
            out["EST-006"].append(_linea("EST-006", f"Acero estimado {fam.lower()} {rid} ({vol} m³ × 140 kg/m³)", rid,
                                         vol * ACERO_KG_M3["Viga"], "acero_estimado_kg_m3.vigas",
                                         veces=ACERO_KG_M3["Viga"]))
        elif fam == "Losa":
            neta = dec(r["area_bruta_m2"]) - dec(r.get("area_huecos_m2") or 0)
            vol = neta * E
            out["EST-005"].append(_linea("EST-005", f"Losa {rid} (área neta {neta} m²)", rid, vol, "losas_concreto",
                                         largo=neta, alto=E))
            n = r["nivel"]
            out["EST-009"].append(_linea("EST-009", f"Losa {rid}: área neta", rid, neta, "losas_encofrado"))
            out["EST-009"].append(_linea("EST-009", f"Losa {rid}: − proyección de vigas del nivel {n}", rid,
                                         -proy_vigas[n], "losas_encofrado", veces=Decimal(-1)))
            out["EST-009"].append(_linea("EST-009", f"Losa {rid}: − proyección de columnas del nivel {n}", rid,
                                         -proy_cols[n], "losas_encofrado", veces=Decimal(-1)))
            out["EST-006"].append(_linea("EST-006", f"Acero estimado losa {rid} ({vol} m³ × 90 kg/m³)", rid,
                                         vol * ACERO_KG_M3["Losa"], "acero_estimado_kg_m3.losas",
                                         veces=ACERO_KG_M3["Losa"]))
        elif fam == "Muro exterior":
            bruta = L * H
            for item, cara in CARAS_MURO:
                out[item].append(_linea(item, f"Muro {rid} ({cara}): área bruta", rid, bruta,
                                        "muros" if item == "ARQ-001" else "tarrajeo_pintura", largo=L, alto=H))
                for v in vanos.get(rid, []):
                    area_v = dec(v["ancho_m"]) * dec(v["altura_m"])
                    out[item].append(_linea(item, f"Muro {rid} ({cara}): − vano {v['familia'].lower()} {v['id']}",
                                            v["id"], -area_v, "muros" if item == "ARQ-001" else "tarrajeo_pintura",
                                            veces=Decimal(-1), ancho=dec(v["ancho_m"]), alto=dec(v["altura_m"])))
        elif fam == "Ventana":
            out["ARQ-010"].append(_linea("ARQ-010", f"Ventana {rid}", rid, A * H, "ventanas", ancho=A, alto=H))
        elif fam.startswith("Piso"):
            item = PISOS.get((r.get("material") or "").strip().lower())
            if item is None:
                sin_regla.append(r)
                continue
            out[item].append(_linea(item, f"{fam} {rid} ({r.get('material')})", rid, dec(r["area_bruta_m2"]), "pisos"))
        elif fam in TUBERIAS:
            item = TUBERIAS[fam]
            out[item].append(_linea(item, f"{fam} {rid}", rid, L, "tuberias", largo=L))
        elif fam in APARATOS:
            item = APARATOS[fam]
            cant = dec(r.get("cantidad")) or Decimal(1)
            out[item].append(_linea(item, f"{fam} {rid}", rid, cant, "puertas_aparatos", veces=cant))
        elif fam in ELECTRICAS:
            item = ELECTRICAS[fam]
            cant = dec(r.get("cantidad")) or Decimal(1)
            out[item].append(_linea(item, f"{fam} {rid}", rid, cant, "electricidad", veces=cant))
        else:
            sin_regla.append(r)
    return dict(out), sin_regla


def metrado_de_elemento(registros: list[dict], rid: str, item: str) -> Decimal | None:
    """Metrado propio de UN elemento para UNA partida (para la auditoría). None si no aplica."""
    metrados, _ = metrar(registros)
    lineas = [ln for ln in metrados.get(item, []) if ln.guid == rid or (item.startswith("ARQ-00") and
              ln.descripcion.startswith(f"Muro {rid} "))]
    if not lineas:
        return None
    return sum((ln.parcial for ln in lineas), Decimal(0))
