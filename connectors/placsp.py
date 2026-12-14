"""Conector de la Plataforma de Contratación del Sector Público (PLACSP).

Fuente oficial: sindicación ATOM de perfiles de contratante (sindicacion_643),
archivos mensuales/anuales y páginas de detalle de expediente.

- No usa credenciales.
- Lee el feed con iterparse (bajo consumo de memoria).
- Extrae contrato, lotes, adjudicaciones, documentos generales y referencias
  documentales (PCAP y PPT) que ya viajan en el propio ATOM.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Iterator
from xml.etree.ElementTree import Element, iterparse

from core.util import norm_text, parse_fiebd_date
from taxonomy.geography import (
    NUTS2_CCAA, ccaa_from_province, province_from_nuts, province_from_postal,
    province_from_name, resolve_location,
)

FUENTE_ID = "placsp"
FEED_ACTUAL = (
    "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/"
    "licitacionesPerfilesContratanteCompleto3.atom"
)
FEED_MENSUAL = (
    "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/"
    "licitacionesPerfilesContratanteCompleto3_{ym}.zip"
)

TIPO_CONTRATO = {"1": "suministro", "2": "servicios", "3": "obras"}
ESTADO = {
    "PUB": "publicada", "ADJ": "adjudicada", "RES": "resuelta",
    "EV": "en_evaluacion", "PRE": "anuncio_previo", "ANUL": "anulada",
}
# Códigos CPV que consideramos parte del ámbito construcción/ingeniería
CPV_CONSTRUCCION_PREFIJOS = ("45", "44", "71")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _strip(elem: Element) -> Element:
    for x in elem.iter():
        if "}" in x.tag:
            x.tag = _local(x.tag)
    return elem


def _txt(elem: Element | None, path: str) -> str | None:
    if elem is None:
        return None
    e = elem.find(path)
    if e is None or e.text is None:
        return None
    t = e.text.strip()
    return t or None


def _f(elem: Element | None, path: str) -> float | None:
    t = _txt(elem, path)
    if t is None:
        return None
    try:
        return float(t.replace(",", "."))
    except ValueError:
        return None


def _party(elem: Element | None) -> dict:
    out = {"name": None, "nif": None, "dir3": None, "city": None, "postal": None, "website": None}
    if elem is None:
        return out
    for pid in elem.iter("PartyIdentification"):
        sid = pid.find("ID")
        if sid is None:
            continue
        scheme = (sid.get("schemeName") or "").upper()
        if scheme == "NIF" and not out["nif"]:
            out["nif"] = (sid.text or "").strip() or None
        elif scheme == "DIR3" and not out["dir3"]:
            out["dir3"] = (sid.text or "").strip() or None
    out["name"] = _txt(elem, "PartyName/Name") or _txt(elem, "Name")
    out["city"] = _txt(elem, "PostalAddress/CityName") or _txt(elem, "PhysicalLocation/Address/CityName")
    out["postal"] = _txt(elem, "PostalAddress/PostalZone") or _txt(elem, "PhysicalLocation/Address/PostalZone")
    out["website"] = _txt(elem, "WebsiteURI")
    return out


def _location(elem: Element | None) -> dict:
    """Extrae ubicación de ejecución de un ProcurementProject o RealizedLocation."""
    out = {"name": None, "nuts": None, "postal": None, "city": None,
           "province": None, "ccaa": None, "method": None}
    if elem is None:
        return out
    loc = elem if elem.tag == "RealizedLocation" else elem.find("RealizedLocation")
    if loc is None:
        return out
    out["name"] = _txt(loc, "CountrySubentity")
    out["nuts"] = _txt(loc, "CountrySubentityCode")
    out["postal"] = _txt(loc, "Address/PostalZone")
    out["city"] = _txt(loc, "Address/CityName")
    prov, ccaa, method = resolve_location(out["nuts"], out["name"])
    if not prov and out["postal"]:
        p = province_from_postal(out["postal"])
        if p:
            prov, ccaa, method = p, ccaa_from_province(p), "postal"
    out["province"], out["ccaa"], out["method"] = prov, ccaa, method
    return out


def _cpvs(elem: Element | None) -> list[str]:
    codes: list[str] = []
    if elem is None:
        return codes
    for c in elem.iter("ItemClassificationCode"):
        t = (c.text or "").strip()
        if re.fullmatch(r"\d{4,8}", t) and t not in codes:
            codes.append(t)
    return codes


def _budget(elem: Element | None) -> dict:
    out = {"estimated": None, "total": None, "tax_exclusive": None}
    if elem is None:
        return out
    b = elem.find("BudgetAmount")
    if b is None:
        return out
    out["estimated"] = _f(b, "EstimatedOverallContractAmount")
    out["total"] = _f(b, "TotalAmount")
    out["tax_exclusive"] = _f(b, "TaxExclusiveAmount")
    return out


def _docs(elem: Element) -> list[dict]:
    """Documentos generales + referencias legales/técnicas del expediente."""
    docs: list[dict] = []

    def add(uri: str | None, title: str | None, dtype: str | None, pub: str | None = None):
        if not uri:
            return
        uri = uri.strip()
        if not uri.startswith("http"):
            return
        title_clean = (title or "").strip() or None
        docs.append({
            "url": uri,
            "title": title_clean,
            "doc_type": dtype or _doc_type_from_name(title_clean) or "general",
            "publication_date": pub,
        })

    for gd in elem.findall("GeneralDocument"):
        ref = gd.find("GeneralDocumentDocumentReference")
        if ref is None:
            continue
        uri = _txt(ref, "Attachment/ExternalReference/URI")
        fname = _txt(ref, "Attachment/ExternalReference/FileName")
        fname = fname.replace("\\", "/").rsplit("/", 1)[-1] if fname else None
        dcode = _txt(ref, "DocumentTypeCode")
        add(uri, fname or _txt(ref, "ID"), _doc_type_from_name(fname or _txt(ref, "ID")) or f"general_{dcode or 'doc'}")

    for tag, dtype in (("LegalDocumentReference", "pliego_clausulas_administrativas"),
                       ("TechnicalDocumentReference", "pliego_prescripciones_tecnicas")):
        for ref in elem.findall(tag):
            uri = _txt(ref, "Attachment/ExternalReference/URI")
            fname = _txt(ref, "Attachment/ExternalReference/FileName")
            add(uri, fname or _txt(ref, "ID") or dtype, dtype)

    # algunos feeds traen documentos adicionales en AdditionalDocumentReference
    for ref in elem.iter("AdditionalDocumentReference"):
        uri = _txt(ref, "Attachment/ExternalReference/URI")
        fname = _txt(ref, "Attachment/ExternalReference/FileName")
        add(uri, fname or _txt(ref, "ID"), _doc_type_from_name(fname) or "general")
    return docs


def _doc_type_from_name(name: str | None) -> str | None:
    if not name:
        return None
    n = norm_text(name)
    if "bc3" in n or n.endswith(".bc3"):
        return "presupuesto_bc3"
    if "medicion" in n or "medid" in n or "amidament" in n:
        return "mediciones"
    if ("cuadro" in n and "precio" in n) or n.startswith("pem") or "precios descompuestos" in n:
        return "cuadro_precios"
    if "presupuesto" in n and ("proyecto" in n or "ejecucion" in n or "pbe" in n or "pbl" in n):
        return "presupuesto_proyecto"
    if "presupuesto" in n:
        return "presupuesto"
    if "proyecto" in n or "proyecto" in n:
        return "proyecto"
    if "clausula" in n or "pcap" in n:
        return "pliego_clausulas_administrativas"
    if "prescripcion" in n or "ppt" in n or "pliego tecnico" in n:
        return "pliego_prescripciones_tecnicas"
    if "pliego" in n:
        return "pliego"
    if "adjudic" in n or "resolucion" in n:
        return "adjudicacion"
    if "formaliz" in n or n.startswith("contrato"):
        return "contrato"
    if "anuncio" in n or "licitacion" in n:
        return "anuncio"
    if "acta" in n:
        return "acta"
    if "estudio" in n and ("seguridad" in n or "impacto" in n or "geotec" in n):
        return "estudio"
    if "informe" in n or "memoria" in n:
        return "informe"
    if "anexo" in n:
        return "anexo"
    if "plan" in n and ("obra" in n or "trabajo" in n):
        return "plan_obra"
    return None


def _notice_dates(elem: Element) -> tuple[str | None, str | None]:
    """Devuelve (primera publicación, última publicación) a partir de ValidNoticeInfo."""
    dates: list[str] = []
    for vni in elem.findall("ValidNoticeInfo"):
        for ref in vni.iter("AdditionalPublicationDocumentReference"):
            d = _txt(ref, "IssueDate")
            if d:
                dates.append(d)
        for ref in vni.iter("AdditionalPublicationRequest"):
            d = _txt(ref, "SendDate")
            if d:
                dates.append(d[:10])
    if not dates:
        return None, None
    dates.sort()
    return dates[0], dates[-1]


def _deadline(elem: Element) -> str | None:
    d = _txt(elem, "TenderingProcess/TenderSubmissionDeadlinePeriod/EndDate")
    if d:
        t = _txt(elem, "TenderingProcess/TenderSubmissionDeadlinePeriod/EndTime") or ""
        return (d + "T" + t).strip()
    return None


def _award(elem: Element, lot_default: str | None) -> dict | None:
    tr = elem
    wp = tr.find("WinningParty")
    party = _party(wp)
    lot = _txt(tr, "AwardedTenderedProject/ProcurementProjectLotID") or lot_default
    amount = _f(tr, "AwardedTenderedProject/LegalMonetaryTotal/TaxExclusiveAmount")
    if amount is None:
        amount = _f(tr, "AwardedTenderedProject/LegalMonetaryTotal/PayableAmount")
    return {
        "lot_number": str(lot) if lot is not None else None,
        "result_code": _txt(tr, "ResultCode"),
        "description": _txt(tr, "Description"),
        "award_date": _txt(tr, "AwardDate"),
        "amount": amount,
        "amount_with_vat": _f(tr, "AwardedTenderedProject/LegalMonetaryTotal/PayableAmount"),
        "tenders_received": int(_f(tr, "ReceivedTenderQuantity") or 0) or None,
        "lower_amount": _f(tr, "LowerTenderAmount"),
        "higher_amount": _f(tr, "HigherTenderAmount"),
        "winner_name": party["name"],
        "winner_nif": party["nif"],
        "winner_city": party["city"],
    }


def parse_entry(entry: Element) -> dict | None:
    """Convierte un <entry> del feed en un diccionario normalizado."""
    _strip(entry)
    f = entry.find("ContractFolderStatus")
    if f is None:
        return None
    folder_id = _txt(f, "ContractFolderID")
    if not folder_id:
        return None

    lcp = f.find("LocatedContractingParty")
    buyer_party = lcp.find("Party") if lcp is not None else None
    buyer = _party(buyer_party)
    buyer_level = _txt(lcp, "ContractingPartyTypeCode")
    buyer_parent = _txt(lcp, "ParentLocatedParty/PartyName/Name")

    project = f.find("ProcurementProject")
    title = _txt(project, "Name") or _txt(entry, "title")
    type_code = _txt(project, "TypeCode")
    subtype = _txt(project, "SubTypeCode")
    budget = _budget(project)
    cpvs = _cpvs(project)
    loc = _location(project)
    duration = _txt(project, "PlannedPeriod/DurationMeasure")

    lots: list[dict] = []
    lot_cpvs: list[str] = []
    for lp in f.findall("ProcurementProjectLot"):
        lid = _txt(lp, "ID")
        lproj = lp.find("ProcurementProject")
        lb = _budget(lproj)
        lcpv = _cpvs(lproj)
        lot_cpvs.extend(lcpv)
        lloc = _location(lproj)
        lots.append({
            "lot_number": str(lid) if lid is not None else None,
            "title": _txt(lproj, "Name"),
            "budget_amount": lb["tax_exclusive"] or lb["estimated"] or lb["total"],
            "cpv_codes": ",".join(lcpv) or None,
            "location": lloc,
        })

    awards = []
    for tr in f.findall("TenderResult"):
        a = _award(tr, None)
        if a:
            awards.append(a)

    docs = _docs(f)
    # documentos que puedan colgar de los lotes
    for lp in f.findall("ProcurementProjectLot"):
        docs.extend(_docs(lp))

    first_pub, last_pub = _notice_dates(f)
    if not first_pub:
        first_pub = _txt(entry, "updated")

    link_el = entry.find("link")
    url = link_el.get("href") if link_el is not None else None

    all_cpvs = cpvs + [c for c in lot_cpvs if c not in cpvs]
    cpv_main = all_cpvs[0] if all_cpvs else None
    is_construction = int(
        type_code == "3" or any(c.startswith("45") for c in all_cpvs)
    )

    return {
        "folder_id": folder_id,
        "ted_id": _txt(f, "UUID"),
        "status": _txt(f, "ContractFolderStatusCode"),
        "title": title,
        "summary": _txt(entry, "summary"),
        "updated_at": _txt(entry, "updated"),
        "url": url,
        "buyer": {
            "name": buyer["name"], "nif": buyer["nif"], "dir3": buyer["dir3"],
            "city": buyer["city"], "postal": buyer["postal"], "website": buyer["website"],
            "level": buyer_level, "parent": buyer_parent,
        },
        "project": {
            "title": title,
            "type_code": type_code,
            "subtype_code": subtype,
            "cpv_codes": all_cpvs,
            "cpv_main": cpv_main,
            "budget_amount": budget["tax_exclusive"] or budget["estimated"] or budget["total"],
            "budget_total": budget["total"],
            "estimated_amount": budget["estimated"],
            "duration_months": float(duration) if duration else None,
            "location": loc,
        },
        "lots": lots,
        "awards": awards,
        "documents": docs,
        "bid_deadline": _deadline(f),
        "published_at": first_pub,
        "last_notice_at": last_pub,
        "procedure_type": _txt(f, "TenderingProcess/ProcedureCode"),
        "is_construction": is_construction,
    }


def iter_entries_bytes(data: bytes) -> Iterator[Element]:
    """Itera los <entry> de un XML en bytes sin cargar el árbol completo."""
    for event, elem in iterparse(io.BytesIO(data), events=("end",)):
        if _local(elem.tag) == "entry":
            yield elem
            elem.clear()


def _iter_fileobj(fh) -> Iterator[Element]:
    for _event, elem in iterparse(fh, events=("end",)):
        if _local(elem.tag) == "entry":
            yield elem
            elem.clear()


def iter_feed_file(path: str | Path) -> Iterator[Element]:
    """Admite .atom/.xml o .zip con uno o varios .atom dentro (streaming)."""
    p = Path(path)
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                if name.lower().endswith((".atom", ".xml")):
                    with z.open(name) as fh:
                        yield from _iter_fileobj(fh)
    else:
        with open(p, "rb") as fh:
            yield from _iter_fileobj(fh)


def feed_bytes_from_zip(zf: zipfile.ZipFile, name: str) -> bytes:
    with zf.open(name) as fh:
        return fh.read()
