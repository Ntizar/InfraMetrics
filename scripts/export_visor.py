#!/usr/bin/env python3
"""InfraMetrics — export del dataset del visor (`public/visor.json`).

Formato compacto pensado para calcular en el navegador: una fila por observación
(`obs`) con índices a catálogos (items, provincias, años, categorías, contratos).
El visor (`public/index.html`) hace búsqueda y estadística sobre estos arrays.

Uso:
    ~/.local/share/infra-venv/bin/python scripts/export_visor.py [--out public/visor.json]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from taxonomy.geography import PROVINCIAS  # noqa: E402

DB = Path("/home/nan/data/inframetrics/inframetrics.db")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "public" / "visor.json"))
    ap.add_argument("--comps-out", default="")
    ap.add_argument("--db", default=str(DB))
    args = ap.parse_args()

    con = sqlite3.connect(args.db)
    cur = con.cursor()

    prov_nombre = {str(k).zfill(2): (v[0] if isinstance(v, (tuple, list)) else v) for k, v in PROVINCIAS.items()}

    # ---- catálogos -------------------------------------------------------
    # items con al menos 1 observación
    items = cur.execute("""
        SELECT i.id, i.code, i.name, i.family, i.unit
        FROM items i
        WHERE i.id IN (SELECT DISTINCT item_id FROM price_observations)
        ORDER BY i.id
    """).fetchall()
    item_idx = {r[0]: n for n, r in enumerate(items)}

    # composición típica (BC3 ~D) por concepto: [n_sig, n_docs, [[desc, ud, precio, factor, rend, tipo], ...]]
    composiciones: dict = {}
    for iid, n_docs, docs_total, payload in cur.execute(
            "SELECT item_id, n_docs, docs_total, payload FROM item_compositions"):
        ix = item_idx.get(iid)
        if ix is None:
            continue
        try:
            composiciones[str(ix)] = [n_docs, docs_total, json.loads(payload)]
        except Exception:
            continue
    familias = sorted({r[3] for r in items if r[3]})
    fam_idx = {f: n for n, f in enumerate(familias)}
    unidades = sorted({r[4] or "" for r in items})
    unit_idx = {u: n for n, u in enumerate(unidades)}

    # conceptos "específicos": tienen algún atributo que discrimina el código (HA-25, DN300, AC22…)
    especificos = {r[0] for r in cur.execute("""
        SELECT DISTINCT n.item_id FROM normalized_items n
        JOIN item_attributes a ON a.raw_item_id = n.raw_item_id
        WHERE a.key IN ('resistencia','dn_mm','pn','sdr','tipo','diametro_mm','formato',
                        'mezcla','espesor_cm','tipo_riego','elemento','subtipo')
    """).fetchall()}

    provs = cur.execute("""
        SELECT DISTINCT province_code FROM price_observations
        WHERE province_code IS NOT NULL AND province_code != ''
        ORDER BY 1
    """).fetchall()
    prov_codes = [""] + [r[0] for r in provs]
    prov_i = {c: n for n, c in enumerate(prov_codes)}
    provincias = [["", "Sin provincia"]] + [[c, prov_nombre.get(c, c)] for c in prov_codes[1:]]

    anios = [r[0] for r in cur.execute("""
        SELECT DISTINCT substr(economic_date, 1, 4) FROM price_observations
        WHERE economic_date IS NOT NULL AND economic_date != ''
        ORDER BY 1
    """).fetchall()]
    anio_i = {y: n for n, y in enumerate(anios)}

    cats = ["E", "D"]
    cat_i = {c: n for n, c in enumerate(cats)}

    # contratos con observaciones
    contratos_rows = cur.execute("""
        SELECT c.id, c.title, c.province_code, substr(c.award_date, 1, 4),
               c.budget_amount, c.award_amount, c.award_date, c.status, c.url
        FROM contracts c
        WHERE c.id IN (SELECT DISTINCT contract_id FROM price_observations)
        ORDER BY c.id
    """).fetchall()
    contract_i = {r[0]: n for n, r in enumerate(contratos_rows)}
    contratos = [[
        r[0], r[1] or "", prov_i.get(r[2] or "", 0),
        anio_i.get(r[3] or "", 0), r[4], r[5], r[6] or "", r[7] or "", r[8] or ""
    ] for r in contratos_rows]

    # documentos que sostienen alguna observación (url al fichero original)
    docs_rows = cur.execute("""
        SELECT d.id, d.title, d.url, d.format
        FROM documents d
        WHERE d.id IN (SELECT DISTINCT document_id FROM price_evidence)
        ORDER BY d.id
    """).fetchall()
    doc_i = {r[0]: n for n, r in enumerate(docs_rows)}
    documentos = [[r[1] or "", r[2] or "", r[3] or ""] for r in docs_rows]

    # ---- observaciones ---------------------------------------------------
    # [itemIdx, price, provIdx, anioIdx, catIdx, contractIdx, docIdx]
    ev_doc: dict = {}
    for obs_id, doc_id in cur.execute("SELECT observation_id, document_id FROM price_evidence"):
        ev_doc.setdefault(obs_id, doc_id)

    obs = []
    for r in cur.execute("""
        SELECT o.id, o.item_id, o.price, o.province_code, substr(o.economic_date, 1, 4),
               o.evidence_category, o.contract_id
        FROM price_observations o
        WHERE o.price IS NOT NULL AND o.item_id IS NOT NULL
        ORDER BY o.id
    """):
        obs.append([
            item_idx[r[1]],
            round(r[2], 4) if isinstance(r[2], float) else r[2],
            prov_i.get(r[3] or "", 0),
            anio_i.get(r[4] or "", 0),
            cat_i.get(r[5], 0),
            contract_i.get(r[6], 0),
            doc_i.get(ev_doc.get(r[0]), -1),
        ])

    # ---- muestra de evidencias (2 por concepto, top 150 por n_obs) ------
    top150 = cur.execute("""
        SELECT item_id FROM price_observations
        GROUP BY item_id ORDER BY count(*) DESC, item_id LIMIT 150
    """).fetchall()
    top_ids = [r[0] for r in top150]
    ph = ",".join("?" for _ in top_ids)
    ev_rows = cur.execute(f"""
        SELECT o.item_id, o.price, e.fragment, o.contract_id, e.document_id, e.page_no
        FROM price_observations o
        JOIN price_evidence e ON e.observation_id = o.id
        WHERE o.item_id IN ({ph}) AND e.fragment IS NOT NULL AND e.fragment != ''
        ORDER BY o.item_id, o.id
    """, top_ids).fetchall()
    por_item = {}
    for iid, price, frag, cid, did, page_no in ev_rows:
        lst = por_item.setdefault(iid, [])
        if len(lst) < 2:
            lst.append([
                item_idx[iid],
                round(price, 4) if isinstance(price, float) else price,
                frag[:400],
                contract_i.get(cid, -1),
                doc_i.get(did, -1),
                page_no,
            ])
    evidencias = [e for iid in top_ids for e in por_item.get(iid, [])]

    # ---- descripción más habitual por concepto (texto del BC3) -----------
    desc_rows = cur.execute("""
        SELECT o.item_id, r.description, count(*) AS n
        FROM price_observations o
        JOIN raw_items r ON r.id = o.raw_item_id
        WHERE r.description IS NOT NULL AND trim(r.description) != ''
        GROUP BY o.item_id, r.description
    """).fetchall()
    top_desc: dict = {}
    n_desc: dict = {}
    for iid, d, n in desc_rows:
        n_desc[iid] = n_desc.get(iid, 0) + 1
        t = top_desc.get(iid)
        if t is None or n > t[1]:
            top_desc[iid] = (d, n)
    def _desc(iid):
        d = top_desc.get(iid, ("", 0))[0]
        return " ".join((d or "").split())[:170]

    # ---- resumen / calidad / metodología ---------------------------------
    resumen = dict(zip(
        ["contratos", "adjudicados", "docs_total", "docs_ok", "raw_items",
         "obs_total", "obs_e", "obs_d", "items", "contratos_con_precios", "stats", "evidencias"],
        cur.execute("""
            SELECT
              (SELECT count(*) FROM contracts),
              (SELECT count(*) FROM contracts WHERE award_amount IS NOT NULL),
              (SELECT count(*) FROM documents),
              (SELECT count(*) FROM documents WHERE status='ok'),
              (SELECT count(*) FROM raw_items),
              (SELECT count(*) FROM price_observations),
              (SELECT count(*) FROM price_observations WHERE evidence_category='E'),
              (SELECT count(*) FROM price_observations WHERE evidence_category='D'),
              (SELECT count(*) FROM items),
              (SELECT count(DISTINCT contract_id) FROM price_observations),
              (SELECT count(*) FROM price_statistics),
              (SELECT count(*) FROM price_evidence)
        """).fetchone()
    ))
    # ---- precio real de venta: baja de adjudicación (award_amount / budget_amount) ----
    def _q(v, q):
        v = sorted(v)
        if not v:
            return None
        k = (len(v) - 1) * q
        f = int(k)
        c = min(f + 1, len(v) - 1)
        return round(v[f] + (v[c] - v[f]) * (k - f), 4)
    _baja = [r[0] for r in cur.execute("""
        SELECT 1.0*award_amount/budget_amount FROM contracts
        WHERE is_construction=1 AND budget_amount>0 AND award_amount>0
          AND 1.0*award_amount/budget_amount BETWEEN 0.3 AND 1.2""").fetchall()]
    _by_year = {}
    for y, rat in cur.execute("""
        SELECT CAST(substr(COALESCE(NULLIF(award_date,''), published_at),1,4) AS INTEGER) y,
               1.0*award_amount/budget_amount
        FROM contracts
        WHERE is_construction=1 AND budget_amount>0 AND award_amount>0
          AND 1.0*award_amount/budget_amount BETWEEN 0.3 AND 1.2
          AND y IS NOT NULL""").fetchall():
        _by_year.setdefault(y, []).append(rat)
    resumen["baja"] = {
        "n": len(_baja),
        "med": _q(_baja, 0.5), "p25": _q(_baja, 0.25), "p75": _q(_baja, 0.75),
        "mean": round(sum(_baja) / len(_baja), 4) if _baja else None,
        "por_anio": [[y, len(v), _q(v, 0.5)] for y, v in sorted(_by_year.items()) if len(v) >= 5],
        "fuente": "award_amount / budget_amount de expedientes de obra de PLACSP con ambos importes",
    }
    calidad = {
        "categorias": [
            {"evidence_category": r[0], "price_type": r[1], "n": r[2]}
            for r in cur.execute("""
                SELECT evidence_category, price_type, count(*)
                FROM price_observations GROUP BY 1, 2 ORDER BY 3 DESC
            """).fetchall()
        ],
        "items_baja_confianza": cur.execute(
            "SELECT count(*) FROM items WHERE confidence < 0.5").fetchone()[0],
        "items": cur.execute("SELECT count(*) FROM items").fetchone()[0],
    }
    metodologia = {
        "evidencias": [
            {"cat": "E", "significado": "Precio de proyecto (BC3 de licitación)", "n": resumen["obs_e"]},
            {"cat": "D", "significado": "Estimado por baja global del contrato (no observado)", "n": resumen["obs_d"]},
            {"cat": "A", "significado": "Certificado / liquidado (obra certificada)", "n": None},
            {"cat": "B", "significado": "Contractual u ofertado (adjudicación con unitarios)", "n": None},
            {"cat": "C", "significado": "Documentado en memoria de calidades", "n": None},
        ],
        "umbrales": {"min_obs": 3, "min_contracts": 2, "confianza_baja": 0.5},
    }

    out = {
        "generado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "resumen": resumen,
        "calidad": calidad,
        "metodologia": metodologia,
        "familias": familias,
        "unidades": unidades,
        "provincias": provincias,
        "anios": anios,
        "cats": cats,
        "items": [[r[1] or "", r[2] or "", fam_idx.get(r[3], 0), unit_idx.get(r[4] or "", 0),
                   1 if r[0] in especificos else 0, _desc(r[0]), n_desc.get(r[0], 0)] for r in items],
        "obs": obs,
        "contratos": contratos,
        "documentos": documentos,
        "evidencias": evidencias,
    }
    blob = json.dumps(out, separators=(",", ":"), ensure_ascii=False)
    Path(args.out).write_text(blob, encoding="utf-8")
    # composiciones aparte: el visor las pide solo al abrir una ficha (no engorda el JSON principal)
    cblob = json.dumps(composiciones, separators=(",", ":"), ensure_ascii=False)
    comps_path = Path(args.comps_out) if args.comps_out else (Path(args.out).parent / "composiciones.json")
    comps_path.write_text(cblob, encoding="utf-8")
    print(f"composiciones.json: {len(cblob):,} bytes · {len(composiciones):,} conceptos con desglose")
    print(f"visor.json: {len(blob):,} bytes · items {len(items):,} · obs {len(obs):,} · "
          f"contratos {len(contratos)} · evidencias {len(evidencias)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
