# DATA_DICTIONARY.md

Base SQLite: `~/data/inframetrics/inframetrics.db`. Esquema: `database/schemas/001_init.sql`
(esta es la lista real de columnas en 2026-12-14; si discrepa, manda el esquema).
Convención: importes en EUR sin IVA salvo sufijo `_with_vat`; fechas ISO-8601 UTC o `YYYY-MM-DD`
para fechas económicas.

## Tablas (columnas reales)

### `meta` — `key` PK, `value` (`schema_version`, …)

### `sources`
`id` PK (slug), `name`, `url`, `access_type`, `territory_coverage`, `temporal_coverage`, `license`,
`update_frequency`, `status`, `last_query_at`, `last_ok_at`, `n_contracts`, `n_documents`,
`limitations`, `recent_errors`, `priority`, `created_at`.

### `source_runs`
`id`, `source_id`, `started_at`, `finished_at`, `status`, `entries_seen`, `contracts_new`,
`contracts_updated`, `documents_found`, `bytes_downloaded`, `notes`.

### `ingestion_errors` — `id`, `source_id`, `at`, `url`, `error`

### `contracting_authorities`
`id`, `name`, `nif`, `level`, `city`, `province_code`, `ccaa_code`, `website`, `created_at`, `updated_at`.

### `companies`
`id`, `nif`, `name`, `normalized_name`, `is_ute`, `created_at`, `updated_at`.
`company_aliases` — `company_id`, `alias`, `source`.

### `contracts`
`id` (`placsp:<buyer_nif>:<folder_id>`), `source_id`, `folder_id`, `ted_id`, `title`, `summary`,
`status`, `contract_type`, `procedure_type`, `cpv_codes`, `cpv_main`, `buyer_id`, `buyer_name`,
`buyer_nif`, `budget_amount` (presupuesto base de licitación sin IVA), `budget_total`, `estimated_amount`
(valor estimado), `award_amount` (adjudicación sin IVA), `award_date`, `award_coefficient`
(award/budget si procede), `n_lots`, `bid_deadline`, `published_at`, `updated_at`, `first_seen_at`,
`url`, `execution_place`, `nuts_code`, `province_code`, `ccaa_code`, `is_construction` (0/1),
`quality_score`, `raw_json`.

### `lots` — `id`, `contract_id`, `lot_number`, `title`, `budget_amount`, `award_amount`, `cpv_codes`, `status`

### `awards`
`id`, `contract_id`, `lot_number`, `result_code`, `description`, `award_date`, `amount` (sin IVA),
`amount_with_vat`, `tenders_received`, `lower_amount`, `higher_amount`, `winner_id`, `winner_name`,
`winner_nif`. (UTE: no se atribuye el 100 % a una empresa individual.)

### `bids` — `id`, `contract_id`, `lot_number`, `bidder_name`, `bidder_nif`, `amount`, `rank`, `source`

### `documents`
`id`, `contract_id`, `doc_type`, `title`, `url`, `format` (`bc3`/`zip`/`rar`/`pdf`/`xlsx`/`csv`/
`docx`/`html`/`xml`/`pres`/`pzh`/`otro`), `publication_date`, `fetched_at`, `http_status`,
`content_type`, `size_bytes`, `sha256`, `path`, `status` (`descubierto`/`ok`/`error`/`descartado`),
`error`, `n_pages`, `extracted_at`, `source_key` (`placsp_atom`/`placsp_detalle`).
Índice único `(contract_id, url)`.

`doc_type` principales: `presupuesto_bc3`, `presupuesto`, `mediciones`, `cuadro_precios`, `proyecto`,
`pliego`, `pliego_clausulas_administrativas`, `pliego_prescripciones_tecnicas`, `anuncio`,
`adjudicacion`, `formalizacion`, `acta`, `informe`, `estudio`, `documento_aprobacion`, `general`.

### `document_versions` — `id`, `document_id`, `sha256`, `size_bytes`, `content_type`, `path`, `fetched_at`
### `document_pages` — `id`, `document_id`, `page_no`, `text`, `chars`

### `extraction_runs`
`id`, `document_id`, `started_at`, `finished_at`, `status`, `parser` (`bc3`/`tabular`), `parser_version`,
`rows`, `error`.

