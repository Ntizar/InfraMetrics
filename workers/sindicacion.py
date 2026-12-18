"""Sindicación incremental. Cada página y su cursor se confirman juntos."""

import re
import sqlite3
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

from connectors import placsp
from core import http
from core.util import utcnow
from workers import discovery

BASE = "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_"
CANALES = {
    "placsp": placsp.FEED_ACTUAL,
    "agregadas": BASE + "1044/PlataformasAgregadasSinMenores.atom",
    "menores": BASE + "1143/contratosMenoresPerfilesContratantes.atom",
}
SQL = """
CREATE TABLE IF NOT EXISTS canales(
 id TEXT PRIMARY KEY, intento TEXT, exito TEXT, actualizado TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS paginas_atom(
 canal TEXT, url TEXT PRIMARY KEY, alta TEXT, procesada TEXT, fallos INTEGER DEFAULT 0,
 reintento INTEGER DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS bajas_atom(
 ref TEXT PRIMARY KEY, fecha TEXT);
CREATE TABLE IF NOT EXISTS entradas_atom(
 ref TEXT PRIMARY KEY, contrato TEXT);
CREATE INDEX IF NOT EXISTS entradas_contrato ON entradas_atom(contrato);
CREATE INDEX IF NOT EXISTS contratos_actualizacion ON contracts(updated_at);
CREATE INDEX IF NOT EXISTS contratos_cpv ON contracts(cpv_main);
CREATE INDEX IF NOT EXISTS contratos_plazo ON contracts(status,bid_deadline);
CREATE INDEX IF NOT EXISTS awards_contrato ON awards(contract_id);
CREATE INDEX IF NOT EXISTS precios_item_cat ON price_observations(item_id,evidence_category);
CREATE INDEX IF NOT EXISTS evidencia_observacion ON price_evidence(observation_id,document_id);
"""


def siguiente(canal, enlace):
    # Solo se utiliza el sufijo numérico. Nunca se sigue una URL externa del XML.
    ruta = CANALES[canal].split(".es/", 1)[1][:-5]
    m = re.fullmatch(
        r"https://(?:contrataciondelestado.es|contrataciondelsectorpublico.gob.es)/"
        + re.escape(ruta)
        + r"(_[0-9_]+)\.atom",
        enlace,
    )
    if not m:
        raise ValueError("Enlace de paginación inesperado")
    return CANALES[canal][:-5] + m[1] + ".atom"


def procesar(con, canal, ruta, url):
    raiz = ET.parse(ruta).getroot()
    fecha = raiz.findtext("{*}updated")
    if not fecha or not raiz.tag.endswith("feed"):
        raise ValueError("Feed ATOM inválido")
    if (
        url == CANALES[canal]
        and con.execute(
            "SELECT 1 FROM canales WHERE id=? AND julianday(actualizado)>julianday(?)",
            (canal, fecha),
        ).fetchone()
    ):
        raise ValueError("La cabecera ha retrocedido respecto al último lote")
    ahora = utcnow()
    for baja in raiz.findall("{*}deleted-entry"):
        con.execute(
            """INSERT INTO bajas_atom VALUES(?,?) ON CONFLICT(ref) DO UPDATE
            SET fecha=excluded.fecha WHERE julianday(excluded.fecha)>julianday(bajas_atom.fecha)""",
            (baja.attrib["ref"], baja.attrib["when"]),
        )
    entradas = raiz.findall("{*}entry")
    res = discovery.ingest_entries(con, entradas, source_id=canal, notes=url)
    if res["errors"] or res["entries_seen"] != len(entradas):
        raise ValueError("Página incompleta")
    for el in entradas:
        ref = el.findtext("id")
        if ref:
            con.execute(
                "INSERT OR REPLACE INTO entradas_atom VALUES(?,?)",
                (ref, discovery.contract_id(placsp.parse_entry(el), canal)),
            )
    con.execute("""UPDATE contracts SET status='RETIRADA'
        WHERE id IN (SELECT e.contrato FROM entradas_atom e JOIN bajas_atom b USING(ref)
          JOIN contracts c ON c.id=e.contrato WHERE c.status!='RETIRADA'
          AND julianday(b.fecha)>=julianday(c.updated_at))""")
    if url == CANALES[canal]:
        con.execute(
            """INSERT INTO canales VALUES(?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE
            SET intento=excluded.intento, exito=excluded.exito, actualizado=excluded.actualizado,error=NULL""",
            (canal, ahora, ahora, fecha),
        )
    else:
        con.execute(
            "UPDATE paginas_atom SET procesada=?,error=NULL WHERE url=?", (ahora, url)
        )
    for link in raiz.findall("{*}link"):
        if link.get("rel") == "next":
            prox = siguiente(canal, link.attrib["href"])
            con.execute(
                "INSERT OR IGNORE INTO paginas_atom(canal,url,alta) VALUES(?,?,?)",
                (canal, prox, ahora),
            )
    return res


def sincronizar(con, paginas=1):
    con.executescript(SQL)
    errores = 0
    for canal, inicio in CANALES.items():
        for i in range(paginas + 1):
            url = inicio
            if i:
                fila = con.execute(
                    """SELECT url FROM paginas_atom WHERE canal=? AND procesada IS NULL
                    AND reintento<=unixepoch() ORDER BY url DESC LIMIT 1""",
                    (canal,),
                ).fetchone()
                if not fila:
                    break
                url = fila[0]
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    ruta = Path(tmp) / "pagina.atom"
                    st, _, err = http.descargar_fichero(
                        url, ruta, max_bytes=96 * 1024**2, timeout=100
                    )
                    if st != 200 or err:
                        raise OSError("HTTP " + str(st))
                    with con:
                        print(canal, procesar(con, canal, ruta, url), flush=True)
            except (OSError, ValueError, KeyError, ET.ParseError, sqlite3.Error) as exc:
                errores += 1
                fallo = type(exc).__name__ + ": " + str(exc)[:120]
                with con:
                    if i:
                        con.execute(
                            """UPDATE paginas_atom SET fallos=fallos+1,error=?,
                            reintento=unixepoch()+min(86400,1800*(1<<min(6,fallos))) WHERE url=?""",
                            (fallo, url),
                        )
                    else:
                        con.execute(
                            """INSERT INTO canales(id,intento,error) VALUES(?,?,?) ON CONFLICT(id)
                            DO UPDATE SET intento=excluded.intento,error=excluded.error""",
                            (canal, utcnow(), fallo),
                        )
                print(canal, fallo, flush=True)
                break
    return errores
