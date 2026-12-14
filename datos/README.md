# Datos exportados — InfraMetrics

Snapshot del 2026-12-14 22:50 UTC. Regenerable con `scripts/export_csv.py` (fuente: la BD; el repo es la copia que sobrevive).

| Fichero | Filas | Qué es |
|---|---|---|
| `expedientes.csv` | 8,737 | Expedientes de licitación (PLACSP). `province_code` 01-52, `ccaa_code` 01-19. El JSON fuente de cada ficha va en `contratos_raw.csv` (una fila por expediente). |
| `documentos.csv` | 88,917 | Documentos descargados por expediente. `path` es relativa a `blobs/`. |
| `partidas_crudas.csv` | 103,879 | Partidas extraídas de BC3 (una fila por línea de presupuesto). |
| `conceptos.csv` | 37,825 | Catálogo de conceptos canónicos normalizados. |
| `observaciones.csv` | 147,431 | Observación de precio: una partida de un documento. `evidence_category` E (certificado/oferta) o D (estimación por baja global). |
| `evidencias.csv` | 103,879 | Fragmento del documento que acredita cada observación. `document_id` + `page_no` = trazabilidad. |
| `estadisticas.csv` | 143,263 | Estadística agregada concepto × ámbito × evidencia × año (n, mediana, cuartiles, media, IQR, ponderado). |
| `adjudicaciones.csv` | 5,376 | Adjudicaciones de los expedientes (ganador, importe, fecha). |
| `proyectos.csv` | 8,737 | Proyectos asociados a expedientes. |
| `mediciones.csv` | 60,836 | Mediciones (capítulo/línea) de los documentos de medición. |
| `calidad_checks.csv` | 275 | Checks de calidad ejecutados por el pipeline. |
| `contratos_raw.csv` | 8,737 | JSON fuente de cada ficha (separado de `expedientes.csv`). |

Partido por tamaño (>45 MB): `observaciones` → `observaciones_p01.csv`, `observaciones_p02.csv`; `partidas_crudas` → `partidas_crudas_p01.csv`, `partidas_crudas_p02.csv`. Cada parte lleva la misma cabecera; se leen con pandas (`pd.concat`) o concatenando.

Claves: `contract_id` une expedientes con observaciones, documentos y partidas; `observation_id` une observaciones con evidencias; `item_id` une conceptos con estadística.
