"""Parser FIEBDC-3 / BC3 (presupuestos y bases de precios de construcción).

Soporta las versiones 3/98 a 3/2024 en lo esencial: ~V, ~K, ~C, ~D, ~Y, ~T, ~M, ~N, ~A.
Los registros pueden ocupar varias líneas: la especificación permite saltos de línea
antes de los separadores `~`, `|` y `\\`, y el parser los une antes de trocear.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from core.util import parse_fiebd_date, parse_es_number

PARSER_VERSION = "1.0.0"

# tipos de concepto FIEBDC: 0 sin clasificar, 1 mano de obra, 2 maquinaria, 3 materiales,
# 4 (convención de facto) unidad de obra / partida, '%' porcentaje.
TIPO_CONCEPTO = {
    "0": "sin_clasificar", "1": "mano_de_obra", "2": "maquinaria",
    "3": "material", "4": "unidad_de_obra", "%": "porcentaje",
}


@dataclass
class Concepto:
    code: str
    unit: str = ""
    summary: str = ""
    price: float | None = None
    date_raw: str = ""
    date_iso: str | None = None
    ctype: str = ""
    text: str = ""
    codes: list[str] = field(default_factory=list)
    structural: bool = False  # capítulo detectado por estructura (~D), no por sufijo '#'

    @property
    def is_chapter(self) -> bool:
        return self.code.endswith("#") or (self.structural and not self.code.endswith("##"))

    @property
    def is_root(self) -> bool:
        return self.code.endswith("##")

    @property
    def kind(self) -> str:
        if self.is_root:
            return "raiz"
        if self.is_chapter:
            return "capitulo"
        return TIPO_CONCEPTO.get(self.ctype, "sin_clasificar")


@dataclass
class BC3:
    version: dict
    concepts: dict[str, Concepto]
    children: dict[str, list[dict]]
    measurements: list[dict]
    keys: dict[str, list[str]]
    root: str | None = None

    def partidas(self) -> dict[str, Concepto]:
        """Conceptos que son unidad de obra (partida) y no capítulo."""
        measured = {m["child"] for m in self.measurements}
        out: dict[str, Concepto] = {}
        for code, c in self.concepts.items():
            if c.is_chapter:
                continue
            kids = self.children.get(code) or []
            basic_kids = [k for k in kids if self.concepts.get(k["child"]) and
                          self.concepts[k["child"]].kind in ("material", "mano_de_obra", "maquinaria")
                          or k["child"].startswith("%")]
            if c.ctype == "4" or code in measured or basic_kids:
                out[code] = c
        return out

    def chapter_of(self) -> dict[str, str]:
        """Mapa partida -> capítulo de primer nivel (hijo directo de la raíz)."""
        out: dict[str, str] = {}
        root = self.root
        if not root:
            # raíz implícita: el capítulo sin padre
            chapter_parents = {m["child"] for kids in self.children.values() for m in kids} & set(self.children)
            roots = [c for c in self.children if c.endswith("#") and c not in chapter_parents and c != root]
            if len(roots) >= 1:
                # puede haber varios capítulos de primer nivel
                for ch in roots:
                    self._walk(ch, ch, out)
                return out
        if root:
            self._walk(root, None, out)
        return out

    def _walk(self, node: str, top: str | None, out: dict[str, str]) -> None:
        for kid in self.children.get(node, []):
            child = kid["child"]
            c = self.concepts.get(child)
            if c is not None and c.is_chapter:
                self._walk(child, child if top is None else top, out)
            else:
                if top:
                    out[child] = top

    def decomposition(self, code: str) -> list[dict]:
        return self.children.get(code, [])

    def chapters(self) -> dict[str, dict]:
        """Capítulos del árbol presupuestario: código -> {title, price, parent, level}."""
        out: dict[str, dict] = {}

        def walk(node: str, parent: str | None, level: int) -> None:
            for k in self.children.get(node, []):
                c = self.concepts.get(k["child"])
                if c is None:
                    continue
                if c.is_chapter:
                    out.setdefault(c.code, {
                        "title": c.summary, "price": c.price, "parent": parent, "level": level,
                    })
                    walk(c.code, c.code, level + 1)

        if self.root:
            walk(self.root, None, 1)
        else:
            for code, c in self.concepts.items():
                if c.is_chapter and not any(code == k["child"] for kids in self.children.values() for k in kids):
                    out.setdefault(code, {"title": c.summary, "price": c.price, "parent": None, "level": 1})
                    walk(code, code, 2)
        return out

    def budget_leaves(self) -> dict[str, dict]:
        """Partidas hoja del árbol: código -> {top, parent_chapter, level}."""
        out: dict[str, dict] = {}

        def walk(node: str, top: str | None, parent: str | None, level: int) -> None:
            for k in self.children.get(node, []):
                c = self.concepts.get(k["child"])
                if c is None:
                    continue
                if c.is_chapter:
                    walk(c.code, c.code if top is None else top, c.code, level + 1)
                else:
                    out.setdefault(c.code, {"top": top, "parent_chapter": parent, "level": level})

        if self.root:
            walk(self.root, None, None, 1)
        else:
            for ch in self.chapters():
                walk(ch, ch, ch, 2)
        return out

    def quantities(self) -> dict[str, float]:
        """Cantidad medida por partida (suma de mediciones_total de sus líneas ~M)."""
        q: dict[str, float] = {}
        for m in self.measurements:
            if m.get("total") is None:
                continue
            q[m["child"]] = q.get(m["child"], 0.0) + m["total"]
        return q


def _decode(data: bytes) -> tuple[str, str]:
    """Decodifica respetando el juego de caracteres de la cabecera ~V. Devuelve (texto, charset).

    La ~V trae el campo de juego de caracteres en cualquier posición (p. ej.
    ``~V|Empresa|FIEBDC-3/2016|Programa||ANSI|Presupuesto|2|``). Se busca ese
    token; si no viene, se prueba utf-8 → cp1252 → cp850.
    """
    head = data[:4000].decode("latin-1", errors="replace")
    declared = ""
    m = re.search(r"~V\|([^\r\n]*)", head)
    if m:
        for fld in m.group(1).split("|"):
            f = fld.strip().upper()
            if f in ("ANSI", "WINDOWS-1252", "CP1252", "1252"):
                declared = "ANSI"
                break
            if f in ("UTF-8", "UTF8"):
                declared = "UTF-8"
                break
            if f in ("850", "CP850"):
                declared = "850"
                break
            if f in ("437", "CP437"):
                declared = "437"
                break
            if f in ("LATIN-1", "LATIN1", "ISO-8859-1", "ISO8859-1"):
                declared = "LATIN-1"
                break
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace"), "UTF-8"
    if declared == "ANSI":
        # "ANSI" en los BC3 españoles es cp1252; los bytes raros (0x81, 0x8D…) se sustituyen
        # en vez de caer a cp850 (que convertía «ó» en «¾» y estropeaba 53 documentos).
        return data.decode("cp1252", errors="replace"), "cp1252"
    if declared == "850":
        return data.decode("cp850", errors="replace"), "cp850"
    if declared == "437":
        return data.decode("cp437", errors="replace"), "cp437"
    if declared == "LATIN-1":
        return data.decode("latin-1"), "latin-1"
    for enc in ("utf-8", "cp1252", "cp850"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace"), "latin-1"


def _records(text: str) -> Iterable[str]:
    # corta en ~ seguido de letra mayúscula (cabecera de registro)
    parts = re.split(r"~(?=[A-Z])", text)
    for p in parts[1:]:
        # limpia espacios antes de separadores (permitido por la especificación)
        p = re.sub(r"[ \t\r\n]+(?=[|\\])", "", p)
        p = p.replace("\r", "").replace("\n", "")
        yield "~" + p


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    s = s.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return parse_es_number(s)


def parse_bytes(data: bytes) -> BC3:
    text, charset = _decode(data)
    version = {"charset": charset}
    concepts: dict[str, Concepto] = {}
    children: dict[str, list[dict]] = {}
    measurements: list[dict] = []
    keys: dict[str, list[str]] = {}

    for rec in _records(text):
        cab = rec[1]
        body = rec[2:]
        if body.startswith("|"):
            body = body[1:]
        fields = body.split("|")
        if cab == "V":
            version.update({
                "owner": fields[0] if len(fields) > 0 else "",
                "format": fields[1] if len(fields) > 1 else "",
                "program": fields[3] if len(fields) > 3 else "",
                "header": fields[4] if len(fields) > 4 else "",
                "charset_declared": fields[5] if len(fields) > 5 else "",
            })
        elif cab == "C":
            if not fields or not fields[0]:
                continue
            codes = [c for c in fields[0].split("\\") if c]
            code = codes[0]
            unit = fields[1].strip() if len(fields) > 1 else ""
            summary = fields[2].strip() if len(fields) > 2 else ""
            price_raw = fields[3] if len(fields) > 3 else ""
            price = None
            if price_raw:
                # puede haber varios precios separados por '\' (ámbitos/épocas)
                for p in price_raw.split("\\"):
                    if p.strip():
                        price = _num(p)
                        break
            date_raw = fields[4].strip() if len(fields) > 4 else ""
            ctype = fields[5].strip() if len(fields) > 5 else ""
            concepts[code] = Concepto(
                code=code, unit=unit, summary=summary, price=price, date_raw=date_raw,
                date_iso=parse_fiebd_date(date_raw), ctype=ctype, codes=codes,
            )
        elif cab in ("D", "Y"):
            if not fields or not fields[0]:
                continue
            parent = fields[0].strip()
            sub = fields[1].split("\\") if len(fields) > 1 else []
            items = []
            i = 0
            while i < len(sub):
                child = sub[i].strip()
                factor = sub[i + 1].strip() if i + 1 < len(sub) else ""
                rend = sub[i + 2].strip() if i + 2 < len(sub) else ""
                i += 3
                if not child:
                    continue
                items.append({
                    "child": child,
                    "factor": _num(factor) if factor else 1.0,
                    "rendimiento": _num(rend) if rend else 1.0,
                })
            if cab == "D":
                children[parent] = items
            else:
                children.setdefault(parent, []).extend(items)
        elif cab == "T":
            if len(fields) >= 2:
                code = fields[0].strip()
                txt = fields[1].strip()
                if code in concepts:
                    concepts[code].text = (concepts[code].text + " " + txt).strip() if concepts[code].text else txt
        elif cab in ("M", "N"):
            if len(fields) < 3:
                continue
            ref = fields[0].split("\\")
            parent = ref[0].strip() if len(ref) > 1 else None
            child = ref[1].strip() if len(ref) > 1 else ref[0].strip()
            m = {
                "parent": parent, "child": child,
                "position": fields[1].strip(),
                "total": _num(fields[2]),
                "line_type": None, "comment": None,
                "units": None, "length": None, "width": None, "height": None,
            }
            if len(fields) > 3 and fields[3]:
                det = fields[3].split("\\")
                while len(det) < 7:
                    det.append("")
                m.update({
                    "line_type": det[0].strip() or None,
                    "comment": det[1].strip() or None,
                    "units": _num(det[2]), "length": _num(det[3]),
                    "width": _num(det[4]), "height": _num(det[5]),
                })
            measurements.append(m)
        elif cab == "A":
            if len(fields) >= 2:
                keys[fields[0].strip()] = [k for k in fields[1].split("\\") if k]

    # El árbol ~D cita a veces capítulos sin sufijo ('CAP.01') mientras el concepto es 'CAP.01#'.
    renombrar: list[tuple[str, str]] = []
    for parent, kids in children.items():
        for k in kids:
            ch = k["child"]
            if ch not in concepts:
                for suf in ("#", "##"):
                    if ch + suf in concepts:
                        k["child"] = ch + suf
                        break
        if parent not in concepts:
            for suf in ("#", "##"):
                if parent + suf in concepts:
                    renombrar.append((parent, parent + suf))
                    break
    for viejo, nuevo in renombrar:
        children.setdefault(nuevo, []).extend(children.pop(viejo))

    # Capítulos estructurales: muchas bases (Presto, etc.) no usan sufijo '#'. Un padre de ~D
    # sin precio y con hijos que no son recursos básicos (material/mano de obra/maquinaria) es
    # un capítulo del árbol de presupuesto; un padre con precio y descompuesto es una partida.
    _basicos = {"material", "mano_de_obra", "maquinaria"}
    for parent, kids in children.items():
        c = concepts.get(parent)
        if c is None:
            c = Concepto(code=parent)
            concepts[parent] = c
        if c.code.endswith("#") or c.code.endswith("##"):
            continue
        if (c.price in (None, 0)) and kids and any(
                (concepts.get(k["child"]) is None) or
                (concepts[k["child"]].kind not in _basicos) for k in kids):
            c.structural = True

    root = None
    for code, c in concepts.items():
        if c.is_root:
            root = code
            break
    bc3 = BC3(version=version, concepts=concepts, children=children,
              measurements=measurements, keys=keys, root=root)
    return bc3


def parse_file(path: str) -> BC3:
    with open(path, "rb") as fh:
        return parse_bytes(fh.read())


def resumen(bc3: BC3) -> dict:
    partidas = bc3.partidas()
    tipos: dict[str, int] = {}
    for c in bc3.concepts.values():
        tipos[c.kind] = tipos.get(c.kind, 0) + 1
    return {
        "charset": bc3.version.get("charset"),
        "formato": bc3.version.get("format"),
        "programa": bc3.version.get("program"),
        "conceptos": len(bc3.concepts),
        "partidas": len(partidas),
        "capitulos": sum(1 for c in bc3.concepts.values() if c.is_chapter),
        "descomposiciones": len(bc3.children),
        "mediciones": len(bc3.measurements),
        "tipos": tipos,
    }
