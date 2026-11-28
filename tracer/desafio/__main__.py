"""python -m tracer.desafio data/desafio3 --version V02 --comparar V01 --auditar [--partidas]

Imprime el presupuesto de una versión, la variación respecto a otra (por partida con efecto cantidad
y precio, y por cambio con la interacción) y la auditoría del presupuesto con errores.
Datos oficiales en data/desafio3/ (no se suben a git). Supuestos: docs/desafio3/SUPUESTOS.md.
"""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal

from tracer.desafio import auditoria, cargar
from tracer.desafio.motor_desafio import crear_motor_desafio

VERSIONES = {"V01": 1, "V02": 2}


def s(x: Decimal) -> str:
    return f"{x:,.2f}"


def main(argv: list[str] | None = None) -> int:
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m tracer.desafio", description="Presupuesto del Desafío 3")
    ap.add_argument("carpeta", nargs="?", default="data/desafio3")
    ap.add_argument("--version", choices=VERSIONES, default="V02")
    ap.add_argument("--comparar", choices=VERSIONES, help="versión base para la variación (p. ej. V01)")
    ap.add_argument("--auditar", action="store_true", help="auditar 07_Presupuesto_con_Errores")
    ap.add_argument("--sin_partidas", action="store_true", help="no listar el detalle por partida")
    ap.add_argument("--app", action="store_true", help="abrir Tracer (la UI) con los datos del desafío")
    ap.add_argument("--desde", choices=VERSIONES, default="V02",
                    help="con --app: V01 = arrancar solo con V01 (demo en vivo: cada pieza cambiada suma su efecto)")
    args = ap.parse_args(argv)

    m = crear_motor_desafio(args.carpeta, args.desde if args.app else "V02")
    if args.app:
        return abrir_app(m)
    print(f"DESAFÍO 3 · {m.datos.naturaleza}")
    problemas = cargar.verificar(m.datos)
    print("Datos: CSV y catálogo xlsx coinciden con el JSON." if not problemas
          else "AVISO datos: " + "; ".join(problemas[:5]))

    v = VERSIONES[args.version]
    p = m.presupuesto(v)
    print(f"\n== Presupuesto {args.version} (S/, sin IGV en P.U.; acero EST-006 estimado según SUPUESTOS.md)")
    if not args.sin_partidas:
        for x in p.partidas:
            marca = "" if x.lineas else "  [fuera de alcance: la fuente no da datos]"
            print(f"  {x.item}  {x.descripcion[:32]:32} {x.metrado:>12,.2f} {x.unidad:5} × {x.precio_unitario:>8,.2f}"
                  f" = {x.parcial:>13,.2f}{marca}")
    print(f"  Costo directo {s(p.costo_directo):>16}\n  Gastos generales 10 % {s(p.gastos_generales):>9}"
          f"\n  Utilidad 8 % {s(p.utilidad):>18}\n  IGV 18 % {s(p.igv):>22}\n  TOTAL {s(p.total):>25}")

    if args.comparar:
        a, b = VERSIONES[args.comparar], v
        pa = m.presupuesto(a)
        print(f"\n== Variación {args.comparar} → {args.version}: CD {s(pa.costo_directo)} → {s(p.costo_directo)}"
              f" (Δ {s(p.costo_directo - pa.costo_directo)}); total {s(pa.total)} → {s(p.total)}"
              f" (Δ {s(p.total - pa.total)})")
        print("  Por partida (efecto cantidad = Δq × P.U. anterior; efecto precio = ΔP.U. × q nueva):")
        for e in m.efectos(a, b):
            print(f"    {e.item} {e.descripcion[:26]:26} Δ {s(e.variacion):>11} = cantidad {s(e.efecto_cantidad):>11}"
                  f" + precio {s(e.efecto_precio):>10}   ({e.cantidad_antes:,.2f} → {e.cantidad_despues:,.2f} {e.unidad})")
        estados = {1: m.versiones[0].ranuras, 2: m.versiones[1].ranuras}
        vc = m.variacion_por_cambio(estados[a], estados[b])
        print("  Por cambio (efecto aislado de cada cambio sobre la versión base, en CD):")
        for r, c in vc["cambios"].items():
            print(f"    {r} {c['nombre']}: {c['de']} → {c['a']}: {s(c['variacion_cd'])}")
            for item, d in c["partidas"].items():
                print(f"        {item} {s(d):>12}")
        print(f"    Interacción entre cambios (no atribuible a uno solo): {s(vc['interaccion'])}")
        print(f"    Cemento: {vc['cemento']}")

    if args.auditar:
        obs, res = auditoria.auditar(m.datos)
        print("\n== Auditoría de 07_Presupuesto_con_Errores.xlsx")
        for o in obs:
            print(f"  fila {o.fila} {o.id}: {o.tipo} · declarado {o.declarado} · esperado {o.esperado} · {o.justificacion}")
        print("  Por registro (impacto = declarado − correcto):")
        for r in res:
            print(f"    fila {r.fila} {r.id:11} {str(r.codigo):8} {r.estado:16} declarado {s(r.parcial_declarado):>10}"
                  f" correcto {s(r.parcial_correcto):>10} impacto {s(r.impacto):>10}")
        print(f"  Impacto total: {s(sum((r.impacto for r in res), Decimal(0)))} cobrados de más")
    return 0


def abrir_app(motor) -> int:
    """La misma app de Tracer (tracer.ui.ventana) con el MotorDesafio en lugar de la demo."""
    from dotenv import load_dotenv
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from tracer.ui.ventana import VentanaPrincipal

    load_dotenv()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Tracer · Desafío 3")
    fuente = QFont()
    fuente.setFamilies(["Inter", "Segoe UI", "DejaVu Sans"])
    app.setFont(fuente)
    ventana = VentanaPrincipal(motor)
    ventana.setWindowTitle("Tracer · Desafío 3 (datos académicos oficiales)")
    ventana.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
