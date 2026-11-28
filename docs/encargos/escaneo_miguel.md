# Encargo: demostración parcial del escaneo de obra (D-13)

Para: **Claude de Miguel** (rama `escaneo/…`, carpetas `tracer/escaneo/`, `tests/test_escaneo*`, `data/escaneos/`) y **Antigravity de Miguel** (rama `visor/…`, carpetas `tracer/visor/`, `tests/test_visor*`). Lee antes `AGENTS.md`, `docs/CONTRATOS.md` y los nuevos tipos `ElementoEscaneado` y `ResultadoEscaneo` en `tracer/contratos.py`.

## Qué se muestra en el pitch
1. Antes del pitch, Miguel escanea la maqueta con el celular (RealityScan; si falla, Polycam o Scaniverse) y exporta la malla (OBJ, PLY o GLB) a `data/escaneos/`.
2. En la app: se carga la malla, se alinea con el IFC, el visor la pinta por colores (verde dentro de tolerancia, rojo fuera) y aparece la **barra de cobertura**.
3. El escaneo detecta qué variante de V-2 está construida y llama `motor.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {}, "escaneo"))`: el motor valoriza (+S/ 531.36) exactamente como con la cámara. **El escaneo no calcula montos.**

Si el escaneo real no sale bien, la demo usa un **escaneo sintético** generado desde el IFC (mismo flujo, mismo resultado). Debe decir "escaneo sintético" en pantalla.

## Claude de Miguel — `tracer/escaneo/`
1. `sintetico.py`: `generar(ruta_ifc, ranuras, ruido=0.005, huecos=0.15, escala=1/50, semilla=0) -> pyvista.PolyData` nube de puntos muestreada de las mallas activas (usa `tracer.visor.visor3d.cargar_mallas`), con ruido, zonas sin escanear y escala/rotación arbitrarias (como sale de RealityScan). CLI: `python -m tracer.escaneo.sintetico --ancha --salida data/escaneos/sintetico.ply`.
2. `alineacion.py`: `alinear(origen: np.ndarray (n×3), destino: np.ndarray (n×3)) -> (matriz 4×4, escala, error_rms)` por Umeyama (similitud con escala), con ≥ 3 puntos de control. Los puntos de control del modelo: esquinas de la base (marcadores 0–3). Herramienta `python -m tracer.escaneo.puntos malla.obj` para que Miguel marque con clic los 4 puntos en la malla escaneada y se guarden en `data/escaneos/<nombre>.puntos.json`. Si la malla tiene textura con los ArUco, detectar los marcadores en la textura es un extra, no obligatorio.
3. `comparacion.py`: `comparar(escaneo: PolyData, mallas: dict[guid, PolyData], elementos, estado, tolerancia=0.03) -> ResultadoEscaneo`. Por elemento activo: cobertura (fracción de puntos muestreados en su superficie con un punto del escaneo a menos de `tolerancia`), desviación media, presente. Para cada ranura, elegir la variante cuya malla coincide mejor con el escaneo → `ranuras_detectadas`. `cobertura_total` = elementos activos con cobertura ≥ 0.5 / total. Usa numpy/scipy si está, si no `pyvista` (`find_closest_point` o `compute_implicit_distance`). Tolerancia y distancias en metros de obra (después de escalar).
4. `__main__.py`: `python -m tracer.escaneo --malla data/escaneos/x.ply [--puntos x.puntos.json] [--aplicar]` imprime el resultado y, con `--aplicar`, llama `motor.aplicar_ranuras(..., "escaneo")`.
5. Pruebas `tests/test_escaneo.py` sin cámara: el sintético con R1 ancha → `ranuras_detectadas == {"R1": "ancha", ...}`, alineación recupera escala 50 con error < 1 cm, cobertura < 1 cuando hay huecos, y con `--aplicar` el motor da +531.36.

## Antigravity de Miguel — `tracer/visor/`
1. En `Visor3D`: `mostrar_escaneo(puntos: PolyData, distancias: np.ndarray | None, tolerancia: float)` dibuja la nube alineada encima del modelo (verde #1E6B3A dentro de tolerancia, rojo #B42318 fuera, gris sin dato) y `ocultar_escaneo()`. Leyenda pequeña "Escaneo · tolerancia ±3 cm".
2. `tracer/visor/cobertura.py`: `BarraCobertura(QWidget)` con `set_valor(fraccion: float, detalle: str)`: barra ámbar #E8A33D sobre azul marino, texto "Cobertura del escaneo: 82 % · 17 de 21 elementos". Pensada también para animarse mientras "se escanea" (`animar_hasta(fraccion, ms)`).
3. Pruebas sin pantalla en `tests/test_visor_escaneo.py`.

## Integración (Claude integrador)
La UI (botón "Cargar escaneo", barra de cobertura bajo el visor) la conecta Claude en la rama de integración cuando ambos PR estén fusionados. No toquen `tracer/ui/`.

## Orden y plazo
Primero el escaneo sintético + comparación + pruebas (la demo funciona sin celular). Luego la herramienta de puntos y el escaneo real de la maqueta. PR pequeños; avisen por Orca al abrirlos.
