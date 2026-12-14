"""Geografía oficial: provincias INE, CCAA y NUTS. Sin dependencias externas."""
from __future__ import annotations

import unicodedata

# código INE provincia -> (nombre, código CCAA INE, NUTS-3 principal)
PROVINCIAS = {
    "01": ("Araba/Álava", "16", "ES211"),
    "02": ("Albacete", "07", "ES421"),
    "03": ("Alicante/Alacant", "10", "ES521"),
    "04": ("Almería", "01", "ES611"),
    "05": ("Ávila", "07", "ES411"),
    "06": ("Badajoz", "11", "ES431"),
    "07": ("Illes Balears", "04", "ES531"),
    "08": ("Barcelona", "09", "ES511"),
    "09": ("Burgos", "07", "ES412"),
    "10": ("Cáceres", "11", "ES432"),
    "11": ("Cádiz", "01", "ES612"),
    "12": ("Castellón/Castelló", "10", "ES522"),
    "13": ("Ciudad Real", "07", "ES422"),
    "14": ("Córdoba", "01", "ES613"),
    "15": ("A Coruña", "12", "ES111"),
    "16": ("Cuenca", "07", "ES423"),
    "17": ("Girona", "09", "ES512"),
    "18": ("Granada", "01", "ES614"),
    "19": ("Guadalajara", "07", "ES424"),
    "20": ("Gipuzkoa", "16", "ES212"),
    "21": ("Huelva", "01", "ES615"),
    "22": ("Huesca", "02", "ES241"),
    "23": ("Jaén", "01", "ES616"),
    "24": ("León", "07", "ES413"),
    "25": ("Lleida", "09", "ES513"),
    "26": ("La Rioja", "17", "ES230"),
    "27": ("Lugo", "12", "ES112"),
    "28": ("Madrid", "13", "ES300"),
    "29": ("Málaga", "01", "ES617"),
    "30": ("Murcia", "14", "ES620"),
    "31": ("Navarra", "15", "ES220"),
    "32": ("Ourense", "12", "ES113"),
    "33": ("Asturias", "03", "ES120"),
    "34": ("Palencia", "07", "ES414"),
    "35": ("Las Palmas", "05", "ES70"),
    "36": ("Pontevedra", "12", "ES114"),
    "37": ("Salamanca", "07", "ES415"),
    "38": ("Santa Cruz de Tenerife", "05", "ES70"),
    "39": ("Cantabria", "06", "ES130"),
    "40": ("Segovia", "07", "ES416"),
    "41": ("Sevilla", "01", "ES618"),
    "42": ("Soria", "07", "ES417"),
    "43": ("Tarragona", "09", "ES514"),
    "44": ("Teruel", "02", "ES242"),
    "45": ("Toledo", "07", "ES425"),
    "46": ("Valencia/València", "10", "ES523"),
    "47": ("Valladolid", "07", "ES418"),
    "48": ("Bizkaia", "16", "ES213"),
    "49": ("Zamora", "07", "ES419"),
    "50": ("Zaragoza", "02", "ES243"),
    "51": ("Ceuta", "18", "ES630"),
    "52": ("Melilla", "19", "ES640"),
}

CCAA = {
    "01": "Andalucía", "02": "Aragón", "03": "Principado de Asturias", "04": "Illes Balears",
    "05": "Canarias", "06": "Cantabria", "07": "Castilla y León", "08": "Castilla-La Mancha",
    "09": "Cataluña", "10": "Comunitat Valenciana", "11": "Extremadura", "12": "Galicia",
    "13": "Comunidad de Madrid", "14": "Región de Murcia", "15": "Comunidad Foral de Navarra",
    "16": "País Vasco", "17": "La Rioja", "18": "Ceuta", "19": "Melilla",
}

# NUTS-2 -> CCAA INE (para ámbitos supramunicipales)
NUTS2_CCAA = {
    "ES11": "12", "ES12": "03", "ES13": "06", "ES21": "16", "ES22": "15", "ES23": "17",
    "ES24": "02", "ES30": "13", "ES41": "07", "ES42": "08", "ES43": "11", "ES51": "09",
    "ES52": "10", "ES53": "04", "ES61": "01", "ES62": "14", "ES63": "18", "ES64": "19",
    "ES70": "05",
}

