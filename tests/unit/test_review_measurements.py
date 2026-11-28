"""Check the read-only, evidence-scoped measurement review view."""

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills/analyze-literature/scripts"
sys.path.insert(0, str(SCRIPTS))
from measurement_db import SCHEMA  # noqa: E402


class ReviewMeasurementsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = Path(temp.name) / "measurements.sqlite"

    def command(self, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "review_measurements.py"),
                               *map(str, args)], capture_output=True, encoding="utf-8")

    def populate(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO papers VALUES (?,?,?,?,?,?,?,?,?)", [
                (1, "alpha", "v1", "First", "original", "full", "full", "../alpha/package.json", "a"),
                (2, "beta", "v1", "Second", "original", "full", "full", "../beta/package.json", "b")])
            db.executemany("INSERT INTO evidence VALUES (?,?,?,?,?)", [
                (1, "E1", "table", "Table 1, row 2", "Shared result"),
                (1, "E2", "text", "Page 4", "Secondary source"),
                (1, "E3", "text", "Page 5", "Single result"),
                (2, "E1", "table", "Table B", "Other paper"),
                (2, "E2", "text", "Page 8", "Derived input")])
            db.executemany("INSERT INTO measurements VALUES (?,?,?,?,?,?,?)", [
                (1, "M1", "sample A", "radius", "derived", 2.8, "mm"),
                (1, "M2", "sample B", "radius", "measured", 3.2, "mm"),
                (1, "M3", "sample C", "radius", "measured", 4.0, "mm"),
                (2, "M1", "sample D", "radius", "measured", 5.0, "mm"),
                (2, "M2", "sample E", "radius", "extracted", 6.0, "mm")])
            db.executemany("INSERT INTO uncertainties VALUES (?,?,?,?,?,?)", [
                (1, "M1", 1, "stat", 0.1, 0.2),
                (1, "M1", 2, "systematic", 0.3, 0.4),
                (2, "M1", 1, "other paper", 0.5, 0.6)])
            db.executemany("INSERT INTO measurement_evidence VALUES (?,?,?)", [
                (1, "M1", "E1"), (1, "M1", "E2"), (1, "M2", "E1"), (1, "M3", "E3"),
                (2, "M1", "E1"), (2, "M2", "E2")])

    def test_default_selection_and_scoped_nested_data(self):
        self.populate()
        result = self.command(self.database)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([(row["paper_key"], row["measurement_id"]) for row in rows],
                         [("alpha", "M1"), ("alpha", "M2"), ("beta", "M2")])
        first = rows[0]
        self.assertEqual(first["package_path"], "../alpha/package.json")
        self.assertEqual(first["uncertainties"], [
            {"label": "stat", "minus": 0.1, "plus": 0.2},
            {"label": "systematic", "minus": 0.3, "plus": 0.4}])
        self.assertEqual(first["evidence"], [
            {"evidence_id": "E1", "locator": "Table 1, row 2", "note": "Shared result",
             "same_evidence_count": 2},
            {"evidence_id": "E2", "locator": "Page 4", "note": "Secondary source",
             "same_evidence_count": 1}])
        self.assertEqual(rows[1]["evidence"][0]["same_evidence_count"], 2)
        self.assertEqual(rows[2]["evidence"][0]["same_evidence_count"], 1)
        self.assertEqual(rows[2]["uncertainties"], [])

    def test_all_includes_single_evidence_and_keeps_local_ids_separate(self):
        self.populate()
        result = self.command(self.database, "--all")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(rows), 5)
        beta_m1 = next(row for row in rows if row["paper_key"] == "beta" and row["measurement_id"] == "M1")
        self.assertEqual(beta_m1["evidence"], [{"evidence_id": "E1", "locator": "Table B",
                                                "note": "Other paper", "same_evidence_count": 1}])
        self.assertEqual(beta_m1["uncertainties"], [
            {"label": "other paper", "minus": 0.5, "plus": 0.6}])

    def test_existing_database_unchanged_and_missing_file_not_created(self):
        self.populate()
        before = self.database.read_bytes()
        result = self.command(self.database)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.database.read_bytes(), before)
        absent = self.database.parent / "missing.sqlite"
        result = self.command(absent)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(absent.exists())
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
