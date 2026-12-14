#!/usr/bin/env python3
"""Exporta el dataset a GitHub: snapshot JSON + web estática autocontenida.

Salida (por defecto, dentro del repo):
  public/index.html    web estática, sin API (los datos van incrustados)
  public/datos.json    dataset completo (para consumo externo)
  public/README.md     qué es y cómo se regenera

Uso:  python scripts/export_publico.py [--out public] [--conceptos 400] [--proyectos 40]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.db import connect  # noqa: E402
from core import queries  # noqa: E402
from taxonomy.geography import PROVINCIAS  # noqa: E402

SIGNIFICADO = {
    "A": "Certificado / liquidado (obra certificada)",
    "B": "Contractual u ofertado (adjudicación con unitarios)",
    "C": "Reconstruido con coeficiente acreditado",
    "D": "Estimado por baja global del contrato (no es observado)",
    "E": "Precio de proyecto (BC3 de licitación)",
}


def _rows(con, sql, params=()):
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def construir(out: Path, n_conceptos: int = 400, n_proyectos: int = 40) -> dict:
    con = connect()
    out.mkdir(parents=True, exist_ok=True)

    # --- resumen
    resumen = {
        "contratos": con.execute("SELECT COUNT(*) FROM contracts").fetchone()[0],
        "adjudicados": con.execute("SELECT COUNT(*) FROM contracts WHERE award_amount IS NOT NULL").fetchone()[0],
        "docs_total": con.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
        "docs_ok": con.execute("SELECT COUNT(*) FROM documents WHERE status='ok'").fetchone()[0],
        "exp_detalles": con.execute("SELECT COUNT(DISTINCT contract_id) FROM documents WHERE source_key='placsp_detalle'").fetchone()[0],
        "raw_items": con.execute("SELECT COUNT(*) FROM raw_items").fetchone()[0],
        "obs_total": con.execute("SELECT COUNT(*) FROM price_observations").fetchone()[0],
        "obs_e": con.execute("SELECT COUNT(*) FROM price_observations WHERE evidence_category='E'").fetchone()[0],
        "obs_d": con.execute("SELECT COUNT(*) FROM price_observations WHERE evidence_category='D'").fetchone()[0],
        "items": con.execute("SELECT COUNT(*) FROM items").fetchone()[0],
        "contratos_con_precios": con.execute("SELECT COUNT(DISTINCT contract_id) FROM price_observations").fetchone()[0],
    }

    # --- conceptos: los que tienen estadística nacional y muestra
    conceptos = []
    for r in con.execute("""
            SELECT i.id, i.code, i.name, i.family, i.unit, s.n_obs, s.n_contracts, s.min, s.p25,
                   s.median, s.p75, s.max, s.mean, s.updated_at
            FROM price_statistics s JOIN items i ON i.id = s.item_id
            WHERE s.scope='nacional' AND s.evidence_category='E' AND s.n_obs >= 2
            ORDER BY s.n_obs DESC, s.median DESC LIMIT ?""", (n_conceptos,)).fetchall():
        conceptos.append(dict(r))
    for c in conceptos:
        c["mediana"] = c.pop("median")

    # --- familias
    fams = []
    for r in _rows(con, """
            SELECT i.family, COUNT(DISTINCT i.id) AS n_items, COUNT(o.id) AS n_obs,
                   (SELECT median FROM price_statistics s2 WHERE s2.item_id = i.id
                     AND s2.scope='nacional' AND s2.evidence_category='E'
                     AND s2.n_obs >= 3 ORDER BY s2.n_obs DESC LIMIT 1) AS mediana
            FROM items i LEFT JOIN price_observations o ON o.item_id = i.id
            GROUP BY 1 ORDER BY n_obs DESC"""):
        fams.append(r)

    # --- proyectos
    proyectos = _rows(con, """
            SELECT c.id, c.folder_id, c.title, c.buyer_name, c.province_code,
                   c.budget_amount, c.award_amount, c.award_coefficient, c.award_date, c.published_at,
                   (SELECT COUNT(*) FROM documents d WHERE d.contract_id=c.id) AS n_docs,
                   (SELECT COUNT(*) FROM price_observations o WHERE o.contract_id=c.id) AS n_obs
            FROM contracts c WHERE c.is_construction=1
            ORDER BY (SELECT COUNT(*) FROM price_observations o WHERE o.contract_id=c.id) DESC,
                     c.budget_amount DESC NULLS LAST LIMIT ?""", (n_proyectos,))
    for p_ in proyectos:
        p_["province_name"] = (PROVINCIAS.get(str(p_["province_code"] or "").zfill(2)) or (p_["province_code"],))[0]

    # --- cobertura
    cobertura = {
        "by_year": _rows(con, """SELECT substr(COALESCE(published_at,''),1,4) AS year, COUNT(*) AS n,
                SUM(CASE WHEN award_amount IS NOT NULL THEN 1 ELSE 0 END) AS awarded
                FROM contracts GROUP BY 1 ORDER BY 1"""),
        "by_province": [{"province_code": r["province_code"], "n": r["n"],
                         "province_name": (PROVINCIAS.get(str(r["province_code"]).zfill(2)) or (r["province_code"],))[0]}
                        for r in _rows(con, """SELECT province_code, COUNT(*) AS n FROM contracts
                        WHERE is_construction=1 AND province_code IS NOT NULL
                        GROUP BY 1 ORDER BY n DESC LIMIT 19""")],
    }

    # --- calidad
    calidad = {
        "categorias": _rows(con, """SELECT evidence_category, price_type, COUNT(*) AS n,
                ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM price_observations),2) AS pct
                FROM price_observations GROUP BY 1,2 ORDER BY n DESC"""),
        "items_total": resumen["items"],
        "items_low_confidence": con.execute("SELECT COUNT(*) FROM items WHERE confidence < 0.5").fetchone()[0],
        "stats": con.execute("SELECT COUNT(*) FROM price_statistics").fetchone()[0],
        "evidencia": con.execute("SELECT COUNT(*) FROM price_evidence").fetchone()[0],
        "docs_ok": resumen["docs_ok"],
        "fichas": resumen["exp_detalles"],
        "checks": con.execute("SELECT COUNT(*) FROM quality_checks").fetchone()[0],
    }

    # --- ejemplo de trazabilidad (la observación más completa con adjudicación)
    ev = con.execute("""
            SELECT o.id, o.price, o.evidence_category, i.name, i.unit,
                   c.title, c.buyer_name, c.budget_amount, c.award_amount, c.award_coefficient,
                   d.url, e.fragment, c.url AS contrato_url
            FROM price_observations o
            JOIN price_evidence e ON e.observation_id = o.id
            JOIN raw_items r ON r.id = o.raw_item_id
            JOIN documents d ON d.id = o.document_id
            JOIN contracts c ON c.id = o.contract_id
            JOIN items i ON i.id = o.item_id
            WHERE o.evidence_category='E' AND c.award_amount IS NOT NULL AND c.budget_amount > 0
            ORDER BY o.id DESC LIMIT 1""").fetchone()
    ejemplo = ""
    if ev:
        ejemplo = (
            f"OBSERVACIÓN #{ev['id']}\n"
            f"  {ev['name']} [{ev['unit']}]  ·  {ev['price']:.2f} €/ud  ·  categoría {ev['evidence_category']}\n"
            f"  EXPEDIENTE: {ev['title'][:110]}\n"
            f"  ORGANISMO: {ev['buyer_name']}  ·  presupuesto {ev['budget_amount']:,.2f} €  ·  "
            f"adjudicación {ev['award_amount']:,.2f} €  ·  coef. {ev['award_coefficient']}\n"
            f"  DOCUMENTO: {ev['url'][:120]}\n"
            f"  FRAGMENTO DE EVIDENCIA:\n    {str(ev['fragment'])[:300]}\n"
            f"  CONTRATO: {ev['contrato_url'][:120]}"
        )

    evidencias = []
    for r in _rows(con, """SELECT evidence_category, COUNT(*) AS n FROM price_observations
                           GROUP BY 1 ORDER BY n DESC"""):
        evidencias.append({"cat": r["evidence_category"], "significado": SIGNIFICADO.get(r["evidence_category"], ""),
                           "n": r["n"]})
    for cat in ("A", "B", "C"):
        if cat not in {e["cat"] for e in evidencias}:
            evidencias.append({"cat": cat, "significado": SIGNIFICADO.get(cat, ""), "n": None})

    limitaciones = (
        "Cobertura en expansión: los expedientes con BC3 extraído aún son una minoría. "
        "Las estadísticas con n<3 o proyectos<2 se marcan como muestra insuficiente. "
        "Faltan precios contractuales (B) y certificados (A): no hay corpus todavía. "
        "PDF de descomposición y OCR sin extraer. Sin indicadores €/km, €/m², €/hab-eq (falta denominador). "
        "Todo en valor nominal (sin deflactar). Ver docs/LIMITACIONES.md en el repo."
    )

    datos = {
        "generado": queries._now().replace("T", " ").replace("Z", "") + " UTC",
        "resumen": resumen,
        "conceptos": conceptos,
        "familias": fams,
        "proyectos": proyectos,
        "cobertura": cobertura,
        "calidad": calidad,
        "metodologia": {
            "evidencias": evidencias,
            "ejemplo": ejemplo,
            "limitaciones": limitaciones,
            "umbrales": {"min_obs": 3, "min_contratos": 2},
            "fuente": "PLACSP (contrataciondelsectorpublico.gob.es) · FIEBDC-3",
        },
    }

    # --- datos.json
    (out / "datos.json").write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")))

    # --- index.html
    plantilla = (ROOT / "scripts" / "plantilla_publico.html").read_text(encoding="utf-8")
    marcador = "/*__DATOS__*/null;"
    if marcador not in plantilla:
        raise SystemExit("plantilla sin marcador /*__DATOS__*/null;")
    blob = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    blob = blob.replace("</", "<\\/")  # seguridad dentro de <script>
    html = plantilla.replace(marcador, blob)
    (out / "index.html").write_text(html, encoding="utf-8")

    (out / "README.md").write_text(f"""# public/ — snapshot estático

