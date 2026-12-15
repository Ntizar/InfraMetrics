"""Suite de pruebas de InfraMetrics (unittest). Uso: python -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="inframetrics_test_"))
os.environ["INFRAMETRICS_DB"] = str(TMP / "test.db")
os.environ["INFRAMETRICS_DATA_DIR"] = str(TMP)

from core.db import connect, init_db  # noqa: E402
from core import queries  # noqa: E402
from parsers import bc3  # noqa: E402
from parsers import tabular  # noqa: E402
from taxonomy import normalizer  # noqa: E402
from workers import extraction, normalization, statistics  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "test_small.bc3"


def setUpModule():
    init_db()
    con = connect()
    con.execute("INSERT INTO sources(id,name) VALUES('test','Test')")
    con.execute("INSERT INTO contracting_authorities(id,name) VALUES('b:1','Organismo de prueba')")
    con.execute(
        """INSERT INTO contracts(id, source_id, folder_id, title, status, contract_type, is_construction,
               buyer_id, buyer_name, budget_amount, award_amount, award_coefficient, published_at,
               province_code, ccaa_code)
           VALUES('t:1','test','T-1','Prueba sintética de obra','adjudicada','obras',1,'b:1','Organismo de prueba',
                  40500.0, 36450.0, 0.9, '2026-12-17','28','13')""")
    cur = con.execute(
        """INSERT INTO documents(contract_id, doc_type, title, url, format, status, path, sha256)
           VALUES('t:1','presupuesto_bc3','BC3 sintético','https://example.invalid/t.bc3','bc3','ok',?, 'x')""",
        (str(FIXTURE),))
    doc_id = cur.lastrowid
    out = extraction.extract_bc3_bytes(con, doc_id, "t:1", FIXTURE.read_bytes())
    assert out["raw_items"] == 3, out
    assert out["cuadra"], out
    dc = con.execute("SELECT COUNT(*) FROM doc_concepts WHERE document_id=?", (doc_id,)).fetchone()[0]
    assert dc >= 3, dc  # todos los conceptos del BC3 (precios básicos incluidos) guardados
    n = normalization.normalize_pendientes(con)
    assert n["normalized"] == 3, n
    normalization.sync_fts(con)
    st = statistics.compute_statistics(con)
    assert st["observaciones"] == 3, st
    con.commit()
    con.close()


class TestNormalizer(unittest.TestCase):
    def test_hormigon(self):
        r = normalizer.normalize_item("Hormigon armado HA-30/B/20/IIa bombeado", "m3")
        self.assertEqual(r["family"], "hormigones")
        self.assertEqual(r["attributes"].get("resistencia"), "30")
        self.assertTrue(r["attributes"].get("bombeado"))
        self.assertEqual(r["unit"], "m3")

    def test_tuberia(self):
        r = normalizer.normalize_item("Tuberia de fundicion ductil DN300 PN16 instalada", "m")
        self.assertEqual(r["family"], "tuberias")
        self.assertEqual(r["attributes"].get("dn_mm"), 300)
        self.assertEqual(r["attributes"].get("pn"), 16)
        self.assertTrue(r["attributes"].get("instalacion"))
        self.assertEqual(r["subfamily"], "fundicion")

    def test_bituminosa(self):
        r = normalizer.normalize_item("Mezcla bituminosa en caliente AC 22 SURF, e=8 cm", "m2")
        self.assertEqual(r["family"], "mezclas_bituminosas")
        self.assertEqual(r["attributes"].get("espesor_cm"), 8.0)
        self.assertEqual(r["attributes"].get("mezcla"), "AC22")

    def test_unidades(self):
        self.assertEqual(normalizer.normalize_unit("m³"), "m3")
        self.assertEqual(normalizer.normalize_unit("Ud"), "ud")
        self.assertEqual(normalizer.normalize_unit("ml"), "m")
        self.assertEqual(normalizer.normalize_unit("Toneladas"), "t")

    def test_varios_no_se_agrupan(self):
        a = normalizer.normalize_item("Chaleco reflectante CE s/normativa vigente", "ud")
        b = normalizer.normalize_item("Enladrillado decorativo de prueba", "ud")
        self.assertEqual(a["family"], "seguridad_salud")
        self.assertEqual(b["family"], "varios")
        self.assertNotEqual(a["item_id"], b["item_id"])
        c = normalizer.normalize_item("Partida rara sin familia conocida", "m")
        d = normalizer.normalize_item("Otra partida distinta sin familia", "m")
        self.assertEqual(c["family"], "varios")
        self.assertNotEqual(c["item_id"], d["item_id"])

    def test_keyword_frontera(self):
        # 'ha ' (HA-25) no debe casar dentro de 'cincha ' ni de 'hecha a'; 'hm' tampoco.
        r = normalizer.normalize_item("Cincha de atado de tutor", "ud")
        self.assertEqual(r["family"], "varios")
        r = normalizer.normalize_item("Dinosaurio de madera de robinia con barras de acero", "ud")
        self.assertNotEqual(r["family"], "hormigones")
        r = normalizer.normalize_item("Muro de hormigón armado HA-25 con acero B500SD", "m3")
        self.assertEqual(r["family"], "hormigones")
        self.assertEqual(r["attributes"].get("resistencia"), "25")
        r = normalizer.normalize_item("Pletina de acero inoxidable 40x4 mm", "m")
        self.assertEqual(r["family"], "aceros")

    def test_determinista(self):
        a = normalizer.normalize_item("Zahorra artificial ZA-25", "m3")
        b = normalizer.normalize_item("Zahorra artificial ZA-25", "m3")
        self.assertEqual(a["item_id"], b["item_id"])


class TestBC3(unittest.TestCase):
    def test_parse_fixture(self):
        b = bc3.parse_file(str(FIXTURE))
        self.assertEqual(len(b.chapters()), 2)
        self.assertEqual(set(b.budget_leaves()), {"C01.01", "C02.01", "C02.02"})
        q = b.quantities()
        self.assertAlmostEqual(q["C01.01"], 10.0)
        self.assertAlmostEqual(b.concepts["C02.01"].price, 95.0)
        self.assertEqual(b.concepts["C02.01"].date_iso, "2026-12-17")
        self.assertIn("bombeado", b.concepts["C02.01"].text)

    def test_capitulos_estructurales_sin_sufijo(self):
        # Presto cita el capítulo en el árbol sin '#' aunque el concepto sea 'CAP.01#'
        txt = ("~V|SOFT S.A.|FIEBDC-3/2002|Presto 8.71||ANSI|\r\n"
               "~C|RAIZ##||PRESUPUESTO|0|170226|0|\r\n"
               "~C|CAP.01#||CAPITULO 1|0|170226|0|\r\n"
               "~C|P01|m3|Partida uno|10.5|170226|0|\r\n"
               "~C|P02|ud|Partida dos|20|170226|0|\r\n"
               "~D|RAIZ##|CAP.01\\1\\1\\|\r\n"
               "~D|CAP.01#|P01\\1\\5\\P02\\1\\2\\|\r\n")
        b = bc3.parse_bytes(txt.encode("cp1252"))
        self.assertEqual(len(b.chapters()), 1)
        self.assertEqual(set(b.budget_leaves()), {"P01", "P02"})
        self.assertEqual(b.concepts["CAP.01#"].kind, "capitulo")

    def test_decode_cabecera_ansi(self):
        # ~V con el charset en un campo interior (formato CYPE) y un byte inválido en cp1252:
        # debe decodificar como cp1252 y no caer a cp850 (que convierte «ó» en «¾»).
        txt = ("~V|CYPE|FIEBDC-3/2016|Programa||ANSI|Presupuesto|2|\r\n"
               "~T|x|Demolici\u00f3n de pozo\r\n")
        data = txt.encode("cp1252") + b"\x81"
        text, enc = bc3._decode(data)
        self.assertEqual(enc, "cp1252")
        self.assertIn("Demolici\u00f3n", text)

    def test_consultas(self):
        con = connect()
        items = queries.list_items(con, q="hormigon")
        self.assertGreaterEqual(len(items["data"]), 1)
        item_id = items["data"][0]["id"]
        detail = queries.get_item(con, item_id)
        self.assertEqual(detail["n_observations"], 1)
        self.assertEqual(queries.price_history(con, item_id)["data"][0]["period"], "2026")
        geo = queries.price_geography(con, item_id, "ccaa")
        self.assertEqual(geo["data"][0]["territory_name"], "Comunidad de Madrid")
        rep = queries.analyze_budget(con, [{"description": "Hormigon HA-30 bombeado", "unit": "m3",
                                            "quantity": 2, "unit_price": 120.0}], persist=False)
        self.assertEqual(rep["resumen"]["n_partidas"], 1)
        self.assertEqual(rep["partidas"][0]["mediana"], 95.0)
        con.close()


class TestTabular(unittest.TestCase):
    def test_num_es(self):
        t = tabular.num_es
        self.assertEqual(t("1.234,56"), 1234.56)
        self.assertEqual(t("12,5"), 12.5)
        self.assertEqual(t("1,234.56"), 1234.56)
        self.assertEqual(t("45"), 45.0)
        self.assertIsNone(t("no es numero"))

    def test_csv_presupuesto(self):
        from parsers import tabular as tb
        data = (Path(__file__).parent / "fixtures" / "presupuesto.csv").read_bytes()
        items = tb.parse_bytes(data, "presupuesto.csv")
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["code"], "01.01")
        self.assertEqual(items[0]["unit"], "m3")
        self.assertEqual(items[0]["quantity"], 120.5)
        self.assertEqual(items[0]["price"], 12.5)
        self.assertEqual(items[0]["chapter"], "MOVIMIENTO DE TIERRAS")
        self.assertEqual(items[2]["chapter"], "FIRMES")

    def test_extraccion_tabular_a_raw_items(self):
        from parsers import tabular as tb
        data = (Path(__file__).parent / "fixtures" / "presupuesto.csv").read_bytes()
        con = connect()
        con.execute("INSERT OR IGNORE INTO contracts(id, source_id, title) VALUES('t:tab', 'test', 'Tabla')")
        cur = con.execute(
            "INSERT INTO documents(contract_id, doc_type, url, format, status, path, sha256, size_bytes) VALUES('t:tab','presupuesto','file://tab.csv','csv','ok','/tmp/falso.csv','x',1)")
        did = cur.lastrowid
        r = extraction.extract_tabular_bytes(con, did, "t:tab", data, "presupuesto.csv")
        self.assertEqual(r["raw_items"], 3)
        n = con.execute("SELECT COUNT(*) FROM raw_items WHERE document_id=?", (did,)).fetchone()[0]
        self.assertEqual(n, 3)
        con.rollback()


class TestAPIyMCP(unittest.TestCase):
    def test_api(self):
        from fastapi.testclient import TestClient
        from apps.api.main import app
        with TestClient(app) as c:
            r = c.get("/api/v1/health")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["status"], "ok")
            self.assertGreaterEqual(c.get("/api/v1/items?limit=5").json()["total"], 1)
            self.assertGreaterEqual(c.get("/api/v1/projects").json()["total"], 1)
            self.assertEqual(c.get("/api/v1/coverage").status_code, 200)
            self.assertEqual(c.get("/api/v1/quality").status_code, 200)
            self.assertEqual(c.get("/api/v1/sources").status_code, 200)
            self.assertEqual(c.get("/api/v1/items/no-existe").status_code, 404)
            r = c.post("/api/v1/budgets/analyze", json={"items": [
                {"description": "Hormigon HA-30 bombeado", "unit": "m3", "quantity": 1, "unit_price": 100}]})
            self.assertEqual(r.status_code, 200)
            self.assertIn("partidas", r.json())

    def test_mcp(self):
        env = dict(os.environ)
        proc = subprocess.Popen([sys.executable, str(ROOT / "apps/mcp/server.py")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "search_items", "arguments": {"query": "hormigon"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "get_data_quality", "arguments": {}}},
        ]
        out, _ = proc.communicate("\n".join(json.dumps(x) for x in reqs) + "\n", timeout=60)
        lines = [json.loads(l) for l in out.strip().splitlines() if l.strip()]
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "inframetrics")
        names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertIn("analyze_budget", names)
        self.assertGreaterEqual(len(names), 19)
        payload = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertGreaterEqual(len(payload["data"]), 1)
        payload = json.loads(lines[3]["result"]["content"][0]["text"])
        self.assertIn("checks", payload)


class TestComposicion(unittest.TestCase):
    def test_finalize_elige_la_forma_modal(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "build_compositions", ROOT / "scripts" / "build_compositions.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        a = ["Hormigón HA-25", "m3", 80.0, 1.0, 1.02, "material"]
        b = ["Mano de obra peón", "h", 18.0, 1.0, 0.5, "mano_de_obra"]
        c = ["Compresor", "h", 30.0, 1.0, 0.2, "maquinaria"]
        rids = {1: (10, [a, b]), 2: (11, [a, b]), 3: (12, [a, c])}
        item_id, n_sig, n_docs, payload = mod.finalize("it-1", rids)
        self.assertEqual(item_id, "it-1")
        self.assertEqual(n_sig, 2)
        self.assertEqual(n_docs, 3)
        comps = json.loads(payload)
        self.assertEqual([x[0] for x in comps], ["Hormigón HA-25", "Mano de obra peón"])
        self.assertAlmostEqual(comps[0][2] * comps[0][3] * comps[0][4], 81.6)


class TestPersonal(unittest.TestCase):
    def _mod(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "build_personal", ROOT / "scripts" / "build_personal.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_clasifica_categorias_y_gremios(self):
        mod = self._mod()
        n = mod.norm_txt
        self.assertEqual(mod.rol_de(n("PEON ORDINARIO CONSTRUCCION")), "peon_ordinario")
        self.assertEqual(mod.rol_de(n("PEÓN ESPECIALISTA")), "peon_especialista")
        self.assertEqual(mod.rol_de(n("AYUDANTE ELECTRICISTA")), "ayudante")
        self.assertEqual(mod.rol_de(n("OFICIAL 2ª")), "oficial_2")
        self.assertEqual(mod.rol_de(n("OFICIAL 1ª FONTANERO")), "oficial_1")
        self.assertEqual(mod.rol_de(n("OF. 1ª PINTOR")), "oficial_1")
        self.assertEqual(mod.rol_de(n("CAPATAZ")), "capataz")
        self.assertEqual(mod.rol_de(n("Ingeniero técnico de obras públicas")), "ingeniero_tecnico")
        self.assertEqual(mod.rol_de(n("Ingeniero de caminos, canales y puertos")), "ingeniero")
        self.assertEqual(mod.rol_de(n("Cuadrilla de albañilería")), "cuadrilla")
        self.assertEqual(mod.rol_de(n("Medidas las horas trabajadas")), "otros")
        self.assertEqual(mod.gremio_de(n("OFICIAL 1ª FONTANERO")), "Fontanero / Climatización")
        self.assertEqual(mod.gremio_de(n("Ayudante electricista")), "Electricista")
        # el escalafón va de peón a ingeniero
        orden = [r[0] for r in mod.ROLES]
        self.assertLess(orden.index("peon_ordinario"), orden.index("oficial_1"))
        self.assertLess(orden.index("oficial_1"), orden.index("ingeniero"))
        self.assertEqual(orden[-1], "otros")


if __name__ == "__main__":
    unittest.main()
