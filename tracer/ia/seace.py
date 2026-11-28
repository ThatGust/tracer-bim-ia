"""Precios de REFERENCIA desde expedientes técnicos del SEACE con Gemini (solo contraste).

La IA TRANSCRIBE los APU impresos en el PDF y cita la página; el código VERIFICA que los números
cuadren (Decimal, sin IA); una persona CONFIRMA. Nunca la IA calcula.

SEACE es SOLO contraste: los precios confirmados NO entran al motor ni reemplazan el catálogo oficial
ni los APU de data/apu.json. Se leen con `precios_referencia(data)` para un reporte
"catálogo oficial vs. referencia SEACE". Los montos del presupuesto los sigue calculando tracer/core.

    python -m tracer.ia.seace extraer data/seace/expediente.pdf --items 05.01.01 08.01.01 --paginas 120-190
    python -m tracer.ia.seace listar
    python -m tracer.ia.seace confirmar 05.01.01      # pasa a data/precios_confirmados.json (solo referencia)
    python -m tracer.ia.seace rechazar 08.01.01

Clave: GEMINI_API_KEY en .env. Modelo: TRACER_MODELO_SEACE (por defecto gemini-4-neon).
El paquete google-genai solo hace falta para `extraer` (se importa dentro de `_cliente`);
importar este módulo, verificar, confirmar y `precios_referencia` funcionan sin él.
Los PDF se bajan a mano del Buscador Público del SEACE (ficha del procedimiento → documentos →
expediente técnico, volumen "Análisis de costos unitarios" o "Presupuesto") y se guardan en data/seace/.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

DATA = Path(__file__).resolve().parents[2] / "data"
MODELO = "gemini-4-neon"
TOL_INSUMO = Decimal("0.02")   # S/ de tolerancia por redondeo impreso (cantidad × precio vs parcial)
TOL_APU = Decimal("0.05")      # S/ de tolerancia en la suma de parciales vs precio unitario


class InsumoSeace(BaseModel):
    codigo: str | None = Field(description="Código del insumo tal como aparece, o null.")
    descripcion: str
    unidad: str
    tipo: Literal["mano_obra", "material", "equipo", "subcontrato"] = Field(
        description="Sección del APU donde aparece el insumo.")
    cantidad: str = Field(description="Cantidad tal como está impresa (texto, mismos decimales).")
    precio: str = Field(description="Precio del insumo tal como está impreso (texto).")
    parcial: str = Field(description="Parcial impreso (texto). No lo calcules.")


class ApuSeace(BaseModel):
    item_tracer: str = Field(description="Código de la partida de Tracer a la que corresponde (de la lista pedida).")
    item_expediente: str | None = Field(description="Código de la partida en el expediente, o null.")
    descripcion: str = Field(description="Descripción de la partida en el expediente.")
    unidad: str
    rendimiento: str | None = Field(description="Rendimiento impreso (p. ej. '10.0000 m2/DIA'), o null.")
    precio_unitario: str = Field(description="Costo unitario directo impreso (texto).")
    insumos: list[InsumoSeace]
    pagina_pdf: int = Field(description="Página del ARCHIVO PDF donde está el APU (la primera página del archivo = 1).")
    texto_fuente: str = Field(description="Fragmento literal del encabezado del APU (máx. 200 caracteres).")


class ExtraccionSeace(BaseModel):
    entidad: str | None
    procedimiento: str | None = Field(description="Nomenclatura o número del procedimiento/obra, o null.")
    obra: str | None = Field(description="Nombre de la obra, o null.")
    fecha_precios: str | None = Field(description="Mes/año de los precios del presupuesto, o null.")
    lugar: str | None
    apus: list[ApuSeace]
    advertencias: list[str]


PROMPT = """Eres un asistente que TRANSCRIBE análisis de precios unitarios (APU) de expedientes técnicos
de obras públicas del Perú publicados en el SEACE. Tu trabajo es copiar fielmente lo impreso, no calcular.

Reglas:
1. Copia cada número exactamente como aparece en el documento (mismos decimales, sin separador de miles).
   No sumes, no multipliques, no redondees, no corrijas. Si un parcial impreso parece mal calculado,
   cópialo igual y anótalo en "advertencias".
