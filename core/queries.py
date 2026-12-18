"""Consultas compartidas por la API REST y el servidor MCP.

Todas devuelven diccionarios listos para JSON, con metadatos de trazabilidad:
unidades, tipo de precio, categoría de evidencia, tamaño de muestra, filtros,
advertencias y limitaciones.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from core.util import utcnow
from taxonomy.geography import CCAA, PROVINCIAS
from taxonomy import normalizer

MIN_OBS = 3
MIN_CONTRACTS = 2

PRICE_TYPE_LABEL = {
    "project_unit_price": "precio unitario de proyecto (presupuesto de licitación)",
    "contractual_reconstructed": "precio contractual reconstruido (estimación)",
    "tender_unit_price": "precio unitario ofertado",
    "certified_unit_price": "precio unitario certificado",
}
EVIDENCE_LABEL = {
    "A": "certificado o liquidado por unidad verificable",
    "B": "precio unitario contractual u ofertado explícitamente",
    "C": "reconstruido mediante coeficiente uniforme acreditado",
    "D": "estimado mediante baja global no acreditada",
    "E": "precio original de proyecto o referencia presupuestaria",
}


def _now() -> str:
    return utcnow()


def _like(q: str) -> str:
    return "%" + q.replace("%", " ").replace("_", " ").strip() + "%"


def _pct(v: float | None) -> float | None:
    return round(v, 4) if v is not None else None


# --------------------------------------------------------------------------- ítems

def list_items(con: sqlite3.Connection, q: str | None = None, family: str | None = None,
               unit: str | None = None, sector: str | None = None, limit: int = 30,
               offset: int = 0, sort: str = "obs") -> dict:
    limit = max(1, min(limit, 200))
    where, params = [], []
    if q:
        # FTS5 si se puede; si no, LIKE sobre nombre/descripción/alias
        try:
            toks = [t for t in q.replace('"', " ").split() if t][:8]
            match = " AND ".join(f'"{t}"*' for t in toks) if toks else None
            if match:
                where.append("i.id IN (SELECT item_id FROM items_fts WHERE items_fts MATCH ?)")
                params.append(match)
        except Exception:
            where.append("(i.name LIKE ? OR i.description LIKE ?)")
            params += [_like(q), _like(q)]
    if family:
        where.append("i.family = ?")
        params.append(family)
    if unit:
        where.append("i.unit = ?")
        params.append(unit)
    if sector:
        where.append("i.sector = ?")
        params.append(sector)
    w = ("WHERE " + " AND ".join(where)) if where else ""
    order = {
        "obs": "n_obs DESC, i.name",
        "name": "i.name",
        "median": "median DESC",
    }.get(sort, "n_obs DESC, i.name")
    sql = f"""
      SELECT i.id, i.code, i.name, i.family, i.subfamily, i.sector, i.unit, i.confidence,
             COALESCE(s.n_obs, 0) AS n_obs, COALESCE(s.n_contracts, 0) AS n_contracts,
             s.min, s.p25, s.median, s.p75, s.max
      FROM items i
      LEFT JOIN price_statistics s
        ON s.item_id = i.id AND s.scope='nacional' AND s.territory_code=''
       AND s.evidence_category='E' AND s.price_type='project_unit_price'
      {w}
      ORDER BY {order}
      LIMIT ? OFFSET ?
    """
    rows = [dict(r) for r in con.execute(sql, params + [limit, offset]).fetchall()]
    total = con.execute(f"SELECT COUNT(*) FROM items i {w}", params).fetchone()[0]
    return {
        "data": rows, "total": total, "limit": limit, "offset": offset,
        "filtros": {"q": q, "family": family, "unit": unit, "sector": sector},
        "meta": {
            "generated_at": _now(),
            "aviso": "Estadísticas mostradas para evidencia E (precio de proyecto). "
                     "Consulta /api/v1/prices/statistics para el resto de categorías.",
            "limitaciones": ["La normalización es determinista v1; puede haber falsos positivos de familia.",
                             "n_obs cuenta observaciones, no proyectos independientes (mira n_contracts)."],
        },
    }


def get_item(con: sqlite3.Connection, item_id: str) -> dict | None:
    it = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if it is None:
        return None
    it = dict(it)
    stats = [dict(r) for r in con.execute(
        """SELECT scope, territory_code, evidence_category, price_type, n_obs, n_contracts,
                  n_authorities, n_companies, min, p10, p25, median, p75, p90, max, mean, std, iqr,
                  weighted_mean, updated_at
           FROM price_statistics WHERE item_id=? ORDER BY scope, evidence_category, price_type""",
        (item_id,)).fetchall()]
    obs = [dict(r) for r in con.execute(
        """SELECT o.id, o.price, o.quantity, o.unit, o.price_type, o.evidence_category,
                  o.economic_date, o.confidence, o.method, o.contract_id, o.document_id,
                  c.title AS contract_title, c.province_code, c.ccaa_code, c.award_date, c.award_coefficient
           FROM price_observations o JOIN contracts c ON c.id=o.contract_id
           WHERE o.item_id=? ORDER BY o.economic_date DESC, o.id DESC LIMIT 100""",
        (item_id,)).fetchall()]
    n_obs = con.execute("SELECT COUNT(*) FROM price_observations WHERE item_id=?", (item_id,)).fetchone()[0]
    n_contracts = con.execute("SELECT COUNT(DISTINCT contract_id) FROM price_observations WHERE item_id=?", (item_id,)).fetchone()[0]
    aliases = [r[0] for r in con.execute(
        "SELECT alias_normalized FROM item_aliases WHERE item_id=? LIMIT 10", (item_id,)).fetchall()]
    return {
        "item": it,
        "statistics": stats,
        "observations_sample": obs,
        "n_observations": n_obs,
        "n_contracts": n_contracts,
        "aliases": aliases,
        "meta": {
            "generated_at": _now(),
            "price_types": PRICE_TYPE_LABEL,
            "evidence_categories": EVIDENCE_LABEL,
            "unidad": it.get("unit"),
            "limitaciones": [
                "Las observaciones de categoría E son precios de proyecto (sin baja); "
                "las D son estimaciones por baja global y no equivalen a precios observados.",
                "Las medias y percentiles se calculan sobre observaciones, no sobre proyectos independientes.",
            ],
        },
    }


# --------------------------------------------------------------------------- precios

def _stat_filters(item_id: str | None, category: str | None, price_type: str | None,
                  scope: str | None, territory: str | None):
    where, params = [], []
    if item_id:
        where.append("s.item_id = ?")
        params.append(item_id)
    if category:
        where.append("s.evidence_category = ?")
        params.append(category.upper())
    if price_type:
        where.append("s.price_type = ?")
        params.append(price_type)
    if scope:
        where.append("s.scope = ?")
        params.append(scope)
    if territory:
        where.append("s.territory_code = ?")
        params.append(str(territory))
    return (" WHERE " + " AND ".join(where)) if where else "", params


def _territory_name(scope: str, code: str | None) -> str | None:
    if scope == "nacional":
        return "España"
    if scope == "ccaa" and code:
        return CCAA.get(code)
    if scope == "provincia" and code:
        p = PROVINCIAS.get(code.zfill(2))
        return p[0] if p else None
    return None


def price_statistics(con: sqlite3.Connection, item_id: str | None = None, q: str | None = None,
                     category: str | None = None, price_type: str | None = None,
                     scope: str | None = None, territory: str | None = None,
                     limit: int = 100) -> dict:
    if q and not item_id:
        res = list_items(con, q=q, limit=1)
        if res["data"]:
            item_id = res["data"][0]["id"]
    w, params = _stat_filters(item_id, category, price_type, scope, territory)
    rows = [dict(r) for r in con.execute(
        f"""SELECT s.*, i.name AS item_name, i.family, i.unit AS item_unit
            FROM price_statistics s JOIN items i ON i.id = s.item_id {w}
            ORDER BY (s.scope='nacional') DESC, s.n_obs DESC LIMIT ?""",
        params + [max(1, min(limit, 500))]).fetchall()]
    for r in rows:
        r["territory_name"] = _territory_name(r["scope"], r["territory_code"])
        r["warnings"] = _warnings(r)
        r["price_type_label"] = PRICE_TYPE_LABEL.get(r["price_type"])
        r["evidence_label"] = EVIDENCE_LABEL.get(r["evidence_category"])
    return {
        "data": rows,
        "meta": {
            "generated_at": _now(),
            "item_id": item_id,
            "filtros": {"category": category, "price_type": price_type, "scope": scope, "territory": territory},
            "unidades": "EUR por unidad del concepto (ver item.unit)",
            "advertencia": "Categorías: E=proyecto, D=reconstruido estimado. No mezclar como si fueran iguales.",
            "limitaciones": ["Muestra insuficiente si n_obs<3 o n_contracts<2 (se marca en warnings)."],
        },
    }


def _warnings(r: dict) -> list[str]:
    w = []
    if (r.get("n_obs") or 0) < MIN_OBS:
        w.append("muestra_insuficiente (n_obs<3)")
    if (r.get("n_contracts") or 0) < MIN_CONTRACTS:
        w.append("un_solo_proyecto (n_contracts<2)")
    if r.get("evidence_category") == "D":
        w.append("estimacion_por_baja_global: no es un precio observado")
    return w


def price_observations(con: sqlite3.Connection, item_id: str | None = None, contract_id: str | None = None,
                       category: str | None = None, price_type: str | None = None,
                       province: str | None = None, ccaa: str | None = None,
                       year_from: str | None = None, year_to: str | None = None,
                       limit: int = 50, offset: int = 0) -> dict:
    where, params = [], []
    if item_id:
        where.append("o.item_id = ?")
        params.append(item_id)
    if contract_id:
        where.append("o.contract_id = ?")
        params.append(contract_id)
    if category:
        where.append("o.evidence_category = ?")
        params.append(category.upper())
    if price_type:
        where.append("o.price_type = ?")
        params.append(price_type)
    if province:
        where.append("c.province_code = ?")
        params.append(province.zfill(2))
    if ccaa:
        where.append("c.ccaa_code = ?")
        params.append(ccaa.zfill(2))
    if year_from:
        where.append("substr(COALESCE(o.economic_date, c.published_at, ''),1,4) >= ?")
        params.append(str(year_from))
    if year_to:
        where.append("substr(COALESCE(o.economic_date, c.published_at, ''),1,4) <= ?")
        params.append(str(year_to))
    w = (" WHERE " + " AND ".join(where)) if where else ""
    sql = f"""
      SELECT o.id, o.item_id, i.name AS item_name, i.unit, o.price, o.quantity, o.price_type,
             o.evidence_category, o.confidence, o.method, o.economic_date, o.validation_status,
             o.contract_id, c.title AS contract_title, c.buyer_name, c.province_code, c.ccaa_code,
             c.award_date, c.award_coefficient, o.document_id, d.url AS document_url, d.title AS document_title
      FROM price_observations o
      JOIN contracts c ON c.id = o.contract_id
      LEFT JOIN items i ON i.id = o.item_id
      LEFT JOIN documents d ON d.id = o.document_id
      {w}
      ORDER BY o.economic_date DESC, o.id DESC LIMIT ? OFFSET ?
    """
    rows = [dict(r) for r in con.execute(sql, params + [max(1, min(limit, 500)), max(0, offset)]).fetchall()]
    total = con.execute(
        f"SELECT COUNT(*) FROM price_observations o JOIN contracts c ON c.id=o.contract_id {w}", params
    ).fetchone()[0]
    return {
        "data": rows, "total": total, "limit": limit, "offset": offset,
        "meta": {
            "generated_at": _now(),
            "filtros": {"item_id": item_id, "contract_id": contract_id, "category": category,
                        "price_type": price_type, "province": province, "ccaa": ccaa,
                        "year_from": year_from, "year_to": year_to},
            "price_types": PRICE_TYPE_LABEL, "evidence_categories": EVIDENCE_LABEL,
            "trazabilidad": "Cada observación apunta a contract_id, document_id y (vía /evidence/{id}) a su raw_item.",
        },
    }


def price_history(con: sqlite3.Connection, item_id: str, granularity: str = "year",
                  category: str | None = None, price_type: str | None = None,
                  scope: str | None = None, territory: str | None = None) -> dict:
    where = ["o.item_id = ?"]
    params: list = [item_id]
    if category:
        where.append("o.evidence_category = ?")
        params.append(category.upper())
    if price_type:
        where.append("o.price_type = ?")
        params.append(price_type)
    if scope == "ccaa" and territory:
        where.append("c.ccaa_code = ?")
        params.append(territory.zfill(2))
    elif scope == "provincia" and territory:
        where.append("c.province_code = ?")
        params.append(territory.zfill(2))
    rows = con.execute(
        f"""SELECT COALESCE(o.economic_date, c.published_at) AS fecha, o.price, o.quantity,
                   o.evidence_category, o.price_type, o.contract_id
            FROM price_observations o JOIN contracts c ON c.id=o.contract_id
            WHERE {' AND '.join(where)}""", params).fetchall()
    groups: dict[str, dict] = {}
    for r in rows:
        f = (r["fecha"] or "")[:10]
        if not f:
            continue
        if granularity == "month":
            period = f[:7]
        elif granularity == "quarter":
            y, m = f[:4], int(f[5:7] or 1)
            period = f"{y}-Q{(m - 1) // 3 + 1}"
        else:
            period = f[:4]
        g = groups.setdefault(period, {"prices": [], "contracts": set()})
        g["prices"].append(r["price"])
        g["contracts"].add(r["contract_id"])
    from workers.statistics import _percentile
    data = []
    for period in sorted(groups):
        prices = sorted(groups[period]["prices"])
        data.append({
            "period": period, "n_obs": len(prices), "n_contracts": len(groups[period]["contracts"]),
            "median": _percentile(prices, 0.5), "p25": _percentile(prices, 0.25),
            "p75": _percentile(prices, 0.75), "min": prices[0], "max": prices[-1],
        })
    return {
        "data": data,
        "meta": {
            "generated_at": _now(), "item_id": item_id, "granularity": granularity,
            "filtros": {"category": category, "price_type": price_type, "scope": scope, "territory": territory},
            "advertencia": "Serie de precios nominales; no deflactada. La fecha económica es la del presupuesto "
                           "(BC3) o la publicación.",
        },
    }


def price_geography(con: sqlite3.Connection, item_id: str, level: str = "ccaa",
                    category: str | None = None, price_type: str | None = None) -> dict:
    scope = "provincia" if level == "provincia" else "ccaa"
    w, params = _stat_filters(item_id, category, price_type, scope, None)
    rows = [dict(r) for r in con.execute(
        f"SELECT * FROM price_statistics s {w} ORDER BY n_obs DESC", params).fetchall()]
    for r in rows:
        r["territory_name"] = _territory_name(r["scope"], r["territory_code"])
        r["warnings"] = _warnings(r)
    return {
        "data": rows,
        "meta": {
            "generated_at": _now(), "item_id": item_id, "nivel": level,
            "advertencia": "Solo se muestran territorios con observaciones; no se interpola ni se rellena.",
            "limitaciones": ["Los códigos son INE de 2 dígitos; las obras con localización múltiple se cuentan en cada territorio."],
        },
    }


# --------------------------------------------------------------------------- proyectos

def search_projects(con: sqlite3.Connection, q: str | None = None, province: str | None = None,
                    ccaa: str | None = None, year: str | None = None, status: str | None = None,
                    min_budget: float | None = None, max_budget: float | None = None,
                    only_construction: bool = True, limit: int = 30, offset: int = 0) -> dict:
    where, params = [], []
    if only_construction:
        where.append("c.is_construction = 1")
    if q:
        where.append("(c.title LIKE ? OR c.buyer_name LIKE ? OR c.folder_id LIKE ?)")
        params += [_like(q), _like(q), _like(q)]
    if province:
        where.append("c.province_code = ?")
        params.append(province.zfill(2))
    if ccaa:
        where.append("c.ccaa_code = ?")
        params.append(ccaa.zfill(2))
    if year:
        where.append("substr(COALESCE(c.published_at,''),1,4) = ?")
        params.append(str(year))
    if status:
        where.append("c.status = ?")
        params.append(status)
    if min_budget is not None:
        where.append("c.budget_amount >= ?")
        params.append(min_budget)
    if max_budget is not None:
        where.append("c.budget_amount <= ?")
        params.append(max_budget)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    rows = [dict(r) for r in con.execute(
        f"""SELECT c.id, c.folder_id, c.title, c.status, c.contract_type, c.budget_amount, c.award_amount,
                   c.award_date, c.award_coefficient, c.province_code, c.ccaa_code, c.published_at,
                   c.buyer_name, c.url, c.cpv_main,
                   (SELECT COUNT(*) FROM documents d WHERE d.contract_id=c.id) AS n_docs,
                   (SELECT COUNT(*) FROM price_observations o WHERE o.contract_id=c.id) AS n_obs
            FROM contracts c {w}
            ORDER BY c.budget_amount DESC NULLS LAST, c.published_at DESC LIMIT ? OFFSET ?""",
        params + [max(1, min(limit, 200)), max(0, offset)]).fetchall()]
    for r in rows:
        r["province_name"] = PROVINCIAS.get((r["province_code"] or "").zfill(2), (None,))[0]
    total = con.execute(f"SELECT COUNT(*) FROM contracts c {w}", params).fetchone()[0]
    return {
        "data": rows, "total": total, "limit": limit, "offset": offset,
        "meta": {"generated_at": _now(),
                 "filtros": {"q": q, "province": province, "ccaa": ccaa, "year": year, "status": status,
                             "min_budget": min_budget, "max_budget": max_budget,
                             "only_construction": only_construction},
                 "limitaciones": ["Solo expedientes con TypeCode=obras o CPV 45/44/71."]},
    }


def contract_detail(con: sqlite3.Connection, contract_id: str) -> dict | None:
    c = con.execute("SELECT * FROM contracts WHERE id=?", (contract_id,)).fetchone()
    if c is None:
        return None
    c = dict(c)
    c.pop("raw_json", None)
    lots = [dict(r) for r in con.execute("SELECT * FROM lots WHERE contract_id=? ORDER BY lot_number", (contract_id,)).fetchall()]
    awards = [dict(r) for r in con.execute(
        """SELECT a.*, co.name AS winner_name_full, co.is_ute
           FROM awards a LEFT JOIN companies co ON co.id=a.winner_id
           WHERE a.contract_id=?""", (contract_id,)).fetchall()]
    docs = [dict(r) for r in con.execute(
        """SELECT id, doc_type, title, url, format, status, size_bytes, sha256, n_pages, extracted_at, fetched_at
           FROM documents WHERE contract_id=? ORDER BY id""", (contract_id,)).fetchall()]
    obs_summary = [dict(r) for r in con.execute(
        """SELECT evidence_category, price_type, COUNT(*) AS n, MIN(price) AS min, MAX(price) AS max
           FROM price_observations WHERE contract_id=? GROUP BY 1,2""", (contract_id,)).fetchall()]
    items = [dict(r) for r in con.execute(
        """SELECT r.id, r.chapter_code, r.chapter_title, r.code, r.description, r.unit, r.quantity,
                  r.unit_price, r.economic_date, n.item_id, i.name AS item_name, i.family
           FROM raw_items r LEFT JOIN normalized_items n ON n.raw_item_id=r.id
           LEFT JOIN items i ON i.id=n.item_id
           WHERE r.contract_id=? ORDER BY r.id LIMIT 500""", (contract_id,)).fetchall()]
    geo = [dict(r) for r in con.execute(
        "SELECT code, level, source, confidence FROM geographic_assignments WHERE contract_id=?", (contract_id,)).fetchall()]
    return {
        "contract": c, "lots": lots, "awards": awards, "documents": docs,
        "observations_summary": obs_summary, "items": items, "geography": geo,
        "meta": {"generated_at": _now(),
                 "aviso": "award_coefficient = importe adjudicado / presupuesto de licitación (sin IVA), "
                          "solo cuando el alcance es comparable."},
    }


# --------------------------------------------------------------------------- empresas y organismos

def list_companies(con: sqlite3.Connection, q: str | None = None, limit: int = 30, offset: int = 0) -> dict:
    where, params = [], []
    if q:
        where.append("(co.name LIKE ? OR co.nif LIKE ? OR co.normalized_name LIKE ?)")
        params += [_like(q), _like(q), _like(q)]
    w = (" WHERE " + " AND ".join(where)) if where else ""
    rows = [dict(r) for r in con.execute(
        f"""SELECT co.id, co.name, co.nif, co.is_ute,
                   COUNT(a.id) AS n_awards, SUM(a.amount) AS total_awarded,
                   AVG(CASE WHEN c.award_coefficient IS NOT NULL THEN c.award_coefficient END) AS avg_coefficient
            FROM companies co
            LEFT JOIN awards a ON a.winner_id = co.id
            LEFT JOIN contracts c ON c.id = a.contract_id
            {w}
            GROUP BY co.id ORDER BY total_awarded DESC NULLS LAST LIMIT ? OFFSET ?""",
        params + [max(1, min(limit, 200)), max(0, offset)]).fetchall()]
    total = con.execute(f"SELECT COUNT(*) FROM companies co {w}", params).fetchone()[0]
    return {"data": rows, "total": total, "limit": limit, "offset": offset,
            "meta": {"generated_at": _now(), "filtros": {"q": q}}}


def company_profile(con: sqlite3.Connection, company_id: str) -> dict | None:
    c = con.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
    if c is None:
        c = con.execute("SELECT * FROM companies WHERE nif=? OR normalized_name LIKE ?",
                        (company_id, _like(company_id))).fetchone()
    if c is None:
        return None
    c = dict(c)
    agg = dict(con.execute(
        """SELECT COUNT(*) AS n_awards, SUM(a.amount) AS total_awarded,
                  AVG(c.award_coefficient) AS avg_coefficient,
                  COUNT(DISTINCT a.contract_id) AS n_contracts
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE a.winner_id=?""",
        (c["id"],)).fetchone())
    by_year = [dict(r) for r in con.execute(
        """SELECT substr(COALESCE(a.award_date, c.published_at),1,4) AS year, COUNT(*) AS n, SUM(a.amount) AS amount
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE a.winner_id=? GROUP BY 1 ORDER BY 1""",
        (c["id"],)).fetchall()]
    by_prov = [dict(r) for r in con.execute(
        """SELECT COALESCE(c.province_code,'') AS province_code, COUNT(*) AS n, SUM(a.amount) AS amount
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE a.winner_id=? GROUP BY 1 ORDER BY amount DESC""",
        (c["id"],)).fetchall()]
    for p in by_prov:
        p["province_name"] = PROVINCIAS.get(p["province_code"].zfill(2), (None,))[0] if p["province_code"] else None
    recent = [dict(r) for r in con.execute(
        """SELECT a.contract_id, a.lot_number, a.amount, a.award_date, c.title, c.budget_amount,
                  c.award_coefficient, c.province_code, c.status
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE a.winner_id=?
           ORDER BY a.award_date DESC, a.amount DESC LIMIT 30""", (c["id"],)).fetchall()]
    by_cpv = [dict(r) for r in con.execute(
        """SELECT substr(c.cpv_main,1,2) AS cpv2, COUNT(*) AS n, SUM(a.amount) AS amount
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE a.winner_id=? GROUP BY 1 ORDER BY amount DESC LIMIT 10""",
        (c["id"],)).fetchall()]
    return {"company": c, "summary": agg, "by_year": by_year, "by_province": by_prov,
            "by_cpv2": by_cpv, "recent_awards": recent,
            "meta": {"generated_at": _now(),
                     "advertencias": [
                         "En contratos adjudicados a UTE el importe no se reparte entre empresas: no se atribuye a cada socio.",
                         "Los coeficientes son baja global del contrato, no margen ni coste interno.",
                     ],
                     "limitaciones": ["Datos derivados únicamente de anuncios PLACSP; puede haber cambios de denominación social."]}}


def list_authorities(con: sqlite3.Connection, q: str | None = None, limit: int = 30, offset: int = 0) -> dict:
    where, params = [], []
    if q:
        where.append("(b.name LIKE ? OR b.nif LIKE ?)")
        params += [_like(q), _like(q)]
    w = (" WHERE " + " AND ".join(where)) if where else ""
    rows = [dict(r) for r in con.execute(
        f"""SELECT b.id, b.name, b.nif, b.level, b.city, b.province_code,
                   COUNT(c.id) AS n_contracts, SUM(c.budget_amount) AS total_budget,
                   SUM(c.award_amount) AS total_awarded, AVG(c.award_coefficient) AS avg_coefficient
            FROM contracting_authorities b LEFT JOIN contracts c ON c.buyer_id=b.id
            {w} GROUP BY b.id ORDER BY n_contracts DESC LIMIT ? OFFSET ?""",
        params + [max(1, min(limit, 200)), max(0, offset)]).fetchall()]
    total = con.execute(f"SELECT COUNT(*) FROM contracting_authorities b {w}", params).fetchone()[0]
    return {"data": rows, "total": total, "limit": limit, "offset": offset,
            "meta": {"generated_at": _now(), "filtros": {"q": q}}}


def authority_profile(con: sqlite3.Connection, authority_id: str) -> dict | None:
    b = con.execute("SELECT * FROM contracting_authorities WHERE id=?", (authority_id,)).fetchone()
    if b is None:
        b = con.execute("SELECT * FROM contracting_authorities WHERE nif=? OR name LIKE ?",
                        (authority_id, _like(authority_id))).fetchone()
    if b is None:
        return None
    b = dict(b)
    b["province_name"] = PROVINCIAS.get((b.get("province_code") or "").zfill(2), (None,))[0] if b.get("province_code") else None
    agg = dict(con.execute(
        """SELECT COUNT(*) AS n_contracts, SUM(budget_amount) AS total_budget, SUM(award_amount) AS total_awarded,
                  AVG(award_coefficient) AS avg_coefficient,
                  SUM(CASE WHEN award_amount IS NOT NULL THEN 1 ELSE 0 END) AS n_awarded
           FROM contracts WHERE buyer_id=?""", (b["id"],)).fetchone())
    by_year = [dict(r) for r in con.execute(
        """SELECT substr(COALESCE(published_at,''),1,4) AS year, COUNT(*) AS n, SUM(budget_amount) AS budget,
                  SUM(award_amount) AS awarded FROM contracts WHERE buyer_id=? GROUP BY 1 ORDER BY 1""",
        (b["id"],)).fetchall()]
    by_family = [dict(r) for r in con.execute(
        """SELECT i.family, COUNT(*) AS n, AVG(o.price) AS avg_price
           FROM price_observations o JOIN normalized_items n ON n.raw_item_id=o.raw_item_id
           JOIN items i ON i.id=n.item_id
           WHERE o.contract_id IN (SELECT id FROM contracts WHERE buyer_id=?)
           GROUP BY 1 ORDER BY n DESC LIMIT 12""", (b["id"],)).fetchall()]
    recent = [dict(r) for r in con.execute(
        """SELECT id, folder_id, title, status, budget_amount, award_amount, award_coefficient,
                  award_date, province_code, cpv_main
           FROM contracts WHERE buyer_id=? ORDER BY COALESCE(published_at,'') DESC LIMIT 30""",
        (b["id"],)).fetchall()]
    winners = [dict(r) for r in con.execute(
        """SELECT a.winner_name, COUNT(*) AS n, SUM(a.amount) AS amount
           FROM awards a JOIN contracts c ON c.id=a.contract_id WHERE c.buyer_id=?
           GROUP BY a.winner_name ORDER BY amount DESC LIMIT 15""", (b["id"],)).fetchall()]
    return {"authority": b, "summary": agg, "by_year": by_year, "by_family": by_family,
            "recent_contracts": recent, "top_winners": winners,
            "meta": {"generated_at": _now(),
                     "advertencias": ["Las diferencias de precio entre organismos pueden deberse a alcance, "
                                      "tipología o entorno; no son evidencia de irregularidad."]}}


# --------------------------------------------------------------------------- cobertura, calidad, fuentes

def coverage(con: sqlite3.Connection) -> dict:
    by_year = [dict(r) for r in con.execute(
        """SELECT substr(COALESCE(published_at,''),1,4) AS year, COUNT(*) AS n,
                  SUM(CASE WHEN award_amount IS NOT NULL THEN 1 ELSE 0 END) AS awarded,
                  SUM(CASE WHEN is_construction=1 THEN 1 ELSE 0 END) AS construction
           FROM contracts GROUP BY 1 ORDER BY 1""").fetchall()]
    by_prov = [dict(r) for r in con.execute(
        """SELECT province_code, COUNT(*) AS n, SUM(is_construction) AS construction
           FROM contracts GROUP BY 1 ORDER BY n DESC""").fetchall()]
    for p in by_prov:
        p["province_name"] = PROVINCIAS.get((p["province_code"] or "").zfill(2), (None,))[0] if p.get("province_code") else None
    docs = [dict(r) for r in con.execute(
        "SELECT format, status, COUNT(*) AS n FROM documents GROUP BY 1,2 ORDER BY n DESC").fetchall()]
    extraction = dict(con.execute(
        """SELECT (SELECT COUNT(*) FROM documents WHERE status='ok') AS docs_ok,
                  (SELECT COUNT(*) FROM documents WHERE status='ok' AND format IN ('bc3','zip','rar')) AS docs_contenedores,
                  (SELECT COUNT(DISTINCT document_id) FROM extraction_runs WHERE status='ok') AS docs_extraidos,
                  (SELECT COUNT(*) FROM raw_items) AS raw_items,
                  (SELECT COUNT(*) FROM price_observations) AS observaciones,
                  (SELECT COUNT(DISTINCT contract_id) FROM price_observations) AS contratos_con_precios
        """).fetchone())
    return {"by_year": by_year, "by_province": by_prov, "documents": docs, "extraction": extraction,
            "meta": {"generated_at": _now(),
                     "aviso": "Cobertura = expedientes descubiertos en PLACSP. No equivale a expedientes con precios extraídos.",
                     "denominador": "Nº de expedientes publicados en PLACSP (feed sindicado) por año."}}


def quality(con: sqlite3.Connection) -> dict:
    checks = [dict(r) for r in con.execute(
        """SELECT check_name, passed, COUNT(*) AS n, MAX(run_at) AS last_run
           FROM quality_checks GROUP BY 1,2 ORDER BY check_name""").fetchall()]
    cats = [dict(r) for r in con.execute(
        """SELECT evidence_category, price_type, COUNT(*) AS n,
                  ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM price_observations), 2) AS pct
           FROM price_observations GROUP BY 1,2 ORDER BY n DESC""").fetchall()]
    errors = [dict(r) for r in con.execute(
        """SELECT source_id, COUNT(*) AS n, MAX(at) AS last_at FROM ingestion_errors GROUP BY 1""").fetchall()]
    low_conf = con.execute("SELECT COUNT(*) FROM items WHERE confidence < 0.5").fetchone()[0]
    total_items = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    return {"checks": checks, "observations_by_category": cats, "errors_by_source": errors,
            "items_total": total_items, "items_low_confidence": low_conf,
            "meta": {"generated_at": _now(),
                     "criterio": "Categorías A-E según METHODOLOGY.md; una estimación D nunca se presenta como observación.",
                     "limitaciones": ["No hay aún conjunto de referencia validado manualmente; precisión no medida."]}}


def list_sources(con: sqlite3.Connection) -> dict:
    rows = [dict(r) for r in con.execute("SELECT * FROM sources ORDER BY priority, id").fetchall()]
    runs = [dict(r) for r in con.execute(
        "SELECT * FROM source_runs ORDER BY id DESC LIMIT 10").fetchall()]
    return {"data": rows, "last_runs": runs, "meta": {"generated_at": _now()}}


def get_evidence(con: sqlite3.Connection, observation_id: int) -> dict | None:
    o = con.execute(
        """SELECT o.*, c.title AS contract_title, c.url AS contract_url, c.folder_id, c.buyer_name,
                  c.published_at, c.award_date
           FROM price_observations o JOIN contracts c ON c.id=o.contract_id WHERE o.id=?""",
        (observation_id,)).fetchone()
    if o is None:
        return None
    o = dict(o)
    raw = con.execute("SELECT * FROM raw_items WHERE id=?", (o["raw_item_id"],)).fetchone()
    doc = con.execute("SELECT * FROM documents WHERE id=?", (o["document_id"],)).fetchone()
    return {
        "observation": o,
        "raw_item": dict(raw) if raw else None,
        "document": {k: doc[k] for k in ("id", "title", "url", "doc_type", "format", "status", "sha256", "size_bytes", "format")} if doc else None,
        "meta": {"generated_at": _now(),
                 "cadena": "observación -> raw_item (BC3 ~C) -> documento -> expediente PLACSP -> fuente",
                 "nota": "El raw_item incluye el fragmento de evidencia textual y el método/versión del extractor."},
    }


def list_families(con: sqlite3.Connection) -> dict:
    rows = [dict(r) for r in con.execute(
        """SELECT i.family, COUNT(DISTINCT i.id) AS n_items, COUNT(o.id) AS n_obs
           FROM items i LEFT JOIN price_observations o ON o.item_id=i.id
           GROUP BY 1 ORDER BY n_obs DESC""").fetchall()]
    for r in rows:
        r["name"] = normalizer.FAMILY_BY_ID.get(r["family"], {}).get("name", r["family"])
    return {"data": rows, "meta": {"generated_at": _now()}}


# --------------------------------------------------------------------------- auditor de presupuestos

def analyze_budget(con: sqlite3.Connection, items: list[dict], filename: str | None = None,
                   sha256: str | None = None, persist: bool = True) -> dict:
    """Compara partidas de un presupuesto con la estadística nacional (categoría E primero, D después).

    items: [{code?, description, unit?, quantity?, unit_price}]
    No alimenta la base pública: solo lee estadísticas.
    """
    out_items = []
    total_impact = 0.0
    matched = 0
    for it in items:
        desc = (it.get("description") or "").strip()
        unit = it.get("unit")
        price = float(it.get("unit_price") or 0)
        qty = float(it.get("quantity") or 0)
        norm = normalizer.normalize_item(desc, unit)
        item_id = norm["item_id"]
        st = con.execute(
            """SELECT * FROM price_statistics
               WHERE item_id=? AND scope='nacional'
                 AND evidence_category='E' AND price_type='project_unit_price'""",
            (item_id,)).fetchone()
        row = {
            "partida": desc, "unidad": norm["unit"] or unit, "cantidad": qty, "precio": price,
            "importe": round(price * qty, 2), "item_id": item_id, "concepto": norm["name"],
            "familia": norm["family"], "confianza_normalizacion": norm["confidence"],
        }
        if st and st["n_obs"] >= 1:
            matched += 1
            med = st["median"]
            diff = (price - med) / med * 100 if med else None
            impact = (price - med) * qty if med is not None else 0.0
            total_impact += impact
            row.update({
                "mediana": med, "p25": st["p25"], "p75": st["p75"],
                "n_obs": st["n_obs"], "n_contracts": st["n_contracts"],
                "diferencia_pct": round(diff, 1) if diff is not None else None,
                "impacto": round(impact, 2),
                "confianza": "alta" if st["n_obs"] >= 10 and st["n_contracts"] >= 5 and norm["confidence"] >= 0.8
                            else ("media" if st["n_obs"] >= 3 else "baja"),
                "advertencias": _warnings(dict(st)),
            })
        else:
            row.update({"mediana": None, "diferencia_pct": None, "impacto": None,
                        "confianza": "sin_comparable", "n_obs": 0,
                        "advertencias": ["sin_comparable_suficiente"]})
        out_items.append(row)

    ranked = sorted([r for r in out_items if r.get("impacto") is not None],
                    key=lambda r: abs(r["impacto"]), reverse=True)
    acc = 0.0
    total_abs = sum(abs(r["impacto"]) for r in ranked)
    for r in ranked:
        acc += abs(r["impacto"])
        r["peso_acumulado_pct"] = round(acc / total_abs * 100, 1) if total_abs else 0
    resumen = {
        "n_partidas": len(out_items), "n_comparables": matched,
        "importe_total": round(sum(r["importe"] for r in out_items), 2),
        "impacto_total": round(total_impact, 2),
        "impacto_absoluto_total": round(total_abs, 2),
        "partidas_sobrevaloradas": sum(1 for r in out_items if (r.get("diferencia_pct") or 0) > 25),
        "partidas_infravaloradas": sum(1 for r in out_items if (r.get("diferencia_pct") or 0) < -25),
        "sin_comparable": sum(1 for r in out_items if r["confianza"] == "sin_comparable"),
    }
    report = {
        "resumen": resumen, "partidas": out_items, "pareto": ranked[:15],
        "meta": {"generated_at": _now(),
                 "metodologia": "Comparación con mediana nacional de precios de proyecto (categoría E) del mismo "
                                "concepto normalizado y unidad. La confianza depende de muestra y normalización.",
                 "advertencias": [
                     "No es una recomendación de precio de oferta: es una referencia histórica con incertidumbre.",
                     "Los precios E son precios de proyecto (sin baja de adjudicación).",
                     "Diferencias de alcance no detectadas por el normalizador pueden inflar la diferencia.",
                 ],
                 "privacidad": "El presupuesto analizado no se incorpora a la base pública ni se comparte."},
    }
    if persist:
        cur = con.execute(
            """INSERT INTO budget_analyses(filename, sha256, total_items, matched_items, summary_json, items_json)
               VALUES(?,?,?,?,?,?)""",
            (filename, sha256, len(out_items), matched, json.dumps(resumen, ensure_ascii=False),
             json.dumps(report["partidas"], ensure_ascii=False)),
        )
        report["id"] = cur.lastrowid
    return report
