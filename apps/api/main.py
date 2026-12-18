"""API REST de InfraMetrics (FastAPI) + servicio de la web estática.

Ejecutar:
  uvicorn apps.api.main:app --host 127.0.0.1 --port 8788
"""
from __future__ import annotations

import base64
import io
import os
import tempfile
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from core import queries
from core.config import ROOT, web_dir, db_path
from core.db import connect, init_db, table_counts
from core.util import sha256_bytes, utcnow
from parsers import bc3

APP_VERSION = "0.1.0"
INIT_AT = utcnow()

app = FastAPI(
    title="InfraMetrics API",
    description="Observatorio nacional de precios reales de ingeniería y construcción "
                "(datos públicos PLACSP, trazabilidad documental y evidencia).",
    version=APP_VERSION,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_RATE: dict[str, deque] = defaultdict(deque)
RATE_LIMIT = int(os.environ.get("INFRAMETRICS_RATE_LIMIT", "240"))  # peticiones/minuto por IP


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    ip = request.client.host if request.client else "?"
    now = time.time()
    q = _RATE[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return JSONResponse({"error": {"code": "rate_limited", "message": "Demasiadas peticiones por minuto."}},
                            status_code=429)
    q.append(now)
    resp = await call_next(request)
    resp.headers["X-InfraMetrics-Version"] = APP_VERSION
    return resp


@app.on_event("startup")
def _startup() -> None:
    init_db()


def db():
    con = connect()
    try:
        yield con
    finally:
        con.close()


def _json(data, status: int = 200):
    return JSONResponse(data, status_code=status)


@app.get("/api/v1/health")
def health(con=Depends(db)):
    return {"status": "ok", "app": "InfraMetrics", "version": APP_VERSION, "since": INIT_AT,
            "generated_at": utcnow(), "counts": table_counts(con)}


@app.get("/api/v1/meta")
def meta():
    return {"app": "InfraMetrics", "version": APP_VERSION, "generated_at": utcnow(),
            "fuente_principal": "PLACSP (sindicación de perfiles de contratante)",
            "categorias_evidencia": queries.EVIDENCE_LABEL,
            "tipos_precio": queries.PRICE_TYPE_LABEL,
            "licencia_datos": "Reutilización de información pública; consulta SOURCES.md"}


@app.get("/api/v1/items")
def items(q: str | None = None, family: str | None = None, unit: str | None = None,
          sector: str | None = None, limit: int = Query(30, ge=1, le=200), offset: int = 0,
          sort: str = "obs", con=Depends(db)):
    return _json(queries.list_items(con, q, family, unit, sector, limit, offset, sort))


@app.get("/api/v1/items/{item_id}")
def item(item_id: str, con=Depends(db)):
    res = queries.get_item(con, item_id)
    if not res:
        raise HTTPException(404, "Concepto no encontrado")
    return _json(res)


@app.get("/api/v1/families")
def families(con=Depends(db)):
    return _json(queries.list_families(con))


@app.get("/api/v1/prices")
def prices(item_id: str | None = None, contract_id: str | None = None, category: str | None = None,
           price_type: str | None = None, province: str | None = None, ccaa: str | None = None,
           year_from: str | None = None, year_to: str | None = None,
           limit: int = Query(50, ge=1, le=500), offset: int = 0, con=Depends(db)):
    return _json(queries.price_observations(con, item_id, contract_id, category, price_type,
                                            province, ccaa, year_from, year_to, limit, offset))


@app.get("/api/v1/prices/statistics")
def statistics(item_id: str | None = None, q: str | None = None, category: str | None = None,
               price_type: str | None = None, scope: str | None = None, territory: str | None = None,
               limit: int = Query(100, ge=1, le=500), con=Depends(db)):
    return _json(queries.price_statistics(con, item_id, q, category, price_type, scope, territory, limit))


@app.get("/api/v1/prices/history")
def history(item_id: str, granularity: str = "year", category: str | None = None,
            price_type: str | None = None, scope: str | None = None, territory: str | None = None,
            con=Depends(db)):
    if granularity not in ("year", "quarter", "month"):
        raise HTTPException(400, "granularity debe ser year|quarter|month")
    return _json(queries.price_history(con, item_id, granularity, category, price_type, scope, territory))


@app.get("/api/v1/prices/geography")
def geography(item_id: str, level: str = "ccaa", category: str | None = None,
              price_type: str | None = None, con=Depends(db)):
    if level not in ("ccaa", "provincia"):
        raise HTTPException(400, "level debe ser ccaa|provincia")
    return _json(queries.price_geography(con, item_id, level, category, price_type))


@app.get("/api/v1/projects")
def projects(q: str | None = None, province: str | None = None, ccaa: str | None = None,
             year: str | None = None, status: str | None = None, min_budget: float | None = None,
             max_budget: float | None = None, only_construction: bool = True,
             limit: int = Query(30, ge=1, le=200), offset: int = 0, con=Depends(db)):
    return _json(queries.search_projects(con, q, province, ccaa, year, status, min_budget,
                                         max_budget, only_construction, limit, offset))


@app.get("/api/v1/contracts")
def contracts(q: str | None = None, province: str | None = None, ccaa: str | None = None,
              year: str | None = None, status: str | None = None, min_budget: float | None = None,
              max_budget: float | None = None, limit: int = Query(30, ge=1, le=200), offset: int = 0,
              con=Depends(db)):
    return _json(queries.search_projects(con, q, province, ccaa, year, status, min_budget,
                                         max_budget, False, limit, offset))


@app.get("/api/v1/contracts/{contract_id:path}")
def contract(contract_id: str, con=Depends(db)):
    res = queries.contract_detail(con, contract_id)
    if not res:
        raise HTTPException(404, "Expediente no encontrado")
    return _json(res)


@app.get("/api/v1/companies")
def companies(q: str | None = None, limit: int = Query(30, ge=1, le=200), offset: int = 0, con=Depends(db)):
    return _json(queries.list_companies(con, q, limit, offset))


@app.get("/api/v1/companies/{company_id:path}")
def company(company_id: str, con=Depends(db)):
    res = queries.company_profile(con, company_id)
    if not res:
        raise HTTPException(404, "Empresa no encontrada")
    return _json(res)


@app.get("/api/v1/authorities")
def authorities(q: str | None = None, limit: int = Query(30, ge=1, le=200), offset: int = 0, con=Depends(db)):
    return _json(queries.list_authorities(con, q, limit, offset))


@app.get("/api/v1/authorities/{authority_id:path}")
def authority(authority_id: str, con=Depends(db)):
    res = queries.authority_profile(con, authority_id)
    if not res:
        raise HTTPException(404, "Organismo no encontrado")
    return _json(res)


@app.get("/api/v1/sources")
def sources(con=Depends(db)):
    return _json(queries.list_sources(con))


@app.get("/api/v1/coverage")
def coverage(con=Depends(db)):
    return _json(queries.coverage(con))


@app.get("/api/v1/quality")
def quality(con=Depends(db)):
    return _json(queries.quality(con))


@app.get("/api/v1/evidence/{observation_id}")
def evidence(observation_id: int, con=Depends(db)):
    res = queries.get_evidence(con, observation_id)
    if not res:
        raise HTTPException(404, "Evidencia no encontrada")
    return _json(res)


@app.get("/api/v1/jobs")
def jobs(limit: int = 20, con=Depends(db)):
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM job_queue ORDER BY id DESC LIMIT ?", (min(limit, 100),)).fetchall()]
    return {"data": rows, "meta": {"generated_at": utcnow()}}


@app.get("/api/v1/jobs/{job_id}")
def job(job_id: int, con=Depends(db)):
    r = con.execute("SELECT * FROM job_queue WHERE id=?", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Trabajo no encontrado")
    return dict(r)


def _items_from_bc3(data: bytes) -> list[dict]:
    b = bc3.parse_bytes(data)
    leaves = b.budget_leaves()
    qty = b.quantities()
    out = []
    for code, info in leaves.items():
        c = b.concepts.get(code)
        if c is None or not c.price:
            continue
        out.append({"code": code, "description": c.summary, "unit": c.unit,
                    "quantity": qty.get(code) or 1.0, "unit_price": c.price})
    return out


@app.post("/api/v1/budgets/analyze")
async def analyze(request: Request, con=Depends(db)):
    """Analiza un presupuesto (JSON de partidas o fichero BC3 en multipart). No guarda el fichero."""
    ct = (request.headers.get("content-type") or "").lower()
    filename = None
    sha = None
    items: list[dict] = []
    if "multipart/form-data" in ct:
        form = await request.form()
        up = form.get("file")
        if up is None:
            raise HTTPException(400, "Falta el campo file")
        data = await up.read()
        filename = getattr(up, "filename", None)
        sha = sha256_bytes(data)
        if data[:4] == b"PK\x03\x04":
            import zipfile
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                member = next((n for n in z.namelist() if n.lower().endswith(".bc3")), None)
                if not member:
                    raise HTTPException(400, "El ZIP no contiene ningún .bc3")
                data = z.read(member)
        if b"~C|" not in data[:8000] and data[:2] != b"~V":
            raise HTTPException(400, "Solo se admite BC3 (o ZIP con BC3) en esta versión")
        items = _items_from_bc3(data)
    else:
        body = await request.json()
        if isinstance(body, dict) and body.get("bc3_base64"):
            data = base64.b64decode(body["bc3_base64"])
            filename = body.get("filename")
            sha = sha256_bytes(data)
            items = _items_from_bc3(data)
        else:
            items = body.get("items") if isinstance(body, dict) else body
            filename = body.get("filename") if isinstance(body, dict) else None
            if not items:
                raise HTTPException(400, "Envía items[] o un BC3")
    if not isinstance(items, list) or not items:
        raise HTTPException(400, "Sin partidas que analizar")
    if len(items) > 20000:
        raise HTTPException(413, "Demasiadas partidas (máx. 20.000)")
    # persist=False: el presupuesto del usuario es privado y no se guarda ni alimenta la base pública.
    report = queries.analyze_budget(con, items, filename=filename or "peticion", sha256=sha, persist=False)
    con.commit()
    return _json(report)


@app.get("/api/v1/benchmarks")
def benchmarks(con=Depends(db)):
    """Indicadores agregados de infraestructura: solo con denominador acreditado.

    En esta versión no hay extracción sistemática de denominadores (km, m2, hab-eq),
    así que se devuelve el estado real, sin cifras inventadas.
    """
    return {
        "data": [],
        "meta": {
            "generated_at": utcnow(), "estado": "pendiente_de_extraccion",
            "explicacion": "Los indicadores €/km, €/m2, €/hab-eq requieren denominadores técnicos extraídos de "
                           "memorias y anexos de proyecto con evidencia; aún no se ha procesado ese corpus.",
            "alternativa_disponible": "Coste por expediente (budget_amount, award_amount) en /api/v1/projects.",
            "limitaciones": ["No se publican indicadores sin denominador verificable."],
        },
    }


@app.get("/api/v1/admin/stats")
def admin_stats(request: Request, con=Depends(db)):
    """Resumen de observabilidad. Requiere cabecera X-Admin-Token si hay token configurado."""
    token = os.environ.get("INFRAMETRICS_ADMIN_TOKEN")
    if token and request.headers.get("X-Admin-Token") != token:
        raise HTTPException(401, "No autorizado")
    counts = table_counts(con)
    last_runs = [dict(r) for r in con.execute(
        "SELECT * FROM source_runs ORDER BY id DESC LIMIT 5").fetchall()]
    jobs = [dict(r) for r in con.execute(
        "SELECT status, COUNT(*) AS n FROM job_queue GROUP BY 1").fetchall()]
    return {"counts": counts, "last_runs": last_runs, "jobs": jobs, "generated_at": utcnow()}


# ------------------------------------------------------------------ web estática
WEB = web_dir()


@app.get("/visor/madrid.json", include_in_schema=False)
@app.get("/visor/visor.json", include_in_schema=False)
@app.get("/visor/composiciones.json", include_in_schema=False)
def datos_visor(request: Request):
    nombre = Path(request.url.path).name
    ruta = db_path().parent / "visor" / nombre
    return FileResponse(ruta if ruta.is_file() else ROOT / "public" / nombre,
                        headers={"Cache-Control": "no-cache"})


app.mount("/visor", StaticFiles(directory=str(ROOT / "public"), html=True), name="visor")
if (WEB / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")
else:
    @app.get("/")
    def root():
        return {"app": "InfraMetrics", "docs": "/api/docs", "web": "no publicada aún"}
