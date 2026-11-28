"""python -m tracer.escaneo --malla data/escaneos/x.ply [--puntos x.puntos.json] [--aplicar]
python -m tracer.escaneo --sintetico [--ancha] [--aplicar]      # escaneo sintético en memoria (plan B)

Imprime el resultado del escaneo (cobertura, desviación por elemento, variante detectada) y, con
--aplicar, llama motor.aplicar_ranuras(EventoRanuras(ranuras_detectadas, {}, "escaneo")).
El escaneo no calcula montos: la variación que se imprime la calcula el motor.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from tracer.escaneo import comparacion, flujo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tracer.escaneo", description="Escaneo de obra vs IFC (D-13)")
    fuente = ap.add_mutually_exclusive_group(required=True)
    fuente.add_argument("--malla", help="OBJ / PLY / GLB exportado del celular (o del simulador)")
    fuente.add_argument("--sintetico", action="store_true", help="genera el escaneo sintético en memoria")
    ap.add_argument("--puntos", help="puntos de control (por defecto <malla>.puntos.json)")
    ap.add_argument("--ancha", action="store_true", help="con --sintetico: V-2 ancha construida")
    ap.add_argument("--tolerancia", type=float, default=comparacion.TOLERANCIA, help="metros de obra")
    ap.add_argument("--aplicar", action="store_true", help="registrar lo detectado en el motor (fuente escaneo)")
    ap.add_argument("--versiones", default=None,
                    help="versiones.jsonl del motor (por defecto el de data/; sin --aplicar no se escribe nada)")
    args = ap.parse_args(argv)
    for flujo_salida in (sys.stdout, sys.stderr):
        if hasattr(flujo_salida, "reconfigure"):
            flujo_salida.reconfigure(encoding="utf-8", errors="replace")

    from tracer.core.motor import Motor
    motor = Motor(versiones=args.versiones) if args.versiones else Motor()
    actual = motor.versiones[-1]
    if args.sintetico:
        ranuras = {**actual.ranuras, "R1": "ancha" if args.ancha else "normal"}
        analisis = flujo.analizar_sintetico(motor, ranuras, tolerancia=args.tolerancia)
    else:
        analisis = flujo.analizar_archivo(args.malla, motor, args.puntos, args.tolerancia)
    r = analisis.resultado

    nombres = {e.guid: e.nombre for e in motor.elementos}
    print(("ESCANEO SINTÉTICO" if analisis.sintetico else f"Escaneo {analisis.ruta}")
          + f" · {analisis.nube.n_points} puntos · escala {r.escala:.2f} · error de alineación {100 * r.error_alineacion:.1f} cm")
    print(f"Cobertura: {100 * r.cobertura_total:.0f} % · "
          f"{sum(e.cobertura >= comparacion.UMBRAL_COBERTURA for e in r.elementos)} de {len(r.elementos)} elementos"
          f" · tolerancia ±{100 * r.tolerancia:.0f} cm")
    for e in sorted(r.elementos, key=lambda x: x.cobertura):
        desv = "sin puntos" if e.desviacion_media is None else f"{100 * e.desviacion_media:.1f} cm"
        marca = "OK " if e.dentro_tolerancia and e.presente else "!! "
        print(f"  {marca}{nombres.get(e.guid, e.guid)[:34]:34} cobertura {100 * e.cobertura:5.1f} % · desviación {desv}")
    print(f"Variante detectada: {r.ranuras_detectadas or 'ninguna (sin diferencia clara)'}"
          f" · versión actual v{actual.version}: {actual.ranuras}")

    if args.aplicar:
        version = flujo.aplicar(motor, r)
        if version is None:
            print("Sin cambios: el motor ya tenía ese estado (no se creó versión).")
        else:
            neto = sum(d.variacion for d in motor.comparar(actual.version, version.version))
            print(f"Versión {version.version} ({version.fuente}): {version.ranuras} · variación (motor): "
                  f"{'+' if neto > 0 else ''}S/ {neto:,.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
