# Contratos entre módulos

Fuente de verdad: `tracer/contratos.py`. Este archivo lo explica. Si algo no cuadra, manda el código.

## Fachada del núcleo: `tracer.core.motor.Motor`

| Método | Devuelve | Para qué |
|---|---|---|
| `Motor(data=..., ifc=..., versiones=...)` | — | Carga IFC, plantillas, APU, ranuras y versiones. Sin argumentos usa `data/`. |
| `presupuesto(version=None)` | `Presupuesto` | Partidas, CD, GG, utilidad, IGV, total. `None` = versión actual. |
| `comparar(a, b)` | `list[Diferencia]` | Qué partidas cambian y cuánto (con signo). |
| `explicar(a, b)` | `(informe: list[str], texto: str, origen)` | Informe técnico + explicación. `origen` = `"plantilla"` o `"api"`. |
| `pendientes_ia()` | `list[Propuesta]` | Partidas propuestas por la IA sin confirmar (cola de revisión). |
| `confirmar_plantilla(item)` | — | El revisor confirma: la propuesta queda como regla. |
| `aplicar_ranuras(EventoRanuras)` | `Version` o `None` | **Única entrada** de la cámara y del plan B. `None` si no cambió nada. |
| `suscribir(fn)` | — | `fn(Version)` se llama al crear una versión. **Puede llamarse desde otro hilo**: en Qt, reenvía con una señal. |
| `elemento(guid)`, `apu(item)`, `versiones`, `elementos`, `ranuras` | — | Consultas. |

## Tipos (resumen)
- `Elemento`: `guid, clase, nombre, material, nivel, cantidades, ranura, variante, marcador, anfitrion`.
- `LineaMetrado`: `item, descripcion, guid, veces, largo, ancho, alto, parcial, regla` (veces negativo = descuento).
- `Partida`: `item, descripcion, unidad, metrado, precio_unitario, parcial, origen ("regla"|"ia"|"revisar"|"manual"), lineas`.
- `Presupuesto`: `version, partidas, costo_directo, gastos_generales, utilidad, igv, total`.
- `Version` (D-04): `version, ts, piezas, fuente, ranuras, nota`. Se guarda en `data/versiones.jsonl` (no se sube a git).
- `Diferencia`: `item, descripcion, unidad, metrado_antes, metrado_despues, precio_unitario, variacion, guids`.
- `Propuesta`: `guid, item, descripcion, confianza (0–100), alternativas, porque, origen, estado`. **Sin montos.**
- `EventoRanuras`: `ranuras {"R1": "ancha"}, piezas {"R1": 13}, fuente ("camara"|"manual")`.

Montos: `Decimal` con 2 decimales. Para mostrar: `f"{x:,.2f}"`.

## Ranuras y marcadores (`data/ranuras.json`)
Cada variante tiene un marcador ArUco único (DICT_4X4_50). El ID del marcador basta para saber ranura y variante; las esquinas (IDs 0–3) solo sirven para la pose (AR).

| Ranura | Variante | Marcador |
|---|---|---|
| R1 Ventana V-2 | normal / ancha | 12 / 13 |
| R2 Piso | vinilico / ceramico | 14 / 15 |

## En el IFC
Las piezas intercambiables llevan el Pset `Tracer_Variante` con `Ranura`, `Variante`, `Marcador`. Una pieza cuenta solo si su variante está activa. El IFC de ejemplo: `data/vivienda_demo.ifc` (generado por `scripts/generar_ifc_demo.py`, GlobalId estables).

## Números dorados (no deben cambiar con datos de ejemplo)
v3: muro 112.32 m², tarrajeo 224.64 m², ventanas 5.76 m², CD 48,244.32, total 67,175.39 · v1 → v2: +672.00 · v3 → v4 (V-2 ancha): ventana +748.80, muro −136.80, tarrajeo −80.64, neto +531.36, CD 48,775.68. Ver `tests/test_motor.py`.