# NUTS-3 -> provincia INE (incluye islas y ciudades autónomas)
NUTS3_PROV = {
    "ES111": "15", "ES112": "27", "ES113": "32", "ES114": "36",
    "ES120": "33", "ES130": "39",
    "ES211": "01", "ES212": "20", "ES213": "48",
    "ES220": "31", "ES230": "26",
    "ES241": "22", "ES242": "44", "ES243": "50",
    "ES300": "28",
    "ES411": "05", "ES412": "09", "ES413": "24", "ES414": "34",
    "ES415": "37", "ES416": "40", "ES417": "42", "ES418": "47", "ES419": "49",
    "ES421": "02", "ES422": "13", "ES423": "16", "ES424": "19", "ES425": "45",
    "ES431": "06", "ES432": "10",
    "ES511": "08", "ES512": "17", "ES513": "25", "ES514": "43",
    "ES521": "03", "ES522": "12", "ES523": "46",
    "ES531": "07", "ES532": "07", "ES533": "07",
    "ES611": "04", "ES612": "11", "ES613": "14", "ES614": "18", "ES615": "21",
    "ES616": "23", "ES617": "29", "ES618": "41",
    "ES620": "30", "ES630": "51", "ES640": "52",
    "ES701": "35", "ES702": "38", "ES703": "38", "ES704": "35",
    "ES705": "35", "ES706": "38", "ES707": "38", "ES708": "35", "ES709": "38",
}


def _norm(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("(", " ").replace(")", " ").replace("/", " ").replace("-", " ")
    return " ".join(s.split())


NAME_TO_PROV: dict[str, str] = {}
for _code, (_name, _ccaa, _nuts) in PROVINCIAS.items():
    NAME_TO_PROV[_norm(_name)] = _code
# alias habituales
_alias = {
    "alava": "01", "araba": "01", "alicante": "03", "alacant": "03", "castellon": "12",
    "castello": "12", "valencia": "46", "la coruna": "15", "coruna": "15", "a coruna": "15",
    "girona": "17", "gerona": "17", "lleida": "25", "lerida": "25", "bizkaia": "48",
    "vizcaya": "48", "gipuzkoa": "20", "guipuzcoa": "20", "ourense": "32", "orense": "32",
    "mallorca": "07", "menorca": "07", "eivissa": "07", "ibiza": "07", "formentera": "07",
    "gran canaria": "35", "lanzarote": "35", "fuerteventura": "35", "tenerife": "38",
    "la palma": "38", "la gomera": "38", "el hierro": "38", "madrid": "28",
    "comunidad de madrid": "28", "region de murcia": "30", "murcia": "30",
    "navarra": "31", "comunidad foral de navarra": "31", "asturias": "33",
    "principado de asturias": "33", "la rioja": "26", "cantabria": "39",
    "illes balears": "07", "islas baleares": "07", "baleares": "07",
}
NAME_TO_PROV.update({_norm(k): v for k, v in _alias.items()})
# nombres de CCAA que no son provincia: no se asignan por nombre a una provincia
_CCAA_NO_PROV = {_norm(v) for v in CCAA.values()}


def province_from_nuts(code: str | None) -> str | None:
    if not code:
        return None
    c = code.strip().upper()
    return NUTS3_PROV.get(c)


def province_from_name(name: str | None) -> str | None:
    n = _norm(name)
    if not n or n in _CCAA_NO_PROV:
        return None
    return NAME_TO_PROV.get(n)


def ccaa_from_province(prov: str | None) -> str | None:
    if not prov:
        return None
    p = PROVINCIAS.get(prov.zfill(2))
    return p[1] if p else None


def ccaa_from_nuts2(code: str | None) -> str | None:
    if not code:
        return None
    return NUTS2_CCAA.get(code.strip().upper()[:4])


def resolve_location(nuts: str | None, name: str | None) -> tuple[str | None, str | None, str | None]:
    """Devuelve (provincia, ccaa, método)."""
    prov = province_from_nuts(nuts)
    if prov:
        return prov, ccaa_from_province(prov), "nuts3"
    c = (nuts or "").strip().upper()
    if len(c) == 4 and c in NUTS2_CCAA:
        return None, NUTS2_CCAA[c], "nuts2"
    prov = province_from_name(name)
    if prov:
        return prov, ccaa_from_province(prov), "nombre"
    return None, None, None


def province_from_postal(postal: str | None) -> str | None:
    if not postal:
        return None
    p = str(postal).strip()[:2]
    return p if p in PROVINCIAS else None
