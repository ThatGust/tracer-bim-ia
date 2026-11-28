"""python -m tracer → abre la app."""
from dotenv import load_dotenv

load_dotenv()

try:
    from tracer.ui.ventana import main
except ImportError as e:  # la UI aún no está fusionada
    raise SystemExit(f"La interfaz aún no está disponible ({e}). Ver docs/encargos/ui_codex.md") from e

main()
