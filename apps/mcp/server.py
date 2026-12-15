#!/usr/bin/env python
"""Servidor MCP de InfraMetrics (JSON-RPC 2.0 sobre stdio).

Protocolo: initialize, notifications/initialized, ping, tools/list, tools/call.
No usa SDK externo: solo biblioteca estándar, para funcionar en la VM con recursos mínimos.

Uso:
  python apps/mcp/server.py            # stdio
  python apps/mcp/server.py --list     # lista herramientas y sale
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import queries  # noqa: E402
from core.db import connect, init_db  # noqa: E402
from core.util import utcnow  # noqa: E402
from parsers import bc3  # noqa: E402

SERVER_NAME = "inframetrics"
SERVER_VERSION = "0.1.0"
PROTOCOL = "2024-11-05"

FAMILIAS_MATERIALES = [
    "hormigones", "aceros", "tuberias", "valvulas", "bombas", "mezclas_bituminosas",
    "firmes", "impermeabilizacion", "instalaciones_electricas", "senalizacion",
    "drenaje", "cimentaciones", "encofrados",
]


def _schema(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [],
            "additionalProperties": False}


S = {"type": "string"}
N = {"type": "integer"}
F = {"type": "number"}

TOOLS: dict[str, dict] = {
    "search_items": {
        "description": "Busca conceptos normalizados de la taxonomía (unidades de obra) por texto, familia o unidad.",
        "inputSchema": _schema({"query": S, "family": S, "unit": S, "limit": N}, []),
        "fn": lambda con, a: queries.list_items(con, a.get("query") or a.get("q"), a.get("family"), a.get("unit"),
                                                None, a.get("limit", 20)),
    },
    "get_item": {
        "description": "Ficha de un concepto normalizado: atributos, estadísticas por ámbito/categoría, muestra de observaciones y alias.",
        "inputSchema": _schema({"item_id": S}, ["item_id"]),
        "fn": lambda con, a: queries.get_item(con, a["item_id"]) or {"error": "concepto no encontrado", "item_id": a["item_id"]},
    },
    "get_price_statistics": {
        "description": "Estadística robusta (n, mediana, P25, P75, min, max…) por concepto, ámbito y categoría de evidencia.",
        "inputSchema": _schema({"item_id": S, "query": S, "category": S, "price_type": S, "scope": S, "territory": S, "limit": N}, []),
        "fn": lambda con, a: queries.price_statistics(con, a.get("item_id"), a.get("query") or a.get("q"),
                                                      a.get("category"), a.get("price_type"), a.get("scope"),
                                                      a.get("territory"), a.get("limit", 50)),
    },
    "get_price_history": {
        "description": "Serie temporal (año/trimestre/mes) de precios nominales de un concepto.",
        "inputSchema": _schema({"item_id": S, "granularity": S, "category": S, "price_type": S, "scope": S, "territory": S}, ["item_id"]),
        "fn": lambda con, a: queries.price_history(con, a["item_id"], a.get("granularity", "year"), a.get("category"),
                                                  a.get("price_type"), a.get("scope"), a.get("territory")),
    },
    "compare_regions": {
        "description": "Compara un concepto entre CCAA o provincias (estadística por territorio, sin interpolar).",
        "inputSchema": _schema({"item_id": S, "level": S, "category": S, "price_type": S}, ["item_id"]),
        "fn": lambda con, a: queries.price_geography(con, a["item_id"], a.get("level", "ccaa"), a.get("category"),
                                                    a.get("price_type")),
    },
    "compare_projects": {
        "description": "Compara expedientes/proyectos por presupuesto, adjudicación, baja y riqueza documental.",
        "inputSchema": _schema({"contract_ids": {"type": "array", "items": S}}, ["contract_ids"]),
        "fn": lambda con, a: {"data": [_resumen_proyecto(con, cid) for cid in a["contract_ids"][:20]],
                               "meta": {"generated_at": utcnow(), "aviso": "Comparación a nivel expediente; no implica precios unitarios comparables."}},
    },
    "get_company_profile": {
        "description": "Ficha de empresa contratista: adjudicaciones, importes, territorios, años y CPV. No deduce márgenes.",
        "inputSchema": _schema({"company_id": S}, ["company_id"]),
        "fn": lambda con, a: queries.company_profile(con, a["company_id"]) or {"error": "empresa no encontrada"},
    },
    "get_authority_profile": {
        "description": "Ficha de organismo contratante: contratos, importes, bajas, familias y adjudicatarios.",
        "inputSchema": _schema({"authority_id": S}, ["authority_id"]),
        "fn": lambda con, a: queries.authority_profile(con, a["authority_id"]) or {"error": "organismo no encontrado"},
    },
    "get_contract_details": {
        "description": "Detalle de un expediente: lotes, adjudicaciones, documentos, partidas extraídas y geografía.",
        "inputSchema": _schema({"contract_id": S}, ["contract_id"]),
        "fn": lambda con, a: queries.contract_detail(con, a["contract_id"]) or {"error": "expediente no encontrado"},
    },
    "get_price_evidence": {
        "description": "Cadena de evidencia de una observación: raw item, fragmento BC3, documento, expediente y fuente.",
        "inputSchema": _schema({"observation_id": N}, ["observation_id"]),
        "fn": lambda con, a: queries.get_evidence(con, int(a["observation_id"])) or {"error": "evidencia no encontrada"},
    },
    "search_projects": {
        "description": "Busca expedientes de obra por texto, provincia, CCAA, año, estado e importe.",
        "inputSchema": _schema({"query": S, "province": S, "ccaa": S, "year": S, "status": S,
                                "min_budget": F, "max_budget": F, "limit": N}, []),
        "fn": lambda con, a: queries.search_projects(con, a.get("query") or a.get("q"), a.get("province"),
                                                    a.get("ccaa"), a.get("year"), a.get("status"),
                                                    a.get("min_budget"), a.get("max_budget"), True,
                                                    a.get("limit", 20)),
    },
    "get_material_prices": {
        "description": "Precios observados de materiales (familias de materiales: hormigones, aceros, tuberías…).",
        "inputSchema": _schema({"query": S, "family": S, "limit": N}, []),
        "fn": lambda con, a: _precios_familias(con, FAMILIAS_MATERIALES, a),
    },
    "get_labor_prices": {
        "description": "Precios de mano de obra (precios básicos) si existen observaciones de esa familia.",
        "inputSchema": _schema({"query": S, "limit": N}, []),
        "fn": lambda con, a: _precios_familias(con, ["mano_de_obra", "mano_obra"], a),
    },
    "get_machinery_prices": {
        "description": "Precios de maquinaria (precios básicos) si existen observaciones de esa familia.",
        "inputSchema": _schema({"query": S, "limit": N}, []),
        "fn": lambda con, a: _precios_familias(con, ["maquinaria"], a),
    },
    "get_infrastructure_cost_benchmarks": {
        "description": "Indicadores agregados de coste por infraestructura (€/km, €/m², €/hab-eq). Devuelve estado real si faltan denominadores.",
        "inputSchema": _schema({}, []),
        "fn": lambda con, a: _benchmarks(con),
    },
    "get_data_coverage": {
        "description": "Cobertura: expedientes por año/provincia, documentos por formato/estado y extracción.",
        "inputSchema": _schema({}, []),
        "fn": lambda con, a: queries.coverage(con),
    },
    "get_data_quality": {
        "description": "Calidad: comprobaciones, distribución por categoría de evidencia, errores por fuente y conceptos de baja confianza.",
        "inputSchema": _schema({}, []),
        "fn": lambda con, a: queries.quality(con),
    },
    "list_sources": {
        "description": "Catálogo de fuentes con estado, licencia, cobertura, limitaciones y últimas ejecuciones.",
        "inputSchema": _schema({}, []),
        "fn": lambda con, a: queries.list_sources(con),
    },
    "analyze_budget": {
        "description": "Auditor de presupuestos: compara partidas (o un BC3 en base64) con la estadística nacional y devuelve diferencias e impacto.",
        "inputSchema": _schema({"items": {"type": "array", "items": {"type": "object"}}, "bc3_base64": S, "filename": S}, []),
        "fn": lambda con, a: _analyze(con, a),
    },
}


def _resumen_proyecto(con, cid: str) -> dict:
    d = queries.contract_detail(con, cid)
    if not d:
        return {"contract_id": cid, "error": "no encontrado"}
    c = d["contract"]
    return {
        "contract_id": cid, "folder_id": c.get("folder_id"), "title": c.get("title"),
        "status": c.get("status"), "budget_amount": c.get("budget_amount"),
        "award_amount": c.get("award_amount"), "award_coefficient": c.get("award_coefficient"),
        "province_code": c.get("province_code"), "n_documents": len(d["documents"]),
        "n_items": len(d["items"]), "observations_summary": d["observations_summary"],
    }


def _precios_familias(con, familias: list[str], a: dict) -> dict:
    data = []
    for fam in familias:
        res = queries.list_items(con, q=a.get("query") or a.get("q"), family=fam, limit=a.get("limit", 20))
        data.extend(res["data"])
    return {
        "data": data[:a.get("limit", 40)],
        "meta": {"generated_at": utcnow(), "familias": familias,
                 "aviso": "Precios unitarios de proyecto de partidas del presupuesto (categoría E). "
                          "Si la lista está vacía, no hay observaciones de esa familia en la base.",
                 "limitaciones": ["No incluye precios básicos de jornales/maquinaria si el BC3 no se ha procesado como base de precios."]},
    }


def _benchmarks(con) -> dict:
    return {
        "data": [],
        "meta": {"generated_at": utcnow(), "estado": "pendiente_de_extraccion",
                 "explicacion": "Los indicadores €/km, €/m², €/hab-eq requieren denominadores extraídos de memorias con "
                                "evidencia; no se publican cifras sin denominador acreditado.",
                 "alternativa": "Usa search_projects / compare_projects para importes por expediente."},
    }


def _analyze(con, a: dict) -> dict:
    items = a.get("items")
    if not items and a.get("bc3_base64"):
        data = base64.b64decode(a["bc3_base64"])
        b = bc3.parse_bytes(data)
        leaves, qty = b.budget_leaves(), b.quantities()
        items = [{"code": c, "description": b.concepts[c].summary, "unit": b.concepts[c].unit,
                  "quantity": qty.get(c) or 1.0, "unit_price": b.concepts[c].price}
                 for c in leaves if b.concepts.get(c) and b.concepts[c].price]
    if not items:
        return {"error": "Envía items[] o bc3_base64"}
    return queries.analyze_budget(con, items, filename=a.get("filename") or "mcp", persist=False)


def tool_list() -> list[dict]:
    return [{"name": k, "description": v["description"], "inputSchema": v["inputSchema"]} for k, v in TOOLS.items()]


def call_tool(name: str, arguments: dict | None) -> dict:
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": json.dumps({"error": f"herramienta desconocida: {name}"})}],
                "isError": True}
    init_db()
    con = connect()
    try:
        res = TOOLS[name]["fn"](con, arguments or {})
        if isinstance(res, dict) and "meta" not in res:
            res["meta"] = {"generated_at": utcnow()}
        return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, default=str)}]}
    except Exception as e:  # noqa: BLE001
        return {"content": [{"type": "text", "text": json.dumps({"error": f"{type(e).__name__}: {e}"})}],
                "isError": True}
    finally:
        con.close()


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": "InfraMetrics: precios de ingeniería y construcción en España. "
                            "Respeta las categorías de evidencia (A-E): D son estimaciones.",
        }}
    if method in ("notifications/initialized", "notifications/cancelled", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": tool_list()}}
    if method == "tools/call":
        p = msg.get("params") or {}
        return {"jsonrpc": "2.0", "id": mid, "result": call_tool(p.get("name"), p.get("arguments"))}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Método no soportado: {method}"}}


def main() -> int:
    if "--list" in sys.argv:
        print(json.dumps([t["name"] for t in tool_list()], indent=1))
        return 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}}), flush=True)
            continue
        resp = handle(msg)
        if resp is not None:
            print(json.dumps(resp, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
