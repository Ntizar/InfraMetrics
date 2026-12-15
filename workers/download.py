"""Descarga de documentos: hashing, almacén deduplicado, sin ejecutar nada."""
from __future__ import annotations

import io
import mimetypes
import zipfile
from pathlib import Path

from core import http
from core.config import blobs_dir
from core.db import session
from core.util import sha256_bytes, utcnow

EXT_BY_CT = {
    "application/pdf": "pdf",
    "application/zip": "zip",
    "application/x-zip-compressed": "zip",
    "application/x-rar-compressed": "rar",
    "application/vnd.rar": "rar",
    "application/vnd.ms-excel": "xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/msword": "doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/xml": "xml",
    "text/xml": "xml",
    "text/html": "html",
    "text/csv": "csv",
    "application/csv": "csv",
}


def _guess_ext(url: str, content_type: str, filename: str | None) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in EXT_BY_CT:
        return EXT_BY_CT[ct]
    cand = filename or url.split("?")[0]
    suffix = Path(cand).suffix.lower().lstrip(".")
    if suffix and len(suffix) <= 5 and suffix.isalnum():
        return suffix
    return mimetypes.guess_extension(ct or "") or "bin"


def _magic_kind(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        # XLSX/DOCX son ZIP: distinguir por su estructura interna
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()[:400]
                if any(n.lower().endswith(".bc3") for n in names):
                    return "zip"
                if any(n.startswith("xl/") for n in names):
                    return "xlsx"
                if any(n.startswith("word/") for n in names):
                    return "docx"
        except Exception:  # noqa: BLE001
            pass
        return "zip"
    if data[:7] == b"Rar!\x1a\x07\x00" or data[:8] == b"Rar!\x1a\x07\x01\x00":
        return "rar"
    if data[:2] == b"\xd0\xcf":
        return "xls"  # OLE (xls/doc)
    if b"~V|" in data[:4096] or data[:2] == b"~C":
        return "bc3"
    return None


def descargar_documento(con, doc_id: int, sesion=None, forzar: bool = False) -> dict:
    """Descarga un documento pendiente y lo guarda por SHA-256. Devuelve estado."""
    row = con.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if row is None:
        return {"id": doc_id, "status": "no_existe"}
    if row["status"] == "ok" and row["path"] and Path(row["path"]).exists() and not forzar:
        return {"id": doc_id, "status": "ya_descargado", "sha256": row["sha256"], "size": row["size_bytes"]}

    resp = http.bajar(row["url"], session=sesion, timeout=120, intentos=3)
    now = utcnow()
    if resp.error or resp.status != 200 or not resp.content:
        err = resp.error or f"HTTP {resp.status}"
        con.execute(
            "UPDATE documents SET status=?, http_status=?, fetched_at=?, error=?, "
            "size_bytes=COALESCE(?, size_bytes) WHERE id=?",
            ("error", resp.status or None, now, err[:500], len(resp.content) or None, doc_id),
        )
        con.execute(
            "INSERT INTO ingestion_errors(source_id, url, error) VALUES(?,?,?)",
            ("placsp_docs", row["url"], err[:500]),
        )
        return {"id": doc_id, "status": "error", "error": err}

    data = resp.content
    sha = sha256_bytes(data)
    ext = _magic_kind(data) or _guess_ext(row["url"], resp.content_type, resp.filename)
    # coherente con lo detectado por contenido
    d = blobs_dir() / sha[:2]
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{sha}.{ext}"
    if not path.exists():
        path.write_bytes(data)

    con.execute(
        """UPDATE documents SET status='ok', http_status=?, content_type=?, size_bytes=?, sha256=?,
               path=?, format=?, fetched_at=?, error=NULL WHERE id=?""",
        (resp.status, resp.content_type, len(data), sha, str(path), ext, now, doc_id),
    )
    con.execute(
        "INSERT OR IGNORE INTO document_versions(document_id, sha256, size_bytes, content_type, path, fetched_at) VALUES(?,?,?,?,?,?)",
        (doc_id, sha, len(data), resp.content_type, str(path), now),
    )
    return {"id": doc_id, "status": "ok", "sha256": sha, "size": len(data), "format": ext, "path": str(path)}


def descargar_pendientes(con, contract_ids: list[str] | None = None, limit: int = 30,
                         sesion=None, doc_types: list[str] | None = None) -> dict:
    """Descarga documentos descubiertos. Prioriza presupuestos/BC3 y pliegos."""
    sql = "SELECT id FROM documents WHERE status IN ('descubierto','error')"
    params: list = []
    if contract_ids:
        sql += " AND contract_id IN (%s)" % ",".join("?" * len(contract_ids))
        params.extend(contract_ids)
    if doc_types:
        sql += " AND doc_type IN (%s)" % ",".join("?" * len(doc_types))
        params.extend(doc_types)
    # prioridad: presupuesto_bc3 > presupuesto_proyecto > proyecto > pliegos > resto
    sql += """ ORDER BY CASE doc_type
                 WHEN 'presupuesto_bc3' THEN 1
                 WHEN 'presupuesto_proyecto' THEN 2
                 WHEN 'proyecto' THEN 3
                 WHEN 'pliego_clausulas_administrativas' THEN 4
                 WHEN 'pliego_prescripciones_tecnicas' THEN 5
                 ELSE 9 END, id LIMIT ?"""
    params.append(limit)
    ids = [r["id"] for r in con.execute(sql, params).fetchall()]
    res = {"intentados": 0, "ok": 0, "error": 0, "bytes": 0}
    import os
    import time as _t
    delay = float(os.environ.get("INFRAMETRICS_DELAY", "0.8"))
    for did in ids:
        r = descargar_documento(con, did, sesion=sesion)
        if delay > 0:
            _t.sleep(delay)
        res["intentados"] += 1
        if r["status"] == "ok":
            res["ok"] += 1
            res["bytes"] += r.get("size", 0)
        else:
            res["error"] += 1
    return res
