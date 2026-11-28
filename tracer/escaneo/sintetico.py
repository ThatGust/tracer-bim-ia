"""Escaneo SINTÉTICO desde el IFC: la demo del escaneo funciona aunque el escaneo real falle (D-13).

    nube = generar("data/vivienda_demo.ifc", {"R1": "ancha", "R2": "ceramico"})
    nube.field_data["puntos_control"]   # 4×3: esquinas de la base (marcadores 0–3) en el escaneo

CLI: python -m tracer.escaneo.sintetico --ancha --salida data/escaneos/sintetico.ply
     (escribe también sintetico.puntos.json con los 4 puntos de control, como la herramienta de puntos)

Simula lo que entrega RealityScan de la maqueta 1:50:
- puntos sobre las superficies de los elementos ACTIVOS (según `ranuras`), sin caras que miran al suelo
  y sin la losa de techo (la maqueta va abierta para ver el interior);
- el muro deja hueco donde va la ventana o puerta activa (vano real), así se ven los costados del vano;
- ruido gaussiano (`ruido`, metros de obra), zonas sin escanear (`huecos`, fracción) que NO caen
  sobre las piezas de ranura (para que la demo siempre pueda detectar la variante);
- escala de maqueta (`escala`) con rotación y traslación arbitrarias.
Todo lo que se muestre de aquí debe decir "escaneo sintético".
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pyvista as pv

from tracer.core import ifc_reader
from tracer.escaneo import geometria
from tracer.escaneo.alineacion import aplicar, similitud

RAIZ = Path(__file__).resolve().parents[2]
CLASES_NO_ESCANEADAS = ("IfcSlab",)   # la maqueta no lleva techo
DENSIDAD = 160.0                      # puntos por m² de obra (≈ 8 cm entre puntos)
RADIO_HUECO = 0.8                     # m de obra


def _mallas_ifc(ruta_ifc):
    from tracer.visor.visor3d import cargar_mallas  # importa Qt/pyvistaqt: solo cuando hace falta
    return cargar_mallas(ruta_ifc)


def generar(ruta_ifc: str | Path, ranuras: dict[str, str], ruido: float = 0.005, huecos: float = 0.15,
            escala: float = 1 / 50, semilla: int = 0, mallas: dict[str, pv.PolyData] | None = None,
            densidad: float = DENSIDAD) -> pv.PolyData:
    """Nube de puntos sintética del estado `ranuras`. Devuelve PolyData con
    field_data["puntos_control"] (4×3, coordenadas del escaneo) y field_data["matriz_real"] (4×4 modelo→escaneo)."""
    rng = np.random.default_rng(semilla)
    elementos = [e for e in ifc_reader.leer(ruta_ifc)]
    mallas = mallas if mallas is not None else _mallas_ifc(ruta_ifc)
    activos = [e for e in elementos if e.guid in mallas and ifc_reader.activo(e, ranuras)
               and e.clase not in CLASES_NO_ESCANEADAS]

    puntos, de_ranura = [], []
    for e in activos:
        malla = mallas[e.guid]
        n = max(20, int(geometria.area_visible(malla) * densidad))
        p = geometria.muestrear_superficie(malla, n, rng)
        # Vano real: quitar del muro anfitrión los puntos que caen dentro de sus ventanas/puertas activas.
        for hueco in (h for h in activos if h.anfitrion == e.guid):
            p = p[~geometria.dentro_de_caja(p, mallas[hueco.guid].bounds, margen=-0.001)]
        puntos.append(p)
        de_ranura.append(np.full(len(p), e.ranura is not None))
    p = np.vstack(puntos)
    protegidos = np.concatenate(de_ranura)

    # Zonas sin escanear: esferas al azar hasta quitar ~`huecos` de los puntos (nunca sobre piezas de ranura).
    quitar = np.zeros(len(p), bool)
    candidatos = np.flatnonzero(~protegidos)
    intentos = 0
    while quitar.mean() < huecos and len(candidatos) and intentos < 500:
        centro = p[rng.choice(candidatos)]
        quitar |= (np.linalg.norm(p - centro, axis=1) < RADIO_HUECO) & ~protegidos
        intentos += 1
    p = p[~quitar]
    p = p + rng.normal(0, ruido, p.shape)

    # Escala de maqueta + rotación/traslación arbitrarias (como sale del celular).
    matriz = similitud(escala, tuple(rng.uniform(-np.pi, np.pi, 3)), rng.uniform(-2, 2, 3))
    control = geometria.puntos_control_modelo(mallas)
    clic = aplicar(matriz, control) + rng.normal(0, 0.0001 * escala * 50, (4, 3))  # clic: ~0,1 mm de maqueta
    nube = pv.PolyData(aplicar(matriz, p))
    nube.field_data["puntos_control"] = clic
    nube.field_data["matriz_real"] = matriz
    return nube


def guardar(nube: pv.PolyData, salida: str | Path) -> tuple[Path, Path]:
    """Guarda la nube (.ply/.vtk) y sus puntos de control en <nombre>.puntos.json."""
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    pv.PolyData(np.asarray(nube.points)).save(str(salida))
    ruta_puntos = salida.with_suffix(".puntos.json")
    guardar_puntos(ruta_puntos, nube.field_data["puntos_control"], origen="escaneo sintético")
    return salida, ruta_puntos


def guardar_puntos(ruta: str | Path, puntos, origen: str = "") -> None:
    datos = {"_nota": "Puntos de control del escaneo en el orden de los marcadores 0-3: 0 arriba-izq, "
                      "1 arriba-der, 2 abajo-der, 3 abajo-izq (esquinas exteriores de la vivienda, a nivel del piso).",
             "origen": origen, "puntos": np.asarray(puntos, dtype=float).round(6).tolist()}
    Path(ruta).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def leer_puntos(ruta: str | Path) -> np.ndarray:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    puntos = np.asarray(datos["puntos"], dtype=float)
    if puntos.shape != (4, 3):
        raise ValueError(f"{ruta}: se esperaban 4 puntos de control (x, y, z), hay {puntos.shape}")
    return puntos


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera un escaneo sintético de la maqueta desde el IFC")
    ap.add_argument("--ancha", action="store_true", help="R1 = ventana V-2 ancha (por defecto normal)")
    ap.add_argument("--r2", default="ceramico", help="variante de R2 (por defecto ceramico, como el contrato)")
    ap.add_argument("--ifc", default=str(RAIZ / "data" / "vivienda_demo.ifc"))
    ap.add_argument("--salida", default=str(RAIZ / "data" / "escaneos" / "sintetico.ply"))
    ap.add_argument("--ruido", type=float, default=0.005, help="metros de obra")
    ap.add_argument("--huecos", type=float, default=0.15)
    ap.add_argument("--semilla", type=int, default=0)
    args = ap.parse_args()
    ranuras = {"R1": "ancha" if args.ancha else "normal", "R2": args.r2}
    nube = generar(args.ifc, ranuras, args.ruido, args.huecos, semilla=args.semilla)
    ruta, ruta_puntos = guardar(nube, args.salida)
    print(f"Escaneo sintético {ranuras}: {nube.n_points} puntos -> {ruta} (+ {ruta_puntos.name})")


if __name__ == "__main__":
    main()
