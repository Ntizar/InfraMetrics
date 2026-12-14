# METHODOLOGY.md — Modelo económico y estadístico

## 1. Tipos de precio

| `price_type` | Significado | Notas |
|---|---|---|
| `material_price` | Precio básico de material | No se publica hasta tener básicos fiables con atributos. |
| `labor_price` | Precio básico de mano de obra | Íd. |
| `machinery_price` | Precio básico de maquinaria | Íd. |
| `auxiliary_price` | Precio auxiliar | Íd. |
| `unit_execution_price` | Precio unitario de ejecución material | Del BC3 (sin GG/BI). |
| `project_unit_price` | Precio unitario de proyecto | Es el precio de las partidas del BC3 (**E**). |
| `offer_unit_price` | Precio unitario de oferta | Requiere oferta con precios unitarios (**B**). |
| `contract_unit_price` | Precio unitario contractual | Requiere contrato/formalización con unitarios (**B**). |
| `contract_unit_price_reconstructed` | Reconstruido con coeficiente acreditado (**C**). | `precio_proyecto × (adjudicación_comparable / licitación_comparable)`. |
| `contract_unit_price_estimated` | Estimado por baja global no acreditada (**D**). | Igual fórmula, pero etiqueta de estimación. |
| `certified_unit_price` | Certificado por unidad | Requiere certificación (**A**). |
| `settled_unit_price` | Liquidado por unidad | Requiere liquidación (**A**). |
| `estimated_unit_price` | Estimado por el usuario/auditor | Solo en informes del auditor. |

**Regla de oro:** los tipos no se mezclan en una misma estadística ni comparten categoría de evidencia.

## 2. Categorías de evidencia

| Cat. | Definición | Estado actual (2026-12-14) |
|---|---|---|
| **A** | Precio certificado o liquidado por unidad verificable | Sin corpus aún: pendiente de extraer certificaciones/liquidaciones. |
| **B** | Precio contractual u ofertado explícitamente | Sin corpus aún: pendiente de ofertas unitarias / formalizaciones. |
| **C** | Reconstruido con coeficiente uniforme acreditado | Reservado para cuando conste baja uniforme y alcance 100 % comparable con evidencia documental. |
| **D** | Estimado por baja global no acreditada | Se publica etiquetado `estimated`. |
| **E** | Precio original de proyecto o referencia presupuestaria | Base actual del observatorio. |

Nunca se presenta una D como observado. La API devuelve `evidence_category` y `price_type` en cada
fila, y `meta.aviso` advierte de la naturaleza del dato.

## 3. Cálculo de la baja y reconstrucción

```
coeficiente_adjudicacion = importe_adjudicacion_comparable / importe_licitacion_comparable
precio_unitario_reconstruido = precio_unitario_original * coeficiente_adjudicacion
```

Implementación actual (`workers/reconstruction.py`, método `baja_global_uniforme_v1`):
- Solo si el contrato tiene `budget_amount > 0` y `award_amount > 0`, con `0.5 ≤ coef ≤ 1.0`.
- Se aplica a las observaciones **E** del contrato de sus partidas y se inserta una observación **D**
  con `method='baja_global_uniforme_v1'`.
- No se aplica cuando el contrato no tiene adjudicación, cuando el coeficiente es anómalo, ni a
  contratos con lotes adjudicados parcialmente (en cuanto se detecten, se excluyen).

Limitación declarada: el coeficiente compara presupuesto base de licitación y adjudicación del
contrato; si existen lotes, modificados u ofertas no homogéneas, la reconstrucción sigue siendo una
**estimación (D)**. Para subir a C hace falta evidencia de baja uniforme (pliego/cláusula o cálculo
por lotes homogéneos).

## 4. Normalización (taxonomía v1)

`taxonomy/families.json` define familias (`id`, `name`, `sector`, `keywords`) y unidades canónicas
con variantes. `taxonomy/normalizer.py`:

1. Normaliza la unidad (`m³`→`m3`, `Ud`→`ud`, `ml`→`m`…).
2. Busca palabras clave de familia (orden por prioridad; evita duplicidades).
3. Extrae atributos técnicos por reglas: resistencia `HA-30`→`resistencia=30`; `bombeado`;
   tuberías `DN300`, `PN16`, material (`fundición`, `PEAD`, `PVC`…), `SDR`; mezclas `AC 22 SURF`,
   espesor `e=8 cm`; etc.
4. Construye el **código canónico** e **ID permanente** `IM-` + 10 hex de SHA-256.
5. Guarda `confidence` (0–1): cuánto del nombre y la unidad casan con una familia conocida.

Lo que no casa con ninguna familia va a `otros_conceptos` (id `IM-…`), con confianza ~0.35. **No debe
usarse como referencia de mercado.**

No se convierte entre unidades. Si una partida aparece en unidad no estándar, se conserva la unidad
original.

## 5. Estadística

`workers/statistics.py` calcula por (item, ámbito, territorio, categoría, tipo de precio, año):

- n observaciones, n contratos independientes (proyectos), n organismos y n empresas (cuando aplique).
- mínimo, p10, p25, mediana, p75, p90, máximo, media, desviación estándar, rango intercuartílico.
- media ponderada por cantidad (cuando hay cantidades).
- desglose por evidencia.

Reglas de publicación: `min_obs_publish = 3` y `min_contracts_publish = 2` (config
`config/inframetrics.json`). Si no se alcanza, las consultas devuelven la fila con advertencia
`muestra insuficiente` y no se usa para conclusiones.

Sesgos tratados y limitaciones:
- Observaciones no independientes: el n de proyectos se muestra aparte; en series territoriales se
  advierte si hay un solo contrato dominante.
- Revisiones/versiones del mismo presupuesto: dedupe por documento y hash; no se suman dos
  observaciones del mismo documento.
- Anomalías: no se eliminan automáticamente; se señalan picos por cuantiles (próximo paso).
- Inflación: precios **nominales** con `economic_date`. Actualización a fecha de referencia con
  índices oficiales específicos de construcción: pendiente (no IPC general).

## 6. Indicadores agregados

Definidos conceptualmente (`benchmarks`): €/km carretera y ferrocarril, €/m² puente, €/m túnel,
€/m tubería, €/hab-eq EDAR, €/(m³/día), €/m² edificio, €/MW, €/punto de recarga, €/m² urbanización,
€/luminaria. Requieren denominadores extraídos de memoria/anexos con evidencia. Hoy
`/api/v1/benchmarks` informa de que no hay indicadores publicados (no se inventan).

## 7. Auditor de presupuestos

1. Parser BC3 → partidas con código, descripción, unidad, cantidad, precio.
2. Normalización (misma taxonomía).
3. Para cada partida: estadística nacional **de la misma categoría predeterminada E** (y se marca si
   hay D); mediana, p25, p75, n, n contratos, confianza (alta ≥5 obs y ≥3 proyectos; media ≥3/≥2;
   baja si menos).
4. Diferencia % = (precio − mediana)/mediana; impacto = (precio − mediana) × cantidad.
5. Pareto por |impacto| con peso acumulado.
6. Partidas sin comparables se listan como «sin referencia». No se recomienda precio de oferta.
7. El presupuesto no se guarda ni alimenta la base.
