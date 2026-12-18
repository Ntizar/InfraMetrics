-- InfraMetrics — esquema inicial (SQLite; compatible con migración a PostgreSQL/PostGIS)
-- Todos los importes monetarios se guardan en REAL con 2 decimales (EUR) y se calculan
-- en Python con decimal.Decimal en los puntos de decisión económica.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  url TEXT,
  access_type TEXT,
  territory_coverage TEXT,
  temporal_coverage TEXT,
  license TEXT,
  update_frequency TEXT,
  status TEXT DEFAULT 'activa',
  last_query_at TEXT,
  last_ok_at TEXT,
  n_contracts INTEGER DEFAULT 0,
  n_documents INTEGER DEFAULT 0,
  limitations TEXT,
  recent_errors TEXT,
  priority INTEGER DEFAULT 50,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS source_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT REFERENCES sources(id),
  started_at TEXT, finished_at TEXT,
  status TEXT DEFAULT 'en_curso',
  entries_seen INTEGER DEFAULT 0,
  contracts_new INTEGER DEFAULT 0,
  contracts_updated INTEGER DEFAULT 0,
  documents_found INTEGER DEFAULT 0,
  bytes_downloaded INTEGER DEFAULT 0,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS contracting_authorities (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  nif TEXT,
  level TEXT,
  city TEXT,
  province_code TEXT,
  ccaa_code TEXT,
  website TEXT,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS companies (
  id TEXT PRIMARY KEY,
  nif TEXT,
  name TEXT NOT NULL,
  normalized_name TEXT,
  is_ute INTEGER DEFAULT 0,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS company_aliases (
  company_id TEXT REFERENCES companies(id),
  alias TEXT,
  source TEXT,
  PRIMARY KEY (company_id, alias)
);

CREATE TABLE IF NOT EXISTS contracts (
  id TEXT PRIMARY KEY,
  source_id TEXT REFERENCES sources(id),
  folder_id TEXT,
  ted_id TEXT,
  title TEXT,
  summary TEXT,
  status TEXT,
  contract_type TEXT,
  procedure_type TEXT,
  cpv_codes TEXT,
  cpv_main TEXT,
  buyer_id TEXT REFERENCES contracting_authorities(id),
  buyer_name TEXT,
  buyer_nif TEXT,
  budget_amount REAL,
  budget_total REAL,
  estimated_amount REAL,
  award_amount REAL,
  award_date TEXT,
  award_coefficient REAL,
  n_lots INTEGER,
  bid_deadline TEXT,
  published_at TEXT,
  updated_at TEXT,
  first_seen_at TEXT,
  url TEXT,
  execution_place TEXT,
  nuts_code TEXT,
  province_code TEXT,
  ccaa_code TEXT,
  is_construction INTEGER DEFAULT 0,
  quality_score REAL,
  raw_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_contracts_status ON contracts(status);
CREATE INDEX IF NOT EXISTS idx_contracts_buyer ON contracts(buyer_id);
CREATE INDEX IF NOT EXISTS idx_contracts_province ON contracts(province_code);
CREATE INDEX IF NOT EXISTS idx_contracts_award ON contracts(award_date);

CREATE TABLE IF NOT EXISTS lots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  lot_number TEXT,
  title TEXT,
  budget_amount REAL,
  award_amount REAL,
  cpv_codes TEXT,
  status TEXT,
  UNIQUE (contract_id, lot_number)
);

CREATE TABLE IF NOT EXISTS awards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  lot_number TEXT,
  result_code TEXT,
  description TEXT,
  award_date TEXT,
  amount REAL,
  amount_with_vat REAL,
  tenders_received INTEGER,
  lower_amount REAL,
  higher_amount REAL,
  winner_id TEXT REFERENCES companies(id),
  winner_name TEXT,
  winner_nif TEXT,
  UNIQUE (contract_id, lot_number)
);

CREATE TABLE IF NOT EXISTS bids (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  lot_number TEXT,
  bidder_name TEXT,
  bidder_nif TEXT,
  amount REAL,
  rank INTEGER,
  source TEXT
);

CREATE TABLE IF NOT EXISTS contract_modifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  document_id INTEGER,
  amount REAL,
  description TEXT,
  date TEXT
);

CREATE TABLE IF NOT EXISTS settlements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  document_id INTEGER,
  amount REAL,
  description TEXT,
  date TEXT
);

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  contract_id TEXT REFERENCES contracts(id),
  name TEXT,
  status TEXT DEFAULT 'activo',
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  metadata_json TEXT
);

