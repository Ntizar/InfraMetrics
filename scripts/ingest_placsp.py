#!/usr/bin/env python
"""Ingesta de un feed ATOM o ZIP mensual de PLACSP en la base de datos.

Uso:
  python scripts/ingest_placsp.py <fichero.atom|fichero.zip>
  python scripts/ingest_placsp.py --url https://.../licitacionesPerfilesContratanteCompleto3.atom
  python scripts/ingest_placsp.py --url ... --limit 50
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from connectors import placsp  # noqa: E402
from core import http  # noqa: E402
from core.config import data_dir  # noqa: E402
from core.db import init_db, session  # noqa: E402
from workers import discovery  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?")
    ap.add_argument("--url")
    ap.add_argument("--limit", type=int, default=0, help="procesa como máximo N entradas (pruebas)")
    ap.add_argument("--notes", default=None)
    ap.add_argument("--only-construction", action="store_true",
                    help="ingiere solo expedientes de obra (TypeCode=obras o CPV 45/44/71)")
    args = ap.parse_args()

    init_db()
    tmp = None
    path = args.file
    if args.url:
        tmp = data_dir() / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        suffix = ".zip" if args.url.lower().endswith(".zip") else ".atom"
        path = str(tmp / f"feed_{int(time.time())}{suffix}")
        print(f"Descargando {args.url} -> {path}", flush=True)
        st, nbytes, err = http.descargar_fichero(args.url, path, max_bytes=600 * 1024 * 1024, timeout=1800)
        print(f"HTTP {st} · {nbytes/1e6:.1f} MB · {err or 'ok'}", flush=True)
        if err:
            return 1
    if not path:
        ap.error("indica un fichero o --url")

    t0 = time.time()
    with session() as con:
        # ingest stream: iter_feed_file es un generador; ingest_entries lleva contadores
        counts = _ingest_stream(con, path, args.limit, args.notes, args.only_construction)
    print(json.dumps({**counts, "segundos": round(time.time() - t0, 1)}, ensure_ascii=False))
    if tmp:
        try:
            Path(path).unlink()
        except OSError:
            pass
    return 0


def _ingest_stream(con, path: str, limit: int, notes: str | None, only_construction: bool = False) -> dict:
    """Envuelve el generador con corte opcional por número de entradas."""
    gen = placsp.iter_feed_file(path)
    if limit:
        gen = (e for i, e in enumerate(gen) if i < limit)
    return discovery.ingest_entries(con, gen, source_id="placsp", notes=notes or f"ingesta:{Path(path).name}",
                                    only_construction=only_construction)


if __name__ == "__main__":
    raise SystemExit(main())
