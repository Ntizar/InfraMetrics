#!/usr/bin/env python
"""Lote de fichas de detalle (PLACSP) para expedientes con BC3, con hilos.

Fase 1: lee la ficha de detalle de expedientes sin ficha leída, priorizando los que en el
ATOM ya anuncian un documento BC3 (doc_type='presupuesto_bc3' o «bc3» en el título) —
esos son los que más rinden porque el ATOM da URLs bloqueadas por el WAF.
Fase 2: descarga los documentos descubiertos (BC3/mediciones/cuadro/proyecto), extrae,
purga blobs y normaliza.
Fase 3 (final): reconstrucción, estadística y FTS.

Uso:  python scripts/bulk_bc3_scrape.py --detalles 120 --workers 3
      python scripts/bulk_bc3_scrape.py --derivar   # solo reconstrucción+estadística
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from connectors import placsp_detalle  # noqa: E402
from core.db import connect, init_db  # noqa: E402

DOCS_BUSCA = ("presupuesto_bc3", "presupuesto_proyecto", "mediciones", "cuadro_precios", "presupuesto")


def seleccionar(limit: int) -> list[str]:
    con = connect()
    try:
        rows = con.execute(
            """SELECT c.id FROM contracts c
               WHERE c.url IS NOT NULL AND c.is_construction = 1
                 AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.contract_id=c.id AND d.source_key='placsp_detalle')
                 AND EXISTS (SELECT 1 FROM documents b WHERE b.contract_id=c.id
                      AND (b.doc_type='presupuesto_bc3' OR lower(b.title) LIKE '%bc3%' OR lower(b.title) LIKE '%medici%'))
               ORDER BY (c.award_amount IS NOT NULL) DESC, COALESCE(c.budget_amount,0) DESC, c.published_at DESC
               LIMIT ?""", (limit,)).fetchall()
        ids = [r["id"] for r in rows]
        # Fallback: si ya no quedan expedientes con pista BC3 en el ATOM, completar con
        # cualquier expediente de obra sin ficha leída (la ficha «Presupuesto proyecto BC3»
        # aparece en ~47 % de las fichas leídas hasta ahora).
        if len(ids) < limit:
            extra = con.execute(
                """SELECT c.id FROM contracts c
                   WHERE c.url IS NOT NULL AND c.is_construction = 1
                     AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.contract_id=c.id AND d.source_key='placsp_detalle')
                     AND c.id NOT IN (%s)
                   ORDER BY (c.award_amount IS NOT NULL) DESC, COALESCE(c.budget_amount,0) DESC, c.published_at DESC
                   LIMIT ?""" % (",".join("?" * len(ids)) or "NULL"),
                (*ids, limit - len(ids))).fetchall()
            ids += [r["id"] for r in extra]
        return ids
    finally:
        con.close()


def _ficha(cid: str) -> dict:
    from core.http import sesion
    con = connect()
    try:
        s = sesion()
        out = placsp_detalle.descubrir_documentos_contrato(con, cid, s)
        con.commit()
        time.sleep(0.25)
        return out
    except Exception as e:  # noqa: BLE001
        return {"contract_id": cid, "status": "error", "error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        con.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--detalles", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--descargas", type=int, default=0)
    ap.add_argument("--extraer", type=int, default=0)
    ap.add_argument("--derivar", action="store_true", help="solo reconstrucción + estadística + FTS")
    a = ap.parse_args()
    init_db()

    from workers import download, extraction, normalization, reconstruction, statistics

    t0 = time.time()
    resumen = {}

    if a.detalles > 0:
        ids = seleccionar(a.detalles)
        print(json.dumps({"detalle": {"seleccionados": len(ids)}}), flush=True)
        ok = con_bc3 = docs = err = 0
        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(_ficha, cid): cid for cid in ids}
            for n, fut in enumerate(as_completed(futs), 1):
                out = fut.result()
                if out.get("status") == "ok":
                    ok += 1
                    docs += out.get("filas", 0) or 0
                    if out.get("bc3"):
                        con_bc3 += 1
                else:
                    err += 1
                if n % 20 == 0 or n == len(ids):
                    print(json.dumps({"detalle": {"hechos": n, "total": len(ids), "ok": ok, "con_bc3": con_bc3,
                                                  "docs": docs, "err": err, "s": round(time.time() - t0, 1)}}), flush=True)
        resumen["detalle"] = {"intentados": len(ids), "ok": ok, "con_bc3": con_bc3, "docs": docs, "err": err}

    if a.descargas > 0 or a.extraer > 0:
        con = connect()
        try:
            if a.descargas > 0:
                d = download.descargar_pendientes(con, limit=a.descargas, doc_types=list(DOCS_BUSCA))
                con.commit()
                resumen["descarga"] = d
                print(json.dumps({"descarga": d}), flush=True)
            if a.extraer > 0:
                e = extraction.extract_pendientes(con, limit=a.extraer)
                con.commit()
                p = extraction.purgar_blobs_extraidos(con)
                con.commit()
                n = normalization.normalize_pendientes(con)
                con.commit()
                resumen["extraccion"] = e
                resumen["purga"] = p
                resumen["normalizacion"] = n
                print(json.dumps({"extraccion": e, "purga": p, "normalizacion": n}, ensure_ascii=False), flush=True)
        finally:
            con.close()

    if a.derivar:
        con = connect()
        try:
            normalization.sync_fts(con)
            con.commit()
            r = reconstruction.build_reconstructions(con)
            con.commit()
            s = statistics.compute_statistics(con)
            con.commit()
            resumen["reconstruccion"] = r
            resumen["estadistica"] = s
            print(json.dumps({"reconstruccion": r, "estadistica": s}, ensure_ascii=False), flush=True)
        finally:
            con.close()

    print(json.dumps({"fin": resumen, "s": round(time.time() - t0, 1)}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
