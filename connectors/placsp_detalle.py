"""Scraping de la ficha de detalle de un expediente PLACSP (documentos y fecha de publicación).

La ficha (wps/poc?uri=deeplink:detalle_licitacion&idEvl=...) lista los documentos por
tipo (Pliego, Proyecto, Presupuesto proyecto BC3, Actas, Adjudicación...), no siempre
presentes en el ATOM. Solo se leen documentos públicos enlazados.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from connectors.placsp import _doc_type_from_name
from core.util import utcnow

TIPOS_MAP = {
    "documento de aprobación del expediente": "documento_aprobacion",
    "solicitud inicio contratación": "solicitud_inicio",
    "informe sobre inicio de expediente": "informe_inicio",
    "rectificación de anuncio": "anuncio",
    "rectificacion de anuncio": "anuncio",
    "rectificación de pliego": "pliego",
    "rectificacion de pliego": "pliego",
    "formalización": "contrato",
    "formalizacion": "contrato",
    "adjudicación": "adjudicacion",
    "adjudicacion": "adjudicacion",
    "acta de apertura": "acta",
    "valoración": "informe",
    "valoracion": "informe",
}


def tipo_documento(tipo: str | None) -> str:
    n = (tipo or "").strip().lower()
    if not n:
        return "general"
    t = _doc_type_from_name(n)
    if t:
        return t
    for k, v in TIPOS_MAP.items():
        if k in n:
            return v
    return "general"


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def parse_detail_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict] = []
    seen: set[str] = set()
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False) or tr.find_all("td")
        if len(tds) < 2:
            continue
        links = []
        for a in tr.find_all("a", href=True):
            href = a["href"]
            if "GetDocumentByIdServlet" not in href:
                continue
            if href.startswith("/"):
                href = "https://contrataciondelestado.es" + href
            alt = ""
            img = a.find("img")
            if img is not None:
                alt = img.get("alt", "") or ""
            etiqueta = _clean(a.get_text(" ", strip=True)) or _clean(alt)
            links.append({"url": href, "etiqueta": etiqueta})
        if not links:
            continue
        textos = [_clean(td.get_text(" ", strip=True)) for td in tds]
        fecha = next((t for t in textos if re.match(r"\d{2}/\d{2}/\d{4}", t)), None)
        # el tipo es la celda de texto más larga que no sea la fecha ni una URL
        cand = [t for t in textos if t and t != fecha and "GetDocumentByIdServlet" not in t]
        tipo = max(cand, key=len) if cand else ""
        for l in links:
            if l["url"] in seen:
                continue
            seen.add(l["url"])
            out.append({
                "fecha": fecha,
                "tipo": tipo,
                "doc_type": tipo_documento(tipo),
                "url": l["url"],
                "etiqueta": l["etiqueta"] or None,
            })
    return out


def descubrir_documentos_contrato(con, contract_id: str, sesion, max_docs: int = 80) -> dict:
    """Lee la ficha del expediente y añade a documents los hallazgos nuevos."""
    c = con.execute("SELECT id, url, folder_id FROM contracts WHERE id=?", (contract_id,)).fetchone()
    if c is None or not c["url"]:
        return {"contract_id": contract_id, "status": "sin_url"}
    try:
        r = sesion.get(c["url"], timeout=90)
    except Exception as e:  # noqa: BLE001
        con.execute("INSERT INTO ingestion_errors(source_id, url, error) VALUES(?,?,?)",
                    ("placsp_detalle", c["url"], f"{type(e).__name__}: {e}"[:300]))
        return {"contract_id": contract_id, "status": "error", "error": str(e)[:200]}
    if r.status_code != 200:
        return {"contract_id": contract_id, "status": "http_error", "http": r.status_code}
    rows = parse_detail_html(r.text)
    nuevos = 0
    for d in rows[:max_docs]:
        con.execute(
            """INSERT INTO documents(contract_id, doc_type, title, url, format, publication_date, status, source_key)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(contract_id, url) DO UPDATE SET
                 doc_type = CASE WHEN documents.doc_type IN ('general','general_1','general_8','general_9','general_11','general_ZZZ')
                                 THEN excluded.doc_type ELSE documents.doc_type END,
                 title = COALESCE(NULLIF(documents.title,''), excluded.title)""",
            (contract_id, d["doc_type"], (d["tipo"] or d["etiqueta"] or "")[:300], d["url"],
             None, d["fecha"], "descubierto", "placsp_detalle"),
        )
    n_total = con.execute("SELECT COUNT(*) FROM documents WHERE contract_id=?", (contract_id,)).fetchone()[0]
    n_bc3 = con.execute(
        "SELECT COUNT(*) FROM documents WHERE contract_id=? AND doc_type='presupuesto_bc3'", (contract_id,)).fetchone()[0]
    return {"contract_id": contract_id, "status": "ok", "filas": len(rows), "docs_contrato": n_total, "bc3": n_bc3}


def descubrir_detalles_pendientes(con, limit: int = 10, solo_obras: bool = True, sesion=None) -> dict:
    """Recorre expedientes sin ficha leída (source_key='placsp_atom' y sin docs de detalle)."""
    from core.http import sesion as nueva_sesion
    s = sesion or nueva_sesion()
    where = ""
    if solo_obras:
        where = "AND c.is_construction = 1"
    rows = con.execute(
        f"""SELECT c.id FROM contracts c
            WHERE c.url IS NOT NULL {where}
              AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.contract_id=c.id AND d.source_key='placsp_detalle')
            ORDER BY (c.award_amount IS NOT NULL) DESC, COALESCE(c.budget_amount, 0) DESC, c.published_at DESC
            LIMIT ?""", (limit,)).fetchall()
    res = {"intentados": 0, "ok": 0, "docs": 0, "con_bc3": 0, "contratos_con_docs": []}
    import time as _t
    for r in rows:
        out = descubrir_documentos_contrato(con, r["id"], s)
        _t.sleep(0.6)  # cortesía con el servidor de fichas
        res["intentados"] += 1
        if out.get("status") == "ok":
            res["ok"] += 1
            res["docs"] += out.get("filas", 0)
            res["contratos_con_docs"].append({"id": r["id"], "filas": out.get("filas"), "bc3": out.get("bc3"), "docs": out.get("docs_contrato")})
            if out.get("bc3"):
                res["con_bc3"] += 1
    con.execute(
        "INSERT INTO source_runs(source_id, started_at, finished_at, status, notes) VALUES(?,?,?,?,?)",
        ("placsp_detalle", utcnow(), utcnow(), "ok", f"detalles={res['ok']} con_bc3={res['con_bc3']}"),
    )
    return res
