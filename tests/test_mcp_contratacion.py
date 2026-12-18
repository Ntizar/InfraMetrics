import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from apps.mcp.http_server import crear
from apps.mcp.server import call_tool
from core import contratacion as api
from core.db import connect, init_db
from workers import sindicacion as atom


class ContratacionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ruta = Path(tmp.name)
        env = patch.dict(os.environ, INFRAMETRICS_DB=str(self.ruta / "test.db"))
        env.start()
        self.addCleanup(env.stop)
        init_db()
        self.c = connect()
        self.addCleanup(self.c.close)
        self.c.executescript(atom.SQL)

    def test_paginacion_bajas_y_repeticion(self):
        ruta = self.ruta / "feed.atom"
        url = atom.CANALES["placsp"]
        entrada = """<feed><updated>2026-01-01T10:00:00Z</updated>
        <entry><id>uno</id><title>Señalización</title><updated>2026-01-01T10:00:00Z</updated>
        <ContractFolderStatus><ContractFolderID>EXP1</ContractFolderID>
        <ContractFolderStatusCode>PUB</ContractFolderStatusCode>
        <TenderingProcess><TenderSubmissionDeadlinePeriod><EndDate>2099-01-01</EndDate>
        <EndTime>12:00:00</EndTime></TenderSubmissionDeadlinePeriod></TenderingProcess>
        <ProcurementProject><Name>Señalización</Name><TypeCode>2</TypeCode></ProcurementProject>
        </ContractFolderStatus></entry></feed>"""
        ruta.write_text(entrada)
        for _ in range(2):
            with self.c:
                atom.procesar(self.c, "placsp", ruta, url)
        self.assertEqual(
            len(
                api.buscar(self.c, {"query": "senalizacion", "open_only": True})["data"]
            ),
            1,
        )
        ruta.write_text(
            '<feed><updated>2026-01-02T00:00:00Z</updated><deleted-entry ref="uno" when="2026-01-02T00:00:00Z"/></feed>'
        )
        with self.c:
            atom.procesar(self.c, "placsp", ruta, url)
        self.assertEqual(api.buscar(self.c, {"open_only": True})["data"], [])
        self.assertEqual(api.buscar(self.c, {})["data"][0]["status"], "RETIRADA")
        with self.assertRaises(ValueError):
            atom.siguiente("placsp", "https://example.invalid/foo.atom")
        self.assertEqual(
            atom.siguiente("placsp", url[:-5] + "_20261217_121212.atom"),
            url[:-5] + "_20261217_121212.atom",
        )

    def test_precio_por_expediente(self):
        item = api.normalizer.normalize_item("Hormigón HA-30", "m3")["item_id"]
        self.c.execute("INSERT INTO items(id,code) VALUES(?,'a')", (item,))
        for i, (cid, precio, cat) in enumerate(
            [
                ("a", 1, "E"),
                ("a", 1, "E"),
                ("b", 10, "E"),
                ("c", 20, "E"),
                ("c", 100, "D"),
            ],
            1,
        ):
            self.c.execute(
                "INSERT OR IGNORE INTO contracts(id,title) VALUES(?,?)", (cid, cid)
            )
            self.c.execute(
                "INSERT INTO documents(id,contract_id,url,sha256) VALUES(?,?,?,?)",
                (i, cid, "https://example.invalid/" + str(i), "a" * 64),
            )
            self.c.execute(
                """INSERT INTO price_observations(id,item_id,contract_id,price,evidence_category,
                province_code,document_id) VALUES(?,?,?,?,?,'28',?)""",
                (i, item, cid, precio, cat, i),
            )
            self.c.execute(
                "INSERT INTO price_evidence(observation_id,document_id,fragment) VALUES(?,?,'~C')",
                (i, i),
            )
        a = {
            "items": [
                {
                    "description": "Hormigón HA-30",
                    "unit": "m3",
                    "quantity": 2,
                    "unit_price": 15,
                }
            ],
            "province": "Madrid",
        }
        r = api.valorar(self.c, a)
        self.assertEqual(r["estimado_parcial"], 20)
        self.assertEqual(r["diferencia_comparable"], 10)
        a["province"] = "03"
        self.assertEqual(api.valorar(self.c, a)["valoradas"], 0)
        self.assertTrue(call_tool("search_tenders", {"limit": -1})["isError"])

    def test_http(self):
        token = "a" * 36
        with (
            patch.dict(os.environ, INFRAMETRICS_MCP_TOKEN=token),
            TestClient(crear(), base_url="http://127.0.0.1:8790") as client,
        ):
            self.assertEqual(client.post("/mcp").status_code, 401)
            headers = {
                "Authorization": "Bearer " + token,
                "Accept": "application/json, text/event-stream",
            }
            body = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "get_sync_status", "arguments": {}},
            }
            r = client.post("/mcp", headers=headers, json=body)
            self.assertIn("canales", r.json()["result"]["structuredContent"])
            self.assertEqual(
                client.post(
                    "/mcp",
                    headers={**headers, "Origin": "https://example.invalid"},
                    json=body,
                ).status_code,
                403,
            )
