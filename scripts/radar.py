"""Lotes reanudables de obra pública. Ejecutar con el Python del venv."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from connectors import placsp, placsp_detalle
from core import http
from core.db import connect, init_db, db_path
from workers import discovery, download, extraction, normalization
from workers import nan_revision, sindicacion
from scripts import madrid

# El índice sobre price_evidence(observation_id) también se aplica aquí porque
# init_db() no reejecuta 001_init.sql cuando la base ya está inicializada: sin él,
# el JOIN de madrid.py recorre price_evidence entera (119 k x 119 k, ~20 min).
ESQUEMA = """
CREATE TABLE IF NOT EXISTS radar(
 tipo TEXT, clave TEXT, intentos INTEGER, siguiente INTEGER, estado TEXT,
 PRIMARY KEY(tipo,clave));
CREATE INDEX IF NOT EXISTS idx_evidence_obs ON price_evidence(observation_id);
"""


def registrar(con, tipo, clave, correcto, pausa, estado):
    con.execute("""INSERT INTO radar VALUES(?,?,?,unixepoch()+?,?)
        ON CONFLICT(tipo,clave) DO UPDATE SET estado=excluded.estado,
        intentos=CASE WHEN excluded.intentos=0 THEN 0 ELSE radar.intentos+1 END,
        siguiente=unixepoch()+CASE WHEN excluded.intentos=0 THEN ?
        ELSE min(604800,3600*(1 << min(8,radar.intentos+1))) END""",
        (tipo, clave, int(not correcto), pausa if correcto else 3600, estado, pausa))
    con.commit()


def fuentes(inicio, hoy):
    yield 'actual', placsp.FEED_ACTUAL
    mes = hoy.replace(day=1)
    while mes.year >= inicio:
        mes = (mes - dt.timedelta(days=1)).replace(day=1)
        if mes.year >= inicio:
            clave = mes.strftime('%Y%m')
            yield clave, placsp.FEED_MENSUAL.format(ym=clave)


def alimentar(con, inicio):
    for clave, url in fuentes(inicio, dt.date.today()):
        if clave == "actual":
            continue
        if con.execute("SELECT 1 FROM radar WHERE tipo='historico_todos' AND clave=? AND siguiente>unixepoch()",
                       (clave,)).fetchone():
            continue
        try:
            with tempfile.TemporaryDirectory(dir=db_path().parent) as tmp:
                ruta = Path(tmp) / url.split('/')[-1]
                status, _, error = http.descargar_fichero(url, str(ruta), max_bytes=600*1024**2, timeout=1800)
                if error or status != 200:
                    raise IOError(status)
                r = discovery.ingest_entries(con, placsp.iter_feed_file(str(ruta)),
                    source_id='placsp', notes=clave, only_construction=False)
                ok = bool(r['entries_seen'] and not r['errors'])
                registrar(con, 'historico_todos', clave, ok, 10**10, json.dumps(r))
                return ok
        except Exception as exc:
            con.rollback()
            registrar(con, 'historico_todos', clave, False, 0, type(exc).__name__)
            return False
    return True


def candidatos(con, tipo, limite):
    if tipo == 'ficha':
        origen = 'contracts c'
        campo = 'c.id'
        condicion = """c.is_construction=1 AND c.source_id='placsp' AND c.status IS NOT 'RETIRADA' AND c.url IS NOT NULL AND
          (r.clave IS NOT NULL OR NOT EXISTS
           (SELECT 1 FROM documents d WHERE d.contract_id=c.id AND d.source_key='placsp_detalle'))"""
        orden = """EXISTS(SELECT 1 FROM documents b WHERE b.contract_id=c.id
                    AND b.doc_type='presupuesto_bc3') DESC"""
    else:
        origen = 'documents d JOIN contracts c ON c.id=d.contract_id'
        campo = 'd.id'
        condicion = """d.status IN ('descubierto','error') AND d.source_key='placsp_detalle'
          AND d.doc_type IN ('presupuesto_bc3','presupuesto_proyecto','mediciones','cuadro_precios','presupuesto')"""
        orden = "(d.doc_type='presupuesto_bc3') DESC"
    sql = f"""SELECT {campo} FROM {origen}
        LEFT JOIN radar r ON r.tipo=? AND r.clave=CAST({campo} AS TEXT)
        WHERE ({condicion}) AND coalesce(r.siguiente,0)<=unixepoch()
        ORDER BY CASE WHEN c.province_code='28' OR c.nuts_code LIKE 'ES30%' THEN 0 ELSE 1 END,
        {orden}, (c.cpv_main LIKE '452%') DESC, c.published_at DESC, {campo} LIMIT ?"""
    return [x[0] for x in con.execute(sql, (tipo, limite))]


def lote(con, tipo, limite):
    errores = 0
    for clave in candidatos(con, tipo, limite):
        try:
            if tipo == 'ficha':
                r = placsp_detalle.descubrir_documentos_contrato(con, clave, http.sesion())
            else:
                r = download.descargar_documento(con, clave)
            estado = r['status']
        except Exception as exc:
            con.rollback()
            estado = type(exc).__name__
        registrar(con, tipo, clave, estado == 'ok', 30*86400, estado)
        errores += estado != 'ok'
        time.sleep(max(1, float(os.getenv('INFRAMETRICS_DELAY', '1'))))
        if errores >= 3:
            break
    return errores


def actualizar_visor(con):
    """Genera en el volumen de datos, sin modificar los archivos de Git."""
    if not con.execute("SELECT 1 FROM price_observations WHERE evidence_category='E' LIMIT 1").fetchone():
        return
    subprocess.run([sys.executable, str(ROOT / 'scripts/bulk_bc3_scrape.py'), '--derivar'], check=True)
    carpeta = db_path().parent / 'visor'
    carpeta.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
        subprocess.run([sys.executable, str(ROOT / 'scripts/export_visor.py'),
                        '--db', str(db_path()), '--out', str(Path(tmp) / 'visor.json')], check=True)
        madrid.exportar(con, Path(tmp) / 'madrid.json')
        for nombre in ('composiciones.json', 'madrid.json', 'visor.json'):
            os.replace(Path(tmp) / nombre, carpeta / nombre)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desde', type=int, default=2018)
    p.add_argument('--paginas', type=int, choices=range(0,11), default=1)
    p.add_argument('--solo-feeds', action='store_true')
    p.add_argument('--historico', action='store_true')
    p.add_argument('--estado', action='store_true')
    p.add_argument('--actualizar', action='store_true')
    p.add_argument('--nan', action='store_true')
    a = p.parse_args()
    db_path().parent.mkdir(parents=True, exist_ok=True)
    with open(str(db_path())+'.radar.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        init_db()
        con = connect()
        con.executescript(ESQUEMA + nan_revision.ESQUEMA)
        fallos = 0
        if not a.estado:
            if shutil.disk_usage(db_path().parent).free < 2*1024**3:
                raise SystemExit('Quedan menos de 2 GiB')
            fallos += sindicacion.sincronizar(con,a.paginas)
            if a.historico:
                fallos += not alimentar(con, a.desde)
            if a.solo_feeds:
                return int(bool(fallos))
            fallos += lote(con, 'ficha', 16)
            fallos += lote(con, 'documento', 6)
            extraidas = extraction.extract_pendientes(con, limit=8)
            print(extraidas)
            fallos += extraidas['error']
            con.commit()
            print(normalization.normalize_pendientes(con, limit=4000))
            con.commit()
            if a.actualizar:
                actualizar_visor(con)
            if a.nan:
                nan_revision.revisar(con)
        for row in con.execute("""SELECT tipo,estado,count(*) FROM radar GROUP BY tipo,estado"""):
            print(*row)
        print('Madrid · expedientes y expedientes con partidas',
              *con.execute("""SELECT count(*),sum(EXISTS(SELECT 1 FROM raw_items r WHERE r.contract_id=c.id))
                              FROM contracts c WHERE province_code='28'""").fetchone())
        return int(bool(fallos))


if __name__ == '__main__':
    sys.exit(main())
