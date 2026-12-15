"""Estadística robusta de precios por concepto, ámbito y categoría de evidencia."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from core.util import utcnow


def _percentile(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    k = (n - 1) * q
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def _stats(prices: list[float], weights: list[float | None]) -> dict:
    s = sorted(prices)
    n = len(s)
    mean = sum(s) / n
    if n > 1:
        var = sum((x - mean) ** 2 for x in s) / (n - 1)
        std = math.sqrt(var)
    else:
        std = 0.0
    p25 = _percentile(s, 0.25)
    p75 = _percentile(s, 0.75)
    # media ponderada por cantidad, solo si todas las cantidades son > 0
    wmean = None
    if all(w and w > 0 for w in weights):
        tw = sum(weights)  # type: ignore[arg-type]
        if tw > 0:
            wmean = sum(p * w for p, w in zip(prices, weights)) / tw  # type: ignore[operator]
    return {
        "min": s[0], "p10": _percentile(s, 0.10), "p25": p25, "median": _percentile(s, 0.50),
        "p75": p75, "p90": _percentile(s, 0.90), "max": s[-1], "mean": mean, "std": std,
        "iqr": (p75 - p25) if (p25 is not None and p75 is not None) else None,
        "weighted_mean": wmean,
    }


def _bucket_key(row) -> tuple[str, str, str, str, str]:
    return (row["item_id"], row["scope"], row["territory"] or "", row["evidence_category"], row["price_type"])


def compute_statistics(con) -> dict:
    """Recalcula price_statistics a partir de price_observations (todas las categorías)."""
    rows = con.execute(
        """SELECT o.item_id, o.price, o.quantity, o.evidence_category, o.price_type,
                  o.contract_id, o.province_code, o.ccaa_code, c.buyer_id,
                  (SELECT a.winner_id FROM awards a WHERE a.contract_id = o.contract_id
                     ORDER BY a.amount DESC LIMIT 1) AS winner_id
           FROM price_observations o
           JOIN contracts c ON c.id = o.contract_id
           WHERE o.price IS NOT NULL AND o.price > 0 AND o.validation_status != 'cuarentena'"""
    ).fetchall()

    buckets: dict[tuple[str, str, str, str, str], dict] = {}
    for r in rows:
        scopes = [("nacional", "")]
        if r["ccaa_code"]:
            scopes.append(("ccaa", r["ccaa_code"]))
        if r["province_code"]:
            scopes.append(("provincia", r["province_code"]))
        for scope, terr in scopes:
            key = (r["item_id"], scope, terr, r["evidence_category"], r["price_type"])
            b = buckets.get(key)
            if b is None:
                b = buckets[key] = {"prices": [], "weights": [], "contracts": set(),
                                    "buyers": set(), "winners": set()}
            b["prices"].append(r["price"])
            b["weights"].append(r["quantity"])
            b["contracts"].add(r["contract_id"])
            if r["buyer_id"]:
                b["buyers"].add(r["buyer_id"])
            if r["winner_id"]:
                b["winners"].add(r["winner_id"])

    now = utcnow()
    con.execute("DELETE FROM price_statistics")
    out = 0
    for key, b in buckets.items():
        st = _stats(b["prices"], b["weights"])
        item_id, scope, terr, cat, ptype = key
        con.execute(
            """INSERT INTO price_statistics(item_id, scope, territory_code, evidence_category, price_type,
                   n_obs, n_contracts, n_authorities, n_companies, min, p10, p25, median, p75, p90, max,
                   mean, std, iqr, weighted_mean, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (item_id, scope, terr, cat, ptype, len(b["prices"]), len(b["contracts"]),
             len(b["buyers"]), len(b["winners"]), st["min"], st["p10"], st["p25"], st["median"],
             st["p75"], st["p90"], st["max"], st["mean"], st["std"], st["iqr"], st["weighted_mean"], now),
        )
        out += 1
    con.execute(
        "INSERT INTO audit_events(actor, action, target, details) VALUES(?,?,?,?)",
        ("statistics", "recalcular_estadisticas", "price_statistics", f"filas={out} obs={len(rows)}"),
    )
    return {"observaciones": len(rows), "filas_estadistica": out}
