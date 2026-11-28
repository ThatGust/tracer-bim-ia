"""Verifica que una rama solo toque las carpetas que le corresponden (AGENTS.md).

Uso: python scripts/verificar_entrega.py [rama] [base]
Sin argumentos usa la rama actual y compara contra origin/main (o main).
"""
from __future__ import annotations

import subprocess
import sys

PERMISOS = {
    "codex/": ("tracer/ui/", "tests/test_ui"),
    "captura/": ("tracer/captura/", "tests/test_captura", "data/marcadores/"),
    "escaneo/": ("tracer/escaneo/", "tests/test_escaneo", "data/escaneos/"),
    "visor/": ("tracer/visor/", "tests/test_visor"),
    "video/": ("video/",),
    "seace/": ("tracer/ia/seace.py", "tests/test_seace", "docs/seace"),
    "desafio/": ("tracer/desafio/", "tests/test_desafio", "docs/desafio3"),
}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    rama = sys.argv[1] if len(sys.argv) > 1 else git("rev-parse", "--abbrev-ref", "HEAD")
    base = sys.argv[2] if len(sys.argv) > 2 else ("origin/main" if git("branch", "-r").find("origin/main") >= 0 else "main")
    prefijo = next((p for p in PERMISOS if rama.startswith(p)), None)
    if prefijo is None:
        print(f"Rama '{rama}': sin restricción de carpetas (integrador o rama no reconocida).")
        return 0
    cambiados = [f for f in git("diff", "--name-only", f"{base}...HEAD").splitlines() if f]
    fuera = [f for f in cambiados if not f.startswith(PERMISOS[prefijo])]
    if fuera:
        print(f"ERROR: la rama '{rama}' solo puede tocar {PERMISOS[prefijo]}. Archivos fuera de su zona:")
        print("\n".join(f"  - {f}" for f in fuera))
        print("Si de verdad necesitas cambiar algo ahí, pídeselo a Claude (integrador).")
        return 1
    print(f"OK: {len(cambiados)} archivo(s), todos dentro de {PERMISOS[prefijo]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
