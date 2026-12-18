"""Consultas de contratación para el MCP, sin descargas ni escrituras."""

import base64
import datetime as dt
import math
import statistics
from collections import defaultdict
from zoneinfo import ZoneInfo

from core.util import norm_text, utcnow
from parsers import bc3
from taxonomy import normalizer
from taxonomy.geography import PROVINCIAS
from workers.statistics import _percentile

MADRID = ZoneInfo("Europe/Madrid")


def provincia(valor):
    if not valor:
        return None
    for codigo, (nombre, *_) in PROVINCIAS.items():
        if codigo == valor.zfill(2) or norm_text(valor) in norm_text(nombre).split("/"):
            return codigo
    raise ValueError("Provincia desconocida. Utiliza el código INE de dos cifras")


def frescura(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='canales'").fetchone():
        return [{"estado": "sin sincronización verificada"}]
    resultado = []
    for r in con.execute("""SELECT s.id,s.url,c.intento,c.exito,c.actualizado,c.error,
        round((julianday('now')-julianday(c.actualizado))*24,1) horas,
        (SELECT count(*) FROM paginas_atom p WHERE p.canal=s.id AND procesada IS NULL) pendientes,
        (SELECT count(*) FROM paginas_atom p WHERE p.canal=s.id AND error IS NOT NULL) fallidas
        FROM sources s LEFT JOIN canales c ON c.id=s.id WHERE s.id IN ('placsp','agregadas','menores')"""):
        d = dict(r)
        d["estado"] = (
            "error"
            if r["error"]
            else "sin verificar"
            if r["horas"] is None
            else "desfasada"
            if r["horas"] > 36 or r["horas"] < -1
            else "cabecera reciente"
        )
        resultado.append(d)
    return resultado or [{"estado": "sin datos"}]


def estado(con, a):
    return {
        "canales": frescura(con),
        "cobertura": [
            dict(r)
            for r in con.execute("""
        SELECT source_id,contract_type,count(*) expedientes,min(published_at) desde,
        max(updated_at) ultimo_cambio,sum(CASE WHEN province_code='28' THEN 1 ELSE 0 END) madrid
        FROM contracts GROUP BY 1,2 ORDER BY 1,2""")
        ],
        "aviso": "La fecha de cabecera no acredita cobertura completa. Los canales pueden solaparse.",
    }


def plazo(texto):
    try:
        if not texto or "T" not in texto.rstrip("T"):
            return None
        fecha = dt.datetime.fromisoformat(texto)
        return (fecha if fecha.tzinfo else fecha.replace(tzinfo=MADRID)).timestamp()
    except ValueError:
        return None


def buscar(con, a, adjudicaciones=False, mercado=False):
    con.create_function("normalizar", 1, norm_text)
    con.create_function("plazo", 1, plazo)
    filtros, args = [], []

    def agregar(sql, valor):
        filtros.append(sql)
        args.append(valor)

    for clave, campo in [
        ("source", "source_id"),
        ("ccaa", "ccaa_code"),
        ("status", "status"),
        ("type", "contract_type"),
        ("buyer_id", "buyer_id"),
        ("folder", "folder_id"),
    ]:
        if a.get(clave):
            agregar("c." + campo + "=?", a[clave])
    if a.get("province"):
        agregar("c.province_code=?", provincia(a["province"]))
    if a.get("cpv"):
        agregar("instr(','||c.cpv_codes, ','||?)>0", a["cpv"])
    for token in norm_text(a.get("query")).split()[:10]:
        agregar("instr(normalizar(c.title||' '||coalesce(c.folder_id,'')),?)>0", token)
    if a.get("buyer"):
        agregar(
            "instr(normalizar(coalesce(c.buyer_name,'')||' '||coalesce(c.buyer_nif,'')),?)>0",
            norm_text(a["buyer"]),
        )
    for clave, campo in [
        ("min_budget", "c.budget_amount>="),
        ("max_budget", "c.budget_amount<="),
    ]:
        if clave in a:
            agregar(campo + "?", a[clave])
    for clave, campo in [
        ("updated_since", "c.updated_at>="),
        ("deadline_until", "substr(c.bid_deadline,1,10)<="),
        ("award_since", "a.award_date>="),
        ("award_until", "substr(a.award_date,1,10)<="),
    ]:
        if a.get(clave):
            agregar(campo + "?", dt.date.fromisoformat(a[clave]).isoformat())
    extra, join, orden = "", "", "c.updated_at DESC,c.id"
    if adjudicaciones:
        join = " JOIN awards a ON a.contract_id=c.id "
        extra = """,a.lot_number,a.winner_id,a.winner_name,a.winner_nif,a.award_date,a.amount,
                    a.amount_with_vat,a.tenders_received,a.result_code"""
        filtros.append(
            "a.winner_id IS NOT NULL AND c.status NOT IN ('RETIRADA','ANUL')"
        )
        orden = "a.award_date DESC,c.id,a.id"
        if a.get("winner"):
            agregar(
                "instr(normalizar(coalesce(a.winner_name,'')||' '||coalesce(a.winner_nif,'')),?)>0",
                norm_text(a["winner"]),
            )
    elif a.get("open_only"):
        agregar(
            "c.status='PUB' AND plazo(c.bid_deadline)>?",
            dt.datetime.now(MADRID).timestamp(),
        )
        orden = "plazo(c.bid_deadline),c.id"
    limite, offset = a.get("limit", 15), a.get("offset", 0)
    where = " AND ".join(filtros) or "1"
    if mercado:
        campo = {
            "buyer": "c.buyer_name",
            "winner": "a.winner_name",
            "province": "c.province_code",
            "cpv": "substr(c.cpv_main,1,3)",
            "year": "substr(a.award_date,1,4)",
        }[a.get("group_by", "buyer")]
        grupo = {"buyer": "c.buyer_id", "winner": "a.winner_id"}.get(
            a.get("group_by", "buyer"), campo
        )
        registros = [
            dict(r)
            for r in con.execute(
                f"""SELECT c.source_id,{grupo} clave,
            max({campo}) nombre,count(*) lotes,count(DISTINCT c.id) expedientes,
            count(DISTINCT a.winner_id) adjudicatarios,count(a.amount_with_vat) importes_con_iva,
            round(sum(a.amount_with_vat),2) suma_con_iva, count(a.tenders_received) lotes_con_ofertas,
            round(avg(a.tenders_received),2) ofertas_medias
            FROM contracts c {join} WHERE {where}
            GROUP BY c.source_id,{grupo} ORDER BY expedientes DESC,c.source_id,clave LIMIT ? OFFSET ?""",
                args + [limite + 1, offset],
            )
        ]
        return {
            "data": registros[:limite],
            "next_offset": offset + limite if len(registros) > limite else None,
            "nota": "Muestra por canal. Suma de importes pagaderos publicados, sin imputar ausentes. "
            "Un ganador representativo por lote. No sumar canales ni interpretar como ejecución real.",
        }
    filas = [
        dict(r)
        for r in con.execute(
            f"""SELECT c.id,c.source_id,c.folder_id,c.title,c.buyer_id,
        c.buyer_name,c.contract_type,c.status,c.province_code,c.ccaa_code,c.cpv_codes,c.budget_amount,
        c.estimated_amount,c.bid_deadline,c.published_at,c.updated_at,c.url {extra}
        FROM contracts c {join} WHERE {where} ORDER BY {orden} LIMIT ? OFFSET ?""",
            args + [limite + 1, offset],
        )
    ]
    return {
        "data": filas[:limite],
        "next_offset": offset + limite if len(filas) > limite else None,
        "meta": {
            "generated_at": utcnow(),
            "canales": frescura(con),
            "nota": "Cobertura parcial. Comprueba en la ficha plazos, rectificaciones e IVA. "
            "Un ganador representativo por lote. amount puede incluir IVA si falta el neto.",
        },
    }


def leer_partidas(a):
    if bool(a.get("items")) == bool(a.get("bc3_base64")):
        raise ValueError("Indica items o bc3_base64, exclusivamente")
    if a.get("items"):
        return a["items"]
    b = bc3.parse_bytes(base64.b64decode(a["bc3_base64"], validate=True))
    cantidades = b.quantities()
    return [
        {
            "code": k,
            "description": b.concepts[k].summary,
            "unit": b.concepts[k].unit,
            "quantity": cantidades.get(k),
            "unit_price": b.concepts[k].price,
        }
        for k in b.budget_leaves()
    ]


def referencia(con, item, zona, anio):
    filtros = [
        "o.item_id=?",
        "o.evidence_category='E'",
        "o.currency='EUR'",
        "o.price>0",
        "o.validation_status='valido'",
        "length(d.sha256)=64",
        "d.url<>''",
        "e.fragment<>''",
    ]
    args = [item]
    if zona:
        filtros.append("o.province_code=?")
        args.append(zona)
    if anio:
        filtros.append("substr(o.economic_date,1,4)=?")
        args.append(str(anio))
    grupos, ejemplos = defaultdict(list), []
    for r in con.execute(
        f"""SELECT DISTINCT o.id,o.contract_id,o.price,o.economic_date,d.url
        FROM price_observations o JOIN documents d ON d.id=o.document_id
        JOIN price_evidence e ON e.observation_id=o.id AND e.document_id=d.id
        WHERE {" AND ".join(filtros)} ORDER BY o.economic_date DESC,o.id""",
        args,
    ):
        if r["contract_id"] not in grupos and len(ejemplos) < 3:
            ejemplos.append(dict(r))
        grupos[r["contract_id"]].append(r["price"])
    valores = sorted(statistics.median(v) for v in grupos.values())
    return {
        "expedientes": len(valores),
        "ejemplos": ejemplos,
        "p25": _percentile(valores, 0.25),
        "mediana": _percentile(valores, 0.5),
        "p75": _percentile(valores, 0.75),
    }


def valorar(con, a):
    partidas = leer_partidas(a)
    if not 1 <= len(partidas) <= 3000:
        raise ValueError("Se requieren de 1 a 3000 partidas")
    zona = provincia(a.get("province"))
    cache, filas = {}, []
    for i, it in enumerate(partidas):
        desc, unidad = it.get("description"), it.get("unit")
        if not isinstance(desc, str) or not desc.strip() or not isinstance(unidad, str):
            raise ValueError("Se requieren descripción y unidad en cada partida")
        n = normalizer.normalize_item(desc, unidad)
        clave = n["item_id"]
        if clave not in cache:
            cache[clave] = referencia(con, clave, zona, a.get("year"))
        ref = cache[clave]
        qty, precio = it.get("quantity"), it.get("unit_price")
        for v in (qty, precio):
            if v is not None and (
                type(v) not in (int, float)
                or not math.isfinite(v)
                or not 0 <= v <= 1e12
            ):
                raise ValueError("Precio o cantidad no válidos")
        original = (
            round(qty * precio, 2) if qty is not None and precio is not None else None
        )
        motivos = []
        if qty is None:
            motivos.append("sin medición")
        if not n["unit"] or n["unit"] == "%" or n["confidence"] < 0.7:
            motivos.append("revisar equivalencia técnica")
        if ref["expedientes"] < 3:
            motivos.append("menos de tres expedientes")
        estimado = None if motivos else round(qty * ref["mediana"], 2)
        impacto = (
            round(original - estimado, 2)
            if original is not None and estimado is not None
            else None
        )
        filas.append(
            dict(
                linea=i + 1,
                codigo=it.get("code"),
                descripcion=desc[:240],
                unidad=unidad,
                cantidad=qty,
                precio=precio,
                item_id=clave,
                original=original,
                estimado=estimado,
                diferencia=impacto,
                pendiente=motivos,
                **ref,
            )
        )
    orden = sorted(filas, key=lambda f: abs(f["diferencia"] or 0), reverse=True)
    offset, limite = a.get("offset", 0), a.get("limit", 15)
    return {
        "partidas": len(filas),
        "valoradas": sum(f["estimado"] is not None for f in filas),
        "sin_importe_original": sum(f["original"] is None for f in filas),
        "original_conocido": round(sum(f["original"] or 0 for f in filas), 2),
        "estimado_parcial": round(sum(f["estimado"] or 0 for f in filas), 2),
        "diferencia_comparable": round(sum(f["diferencia"] or 0 for f in filas), 2),
        "data": orden[offset : offset + limite],
        "next_offset": offset + limite if offset + limite < len(filas) else None,
        "nota": "EUR nominales de proyecto E. Mediana por expediente. Diferencia = original menos estimado. "
        "Revisar especificaciones y mediciones. Sin inferir cantidades ni aplicar bajas.",
    }
