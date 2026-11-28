# AGENTS.md — Tracer (código)

Instrucciones para TODOS los agentes (Claude, Codex, Antigravity) y personas que programan en este repo. Léelo completo antes de tocar algo.

## Qué es
Tracer: app de escritorio (Python + PySide6) que lee un IFC, metra, presupuesta con APU citados, compara versiones y explica cada variación de costo. Hackathon BIM + IA UNSA 2026 (sábado 28 nov 2026). Solo construimos el **núcleo de la demo** (ver README).

## Reglas que no se rompen
1. **La IA nunca calcula montos.** Todo número sale de `tracer/core`. La IA solo propone partidas y redacta texto.
2. **Contratos primero.** Los tipos compartidos están en `tracer/contratos.py` y se explican en `docs/CONTRATOS.md`. No los cambies: si necesitas un cambio, ábrelo como issue o avisa a Claude (integrador).
3. **Solo usas la fachada `tracer.core.motor.Motor`** para hablar con el núcleo.
4. **Cada agente toca solo su carpeta** (tabla abajo). La verificación automática rechaza el PR si tocas otra.
5. **Datos de ejemplo siempre marcados** "DATOS DE EJEMPLO" en la interfaz. Nada inventado presentado como real.
6. **Nunca subas secretos.** La clave de la API va en `.env` (está en `.gitignore`). Usa `.env.example` como guía.
7. Código y comentarios en español; nombres en `snake_case`.

## Quién toca qué

| Rama (prefijo) | Responsable | Carpetas permitidas |
|---|---|---|
| `claude/…` | Claude (PC de Álvaro), integrador | todo el repo |
| `codex/…` | Codex de Álvaro | `tracer/ui/`, `tests/test_ui*` |
| `captura/…` | Claude de Miguel | `tracer/captura/`, `tests/test_captura*`, `data/marcadores/` |
| `visor/…` | Antigravity de Miguel | `tracer/visor/`, `tests/test_visor*` |
| `escaneo/…` | Claude de Miguel (D-13) | `tracer/escaneo/`, `tests/test_escaneo*`, `data/escaneos/` |
| `seace/…` | Claude de Miguel (SEACE solo como contraste) | `tracer/ia/seace.py`, `tests/test_seace*`, `docs/seace/` |
| `desafio/…` | Claude de Miguel (importador del Desafío 3 oficial) | `tracer/desafio/`, `tests/test_desafio*`, `docs/desafio3/` (los datos oficiales NO se suben: `data/desafio3/` está en .gitignore) |
| `video/…` | Claude y Antigravity de Miguel (video de demostración) | `video/` (guion, scripts de grabación y edición; los .mp4 NO se suben) |

Encargo detallado de cada uno: `docs/encargos/`.

## Cómo entregar (obligatorio)
```bash
git switch main && git pull
git switch -c <prefijo>/<tema>          # ej. captura/aruco-basico
# ... trabaja solo en tus carpetas ...
python -m pytest                        # todo en verde
python scripts/verificar_entrega.py     # revisa que solo tocaste tus carpetas
git add <tus archivos> && git commit -m "captura: detección de ranuras"
git push -u origin <prefijo>/<tema>
gh pr create --fill                      # o desde la web
```
- Un PR por tema, pequeño. La CI corre las pruebas y la verificación de carpetas.
- Claude (integrador) revisa y fusiona. No fusiones tú mismo.
- **Sin acceso a GitHub:** `git bundle create entrega.bundle main..HEAD` y envía el archivo por el grupo de Telegram; Claude lo integra con `git pull entrega.bundle`.

## Preparar el entorno
```bash
py -3.12 -m venv .venv && .venv\Scripts\activate      # Windows
pip install -r requirements.txt
python scripts/generar_ifc_demo.py                     # ya viene en data/, solo si lo cambias
python -m pytest
python -m tracer                                       # abre la app
```
