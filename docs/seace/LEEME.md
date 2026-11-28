# SEACE: precios de referencia (solo contraste)

`tracer/ia/seace.py` saca precios unitarios de expedientes técnicos publicados en el SEACE para
**contrastarlos** con el catálogo oficial. No cambia el presupuesto de Tracer.

## Flujo

1. **Transcribir** (`extraer`): Gemini lee el PDF y copia los APU de las partidas pedidas tal como
   están impresos (números como texto), con la página del PDF y un fragmento literal del encabezado.
2. **Verificar** (automático, sin IA): el código comprueba con `Decimal` que cantidad × precio dé el
   parcial (tolerancia S/ 0.02) y que la suma de parciales dé el precio unitario (S/ 0.05). Los
   problemas quedan anotados en la propuesta (`data/seace/propuestas.json`).
3. **Confirmar** (`confirmar` / `rechazar`): una persona revisa contra el PDF. Una propuesta con
   problemas no se confirma salvo con `--forzar`. Lo confirmado va a `data/precios_confirmados.json`.
4. **`precios_referencia(data)`**: devuelve `{item: (precio Decimal, fuente)}` con lo confirmado,
   donde la fuente cita el expediente, el PDF y la página. Sin archivo devuelve `{}`. Es la entrada
   del reporte "catálogo oficial vs. referencia SEACE".

```python
from tracer.ia.seace import precios_referencia
precios_referencia("data")
# {'05.01.01': (Decimal('118.37'),
#   'SEACE · MUNICIPALIDAD DISTRITAL DE EJEMPLO · LP-SM-3-2026-MDE-1 · precios 08/2026 · expediente.pdf p. 143')}
```

## Límites

- **Solo contraste.** Los precios SEACE nunca reemplazan el catálogo oficial ni los APU de
  `data/apu.json`, y el motor no los lee.
- **La IA transcribe y el código verifica.** Gemini no suma, no redondea ni corrige; si un dato no se
  lee, lo deja en `null` y lo avisa.
- **Nunca calcula montos del presupuesto.** Los montos salen solo de `tracer/core`.
- Es un precio de otra obra, en otra fecha y otro lugar (quedan en la fuente): sirve como referencia,
  no como precio de esta obra.

## Cómo correr el CLI

Requisitos solo para `extraer`: `pip install google-genai` y `GEMINI_API_KEY=` en `.env` (clave de
Google AI Studio). Modelo opcional en `TRACER_MODELO_SEACE` (por defecto `gemini-4-neon`).
Los PDF se bajan a mano del Buscador Público del SEACE (ficha del procedimiento → documentos →
expediente técnico, volumen "Análisis de costos unitarios") y se guardan en `data/seace/`.

```bash
python -m tracer.ia.seace extraer data/seace/expediente.pdf --items 05.01.01 08.01.01 --paginas 120-190
python -m tracer.ia.seace listar
python -m tracer.ia.seace confirmar 05.01.01      # --forzar si la verificación marcó problemas y el PDF dice eso
python -m tracer.ia.seace rechazar 08.01.01
```

`data/seace/` y `data/precios_confirmados.json` son archivos locales y no se versionan: no los
agregues a git (deben quedar excluidos en `.gitignore`).

Pruebas (sin red, sin clave y sin google-genai; usan un cliente falso): `python -m pytest tests/test_seace.py`.
