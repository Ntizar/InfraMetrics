"""Descubrimiento: da de alta fuentes, contratos, lotes, adjudicaciones y empresas."""
from __future__ import annotations

import json
import re
from typing import Iterable

from core.util import norm_text, slug, utcnow
from taxonomy.geography import ccaa_from_province, province_from_postal

from connectors import placsp

FUENTES_BASE = [
    {
        "id": "placsp",
        "name": "Plataforma de Contratación del Sector Público (PLACSP)",
        "url": "https://contrataciondelsectorpublico.gob.es/",
        "access_type": "ATOM sindicado + ZIP mensual/anual + documentos",
        "territory_coverage": "ES — todo el sector público estatal, autonómico y local",
        "temporal_coverage": "2018-01 hasta hoy (archivos mensuales); feed diario",
        "license": "Reutilización de información del sector público (Ley 37/2007 / RD 1495/2011); respetar condiciones del perfil",
        "update_frequency": "diaria (feed actual) + archivo mensual",
        "status": "activa",
        "limitations": "No todos los expedientes publican proyecto/BC3; los documentos pesan y el servidor es lento",
        "priority": 1,
    },
    {
        "id": "placsp_detalle",
        "name": "PLACSP — fichas de detalle de expedientes (documentos)",
        "url": "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion",
        "access_type": "HTML público de la ficha (enlaces GetDocumentByIdServlet)",
        "territory_coverage": "ES",
        "temporal_coverage": "vigente",
        "license": "Reutilización de información pública; enlaces y metadatos",
        "update_frequency": "bajo demanda (expedientes de obra)",
        "status": "activa",
        "limitations": "El listado de documentos no siempre está en el ATOM; la ficha añade tipos como 'Presupuesto proyecto BC3'",
        "priority": 2,
    },
]

for canal, nombre, ruta in [
    ('agregadas', 'Plataformas agregadas sin menores', '1044/PlataformasAgregadasSinMenores'),
    ('menores', 'Contratos menores de perfiles alojados', '1143/contratosMenoresPerfilesContratantes')
]:
    FUENTES_BASE.append(dict(FUENTES_BASE[0], id=canal, name='PLACSP · '+nombre,
        url='https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_'+ruta+'.atom',
        temporal_coverage='Según páginas descargadas', access_type='ATOM', update_frequency='Cada lote'))

CONTRATO_TIPOS = {"1": "suministro", "2": "servicios", "3": "obras"}


def registrar_fuentes(con) -> None:
    for f in FUENTES_BASE:
        con.execute(
            """INSERT INTO sources(id, name, url, access_type, territory_coverage, temporal_coverage,
                   license, update_frequency, status, limitations, priority)
               VALUES(:id,:name,:url,:access_type,:territory_coverage,:temporal_coverage,:license,
                      :update_frequency,:status,:limitations,:priority)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, url=excluded.url,
                      access_type=excluded.access_type, territory_coverage=excluded.territory_coverage,
                      temporal_coverage=excluded.temporal_coverage, license=excluded.license,
                      update_frequency=excluded.update_frequency, limitations=excluded.limitations,
                      priority=excluded.priority""",
            f,
        )


def buyer_key(buyer: dict) -> str:
    if buyer.get("nif"):
        return "nif:" + buyer["nif"].strip().upper()
    return "org:" + slug(buyer.get("name") or "desconocido")


def company_key(name: str | None, nif: str | None) -> str | None:
    if nif:
        return "nif:" + nif.strip().upper()
    if name:
        return "name:" + slug(name)
    return None


def _is_ute(name: str | None) -> int:
    n = norm_text(name or "")
    return int("ute" in re.findall(r"\b[a-z]+\b", n) or "union temporal" in n or "unión temporal" in (name or "").lower())