### `raw_items`
`id`, `contract_id`, `document_id`, `page_no`, `line_no`, `chapter_code`, `chapter_title`, `code`,
`description`, `unit`, `quantity`, `unit_price`, `total`, `economic_date`, `price_type`, `extractor`
(`bc3`/`tabular`), `extractor_version`, `extracted_at`, `confidence`, `evidence`, `dedupe_hash`.
Índice único `(document_id, dedupe_hash)`.

### `item_decompositions` — `id`, `document_id`, `parent_code`, `child_code`, `factor`, `rendimiento`
### `budget_chapters` — `id`, `document_id`, `contract_id`, `code`, `title`, `amount`, `parent_code`, `level`
### `measurements` — `id`, `document_id`, `contract_id`, `parent_code`, `child_code`, `position`, `total`, `line_type`, `comment`, `units`, `length`, `width`, `height`

### `items`
`id` (`IM-` + 10 hex), `code` (código canónico), `name`, `description`, `family`, `subfamily`,
`sector`, `unit`, `attributes_schema` (JSON), `synonyms`, `exclusions`, `version`, `created_at`,
`confidence`.
Vistas FTS5: `items_fts` (name, code, description, …) sincronizada en `normalization.sync_fts`.

### `normalized_items` — `id`, `raw_item_id`, `item_id`, `unit`, `method`, `confidence`, `attributes_json`, `created_at`
### `normalization_runs` — `id`, `started_at`, `finished_at`, `status`, `raw_items`, `normalized`, `failed`, `notes`
### `item_attributes` — `raw_item_id`, `key`, `value`
### `item_aliases` — `alias_normalized`, `item_id`, `source`, `created_at`

### `price_observations`
`id`, `raw_item_id`, `item_id`, `contract_id`, `document_id`, `price_type`, `evidence_category`
(A–E), `price`, `quantity`, `unit`, `currency`, `economic_date`, `published_at`, `extracted_at`,
`method`, `confidence`, `validation_status`, `province_code`, `ccaa_code`.
Índice único `(raw_item_id, evidence_category, price_type, method)`.

### `price_evidence`
`id`, `observation_id`, `document_id`, `page_no`, `fragment` (fragmento exacto: registro `~C|…` o
`TABLA fila N: código|ud|desc|precio`).

### `price_statistics`
Clave: `item_id`, `scope` (`nacional`/`ccaa`/`provincia`), `territory_code`, `evidence_category`,
`price_type`. Columnas: `n_obs`, `n_contracts`, `n_authorities`, `n_companies`, `min`, `p10`, `p25`,
`median`, `p75`, `p90`, `max`, `mean`, `std`, `iqr`, `weighted_mean`, `updated_at`.

### `geographic_entities` — `code`, `name`, `level`, `parent_code`, `nuts_code`
### `geographic_assignments` — `contract_id`, `code`, `level`, `source`, `confidence`
### `price_indices` — `id`, `name`, `source_id`, `period`, `value`, `unit`, `published_at`

### `quality_checks` — `id`, `run_at`, `check_name`, `target`, `passed`, `severity`, `details`
### `budget_analyses` — `id`, `created_at`, `filename`, `sha256`, `total_items`, `matched_items`, `summary_json`, `items_json`
### `job_queue` — `id`, `kind`, `payload`, `priority`, `status`, `attempts`, `max_attempts`, `created_at`, `started_at`, `finished_at`, `error`
### `audit_events` — `id`, `at`, `actor`, `action`, `target`, `details`
### `dataset_versions` — `id`, `version`, `created_at`, `sha256`, `counts_json`, `notes`
### `projects` / `project_versions` — reservadas (proyecto ↔ contrato ↔ versiones)
### `contract_modifications` / `settlements` — `id`, `contract_id`, `document_id`, `amount`, `description`, `date`

## Códigos

- **Unidades canónicas**: `m3`, `m2`, `m`, `ud`, `kg`, `t`, `l`, `h`, `ha`, `km`, `ml`, `pa`, `mes`,
  `día`, `gr`, `cm2`, `dm3`, `pto`, `eq_hab`, `kWp`, `kW`, `kWh`, `jornada`, `viaje`… (ver
  `taxonomy/families.json`).
- **Evidencia**: `A` certificado; `B` contractual/ofertado; `C` reconstruido acreditado; `D` estimado;
  `E` proyecto.
- **`price_type`**: ver `METHODOLOGY.md` §1. Hoy: `project_unit_price` (E) y
  `contract_unit_price_estimated` (D).
- **Confianza**: 0–1; en normalización mide el encaje nombre+unidad con familia/atributos.
