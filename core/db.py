"""Acceso a SQLite: conexión con PRAGMAs, inicialización y helpers."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from core.config import ROOT, db_path


def _apply_pragmas(con: sqlite3.Connection) -> None:
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute("PRAGMA busy_timeout = 8000")


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(path or db_path()), timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    _apply_pragmas(con)
    return con


@contextmanager
def session(path: str | Path | None = None):
    con = connect(path)
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def schema_path() -> Path:
    return ROOT / "database" / "schemas" / "001_init.sql"


def init_db(path: str | Path | None = None) -> None:
    """Crea el esquema si no existe. Idempotente y seguro con lectores concurrentes.

    Si la base ya está inicializada (existe la tabla meta con schema_version), no toca
    el fichero: así el arranque de la API no compite por el lock de escritura con los
    workers que estén ingestando.
    """
    target = str(path or db_path())
    try:
        con = sqlite3.connect(target, timeout=5)
        try:
            row = con.execute(
                "SELECT value FROM meta WHERE key='schema_version'").fetchone()
        finally:
            con.close()
        if row and row[0]:
            return
    except sqlite3.Error:
        pass  # base nueva o sin esquema: sigue a la creación
    sql = schema_path().read_text(encoding="utf-8")
    with session(path) as con:
        con.executescript(sql)
        con.execute(
            "INSERT INTO meta(key, value) VALUES('schema_version', '1') "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
        )


def rows(con: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def one(con: sqlite3.Connection, sql: str, params=()) -> dict | None:
    r = con.execute(sql, params).fetchone()
    return dict(r) if r else None


def table_counts(con: sqlite3.Connection) -> dict:
    out = {}
    for t in [
        "contracts", "awards", "companies", "contracting_authorities", "documents",
        "raw_items", "normalized_items", "items", "price_observations",
        "price_statistics", "measurements", "job_queue",
    ]:
        out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    return out
