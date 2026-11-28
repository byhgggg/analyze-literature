"""Exercise PDF evidence checks on a real two-page document with a repeated value."""
from pathlib import Path
import json
import os
from contextlib import closing
import sqlite3
import subprocess
import sys
import tempfile
import unittest

try:
    import pymupdf
except ImportError:
    pymupdf = None

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/analyze-literature/scripts"


@unittest.skipUnless(pymupdf, "PyMuPDF is needed to generate the two-page test PDF")
class PdfEvidenceTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.pdf = self.root / "paper.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((30, 30), "Reference gave 46(19) mb. Its signed value was -13.2 units.")
            document.new_page().insert_text((30, 30), "Target gave 46(19) mb. The measured\nwidth was 0.03 MeV.")
            document.save(self.pdf)
        self.package = self.root / "package"
        self.record = {"schema": 1, "paper": {"key": "demo", "version": "v1", "title": "Width", "citation": "Demo",
                       "source": "paper.pdf", "access": "full", "language": "en", "coverage": "Both pages."},
                       "nodes": [], "edges": [], "evidence": [
                           {"id": "E1", "kind": "text", "at": "PDF 第 1–2 页，结果", "note": "Width 0.03 MeV."},
                           {"id": "E2", "kind": "text", "at": "p. 2, target", "note": "Target cross section."}]}
        numbers = [{"id": "M1", "subject": "sample", "observable": "width", "kind": "measured", "value": 0.03,
                    "unit": "MeV", "uncertainties": [], "evidence": ["E1"]},
                   {"id": "M2", "subject": "target", "observable": "cross section", "kind": "measured", "value": 46,
                    "unit": "mb", "uncertainties": [{"label": "reported", "minus": 19, "plus": 19}], "evidence": ["E2"]}]
        self.write("numbers.json", numbers)
        self.valid = [{"evidence": "E1", "page": 2, "quote": "measured width was 0.03 MeV"},
                      {"evidence": "E2", "page": 2, "quote": "Target gave 46(19) mb"}]

    def write(self, name, data):
        dest = self.root / name
        dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return dest

    def cli(self, script, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPTS / script), *map(str, args)],
                              capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def build(self):
        result = self.cli("paper_package.py", "build", self.write("record.json", self.record), self.package, "--source",
                          "paper.pdf", "--original", self.pdf, "--measurements", self.root / "numbers.json")
        self.assertEqual(result.returncode, 0, result.stderr)

    def check(self, rows):
        return self.cli("pdf_evidence.py", "check", self.package, self.write("proofs.json", rows))

    def test_find_and_check_physical_pages_with_per_measurement_coverage(self):
        self.build()
        found = self.cli("pdf_evidence.py", "find", self.pdf, "46(19) mb")
        self.assertEqual(found.returncode, 0, found.stderr)
        self.assertIn("p. 1", found.stdout)
        self.assertIn("p. 2", found.stdout)
        result = self.check(self.valid)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("M2", result.stdout)
        for replacement, issue in (({"quote": "46(19) mb"}, "multiple"), ({"evidence": "E7"}, "unknown"),
                                   ({"page": 1}, "p. 2"), ({"quote": "Target gave 46(9) mb"}, "quote"),
                                   ({"quote": "Target gave 46(19) MB"}, "quote")):
            with self.subTest(replacement=replacement):
                bad = self.check([self.valid[0], dict(self.valid[1], **replacement)])
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn(issue, bad.stderr.lower())
        missing = self.check(self.valid[:1])
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("M2", missing.stderr)

    def test_true_pdf_hit_does_not_validate_wrong_recorded_page_or_printed_number(self):
        self.record["evidence"][1]["at"] = "PDF p. 1; journal p. 2"
        self.build()
        result = self.check(self.valid)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("locator", result.stderr)
        for quote in ("+13.2 units", "13.2 units", "6(19) mb", "0.0 MeV"):
            result = self.cli("pdf_evidence.py", "find", self.pdf, quote)
            self.assertNotEqual(result.returncode, 0, quote)

    def author(self, proofs=None, *, no_libraries=False):
        args = [sys.executable, "-B", "-X", "utf8"]
        if no_libraries:
            args.append("-S")
        args.extend([SCRIPTS / "paper_package.py", "author", self.write("record.json", self.record), self.package,
                     "--source", "paper.pdf", "--original", self.pdf, "--measurements", self.root / "numbers.json",
                     "--reading", self.write("reading.json", {"title":"Target", "paragraphs":[
                         {"text":"The target has a measurable width.", "evidence":["E1"]}]})])
        if proofs is not None:
            args.extend(["--page-proofs", self.write("page-proofs.json", proofs)])
        return subprocess.run(list(map(str, args)), capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_author_requires_proofs_before_publish_and_keeps_them_portable(self):
        for payload in (None, [], [self.valid[0], dict(self.valid[1], page=1)]):
            result = self.author(payload)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.package.exists())
        result = self.author(self.valid)
        self.assertEqual(result.returncode, 0, result.stderr)
        stored = self.package / "data/page-proofs.json"
        self.assertEqual(json.loads(stored.read_text(encoding="utf-8")), self.valid)
        self.assertEqual(self.cli("pdf_evidence.py", "check", self.package).returncode, 0)
        stored.write_text("[]", encoding="utf-8")
        self.assertNotEqual(self.cli("paper_package.py", "verify", self.package).returncode, 0)

    def test_shared_evidence_needs_a_measurement_binding_for_each_result(self):
        numbers = self.root / "numbers.json"
        items = json.loads(numbers.read_text(encoding="utf-8"))
        items[1]["evidence"] = ["E1"]
        self.write("numbers.json", items)
        bound = [dict(self.valid[0], measurement="M1"), dict(self.valid[1], evidence="E1", measurement="M2")]
        for proofs in ([self.valid[0]], bound[:1], [dict(bound[0], measurement="M8"), bound[1]],
                       [bound[0], dict(bound[1], evidence="E2")], [dict(bound[0], quote="0.03"), bound[1]]):
            self.assertNotEqual(self.author(proofs).returncode, 0)
            self.assertFalse(self.package.exists())
        result = self.author([*bound, self.valid[1]])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any("46(19)" in line for line in result.stdout.splitlines() if line.startswith("M1 |")))

    def test_visual_attestation_and_reader_without_pdf_libraries(self):
        self.record["evidence"][1]["kind"] = "table"
        proof = {"evidence":"E2", "page":2, "measurement":"M2", "visual":"Table 1, target row, cross section 46(19) mb."}
        self.assertNotEqual(self.author([self.valid[0], dict(proof, page=42)]).returncode, 0)
        self.assertFalse(self.package.exists())
        text_without_lib = self.author(self.valid, no_libraries=True)
        self.assertNotEqual(text_without_lib.returncode, 0)
        self.assertFalse(self.package.exists())
        manual = {"evidence":"E1", "page":2, "measurement":"M1", "visual":"Target paragraph, measured width 0.03 MeV."}
        result = self.author([manual, proof], no_libraries=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MANUAL", result.stdout)
        self.assertIn("no PDF text search", result.stdout)

    def test_quantitative_author_requires_all_local_page_evidence_including_non_measurements(self):
        self.record["evidence"] += [
            {"id":"E3", "kind":"text", "at":"PDF p. 1, reference paragraph", "note":"Comparison at 46 mb."},
            {"id":"E4", "kind":"metadata", "at":"External reference [3], p. 47", "note":"Cited comparison."}]
        incomplete = self.author(self.valid)
        self.assertNotEqual(incomplete.returncode, 0)
        self.assertIn("E3", incomplete.stderr)
        self.assertNotIn("E4", incomplete.stderr)
        self.assertFalse(self.package.exists())
        correct = self.author([*self.valid, {"evidence":"E3","page":1,"quote":"Reference gave 46(19) mb"}])
        self.assertEqual(correct.returncode, 0, correct.stderr)

    def test_manual_claim_on_searchable_page_needs_distinct_context_from_that_page(self):
        self.record["evidence"][1]["kind"] = "table"
        manual = {"evidence":"E2", "page":2, "visual":"Table 1, target row and central value 46(19) mb."}
        for row in (manual, dict(manual, context="Reference gave 46(19) mb"),
                    dict(manual, context="46(19) mb")):
            rejected = self.author([self.valid[0], row])
            self.assertNotEqual(rejected.returncode, 0)
            self.assertFalse(self.package.exists())
        valid = self.author([self.valid[0], dict(manual, context="Target gave 46(19) mb")])
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertIn("context matched", valid.stdout)

    def test_a_real_raster_page_can_be_checked_manually(self):
        self.record["evidence"][1]["kind"] = "visual"
        with pymupdf.open(self.pdf) as source, pymupdf.open() as copy:
            copy.insert_pdf(source, from_page=0, to_page=0)
            pixmap = source[1].get_pixmap()
            page = copy.new_page()
            page.insert_image(page.rect, pixmap=pixmap)
            copy.save(self.root / "scan.pdf")
        self.pdf = self.root / "scan.pdf"
        self.record["evidence"][0]["at"] = "PDF p. 1"
        rows = [{"evidence":"E1","page":1,"quote":"Its signed value was -13.2 units"},
                {"evidence":"E2","page":2,"visual":"Target line, central value 46 and uncertainty 19 mb."}]
        success = self.author(rows)
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertIn("no usable page text", success.stdout)

    def test_page_exports_copyable_native_lines_and_find_supplies_context(self):
        page = self.cli("pdf_evidence.py", "page", self.pdf, "2")
        self.assertEqual(page.returncode, 0, page.stderr)
        lines = [json.loads(line.partition("\t")[2]) for line in page.stdout.splitlines() if "\t" in line]
        self.assertIn("Target gave 46(19) mb. The measured", lines)
        self.assertIn("width was 0.03 MeV.", lines)
        found = self.cli("pdf_evidence.py", "find", self.pdf, "46(19)")
        self.assertIn("Reference gave 46(19) mb", found.stdout)
        self.assertIn("Target gave 46(19) mb", found.stdout)
        self.assertIn("page PDF PAGE", self.cli("pdf_evidence.py", "find", self.pdf, "0.0 3 MeV").stderr)
        self.assertNotEqual(self.cli("pdf_evidence.py", "page", self.pdf, "3").returncode, 0)

    def test_collected_legacy_pdf_with_measurements_requires_fingerprinted_proofs(self):
        self.build()
        catalog = self.write("collection.json", {"schema":1, "language":"en", "question":"Where was the target signal?",
                            "papers":[{"id":"a","record":"package/package.json"}], "comparisons":[]})
        self.assertEqual(self.cli("collection_record.py", catalog, "--package-index", self.root / "index.md").returncode, 0)
        self.assertEqual(self.cli("collection_record.py", catalog, "--verify-package").returncode, 0)
        self.write("package/data/page-proofs.json", self.valid)
        r = self.cli("collection_record.py", catalog, "--verify-publication")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("page-proofs.json", r.stderr)

    def test_verified_collection_with_authored_quantitative_pdf(self):
        self.assertEqual(self.author(self.valid).returncode, 0)
        catalog = self.write("collection.json", {"schema":1, "language":"en", "question":"What does the PDF report?",
                            "papers":[{"id":"a","record":"package/package.json"}], "comparisons":[]})
        self.assertEqual(self.cli("collection_record.py", catalog, "--package-index", self.root / "index.md").returncode, 0)
        r = self.cli("collection_record.py", catalog, "--verify-publication", "--require-measurements")
        self.assertEqual(r.returncode, 0, r.stderr)
        database = self.root / "research/measurements.sqlite"
        absent = self.cli("collection_record.py", catalog, "--verify-publication", "--database", database)
        self.assertNotEqual(absent.returncode, 0)
        self.assertEqual(self.cli("measurement_db.py", database, catalog).returncode, 0)
        self.assertEqual(self.cli("collection_record.py", catalog, "--verify-publication").returncode, 0)
        with closing(sqlite3.connect(database)) as store:
            store.execute("UPDATE measurements SET value = 0")
            store.commit()
        changed = self.cli("collection_record.py", catalog, "--verify-publication")
        self.assertNotEqual(changed.returncode, 0)
        self.assertIn("SQLite table differs", changed.stderr)
