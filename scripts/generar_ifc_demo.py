"""Genera data/vivienda_demo.ifc: modelo de ejemplo con variantes por ranura.

Sirve para que todos los módulos trabajen mientras llega el IFC de Abraham.
Uso: python scripts/generar_ifc_demo.py
"""
from __future__ import annotations

from pathlib import Path

import hashlib
import uuid

import numpy as np
import ifcopenshell
import ifcopenshell.guid
import ifcopenshell.api as api
from ifcopenshell.util.shape_builder import ShapeBuilder

SALIDA = Path(__file__).resolve().parents[1] / "data" / "vivienda_demo.ifc"
H = 2.60   # altura de muros
E = 0.15   # espesor KK de cabeza


def guid_estable(nombre: str) -> str:
    # Mismo nombre -> mismo GlobalId en cada regeneración (los tests y la caché de la IA dependen de eso)
    return ifcopenshell.guid.compress(uuid.UUID(hashlib.md5(nombre.encode()).hexdigest()).hex)


def caja(m, ctx, sx, sy, sz):
    sb = ShapeBuilder(m)
    perfil = sb.rectangle(size=np.array([sx, sy]))
    solido = sb.extrude(perfil, magnitude=sz)
    return sb.get_representation(ctx, [solido])


def colocar(m, el, x, y, z, rot_z=0.0):
    c, s = np.cos(np.radians(rot_z)), np.sin(np.radians(rot_z))
    mat = np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)
    api.run("geometry.edit_object_placement", m, product=el, matrix=mat, is_si=True)


def qto(m, el, nombre, valores):
    q = api.run("pset.add_qto", m, product=el, name=nombre)
    api.run("pset.edit_qto", m, qto=q, properties=valores)


def pset(m, el, nombre, valores):
    p = api.run("pset.add_pset", m, product=el, name=nombre)
    api.run("pset.edit_pset", m, pset=p, properties=valores)


def material(m, el, nombre, cache={}):
    if nombre not in cache:
        cache[nombre] = api.run("material.add_material", m, name=nombre)
    api.run("material.assign_material", m, products=[el], material=cache[nombre])


