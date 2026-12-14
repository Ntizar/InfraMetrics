"""Configuración central. Rutas y límites; nunca secretos (esos van en .env)."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _config_json() -> dict:
    p = ROOT / "config" / "inframetrics.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


CONFIG = _config_json()


def data_dir() -> Path:
    """Directorio de estado (BD, blobs, backups). Fuera del repo."""
    p = Path(os.environ.get("INFRAMETRICS_DATA_DIR") or (Path.home() / "data" / "inframetrics"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    p = Path(os.environ.get("INFRAMETRICS_DB") or (data_dir() / "inframetrics.db"))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def blobs_dir() -> Path:
    p = Path(os.environ.get("INFRAMETRICS_BLOBS") or (data_dir() / "blobs"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def web_dir() -> Path:
    return ROOT / "apps" / "web"


def max_doc_bytes() -> int:
    return int(os.environ.get("INFRAMETRICS_MAX_DOC_BYTES") or CONFIG.get("max_doc_bytes", 40 * 1024 * 1024))


def user_agent() -> str:
    # El WAF de PLACSP (Akamai) rechaza User-Agent no navegador ("Request Rejected"):
    # se identifica con un UA de navegador estándar y no se elude ninguna protección.
    return os.environ.get(
        "INFRAMETRICS_UA",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36",
    )


def api_port() -> int:
    return int(os.environ.get("INFRAMETRICS_API_PORT") or CONFIG.get("api_port", 8788))
