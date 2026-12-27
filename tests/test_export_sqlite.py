import csv
import gzip
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts import export_sqlite as exporter


class ExportSqliteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "export.db.gz"
        rows = []
        for table in exporter.TABLAS:
            if table == "observaciones":
                for i in range(1, 4):
                    self.write(f"{table}_p{i:02}.csv", [[str(i), "c", "i"]])
                rows.append(f"| `{table}.csv` | 3 | fixture |")
            else:
                self.write(f"{table}.csv", [["1", "c", "i"]])
                rows.append(f"| `{table}.csv` | 1 | fixture |")
        (self.root / "README.md").write_text("\n".join(rows), encoding="utf-8")

    def write(self, name, rows, header=("id", "contract_id", "item_id", "province_code")):
        with (self.root / name).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            writer.writerows([row + ["28"] if len(row) == 3 else row for row in rows])

    def test_three_shards(self):
        self.assertEqual(exporter.export(self.root, self.out)["observaciones"], 3)
        db_path = self.root / "test.db"
        db_path.write_bytes(gzip.decompress(self.out.read_bytes()))
        with sqlite3.connect(db_path) as db:
            self.assertEqual(db.execute("SELECT id FROM observaciones ORDER BY id").fetchall(),
                             [("1",), ("2",), ("3",)])

    def test_missing_last_shard_preserves_previous(self):
        (self.root / "observaciones_p03.csv").unlink()
        self.out.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "manifiesto=3"):
            exporter.export(self.root, self.out)
        self.assertEqual(self.out.read_bytes(), b"previous")

    def test_gap(self):
        (self.root / "observaciones_p02.csv").unlink()
        with self.assertRaisesRegex(ValueError, "numeración"):
            exporter.export(self.root, self.out)

    def test_mixed(self):
        self.write("observaciones.csv", [["1", "c", "i"]])
        with self.assertRaisesRegex(ValueError, "coexistentes"):
            exporter.export(self.root, self.out)

    def test_header_mismatch(self):
        self.write("observaciones_p03.csv", [["3", "c", "i"]], ("id", "contract_id", "item_id", "wrong"))
        with self.assertRaisesRegex(ValueError, "cabecera distinta"):
            exporter.export(self.root, self.out)

    def test_unsplit(self):
        for part in self.root.glob("observaciones_p*.csv"):
            part.unlink()
        self.write("observaciones.csv", [[str(i), "c", "i"] for i in range(1, 4)])
        self.assertEqual(exporter.export(self.root, self.out)["observaciones"], 3)


if __name__ == "__main__":
    unittest.main()
