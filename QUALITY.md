# QUALITY.md — Calidad, controles y métricas reales

## 1. Qué se comprueba

| Comprobación | Dónde | Qué detecta |
|---|---|---|
| Coherencia de suma del presupuesto BC3 | `workers/extraction.py` (`cuadra`) | Suma de partidas vs total del capítulo/raíz del BC3 (tolerancia por redondeo). |
| `cantidad × precio = importe` | extracción / auditoría | Descuadres de mediciones; se marca, no se corrige. |
| Unidad válida | `taxonomy/normalizer.py` | Unidades no reconocidas → `normalize_unit` devuelve la original con aviso; nunca convierte. |
| Evidencia | `workers/extraction.py` | Cada `raw_item` guarda fragmento (~C/`record_ref`), posición, extractor, versión, fecha, confianza. |
| Fuente | `documents`, `sources` | Cada observación enlaza documento → contrato → expediente → URL oficial. |
| Duplicados | `INSERT … ON CONFLICT` (`raw_items` dedupe_hash; `price_observations` clave única; `documents` (contract_id,url); blobs por sha256) | Reprocesos idempotentes. |
| Integridad de hashes | `documents.sha256`, blobs deduplicados | Un mismo fichero no se duplica; cambio de contenido en misma URL queda rastreado en `document_versions`. |
| Errores por fuente | `ingestion_errors`, `documents.error`, `sources.recent_errors` | Ficha/WAF/500/red. |
| Importes anómalos | estadística/auditor | Valores aislados visibles en p25/p75/mediana; no se borran automáticamente. |
| Datos sintéticos | `tests/fixtures` y BD temporal (`INFRAMETRICS_DB` en tmp) | El fixture de tests (`TEST01##`) nunca entra en la BD de producto. |
| Bloqueo de BD | `init_db` fast-path + WAL | Evita fallos con lotes concurrentes. |

Pendiente (siguiente iteración): comprobaciones formales de `cantidad×precio`, suma de capítulos = PEM
en SQL (`quality_checks`) y sistema de cuarentena (`validation_status`).

## 2. Métricas reales (snapshot 2026-12-14 ~16:45 UTC, 43 fichas leídas y 135 docs verificados)

| Métrica | Valor |
|---|---|
| Observaciones totales | 76.717 |
| — Categoría E (precio de proyecto, BC3) | 68.075 en 88 expedientes, 19.996 conceptos |
| — Categoría D (estimación por baja global) | 8.642 en 37 expedientes |
| — Categorías A/B/C | 0 (corpus no disponible aún) |
| Partidas extraídas `raw_items` | 66.518 (extracción se hace por lotes; la normalización procesa 20.000/ejecución)
| Filas de estadística (`price_statistics`) | 66.193 · filas de evidencia 76.717 |
| Documentos verificados `ok` | 135 · fichas de detalle leídas 43 |
| Pruebas unitarias | 14 OK (`python -m unittest discover -s tests`) |

Distribución por familia (observaciones, todas E+D):

| Familia | Obs. |
|---|---|
| varios (sin clasificar, 27 % — **no usar como referencia**) | 20.996 |
| tuberias | 13.404 |
| aceros | 5.436 |
| instalaciones_electricas | 4.981 |
| hormigones | 4.889 |
| jardineria | 3.140 |
| drenaje | 3.108 |
| demoliciones | 2.471 |
| albanileria | 1.965 |
| valvulas | 1.955 |
| cimentaciones | 1.791 |
| terraplenes_rellenos | 1.596 |

### Lectura honesta
- El grueso del corpus actual son precios **de proyecto (E)** de BC3 de 2026. No hay aún precios
  contractuales (B) ni certificados (A). D es estimación.
- `varios` (27 %) es la cola de partidas sin familia. Cada descripción no clasificada es ahora su
  propio concepto de confianza 0,3 (antes se mezclaban 6.855 partidas distintas en un solo item).
- La mayoría de conceptos no clasificados tienen 1–3 observaciones; las estadísticas con n<3 o
  proyectos<2 se marcan como muestra insuficiente.

## 3. Precisión de extracción y normalización

No hay aún conjunto de referencia validado manualmente; por tanto **no se publican métricas de
precisión**. Lo que sí se ha validado a mano:
- Fees: BC3 de alumbrado (Presto 8.71) y ZIP «Madrid2026» (Presto 16.01) → capítulos y hojas
  correctos tras añadir capítulos estructurales y resolución de sufijos.
- Auditor con BC3 real: 3 partidas → 2 comparables, 1 sin referencia (tubería DN300 con sólo 4 obs
  en E), salida coherente con la estadística almacenada.

Próximo paso: crear `tests/fixtures/golden/` con 20–30 partidas etiquetadas a mano (extraídas de los
BC3 ya procesados) y medir precisión de unidad, familia y atributos.

## 4. Registro de calidad

Tabla `quality_checks` (`check_name`, `scope`, `n`, `passed`, `failed`, `details`, `run_at`).
La API `/api/v1/quality` devuelve las últimas comprobaciones y la distribución por evidencia.
