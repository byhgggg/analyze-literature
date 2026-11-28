"""Synthetic checks for standalone reading prose and evidence links."""
import sys
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "analyze-literature" / "scripts"))
from reading_text import collection_reading, paper_reading
from paper_package import load_package


class ReadingTextTest(unittest.TestCase):
    def setUp(self):
        self.paper = {
            "schema": 1,
            "paper": {"key": "trial", "title": "Trial timing", "citation": "Trial, 2026",
                      "source": "timing.txt", "version": "v1", "access": "full",
                      "coverage": "The complete synthetic report was examined.", "language": "en"},
            "evidence": [{"id": "E1", "kind": "text", "at": "Results, paragraph 1",
                          "note": "The mean time was 4 ms."}],
            "nodes": [{"id": "N1", "kind": "figure", "text": "Timing curve", "status": "reported",
                       "evidence": ["E1"], "view": "inspected", "asset": "figures/timing #1.png"}],
            "edges": [],
        }
        self.original = {"path": "original/timing #1.txt"}

    def test_authored_paragraphs_require_real_distinct_evidence(self):
        valid = {"title": "A question", "paragraphs": [
            {"text": "Why did the mean time change?", "evidence": ["E1"]}]}
        rendered = paper_reading(self.paper, self.original, valid)
        self.assertIn("analysis/evidence.md#e1", rendered)
        self.assertIn("original/timing%20%231.txt", rendered)
        for invalid in ({"title": "", "paragraphs": valid["paragraphs"]},
                        {"title": "A question", "paragraphs": []},
                        {"title": "A question", "paragraphs": [valid["paragraphs"][0]] * 2},
                        {"title": "A question", "paragraphs": [
                            {"text": "Unknown source.", "evidence": ["E2"]}]},
                        {"title": "A question", "paragraphs": [
                            {"text": "Repeated source.", "evidence": ["E1", "E1"]}]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                paper_reading(self.paper, self.original, invalid)

    def test_illustration_follows_paragraph_and_requires_inspection(self):
        article = {"title": "Timing", "paragraphs": [
            {"text": "The curve reports the timing.", "evidence": ["E1"], "figure": "N1"}]}
        rendered = paper_reading(self.paper, self.original, article)
        self.assertIn("![Timing curve](figures/timing%20%231.png)", rendered)
        self.assertLess(rendered.index("The curve reports"), rendered.index("![Timing curve]"))
        self.paper["nodes"][0]["view"] = "text-only"
        with self.assertRaises(ValueError):
            paper_reading(self.paper, self.original, article)

    def test_collection_citations_stay_scoped_to_their_papers(self):
        collection = {"language": "en", "question": "Which studies overlap?", "comparisons": [],
                      "papers": [{"id": "a", "record": "papers/a #1/package.json"},
                                 {"id": "b", "record": "papers/b/package.json"}]}
        sources = {}
        for ident in ("a", "b"):
            location = ROOT / "synthetic" / ident
            sources[ident] = SimpleNamespace(record=location / "package.json",
                                             evidence_page=location / "analysis/evidence.md",
                                             paper={"title": f"Study {ident}", "coverage": "Abstract."},
                                             evidence={"E1": {"at": "abstract, sentence 2"}})
        article = {"title": "A comparison", "paragraphs": [
            {"text": "The studies report a shared quantity.", "evidence": ["a:E1", "b:E1"]}]}
        rendered = collection_reading(collection, sources, article)
        self.assertIn("papers/a%20%231/analysis/evidence.md#e1", rendered)
        self.assertIn("papers/b/analysis/evidence.md#e1", rendered)
        for reference in ("E1", "c:E1", "b:E2"):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                collection_reading(collection, sources, {"title": "Invalid", "paragraphs": [
                    {"text": "Unknown reference.", "evidence": [reference]}]})

    def test_legacy_fallback_preserves_scope_and_original_link(self):
        fixture = ROOT / "tests/fixtures/paper-package-v1.zip"
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary)
            with ZipFile(fixture) as archive:
                archive.extractall(package)
            manifest = package / "package.json"
            data = load_package(manifest)
            original = json.loads(manifest.read_text(encoding="utf-8"))["original"]
            rendered = paper_reading(data, original)
        self.assertIn("Only the results and figure 1 were examined.", rendered)
        self.assertIn("original/Study%20%231%20%28v2%29.txt", rendered)
        self.assertIn("Measured difference.", rendered)


if __name__ == "__main__":
    unittest.main()
