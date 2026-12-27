# InfraMetrics

**Observatorio nacional de precios reales de ingeniería y construcción** (nombre interno en la
especificación original: *PrecioObra*).

Base de datos histórica, geográfica y auditable de precios unitarios de obra pública en España,
construida a partir de datos públicos: licitaciones de la Plataforma de Contratación del Sector
Público (PLACSP), presupuestos BC3 (FIEBDC-3), adjudicaciones y documentos de proyecto.

Responde, con trazabilidad hasta el documento original, a:

> ¿Cuánto cuesta realmente construir cualquier infraestructura en España, en cada territorio, en
> cada momento y bajo qué condiciones contractuales?

## MCP de contratación española

[Instalación en NaN y conexión de Hermes](docs/MCP.md) · 27 herramientas · stdio y Streamable HTTP local.
Consulta la cobertura con `get_sync_status` antes de buscar convocatorias o adjudicaciones.

## Presupuestos y radar de Madrid · 18 de diciembre de 2026

[Guía de la VM, cron, Qwen4 y método](docs/RADAR.md) · [Presupuestar con la API local](http://127.0.0.1:8788/visor/#/presupuesto)

El visor incluye 225 partidas con unidad de tres obras madrileñas en una selección independiente.
Admite mediciones, precios propios, escenarios por expediente, GG, BI, IVA y CSV con fuentes.

## Estado anterior (2026-12-14)

| Bloque | Estado |
|---|---|
| Descubrimiento PLACSP (ATOM + ZIP mensual) | ✅ 8.737 expedientes de obra en BD, 88.917 documentos referenciados |
| Descarga de BC3 y extracción FIEBDC-3 + CSV/XLSX | ✅ en marcha por lotes (ver `PROGRESS.md` para el último recuento) |
| Normalización determinista v1 | ✅ familias, atributos técnicos, código canónico, ID `IM-…` |
| Reconstrucción contractual (baja global) | ✅ marcada como **D** (estimación) hasta tener oferta/certificación |
| Estadística (nacional/CCAA/provincia/año) | ✅ medianas, cuantiles, n obs, n proyectos |
| API REST (OpenAPI) | ✅ `http://127.0.0.1:8788/api/v1/…`, docs en `/api/docs` |
| Servidor MCP (stdio, 19 herramientas) | ✅ probado extremo a extremo |
| Web (Aurora v11, 8 páginas) | ✅ servida por la propia API en `/` |
| Auditor de presupuestos (BC3/JSON) | ✅ `/api/v1/budgets/analyze` y página `auditor.html` |
| Pruebas | ✅ `python -m unittest discover -s tests` (9 pruebas) |
| Automatización (cron) | ⏳ pendiente de instalar (scripts listos: `scripts/bulk_bc3.sh`, `scripts/run_pipeline.py`) |
| Web pública / despliegue externo | ⏳ no autorizado aún; corre en `127.0.0.1:8788` de la VM |

## Arquitectura

```
PLACSP ATOM / ZIP ──► connectors/placsp.py ──► workers/discovery.py ──► SQLite (FTS5)
PLACSP ficha HTML ──► connectors/placsp_detalle.py ──┘
documentos ──► workers/download.py (SHA-256, dedup) ──► workers/extraction.py (parsers/bc3.py)
             ──► workers/normalization.py (taxonomy/) ──► workers/reconstruction.py
             ──► workers/statistics.py ──► core/queries.py ──► apps/api (FastAPI) · apps/mcp · apps/web
```

- **Almacén**: SQLite en `~/data/inframetrics/inframetrics.db` (WAL). Esquema en
  `database/schemas/001_init.sql`, preparado para migrar a PostgreSQL/PostGIS.
- **Blobs**: `~/data/inframetrics/blobs/` deduplicados por SHA-256; se borran tras extraer para
  ahorrar disco (el documento sigue referenciado por URL + hash).
- **Vocabulario**: ver `DATA_DICTIONARY.md`; método y evidencias, `METHODOLOGY.md`.

## Instalación rápida

```bash
# venv ya creado en la VM:
PY=~/.local/share/infra-venv/bin/python

# 1) base de datos + ingesta de obra desde el feed vigente
$PY scripts/ingest_placsp.py <ruta.atom|ruta.zip> --only-construction

# 2) pipeline (descarga BC3, extrae, normaliza, reconstruye, estadística)
$PY scripts/run_pipeline.py --download-limit 12 --doc-types presupuesto_bc3 --purge

# 3) API + web
bash scripts/serve.sh          # http://127.0.0.1:8788

# 4) MCP (stdio)
INFRAMETRICS_DB=~/data/inframetrics/inframetrics.db $PY apps/mcp/server.py

# 5) pruebas
$PY -m unittest discover -s tests -v
```

Variables: `INFRAMETRICS_DB`, `INFRAMETRICS_DATA_DIR`, `INFRAMETRICS_API_PORT`,
`INFRAMETRICS_RATE_LIMIT`, `INFRAMETRICS_ADMIN_TOKEN`. Secretos solo en `.env` (ver `.env.example`).

## API y MCP

- OpenAPI: `/api/docs` · JSON: `/api/v1/health`, `/api/v1/items`, `/api/v1/items/{id}`,
  `/api/v1/prices`, `/api/v1/prices/statistics`, `/api/v1/prices/history`,
  `/api/v1/prices/geography`, `/api/v1/projects`, `/api/v1/contracts/{id}`, `/api/v1/companies`,
  `/api/v1/authorities`, `/api/v1/sources`, `/api/v1/coverage`, `/api/v1/quality`,
  `/api/v1/evidence/{id}`, `POST /api/v1/budgets/analyze`.
- MCP · [guía](docs/MCP.md) y catálogo mediante `tools/list`. Las 27 herramientas incluyen
  `get_sync_status`, `search_tenders`, `search_awards`, `search_companies`, `search_authorities`,
  `get_market_summary`, `get_price_observations`, `estimate_budget`,
  `search_items`, `get_item`, `get_price_statistics`, `get_price_history`, `compare_regions`,
  `compare_projects`, `get_company_profile`, `get_authority_profile`, `get_contract_details`,
  `get_price_evidence`, `search_projects`, `get_material_prices`, `get_labor_prices`,
  `get_machinery_prices`, `get_infrastructure_cost_benchmarks`, `get_data_coverage`,
  `get_data_quality`, `list_sources`, `analyze_budget`.
- Ejemplo de configuración MCP para Hermes en `docs/OPERACION.md`.

## Documentación

- `PROGRESS.md` — estado vivo, decisiones, cómo continuar desde otra sesión.
- `ARCHITECTURE.md` — módulos, flujo de datos, esquema, decisiones técnicas.
- `SOURCES.md` — fuentes, licencias, condiciones de reutilización y limitaciones.
- `METHODOLOGY.md` — modelo de precios, categorías de evidencia, estadística, sesgos.
- `DATA_DICTIONARY.md` — tablas, campos y códigos.
- `QUALITY.md` — comprobaciones y métricas reales.
- `SECURITY.md`, `LICENSES.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/OPERACION.md`.
- `docs/LIMITACIONES.md` — criterios de aceptación con su estado real y bloqueos.
- `docs/COSTES.md` — coste (0 € de IA) y recursos medidos.
- `AGENTS.md` — instrucciones permanentes para futuros agentes.

## Datos a GitHub, temporales en la VM

**En vivo: <https://ntizar.github.io/InfraMetrics/>** (rama `gh-pages`, regenerada por `inframetrics-export.sh`).

El repo es la fuente de verdad de **qué hay**; la BD y los blobs (`~/data/inframetrics/`) son
temporales: se reconstruyen del corpus y de los backups, y lo que sobrevive es el repo.

| Fichero | Qué es |
|---|---|
| `public/visor.json` | dataset compacto del visor: catálogos (items con descripción, provincias, años, categorías, contratos con url, documentos con url) + una fila por observación (con índice de documento original) + 300 evidencias (≈12,9 MB) |
| `public/composiciones.json`, `public/personal.json` | composición típica (~D) por concepto (6,4 MB) y precio de la hora de personal por categoría/gremio (75 KB); el visor los pide solo al abrir la ficha o `#/personal` |
| `public/index.html`, `visor.css`, `visor.js` | visor estático sin dependencias: buscador de conceptos, ficha con distribución/boxplot/histograma/evolución, comparador, constructor de estadísticas por dimensión y métrica, expedientes y metodología — todo calculado en el navegador |
| `scripts/export_visor.py` | genera `public/visor.json` y `public/composiciones.json` (composición ~D por concepto, la pide el visor al abrir una ficha) |
| `scripts/export_publico.py` | regenera `public/visor.json` + `public/README.md` (lo llama el cron) |
| `datos/*.csv` (snapshot 23/12/2026) | dataset completo: 1.143.529 filas en 12 tablas + `mano_de_obra.csv` (13.259 líneas laborales con categoría, gremio y €/h). También en SQLite: [inframetrics.db.gz](https://github.com/Ntizar/InfraMetrics/releases/download/datos/inframetrics.db.gz) (10 tablas, 791.344 filas, incluidas 216.974 observaciones; ~40 MB comprimido) | (los CSV >45 MB se parten en `_p01`, `_p02`…) (expedientes, documentos, partidas, conceptos, observaciones, evidencias, estadística, adjudicaciones, proyectos, mediciones, calidad). `observaciones.csv` incluye `contract_url`, `document_url` y `document_title` |
| `scripts/export_csv.py` | regenera los CSV desde la BD (parte en `_pNN` los que pasan de 45 MB) |
| `scripts/bc3_conceptos.py` | re-baja los BC3 con descomposición (~D) y guarda todos sus conceptos en `doc_concepts` (materiales, mano de obra, maquinaria) |
| `scripts/build_compositions.py` | calcula `item_compositions`: composición típica (forma modal de la ~D) por concepto |
| `scripts/build_personal.py` | calcula el precio de la hora de personal: `public/personal.json` y `datos/mano_de_obra.csv` (escalafón de categorías desde aprendiz/peón hasta ingeniero, con gremio y título original del BC3) |
| `scripts/export_sqlite.py` | empaqueta el dataset en una SQLite: `datos/inframetrics.db.gz` (10 tablas, 791.344 filas; ~40 MB en el snapshot del 23/12/2026); se comprueba contra el manifiesto y se sube al release `datos` de GitHub (no se commitea) |

`~/.hermes/scripts/inframetrics-export.sh` (domingo 06:00) re-exporta, hace commit + push y
publica una versión nueva de la página de Conduit (`inframetrics-precios-reales-de-obra-7e4b6e`).

## Limitaciones conocidas

- Normalización **determinista v1**: sin capa semántica ni validación humana todavía; parte de las
  partidas cae en «varios» (confianza baja). No usar esas como referencia de mercado.
- Corpus inicial centrado en 2026 (ZIP mensual + feed vigente). El backfill 2018–2025 se hace por
  lotes con `scripts/ingest_placsp.py` sobre los ZIP históricos.
- La baja económica se calcula como adjudicación/licitación solo con alcance comparable y se
  etiqueta **D** (estimación) hasta disponer de oferta con precios unitarios o certificación.
- Sin extracción aún de certificaciones, modificados y liquidaciones (poblarán A/B).
- Indicadores €/km, €/m², €/hab-eq: requieren denominadores de proyecto; no se publican sin
  evidencia (`/api/v1/benchmarks` devuelve el estado real).
- Un único nodo (VM de 2 vCPU, 3,9 GB RAM, sin sudo). El procesamiento es incremental por lotes.

## Contribuir / continuar

Lee `AGENTS.md` y `PROGRESS.md`. Regla de oro: **sin prueba no se declara hecho**; no se inventan
fuentes, precios, documentos ni métricas.

---

Hecho con ❤️ por David Antizar
