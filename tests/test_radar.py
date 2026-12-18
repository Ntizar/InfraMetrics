import datetime as dt
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import radar
from workers import nan_revision


class RadarTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ruta = Path(tmp.name) / 'prueba.db'
        radar.init_db(ruta)
        self.c = radar.connect(ruta)
        self.addCleanup(self.c.close)
        self.c.executescript(radar.ESQUEMA + nan_revision.ESQUEMA)
        self.c.execute("INSERT INTO sources(id,name) VALUES('placsp','PLACSP')")
        for prov in ('03', '28'):
            self.c.execute("""INSERT INTO contracts(id,source_id,title,url,province_code,is_construction)
                VALUES(?,'placsp','Obra','https://example.invalid',?,1)""", (prov,prov))

    def test_prioridad_y_reanudacion(self):
        self.assertEqual(radar.candidatos(self.c, 'ficha', 2), ['28', '03'])
        radar.registrar(self.c, 'ficha', '28', False, 0, 'error')
        self.assertEqual(radar.candidatos(self.c, 'ficha', 2), ['03'])
        self.c.execute("UPDATE radar SET siguiente=0")
        self.assertEqual(radar.candidatos(self.c, 'ficha', 1), ['28'])

    def test_meses(self):
        claves = [k for k,_ in radar.fuentes(2025,dt.date(2026,1,1))]
        self.assertEqual(claves[:2],['actual','202512'])
        self.assertEqual(claves[-1],'202501')
        self.assertEqual(len(claves),13)

    @patch.dict(os.environ, NAN_BASE_URL='https://example.invalid/v1', NAN_QWEN_MODEL='qwen-test',
                NAN_API_KEY='test', NAN_LOTES_DIA='2')
    @patch('workers.nan_revision.requests.post')
    def test_cache_y_rechazo(self, post):
        c = self.c
        c.execute("INSERT INTO items(id,code,name,family) VALUES('i','i','Prueba','varios')")
        c.execute("INSERT INTO raw_items(id,contract_id,description) VALUES(1,'28','Partida')")
        c.execute("INSERT INTO normalized_items(raw_item_id,item_id) VALUES(1,'i')")
        def respuesta(f):
            post.return_value.json.return_value = dict(choices=[dict(message=dict(content=f))],
                                                      usage=dict(total_tokens=42))
        respuesta('["precio inventado"]')
        with self.assertRaises(RuntimeError):
            nan_revision.revisar(c)
        respuesta('["varios"]')
        nan_revision.revisar(c)
        with patch.dict(os.environ, NAN_LOTES_DIA='3'):
            nan_revision.revisar(c)
        self.assertEqual(post.call_count,2)
        self.assertEqual(c.execute("SELECT sum(tokens) FROM nan_lotes").fetchone()[0],84)
        self.assertEqual(c.execute("SELECT count(*) FROM price_observations").fetchone()[0],0)
