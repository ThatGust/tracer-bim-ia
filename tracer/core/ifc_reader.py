"""Lee un IFC y devuelve Elementos (contrato). Las medidas salen de BaseQuantities."""
from __future__ import annotations

from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as ue

from tracer.contratos import Elemento

CLASES = ("IfcWall", "IfcWindow", "IfcDoor", "IfcSlab", "IfcCovering", "IfcBuildingElementProxy",
          "IfcColumn", "IfcBeam", "IfcFooting", "IfcStair", "IfcRailing")


def _material(el) -> str | None:
    mat = ue.get_material(el)
    if mat is None:
        return None
    if mat.is_a("IfcMaterial"):
        return mat.Name
    nombres = [m.Name for m in ue.get_materials(el) if getattr(m, "Name", None)]
    return " / ".join(nombres) or None


def _cantidades(psets: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for nombre, valores in psets.items():
        if nombre.startswith("Qto_"):
            out.update({k: float(v) for k, v in valores.items() if isinstance(v, (int, float)) and k != "id"})
    return out


def _anfitrion(el) -> str | None:
    for rel in getattr(el, "FillsVoids", ()) or ():
        opening = rel.RelatingOpeningElement
        for v in getattr(opening, "VoidsElements", ()) or ():
            return v.RelatingBuildingElement.GlobalId
    return None


def leer(ruta: str | Path) -> list[Elemento]:
    modelo = ifcopenshell.open(str(ruta))
    elementos: list[Elemento] = []
    for clase in CLASES:
        for el in modelo.by_type(clase):
            if el.is_a("IfcOpeningElement"):
                continue
            psets = ue.get_psets(el)
            var = psets.get("Tracer_Variante", {})
            cont = ue.get_container(el)
            elementos.append(Elemento(
                guid=el.GlobalId,
                clase=el.is_a(),
                nombre=el.Name or "",
                material=_material(el),
                nivel=cont.Name if cont else None,
                cantidades=_cantidades(psets),
                ranura=var.get("Ranura"),
                variante=var.get("Variante"),
                marcador=var.get("Marcador"),
                anfitrion=_anfitrion(el),
            ))
    return elementos


def activo(el: Elemento, estado: dict[str, str]) -> bool:
    """Una pieza de ranura cuenta solo si su variante es la activa."""
    return el.ranura is None or estado.get(el.ranura) == el.variante
