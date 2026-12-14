#!/usr/bin/env python
"""Pipeline vertical incremental: documentos -> extracción -> normalización -> estadística.

Uso:
  python scripts/run_pipeline.py --download-limit 20
  python scripts/run_pipeline.py --skip-download           # solo lo ya descargado
  python scripts/run_pipeline.py --contract placsp:...     # un expediente concreto
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.db import init_db, session  # noqa: E402
from connectors import placsp_detalle  # noqa: E402
from workers import discovery, download, extraction, normalization, reconstruction, statistics  # noqa: E402

DOC_PRIORIDAD = [
    "presupuesto_bc3", "presupuesto_proyecto", "mediciones", "cuadro_precios",
    "presupuesto", "proyecto", "pliego_clausulas_administrativas",
    "pliego_prescripciones_tecnicas", "pliego",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--download-limit", type=int, default=0)
    ap.add_argument("--detalle-limit", type=int, default=0, help="lee fichas de detalle de N expedientes de obra")
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--contract", action="append", default=None)
    ap.add_argument("--doc-types", default=None, help="lista separada por comas")
    ap.add_argument("--skip-stats", action="store_true")
    ap.add_argument("--purge", action="store_true", help="borra los blobs ya extraídos para liberar disco")
    ap.add_argument("--limit-extract", type=int, default=100)
    args = ap.parse_args()

    init_db()
    out: dict = {}
    with session() as con:
        discovery.registrar_fuentes(con)
        if args.detalle_limit > 0:
            out["detalles"] = placsp_detalle.descubrir_detalles_pendientes(con, limit=args.detalle_limit)
        if not args.skip_download and args.download_limit > 0:
            dtypes = args.doc_types.split(",") if args.doc_types else DOC_PRIORIDAD
            out["descarga"] = download.descargar_pendientes(
                con, contract_ids=args.contract, limit=args.download_limit, doc_types=dtypes)
        out["extraccion"] = extraction.extract_pendientes(con, limit=args.limit_extract)
        if args.purge:
            out["purga"] = extraction.purgar_blobs_extraidos(con)
        out["normalizacion"] = normalization.normalize_pendientes(con)
        normalization.sync_fts(con)
        out["reconstruccion"] = reconstruction.build_reconstructions(con)
        if not args.skip_stats:
            out["estadistica"] = statistics.compute_statistics(con)
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
