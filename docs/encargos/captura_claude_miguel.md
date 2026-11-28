# Encargo: módulo de captura (Claude de Miguel)

Rama: `captura/<tema>` · Carpetas: `tracer/captura/`, `tests/test_captura*`, `data/marcadores/` · Lee antes: `AGENTS.md`, `docs/CONTRATOS.md`.

## Objetivo
La cámara mira la maqueta, reconoce qué pieza hay en cada ranura y llama a `motor.aplicar_ranuras(...)`. En la demo la cámara "simula el escáner de obra" (D-09). Si falla, el plan B (botones de la UI, los hace Codex) usa la misma función.

## Entregables (en orden; lo de arriba es imprescindible)
1. `tracer/captura/deteccion.py` — función **pura**, sin cámara:
   ```python
   def detectar(frame_bgr, cfg_ranuras: dict) -> dict[str, tuple[str, int]]:
       """Devuelve {ranura: (variante, marcador)} para los marcadores de pieza visibles."""
   ```
   ArUco `DICT_4X4_50`. El ID del marcador identifica ranura y variante (`data/ranuras.json`). Ignora IDs 0–3 (esquinas).
2. `tracer/captura/estabilizador.py` — `Estabilizador(n=10)`: solo confirma un cambio de variante tras 10 cuadros seguidos iguales; si un marcador desaparece, la ranura **mantiene** su última variante (D-04: tapar un marcador no cambia el presupuesto).
3. `tracer/captura/camara.py` — `Captura(motor, indice_camara=0)` con `iniciar()`, `detener()`, `ultimo_cuadro()` (BGR con overlay) y un hilo propio (`threading`). Al confirmar un cambio llama `motor.aplicar_ranuras(EventoRanuras(ranuras, piezas, "camara"))`. Sin dependencias de Qt (la UI muestra `ultimo_cuadro()`).
4. `data/marcadores/` + `scripts`… (dentro de `tracer/captura/generar_marcadores.py`): genera PNG imprimibles de los marcadores 0–3 (4 cm) y 12–15 (2 cm) a 300 dpi para pegar en la maqueta.
5. **AR nivel 1** (si da el tiempo): `overlay.py` con `dibujar_etiqueta(frame, centro_px, texto, color)` sobre el marcador de la pieza cambiada, p. ej. "▲ +S/ 748.80 · V-2". El texto te lo da la UI/motor; tú solo dibujas.

## Pruebas (obligatorio)
`tests/test_captura.py` sin cámara: genera imágenes sintéticas con `cv2.aruco.generateImageMarker`, pégalas sobre un fondo, y verifica `detectar()` y el `Estabilizador` (cambio tras 10 cuadros; marcador tapado mantiene variante). Debe correr en la CI (Linux, sin cámara).

## Prueba manual
`python -m tracer.captura.camara` abre una ventana OpenCV con el overlay e imprime cada versión nueva.

## No hacer
No tocar `tracer/core`, `tracer/ui`, `tracer/visor`. No escribir `versiones.jsonl` directo: solo vía `motor.aplicar_ranuras`.
