# Importador del Desafío 3 (`tracer/desafio/`)

Supuestos: [`SUPUESTOS.md`](SUPUESTOS.md) (fuente única). Datos oficiales en `data/desafio3/` (fuera de git; el repo es público).

## Uso
```bash
python -m tracer.desafio data/desafio3 --version V02 --comparar V01 --auditar   # presupuesto, variación, auditoría
python -m tracer.desafio data/desafio3 --app                                    # la app de Tracer con el desafío
```

## Piezas
| Archivo | Qué hace |
|---|---|
| `cargar.py` | Lee `09_Datos_del_Proyecto.json` (catálogo, APU, V01/V02, cambios, auditoría) → `Elemento`, `Apu`, `Insumo`. `verificar()` contrasta con `04_Elementos_BIM.csv` y `05_Catalogo_de_Partidas.xlsx`. |
| `xlsx.py` | Lector de .xlsx con la librería estándar (sin dependencias). |
| `reglas.py` | Todas las reglas de metrado → `LineaMetrado` con `guid` = id del elemento y nombre de regla (trazabilidad elemento → regla → partida). |
| `motor_desafio.py` | `MotorDesafio`: misma fachada que `Motor` (la UI, la cámara y el informe lo usan sin cambios). Cada cambio V01→V02 es una ranura (R1 ventana W01, R2 piso P01, R3 columnas, R4 losas, R5 tomacorrientes; marcadores 10–19; R6 = precio del acero). `efectos()` separa cantidad y precio; `variacion_por_cambio()` da el efecto aislado de cada cambio y la interacción. |
| `auditoria.py` | Revisa `07_Presupuesto_con_Errores` (= JSON `auditoria.registros`): duplicado, código nulo/inexistente, unidad, P.U., parcial, metrado propio; impacto en S/. |

## Resultados con los datos oficiales (para el contraste de Precisión)
| | CD | GG | Utilidad | IGV | Total |
|---|---|---|---|---|---|
| V01 | 832,093.00 | 83,209.30 | 66,567.44 | 176,736.55 | 1,158,606.29 |
| V02 | 954,969.80 | 95,496.98 | 76,397.58 | 202,835.58 | 1,329,699.94 |

ΔCD V01→V02 = 122,876.80. Por cambio: ventana +2,304.00 · piso +12,800.00 · columnas +14,496.10 · losas +54,152.80 · tomas +8,000.00 (cambios de cantidad, aislados sobre V01) · acero +31,243.00 (cambio de precio, (p₂ − p₁) × q₂) · interacción columnas × losas −119.10. Cemento no aplicado.
Efecto precio solo en EST-006 (31,243.00); el resto es efecto cantidad. **Contraste de Precisión:** el cálculo independiente (otra sesión, sin ver estos números) coincide partida por partida, en totales, desglose por cambio y auditoría.

Auditoría: duplicado (fila 3, +884.45), código nulo (fila 4 → ARQ-001), unidad m² en EST-003 (fila 5), P.U. 850 en ARQ-006 (fila 6, +15,300.00), parcial 560 ≠ 650 (fila 7, −90.00); filas 2, 8, 9 y 10 control correcto. Impacto neto: S/ 16,094.45 cobrados de más.

## Verificaciones automáticas (`tests/test_desafio.py`)
Mini-proyecto sintético (siempre corre): cada regla, redondeo al final, efectos, cambios y auditoría. Con datos oficiales (se salta si no están): CSV y xlsx = JSON; escenario "V01 + todos los cambios" = registros V02; totales; desglose por cambio; auditoría; CLI.
