#!/usr/bin/env python3
"""Empaqueta el snapshot CSV público en SQLite (.gz), sin reextraer datos.

Incluye las diez tablas de trabajo; excluye los documentos, partidas crudas
y JSON de contratos. Detecta todos los fragmentos numerados automáticamente
y comprueba los recuentos del manifiesto antes de sustituir la descarga.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATOS = ROOT / "datos"

TABLAS = [
    "expedientes", "conceptos", "observaciones", "estadisticas", "evidencias",
    "mediciones", "adjudicaciones", "proyectos", "mano_de_obra", "calidad_checks",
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


def csv_parts(datos: Path, tabla: str) -> list[Path]:
    """Accept an unsplit CSV or a consecutive set of numbered shards, never both."""
    plain = datos / f"{tabla}.csv"
    candidates = sorted(datos.glob(f"{tabla}_p*.csv"))
    if plain.exists():
        if candidates:
            raise ValueError(f"{tabla}: CSV completo y fragmentos coexistentes")
        return [plain]
    numbered = {}
    for path in candidates:
        match = re.fullmatch(re.escape(tabla) + r"_p(\d+)\.csv", path.name)
        if not match:
            raise ValueError(f"fragmento no válido: {path.name}")
        number = int(match.group(1))
        if number in numbered:
            raise ValueError(f"{tabla}: número de fragmento duplicado {number}")
        numbered[number] = path
    if not numbered or sorted(numbered) != list(range(1, max(numbered) + 1)):
        raise ValueError(f"{tabla}: fragmentos ausentes o numeración no consecutiva")
    return [numbered[i] for i in sorted(numbered)]


def manifest_counts(datos: Path) -> dict[str, int]:
    text = (datos / "README.md").read_text(encoding="utf-8")
    counts = {
        table: int(number.replace(",", ""))
        for table, number in re.findall(r"\|\s*`([^\x60]+)\.csv`\s*\|\s*([\d,]+)\s*\|", text)
    }
    # Mano de obra es una exportación adicional, sin cifra en el manifiesto actual.
    missing = set(TABLAS) - {"mano_de_obra"} - counts.keys()
    if missing:
        raise ValueError(f"manifiesto sin recuentos: {', '.join(sorted(missing))}")
    return counts


def import_table(con: sqlite3.Connection, tabla: str, parts: list[Path]) -> int:
    hdr = None
    nrows = 0
    batch: list[list[str]] = []
    for path in parts:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh, strict=True)
            h = next(reader, None)
            if not h or len(set(h)) != len(h) or not all(h):
                raise ValueError(f"cabecera ausente o inválida: {path.name}")
            if hdr is None:
                hdr = h
                con.execute(f"CREATE TABLE {_q(tabla)} ({', '.join(_q(c) for c in hdr)})")
                marks = ", ".join("?" for _ in hdr)
                ins = f"INSERT INTO {_q(tabla)} VALUES ({marks})"
            if h != hdr:
                raise ValueError(f"cabecera distinta: {path.name}")
            for row in reader:
                if len(row) != len(hdr):
                    raise ValueError(f"{path.name}:{reader.line_num}: número de columnas inválido")
                batch.append(row)
                nrows += 1
                if len(batch) >= 4000:
                    con.executemany(ins, batch)
                    batch.clear()
    if batch:
        con.executemany(ins, batch)
    return nrows


def export(datos: Path, out: Path) -> dict[str, int]:
    expected = manifest_counts(datos)
    sources = {tabla: csv_parts(datos, tabla) for tabla in TABLAS}
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    resumen = {}
    # Construcción aislada en el mismo filesystem; el archivo anterior no se toca si algo falla.
    with tempfile.TemporaryDirectory(prefix=".sqlite-export-", dir=out.parent) as temp:
        tmp = Path(temp) / "inframetrics.db"
        part = Path(temp) / "inframetrics.db.gz"
        con = sqlite3.connect(tmp)
        try:
            con.execute("PRAGMA journal_mode=OFF")
            con.execute("PRAGMA synchronous=OFF")
            for tabla, paths in sources.items():
                nrows = import_table(con, tabla, paths)
                actual = con.execute(f"SELECT count(*) FROM {_q(tabla)}").fetchone()[0]
                if actual != nrows or (tabla in expected and actual != expected[tabla]):
                    raise ValueError(f"{tabla}: SQLite={actual}, CSV={nrows}, manifiesto={expected.get(tabla)}")
                resumen[tabla] = actual
            for name, expr in INDICES:
                con.execute(f"CREATE INDEX {name} ON {expr}")
            con.commit()
            con.execute("VACUUM")
            if con.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite no supera quick_check")
        finally:
            con.close()
        db_mb = tmp.stat().st_size / 1048576
        with tmp.open("rb") as fi, gzip.open(part, "wb", compresslevel=9) as fo:
            shutil.copyfileobj(fi, fo, length=1024 * 256)
        part.replace(out)
    print("SQLite: %d filas en %d tablas · %.1f MB sin comprimir · %.1f MB .gz · %.0f s" % (
        sum(resumen.values()), len(resumen), db_mb, out.stat().st_size / 1048576,
        time.time() - t0))
    print(resumen)
    return resumen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=DATOS)
    parser.add_argument("--out", type=Path, default=DATOS / "inframetrics.db.gz")
    args = parser.parse_args()
    export(args.datos, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
