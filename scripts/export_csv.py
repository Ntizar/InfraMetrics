#!/usr/bin/env python3
"""InfraMetrics — export CSV del dataset completo a `datos/`.

Un CSV por tabla, sin JOINs: la clave es la FK y el diccionario (`datos/README.md`)
explica cada columna. `observaciones.csv` y `evidencias.csv` llevan además los
descriptores de contrato/provincia para que se puedan leer sin la BD.

Uso:
    ~/.local/share/infra-venv/bin/python scripts/export_csv.py [--out datos]

Regenerable: la fuente es la BD; el repo es la copia que sobrevive.
"""
from __future__ import annotations

import argparse
import csv
import io
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from core.db import connect  # noqa: E402
from taxonomy.geography import PROVINCIAS  # noqa: E402

# (tabla, fichero, columnas, nota)
TABLAS = [
    ("contracts", "expedientes.csv", None,
     "Expedientes de licitación (PLACSP). `province_code` 01-52, `ccaa_code` 01-19. "
     "El JSON fuente de cada ficha va en `contratos_raw.csv` (una fila por expediente)."),
    ("documents", "documentos.csv", None,
     "Documentos descargados por expediente. `path` es relativa a `blobs/`."),
    ("raw_items", "partidas_crudas.csv", None,
     "Partidas extraídas de BC3 (una fila por línea de presupuesto)."),
    ("items", "conceptos.csv", None,
     "Catálogo de conceptos canónicos normalizados."),
    ("price_observations", "observaciones.csv", None,
     "Observación de precio: una partida de un documento. `evidence_category` E (certificado/oferta) o D (estimación por baja global)."),
    ("price_evidence", "evidencias.csv", None,
     "Fragmento del documento que acredita cada observación. `document_id` + `page_no` = trazabilidad."),
    ("price_statistics", "estadisticas.csv", None,
     "Estadística agregada concepto × ámbito × evidencia × año (n, mediana, cuartiles, media, IQR, ponderado)."),
    ("awards", "adjudicaciones.csv", None,
     "Adjudicaciones de los expedientes (ganador, importe, fecha)."),
    ("projects", "proyectos.csv", None,
     "Proyectos asociados a expedientes."),
    ("measurements", "mediciones.csv", None,
     "Mediciones (capítulo/línea) de los documentos de medición."),
    ("quality_checks", "calidad_checks.csv", None,
     "Checks de calidad ejecutados por el pipeline."),
]

# Columnas descriptivas extra que se añaden a observaciones.csv y evidencias.csv
DESC_CONTRATO = {
    "contract_status": "Estado del expediente (ADJ, REV, DESC, etc.).",
    "award_date": "Fecha de adjudicación.",
    "budget_amount": "Presupuesto de licitación (€).",
    "award_amount": "Importe de adjudicación (€).",
    "province": "Provincia (nombre, desde `province_code`).",
    "ccaa": "Comunidad autónoma (código 01-19).",
}


def _rows(cur, query, params=()):
    cur.execute(query, params)
    cols = [d[0] for d in cur.description]
    while True:
        batch = cur.fetchmany(5000)
        if not batch:
            break
        yield cols, batch


