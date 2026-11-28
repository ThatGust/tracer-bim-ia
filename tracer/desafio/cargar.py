"""Carga los datos oficiales del Desafío 3 (carpeta data/desafio3/, fuera de git).

    datos = cargar("data/desafio3")
    datos.registros["V01"]       # 520 registros de elementos (dicts del JSON oficial)
    datos.catalogo["ARQ-001"]    # PartidaCatalogo(codigo, descripcion, unidad, precio)
    datos.apus["ARQ-001"]        # tracer.contratos.Apu con sus insumos

Fuente principal: 09_Datos_del_Proyecto.json (trae geometría, catálogo, APU, versiones, cambios,
reglas y auditoría). Si están los .xlsx/.csv, se usan para verificar que coincidan (ver `verificar`).
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from tracer.contratos import Apu, Elemento, Insumo
from tracer.desafio import xlsx

ARCHIVO_JSON = "09_Datos_del_Proyecto.json"
FUENTE_CATALOGO = "Catálogo oficial Desafío 3 (05_Catalogo_de_Partidas.xlsx; PDF D3 pp. 6-7)"
FUENTE_APU = "APU oficial Desafío 3 (06_APU.xlsx)"

# Familia del desafío -> clase IFC equivalente (para agrupar en el árbol de la app).
CLASE_IFC = {
    "Columna": "IfcColumn", "Viga X": "IfcBeam", "Viga Y": "IfcBeam", "Losa": "IfcSlab",
    "Muro exterior": "IfcWall", "Puerta": "IfcDoor", "Ventana": "IfcWindow",
    "Piso sala-comedor": "IfcCovering", "Piso dormitorio": "IfcCovering",
    'Agua fría ½"': "IfcPipeSegment", 'Agua fría ¾"': "IfcPipeSegment",
    'Desagüe 2"': "IfcPipeSegment", 'Desagüe 4"': "IfcPipeSegment",
    "Inodoro": "IfcSanitaryTerminal", "Lavatorio": "IfcSanitaryTerminal",
    "Lavadero de cocina": "IfcSanitaryTerminal", "Ducha": "IfcSanitaryTerminal",
    "Salida de alumbrado": "IfcOutlet", "Salida de tomacorriente": "IfcOutlet",
    "Salida de interruptor": "IfcSwitchingDevice", "Salida de comunicaciones": "IfcOutlet",
    "Tablero de distribución": "IfcElectricDistributionBoard", "Luminaria LED": "IfcLightFixture",
}
CAMPOS_NUMERICOS = ("longitud_m", "ancho_m", "altura_m", "espesor_m", "area_bruta_m2", "area_huecos_m2", "cantidad")


def dec(x) -> Decimal | None:
    """Número del JSON/CSV a Decimal exacto (vía texto, sin errores binarios). None se queda None."""
    if x is None or x == "":
        return None
    return Decimal(str(x))


@dataclass(frozen=True)
class PartidaCatalogo:
    codigo: str
    descripcion: str
    unidad: str
    precio: Decimal


@dataclass
class DatosDesafio:
    carpeta: Path
    bruto: dict
    catalogo: dict[str, PartidaCatalogo]
    apus: dict[str, Apu]
    registros: dict[str, list[dict]]           # "V01"/"V02" -> registros tal cual el JSON
    cambios: list[dict]
    reglas: dict
    economia: dict
    auditoria: list[dict]
    notas: list[str] = field(default_factory=list)

    @property
    def naturaleza(self) -> str:
        return self.bruto.get("naturaleza", "")


def _tipo_insumo(recurso: str) -> str:
    r = recurso.lower()
    if r.startswith(("operario", "oficial", "peón", "peon", "capataz")):
        return "mano_obra"
    if r.startswith(("herramienta", "equipo", "mezcladora", "vibrador")):
        return "equipo"
    return "material"


def cargar(carpeta: str | Path) -> DatosDesafio:
    carpeta = Path(carpeta)
    ruta = carpeta / ARCHIVO_JSON
    if not ruta.exists():
        raise FileNotFoundError(f"No está {ruta}. Copia ahí los archivos oficiales del Desafío 3.")
    o = json.loads(ruta.read_text(encoding="utf-8"))
    catalogo = {c["codigo"]: PartidaCatalogo(c["codigo"], c["descripcion"], c["unidad"], dec(c["precio"]))
                for c in o["catalogo"]}
    apus = {}
    for codigo, p in catalogo.items():
        insumos = ()
        fuente = FUENTE_CATALOGO
        a = next((x for x in o.get("apu", []) if x["codigo"] == codigo), None)
        if a:
            fuente = f"{FUENTE_APU} · {a.get('origen', '')}".strip(" ·")
            insumos = tuple(Insumo(f"{codigo}.{i + 1:02d}", r["recurso"], r["unidad"], _tipo_insumo(r["recurso"]),
                                   dec(r["consumo"]), dec(r["precio"]), fuente)
                            for i, r in enumerate(a["recursos"]))
        apus[codigo] = Apu(codigo, p.descripcion, p.unidad, p.precio, insumos, fuente)
    return DatosDesafio(
        carpeta=carpeta, bruto=o, catalogo=catalogo, apus=apus,
        registros={k: list(v) for k, v in o["versiones"].items()},
        cambios=list(o.get("cambios", [])), reglas=dict(o.get("reglas", {})),
        economia=dict(o.get("economia", {})), auditoria=list(o.get("auditoria", {}).get("registros", [])),
        notas=list(o.get("notas_datos", [])),
    )


def a_elemento(r: dict) -> Elemento:
    """Registro del desafío -> tracer.contratos.Elemento (guid = id del registro: trazabilidad)."""
    cantidades = {k: float(r[k]) for k in CAMPOS_NUMERICOS if r.get(k) is not None}
    nombre = f"{r['familia']} {r['id']}"
    return Elemento(guid=r["id"], clase=CLASE_IFC.get(r["familia"], "IfcBuildingElementProxy"), nombre=nombre,
                    material=r.get("material"), nivel=f"Nivel {r['nivel']}" if r.get("nivel") else None,
                    cantidades=cantidades, anfitrion=r.get("id_anfitrion"))


def verificar(datos: DatosDesafio) -> list[str]:
    """Contrasta el JSON con los .csv/.xlsx oficiales si están. Devuelve diferencias (vacío = coinciden)."""
    problemas = []
    c = datos.carpeta
    ruta_csv = c / "04_Elementos_BIM.csv"
    if ruta_csv.exists():
        with ruta_csv.open(encoding="utf-8-sig", newline="") as f:
            filas = list(csv.DictReader(f))
        por_id = {r["id"]: r for r in datos.registros["V01"]}
        if len(filas) != len(por_id):
            problemas.append(f"CSV con {len(filas)} filas; JSON V01 con {len(por_id)}")
        for fila in filas:
            r = por_id.get(fila["id"])
            if r is None:
                problemas.append(f"{fila['id']}: está en el CSV y no en el JSON")
                continue
            for k in CAMPOS_NUMERICOS:
                if dec(fila.get(k)) != dec(r.get(k)):
                    problemas.append(f"{fila['id']}.{k}: CSV {fila.get(k)!r} ≠ JSON {r.get(k)!r}")
    ruta_cat = c / "05_Catalogo_de_Partidas.xlsx"
    if ruta_cat.exists():
        hoja = next(iter(xlsx.hojas(ruta_cat).values()))
        filas = xlsx.tabla(hoja)
        col_pu = next((k for k in (filas[0] if filas else {}) if k and k.startswith("P.U.")), None)
        vistos = set()
        for f in filas:
            codigo = f.get("Código")
            vistos.add(codigo)
            if codigo not in datos.catalogo:
                problemas.append(f"{codigo}: está en el xlsx y no en el JSON")
            elif dec(f.get(col_pu)) != datos.catalogo[codigo].precio:
                problemas.append(f"{codigo}: xlsx {f.get(col_pu)} ≠ JSON {datos.catalogo[codigo].precio}")
        problemas += [f"{c}: está en el JSON y no en el xlsx" for c in sorted(set(datos.catalogo) - vistos)]
    return problemas
