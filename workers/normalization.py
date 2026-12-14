"""Normalización: raw_items -> normalized_items + items (taxonomía) + price_observations."""
from __future__ import annotations

import json

from core.util import norm_text, utcnow
from taxonomy import normalizer

METHOD = "reglas_v1"


def normalize_pendientes(con, limit: int = 20000) -> dict:
    """Normaliza partidas aún sin normalizar y crea sus observaciones de precio (categoría E)."""
    started = utcnow()
    cur = con.execute(
        "INSERT INTO normalization_runs(started_at, status) VALUES(?,?)", (started, "en_curso"))
    run_id = cur.lastrowid

    rows = con.execute(
        """SELECT r.id, r.description, r.unit, r.unit_price, r.quantity, r.economic_date,
                  r.contract_id, r.document_id, r.extracted_at, r.page_no, r.evidence,
                  c.published_at, c.province_code, c.ccaa_code
           FROM raw_items r
           LEFT JOIN normalized_items n ON n.raw_item_id = r.id
           LEFT JOIN contracts c ON c.id = r.contract_id
           WHERE n.id IS NULL AND r.unit_price IS NOT NULL AND r.unit_price > 0
           ORDER BY r.id LIMIT ?""",
        (limit,),
    ).fetchall()

    normalized = failed = 0
    for r in rows:
        try:
            res = normalizer.normalize_item(r["description"], r["unit"])
            item_id = res["item_id"]
            con.execute(
                """INSERT INTO items(id, code, name, description, family, subfamily, sector, unit,
                       attributes_schema, synonyms, confidence)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET description=COALESCE(NULLIF(items.description,''), excluded.description)""",
                (item_id, res["code"], res["name"], (r["description"] or "")[:500],
                 res["family"], res["subfamily"], res["sector"], res["unit"],
                 json.dumps(sorted((res["attributes"] or {}).keys())),
                 None, res["confidence"]),
            )
            alias = norm_text((r["description"] or "")[:300])
            if alias:
                con.execute(
                    "INSERT OR IGNORE INTO item_aliases(alias_normalized, item_id, source) VALUES(?,?,?)",
                    (alias, item_id, "raw_item"),
                )
            con.execute(
                """INSERT INTO normalized_items(raw_item_id, item_id, unit, method, confidence, attributes_json)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(raw_item_id) DO UPDATE SET item_id=excluded.item_id, unit=excluded.unit,
                     confidence=excluded.confidence, attributes_json=excluded.attributes_json""",
                (r["id"], item_id, res["unit"], res["method"], res["confidence"],
                 json.dumps(res["attributes"], ensure_ascii=False)),
            )
            for k, v in (res["attributes"] or {}).items():
                con.execute(
                    "INSERT OR REPLACE INTO item_attributes(raw_item_id, key, value) VALUES(?,?,?)",
                    (r["id"], k, str(v)),
                )
            amount = r["unit_price"]
            con.execute(
                """INSERT INTO price_observations(raw_item_id, item_id, contract_id, document_id, price_type,
                       evidence_category, price, quantity, unit, economic_date, published_at, extracted_at,
                       method, confidence, validation_status, province_code, ccaa_code)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(raw_item_id, price_type) DO UPDATE SET price=excluded.price,
                     quantity=excluded.quantity, unit=excluded.unit, economic_date=excluded.economic_date,
                     confidence=excluded.confidence, item_id=excluded.item_id""",
                (r["id"], item_id, r["contract_id"], r["document_id"], "project_unit_price", "E",
                 amount, r["quantity"], res["unit"] or r["unit"], r["economic_date"] or r["published_at"],
                 r["published_at"], r["extracted_at"], METHOD, res["confidence"], "valido",
                 r["province_code"], r["ccaa_code"]),
            )
            if r["unit_price"] is not None:
                obs = con.execute(
                    "SELECT id FROM price_observations WHERE raw_item_id=? AND price_type='project_unit_price'",
                    (r["id"],),
                ).fetchone()
                if obs:
                    con.execute("DELETE FROM price_evidence WHERE observation_id=?", (obs["id"],))
                    con.execute(
                        "INSERT INTO price_evidence(observation_id, document_id, page_no, fragment) VALUES(?,?,?,?)",
                        (obs["id"], r["document_id"], r["page_no"], (r["evidence"] or "")[:2000]),
                    )
            normalized += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            con.execute(
                "INSERT INTO ingestion_errors(source_id, url, error) VALUES(?,?,?)",
                ("normalizacion", f"raw_item:{r['id']}", f"{type(e).__name__}: {e}"[:300]),
            )

    con.execute(
        "UPDATE normalization_runs SET finished_at=?, status=?, raw_items=?, normalized=?, failed=? WHERE id=?",
        (utcnow(), "ok" if failed == 0 else "parcial", len(rows), normalized, failed, run_id),
    )
    return {"raw_items": len(rows), "normalized": normalized, "failed": failed, "run_id": run_id}


def sync_fts(con) -> int:
    """Mantiene items_fts al día (reconstrucción completa si hay diferencias)."""
    n_items = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    n_fts = con.execute("SELECT COUNT(*) FROM items_fts").fetchone()[0]
    if n_items == n_fts:
        return 0
    con.execute("DELETE FROM items_fts")
    con.execute(
        """INSERT INTO items_fts(item_id, name, description, family, subfamily, synonyms)
           SELECT id, name, description, family, subfamily, synonyms FROM items"""
    )
    return n_items
