# Guion del video de demostración de Tracer

**Duración:** ~80 s · **Formato:** 1920×1080, 30 fps, H.264 · **Audio:** sin audio (o voz en off que lea los subtítulos) · **Subtítulos:** español, abajo al centro.
**Rótulo permanente:** "Datos de ejemplo" (esquina superior derecha, pequeño).
**Paleta:** fondo #13233A · acento #E8A33D · texto blanco · fuente Inter / Segoe UI.
**Datos para la máquina:** `video/escenas.json` (mismas escenas, tiempos y textos). Si cambias algo aquí, cámbialo allí.

## Reglas
1. **Todas las cifras salen de la app** (tabla, etiqueta AR, barra). En la edición solo se escriben títulos y subtítulos; los subtítulos citan las cifras que se ven en pantalla, nunca otras.
2. **Lo simulado se dice simulado:** "escaneo sintético" o "maqueta virtual (simulada)" en una etiqueta visible mientras dure la toma.
3. Sin música (si se agrega, solo con licencia libre registrada en `video/LEEME.md`). Ninguna marca salvo mencionar "RealityScan" como herramienta usada.
4. Antes de cada toma de la app: estado limpio (`grabar.py` borra `data/versiones.jsonl` y `data/plantillas_confirmadas.json`).

## Escenas

| # | Tiempo | Toma | Qué se ve | Subtítulo |
|---|---|---|---|---|
| 1 | 0–5 s | Título (edición) | Ícono `tracer/ui/recursos/tracer_simbolo.svg` y el título sobre #13233A | **Tracer · De la obra al costo: cada sol, con fuente** |
| 2 | 5–20 s | `02_escaneo_celular` · celular (Miguel) | Grabación de pantalla del celular con RealityScan recorriendo la maqueta (o la hoja de marcadores si aún no hay maqueta) | 0–7 s: "En obra, un celular escanea lo construido (RealityScan)." · 7–15 s: "El escaneo se exporta como malla 3D (OBJ / PLY)." |
| 3 | 20–30 s | `03_cargar_escaneo` · app (`grabar.py`) + puntos (Miguel) | Menú **Escaneo de obra → Cargar escaneo** y la herramienta de 4 puntos (`python -m tracer.escaneo.puntos`) | 0–5 s: "Tracer lo alinea con el modelo BIM usando 4 puntos de control." · 5–10 s: "La escala 1:50 de la maqueta se recupera sola." |
| 4 | 30–50 s | `04_tracer_escaneo` · app (`grabar.py`) | Nube verde/roja sobre el modelo, barra de cobertura que se llena, versión **"Según lo construido · v4"**, tabla con ▲ +748.80 / ▼ −136.80 / ▼ −80.64 y CD S/ 48,775.68 | 0–6 s: "Cada punto se compara con el IFC: verde dentro de ±3 cm, rojo fuera." · 6–12 s: "Tracer detecta que se construyó la ventana V-2 ancha." · 12–20 s: "El motor de costos valoriza el cambio partida por partida." |
| 5 | 50–60 s | `05_camara` · app (`grabar.py`) | Panel **Cámara de obra**: la pieza 12 cambia a 13, etiqueta AR "▲ +S/ 531.36", luego el visor con la ventana en cian | 0–5 s: "También en tiempo real: una cámara reconoce cada pieza por su marcador." · 5–10 s: "El costo aparece sobre la pieza que cambió." |
| 6 | 60–70 s | `06_trazabilidad` · app (`grabar.py`) | Doble clic en **08.01.01** → ventana de trazabilidad: partida, APU con fuente, elemento IFC; "Encuadrar en visor" | 0–5 s: "Doble clic: de la partida al análisis de precio y a su fuente." · 5–10 s: "…y al elemento exacto del modelo IFC." |
| 7 | 70–75 s | Cierre (edición) | Texto sobre #13233A, ícono | **Las herramientas te dan un número. Tracer te dice qué se construyó, cuánto cuesta y de dónde sale cada sol.** |

### Plan B por escena (si una toma real no sale)
- **2 sin maqueta:** escanear la hoja de marcadores sobre la mesa; subtítulo 0–7 s: "En obra, un celular escanea lo construido (RealityScan). Aquí: hoja de prueba, no la maqueta."
- **3–4 si la malla real no alinea:** usar **Escaneo de obra → Escaneo sintético de la obra (demo)**. Etiqueta visible "escaneo sintético" y subtítulo de la escena 3: "Escaneo sintético generado desde el IFC (simulado)." (`grabar.py --escena 04_tracer_escaneo` lo hace así por defecto).
- **5 sin cámara:** `grabar.py` usa el video de la **maqueta virtual** (`TRACER_CAMARA`); etiqueta "maqueta virtual (simulada)".

## Tomas reales con Miguel (escena 2 y, si se puede, 3 y 5)
1. Antes: `git pull` en `main`, cerrar la app.
2. **Escena 2 (celular):** activar la grabación de pantalla del celular, abrir RealityScan, recorrer la maqueta despacio en círculo (2 vueltas, a 30–50 cm, buena luz, sin reflejos). Exportar la malla como **OBJ** y copiarla a `data/escaneos/maqueta.obj`. Pasar el video del celular a `video/tomas/02_escaneo_celular.mp4`.
3. **Escena 3 (puntos):** `python -m tracer.escaneo.puntos data/escaneos/maqueta.obj` grabando con `python video/grabar.py --escritorio 15 --salida video/tomas/03_puntos.mp4`; luego `python video/grabar.py --escena 03_cargar_escaneo --malla data/escaneos/maqueta.obj`.
4. **Escena 5 real (opcional):** `python video/grabar.py --escena 05_camara --camara 0` y cambiar la pieza 12 por la 13 cuando lo indique la consola.
