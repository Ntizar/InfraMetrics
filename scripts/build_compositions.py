"""Composición típica de cada concepto (descomposición BC3 ~D): materiales, mano de obra y maquinaria.

Para cada concepto normalizado (`items`) se queda con la forma modal de la descomposición entre sus
expedientes (firma = conjunto de hijos normalizados con su factor y rendimiento), y guarda los
componentes del representante con su precio básico, unidad, tipo y aporte. Escribe `item_compositions`.

Uso: ~/.local/share/infra-venv/bin/python scripts/build_compositions.py
"""
from __future__ import annotations

import collections
import json
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.db import session  # noqa: E402

SQL = """
SELECT n.item_id, r.id AS rid, r.document_id AS doc, d.child_code,
       d.factor, d.rendimiento, c.description, c.unit, c.price, c.kind
FROM normalized_items n
JOIN raw_items r ON r.id = n.raw_item_id
JOIN item_decompositions d ON d.document_id = r.document_id AND d.parent_code = r.code
LEFT JOIN doc_concepts c ON c.document_id = d.document_id AND c.code = d.child_code
ORDER BY n.item_id, r.id, d.id
"""


def nrm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(s.lower().split())[:60]


def finalize(item_id, rids):
    """rids: {rid: [doc, [comp...]]} -> fila de item_compositions o None."""
    sig_docs = collections.defaultdict(set)
    sig_rows = {}
    docs_total = set()
    for rid, (doc, comps) in rids.items():
        good = [c for c in comps if c[0]]
        if not good:
            continue
        docs_total.add(doc)
        sig = tuple(sorted(
            f"{nrm(c[0])[:40]}|{round(c[3] or 1.0, 3)}|{round(c[4] or 1.0, 3)}" for c in good
        ))
        sig_docs[sig].add(doc)
        if sig not in sig_rows or len(good) > len(sig_rows[sig][1]):
            sig_rows[sig] = (doc, good)
    if not sig_docs:
        return None
    sig, docs = max(sig_docs.items(), key=lambda kv: (len(kv[1]), len(kv[0])))
    _doc, comps = sig_rows[sig]
    comps = sorted(comps, key=lambda c: -((c[2] or 0) * (c[3] or 1.0) * (c[4] or 1.0)))
    payload = [
        [c[0][:110], c[1] or "", (round(c[2], 4) if c[2] is not None else None),
         round(c[3] or 1.0, 4), round(c[4] or 1.0, 4), c[5] or ""]
        for c in comps[:8]
    ]
    return (item_id, len(docs), len(docs_total),
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def main() -> None:
    out = []
    item_id = None
    rid = None
    rids = {}
    cur_doc = None
    comps = []

    with session() as con:
        for row in con.execute(SQL):
            iid, r_id, doc = row[0], row[1], row[2]
            if iid != item_id:
                if item_id is not None:
                    if rid is not None:
                        rids[rid] = (cur_doc, comps)
                    r = finalize(item_id, rids)
                    if r:
                        out.append(r)
                item_id = iid
                rid = None
                rids = {}
            if r_id != rid:
                if rid is not None:
                    rids[rid] = (cur_doc, comps)
                rid = r_id
                cur_doc = doc
                comps = []
            comps.append([row[6], row[7], row[8], row[4], row[5], row[9]])
        if item_id is not None:
            if rid is not None:
                rids[rid] = (cur_doc, comps)
            r = finalize(item_id, rids)
            if r:
                out.append(r)

        con.execute("DELETE FROM item_compositions")
        con.executemany(
            "INSERT INTO item_compositions(item_id, n_docs, docs_total, payload) VALUES(?,?,?,?)", out
        )
    total_bytes = sum(len(r[3]) for r in out)
    print(json.dumps({"items_con_composicion": len(out), "bytes_payload": total_bytes,
                      "media_componentes": round(sum(json.loads(r[3]).__len__() for r in out) / max(len(out), 1), 1)}))


if __name__ == "__main__":
    main()
