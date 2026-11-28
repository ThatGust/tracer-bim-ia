# Encargo: visor 3D (Antigravity de Miguel)

Rama: `visor/<tema>` · Carpetas: `tracer/visor/`, `tests/test_visor*` · Lee antes: `AGENTS.md`, `docs/CONTRATOS.md`.

## Objetivo
Un widget Qt que muestra el modelo IFC en 3D y resalta elementos por GlobalId. Lo inserta Codex en la ventana principal.

## Interfaz exacta (no cambiarla sin avisar a Claude)
```python
# tracer/visor/visor3d.py
class Visor3D(QWidget):
    elemento_clic = Signal(str)                      # GlobalId del elemento clicado
    def __init__(self, ruta_ifc: str, parent=None): ...
    def mostrar_estado(self, ranuras: dict[str, str]) -> None:
        """Oculta las variantes inactivas (Pset Tracer_Variante) y muestra las activas."""
    def resaltar(self, guids: list[str], modo: str = "seleccion") -> None:
        """modo: 'seleccion' (ámbar #E8A33D), 'ia' (violeta #5B21B6), 'obra' (cian #0369A1), 'limpiar'."""
    def encuadrar(self, guid: str) -> None: ...
```
- Geometría: `ifcopenshell.geom` (iterador, `USE_WORLD_COORDS=True`) → una malla `pyvista.PolyData` por GlobalId → `pyvistaqt.QtInteractor` dentro del widget.
- Colores base por clase (muros terracota claro, losa gris, ventanas celeste semitransparente, puertas madera). Fondo claro (#F4F6F9 → #DCE3EB).
- Clic con picking → emite `elemento_clic(guid)`.
- Debe abrir `data/vivienda_demo.ifc` en < 3 s.

## Extra (si da el tiempo)
`exportar_glb(ruta_ifc, salida)` en `tracer/visor/exportar.py`: GLB con cada malla nombrada por su GlobalId (para la AR de tablet, solo visión).

## Pruebas (obligatorio)
`tests/test_visor.py`: carga el IFC de ejemplo **sin abrir ventana** (función separada `cargar_mallas(ruta) -> dict[guid, PolyData]`) y verifica que hay mallas para los muros y para ambas variantes de V-2. Debe correr en la CI (Linux, `QT_QPA_PLATFORM=offscreen`, `pyvista.OFF_SCREEN=True`).

## Prueba manual
`python -m tracer.visor.visor3d` abre una ventana con el modelo; teclas 1/2 alternan R1 normal/ancha.

## No hacer
No tocar `tracer/core`, `tracer/ui`, `tracer/captura`. No calcular cantidades: eso es del núcleo.