def export_tabla(cur, outdir: Path, tabla: str, fichero: str, extra_sql: str | None) -> int:
    """Vuelca una tabla (o una consulta con `extra_sql`) a un CSV. Devuelve filas."""
    destino = outdir / fichero
    query = extra_sql or f"select * from {tabla}"
    n = 0
    with open(destino, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        primera = True
        for cols, batch in _rows(cur, query):
            if primera:
                writer.writerow(cols)
                primera = False
            for row in batch:
                writer.writerow(["" if v is None else v for v in row])
                n += 1
    return n


def _split_grande(path: Path, max_mb: float = 45.0) -> list[Path]:
    """Parte un CSV que pase de max_mb en ficheros <stem>_p01.csv, _p02.csv… con la misma cabecera.

    GitHub avisa a partir de 50 MB por fichero; partir mantiene el dataset clicable y bajo el límite.
    """
    if path.stat().st_size <= int(max_mb * 1024 * 1024):
        return [path]
    limite = int(max_mb * 1024 * 1024)
    out: list[Path] = []
    with path.open(encoding="utf-8", newline="") as fh:
        cab = fh.readline()
        hlen = len(cab.encode("utf-8"))
        cur = None
        idx = 0
        size = 0
        for line in fh:
            b = len(line.encode("utf-8"))
            if cur is None or size + b > limite:
                if cur:
                    cur.close()
                idx += 1
                p = path.with_name(f"{path.stem}_p{idx:02d}.csv")
                cur = p.open("w", encoding="utf-8", newline="")
                cur.write(cab)
                size = hlen
                out.append(p)
            cur.write(line)
            size += b
        if cur:
            cur.close()
    path.unlink()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="datos", help="directorio de salida (default: datos)")
    ap.add_argument("--db", default=str(REPO.parent.parent / "data/inframetrics/inframetrics.db"))
    args = ap.parse_args()
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    con = connect()
    cur = con.cursor()

    # provincia desde code (geographic_entities está vacía; PROVINCIAS es la fuente;
    # sus valores son tuplas (nombre, ccaa, nuts))
    prov = {str(k).zfill(2): (v[0] if isinstance(v, (tuple, list)) else v) for k, v in PROVINCIAS.items()}
    t0 = time.time()
    totales = {}

    for tabla, fichero, _cols, _nota in TABLAS:
        if tabla == "contracts":
            # expedientes.csv sin raw_json (41 MB); el JSON va a contratos_raw.csv
            query = (
                "select id, source_id, folder_id, ted_id, title, summary, status,"
                " contract_type, procedure_type, cpv_codes, cpv_main, buyer_id, buyer_name,"
                " buyer_nif, budget_amount, budget_total, estimated_amount, award_amount,"
                " award_date, award_coefficient, n_lots, bid_deadline, published_at,"
                " updated_at, first_seen_at, url, execution_place, nuts_code,"
                " province_code, ccaa_code, is_construction, quality_score"
                " from contracts"
            )
        elif tabla == "price_observations":
            query = (
                "select o.id, o.raw_item_id, o.item_id, o.contract_id, o.document_id,"
                " o.price_type, o.evidence_category, o.price, o.quantity, o.unit,"
                " o.currency, o.economic_date, o.published_at, o.extracted_at, o.method,"
                " o.confidence, o.validation_status, o.province_code, o.ccaa_code,"
                " c.status as contract_status, c.award_date,"
                " c.budget_amount, c.award_amount, c.url as contract_url,"
                " d.url as document_url, d.title as document_title"
                " from price_observations o left join contracts c on c.id = o.contract_id"
                " left join documents d on d.id = o.document_id"
            )
        elif tabla == "price_evidence":
            query = (
                "select e.id, e.observation_id, e.document_id, e.page_no, e.fragment,"
                " o.contract_id"
                " from price_evidence e left join price_observations o on o.id = e.observation_id"
            )
        else:
            query = f"select * from {tabla}"
        n = export_tabla(cur, outdir, tabla, fichero, query)
        totales[fichero] = n
        print(f"  {fichero:28s} {n:>7,} filas")

    # añadir columnas de provincia a observaciones.csv (re-escribe, es barato)
    fich = outdir / "observaciones.csv"
    with open(fich, newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        head = next(rd)
        filas = list(rd)
    i_prov = head.index("province_code")
    head += ["province"]
    with open(fich, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        for r in filas:
            code = r[i_prov]
            w.writerow(r + [prov.get(code.zfill(2), "") if code else ""])
    print(f"  observaciones.csv + provincia: {len(filas):,} filas")

    # contratos_raw.csv: el JSON fuente de cada ficha (41 MB, se separa para que
    # expedientes.csv no supere los 50 MB recomendados por GitHub)
    n = export_tabla(cur, outdir, "contracts", "contratos_raw.csv",
                     "select id, raw_json from contracts where raw_json is not null")
    totales["contratos_raw.csv"] = n
    print(f"  {'contratos_raw.csv':28s} {n:>7,} filas")

    # partir los CSV que pasen de 45 MB (GitHub avisa desde 50 MB)
    partes: dict = {}
    for f in sorted(outdir.glob("*.csv")):
        ps = _split_grande(f)
        if ps and ps[0] != f:
            partes[f.stem] = [p.name for p in ps]
            print(f"  {f.name} → {len(ps)} partes: {', '.join(p.name for p in ps)}")

    # README del directorio
    (outdir / "README.md").write_text(
        "# Datos exportados — InfraMetrics\n\n"
        f"Snapshot del {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}. "
        "Regenerable con `scripts/export_csv.py` (fuente: la BD; el repo es la copia que sobrevive).\n\n"
        "| Fichero | Filas | Qué es |\n|---|---|---|\n"
        + "".join(
            f"| `{fichero}` | {totales.get(fichero, 0):,} | {nota} |\n"
            for _t, fichero, _c, nota in TABLAS
        )
        + f"| `contratos_raw.csv` | {totales.get('contratos_raw.csv', 0):,} | JSON fuente de cada ficha (separado de `expedientes.csv`). |\n"
        + ("\nPartido por tamaño (>45 MB): " + "; ".join(
            f"`{k}` → " + ", ".join(f"`{n}`" for n in v) for k, v in partes.items())
           + ". Cada parte lleva la misma cabecera; se leen con pandas (`pd.concat`) o concatenando.\n"
           if partes else "")
        + "\nAdemás: `mano_de_obra.csv` — líneas de mano de obra de los BC3 (documento, contrato, provincia, año, "
          "título original, categoría, gremio, unidad, precio €/h y URL del documento); lo genera `scripts/build_personal.py`. "
          "Y la misma información en SQLite comprimido (10 tablas, 525.000 filas): "
          "https://github.com/Ntizar/InfraMetrics/releases/download/datos/inframetrics.db.gz "
          "(descomprimir con `gunzip`; lo genera `scripts/export_sqlite.py`).\n"
        + "\nClaves: `contract_id` une expedientes con observaciones, documentos y partidas; "
          "`observation_id` une observaciones con evidencias; `item_id` une conceptos con estadística.\n",
        encoding="utf-8",
    )

    total = sum(totales.values())
    print(f"\n{len(totales)} CSV, {total:,} filas, {time.time() - t0:.1f} s → {outdir}/")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
