"""Lector mínimo de .xlsx con la librería estándar (un .xlsx es un ZIP con XML): sin openpyxl.

    hojas("05_Catalogo_de_Partidas.xlsx")  ->  {"Catalogo": [{"A": "Código", "B": ...}, ...], ...}
Devuelve valores (no fórmulas) como texto, fila por fila, con las columnas por letra.
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def hojas(ruta: str | Path) -> dict[str, list[dict[str, str | None]]]:
    with zipfile.ZipFile(ruta) as z:
        nombres_zip = set(z.namelist())
        compartidas = []
        if "xl/sharedStrings.xml" in nombres_zip:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{_NS}si"):
                compartidas.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
        # hoja -> archivo, vía las relaciones del libro
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        libro = ET.fromstring(z.read("xl/workbook.xml"))
        salida = {}
        for s in libro.find(f"{_NS}sheets"):
            destino = rels[s.get(f"{_REL}id")].lstrip("/")
            destino = destino if destino.startswith("xl/") else "xl/" + destino
            filas = []
            for row in ET.fromstring(z.read(destino)).iter(f"{_NS}row"):
                fila = {}
                for c in row.findall(f"{_NS}c"):
                    col = re.match(r"[A-Z]+", c.get("r")).group()
                    v = c.find(f"{_NS}v")
                    if c.get("t") == "s" and v is not None:
                        fila[col] = compartidas[int(v.text)]
                    elif c.get("t") == "inlineStr":
                        fila[col] = "".join(t.text or "" for t in c.iter(f"{_NS}t"))
                    else:
                        fila[col] = v.text if v is not None else None
                filas.append(fila)
            salida[s.get("name")] = filas
        return salida


def tabla(filas: list[dict]) -> list[dict[str, str | None]]:
    """Primera fila como encabezado -> lista de dicts {encabezado: valor}."""
    if not filas:
        return []
    cab = filas[0]
    return [{cab[k]: f.get(k) for k in cab} for f in filas[1:] if any(v not in (None, "") for v in f.values())]
