#!/usr/bin/env python3
"""Empaqueta el dataset público (datos/*.csv) en una base SQLite comprimida.

Salida: `datos/inframetrics.db.gz` — una SQLite con las tablas de trabajo (expedientes, conceptos,
observaciones, estadísticas, evidencias, mediciones, adjudicaciones, proyectos, mano de obra,
calidad) lista para `gunzip` y abrir con DB Browser / pandas / sqlite3.

No incluye `partidas_crudas` ni `documentos` ni `contratos_raw` (esos siguen en CSV, en `datos/`):
así la base cabe en ~20 MB comprimida. Los nombres de tabla son los de los CSV (las partes
`_p01`/`_p02` de `observaciones` se unen en una sola tabla).

Uso:  python scripts/export_sqlite.py [--out datos/inframetrics.db.gz]
"""
from __future__ import annotations

import csv
import gzip
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATOS = ROOT / "datos"

# nombre de tabla -> ficheros CSV (en orden); las partes se concatenan saltando su cabecera
TABLAS = [
    ("expedientes", ["expedientes.csv"]),
    ("conceptos", ["conceptos.csv"]),
    ("observaciones", ["observaciones_p01.csv", "observaciones_p02.csv"]),
    ("estadisticas", ["estadisticas.csv"]),
    ("evidencias", ["evidencias.csv"]),
    ("mediciones", ["mediciones.csv"]),
    ("adjudicaciones", ["adjudicaciones.csv"]),
    ("proyectos", ["proyectos.csv"]),
    ("mano_de_obra", ["mano_de_obra.csv"]),
    ("calidad_checks", ["calidad_checks.csv"]),
]
INDICES = [
    ("idx_observaciones_contract", "observaciones(contract_id)"),
    ("idx_observaciones_item", "observaciones(item_id)"),
    ("idx_estadisticas_item", "estadisticas(item_id)"),
    ("idx_evidencias_contract", "evidencias(contract_id)"),
    ("idx_expedientes_prov", "expedientes(province_code)"),
]


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def main() -> int:
    out = ROOT / "datos" / "inframetrics.db.gz"
    ap = sys.argv[1:]
    if "--out" in ap:
        out = Path(ap[ap.index("--out") + 1])
    tmp = out.with_suffix("")  # datos/inframetrics.db
    if tmp.exists():
        tmp.unlink()
    t0 = time.time()
    con = sqlite3.connect(str(tmp))
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    resumen = {}
    for tabla, ficheros in TABLAS:
        hdr = None
        nrows = 0
        batch: list[list[str]] = []
        for i, f in enumerate(ficheros):
            p = DATOS / f
            if not p.exists():
                print(f"falta {p}", file=sys.stderr)
                continue
            with p.open("r", encoding="utf-8", newline="") as fh:
                r = csv.reader(fh)
                h = next(r)
                if hdr is None:
                    hdr = h
                    con.execute("CREATE TABLE %s (%s)" % (
                        _q(tabla), ", ".join(_q(c) for c in hdr)))
                    marks = ",".join("?" * len(hdr))
                    ins = "INSERT INTO %s VALUES (%s)" % (_q(tabla), marks)
                if h != hdr:
                    raise SystemExit(f"cabecera distinta en {f}")
                for row in r:
                    if len(row) != len(hdr):
                        continue
                    batch.append(row)
                    nrows += 1
                    if len(batch) >= 4000:
                        con.executemany(ins, batch)
                        batch.clear()
        if batch:
            con.executemany(ins, batch)
        resumen[tabla] = nrows
    for name, expr in INDICES:
        try:
            con.execute(f"CREATE INDEX {name} ON {expr}")
        except sqlite3.OperationalError as e:
            print("índice omitido:", name, e)
    con.commit()
    con.execute("VACUUM")
    con.close()
    db_mb = tmp.stat().st_size / 1048576
    with tmp.open("rb") as fi, gzip.open(str(out) + ".part", "wb", compresslevel=9) as fo:
        shutil.copyfileobj(fi, fo, length=1024 * 256)
    Path(str(out) + ".part").replace(out)
    gz_mb = out.stat().st_size / 1048576
    tmp.unlink()
    print("SQLite: %d filas en %d tablas · %.1f MB sin comprimir · %.1f MB .gz · %.0f s" % (
        sum(resumen.values()), len(resumen), db_mb, gz_mb, time.time() - t0))
    print(resumen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