2. Si un dato no está o no se lee, usa null y explícalo en "advertencias". Nunca lo inventes ni lo estimes.
3. "pagina_pdf" es la página del archivo PDF (la primera página del archivo = 1), no el folio impreso.
4. "texto_fuente" es un fragmento literal (máximo 200 caracteres) del encabezado del APU, para ubicarlo.
5. Clasifica cada insumo según la sección del APU donde aparece: mano de obra, materiales, equipos o subcontratos.
6. Busca SOLO las partidas pedidas abajo. Para cada una, transcribe el APU del expediente cuya descripción
   y unidad mejor le correspondan, y pon en "item_tracer" el código de Tracer de la lista. Si no hay
   ninguna equivalente, no la incluyas y anótalo en "advertencias". Si eliges entre varias parecidas,
   o la unidad no coincide, dilo en "advertencias".
7. Toma entidad, procedimiento, obra, fecha de precios (mes/año) y lugar de la carátula o del encabezado
   del presupuesto, si aparecen.

Partidas de Tracer a buscar (código | descripción | unidad):
{partidas}
"""


# --- llamada a Gemini -----------------------------------------------------------------------
def _cliente():
    # Imports aquí, no arriba: el módulo (y las pruebas, con cliente falso) no necesitan google-genai.
    from dotenv import load_dotenv
    try:
        from google import genai
    except ImportError:
        raise SystemExit("Falta el paquete google-genai: pip install google-genai") from None

    load_dotenv()
    clave = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not clave:
        raise SystemExit("Falta GEMINI_API_KEY en .env (consíguela en Google AI Studio).")
    return genai.Client(api_key=clave)


def extraer(ruta_pdf: str | Path, partidas: list[tuple[str, str, str]], paginas: tuple[int, int] | None = None,
            modelo: str | None = None, cliente=None) -> ExtraccionSeace:
    """Transcribe con Gemini los APU de `partidas` [(item, descripción, unidad)] desde el PDF."""
    datos = Path(ruta_pdf).read_bytes()
    documento = {"type": "document", "data": base64.b64encode(datos).decode("utf-8"),
                 "mime_type": "application/pdf", "resolution": "high"}  # tablas densas: más detalle
    if paginas:
        documento["processing"] = {"type": "static", "page_options": {
            "start_page": paginas[0], "end_page": paginas[1], "content_layers": ["page_image", "page_text"]}}
    lista = "\n".join(f"- {i} | {d} | {u}" for i, d, u in partidas)
    texto = PROMPT.format(partidas=lista)
    if paginas:
        texto += (f"\nSolo se envían las páginas {paginas[0]} a {paginas[1]} del archivo: "
                  f"en 'pagina_pdf' usa el número de página del archivo completo.\n")
    respuesta = (cliente or _cliente()).interactions.create(
        model=modelo or os.getenv("TRACER_MODELO_SEACE", MODELO),
        input=[documento, {"type": "text", "text": texto}],  # el texto va después del documento
        response_format={"type": "text", "mime_type": "application/json",
                         "schema": ExtraccionSeace.model_json_schema()},
    )
    return ExtraccionSeace.model_validate_json(respuesta.output_text)


# --- verificación (sin IA) ------------------------------------------------------------------
def _dec(texto: str | None) -> Decimal | None:
    if texto is None:
        return None
    try:
        return Decimal(str(texto).replace(",", "").replace("S/", "").strip())
    except InvalidOperation:
        return None


def verificar(apu: ApuSeace) -> list[str]:
    """Problemas de transcripción: números ilegibles, cantidad × precio ≠ parcial, Σ parciales ≠ P.U."""
    problemas = []
    pu = _dec(apu.precio_unitario)
    if pu is None:
        return [f"precio unitario ilegible: {apu.precio_unitario!r}"]
    suma = Decimal(0)
    for i in apu.insumos:
        c, p, par = _dec(i.cantidad), _dec(i.precio), _dec(i.parcial)
        if None in (c, p, par):
            problemas.append(f"{i.descripcion}: número ilegible")
            continue
        if abs(c * p - par) > TOL_INSUMO:
            problemas.append(f"{i.descripcion}: {c} × {p} = {(c * p).quantize(Decimal('0.01'))} ≠ parcial {par}")
        suma += par
    if apu.insumos and abs(suma - pu) > TOL_APU:
        problemas.append(f"Σ parciales {suma} ≠ precio unitario {pu}")
    return problemas


# --- propuestas y confirmación --------------------------------------------------------------
def ruta_propuestas(data: Path = DATA) -> Path:
    return data / "seace" / "propuestas.json"


def ruta_confirmados(data: Path = DATA) -> Path:
    return data / "precios_confirmados.json"


def fuente_de(ext: ExtraccionSeace, apu: ApuSeace, archivo: str) -> str:
    partes = ["SEACE", ext.entidad, ext.procedimiento, ext.fecha_precios and f"precios {ext.fecha_precios}",
              f"{archivo} p. {apu.pagina_pdf}"]
    return " · ".join(p for p in partes if p)


def guardar_propuestas(ext: ExtraccionSeace, ruta_pdf: str | Path, data: Path = DATA) -> list[dict]:
    """Agrega las propuestas (estado 'propuesta') con su verificación. No toca precios del motor."""
    ruta = ruta_propuestas(data)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    previas = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
    nuevas = []
    for apu in ext.apus:
        nuevas.append({
            "item": apu.item_tracer, "estado": "propuesta", "problemas": verificar(apu),
            "fuente": fuente_de(ext, apu, Path(ruta_pdf).name), "texto_fuente": apu.texto_fuente,
            "extraido": datetime.now().astimezone().isoformat(timespec="seconds"),
            "expediente": {k: getattr(ext, k) for k in ("entidad", "procedimiento", "obra", "fecha_precios", "lugar")},
            "advertencias": ext.advertencias, "apu": apu.model_dump(),
        })
    ruta.write_text(json.dumps(previas + nuevas, ensure_ascii=False, indent=2), encoding="utf-8")
    return nuevas


def a_apu_json(p: dict) -> dict:
    """Propuesta -> entrada con el formato de apu.json (montos como texto). Solo referencia: el motor no la lee."""
    apu = p["apu"]
    return {
        "item": p["item"], "descripcion": apu["descripcion"], "unidad": apu["unidad"],
        "precio_unitario": str(_dec(apu["precio_unitario"])), "fuente": p["fuente"],
        "insumos": [{"codigo": i.get("codigo") or "", "descripcion": i["descripcion"], "unidad": i["unidad"],
                     "tipo": "material" if i["tipo"] == "subcontrato" else i["tipo"],
                     "cantidad": str(_dec(i["cantidad"])), "precio": str(_dec(i["precio"])), "fuente": p["fuente"]}
                    for i in apu["insumos"]],
    }


def cambiar_estado(item: str, estado: Literal["confirmada", "rechazada"], data: Path = DATA,
                   forzar: bool = False) -> dict:
    """Confirma o rechaza la última propuesta de `item`. Confirmar la copia a precios_confirmados.json."""
    ruta = ruta_propuestas(data)
    propuestas = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
    candidata = next((p for p in reversed(propuestas) if p["item"] == item and p["estado"] == "propuesta"), None)
    if candidata is None:
        raise SystemExit(f"No hay propuesta pendiente para {item}.")
    if estado == "confirmada" and candidata["problemas"] and not forzar:
        raise SystemExit(f"{item} tiene problemas de verificación: {candidata['problemas']}. "
                         "Revísalo en el PDF y usa --forzar si igual es correcto.")
    candidata["estado"] = estado
    ruta.write_text(json.dumps(propuestas, ensure_ascii=False, indent=2), encoding="utf-8")
    if estado == "confirmada":
        destino = ruta_confirmados(data)
        actuales = json.loads(destino.read_text(encoding="utf-8"))["apu"] if destino.exists() else []
        actuales = [a for a in actuales if a["item"] != item] + [a_apu_json(candidata)]
        destino.write_text(json.dumps({"_nota": "Precios de REFERENCIA confirmados desde expedientes del SEACE. "
                                       "Solo contraste: no reemplazan el catálogo oficial ni los APU del motor.",
                                       "apu": actuales}, ensure_ascii=False, indent=2), encoding="utf-8")
    return candidata


def precios_referencia(data: str | Path = DATA) -> dict[str, tuple[Decimal, str]]:
    """Precios de referencia SEACE confirmados: {item: (precio unitario Decimal, fuente)}.

    SOLO REFERENCIA, para el reporte de contraste "catálogo oficial vs. referencia SEACE". Nunca reemplaza
    el catálogo oficial ni los APU de data/apu.json, y no entra al cálculo del presupuesto (eso es tracer/core).

    `data` es la carpeta de datos; se lee `<data>/precios_confirmados.json` (lo escribe
    `python -m tracer.ia.seace confirmar <item>`). La fuente es la cita del expediente
    ("SEACE · entidad · procedimiento · precios mes/año · archivo.pdf p. N").
    Si el archivo no existe devuelve {}. Las entradas cuyo precio no sea un número se omiten.
    """
    ruta = ruta_confirmados(Path(data))
    if not ruta.exists():
        return {}
    salida = {}
    for a in json.loads(ruta.read_text(encoding="utf-8")).get("apu", []):
        precio = _dec(a.get("precio_unitario"))
        if precio is not None and precio.is_finite():
            salida[a["item"]] = (precio, a.get("fuente", "[sin fuente]"))
    return salida


# --- CLI ------------------------------------------------------------------------------------
def _partidas_tracer(items: list[str] | None) -> list[tuple[str, str, str]]:
    apus = json.loads((DATA / "apu.json").read_text(encoding="utf-8"))["apu"]
    elegidas = [a for a in apus if not items or a["item"] in items]
    faltan = set(items or []) - {a["item"] for a in elegidas}
    if faltan:
        raise SystemExit(f"Partidas que no existen en data/apu.json: {sorted(faltan)}")
    return [(a["item"], a["descripcion"], a["unidad"]) for a in elegidas]


def main(argv: list[str] | None = None) -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m tracer.ia.seace", description="Precios SEACE con Gemini")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extraer", help="transcribir APU de un PDF del SEACE")
    e.add_argument("pdf")
    e.add_argument("--items", nargs="*", help="partidas de Tracer (por defecto todas las de apu.json)")
    e.add_argument("--paginas", help="rango de páginas del PDF con los APU, p. ej. 120-190")
    e.add_argument("--modelo")
    sub.add_parser("listar", help="ver propuestas")
    for nombre in ("confirmar", "rechazar"):
        c = sub.add_parser(nombre)
        c.add_argument("item")
        if nombre == "confirmar":
            c.add_argument("--forzar", action="store_true", help="confirmar aunque la verificación marque problemas")
    args = ap.parse_args(argv)

    if args.cmd == "extraer":
        paginas = tuple(int(x) for x in args.paginas.split("-")) if args.paginas else None
        ext = extraer(args.pdf, _partidas_tracer(args.items), paginas, args.modelo)
        nuevas = guardar_propuestas(ext, args.pdf)
        print(f"Expediente: {ext.entidad} · {ext.procedimiento} · precios {ext.fecha_precios} · {ext.lugar}")
        for p in nuevas:
            estado = "OK" if not p["problemas"] else "REVISAR: " + "; ".join(p["problemas"])
            print(f"  {p['item']}  P.U. {p['apu']['precio_unitario']} {p['apu']['unidad']}  [{p['fuente']}]  {estado}")
        for a in ext.advertencias:
            print(f"  aviso: {a}")
        print("Confirma con: python -m tracer.ia.seace confirmar <item>")
    elif args.cmd == "listar":
        ruta = ruta_propuestas()
        for p in json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []:
            print(f"{p['estado']:10} {p['item']}  P.U. {p['apu']['precio_unitario']}  {p['fuente']}"
                  + (f"  REVISAR: {'; '.join(p['problemas'])}" if p["problemas"] else ""))
    else:
        p = cambiar_estado(args.item, "confirmada" if args.cmd == "confirmar" else "rechazada",
                           forzar=getattr(args, "forzar", False))
        print(f"{p['item']} {p['estado']}. " + ("Queda como precio de referencia SEACE (solo contraste; "
                                                "no cambia el presupuesto)." if args.cmd == "confirmar" else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
