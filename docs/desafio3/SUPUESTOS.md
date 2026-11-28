# Desafío 3 · Supuestos de cálculo (fuente única)

Fuente: `01_Datos_del_Desafio_3.pdf` y `09_Datos_del_Proyecto.json` (28 nov 2026). Los datos oficiales están en `data/desafio3/` y **no se suben a git**. Todo lo que no dicen las fuentes y decidimos nosotros va aquí; el importador de Tracer (`tracer/desafio/`) y el cálculo independiente de Codex deben usar EXACTAMENTE estos supuestos para que el contraste de **Precisión** tenga sentido.

## Datos
- Elementos: `09_Datos_del_Proyecto.json` → `versiones.V01` y `versiones.V02` (520 cada una). El CSV `04_Elementos_BIM.csv` es solo V01 (debe coincidir con el JSON; si no, manda el JSON y se reporta la diferencia).
- Catálogo (34 partidas, P.U. sin IGV): `catalogo` del JSON = `05_Catalogo_de_Partidas.xlsx`.
- V02: mantiene ejes, cotas y huecos; alturas libres y luces ya vienen actualizadas en `versiones.V02`. Acero S/ 7.20/kg. **El cambio de cemento NO se aplica** (precios cerrados sin APU desagregado).
- Nulos = no aplica / no suministrado, nunca cero.

## Reglas de metrado (JSON `reglas`)
| Partida | Regla |
|---|---|
| EST-003 Concreto columnas (m³) | longitud × ancho × altura (altura libre). |
| EST-004 Concreto vigas (m³) | longitud × ancho × (altura − espesor), con espesor = espesor de losa del registro. |
| EST-005 Concreto losas (m³) | (área bruta − área de huecos) × espesor. |
| EST-007 Encofrado columnas (m²) | 2 × (longitud + ancho) × altura. Sin deducir encuentros. |
| EST-008 Encofrado vigas (m²) | longitud × [ancho + 2 × (altura − espesor)]. |
| EST-009 Encofrado losas (m²) | **Supuesto:** por nivel, (área bruta − huecos) − Σ(longitud × ancho de vigas del nivel) − Σ(longitud × ancho de columnas que llegan a esa losa). |
| EST-006 Acero (kg) | **Estimado** (la fuente lo declara opcional): 120 kg/m³ × concreto de columnas + 140 × vigas + 90 × losas. Se incluye en el presupuesto, rotulado "estimado", para que el cambio de precio del acero tenga efecto. |
| ARQ-001 Muro de ladrillo 15 cm (m²) | longitud × altura − Σ vanos vinculados por `id_anfitrion` (puertas: ancho × alto; ventanas: ancho × alto). |
| ARQ-002 / ARQ-003 Tarrajeo interior / exterior (m²) | área neta del muro, una cara cada uno (M01 y M02 tienen una cara interior y una exterior). |
| ARQ-004 / ARQ-005 Pintura interior / exterior (m²) | igual que tarrajeo: área neta, una cara cada uno. |
| ARQ-006 / ARQ-007 Piso cerámico / porcelanato (m²) | área declarada, según el material del registro. |
| ARQ-009 Puerta (und.) · SAN-005..008 aparatos (und.) | cantidad (1 por registro si no trae `cantidad`). |
| ARQ-010 Ventana (m²) | ancho × alto de cada ventana. |
| SAN-001..004 Tuberías (m) | longitud por diámetro (½", ¾", 2", 4"). |
| ELE-001..006 (pto./und.) | cantidad del registro: alumbrado → ELE-001, tomacorriente → ELE-002, interruptor → ELE-003, tablero → ELE-004, luminaria → ELE-005, comunicaciones → ELE-006. Salida y luminaria no se duplican. |
| Fuera de alcance (metrado 0, se declara) | EST-001 excavación, EST-002 cimentaciones, ARQ-008 contrazócalo, ARQ-011 impermeabilización: la fuente no da datos. |

## Redondeo y economía
- Cantidades sin redondear durante el cálculo. **Metrado por partida** = suma sin redondear; se muestra con 2 decimales.
- **Parcial** = metrado (sin redondear) × P.U., redondeado a 2 decimales (HALF_UP) **al final**, como pide la fuente.
- CD = Σ parciales redondeados. GG = 10 % CD; Utilidad = 8 % CD; IGV = 18 % × (CD + GG + U); Total = CD + GG + U + IGV; cada uno redondeado a 2 decimales.

## Separación de efectos V01 → V02 (indicador "Actualización")
Por partida: Δ = **efecto cantidad** (q₂ − q₁) × p₁ + **efecto precio** (p₂ − p₁) × q₂. Se reporta además por cambio (columnas, losas, piso, ventana, tomas, acero). Los efectos indirectos se atribuyen al cambio que los causa (p. ej., ventana W01 → ventana +, muro −, tarrajeo y pintura −).

## Auditoría (`07_Presupuesto_con_Errores.xlsx` = JSON `auditoria.registros`)
Para cada registro: duplicado (mismo id y partida), código nulo o inexistente, unidad distinta a la del catálogo, P.U. distinto al catálogo, parcial ≠ cantidad × P.U., cantidad distinta al metrado propio del elemento según las reglas (tolerancia ±0.01 en la unidad de la partida). Salida: fila, id, tipo de error, valor declarado, valor esperado, impacto en S/ y justificación. Los registros sin error se marcan "control correcto".

## Tolerancia para el contraste de Precisión
Diferencia por partida ≤ S/ 0.01 entre Tracer y el cálculo independiente; cualquier diferencia mayor se explica (supuesto distinto) o se corrige.

## Convenciones añadidas tras el contraste (28 nov)
- Contraste de precisión: 68 parciales (34 partidas × V01/V02) idénticos entre Tracer y el cálculo independiente (diferencia máxima S/ 0.00).
- Atribución por cambio: dos métodos válidos que suman lo mismo. Tracer: efecto aislado de cada cambio + línea "interacción". Cálculo independiente: secuencial (columnas → losas → ...), sin línea de interacción. Para el pitch se usa el secuencial porque suma exacto al ΔCD.
- Auditoría: en un duplicado se conserva la primera ocurrencia; impacto = parcial esperado − parcial declarado (negativo = sobrecosto corregido).
