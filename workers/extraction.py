"""Extracción de partidas desde documentos: BC3 (directo o dentro de ZIP/RAR).

Cada valor extraído conserva documento, código original, fragmento de evidencia,
extractor, versión, fecha y confianza.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from core.db import session
from core.util import sha256_text, utcnow
from parsers import bc3

EXTRACTOR_VERSION = "1.0.0"
XML_SAFE = lambda s: (s or "")[:400]  # noqa: E731


def _bc3_en_archivo(path: str, fmt: str) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    if fmt == "zip":
        try:
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    if info.filename.lower().endswith(".bc3") and info.file_size < 80 * 1024 * 1024:
                        out.append((info.filename, z.read(info)))
        except zipfile.BadZipFile:
            return []
    elif fmt == "rar":
        try:
            import libarchive  # type: ignore
            with libarchive.file_reader(path) as a:
                for e in a:
                    if e.pathname.lower().endswith(".bc3") and e.size < 80 * 1024 * 1024:
                        data = b"".join(e.get_blocks())
                        out.append((e.pathname, data))
        except Exception:
            return []
    elif fmt == "bc3":
        out.append((Path(path).name, Path(path).read_bytes()))
    return out


def extract_bc3_bytes(con, document_id: int, contract_id: str, data: bytes,
                      member_name: str | None = None) -> dict:
    b = bc3.parse_bytes(data)
    now = utcnow()
    chapters = b.chapters()
    leaves = b.budget_leaves()
    qty = b.quantities()

    con.execute("DELETE FROM budget_chapters WHERE document_id=?", (document_id,))
    con.execute("DELETE FROM measurements WHERE document_id=?", (document_id,))
    con.execute("DELETE FROM item_decompositions WHERE document_id=?", (document_id,))

    for code, ch in chapters.items():
        con.execute(
            "INSERT INTO budget_chapters(document_id, contract_id, code, title, amount, parent_code, level) VALUES(?,?,?,?,?,?,?)",
            (document_id, contract_id, code, ch["title"], ch["price"], ch["parent"], ch["level"]),
        )

    n_items = 0
    for code, info in leaves.items():
        c = b.concepts.get(code)
        if c is None or c.price is None or c.price <= 0:
            continue
        q = qty.get(code)
        total = round(q * c.price, 2) if q is not None else None
        desc = c.summary or ""
        if c.text and len(c.text) > len(desc):
            desc_full = c.text
        else:
            desc_full = desc
        cap = chapters.get(info.get("top")) or {}
        dhash = sha256_text(f"{code}|{c.unit}|{c.price}|{desc}|{member_name or ''}")[:24]
        evidence = f"BC3{':' + member_name if member_name else ''} ~C|{code}|{c.unit}|{desc[:160]}|{c.price}|{c.date_raw}"
        cur = con.execute(
            """INSERT INTO raw_items(contract_id, document_id, page_no, line_no, chapter_code, chapter_title,
                   code, description, unit, quantity, unit_price, total, economic_date, price_type, extractor, extractor_version,
                   extracted_at, confidence, evidence, dedupe_hash)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(document_id, dedupe_hash) DO UPDATE SET
                 quantity=excluded.quantity, total=excluded.total, chapter_code=excluded.chapter_code,
                 chapter_title=excluded.chapter_title, description=excluded.description,
                 economic_date=excluded.economic_date, extracted_at=excluded.extracted_at,
                 confidence=excluded.confidence""",
            (contract_id, document_id, None, None, info.get("top"), cap.get("title") if cap else None,
             code, desc_full[:2000], c.unit, q, c.price, total, c.date_iso, "project_unit_price", "bc3",
             EXTRACTOR_VERSION, now, 0.99, evidence[:500], dhash),
        )
        n_items += 1

    for parent, kids in b.children.items():
        for k in kids:
            con.execute(
                "INSERT INTO item_decompositions(document_id, parent_code, child_code, factor, rendimiento) VALUES(?,?,?,?,?)",
                (document_id, parent, k["child"], k.get("factor"), k.get("rendimiento")),
            )
    for m in b.measurements:
        con.execute(
            """INSERT INTO measurements(document_id, contract_id, parent_code, child_code, position, total,
                   line_type, comment, units, length, width, height) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (document_id, contract_id, m.get("parent"), m.get("child"), m.get("position"), m.get("total"),
             m.get("line_type"), m.get("comment"), m.get("units"), m.get("length"), m.get("width"), m.get("height")),
        )

    # Comprobación de cuadre: suma(medición × precio) frente al precio raíz del BC3
    root_price = b.concepts[b.root].price if b.root and b.root in b.concepts else None
    s = 0.0
    for code, info in leaves.items():
        c = b.concepts.get(code)
        if c and c.price and qty.get(code):
            s += qty[code] * c.price
    cuadra = None
    if root_price and root_price > 0:
        diff = abs(s - root_price) / root_price
        cuadra = diff <= 0.02
        con.execute(
            """INSERT INTO quality_checks(run_at, check_name, target, passed, severity, details)
               VALUES(?,?,?,?,?,?)""",
            (now, "mediciones_cuadran_presupuesto", f"document:{document_id}", int(cuadra), "media",
             f"suma={round(s, 2)} raiz={round(root_price, 2)} desviacion={round(diff * 100, 2)}%"),
        )

    return {
        "conceptos": len(b.concepts), "partidas_hoja": len(leaves), "raw_items": n_items,
        "capitulos": len(chapters), "mediciones": len(b.measurements),
        "cuadra": cuadra, "suma_mediciones": round(s, 2), "precio_raiz": root_price,
    }


