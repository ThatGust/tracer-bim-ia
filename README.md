# Tracer

**Cada sol que cambia, explicado y con fuente.** App de escritorio para arquitectos e ingenieros civiles: lee un modelo IFC, metra con plantillas, presupuesta con APU citados, compara versiones (contrato frente a lo construido) y explica cada variación de costo. La IA solo propone partidas y redacta; los números los calcula código reproducible.

Hackathon BIM + IA UNSA 2026 · Reto 3 (costos y presupuestos) · 28 nov 2026. **Todas las cifras son datos de ejemplo.**

## Núcleo de la demo (prioridad)
1. Motor: IFC → metrado → presupuesto → diferencias (`tracer/core`) ✅
2. Tabla S10 con v3/v4 y +S/ 531.36 (`tracer/ui`)
3. Informe de variación + explicación (`tracer/ia`, `tracer/ui`)
4. Trazabilidad monto → APU → metrado → elemento (`tracer/ui`)
5. Plan B por ranura (`tracer/ui`) · 6. Cámara ArUco (`tracer/captura`)
7. IA propone partidas (`tracer/ia`) · 8. Visor 3D (`tracer/visor`) · 9. AR sobre la cámara (`tracer/captura`)

## Empezar
```bash
py -3.12 -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest          # números dorados
python -m tracer          # abre la app (cuando la UI esté fusionada)
```
Reglas de trabajo, ramas y entregas: **[AGENTS.md](AGENTS.md)**. Contratos: [docs/CONTRATOS.md](docs/CONTRATOS.md). Encargos: [docs/encargos/](docs/encargos/).