def _upsert_buyer(con, buyer: dict) -> str:
    bid = buyer_key(buyer)
    prov = province_from_postal(buyer.get("postal"))
    ccaa = ccaa_from_province(prov) if prov else None
    con.execute(
        """INSERT INTO contracting_authorities(id, name, nif, level, city, province_code, ccaa_code, website, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET name=COALESCE(excluded.name, contracting_authorities.name),
             nif=COALESCE(excluded.nif, contracting_authorities.nif),
             level=COALESCE(excluded.level, contracting_authorities.level),
             city=COALESCE(excluded.city, contracting_authorities.city),
             province_code=COALESCE(excluded.province_code, contracting_authorities.province_code),
             ccaa_code=COALESCE(excluded.ccaa_code, contracting_authorities.ccaa_code),
             website=COALESCE(excluded.website, contracting_authorities.website),
             updated_at=excluded.updated_at""",
        (bid, buyer.get("name") or "(sin nombre)", buyer.get("nif"), buyer.get("level"),
         buyer.get("city"), prov, ccaa, buyer.get("website"), utcnow()),
    )
    return bid


def _upsert_company(con, name: str | None, nif: str | None) -> str | None:
    cid = company_key(name, nif)
    if not cid:
        return None
    con.execute(
        """INSERT INTO companies(id, nif, name, normalized_name, is_ute, updated_at)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET name=COALESCE(excluded.name, companies.name),
             nif=COALESCE(excluded.nif, companies.nif),
             normalized_name=COALESCE(excluded.normalized_name, companies.normalized_name),
             is_ute=excluded.is_ute, updated_at=excluded.updated_at""",
        (cid, nif, name or cid, norm_text(name or ""), _is_ute(name), utcnow()),
    )
    if name:
        con.execute(
            "INSERT OR IGNORE INTO company_aliases(company_id, alias, source) VALUES(?,?,?)",
            (cid, name.strip(), "placsp"),
        )
    return cid


def contract_id(c: dict, source_id: str = "placsp") -> str:
    buyer = c.get("buyer") or {}
    bk = buyer_key(buyer).replace(":", "_")
    return f"{source_id}:{bk}:{c['folder_id']}"


def _compute_coefficient(c: dict) -> float | None:
    """Coeficiente adjudicación/licitación solo si el alcance es comparable."""
    budget = (c.get("project") or {}).get("budget_amount")
    awards = c.get("awards") or []
    amounts = [a.get("amount") for a in awards if a.get("amount") is not None]
    if not budget or budget <= 0 or not amounts:
        return None
    award_total = sum(amounts)
    lots = c.get("lots") or []
    if len(lots) > 1:
        lot_budgets = [l.get("budget_amount") for l in lots if l.get("budget_amount")]
        if not lot_budgets:
            return None
        s = sum(lot_budgets)
        # el presupuesto del proyecto debe cuadrar con la suma de lotes (±2 %)
        if s <= 0 or abs(s - budget) / budget > 0.02:
            return None
    ratio = award_total / budget
    if 0.35 <= ratio <= 1.05:
        return round(ratio, 6)
    return None