CREATE TABLE IF NOT EXISTS project_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT REFERENCES projects(id),
  version INTEGER,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  notes TEXT
);

CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT REFERENCES contracts(id),
  doc_type TEXT,
  title TEXT,
  url TEXT,
  format TEXT,
  publication_date TEXT,
  fetched_at TEXT,
  http_status INTEGER,
  content_type TEXT,
  size_bytes INTEGER,
  sha256 TEXT,
  path TEXT,
  status TEXT DEFAULT 'descubierto',
  error TEXT,
  n_pages INTEGER,
  extracted_at TEXT,
  source_key TEXT
);
CREATE INDEX IF NOT EXISTS idx_documents_contract ON documents(contract_id);
CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(sha256);
CREATE UNIQUE INDEX IF NOT EXISTS uq_documents_contract_url ON documents(contract_id, url);

CREATE TABLE IF NOT EXISTS document_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER REFERENCES documents(id),
  sha256 TEXT,
  size_bytes INTEGER,
  content_type TEXT,
  path TEXT,
  fetched_at TEXT,
  UNIQUE (document_id, sha256)
);

CREATE TABLE IF NOT EXISTS document_pages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER REFERENCES documents(id),
  page_no INTEGER,
  text TEXT,
  chars INTEGER,
  UNIQUE (document_id, page_no)
);

CREATE TABLE IF NOT EXISTS budget_chapters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER REFERENCES documents(id),
  contract_id TEXT,
  code TEXT,
  title TEXT,
  amount REAL,
  parent_code TEXT,
  level INTEGER
);

CREATE TABLE IF NOT EXISTS raw_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT,
  document_id INTEGER REFERENCES documents(id),
  page_no INTEGER,
  line_no INTEGER,
  chapter_code TEXT,
  chapter_title TEXT,
  code TEXT,
  description TEXT,
  unit TEXT,
  quantity REAL,
  unit_price REAL,
  total REAL,
  economic_date TEXT,
  price_type TEXT DEFAULT 'project_unit_price',
  extractor TEXT,
  extractor_version TEXT,
  extracted_at TEXT,
  confidence REAL,
  evidence TEXT,
  dedupe_hash TEXT,
  UNIQUE (document_id, dedupe_hash)
);
CREATE INDEX IF NOT EXISTS idx_raw_items_contract ON raw_items(contract_id);
CREATE INDEX IF NOT EXISTS idx_raw_items_code ON raw_items(code);

CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  code TEXT UNIQUE,
  name TEXT,
  description TEXT,
  family TEXT,
  subfamily TEXT,
  sector TEXT,
  unit TEXT,
  attributes_schema TEXT,
  synonyms TEXT,
  exclusions TEXT,
  version INTEGER DEFAULT 1,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  confidence REAL
);

CREATE TABLE IF NOT EXISTS normalized_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  raw_item_id INTEGER UNIQUE REFERENCES raw_items(id),
  item_id TEXT REFERENCES items(id),
  unit TEXT,
  method TEXT,
  confidence REAL,
  attributes_json TEXT,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS item_attributes (
  raw_item_id INTEGER REFERENCES raw_items(id),
  key TEXT,
  value TEXT,
  PRIMARY KEY (raw_item_id, key)
);

CREATE TABLE IF NOT EXISTS item_aliases (
  alias_normalized TEXT,
  item_id TEXT REFERENCES items(id),
  source TEXT,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  PRIMARY KEY (alias_normalized, item_id)
);

CREATE TABLE IF NOT EXISTS item_decompositions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER REFERENCES documents(id),
  parent_code TEXT,
  child_code TEXT,
  factor REAL,
  rendimiento REAL
);

CREATE TABLE IF NOT EXISTS measurements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER REFERENCES documents(id),
  contract_id TEXT,
  parent_code TEXT,
  child_code TEXT,
  position TEXT,
  total REAL,
  line_type TEXT,
  comment TEXT,
  units REAL,
  length REAL,
  width REAL,
  height REAL
);

