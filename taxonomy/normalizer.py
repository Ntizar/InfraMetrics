"""Normalización determinista de partidas a la taxonomía InfraMetrics.

Nivel 0 (sin IA): reglas de familia/subfamilia por palabra clave, extracción de
atributos técnicos con expresiones regulares y código canónico estable.
El código canónico es `familia-subfamilia-atributos-unidad`; el ID permanente es
`IM-` + 10 hex del SHA-256 del código, de modo que el mismo concepto reciba siempre
el mismo identificador aunque se reprocese el histórico.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core.util import norm_text, sha256_text

_FAMILIES_PATH = Path(__file__).resolve().parent / "families.json"
_DATA = json.loads(_FAMILIES_PATH.read_text(encoding="utf-8"))
UNITS = _DATA["units"]
FAMILIES = _DATA["families"]
FAMILY_BY_ID = {f["id"]: f for f in FAMILIES}

_UNIT_MAP: dict[str, str] = {}
for canon, variants in UNITS.items():
    _UNIT_MAP[canon.lower()] = canon
    for v in variants:
        _UNIT_MAP[norm_text(v)] = canon


def normalize_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    n = norm_text(raw).replace(".", "").replace(" ", "")
    if n in _UNIT_MAP:
        return _UNIT_MAP[n]
    n2 = norm_text(raw)
    return _UNIT_MAP.get(n2)


# Un keyword solo cuenta si empieza en frontera de palabra (y admite plural s/es).
# Sin esto, p. ej. 'ha ' (Hormigón Armado) casaba dentro de «cincha de atado» o «hecha a»
# y metía muebles, canchas y dinosaurios de madera en el mismo cubo que el HA-25.
_KW_HA = re.compile(r"(?<![a-z0-9])(?:ha|hm)\s*[- ]?\s*\d{2}(?![a-z0-9])")
_KW_REBAR = re.compile(r"(?<![a-z0-9])(?:b\s?500|b\s?400)[a-z]?(?![a-z0-9])")
_KW_RE: dict[str, re.Pattern] = {}
_KW_HEAD = 170  # la familia se decide por el arranque descriptivo, no por menciones lejanas


def _kw_hit(kw: str, t: str) -> bool:
    kw = (kw or "").strip()
    if not kw:
        return False
    if kw in ("ha-", "ha", "hm-", "hm"):
        return _KW_HA.search(t) is not None
    if kw in ("b500", "b400"):
        return _KW_REBAR.search(t) is not None
    p = _KW_RE.get(kw)
    if p is None:
        p = re.compile(r"(?<![a-z0-9])" + re.escape(kw) + r"(?:s|es)?(?![a-z0-9])")
        _KW_RE[kw] = p
    return p.search(t) is not None


def classify_family(text_norm: str) -> tuple[str, str, str]:
    """Devuelve (familia, subfamilia, sector). Primer acierto según prioridad del JSON."""
    t = text_norm[:_KW_HEAD]
    for fam in FAMILIES:
        for kw in fam.get("keywords") or []:
            if _kw_hit(kw, t):
                sub = "general"
                for sf in fam.get("subfamilies") or []:
                    if any(_kw_hit(k, t) for k in sf.get("keywords") or []):
                        sub = sf["id"]
                        break
                return fam["id"], sub, fam.get("sector", "varios")
    return "varios", "general", "varios"


def _m(regex: str, text: str, group: int = 1, flags: int = 0) -> str | None:
    m = re.search(regex, text, flags)
    if not m:
        return None
    return m.group(group).strip() or None


def _num(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


# atributos que de verdad discriminan un concepto (los que parten el código)
DISCRIMINANTES = frozenset({
    "resistencia", "dn_mm", "pn", "sdr", "tipo", "diametro_mm",
    "formato", "mezcla", "espesor_cm", "tipo_riego", "elemento",
})

_SUBTIPO_STOP = frozenset("""
de la el los las un una uno unos unas y o u e a en con sin por para del al se su sus lo le les que como mas menos entre sobre tras durante segun
obra proyecto trabajos unidad partida suministro instalacion colocacion montaje ejecucion demolicion excavacion retirada transporte carga desmontaje movimiento
relleno extendido compactacion pruebas formacion construccion fabricacion pintura reposicion par juego conjunto equipo elemento material sistema
mano tipo clase modelo marca varios general instalado instalada colocado colocada montado montada""".split())


def extract_subtype(text_norm: str) -> str | None:
    """Primer sustantivo con contenido de la descripción: parte el cajón genérico (familia+unidad)
    en objetos comparables (luminaria, cable, puerta, arqueta…). Determinista, sin IA."""
    for w in text_norm.split():
        if len(w) < 4 or w.isdigit() or w in _SUBTIPO_STOP:
            continue
        if w.startswith(("instala", "coloca", "monta", "suminis", "ejecu", "realiz", "desmon", "retir", "transp")):
            continue
        return w[:24]
    return None


def extract_attributes(text_norm: str, family: str, subfamily: str) -> dict:
    """Atributos técnicos verificables (no se inventan: solo lo que aparece en el texto)."""
    a: dict = {}
    t = text_norm

    if family == "hormigones":
        m = re.search(r"\b(h[am])[- ]?(\d{2})\b", t)
        if m:
            a["tipo"] = "HA" if m.group(1) == "ha" else "HM"
            a["resistencia"] = m.group(2)
            # HA-30/B/20/IIa
            tail = re.match(r"\s*/\s*([ab])\s*/\s*(\d{1,2})\s*/\s*([a-z0-9]+)", t[m.end():])
            if tail:
                a["consistencia"] = tail.group(1).upper()
                a["tamano_arido_mm"] = tail.group(2)
                a["exposicion"] = tail.group(3).upper()
        if "bombe" in t:
            a["bombeado"] = True
        if "gunita" in t:
            a["gunitado"] = True

    elif family == "tuberias":
        a["material"] = subfamily if subfamily != "general" else None
        dn = _m(r"\bdn\s*[- ]?(\d{2,4})\b", t) or _m(r"(?:diametro|ø|d)\s*(?:nominal\s*)?(\d{2,4})\s*mm", t)
        if dn:
            a["dn_mm"] = int(dn)
        pn = _m(r"\bpn\s*[- ]?(\d{1,2})\b", t)
        if pn:
            a["pn"] = int(pn)
        sdr = _m(r"\bsdr\s*[- ]?(\d{2})\b", t)
        if sdr:
            a["sdr"] = int(sdr)
        if "electrofusion" in t:
            a["union"] = "electrofusion"
        elif "brida" in t:
            a["union"] = "brida"
        elif "junta" in t:
            a["union"] = "junta"
        a["suministro"] = "suministro" in t and "instalacion" not in t and "colocacion" not in t
        a["instalacion"] = any(k in t for k in ("instalad", "colocad", "montad", "incluye instalacion"))
        a["excavacion_incluida"] = "excavacion incluida" in t or "incluida la excavacion" in t
        a["pruebas"] = "prueba" in t
        if not a.get("material"):
            a.pop("material")

    elif family == "aceros":
        m = re.search(r"\bb\s?500\s?([a-z]?)\b", t)
        if m:
            a["tipo"] = "B500" + (m.group(1).upper() if m.group(1) else "")
        elif "b 400" in t or "b400" in t:
            a["tipo"] = "B400"
        elif "inoxidable" in t:
            a["tipo"] = "inoxidable"
        elif "laminado" in t or "perfil" in t:
            a["tipo"] = "laminado"
        diam = _m(r"(?:diametro|ø|d)\s*(\d{1,2})\s*mm", t) or _m(r"\b(\d{1,2})\s*mm\b", t)
        if diam:
            a["diametro_mm"] = int(diam)
        if "malla" in t:
            a["formato"] = "malla"
        elif "barra" in t or "corrugado" in t:
            a["formato"] = "barra"

    elif family == "mezclas_bituminosas":
        m = re.search(r"\b(ac|bbtm|btv|dts|pa|mas)\s?(\d{1,2})\b", t)
        if m:
            a["mezcla"] = (m.group(1) + m.group(2)).upper()
        if subfamily == "riego":
            if "imprimacion" in t:
                a["tipo_riego"] = "imprimacion"
            elif "adhesion" in t or "adherencia" in t:
                a["tipo_riego"] = "adherencia"
        esp = _m(r"(?:e\s*=\s*|espesor\s*(?:de\s*)?)(\d{1,2}(?:[.,]\d+)?)\s*cm", t) or _m(r"\b(\d{1,2})\s*cm\b", t)
        if esp and subfamily != "riego":
            a["espesor_cm"] = float(esp.replace(",", "."))

    elif family in ("encofrados", "cimentaciones", "excavaciones", "demoliciones", "drenaje", "valvulas", "bombas"):
        if family == "encofrados":
            a["elemento"] = subfamily
        esp = _m(r"(?:e\s*=\s*|espesor\s*(?:de\s*)?)(\d{1,2}(?:[.,]\d+)?)\s*cm", t)
        if esp:
            a["espesor_cm"] = float(esp.replace(",", "."))

    return {k: v for k, v in a.items() if v is not None}


def _code_parts(family: str, subfamily: str, attrs: dict, unit: str | None) -> list[str]:
    parts = [family]
    if subfamily and subfamily != "general" and family not in ("hormigones",):
        # En hormigones el tipo HA/HM y la resistencia ya discriminan; "armado/masa" no parte el concepto.
        parts.append(subfamily)
    if family == "hormigones":
        if attrs.get("tipo"):
            parts.append(attrs["tipo"].lower() + (attrs.get("resistencia") or ""))
    elif family == "tuberias":
        if attrs.get("dn_mm"):
            parts.append("dn" + str(attrs["dn_mm"]))
        if attrs.get("pn"):
            parts.append("pn" + str(attrs["pn"]))
        if attrs.get("sdr"):
            parts.append("sdr" + str(attrs["sdr"]))
        if attrs.get("instalacion"):
            parts.append("instalada")
    elif family == "aceros":
        if attrs.get("tipo"):
            parts.append(re.sub(r"[^a-z0-9]", "", attrs["tipo"].lower()))
        if attrs.get("diametro_mm"):
            parts.append(str(attrs["diametro_mm"]) + "mm")
    elif family == "mezclas_bituminosas":
        if attrs.get("mezcla"):
            parts.append(attrs["mezcla"].lower())
        if attrs.get("espesor_cm"):
            parts.append(str(attrs["espesor_cm"]).replace(".", "_") + "cm")
        if attrs.get("tipo_riego"):
            parts.append(attrs["tipo_riego"])
    else:
        if attrs.get("espesor_cm"):
            parts.append(str(attrs["espesor_cm"]).replace(".", "_") + "cm")
    if attrs.get("subtipo"):
        parts.append(attrs["subtipo"])
    if unit:
        parts.append(unit)
    return parts


def _name_for(family: str, subfamily: str, attrs: dict, unit: str | None, fallback: str) -> str:
    fam_name = FAMILY_BY_ID.get(family, {}).get("name", family)
    if family == "hormigones" and attrs.get("tipo"):
        base = f"Hormigón {attrs['tipo']}-{attrs.get('resistencia', '')}".strip()
        if attrs.get("bombeado"):
            base += " bombeado"
    elif family == "tuberias":
        mat = attrs.get("material") or "genérica"
        base = f"Tubería {mat}"
        if attrs.get("dn_mm"):
            base += f" DN{attrs['dn_mm']}"
        if attrs.get("instalacion"):
            base += " instalada"
        elif attrs.get("suministro"):
            base += " (suministro)"
    elif family == "aceros":
        base = f"Acero {attrs.get('tipo', '')}".strip()
        if attrs.get("diametro_mm"):
            base += f" Ø{attrs['diametro_mm']} mm"
    elif family == "mezclas_bituminosas":
        base = attrs.get("mezcla") or fam_name
        if attrs.get("espesor_cm"):
            base += f" e={attrs['espesor_cm']} cm"
        if attrs.get("tipo_riego"):
            base += f" ({attrs['tipo_riego']})"
    else:
        base = fam_name
        if subfamily and subfamily != "general":
            base += f" · {subfamily}"
        if attrs.get("espesor_cm"):
            base += f" e={attrs['espesor_cm']} cm"
    if attrs.get("subtipo"):
        base += f" · {attrs['subtipo']}"
    if unit:
        base += f" [{unit}]"
    return base[:180] or fallback[:180]


def normalize_item(description: str | None, unit_raw: str | None) -> dict:
    """Clasifica y normaliza una partida. No usa IA. Determinista."""
    desc = (description or "").strip()
    t = norm_text(desc)
    unit = normalize_unit(unit_raw)
    family, subfamily, sector = classify_family(t)
    attrs = extract_attributes(t, family, subfamily)
    if family != "varios" and not (set(attrs) & DISCRIMINANTES):
        st = extract_subtype(t)
        if st:
            attrs["subtipo"] = st
    if family == "varios":
        # No meter partidas heterogéneas en un único cajón: cada descripción distinta es su
        # propio concepto (confianza baja), para no mezclar precios que no son comparables.
        slug = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:64] or "sin-descripcion"
        code = f"varios-{slug}-{unit or 'su'}"[:120]
        item_id = "IM-" + sha256_text(code)[:10]
        name = ((desc or slug)[:110] + (f" [{unit}]" if unit else ""))[:120]
        return {
            "code": code,
            "item_id": item_id,
            "name": name,
            "family": family,
            "family_name": FAMILY_BY_ID.get(family, {}).get("name", family),
            "subfamily": subfamily,
            "sector": sector,
            "unit": unit,
            "attributes": {},
            "confidence": 0.3,
            "method": "reglas_v1",
        }
    parts = _code_parts(family, subfamily, attrs, unit)
    code = "-".join(parts)
    code = re.sub(r"-{2,}", "-", code).strip("-") or "varios-general"
    item_id = "IM-" + sha256_text(code)[:10]
    name = _name_for(family, subfamily, attrs, unit, desc or code)
    if family == "varios":
        conf = 0.35
    elif unit is None:
        conf = 0.6
    else:
        conf = 0.88 if (set(attrs) - {"subtipo"}) else 0.82
    return {
        "code": code,
        "item_id": item_id,
        "name": name,
        "family": family,
        "family_name": FAMILY_BY_ID.get(family, {}).get("name", family),
        "subfamily": subfamily,
        "sector": sector,
        "unit": unit,
        "attributes": attrs,
        "confidence": conf,
        "method": "reglas_v1",
    }
