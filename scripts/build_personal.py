#!/usr/bin/env python3
"""Precio de la hora de personal (mano de obra) por categoría profesional.

Fuente: conceptos de tipo mano de obra de los BC3 (`doc_concepts.kind='mano_de_obra'`),
con unidad horaria y precio razonable (1–200 €/h). El título del BC3 («OFICIAL 1ª FONTANERO»,
«PEON ORDINARIO»…) se clasifica en:

- un **rol** (escalafón: aprendiz → peón ordinario → peón especialista → ayudante → especialista
  → oficial 2ª → oficial 1ª → cuadrilla → maquinista → capataz/encargado → técnico →
  ingeniero técnico → ingeniero superior; «sin clasificar» al final), y
- un **gremio** cuando se reconoce (electricista, fontanero, pintor, albañil…).

Salidas:
- `public/personal.json` — lo que pinta el visor en `#/personal`.
- `datos/mano_de_obra.csv` — dataset plano (una fila por línea de mano de obra, con documento,
  contrato, provincia, año y URL del documento).

Los precios son los **precios básicos de mano de obra del BC3** (€/h, sin Seguridad Social ni
pluses); no son una tabla salarial. Categorías deducidas del texto: se conserva el título original.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DB = Path.home() / "data" / "inframetrics" / "inframetrics.db"
OUT_JSON = ROOT / "public" / "personal.json"
OUT_CSV = ROOT / "datos" / "mano_de_obra.csv"

# (id, nombre visible) — el orden de esta lista ES el escalafón que pinta el visor.
ROLES = [
    ("aprendiz", "Aprendiz"),
    ("peon_ordinario", "Peón ordinario"),
    ("peon_especialista", "Peón especialista"),
    ("ayudante", "Ayudante"),
    ("especialista", "Especialista"),
    ("oficial_2", "Oficial 2ª"),
    ("oficial_3", "Oficial 3ª"),
    ("oficial_1", "Oficial 1ª"),
    ("cuadrilla", "Cuadrilla (equipo)"),
    ("maquinista", "Maquinista / Conductor"),
    ("capataz", "Capataz / Encargado"),
    ("tecnico", "Técnico / Topógrafo / Delineante"),
    ("ingeniero_tecnico", "Ingeniero técnico / Aparejador"),
    ("ingeniero", "Ingeniero / Arquitecto superior"),
    ("otros", "Sin clasificar"),
]
ROLE_NAMES = dict(ROLES)
ROLE_ORDER = {k: i for i, (k, _) in enumerate(ROLES)}

GREMIOS = [
    ("Electricista", ("electricista", "electricidad")),
    ("Fontanero / Climatización", ("fontanero", "fontaneria", "calefactor", "climatizacion", "instalador de climatizacion")),
    ("Pintor", ("pintor", "pintura")),
    ("Albañil", ("albanil", "albanileria")),
    ("Carpintero", ("carpintero", "carpinteria")),
    ("Cerrajero", ("cerrajero",)),
    ("Encofrador", ("encofrador",)),
    ("Ferrallista", ("ferrallista",)),
    ("Soldador", ("soldador",)),
    ("Solador / Alicatador", ("solador", "alicatador")),
    ("Cristalero", ("cristalero",)),
    ("Montador", ("montador",)),
    ("Estructurista", ("estructurista",)),
    ("Jardinero", ("jardinero", "jardineria", "podador")),
    ("Impermeabilizante", ("impermeabilizante",)),
    ("Topógrafo", ("topografo", "delineante")),
    ("Maquinista / Conductor", ("maquinista", "conductor", "gruista")),
    ("Seguridad y salud", ("seguridad y salud",)),
    ("Construcción / Obra civil", ("construccion", "obra civil")),
]


def norm_txt(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def rol_de(s: str) -> str:
    """s = descripción normalizada con norm_txt."""
    if "cuadrilla" in s:
        return "cuadrilla"
    if "ingeniero" in s:
        return "ingeniero_tecnico" if any(w in s for w in ("tecnico", "aparejador")) else "ingeniero"
    if "arquitecto" in s:
        return "ingeniero_tecnico" if "tecnico" in s else "ingeniero"
    if any(w in s for w in ("topografo", "delineante", "aparejador")):
        return "tecnico"
    if any(w in s for w in ("capataz", "encargado", "jefe de obra", "jefe de equipo", "jefe de cuadrilla")):
        return "capataz"
    if any(w in s for w in ("maquinista", "conductor", "camionero", "gruista")):
        return "maquinista"
    if "oficial 2" in s or "oficial segunda" in s or "of 2" in s or "2a oficial" in s:
        return "oficial_2"
    if "oficial 3" in s or "oficial tercera" in s or "of 3" in s:
        return "oficial_3"
    if ("oficial 1" in s or "oficial primera" in s or "of 1" in s or "1a oficial" in s
            or "primera oficial" in s or "oficial" in s):
        return "oficial_1"
    if "peon" in s:
        return "peon_especialista" if "especial" in s else "peon_ordinario"
    if "ayudante" in s:
        return "ayudante"
    if "especialista" in s:
        return "especialista"
    if "aprendiz" in s:
        return "aprendiz"
    if "tecnico" in s:
        return "tecnico"
    return "otros"


def gremio_de(s: str) -> str:
    for name, kws in GREMIOS:
        if any(k in s for k in kws):
            return name
    return ""


def pct(vals: list[float], p: float) -> float:
    """Percentil por interpolación lineal (mismo criterio que el resto del proyecto)."""
    v = sorted(vals)
    if not v:
        return 0.0
    k = (len(v) - 1) * p
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def st(vals: list[float]) -> dict:
    return {
        "n": len(vals),
        "med": round(pct(vals, 0.5), 2),
        "p25": round(pct(vals, 0.25), 2),
        "p75": round(pct(vals, 0.75), 2),
        "mn": round(min(vals), 2),
        "mx": round(max(vals), 2),
    }


UNID_H = {"h", "h.", "hr", "hora", "horas"}


def main() -> None:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute("""
        SELECT c.document_id, c.description, c.unit, c.price,
               d.contract_id, d.url AS doc_url,
               k.province_code, COALESCE(NULLIF(k.award_date, ''), k.published_at) AS fecha
        FROM doc_concepts c
        JOIN documents d ON d.id = c.document_id
        LEFT JOIN contracts k ON k.id = d.contract_id
        WHERE c.kind = 'mano_de_obra'
          AND c.price > 1 AND c.price < 200
          AND c.description IS NOT NULL AND TRIM(c.description) <> ''
    """).fetchall()

    data = []
    for r in rows:
        u = (r["unit"] or "").strip().lower().replace(" ", "")
        if u not in UNID_H:
            continue
        s = norm_txt(r["description"])
        if not s:
            continue
        data.append({
            "document_id": r["document_id"],
            "contract_id": r["contract_id"],
            "doc_url": r["doc_url"] or "",
            "provincia": r["province_code"] or "",
            "anio": (r["fecha"] or "")[:4],
            "descripcion": (r["description"] or "").strip(),
            "rol": rol_de(s),
            "gremio": gremio_de(s),
            "unidad": r["unit"] or "",
            "precio": float(r["price"]),
        })

    # --- por rol ---
    por_rol = defaultdict(list)
    docs_rol = defaultdict(set)
    for d in data:
        por_rol[d["rol"]].append(d["precio"])
        docs_rol[d["rol"]].add(d["document_id"])

    # Cuota empresarial a la Seguridad Social 2026 (Orden PJC/297/2026, BOE 31-03-2026;
    # DA 61.ª TRLGSS, RDL 3/2026: tarifa AT/EP CNAE 41/42/43 = 6,70 %). En % sobre base.
    CARGAS = {
        "anio": 2026,
        "fuente": "Orden PJC/297/2026 (BOE 31-03-2026); DA 61.ª TRLGSS (RDL 3/2026) — AT/EP construcción (CNAE 41-43) 6,70 %",
        "conceptos": [
            ["Contingencias comunes", 23.60],
            ["Mecanismo de equidad intergeneracional (MEI)", 0.75],
            ["Desempleo — contrato indefinido", 5.50],
            ["Desempleo — contrato temporal", 6.70],
            ["FOGASA", 0.20],
            ["Formación profesional", 0.60],
            ["AT/EP — construcción (CNAE 41/42/43)", 6.70],
        ],
        "total_indefinido": 37.35,
        "total_temporal": 38.55,
        "factor_indefinido": 1.3735,
        "factor_temporal": 1.3855,
        "pluses": "no incluidos: plus extrasalarial provincial del convenio de construcción 2026 ≈ 3,1 a 6,7 €/día (≈ 0,4 a 0,9 €/h a 8 h/día)",
        "aviso": "se aplica como si el precio básico del BC3 fuese salario bruto horario (lo habitual en FIEBDC-3); si el cuadro ya trae cargas sociales, no lo multipliques",
    }
    roles = []
    for rid, name in ROLES:
        if not por_rol.get(rid):
            continue
        o = {"id": rid, "name": name, "docs": len(docs_rol[rid])}
        o.update(st(por_rol[rid]))
        o["med_ss"] = round(o["med"] * CARGAS["factor_indefinido"], 2)
        o["p25_ss"] = round(o["p25"] * CARGAS["factor_indefinido"], 2)
        o["p75_ss"] = round(o["p75"] * CARGAS["factor_indefinido"], 2)
        roles.append(o)

    # --- por título original (texto normalizado estándar) ---
    por_tit = defaultdict(list)
    tit_meta = {}
    for d in data:
        key = norm_txt(d["descripcion"])
        por_tit[key].append(d["precio"])
        tit_meta.setdefault(key, (d["rol"], d["gremio"], d["descripcion"]))
    titulos = []
    for key, vals in por_tit.items():
        rol, gre, orig = tit_meta[key]
        s = st(vals)
        titulos.append([orig[:160], rol, gre, s["n"], s["med"], s["p25"], s["p75"], s["mn"], s["mx"]])
    titulos.sort(key=lambda x: (-x[3], x[0]))

    # --- evolución por año (solo roles con ≥1 año con datos) ---
    por_anio = defaultdict(lambda: defaultdict(list))
    for d in data:
        if len(d["anio"]) == 4 and d["anio"].isdigit():
            por_anio[d["rol"]][int(d["anio"])].append(d["precio"])
    anios = {}
    for rid, ym in por_anio.items():
        anios[rid] = [[y, len(v), round(pct(v, 0.5), 2)] for y, v in sorted(ym.items()) if len(v) >= 3]

    # --- por gremio (solo donde el título lo nombra) ---
    por_gre = defaultdict(list)
    for d in data:
        if d["gremio"]:
            por_gre[d["gremio"]].append(d["precio"])
    gremios = [{"name": g, **st(v)} for g, v in sorted(por_gre.items(), key=lambda kv: -len(kv[1]))]

    n_docs = len({d["document_id"] for d in data})
    yrs = sorted({d["anio"] for d in data if d["anio"].isdigit()})
    out = {
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_lineas": len(data),
        "n_docs": n_docs,
        "anio_min": yrs[0] if yrs else "",
        "anio_max": yrs[-1] if yrs else "",
        "roles": roles,
        "titulos": titulos,
        "gremios": gremios,
        "por_anio": anios,
        "cargas": CARGAS,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["document_id", "contract_id", "provincia_codigo", "anio", "descripcion", "rol", "gremio", "unidad", "precio_eur_h", "documento_url"])
        for d in sorted(data, key=lambda x: (ROLE_ORDER.get(x["rol"], 99), -x["precio"])):
            w.writerow([d["document_id"], d["contract_id"] or "", d["provincia"], d["anio"], d["descripcion"],
                        ROLE_NAMES.get(d["rol"], d["rol"]), d["gremio"], d["unidad"],
                        f"{d['precio']:.4f}".rstrip("0").rstrip("."), d["doc_url"]])

    print(json.dumps({
        "lineas": len(data), "docs": n_docs, "roles": len(roles), "titulos": len(titulos),
        "json_bytes": OUT_JSON.stat().st_size, "csv_filas": len(data),
        "roles_n": {r["id"]: r["n"] for r in roles},
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
