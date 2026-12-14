# CHANGELOG.md

## 2026-12-14 — Sesión 1 (continuación): formatos tabulares, cron y taxonomía

### Añadido
- `parsers/tabular.py`: extracción determinista de partidas desde CSV y XLSX (detección de cabecera
  por alias, números ES/EN, capítulos, totales ignorados) + `workers/extraction.py` la integra
  (extractor `tabular`, confianza 0,8, evidencia «TABLA fila N»). Los XLSX dentro de ZIP también.
- `workers/download.py`: distingue XLSX/DOCX/ZIP por estructura interna (antes todo PK era `zip`).
- `scripts/renormalize_all.py`: reconstruye normalización → D → estadística desde `raw_items`.
- Familias `seguridad_salud`, `medio_ambiente`, `mano_de_obra`; los «varios» ya no se agrupan en un
  cajón único (una entrada por descripción, confianza 0,3).
- Crons Hermes `inframetrics-feed`, `inframetrics-lote`, `inframetrics-backup` (scripts en
  `~/.hermes/scripts/`; copia diaria comprimida en `~/backups/inframetrics/`).
- Tests: CSV/XLSX tabular, varios sin agrupar, capítulos estructurales → 14 OK.

### Corregido
- `purgar_blobs_extraidos` y `--purge` liberan disco tras extraer.
- Log de lotes: `du -sm` (antes imprimía una línea por subdirectorio).

## 2026-12-14 — Sesión 1: construcción desde cero

### Añadido
- Esquema SQLite completo (`database/schemas/001_init.sql`), `core/` (config, db, http, util, queries).
- Conectores PLACSP: sindicación ATOM/ZIP (`connectors/placsp.py`) y ficha de detalle
  (`connectors/placsp_detalle.py`).
- Parser BC3 FIEBDC-3 propio (`parsers/bc3.py`): ~V/~K/~C/~D/~T/~M/~N/~A, conceptos, capítulos (`#`
  y estructurales), descomposición, jerarquía, mediciones, fechas DDMMAA/DDMMYYYY.
- Taxonomía v1: `taxonomy/families.json` (familias + unidades canónicas) y `normalizer.py`
  (atributos HA-30, DN300/PN16, AC22/e=8 cm, bombeado, ID permanente `IM-…`).
- Workers: discovery, download (SHA-256, dedup, delay configurable), extraction (BC3 en ZIP/RAR,
  evidencia, purga de blobs), normalization, reconstruction (baja global → D), statistics.
- `core/queries.py`: búsqueda, ficha, estadísticas, histórico, geografía, cobertura, calidad,
  detalle de contrato, auditor de presupuestos.
- API REST FastAPI 0.1.0 con OpenAPI, rate limit, CORS, estáticos y `/api/v1/budgets/analyze`
  (multipart BC3 o JSON, sin persistencia).
- Servidor MCP JSON-RPC stdio con 19 herramientas (`apps/mcp/server.py`).
- Web Aurora v11: index, buscar, concepto, proyectos, proyecto, auditor, calidad, metodología, api.
- Scripts: `ingest_placsp.py --only-construction`, `run_pipeline.py` (detalle/descarga/extracción/
  normalización/reconstrucción/estadística/purga), `bulk_bc3.sh`, `bulk_detalle.sh`, `serve.sh`.
- Documentación: README, AGENTS, PROGRESS, ARCHITECTURE, SOURCES, METHODOLOGY, DATA_DICTIONARY,
  QUALITY, SECURITY, LICENSES, ROADMAP, docs/OPERACION.md, .env.example, CI.
- Tests: 10 pruebas unittest (normalizer, BC3 con fixture y capítulos estructurales, queries, API, MCP).

### Corregido
- `--only-construction` no filtraba (se aplicaba a `Element` en lugar de al contrato parseado).
- `init_db()` fallaba con `database is locked` al arrancar la API mientras un lote escribía: ahora
  retorna sin DDL si la base ya está inicializada.
- Parser BC3 no reconocía capítulos sin sufijo `#` (formato Presto): añadida detección estructural
  y resolución de referencias `CAP.01` → `CAP.01#`.
- Auditor devolvía 500 al intentar persistir con la BD bloqueada: ahora `persist=False`.

### Datos
- Ingesta: 8.737 expedientes de obra (ZIP 2026-11 + ATOM vigente), 4.026 con adjudicación.
- 82.196 enlaces documentales del ATOM descartados (URL `docAccCmpnt` no descargable de forma fiable).
- Extracción real: 34 BC3 re-descargados → 48.699 `raw_items`; total 58.440 `raw_items`,
  35.525 observaciones (29.741 E + 5.784 D), 1.156 conceptos, 7.401 filas de estadística.
