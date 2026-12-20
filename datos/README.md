# Datos exportados — InfraMetrics

Snapshot del 2026-12-20 06:02 UTC. Regenerable con `scripts/export_csv.py` (fuente: la BD; el repo es la copia que sobrevive).

| Fichero | Filas | Qué es |
|---|---|---|
| `expedientes.csv` | 13,141 | Expedientes de licitación (PLACSP). `province_code` 01-52, `ccaa_code` 01-19. El JSON fuente de cada ficha va en `contratos_raw.csv` (una fila por expediente). |
| `documentos.csv` | 135,575 | Documentos descargados por expediente. `path` es relativa a `blobs/`. |
| `partidas_crudas.csv` | 128,829 | Partidas extraídas de BC3 (una fila por línea de presupuesto). |
| `conceptos.csv` | 42,945 | Catálogo de conceptos canónicos normalizados. |
| `observaciones.csv` | 193,636 | Observación de precio: una partida de un documento. `evidence_category` E (certificado/oferta) o D (estimación por baja global). |
| `evidencias.csv` | 128,829 | Fragmento del documento que acredita cada observación. `document_id` + `page_no` = trazabilidad. |
| `estadisticas.csv` | 170,343 | Estadística agregada concepto × ámbito × evidencia × año (n, mediana, cuartiles, media, IQR, ponderado). |
| `adjudicaciones.csv` | 9,208 | Adjudicaciones de los expedientes (ganador, importe, fecha). |
| `proyectos.csv` | 13,141 | Proyectos asociados a expedientes. |
| `mediciones.csv` | 88,101 | Mediciones (capítulo/línea) de los documentos de medición. |
| `calidad_checks.csv` | 491 | Checks de calidad ejecutados por el pipeline. |
| `contratos_raw.csv` | 13,141 | JSON fuente de cada ficha (separado de `expedientes.csv`). |

Partido por tamaño (>45 MB): `contratos_raw` → `contratos_raw_p01.csv`, `contratos_raw_p02.csv`; `documentos` → `documentos_p01.csv`, `documentos_p02.csv`; `observaciones` → `observaciones_p01.csv`, `observaciones_p02.csv`, `observaciones_p03.csv`; `partidas_crudas` → `partidas_crudas_p01.csv`, `partidas_crudas_p02.csv`, `partidas_crudas_p03.csv`. Cada parte lleva la misma cabecera; se leen con pandas (`pd.concat`) o concatenando.

Además: `mano_de_obra.csv` — líneas de mano de obra de los BC3 (documento, contrato, provincia, año, título original, categoría, gremio, unidad, precio €/h y URL del documento); lo genera `scripts/build_personal.py`. Y la misma información en SQLite comprimido (10 tablas, 525.000 filas): https://github.com/Ntizar/InfraMetrics/releases/download/datos/inframetrics.db.gz (descomprimir con `gunzip`; lo genera `scripts/export_sqlite.py`).

Claves: `contract_id` une expedientes con observaciones, documentos y partidas; `observation_id` une observaciones con evidencias; `item_id` une conceptos con estadística.
