#!/usr/bin/env python
"""Re-normaliza TODAS las partidas desde raw_items (p. ej. tras cambiar reglas de taxonomía).

Borra normalized_items, items, price_observations, price_statistics (y alias/atributos derivados)
y reconstruye E -> D -> estadística. Los raw_items y su evidencia NO se tocan.
Uso:  python scripts/renormalize_all.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.db import init_db, session  # noqa: E402
from workers import normalization, reconstruction, statistics  # noqa: E402


def main() -> int:
    init_db()
    out = {}
    with session() as con:
        for t in ("price_evidence", "price_statistics", "price_observations", "item_attributes",
                  "item_aliases", "normalized_items", "items"):
            con.execute(f"DELETE FROM {t}")
        con.commit()
        out["normalizacion"] = normalization.normalize_pendientes(con, limit=1_000_000)
        con.commit()
        normalization.sync_fts(con)
        out["reconstruccion"] = reconstruction.build_reconstructions(con)
        con.commit()
        out["estadistica"] = statistics.compute_statistics(con)
        con.commit()
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