def main() -> None:
    m = api.run("project.create_file", version="IFC4")
    proyecto = api.run("root.create_entity", m, ifc_class="IfcProject", name="Vivienda de prueba (DATOS DE EJEMPLO)")
    api.run("unit.assign_unit", m, length={"is_metric": True, "raw": "METERS"})  # todo en metros: geometría, posiciones y cantidades
    modelo = api.run("context.add_context", m, context_type="Model")
    ctx = api.run("context.add_context", m, context_type="Model", context_identifier="Body",
                  target_view="MODEL_VIEW", parent=modelo)
    sitio = api.run("root.create_entity", m, ifc_class="IfcSite", name="Sitio")
    edif = api.run("root.create_entity", m, ifc_class="IfcBuilding", name="Vivienda")
    nivel = api.run("root.create_entity", m, ifc_class="IfcBuildingStorey", name="Nivel 1")
    api.run("aggregate.assign_object", m, relating_object=proyecto, products=[sitio])
    api.run("aggregate.assign_object", m, relating_object=sitio, products=[edif])
    api.run("aggregate.assign_object", m, relating_object=edif, products=[nivel])

    def nuevo(clase, nombre, sx, sy, sz, x, y, z, rot=0.0, mat=None, contener=True):
        el = api.run("root.create_entity", m, ifc_class=clase, name=nombre)
        el.GlobalId = guid_estable(nombre)
        api.run("geometry.assign_representation", m, product=el, representation=caja(m, ctx, sx, sy, sz))
        colocar(m, el, x, y, z, rot)
        if contener:
            api.run("spatial.assign_container", m, relating_structure=nivel, products=[el])
        if mat:
            material(m, el, mat)
        return el

    # Muros (ejes): largo, posición, rotación
    muros = {}
    for nombre, largo, x, y, rot in [
        ("Muro eje 1 (A–C)", 8.00, 0, 0, 0), ("Muro eje 3 (A–C)", 8.00, 0, 12 - E, 0),
        ("Muro eje A (1–3)", 12.00, E, 0, 90), ("Muro eje C (1–3)", 12.00, 8, 0, 90),
        ("Tabique eje B", 6.00, 4 + E / 2, 0, 90),
    ]:
        w = nuevo("IfcWall", nombre, largo, E, H, x, y, 0, rot, mat="Ladrillo KK de cabeza, mezcla 1:4")
        qto(m, w, "Qto_WallBaseQuantities", {"Length": largo, "Height": H, "Width": E})
        muros[nombre] = w

    def vano(nombre, clase, muro, ancho, alto, x, y, z, rot, mat, ranura=None, variante=None, marcador=None):
        abertura = nuevo("IfcOpeningElement", f"Vano {nombre}", ancho, E + 0.02, alto, x, y, z, rot, contener=False)
        api.run("feature.add_feature", m, feature=abertura, element=muros[muro])
        # Más gruesa que el muro (E + 4 cm) y centrada en él, para que el visor la muestre sin restar el vano
        dx, dy = 0.02 * np.sin(np.radians(rot)), -0.02 * np.cos(np.radians(rot))
        el = nuevo(clase, nombre, ancho, E + 0.04, alto, x + dx, y + dy, z, rot, mat=mat)
        api.run("feature.add_filling", m, opening=abertura, element=el)
        qto(m, el, "Qto_WindowBaseQuantities" if clase == "IfcWindow" else "Qto_DoorBaseQuantities",
            {"Width": ancho, "Height": alto})
        if ranura:
            pset(m, el, "Tracer_Variante", {"Ranura": ranura, "Variante": variante, "Marcador": marcador})
            pset(m, abertura, "Tracer_Variante", {"Ranura": ranura, "Variante": variante, "Marcador": marcador})
        return el

    vid = "Aluminio con vidrio crudo 6 mm"
    vano("Ventana V-1a (dormitorio)", "IfcWindow", "Muro eje 1 (A–C)", 1.20, 1.20, 1.0, 0, 0.9, 0, vid)
    vano("Ventana V-1b (dormitorio)", "IfcWindow", "Muro eje 1 (A–C)", 1.20, 1.20, 5.5, 0, 0.9, 0, vid)
    vano("Ventana V-3 (cocina)", "IfcWindow", "Muro eje C (1–3)", 1.20, 1.20, 8, 8.0, 0.9, 90, vid)
    # Ranura R1: la ventana de la sala tiene dos variantes; solo una está activa a la vez
    vano("Ventana V-2 (sala)", "IfcWindow", "Muro eje A (1–3)", 1.20, 1.20, E, 4.4, 0.9, 90, vid, "R1", "normal", 12)
    vano("Ventana V-2 ancha (sala)", "IfcWindow", "Muro eje A (1–3)", 2.40, 1.20, E, 3.8, 0.9, 90, vid, "R1", "ancha", 13)
    vano("Puerta P-1", "IfcDoor", "Muro eje 3 (A–C)", 0.80, 1.90, 3.0, 12 - E, 0, 0, "Madera contraplacada")
    for i in range(2, 7):  # puertas interiores en tabiques no modelados: cuentan como unidad, sin descuento
        d = nuevo("IfcDoor", f"Puerta P-{i}", 0.80, 0.05, 1.90, 4.2, 1.0 + i, 0, 90, mat="Madera contraplacada")
        qto(m, d, "Qto_DoorBaseQuantities", {"Width": 0.80, "Height": 1.90})

    losa = nuevo("IfcSlab", "Losa aligerada h=0.20", 8.0, 12.0, 0.20, 0, 0, H, mat="Concreto f'c 210 + ladrillo de techo")
    qto(m, losa, "Qto_SlabBaseQuantities", {"NetArea": 96.0, "Depth": 0.20})

    # Ranura R2: piso de la sala/dormitorios, vinílico o cerámico
    for variante, mat, marcador in [("vinilico", "Piso vinílico", 14), ("ceramico", "Cerámico 45 × 45", 15)]:
        p = nuevo("IfcCovering", f"Piso ({mat})", 7.0, 12.0, 0.01, 0.5, 0, 0.0, mat=mat)
        p.PredefinedType = "FLOORING"
        qto(m, p, "Qto_CoveringBaseQuantities", {"NetArea": 84.0})
        pset(m, p, "Tracer_Variante", {"Ranura": "R2", "Variante": variante, "Marcador": marcador})

    # Elementos con problemas sembrados para la validación
    nuevo("IfcBuildingElementProxy", "Elemento genérico 07", 0.4, 0.4, 0.4, 6.5, 9.0, 0)
    nuevo("IfcWall", "Muro 10 cm", 2.0, 0.10, H, 5.0, 9.0, 0)

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    m.write(str(SALIDA))
    print(f"Escrito {SALIDA} ({len(m.by_type('IfcProduct'))} productos)")


if __name__ == "__main__":
    main()