def upsert_entry(con, c: dict, source_id: str = "placsp") -> tuple[str, str]:
    """Inserta o actualiza un expediente. Devuelve (id, 'nuevo'|'actualizado'|'igual')."""
    cid = contract_id(c, source_id)
    prev = con.execute("SELECT id, updated_at FROM contracts WHERE id=?", (cid,)).fetchone()
    if prev and prev["updated_at"] and (not c.get("updated_at") or c["updated_at"] < prev["updated_at"]):
        return cid, "igual"
    proj = c.get("project") or {}
    loc = proj.get("location") or {}
    buyer = c.get("buyer") or {}
    buyer_id = _upsert_buyer(con, buyer)

    awards = c.get("awards") or []
    award_total = sum(a["amount"] for a in awards if a.get("amount") is not None) if awards else None
    if awards and any(a.get("amount") is None for a in awards):
        award_total = None
    award_date = max((a.get("award_date") for a in awards if a.get("award_date")), default=None)
    coef = _compute_coefficient(c)
    cpvs = ",".join(proj.get("cpv_codes") or [])
    n_lots = len(c.get("lots") or [])
    prov = loc.get("province")
    ccaa = loc.get("ccaa")
    now = utcnow()

    data = {
        "id": cid, "source_id": source_id, "folder_id": c["folder_id"], "ted_id": c.get("ted_id"),
        "title": c.get("title"), "summary": c.get("summary"), "status": c.get("status"),
        "contract_type": CONTRATO_TIPOS.get(str(proj.get("type_code")), f"otro_{proj.get('type_code')}"),
        "procedure_type": c.get("procedure_type"), "cpv_codes": cpvs, "cpv_main": proj.get("cpv_main"),
        "buyer_id": buyer_id, "buyer_name": buyer.get("name"), "buyer_nif": buyer.get("nif"),
        "budget_amount": proj.get("budget_amount"), "budget_total": proj.get("budget_total"),
        "estimated_amount": proj.get("estimated_amount"), "award_amount": award_total,
        "award_date": award_date, "award_coefficient": coef, "n_lots": n_lots,
        "bid_deadline": c.get("bid_deadline"), "published_at": c.get("published_at"),
        "updated_at": c.get("updated_at"), "url": c.get("url"),
        "execution_place": loc.get("name"), "nuts_code": loc.get("nuts"),
        "province_code": prov, "ccaa_code": ccaa, "is_construction": c.get("is_construction", 0),
        "raw_json": json.dumps(c, ensure_ascii=False),
    }

    if prev is None:
        data["first_seen_at"] = now
        cols = ",".join(data.keys())
        ph = ",".join(":" + k for k in data.keys())
        con.execute(f"INSERT INTO contracts({cols}) VALUES({ph})", data)
        estado = "nuevo"
    else:
        upd = {k: v for k, v in data.items() if k != "id"}
        sets = ", ".join(f"{k}=:{k}" for k in upd.keys())
        con.execute(f"UPDATE contracts SET {sets} WHERE id=:id", {**upd, "id": cid})
        estado = "actualizado"

    # lotes
    for i, l in enumerate(c.get("lots") or []):
        ln = l.get("lot_number") or str(i + 1)
        lprov = (l.get("location") or {}).get("province")
        con.execute(
            """INSERT INTO lots(contract_id, lot_number, title, budget_amount, cpv_codes)
               VALUES(?,?,?,?,?)
               ON CONFLICT(contract_id, lot_number) DO UPDATE SET title=excluded.title,
                 budget_amount=excluded.budget_amount, cpv_codes=excluded.cpv_codes""",
            (cid, ln, l.get("title"), l.get("budget_amount"), l.get("cpv_codes")),
        )
        if lprov:
            con.execute(
                "INSERT OR IGNORE INTO geographic_assignments(contract_id, code, level, source, confidence) VALUES(?,?,?,?,?)",
                (cid, lprov, "provincia", "lote", 0.9),
            )

    # adjudicaciones (puede haber varias por lote; nos quedamos con la mejor: mayor importe)
    by_lot: dict[str, dict] = {}
    for a in awards:
        ln = a.get("lot_number")
        if ln is None:
            ln = "1" if n_lots <= 1 else None
        if ln is None:
            ln = "sin_lote"
        prev_a = by_lot.get(ln)
        if prev_a is None or (a.get("amount") or 0) > (prev_a.get("amount") or 0):
            by_lot[ln] = a
    for ln, a in by_lot.items():
        wid = _upsert_company(con, a.get("winner_name"), a.get("winner_nif"))
        con.execute(
            """INSERT INTO awards(contract_id, lot_number, result_code, description, award_date, amount,
                   amount_with_vat, tenders_received, lower_amount, higher_amount, winner_id, winner_name, winner_nif)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(contract_id, lot_number) DO UPDATE SET
                 result_code=excluded.result_code, description=excluded.description,
                 award_date=excluded.award_date, amount=excluded.amount,
                 amount_with_vat=excluded.amount_with_vat, tenders_received=excluded.tenders_received,
                 lower_amount=excluded.lower_amount, higher_amount=excluded.higher_amount,
                 winner_id=excluded.winner_id, winner_name=excluded.winner_name, winner_nif=excluded.winner_nif""",
            (cid, ln, a.get("result_code"), a.get("description"), a.get("award_date"), a.get("amount"),
             a.get("amount_with_vat"), a.get("tenders_received"), a.get("lower_amount"),
             a.get("higher_amount"), wid, a.get("winner_name"), a.get("winner_nif")),
        )

    # geografía (asignación a nivel contrato)
    if prov:
        con.execute(
            "INSERT OR IGNORE INTO geographic_assignments(contract_id, code, level, source, confidence) VALUES(?,?,?,?,?)",
            (cid, prov, "provincia", loc.get("method") or "nuts", 1.0 if loc.get("method") in ("nuts3", "nombre") else 0.6),
        )
    if ccaa and not prov:
        con.execute(
            "INSERT OR IGNORE INTO geographic_assignments(contract_id, code, level, source, confidence) VALUES(?,?,?,?,?)",
            (cid, ccaa, "ccaa", loc.get("method") or "nuts2", 0.8),
        )

    # proyecto (contenedor compatible con la misión)
    con.execute(
        "INSERT OR IGNORE INTO projects(id, contract_id, name, status, metadata_json) VALUES(?,?,?,?,?)",
        ("proj:" + cid, cid, c.get("title"), c.get("status"), json.dumps({"folder_id": c["folder_id"]})),
    )

    # documentos descubiertos en el feed (sin descargar)
    for d in c.get("documents") or []:
        con.execute(
            """INSERT INTO documents(contract_id, doc_type, title, url, format, publication_date, status, source_key)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(contract_id, url) DO UPDATE SET
                 doc_type=COALESCE(excluded.doc_type, documents.doc_type),
                 title=COALESCE(excluded.title, documents.title),
                 publication_date=COALESCE(excluded.publication_date, documents.publication_date)""",
            (cid, d.get("doc_type"), d.get("title"), d.get("url"),
             _format_from_url(d.get("url")), d.get("publication_date"), "descubierto", "placsp_atom"),
        )
    return cid, estado


