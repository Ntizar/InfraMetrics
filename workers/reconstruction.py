"""Reconstrucción de precios contractuales (categoría D: estimación por baja global).

Regla: solo si existe coeficiente adjudicación/licitación con alcance comparable
(ya verificado en discovery) y >= 0.35. Se aplica a todas las partidas del proyecto
como hipótesis de baja uniforme, y se etiqueta D (estimado, baja global no acreditada).
Nunca se mezcla con la categoría E (precio de proyecto).
"""
from __future__ import annotations

from core.util import utcnow

METHOD = "baja_global_uniforme_v1"


def build_reconstructions(con, limit: int | None = None) -> dict:
    q = """SELECT c.id AS contract_id, c.award_coefficient, c.award_date, c.budget_amount, c.award_amount
           FROM contracts c WHERE c.award_coefficient IS NOT NULL AND c.award_coefficient > 0"""
    if limit:
        q += f" LIMIT {int(limit)}"
    contracts = con.execute(q).fetchall()
    n_created = n_updated = 0
    for c in contracts:
        coef = c["award_coefficient"]
        rows = con.execute(
            """SELECT o.raw_item_id, o.item_id, o.document_id, o.price, o.quantity, o.unit, o.economic_date,
                      o.extracted_at
               FROM price_observations o
               WHERE o.contract_id=? AND o.price_type='project_unit_price'""",
            (c["contract_id"],),
        ).fetchall()
        for r in rows:
            fecha = c["award_date"] or r["economic_date"]
            new_price = round((r["price"] or 0) * coef, 4)
            cur = con.execute(
                """INSERT INTO price_observations(raw_item_id, item_id, contract_id, document_id, price_type,
                       evidence_category, price, quantity, unit, economic_date, published_at, extracted_at,
                       method, confidence, validation_status)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(raw_item_id, price_type) DO UPDATE SET price=excluded.price,
                     economic_date=excluded.economic_date, confidence=excluded.confidence,
                     validation_status='estimado'""",
                (r["raw_item_id"], r["item_id"], c["contract_id"], r["document_id"],
                 "contractual_reconstructed", "D", new_price, r["quantity"], r["unit"], fecha,
                 fecha, utcnow(), METHOD, 0.5, "estimado"),
            )
            if cur.rowcount:
                n_created += 1
    con.execute(
        "INSERT INTO audit_events(actor, action, target, details) VALUES(?,?,?,?)",
        ("reconstruction", "reconstruir_precios", "price_observations",
         f"contratos={len(contracts)} filas={n_created}"),
    )
    return {"contratos": len(contracts), "observaciones": n_created}
