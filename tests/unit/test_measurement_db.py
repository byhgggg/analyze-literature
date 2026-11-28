"""Query numerical results from two editions without losing asymmetric or split errors."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills/analyze-literature/scripts"


class ResearchDatabaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "results.sqlite"
        self.cli = SCRIPTS / "measurement_db.py"

    def command(self, script, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), *map(str, args)],
                              capture_output=True, encoding="utf-8")

    def package(self, edition, errors):
        record = {"schema": 1, "paper": {"key": "same", "title": "Test measurement",
                  "citation": "Test", "source": "Test original", "version": edition, "access": "abstract",
                  "language": "en", "coverage": "Abstract only."}, "lead": [],
                  "evidence": [{"id": "E1", "kind": "abstract", "at": "Abstract, final sentence",
                                "note": "The radius was estimated from the signal."}], "edges": [], "nodes": []}
        original = self.root / "original.txt"
        original.write_text("Experiment with two samples. The radius was estimated from the signal.", encoding="utf-8")
        draft = self.root / "draft.json"
        draft.write_text(json.dumps(record), encoding="utf-8")
        numbers = self.root / "numbers.json"
        numbers.write_text(json.dumps([{"id": "M1", "observable": "radius", "subject": "sample A",
                              "kind": "extracted", "value": 2.8, "unit": "mm", "uncertainties": errors,
                              "evidence": ["E1"]}]), encoding="utf-8")
        folder = self.root / edition
        result = self.command(SCRIPTS / "paper_package.py", "build", draft, folder, "--original", original,
                              "--source", original.name, "--measurements", numbers)
        self.assertEqual(result.returncode, 0, result.stderr)
        return folder / "package.json"

    def test_collection_keeps_scoped_ids_uncertainties_and_locators(self):
        a = self.package("v1", [{"label":"reported","minus":0.18,"plus":0.16}])
        b = self.package("v2", [{"label":"exp","minus":0.026,"plus":0.026},
                                {"label":"model","minus":0.024,"plus":0.024}])
        collection = self.root / "collection.json"
        collection.write_text(json.dumps({"schema":1, "question":"Did the radius change?", "language":"en",
            "papers":[{"id":"a","record":a.relative_to(self.root).as_posix()},
                      {"id":"b","record":b.relative_to(self.root).as_posix()}],"comparisons":[]}), encoding="utf-8")
        result = self.command(self.cli, self.db, collection, a)
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM measurements").fetchone()[0], 2)
            self.assertEqual(db.execute("""SELECT p.version,u.label,u.minus,u.plus,e.locator
                FROM measurements m JOIN papers p USING(paper_id)
                JOIN uncertainties u USING(paper_id,measurement_id)
                JOIN measurement_evidence me USING(paper_id,measurement_id)
                JOIN evidence e USING(paper_id,evidence_id)
                ORDER BY p.version,u.label""").fetchall(),
                [("v1","reported",0.18,0.16,"Abstract, final sentence"),
                 ("v2","exp",0.026,0.026,"Abstract, final sentence"),
                 ("v2","model",0.024,0.024,"Abstract, final sentence")])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_v1_does_not_infer_missing_quantities_from_text(self):
        fixture = ROOT / "tests/fixtures/paper-package-v1.zip"
        package = self.root / "legacy"
        package.mkdir()
        with ZipFile(fixture) as archive:
            archive.extractall(package)
        result = self.command(self.cli, self.db, package / "package.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM measurements").fetchone(), (0,))
            self.assertGreater(db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)


    def test_published_collection_rejects_stale_views_and_missing_members(self):
        a = self.package("v1", [])
        b = self.package("v2", [])
        collection = self.root / "collection.json"
        catalog = {"schema": 1, "question": "Did the radius change?", "language": "en",
                   "papers": [{"id": "a", "record": a.relative_to(self.root).as_posix()},
                              {"id": "b", "record": b.relative_to(self.root).as_posix()}], "comparisons": []}
        collection.write_text(json.dumps(catalog), encoding="utf-8")
        result = self.command(SCRIPTS / "collection_record.py", collection, "--package-index", self.root / "index.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        for members in ([catalog["papers"][0]], [catalog["papers"][0], dict(catalog["papers"][0], id="b")]):
            with self.subTest(members=members):
                collection.write_text(json.dumps(dict(catalog, papers=members)), encoding="utf-8")
                result = self.command(self.cli, self.db, collection)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.db.exists())

    def test_conflicting_edition_cannot_overwrite_a_dataset(self):
        a = self.package("v1", [])
        a.parent.rename(self.root / "other-copy")
        b = self.package("v1", [{"label": "experimental", "minus": 0.1, "plus": 0.2}])
        result = self.command(self.cli, self.db, self.root / "other-copy/package.json", b)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Conflicting packages", result.stderr)
        self.assertFalse(self.db.exists())

    def test_existing_file_and_failure_leave_no_partial_database(self):
        result = self.command(self.cli, self.db, self.root / "missing/package.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.db.exists())
        self.db.write_bytes(b"handwritten")
        result = self.command(self.cli, self.db, self.root / "missing/package.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.db.read_bytes(), b"handwritten")
