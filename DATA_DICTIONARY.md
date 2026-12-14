# DATA_DICTIONARY.md

Base SQLite: `~/data/inframetrics/inframetrics.db`. Esquema: `database/schemas/001_init.sql`.
Convención: importes en EUR sin IVA salvo campo con sufijo `_with_vat`; fechas ISO-8601 UTC o
`YYYY-MM-DD` para fechas económicas.

## Tablas

### `meta`
`key` PK, `value`. Contiene `schema_version`.

### `sources`
`id` PK (slug: `placsp`, `placsp_detalle`), `name`, `url`, `access_type`, `territorial_scope`,
`temporal_scope`, `license`, `update_frequency`, `status`, `last_checked_at`, `last_ok_at`,
`n_contracts`, `n_documents`, `limitations`, `recent_errors`, `priority`.

### `source_runs`
`id`, `source_id`, `started_at`, `finished_at`, `status`, `notes`.

### `ingestion_errors`
`id`, `source_id`, `url`, `error`, `created_at`.

### `contracting_authorities`
`id` (p. ej. `b:nif_P0306500J`), `name`, `nif`, `level`, `ccaa_code`, `province_code`, `url`,
`n_contracts`.

### `companies`
`id`, `name`, `nif`, `n_contracts`, `total_awarded`, `first_award_at`, `last_award_at`.
Fichas públicas; no se deduce margen ni coste interno.

### `contracts`
`id` (`placsp:<buyer_nif>:<folder_id>`), `source_id`, `folder_id`, `title`, `description`,
`status`, `contract_type`, `procedure_type`, `cpv_main`, `is_construction` (0/1), `buyer_id`,
`buyer_name`, `budget_amount` (presupuesto base de licitación sin IVA), `estimated_value`,
`award_amount`, `award_coefficient` (award/budget cuando aplica), `published_at`, `award_date`,
`province_code`, `ccaa_code`, `nuts_code`, `url`, `raw_json`, `created_at`, `updated_at`.

### `lots`
`id`, `contract_id`, `lot_number`, `title`, `budget_amount`, `award_amount`.

### `awards`
`id`, `contract_id`, `lot_id`, `lot_number`, `winner_name`, `winner_nif`, `company_id`,
`amount` (sin IVA), `amount_with_vat`, `award_date`, `tenders_received`, `is_abnormal`.

### `documents`
`id`, `contract_id`, `doc_type`, `title`, `url`, `format` (bc3/zip/rar/pdf/html/pres/…),
`status` (`descubierto` / `ok` / `error` / `descartado`), `path`, `sha256`, `size_bytes`,
`http_status`, `content_type`, `publication_date`, `fetched_at`, `extracted_at`, `error`,
`source_key` (`placsp_atom` / `placsp_detalle`), `n_pages`. Índice único `(contract_id, url)`.

`doc_type` principales: `presupuesto_bc3`, `presupuesto_proyecto`, `presupuesto`, `mediciones`,
`cuadro_precios`, `proyecto`, `pliego`, `pliego_clausulas_administrativas`,
`pliego_prescripciones_tecnicas`, `anuncio`, `adjudicacion`, `contrato`, `acta`, `informe`,
`estudio`, `documento_aprobacion`, `solicitud_inicio`, `general`.

### `document_versions`
`id`, `document_id`, `sha256`, `size_bytes`, `fetched_at`, `http_status`. Detecta cambios de
contenido aunque la URL no cambie.

### `extraction_runs`
`id`, `document_id`, `started_at`, `finished_at`, `status`, `parser`, `parser_version`, `rows`,
`error`.

### `raw_items`
`id`, `document_id`, `contract_id`, `position`, `code`, `description`, `unit`, `price`, `quantity`,
`amount`, `chapter_code`, `chapter_title`, `economic_date`, `extractor`, `extractor_version`,
`confidence`, `evidence`, `dedupe_hash`, `extracted_at`.
Índice único `(document_id, dedupe_hash)`.

### `normalized_items`
`id`, `raw_item_id`, `item_id`, `run_id`, `method`, `attributes_json`, `confidence`, `created_at`.

### `items`
`id` (`IM-` + 10 hex), `name` (nombre corto + unidad), `code` (código canónico), `description`,
`family`, `subfamily`, `sector`, `unit`, `attributes_schema` (JSON), `version`, `confidence`,
`created_at`, `n_obs`, `n_contracts`.

### `item_attributes`
`item_id`, `key`, `value` (atributo indexado).

### `item_aliases`
`item_id`, `alias`, `source_code`, `document_id`.

### `price_observations`
`id`, `item_id`, `raw_item_id`, `contract_id`, `document_id`, `evidence_id`, `price`, `currency`,
`unit`, `quantity`, `amount`, `price_type`, `evidence_category` (A–E), `method`, `confidence`,
`economic_date`, `published_at`, `award_date`, `validation_status`, `created_at`.
Índice único `(raw_item_id, evidence_category, price_type, method)` para idempotencia.

### `price_evidence`
`id`, `observation_id`, `document_id`, `page`, `record_ref`, `snippet`, `extractor`,
`extractor_version`, `extracted_at`, `confidence`. Es la cadena de evidencia: fragmento exacto con
su registro (`~C|...`), página o posición.

### `price_statistics`
`id`, `item_id`, `scope` (`nacional`/`ccaa`/`provincia`), `territory_code`, `evidence_category`,
`price_type`, `period_year`, `n_obs`, `n_contracts`, `n_buyers`, `n_companies`, `min_price`,
`p10`, `p25`, `median`, `p75`, `p90`, `max_price`, `mean`, `stddev`, `iqr`, `weighted_mean`,
`computed_at`. Índice único por la clave de agrupación.

### `geographic_entities` / `geographic_assignments`
`code`, `level`, `name`, `parent_code`; `contract_id`, `level`, `code`, `inferred` (0/1),
`source`.

### `quality_checks`
`id`, `check_name`, `scope`, `n`, `passed`, `failed`, `details`, `run_at`.

### `budget_analyses`
`id`, `filename`, `sha256`, `summary_json`, `created_at` (solo si se persiste; la API usa
`persist=False`).

### `job_queue`
`id`, `job_type`, `payload_json`, `status`, `priority`, `attempts`, `scheduled_at`, `started_at`,
`finished_at`, `error`.

### `audit_events`
`id`, `entity`, `entity_id`, `action`, `detail`, `created_at`.

### Vistas FTS5
`items_fts` (name, code, description) sincronizada por `normalization.sync_fts()`.

## Códigos

- **Unidades canónicas**: `m3`, `m2`, `m`, `ud`, `kg`, `t`, `l`, `h`, `ha`, `km`, `ml`, `pa`, `mes`,
  `día`, `gr`, `cm2`, `dm3`, `pto`, `eq_hab`, `kWp`, `kW`, `kWh`, `jornada`, `viaje`… (ver
  `taxonomy/families.json`).
- **Evidencia**: `A` certificado; `B` contractual/ofertado; `C` reconstruido acreditado; `D` estimado;
  `E` proyecto.
- **`price_type`**: ver `METHODOLOGY.md` §1.
- **Presupuesto licitación vs adjudicación**: `budget_amount` = presupuesto base de licitación sin
  IVA; `award_amount` = importe de adjudicación sin IVA; `estimated_value` = valor estimado.
- **Confianza**: 0–1. En normalización mide el encaje nombre+unidad con familia/atributos.
