# ARCHITECTURE.md

## Vista general

InfraMetrics es un pipeline de datos con tres superficies de lectura (API REST, MCP, web) sobre una
única base SQLite. Todo el conocimiento procede de fuentes públicas y cada dato económico enlaza con
su documento de origen.

```
                 ┌─────────────── connectors ───────────────┐
 PLACSP ATOM/ZIP │ placsp.py          placsp_detalle.py      │
                 └────────┬────────────────────┬────────────┘
                          ▼                    ▼
                   workers/discovery.py   (upsert documents)
                          │
                          ▼
            documents ──► workers/download.py (SHA-256, dedup, formato real)
                          │
                          ▼
                   workers/extraction.py ──► parsers/bc3.py (FIEBDC-3)
                          │  raw_items (+ evidencia, fecha económica, confianza)
                          ▼
                   workers/normalization.py ──► taxonomy/{families.json, normalizer.py}
                          │  normalized_items, items, price_observations (E)
                          ▼
                   workers/reconstruction.py (baja global) ──► price_observations (D)
                          │
                          ▼
                   workers/statistics.py ──► price_statistics
                          │
             ┌────────────┼──────────────┐
             ▼            ▼              ▼
      core/queries.py  apps/api      apps/mcp
                           │
                        apps/web (Aurora v11, servida estática por FastAPI)
```

## Módulos

| Ruta | Responsabilidad |
|---|---|
| `core/config.py` | Rutas, `config/inframetrics.json`, límites, UA. |
| `core/db.py` | Conexión SQLite (WAL, FK, busy_timeout), `init_db()` idempotente con fast-path. |
| `core/http.py` | Sesión HTTP, descarga en streaming a disco con límite de tamaño. |
| `core/util.py` | Fechas (ISO, DDMMYYYY, DDMMAA), números ES, hashes, normalización de texto. |
| `core/queries.py` | Todas las consultas JSON (búsqueda, ficha, estadística, histórico, geografía, cobertura, calidad, auditor). |
| `connectors/placsp.py` | Parser de la sindicación ATOM (contratos, lotes, adjudicaciones, documentos). |
| `connectors/placsp_detalle.py` | Scraper de la ficha de detalle → documentos reales (`GetDocumentByIdServlet`). |
| `parsers/bc3.py` | Parser FIEBDC-3: ~V ~K ~C ~D ~T ~M ~N ~A; capítulos `#` y estructurales; árbol; mediciones; descomposición. |
| `taxonomy/geography.py` | Provincias INE, CCAA, NUTS-3, CP → provincia. |
| `taxonomy/families.json` | Unidades canónicas, variantes y familias (sector, keywords). |
| `taxonomy/normalizer.py` | Reglas deterministas → familia, subfamilia, atributos, código canónico e ID `IM-`. |
| `workers/discovery.py` | Ingesta de contratos y `only_construction`. |
| `workers/download.py` | Descarga, detección por magic bytes, SHA-256, deduplicación, delay cortés. |
| `workers/extraction.py` | Extracción BC3 (directo o dentro de ZIP/RAR), evidencia, purga de blobs. |
| `workers/normalization.py` | `raw_items` → `normalized_items`/`items`/`price_observations` (E). |
| `workers/reconstruction.py` | Precio contractual reconstruido por baja global (D). |
| `workers/statistics.py` | Estadísticas por item+ámbito+territorio+categoría+año. |
| `apps/api/main.py` | FastAPI 0.1.0: v1, límites de tasa, CORS básico, estáticos, auditor. |
| `apps/mcp/server.py` | Servidor MCP JSON-RPC 2.0 stdio con 19 herramientas. |
| `apps/web/` | 8 páginas HTML + `app.js` + `estilo.css` + Aurora v11 en `vendor/`. |
| `scripts/` | Ingesta, pipeline, servidor y lotes en background. |

## Esquema de datos (resumen; ver `DATA_DICTIONARY.md`)

Tablas principales: `sources`, `source_runs`, `ingestion_errors`, `contracting_authorities`,
`companies`, `contracts`, `lots`, `bids`, `awards`, `documents`, `document_versions`,
`extraction_runs`, `raw_items`, `normalized_items`, `items`, `item_attributes`, `item_aliases`,
`price_observations`, `price_evidence`, `price_statistics`, `geographic_entities`,
`geographic_assignments`, `quality_checks`, `audit_events`, `job_queue`, `budget_analyses`, `meta`.

- Importes como REAL (2 decimales EUR) en almacén; decisiones económicas con `Decimal` en código.
- `price_observations` guarda `price_type`, `evidence_category`, `method`, `confidence`,
  `economic_date`, `quantity`, `unit`, `document_id` y `evidence_id`.
- `raw_items` guarda el texto original, código, unidad, precio, cantidad, fecha, posición en el
  documento, hash de dedupe, extractor y versión.

## Decisiones técnicas y razones

- **SQLite sobre PostgreSQL**: la VM no tiene PostgreSQL ni Docker ni sudo; SQLite+FTS5 cubre
  búsqueda y concurrencia lectura/escritura con WAL. El esquema evita sintaxis específica para
  facilitar la migración a PostgreSQL/PostGIS.
- **Streaming**: ATOM de 6,8 MB y ZIP de 186 MB se procesan con `iterparse`/`iter_feed_file`.
- **Reintentos y cortesía**: descargas secuenciales con pausa; errores registrados en
  `ingestion_errors` y en `documents.error`, sin borrar el último dato válido.
- **Purga de blobs**: tras extracción se conserva hash y metadatos; el binario se elimina si no lo
  comparte otro documento. Permite crecer sin llenar disco.
- **API tolerante a bloqueo**: `init_db()` retorna sin DDL si la BD ya está inicializada; los GET
  leen con snapshot WAL mientras los lotes escriben.
- **Auditor sin persistencia**: `analyze_budget(..., persist=False)`; nada de presupuestos de cliente
  entra en la BD ni en la base pública.

## Despliegue

- Hoy: VM NaN, `127.0.0.1:8788` (uvicorn) + lotes en background por scripts bash reanudables.
- Producción externa: pendiente de autorización. Ver `docs/OPERACION.md` para el procedimiento.