def _format_from_url(url: str | None) -> str | None:
    if not url:
        return None
    u = url.lower()
    for ext in (".pdf", ".bc3", ".zip", ".rar", ".xlsx", ".xls", ".docx", ".doc", ".xml", ".html", ".7z"):
        if ext in u:
            return ext[1:]
    return None


def ingest_entries(con, entries: Iterable, source_id: str = "placsp", notes: str | None = None,
                   only_construction: bool = False) -> dict:
    """Procesa una iteración de <entry> y devuelve contadores de la ejecución."""
    registrar_fuentes(con)
    started = utcnow()
    cur = con.execute(
        "INSERT INTO source_runs(source_id, started_at, status, notes) VALUES(?,?,?,?)",
        (source_id, started, "en_curso", notes),
    )
    run_id = cur.lastrowid
    seen = new = upd = docs = 0
    errors = 0
    for el in entries:
        try:
            c = placsp.parse_entry(el)
            if not c:
                continue
            if only_construction and not c.get("is_construction"):
                continue
            seen += 1
            _, st = upsert_entry(con, c, source_id)
            if st == "nuevo":
                new += 1
            elif st == "actualizado":
                upd += 1
            docs += len(c.get("documents") or [])
        except Exception as e:  # noqa: BLE001
            errors += 1
            con.execute(
                "INSERT INTO ingestion_errors(source_id, url, error) VALUES(?,?,?)",
                (source_id, "placsp_atom", f"{type(e).__name__}: {e}"),
            )
    con.execute(
        """UPDATE source_runs SET finished_at=?, status=?, entries_seen=?, contracts_new=?, contracts_updated=?,
               documents_found=? WHERE id=?""",
        (utcnow(), "ok" if errors == 0 else "parcial", seen, new, upd, docs, run_id),
    )
    con.execute(
        """UPDATE sources SET last_query_at=?, last_ok_at=CASE WHEN ?=0 THEN ? ELSE last_ok_at END,
               n_contracts=(SELECT COUNT(*) FROM contracts WHERE source_id=sources.id),
               n_documents=(SELECT COUNT(*) FROM documents d JOIN contracts c ON c.id=d.contract_id WHERE c.source_id=sources.id),
               recent_errors=? WHERE id=?""",
        (utcnow(), errors, utcnow(), f"{errors} errores en la ultima ejecucion" if errors else None, source_id),
    )
    return {"run_id": run_id, "entries_seen": seen, "contracts_new": new,
            "contracts_updated": upd, "documents_found": docs, "errors": errors}
