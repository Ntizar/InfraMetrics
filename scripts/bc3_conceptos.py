"""Baja los BC3 que tienen descomposición (~D) y guarda TODOS sus conceptos en `doc_concepts`.

Así cada partida puede explicarse por sus componentes: materiales, mano de obra y maquinaria
(precio básico, unidad, precio y tipo). Idempotente: salta documentos que ya tengan conceptos.

Uso: ~/.local/share/infra-venv/bin/python scripts/bc3_conceptos.py [--limit N] [--delay 0.8] [--force]
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.db import session, init_db  # noqa: E402
from parsers import bc3  # noqa: E402

from core import http as core_http  # noqa: E402


class WAFError(RuntimeError):
    """El WAF de PLACSP rechaza la petición (bursted demasiado): hay que bajar el ritmo y esperar."""


def _get(url: str, timeout: int = 120) -> bytes:
    """Descarga con el cliente HTTP del proyecto. Lanza WAFError si el WAF de PLACSP corta."""
    r = core_http.bajar(url, intentos=2, timeout=timeout)
    if r.status != 200 or b"Request Rejected" in (r.content or b"")[:400]:
        raise WAFError(f"status={r.status} ct={r.content_type} len={len(r.content or b'')}")
    return r.content


def _bc3_blobs(data: bytes, fmt: str) -> list[bytes]:
    """Devuelve los BC3 que haya dentro del fichero (directo, ZIP o RAR)."""
    fmt = (fmt or "").lower()
    if fmt == "zip" or data[:2] == b"PK":
        out = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.filename.lower().endswith(".bc3") and info.file_size < 80 * 1024 * 1024:
                        out.append(z.read(info))
        except zipfile.BadZipFile:
            return []
        return out
    if fmt == "rar" and not data.lstrip().startswith(b"~"):
        try:
            import libarchive  # type: ignore
            out = []
            with libarchive.file_reader(io.BytesIO(data)) as a:
                for e in a:
                    if e.pathname.lower().endswith(".bc3") and e.size < 80 * 1024 * 1024:
                        out.append(b"".join(e.get_blocks()))
            return out
        except Exception:
            return []
    return [data]


def _store_concepts(con, doc_id: int, b) -> int:
    n = 0
    for code, c in b.concepts.items():
        desc = (c.text if (c.text and len(c.text) > len(c.summary or "")) else c.summary) or ""
        con.execute(
            "INSERT OR REPLACE INTO doc_concepts(document_id, code, description, unit, price, kind) "
            "VALUES(?,?,?,?,?,?)",
            (doc_id, code, desc.strip()[:2000], c.unit, c.price, c.kind),
        )
        n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=0.8)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--cooldown", type=int, default=90, help="segundos de espera si el WAF corta (se duplica)")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    a = ap.parse_args()

    init_db()
    with session() as con:
        extra = "" if a.force else " AND NOT EXISTS (SELECT 1 FROM doc_concepts c WHERE c.document_id=d.id)"
        docs = con.execute(
            f"""SELECT d.id, d.url, d.format FROM documents d
                WHERE EXISTS (SELECT 1 FROM item_decompositions x WHERE x.document_id=d.id)
                  AND d.url IS NOT NULL AND d.url<>''{extra}
                ORDER BY d.id"""
        ).fetchall()
    docs = [dict(d) for d in docs]
    if a.shards > 1:
        docs = [d for d in docs if d["id"] % a.shards == a.shard]
    if a.limit:
        docs = docs[: a.limit]
    total = len(docs)
    ok = err = skip = 0
    for i, d in enumerate(docs, 1):
        data = None
        espera = a.cooldown
        for intento_waf in range(6):
            try:
                data = _get(d["url"])
                break
            except WAFError as e:
                print(json.dumps({"waf": True, "doc": d["id"], "espera": espera, "det": str(e)[:80]}), flush=True)
                time.sleep(espera)
                espera = min(espera * 2, 900)
            except Exception as e:  # noqa: BLE001
                print(json.dumps({"hechos": i, "total": total, "doc": d["id"], "error": str(e)[:90]}), flush=True)
                data = None
                break
        if data is None:
            err += 1
            time.sleep(a.delay)
            continue
        blobs = _bc3_blobs(data, d["format"] or "")
        if not blobs:
            skip += 1
            print(json.dumps({"hechos": i, "total": total, "doc": d["id"], "skip": "sin bc3"}), flush=True)
            continue
        nc = 0
        with session() as con:
            for bd in blobs:
                try:
                    b = bc3.parse_bytes(bd)
                except Exception:  # noqa: BLE001
                    continue
                nc += _store_concepts(con, d["id"], b)
        if nc:
            ok += 1
        else:
            skip += 1
        print(json.dumps({"hechos": i, "total": total, "doc": d["id"], "conceptos": nc}), flush=True)
        time.sleep(a.delay)
    print(json.dumps({"FIN": True, "docs": total, "ok": ok, "error": err, "skip": skip}), flush=True)


if __name__ == "__main__":
    main()
