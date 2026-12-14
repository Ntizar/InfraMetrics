"""Utilidades: fechas, hashes, slugs y normalización textual."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def slug(s: str, max_len: int = 80) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:max_len].strip("-")


def norm_text(s: str) -> str:
    """Minúsculas, sin acentos, espacios colapsados."""
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


_ES_NUM = re.compile(r"^-?\d{1,3}(?:\.\d{3})*(?:,\d+)?$|^-?\d+(?:,\d+)?$")


def parse_es_number(raw: str | None) -> float | None:
    """Convierte números en formato español ('1.234,56', '12,5') o internacional.

    Devuelve None si no es un número. Rechaza importes absurdos (> 1e12).
    """
    if raw is None:
        return None
    s = str(raw).strip().replace("\u00a0", " ").replace("€", "").strip()
    if not s or s in {"-", "—", "NUL"}:
        return None
    # quita sufijos de unidad sueltos
    s = re.sub(r"\s*(?:eur|euros?)$", "", s, flags=re.I).strip()
    if not s or not re.fullmatch(r"[-+()\d.,\s]+", s):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # '1,234' con 3 decimales exactos es ambiguo: en España casi siempre decimal
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    if neg:
        v = -v
    if abs(v) > 1e12:
        return None
    return v


def parse_fiebd_date(raw: str | None) -> str | None:
    """Fecha FIEBDC DDMMAA (o MMA A / AA) → ISO YYYY-MM-DD o None."""
    if not raw:
        return None
    s = re.sub(r"\D", "", str(raw).strip())
    if not s:
        return None
    try:
        if len(s) <= 2:
            y = int(s)
            y = 2000 + y if y < 80 else 1900 + y
            return f"{y:04d}-01-01"
        if len(s) <= 4:
            y = int(s[-2:])
            y = 2000 + y if y < 80 else 1900 + y
            m = int(s[:-2][-2:]) if len(s) > 2 else 1
            if not 1 <= m <= 12:
                return None
            return f"{y:04d}-{m:02d}-01"
        if len(s) == 8:  # DDMMYYYY (FIEBDC-3 moderno)
            d, m, y = int(s[0:2]), int(s[2:4]), int(s[4:8])
            if not (1 <= m <= 12 and 1 <= d <= 31 and 1900 <= y <= 2100):
                return None
            return f"{y:04d}-{m:02d}-{d:02d}"
        if len(s) <= 6:
            d, m, y = int(s[0:2]), int(s[2:4]), int(s[4:6])
            y = 2000 + y if y < 80 else 1900 + y
            if not (1 <= m <= 12 and 1 <= d <= 31):
                return None
            return f"{y:04d}-{m:02d}-{d:02d}"
    except Exception:
        return None
    return None