CREATE TABLE IF NOT EXISTS price_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  raw_item_id INTEGER REFERENCES raw_items(id),
  item_id TEXT REFERENCES items(id),
  contract_id TEXT,
  document_id INTEGER REFERENCES documents(id),
  price_type TEXT,
  evidence_category TEXT,
  price REAL,
  quantity REAL,
  unit TEXT,
  currency TEXT DEFAULT 'EUR',
  economic_date TEXT,
  published_at TEXT,
  extracted_at TEXT,
  method TEXT,
  confidence REAL,
  validation_status TEXT DEFAULT 'valido',
  province_code TEXT,
  ccaa_code TEXT,
  UNIQUE (raw_item_id, price_type)
);
CREATE INDEX IF NOT EXISTS idx_obs_item ON price_observations(item_id);
CREATE INDEX IF NOT EXISTS idx_obs_contract ON price_observations(contract_id);
CREATE INDEX IF NOT EXISTS idx_obs_cat ON price_observations(evidence_category);

CREATE TABLE IF NOT EXISTS price_evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  observation_id INTEGER REFERENCES price_observations(id),
  document_id INTEGER,
  page_no INTEGER,
  fragment TEXT
);
CREATE INDEX IF NOT EXISTS idx_evidence_obs ON price_evidence(observation_id);

CREATE TABLE IF NOT EXISTS price_statistics (
  item_id TEXT,
  scope TEXT,
  territory_code TEXT,
  evidence_category TEXT,
  price_type TEXT,
  n_obs INTEGER,
  n_contracts INTEGER,
  n_authorities INTEGER,
  n_companies INTEGER,
  min REAL, p10 REAL, p25 REAL, median REAL, p75 REAL, p90 REAL, max REAL,
  mean REAL, std REAL, iqr REAL,
  weighted_mean REAL,
  updated_at TEXT,
  PRIMARY KEY (item_id, scope, territory_code, evidence_category, price_type)
);

CREATE TABLE IF NOT EXISTS price_indices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT,
  source_id TEXT,
  period TEXT,
  value REAL,
  unit TEXT,
  published_at TEXT
);

CREATE TABLE IF NOT EXISTS geographic_entities (
  code TEXT PRIMARY KEY,
  name TEXT,
  level TEXT,
  parent_code TEXT,
  nuts_code TEXT
);

CREATE TABLE IF NOT EXISTS geographic_assignments (
  contract_id TEXT,
  code TEXT,
  level TEXT,
  source TEXT,
  confidence REAL,
  PRIMARY KEY (contract_id, code)
);

CREATE TABLE IF NOT EXISTS quality_checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at TEXT,
  check_name TEXT,
  target TEXT,
  passed INTEGER,
  severity TEXT,
  details TEXT
);

CREATE TABLE IF NOT EXISTS extraction_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER,
  started_at TEXT, finished_at TEXT,
  status TEXT,
  parser TEXT,
  parser_version TEXT,
  rows INTEGER,
  error TEXT
);

CREATE TABLE IF NOT EXISTS normalization_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT, finished_at TEXT,
  status TEXT, raw_items INTEGER, normalized INTEGER, failed INTEGER, notes TEXT
);

CREATE TABLE IF NOT EXISTS job_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  payload TEXT,
  priority INTEGER DEFAULT 100,
  status TEXT DEFAULT 'pendiente',
  attempts INTEGER DEFAULT 0,
  max_attempts INTEGER DEFAULT 3,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  started_at TEXT,
  finished_at TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON job_queue(status, priority);

CREATE TABLE IF NOT EXISTS ingestion_errors (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT,
  at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  url TEXT,
  error TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  actor TEXT,
  action TEXT,
  target TEXT,
  details TEXT
);

CREATE TABLE IF NOT EXISTS dataset_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  version TEXT,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  sha256 TEXT,
  counts_json TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS budget_analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  filename TEXT,
  sha256 TEXT,
  total_items INTEGER,
  matched_items INTEGER,
  summary_json TEXT,
  items_json TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
  item_id UNINDEXED, name, description, family, subfamily, synonyms
);

-- Todos los conceptos de cada BC3 (incluidos precios básicos: materiales, mano de obra y maquinaria)
-- para poder explicar la composición (~D) de cada partida.
CREATE TABLE IF NOT EXISTS doc_concepts (
  document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
  code TEXT,
  description TEXT,
  unit TEXT,
  price REAL,
  kind TEXT,
  PRIMARY KEY (document_id, code)
);

CREATE INDEX IF NOT EXISTS idx_decomp_doc_parent ON item_decompositions(document_id, parent_code);

-- Composición típica por concepto normalizado (forma modal de la ~D entre sus expedientes)
CREATE TABLE IF NOT EXISTS item_compositions (
  item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
  n_docs INTEGER,
  docs_total INTEGER,
  payload TEXT,
  built_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