Generado el {datos['generado']} por `scripts/export_publico.py`.

- `index.html`: web estática autocontenida (datos incrustados, sin API ni dependencias).
- `datos.json`: el dataset en JSON (resumen, conceptos, familias, proyectos, cobertura, calidad, metodología).

Para regenerar:
```bash
cd ~/Projects/InfraMetrics && python scripts/export_publico.py
```

Publicación: rama `gh-pages` (GitHub Pages) o cualquier hosting estático.
En la VM solo hacen falta temporales: el script no necesita blobs ni documentos descargados.
""", encoding="utf-8")
    con.close()
    return datos


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "public"))
    ap.add_argument("--conceptos", type=int, default=400)
    ap.add_argument("--proyectos", type=int, default=40)
    a = ap.parse_args()
    datos = construir(Path(a.out), a.conceptos, a.proyectos)
    out = Path(a.out)
    print(json.dumps({
        "salida": str(out),
        "index_kb": round((out / "index.html").stat().st_size / 1024, 1),
        "datos_kb": round((out / "datos.json").stat().st_size / 1024, 1),
        "conceptos": len(datos["conceptos"]),
        "familias": len(datos["familias"]),
        "proyectos": len(datos["proyectos"]),
        "obs": datos["resumen"]["obs_total"],
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
