"""Extracción determinista de partidas desde presupuestos tabulares (CSV / XLSX).

Heurística: localiza una fila de cabecera con columnas de descripción, unidad y precio
(alias en español), y a partir de ahí lee partidas. Los capítulos son filas con texto
y sin precio ni unidad. No adivina precios: si una fila no tiene precio numérico, no
se emite como partida.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata

PARSER_VERSION = "1.0.0"

ALIAS = {
    "code": {"codigo", "cod", "cod.", "codigo partida", "n", "nº", "nro", "item", "ref"},
    "description": {"descripcion", "resumen", "concepto", "partida", "descripcion partida",
                    "descripcion de la partida", "designacion", "texto", "trabajo"},
    "unit": {"unidad", "ud", "u", "und", "u.", "unidad de medida", "un",
             "ud.", "medida"},
    "quantity": {"cantidad", "medicion", "cantidad total", "numero", "cant",
                 "cantidad de la partida"},
    "price": {"precio", "precio unitario", "p.u.", "pu", "precio ud", "unitario",
              "precio unit", "precio unit.", "precio de ejecucion", "p.u"},
    "amount": {"importe", "importe total", "total", "importe (eur)", "importe partida"},
    "chapter": {"capitulo"},
}


def _n(s) -> str:
    if s is None:
        return ""
    s = str(s)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = s.lower().strip().rstrip(":")
    return re.sub(r"\s+", " ", s)


def num_es(v) -> float | None:
    """Parsea número con formato español o anglosajón. Devuelve None si no es número."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\u00a0", " ").strip()
    s = re.sub(r"(?i)^(eur|€)\s*", "", s)
    s = s.replace("€", "").replace(" ", "")
    if not s or not re.fullmatch(r"[-+0-9.,]+", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):   # 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:                              # 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _header_map(row: list) -> dict[str, int] | None:
    """Devuelve mapa campo→índice si la fila parece cabecera."""
    m: dict[str, int] = {}
    for i, cell in enumerate(row):
        c = _n(cell)
        if not c:
            continue
        for field, names in ALIAS.items():
            if c in names and field not in m:
                m[field] = i
                break
    if "description" in m and ("price" in m or "amount" in m) and len(m) >= 3:
        return m
    return None


def _row_to_item(row: list, hm: dict[str, int], active_chapter) -> dict | None:
    def cell(field):
        i = hm.get(field)
        if i is None or i >= len(row):
            return None
        v = row[i]
        if isinstance(v, str):
            v = v.strip()
        return v if v not in ("", None) else None

    desc = cell("description")
    if not desc:
        return None
    price = num_es(cell("price"))
    amount = num_es(cell("amount"))
    qty = num_es(cell("quantity"))
    unit = cell("unit")
    code = cell("code")
    if price is None and amount is not None and qty:
        price = round(amount / qty, 4)
    if price is None or price < 0:
        return None
    desc_s = re.sub(r"\s+", " ", str(desc)).strip()
    return {
        "code": str(code).strip() if code is not None else None,
        "description": desc_s[:2000],
        "unit": str(unit).strip() if unit else None,
        "quantity": qty,
        "price": price,
        "amount": amount if amount is not None else (round(qty * price, 2) if qty is not None else None),
        "chapter": active_chapter,
        "chapter_title": active_chapter,
    }


def parse_rows(rows: list[list]) -> list[dict]:
    items: list[dict] = []
    hm = None
    chapter = None
    for row in rows:
        if hm is None:
            hm = _header_map(row)
            continue
        vals = [("" if c is None else str(c).strip()) for c in row]
        if not any(vals):
            continue
        # fila de totales o cabecera repetida
        joined = _n(" ".join(vals[:3]))
        if any(t in joined for t in ("total", "subtotal", "presupuesto", "suma ")) and not _n(cell_safe(row, hm.get("unit"))):
            continue
        item = _row_to_item(row, hm, chapter)
        if item:
            items.append(item)
            continue
        # capítulo: texto, sin precio ni unidad
        txt = cell_safe(row, hm.get("description")) or next((v for v in vals if v), "")
        txt = str(txt or "").strip()
        if txt and len(txt) > 2 and not re.fullmatch(r"[\d.,\s]+", txt):
            chapter = txt[:200]
    return items


def cell_safe(row: list, idx: int | None):
    if idx is None or idx >= len(row):
        return None
    return row[idx]


def parse_csv_bytes(data: bytes) -> list[list]:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return []
    sample = text[:4000]
    delim = max([";", ",", "\t", "|"], key=lambda d: sample.count(d))
    if sample.count(delim) == 0:
        delim = ","
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim)]


def parse_xlsx_bytes(data: bytes) -> list[list]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                rows.append(list(row))
                if i > 4000:
                    break
            if len(rows) > 2 and _find_header(rows[:40]) is not None:
                return rows
        # ninguna hoja con cabecera reconocible: devolver la primera
        if wb.worksheets:
            return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()
    return []


def _find_header(rows: list[list]) -> int | None:
    for i, r in enumerate(rows):
        if _header_map(r):
            return i
    return None


def parse_bytes(data: bytes, filename: str | None = None) -> list[dict]:
    """Elige parser por firma o extensión. Devuelve partidas."""
    name = (filename or "").lower()
    if data[:2] == b"PK" or name.endswith(".xlsx"):
        rows = parse_xlsx_bytes(data)
    else:
        rows = parse_csv_bytes(data)
    return parse_rows(rows)
