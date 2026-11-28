# Encargo: interfaz de escritorio (Codex de Álvaro)

Rama: `codex/<tema>` · Carpetas: `tracer/ui/`, `tests/test_ui*` · Lee antes: `AGENTS.md`, `docs/CONTRATOS.md`, `../AGENTS.md` §5 (paleta).

## Objetivo
La ventana principal en PySide6 según la maquetación (https://claude.ai/artifact/MCQQUCSL5LG3ASEvSTMVTt, pantallas 1, 3, 4, 9 y 10; capturas en `docs/maqueta/` si no tienes acceso). Solo usa `Motor`; no calcules nada.

## Entregables (en orden)
1. `tracer/ui/ventana.py` — `VentanaPrincipal(motor)`:
   - Barra superior: logo, selector de versión (lista de `motor.versiones`; por defecto compara contrato v3 con la última), etiqueta **DATOS DE EJEMPLO**.
   - Izquierda: árbol de clases IFC con conteo (`motor.elementos`).
   - Centro arriba: hueco para `Visor3D` (de `tracer.visor.visor3d`; si no existe aún, un `QLabel` "Visor 3D (pendiente)"). Centro abajo: **tabla S10** (Ítem, Descripción, Und., Metrado, P.U., Parcial, Δ vs contrato, Origen).
   - Derecha: panel "Partida propuesta" (de `motor.pendientes_ia()`; violeta ✦ con %, alternativas, botón Confirmar → `motor.confirmar_plantilla(item)`).
   - Abajo: barra con CD, GG, utilidad, IGV, total y variación.
2. **Plan B**: botones por ranura (de `motor.ranuras`) que llaman `motor.aplicar_ranuras(EventoRanuras({r: v}, {}, "manual"))`.
3. **Reacción a versiones nuevas**: `motor.suscribir(fn)` puede llamarse desde el hilo de la cámara → reenvía con una `Signal` de Qt y refresca tabla, totales e informe.
4. `tracer/ui/informe.py` — panel/diálogo "Informe de variación": `motor.explicar(a, b)` (informe técnico + explicación, con su origen) y la tabla de partidas afectadas.
5. `tracer/ui/trazabilidad.py` — doble clic en una partida: cadena monto → partida → APU (`motor.apu(item).insumos` con fuente) → líneas de metrado (`partida.lineas`) → elemento (`motor.elemento(guid)`); botón que llama `visor.encuadrar(guid)`.
6. Panel de cámara (si existe `tracer.captura.camara.Captura`): muestra `ultimo_cuadro()` con un `QTimer` a ~15 fps.
7. `tracer/__main__.py` ya existe y llama `tracer.ui.ventana.main()`: implementa `main()`.

## Estilo
Paleta de `../AGENTS.md` §5: cada color significa una sola cosa y nunca va solo (▲/▼, ✦, ✓, ⚠). Fuente Inter/Segoe UI; números tabulares. Montos con `f"{x:,.2f}"`.

## Pruebas
`tests/test_ui.py` con `QT_QPA_PLATFORM=offscreen`: crea la ventana con `Motor(versiones=tmp)`, aplica R1=ancha por plan B y verifica que la barra muestra `48,775.68` y la tabla `+748.80`.

## No hacer
No tocar `tracer/core`, `tracer/captura`, `tracer/visor`. No escribir cifras a mano: todas salen del motor.