def extract_document(con, doc_id: int, forzar: bool = False) -> dict:
    """Extrae un documento ya descargado. Idempotente por (document_id, sha256)."""
    d = con.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if d is None:
        return {"id": doc_id, "status": "no_existe"}
    if d["status"] != "ok" or not d["path"]:
        return {"id": doc_id, "status": "no_descargado"}
    fmt = d["format"] or ""
    if fmt not in ("bc3", "zip", "rar"):
        con.execute("UPDATE documents SET extracted_at=? WHERE id=?", (utcnow(), doc_id))
        return {"id": doc_id, "status": "sin_extractor", "format": fmt}

    if not forzar:
        prev = con.execute(
            "SELECT id FROM extraction_runs WHERE document_id=? AND status='ok' AND parser='bc3' LIMIT 1",
            (doc_id,),
        ).fetchone()
        if prev:
            return {"id": doc_id, "status": "ya_extraido"}

    started = utcnow()
    cur = con.execute(
        "INSERT INTO extraction_runs(document_id, started_at, status, parser, parser_version) VALUES(?,?,?,?,?)",
        (doc_id, started, "en_curso", "bc3", EXTRACTOR_VERSION),
    )
    run_id = cur.lastrowid
    try:
        members = _bc3_en_archivo(d["path"], fmt)
        if not members:
            con.execute("UPDATE extraction_runs SET finished_at=?, status=?, error=? WHERE id=?",
                        (utcnow(), "sin_bc3", "no se encontro .bc3 dentro del documento", run_id))
            return {"id": doc_id, "status": "sin_bc3", "format": fmt}
        totals = {"raw_items": 0, "mediciones": 0, "partidas_hoja": 0, "capitulos": 0}
        cuadra = None
        for name, data in members:
            r = extract_bc3_bytes(con, doc_id, d["contract_id"], data, member_name=name)
            totals["raw_items"] += r["raw_items"]
            totals["mediciones"] += r["mediciones"]
            totals["partidas_hoja"] += r["partidas_hoja"]
            totals["capitulos"] += r["capitulos"]
            cuadra = r["cuadra"] if cuadra is None else (cuadra and bool(r["cuadra"]))
        con.execute("UPDATE extraction_runs SET finished_at=?, status=?, rows=? WHERE id=?",
                    (utcnow(), "ok", totals["raw_items"], run_id))
        con.execute("UPDATE documents SET extracted_at=? WHERE id=?", (utcnow(), doc_id))
        return {"id": doc_id, "status": "ok", "members": [m[0] for m in members], "cuadra": cuadra, **totals}
    except Exception as e:  # noqa: BLE001
        con.execute("UPDATE extraction_runs SET finished_at=?, status=?, error=? WHERE id=?",
                    (utcnow(), "error", f"{type(e).__name__}: {e}"[:500], run_id))
        return {"id": doc_id, "status": "error", "error": f"{type(e).__name__}: {e}"}


def purgar_blobs_extraidos(con) -> dict:
    """Libera disco: borra el fichero de los documentos ya extraídos con éxito.

    Conserva sha256, tamaño, URL y la evidencia en raw_items; el documento sigue
    siendo re-descargable desde su URL oficial. Solo borra si ningún otro documento
    comparte el mismo blob deduplicado.
    """
    from pathlib import Path
    rows = con.execute(
        """SELECT DISTINCT d.id, d.path FROM documents d
           JOIN extraction_runs r ON r.document_id=d.id AND r.status='ok'
           WHERE d.path IS NOT NULL AND d.path != ''""").fetchall()
    liberados = 0
    bytes_libres = 0
    for r in rows:
        p = r["path"]
        otros = con.execute("SELECT COUNT(*) FROM documents WHERE path=? AND id!=?", (p, r["id"])).fetchone()[0]
        if otros == 0 and Path(p).exists():
            try:
                bytes_libres += Path(p).stat().st_size
                Path(p).unlink()
            except OSError:
                continue
        con.execute("UPDATE documents SET path=NULL WHERE id=?", (r["id"],))
        liberados += 1
    return {"liberados": liberados, "bytes": bytes_libres}


def extract_pendientes(con, limit: int = 50) -> dict:
    """Extrae documentos descargados que sean BC3 o archivos que puedan contenerlo."""
    rows = con.execute(
        """SELECT d.id FROM documents d
           LEFT JOIN extraction_runs r ON r.document_id=d.id AND r.status='ok'
           WHERE d.status='ok' AND d.format IN ('bc3','zip','rar') AND r.id IS NULL
           ORDER BY CASE d.doc_type WHEN 'presupuesto_bc3' THEN 1 ELSE 5 END, d.id LIMIT ?""",
        (limit,),
    ).fetchall()
    res = {"intentados": 0, "ok": 0, "sin_bc3": 0, "error": 0, "raw_items": 0}
    for r in rows:
        out = extract_document(con, r["id"])
        res["intentados"] += 1
        st = out.get("status")
        if st == "ok":
            res["ok"] += 1
            res["raw_items"] += out.get("raw_items", 0)
        elif st == "sin_bc3":
            res["sin_bc3"] += 1
        elif st == "error":
            res["error"] += 1
    return res
