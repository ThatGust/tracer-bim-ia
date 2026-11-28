"""Marcar con clic los 4 puntos de control en la malla escaneada.

    python -m tracer.escaneo.puntos data/escaneos/maqueta.obj

Se abre la malla en 3D. Haz clic, EN ESTE ORDEN, sobre las 4 esquinas exteriores de la vivienda a
nivel del piso (donde van los marcadores), vistas desde arriba con la fachada de la ventana V-2 a la izquierda:
    0 arriba-izquierda · 1 arriba-derecha · 2 abajo-derecha · 3 abajo-izquierda
Teclas: u = deshacer el último punto · r = reiniciar · q = cerrar (guarda si hay 4 puntos).
Se guardan en data/escaneos/maqueta.puntos.json. Después:
    python -m tracer.escaneo --malla data/escaneos/maqueta.obj
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from tracer.escaneo.geometria import leer_malla
from tracer.escaneo.sintetico import guardar_puntos

NOMBRES = ["0 arriba-izquierda", "1 arriba-derecha", "2 abajo-derecha", "3 abajo-izquierda"]
COLORES = ["#B42318", "#E8A33D", "#1E6B3A", "#0369A1"]


class Marcador:
    """Estado de la marcación (sin ventana: se prueba sin pantalla)."""

    def __init__(self):
        self.puntos: list[np.ndarray] = []

    @property
    def completo(self) -> bool:
        return len(self.puntos) == 4

    def agregar(self, punto) -> bool:
        if self.completo:
            return False
        self.puntos.append(np.asarray(punto, dtype=float).reshape(3))
        return True

    def deshacer(self) -> None:
        if self.puntos:
            self.puntos.pop()

    def siguiente(self) -> str:
        return "Listo: 4 puntos. Pulsa q para guardar y cerrar." if self.completo else \
            f"Clic en la esquina {NOMBRES[len(self.puntos)]}  (u deshacer · r reiniciar · q cerrar)"


def marcar(ruta_malla: str | Path) -> Path | None:
    import pyvista as pv

    ruta_malla = Path(ruta_malla)
    malla = leer_malla(ruta_malla)
    estado = Marcador()
    pl = pv.Plotter(title=f"Tracer - puntos de control - {ruta_malla.name}")
    textura = None
    try:
        textura = pv.read_texture(str(next(ruta_malla.parent.glob(ruta_malla.stem + "*.jpg"))))
    except (StopIteration, Exception):
        pass
    if textura is not None and malla.active_texture_coordinates is not None:
        pl.add_mesh(malla, texture=textura, pickable=True)
    else:
        pl.add_mesh(malla, color="#D8D2C5", pickable=True, smooth_shading=True)
    pl.add_text(estado.siguiente(), font_size=11, name="ayuda")

    def redibujar():
        pl.remove_actor("ayuda")
        pl.add_text(estado.siguiente(), font_size=11, name="ayuda")
        for i in range(4):
            pl.remove_actor(f"p{i}")
        radio = 0.01 * malla.length
        for i, p in enumerate(estado.puntos):
            pl.add_mesh(pv.Sphere(radius=radio, center=p), color=COLORES[i], name=f"p{i}", pickable=False)
            pl.add_point_labels([p], [NOMBRES[i][0]], name=f"e{i}", font_size=14, always_visible=True)
        pl.render()

    def al_clic(punto, *_):
        if punto is not None and estado.agregar(punto):
            print(f"  {NOMBRES[len(estado.puntos) - 1]}: {np.round(punto, 4).tolist()}", flush=True)
            redibujar()

    def reiniciar():
        estado.puntos.clear()
        for i in range(4):
            pl.remove_actor(f"e{i}")
        redibujar()

    def deshacer():
        if estado.puntos:
            pl.remove_actor(f"e{len(estado.puntos) - 1}")
        estado.deshacer()
        redibujar()

    pl.enable_surface_point_picking(callback=al_clic, show_point=False, show_message=False, left_clicking=True)
    pl.add_key_event("u", deshacer)
    pl.add_key_event("r", reiniciar)
    print(estado.siguiente(), flush=True)
    pl.show()
    if not estado.completo:
        print(f"Se marcaron {len(estado.puntos)} de 4 puntos: no se guardó nada.")
        return None
    salida = ruta_malla.with_suffix(".puntos.json")
    guardar_puntos(salida, np.array(estado.puntos), origen=f"marcado a mano en {ruta_malla.name}")
    print(f"Guardado: {salida}\nAhora: python -m tracer.escaneo --malla {ruta_malla}")
    return salida


def main() -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    return 0 if marcar(sys.argv[1]) else 1


if __name__ == "__main__":
    sys.exit(main())
