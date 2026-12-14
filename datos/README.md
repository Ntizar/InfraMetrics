# Datos exportados — InfraMetrics

Snapshot del 2026-12-14 22:11 UTC. Regenerable con `scripts/export_csv.py` (fuente: la BD; el repo es la copia que sobrevive).

| Fichero | Filas | Qué es |
|---|---|---|
| `expedientes.csv` | 8,737 | Expedientes de licitación (PLACSP). `province_code` 01-52, `ccaa_code` 01-19. El JSON fuente de cada ficha va en `contratos_raw.csv` (una fila por expediente). |
| `documentos.csv` | 87,395 | Documentos descargados por expediente. `path` es relativa a `blobs/`. |
| `partidas_crudas.csv` | 94,034 | Partidas extraídas de BC3 (una fila por línea de presupuesto). |
| `conceptos.csv` | 35,965 | Catálogo de conceptos canónicos normalizados. |
| `observaciones.csv` | 128,635 | Observación de precio: una partida de un documento. `evidence_category` E (certificado/oferta) o D (estimación por baja global). |
| `evidencias.csv` | 94,034 | Fragmento del documento que acredita cada observación. `document_id` + `page_no` = trazabilidad. |
| `estadisticas.csv` | 133,405 | Estadística agregada concepto × ámbito × evidencia × año (n, mediana, cuartiles, media, IQR, ponderado). |
| `adjudicaciones.csv` | 5,376 | Adjudicaciones de los expedientes (ganador, importe, fecha). |
| `proyectos.csv` | 8,737 | Proyectos asociados a expedientes. |
| `mediciones.csv` | 49,132 | Mediciones (capítulo/línea) de los documentos de medición. |
| `calidad_checks.csv` | 218 | Checks de calidad ejecutados por el pipeline. |
| `contratos_raw.csv` | 8,737 | JSON fuente de cada ficha (separado de `expedientes.csv`). |

Claves: `contract_id` une expedientes con observaciones, documentos y partidas; `observation_id` une observaciones con evidencias; `item_id` une conceptos con estadística.
