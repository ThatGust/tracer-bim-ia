"""Generación de mallas 3D (cajas) para el Desafío 3 sin archivo IFC.

Construye un diccionario ``{id_elemento: pyvista.PolyData}`` a partir de los
registros del JSON del Desafío 3 (``09_Datos_del_Proyecto.json``), usando el
mismo ``id`` como ``guid`` para que ``Visor3D.resaltar()`` pinte de cian los
elementos modificados (p. ej. columnas o ventanas W01).

No depende de ``tracer.core`` ni de ``tracer.desafio``; tampoco calcula montos
ni metrados.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np
import pyvista as pv

CLASE_POR_FAMILIA: dict[str, str] = {
    "Columna": "IfcColumn",
    "Viga X": "IfcBeam",
    "Viga Y": "IfcBeam",
    "Viga": "IfcBeam",
    "Losa": "IfcSlab",
    "Muro exterior": "IfcWall",
    "Muro": "IfcWall",
    "Ventana": "IfcWindow",
    "Puerta": "IfcDoor",
}

ALTURA_PISO_DEFECTO = 3.0
ESPESOR_MURO_DEFECTO = 0.15
ESPESOR_VENTANA_DEFECTO = 0.22
ALFEIZAR_DEFECTO = 1.0

# Posición esquemática de fachadas por departamento (edificio 15 × 24 m, 4 dptos/nivel):
# D01/D03 en fachada oeste (x = 0.25), D02/D04 en fachada este (x = 14.75).
_FACHADA_DPTO: dict[str, tuple[float, float]] = {
    "D01": (0.25, 0.6),
    "D02": (14.75, 0.6),
    "D03": (0.25, 12.6),
    "D04": (14.75, 12.6),
}


def _num(reg: Mapping[str, Any], *claves: str) -> float | None:
    for clave in claves:
        valor = reg.get(clave)
        if valor is not None and valor != "":
            try:
                f = float(valor)
            except (TypeError, ValueError):
                continue
            if math.isfinite(f):
                return f
    return None


def _etiquetar_malla(malla: pv.PolyData, clase: str, nombre: str) -> pv.PolyData:
    malla.field_data["clase_ifc"] = np.array([clase])
    malla.field_data["nombre"] = np.array([nombre])
    return malla


def _caja(
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    zmin: float,
    zmax: float,
    clase: str,
    nombre: str,
) -> pv.PolyData | None:
    if xmax <= xmin or ymax <= ymin or zmax <= zmin:
        return None
    malla = pv.Box(bounds=(xmin, xmax, ymin, ymax, zmin, zmax))
    return _etiquetar_malla(malla, clase, nombre)


def _caja_segmento_xy(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    ancho: float,
    zmin: float,
    zmax: float,
    clase: str,
    nombre: str,
) -> pv.PolyData | None:
    """Caja horizontal de eje a eje entre (x1, y1) y (x2, y2), de ancho `ancho` y Z en [zmin, zmax]."""
    if ancho <= 0 or zmax <= zmin:
        return None
    dx, dy = x2 - x1, y2 - y1
    largo = math.hypot(dx, dy)
    if largo <= 1e-9:
        return None

    mitad = ancho / 2.0
    if abs(dy) <= 1e-9:
        return _caja(min(x1, x2), max(x1, x2), y1 - mitad, y1 + mitad, zmin, zmax, clase, nombre)
    if abs(dx) <= 1e-9:
        return _caja(x1 - mitad, x1 + mitad, min(y1, y2), max(y1, y2), zmin, zmax, clase, nombre)

    malla = pv.Box(bounds=(-largo / 2.0, largo / 2.0, -mitad, mitad, zmin, zmax))
    angulo = math.degrees(math.atan2(dy, dx))
    malla.rotate_z(angulo, inplace=True)
    malla.translate(((x1 + x2) / 2.0, (y1 + y2) / 2.0, 0.0), inplace=True)
    return _etiquetar_malla(malla, clase, nombre)


def _malla_columna(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    z2 = _num(reg, "z2_m", "z2")
    longitud = _num(reg, "longitud_m", "longitud")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")

    if x1 is None or y1 is None or z1 is None or longitud is None or ancho is None:
        return None
    if z2 is None:
        if altura is None:
            return None
        z2 = z1 + altura
    zmin, zmax = (z1, z2) if z1 <= z2 else (z2, z1)
    return _caja(
        x1 - longitud / 2.0,
        x1 + longitud / 2.0,
        y1 - ancho / 2.0,
        y1 + ancho / 2.0,
        zmin,
        zmax,
        "IfcColumn",
        nombre,
    )


def _malla_viga(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or 0.0

    if None in (x1, y1, z1, x2, y2, ancho, altura):
        return None
    peralte = altura - espesor if altura > espesor else altura
    z_sup = max(z1, z2) if z2 is not None else z1
    return _caja_segmento_xy(x1, y1, x2, y2, ancho, z_sup - peralte, z_sup, "IfcBeam", nombre)


def _malla_losa(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    z1 = _num(reg, "z1_m", "z1")
    ancho = _num(reg, "ancho_m", "ancho")
    longitud = _num(reg, "longitud_m", "longitud")
    espesor = _num(reg, "espesor_m", "espesor")
    if z1 is None:
        nivel = _num(reg, "nivel")
        if nivel is not None:
            z1 = nivel * ALTURA_PISO_DEFECTO
    if None in (z1, ancho, longitud, espesor):
        return None
    x0 = _num(reg, "x1_m", "x1")
    y0 = _num(reg, "y1_m", "y1")
    x0 = 0.0 if x0 is None else x0
    y0 = 0.0 if y0 is None else y0
    return _caja(x0, x0 + ancho, y0, y0 + longitud, z1 - espesor, z1, "IfcSlab", nombre)


def _muro_desde_coordenadas(
    reg: Mapping[str, Any], nombre: str
) -> tuple[pv.PolyData | None, dict[str, float] | None]:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    longitud = _num(reg, "longitud_m", "longitud")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_MURO_DEFECTO

    if x1 is None or y1 is None:
        return None, None
    if z1 is None:
        nivel = _num(reg, "nivel")
        z1 = (nivel - 1.0) * ALTURA_PISO_DEFECTO if nivel is not None else 0.0
    if z2 is None or z2 <= z1:
        if altura is None:
            return None, None
        z2 = z1 + altura
    if x2 is None or y2 is None:
        if longitud is None:
            return None, None
        x2, y2 = x1 + longitud, y1

    malla = _caja_segmento_xy(x1, y1, x2, y2, espesor, z1, z2, "IfcWall", nombre)
    if malla is None:
        return None, None
    info = {
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "z1": z1,
        "z2": z2,
        "espesor": espesor,
    }
    return malla, info


def _muro_esquematico(
    reg: Mapping[str, Any], nombre: str, indice_en_dpto: int
) -> tuple[pv.PolyData | None, dict[str, float] | None]:
    dpto = reg.get("departamento")
    nivel = _num(reg, "nivel")
    longitud = _num(reg, "longitud_m", "longitud")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_MURO_DEFECTO
    if dpto not in _FACHADA_DPTO or nivel is None or nivel < 1 or longitud is None or altura is None:
        return None, None

    x_fachada, y_base = _FACHADA_DPTO[str(dpto)]
    y1 = y_base + indice_en_dpto * 6.0
    y2 = y1 + longitud
    z1 = (nivel - 1.0) * ALTURA_PISO_DEFECTO
    z2 = z1 + altura
    malla = _caja_segmento_xy(x_fachada, y1, x_fachada, y2, espesor, z1, z2, "IfcWall", nombre)
    if malla is None:
        return None, None
    info = {
        "x1": x_fachada,
        "y1": y1,
        "x2": x_fachada,
        "y2": y2,
        "z1": z1,
        "z2": z2,
        "espesor": espesor,
    }
    return malla, info


def _ventana_desde_coordenadas(reg: Mapping[str, Any], nombre: str) -> pv.PolyData | None:
    x1 = _num(reg, "x1_m", "x1")
    y1 = _num(reg, "y1_m", "y1")
    z1 = _num(reg, "z1_m", "z1")
    x2 = _num(reg, "x2_m", "x2")
    y2 = _num(reg, "y2_m", "y2")
    z2 = _num(reg, "z2_m", "z2")
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    espesor = _num(reg, "espesor_m", "espesor") or ESPESOR_VENTANA_DEFECTO

    if x1 is None or y1 is None:
        return None
    if z1 is None:
        nivel = _num(reg, "nivel")
        z1 = ((nivel - 1.0) * ALTURA_PISO_DEFECTO + ALFEIZAR_DEFECTO) if nivel is not None else ALFEIZAR_DEFECTO
    if z2 is None or z2 <= z1:
        if altura is None:
            return None
        z2 = z1 + altura
    if x2 is not None and y2 is not None and math.hypot(x2 - x1, y2 - y1) > 1e-9:
        return _caja_segmento_xy(x1, y1, x2, y2, espesor, z1, z2, "IfcWindow", nombre)
    if ancho is None:
        return None
    return _caja(
        x1 - ancho / 2.0,
        x1 + ancho / 2.0,
        y1 - espesor / 2.0,
        y1 + espesor / 2.0,
        z1,
        z2,
        "IfcWindow",
        nombre,
    )


def _ventana_en_anfitrion(
    reg: Mapping[str, Any], nombre: str, muro: dict[str, float]
) -> pv.PolyData | None:
    ancho = _num(reg, "ancho_m", "ancho")
    altura = _num(reg, "altura_m", "altura")
    if ancho is None or altura is None or ancho <= 0 or altura <= 0:
        return None

    x1, y1, x2, y2 = muro["x1"], muro["y1"], muro["x2"], muro["y2"]
    dx, dy = x2 - x1, y2 - y1
    largo_muro = math.hypot(dx, dy)
    if largo_muro <= 1e-9:
        return None

    ux, uy = dx / largo_muro, dy / largo_muro
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    medio = min(ancho, largo_muro * 0.9) / 2.0
    wx1, wy1 = cx - ux * medio, cy - uy * medio
    wx2, wy2 = cx + ux * medio, cy + uy * medio

    # Sobresale levemente de ambas caras del muro para evitar z-fighting al resaltar.
    espesor = max(muro["espesor"] + 0.07, ESPESOR_VENTANA_DEFECTO)
    z_base = muro["z1"] + ALFEIZAR_DEFECTO
    z_top = min(muro["z2"] - 0.05, z_base + altura)
    if z_top <= z_base:
        z_base = muro["z1"] + max(0.0, (muro["z2"] - muro["z1"] - altura) / 2.0)
        z_top = min(muro["z2"], z_base + altura)
    return _caja_segmento_xy(wx1, wy1, wx2, wy2, espesor, z_base, z_top, "IfcWindow", nombre)


def mallas_desafio(
    elementos: Iterable[Mapping[str, Any]],
    *,
    incluir_losas: bool = True,
    incluir_esquematicos: bool = True,
) -> dict[str, pv.PolyData]:
    """Construye mallas 3D (cajas) desde los registros JSON del Desafío 3.

    Parámetros
    ----------
    elementos:
        Iterable de diccionarios de elemento (p. ej. ``datos.registros["V01"]``
        o ``motor.registros(estado)``). Cada elemento debe traer ``id`` y ``familia``.
    incluir_losas:
        Si es ``True`` (por defecto), incluye las losas como cajas completas
        ``ancho × longitud × espesor`` (sin sustraer huecos).
    incluir_esquematicos:
        Si es ``True`` (por defecto), ubica los muros exteriores y ventanas
        que no traen ``x1_m/y1_m`` en la fachada de su departamento (``D01..D04``)
        y nivel para que ``resaltar()`` pinte también las ventanas W01 en cian.
        Si es ``False``, omite cualquier muro o ventana sin coordenadas explícitas.

    Retorna
    -------
    dict[str, pv.PolyData]
        Mapa ``guid -> PolyData``, donde ``guid`` es exactamente ``elemento["id"]``.
        Cada malla lleva ``field_data["clase_ifc"]`` y ``field_data["nombre"]``
        para que ``Visor3D(mallas=...)`` aplique la paleta de clases IFC.
    """
    registros = list(elementos)
    mallas: dict[str, pv.PolyData] = {}
    muros_info: dict[str, dict[str, float]] = {}
    conteo_muro_dpto: dict[tuple[int, str], int] = {}
    ventanas_pendientes: list[Mapping[str, Any]] = []

    for reg in registros:
        guid = reg.get("id")
        familia = reg.get("familia")
        if not guid or not familia:
            continue
        guid_str = str(guid)
        fam_str = str(familia)
        nombre = f"{fam_str} {guid_str}"

        if fam_str == "Columna":
            malla = _malla_columna(reg, nombre)
            if malla is not None:
                mallas[guid_str] = malla
        elif fam_str in ("Viga X", "Viga Y", "Viga") or fam_str.startswith("Viga "):
            malla = _malla_viga(reg, nombre)
            if malla is not None:
                mallas[guid_str] = malla
        elif fam_str == "Losa":
            if incluir_losas:
                malla = _malla_losa(reg, nombre)
                if malla is not None:
                    mallas[guid_str] = malla
        elif fam_str in ("Muro exterior", "Muro") or fam_str.startswith("Muro "):
            malla, info = _muro_desde_coordenadas(reg, nombre)
            if malla is None and incluir_esquematicos:
                nivel_n = _num(reg, "nivel")
                dpto = str(reg.get("departamento") or "")
                clave_dpto = (int(nivel_n) if nivel_n is not None else 0, dpto)
                idx = conteo_muro_dpto.get(clave_dpto, 0)
                malla, info = _muro_esquematico(reg, nombre, idx)
                if malla is not None:
                    conteo_muro_dpto[clave_dpto] = idx + 1
            if malla is not None and info is not None:
                mallas[guid_str] = malla
                muros_info[guid_str] = info
        elif fam_str == "Ventana":
            ventanas_pendientes.append(reg)

    for reg in ventanas_pendientes:
        guid_str = str(reg["id"])
        nombre = f"{reg['familia']} {guid_str}"
        malla = _ventana_desde_coordenadas(reg, nombre)
        if malla is None and incluir_esquematicos:
            anfitrion = reg.get("id_anfitrion")
            if anfitrion is not None and str(anfitrion) in muros_info:
                malla = _ventana_en_anfitrion(reg, nombre, muros_info[str(anfitrion)])
        if malla is not None:
            mallas[guid_str] = malla

    return mallas
