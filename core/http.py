"""HTTP educado: User-Agent identificable, timeouts, reintentos y límite de tamaño."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import requests

from core.config import max_doc_bytes, user_agent


@dataclass
class Respuesta:
    url: str
    status: int
    content: bytes
    content_type: str
    filename: str | None
    error: str | None = None


def sesion() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": user_agent(),
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.5",
    })
    return s


def descargar_fichero(url: str, destino: str | Path, session: requests.Session | None = None,
                      max_bytes: int | None = None, timeout: int = 300) -> tuple[int, int, str | None]:
    """Descarga en streaming a disco. Devuelve (status, bytes, error)."""
    s = session or sesion()
    max_bytes = max_bytes or max_doc_bytes()
    try:
        with s.get(url, timeout=timeout, stream=True, allow_redirects=True) as r:
            total = 0
            with open(destino, "wb") as fh:
                for c in r.iter_content(131072):
                    if not c:
                        continue
                    total += len(c)
                    if total > max_bytes:
                        return r.status_code, total, f"tamano excede limite ({max_bytes} bytes)"
                    fh.write(c)
            return r.status_code, total, None if r.status_code == 200 else f"HTTP {r.status_code}"
    except requests.RequestException as e:
        return 0, 0, f"{type(e).__name__}: {e}"


def bajar(url: str, session: requests.Session | None = None, max_bytes: int | None = None,
          timeout: int = 90, intentos: int = 3, pausa: float = 2.0) -> Respuesta:
    """Descarga una URL con reintentos y corte de tamaño. Nunca lanza por error HTTP."""
    s = session or sesion()
    max_bytes = max_bytes or max_doc_bytes()
    last_err = ""
    for i in range(intentos):
        try:
            with s.get(url, timeout=timeout, stream=True, allow_redirects=True) as r:
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                cd = r.headers.get("Content-Disposition") or ""
                filename = None
                if "filename=" in cd:
                    filename = cd.split("filename=")[-1].strip().strip('"')
                chunks, total = [], 0
                for c in r.iter_content(65536):
                    if not c:
                        continue
                    chunks.append(c)
                    total += len(c)
                    if total > max_bytes:
                        return Respuesta(url, r.status_code, b"", ct, filename,
                                         error=f"tamano excede limite ({max_bytes} bytes)")
                return Respuesta(url, r.status_code, b"".join(chunks), ct, filename)
        except requests.RequestException as e:
            last_err = f"{type(e).__name__}: {e}"
            if i + 1 < intentos:
                time.sleep(pausa * (i + 1))
    return Respuesta(url, 0, b"", "", None, error=last_err or "error de red")
