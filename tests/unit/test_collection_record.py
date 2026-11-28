"""Integration tests for collection validation, versioned evidence and Markdown links."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit


SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class CollectionRecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.input = self.root / "collection.json"
        self.output = self.root / "reviews" / "notes" / "synthesis.md"
        self.output.parent.mkdir(parents=True)
        self.sources = []
        self.paths = []
        for version, folder, eid, value in [("v1", "早期 #1", "E2", "4 ms"), ("v2", "late (2)", "E3", "3 ms")]:
            path = self.root / folder / "paper.json"
            path.parent.mkdir()
            data = {
                "schema": 1,
                "paper": {"key": "trial", "title": "Timing study", "citation": "Toy source",
                          "source": "Excerpt", "version": version, "access": "abstract",
                          "coverage": "Only the abstract was available."},
                "evidence": [{"id": eid, "kind": "abstract", "at": "Sentence 1", "note": value}],
                "nodes": [], "edges": []}
            write_json(path, data)
            note = self.command("paper_record.py", path, "--markdown")
            self.assertEqual(note.returncode, 0, note.stderr)
            path.with_name("note.md").write_text(note.stdout, encoding="utf-8")
            self.paths.append(path)
            self.sources.append(data)
        self.comparison = {
            "claim": "The timing changed between versions.", "comparability": "conditional",
            "basis": "Both report milliseconds, but the sample size may have changed.",
            "independence": "unknown", "provenance": "Neither excerpt identifies the sample.",
            "sides": [{"paper": "late", "observation": "The revision reports 3 ms.", "evidence": ["E3"]},
                      {"paper": "early", "observation": "The draft reports 4 ms.", "evidence": ["E2"]}]}
        self.collection = {"schema": 1, "language": "en", "question": "Did timing change?",
                           "papers": [{"id": key, "record": p.relative_to(self.root).as_posix()}
                                      for key, p in zip(["early", "late"], self.paths)],
                           "comparisons": [self.comparison]}
        self.save()

    def save(self):
        write_json(self.input, self.collection)

    def command(self, script, *args):
        return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / script), *map(str, args)],
                              cwd=self.root.parent, capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})

    def run_cli(self, *args):
        return self.command("collection_record.py", self.input, *args)

    def assert_invalid(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(result.stderr.strip())
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_linked_versions_uncertainty_and_source_order_reach_reader(self):
        # Windows-style relative input, nested output and reserved URL characters.
        self.collection["papers"][0]["record"] = r"早期 #1\paper.json"
        self.save()
        result = self.run_cli("--markdown", self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        md = self.output.read_text(encoding="utf-8")
        for phrase in [self.collection["question"], self.comparison["claim"], self.comparison["basis"],
                       self.comparison["provenance"], "v1", "v2", "Abstract"]:
            self.assertIn(phrase, md)
        for word in ["conditional", "unknown"]:
            self.assertIn(word, md.lower())
        self.assertLess(md.index("The revision reports"), md.index("The draft reports"))
        self.assertLess(md.index(self.comparison["claim"]), md.index("## Sources"))
        self.assertLess(md.index("v1"), md.index("v2"))
        destinations = []
        for target in re.findall(r"\]\(([^)]+)\)", md):
            url = urlsplit(target.strip("<>"))
            self.assertFalse(url.scheme or url.netloc)
            self.assertFalse(Path(unquote(url.path)).is_absolute())
            file = (self.output.parent / unquote(url.path)).resolve()
            self.assertTrue(file.is_file(), file)
            if url.fragment:
                self.assertIn(f'id="{url.fragment}"', file.read_text(encoding="utf-8"))
                destinations.append((file, url.fragment))
        self.assertEqual(destinations, [(self.paths[1].with_name("note.md"), "e3"),
                                        (self.paths[0].with_name("note.md"), "e2")])

    def test_evidence_must_exist_in_the_named_version(self):
        self.comparison["sides"][0]["evidence"] = ["E2"]
        self.save()
        message = self.assert_invalid("--markdown", self.output)
        self.assertIn("late", message)
        self.assertIn("E2", message)
        self.assertFalse(self.output.exists())

    def test_alias_duplicate_version_and_duplicate_reference_ids_are_rejected(self):
        papers = self.collection["papers"]
        for alias in [dict(papers[0], id="new-id"), dict(papers[1], id="early")]:
            with self.subTest(alias=alias):
                papers.append(alias)
                self.save()
                self.assert_invalid()
            papers.pop()
        self.sources[1]["paper"]["version"] = "v1"
        write_json(self.paths[1], self.sources[1])
        self.save()
        self.assert_invalid()

    def test_index_with_one_source_does_not_imply_comparison(self):
        self.collection["papers"].pop()
        self.collection["comparisons"] = []
        self.save()
        self.assertEqual(self.run_cli().returncode, 0)
        both = self.comparison["sides"]
        both[0] = dict(both[1])
        self.collection["comparisons"].append(self.comparison)
        self.save()
        self.assert_invalid()
        both.pop()
        self.save()
        self.assert_invalid()

    def test_invalid_categories_rationales_and_empty_evidence_are_rejected(self):
        for field, value in [("independence", "possibly"), ("provenance", ""), ("basis", "  "),
                             ("comparability", []), ("sides", [None, None])]:
            with self.subTest(field=field):
                old = self.comparison[field]
                self.comparison[field] = value
                self.save()
                self.assert_invalid()
            self.comparison[field] = old
        for invalid in [[], ["E3", "E3"], [None]]:
            self.comparison["sides"][0]["evidence"] = invalid
            self.save()
            self.assert_invalid()

    def test_all_declared_papers_and_figure_assets_are_validated(self):
        self.collection["comparisons"] = []
        self.save()
        self.sources[1]["paper"]["access"] = "full"
        self.sources[1]["evidence"][0]["kind"] = "visual"
        self.sources[1]["nodes"] = [{"id": "N1", "kind": "figure", "text": "Curve",
                                    "status": "reported", "evidence": ["E3"], "view": "inspected",
                                    "asset": "figures/curve.png"}]
        write_json(self.paths[1], self.sources[1])
        self.assertIn("curve.png", self.assert_invalid())
        self.paths[1].unlink()
        self.assertIn("late", self.assert_invalid())

    def test_malformed_duplicate_json_keys_and_invalid_nested_records(self):
        self.input.write_text('{"schema":1,"schema":1}', encoding="utf-8")
        self.assertIn("Duplicate", self.assert_invalid())
        self.input.write_text('{', encoding="utf-8")
        self.assert_invalid()
        self.save()
        self.paths[1].write_text('{"paper":{},"paper":{}}', encoding="utf-8")
        self.assertIn("Duplicate", self.assert_invalid())
        self.sources[1]["evidence"] *= 2
        write_json(self.paths[1], self.sources[1])
        self.assertIn("E3", self.assert_invalid())

    def test_render_requires_notes_and_cited_anchors_but_validation_does_not(self):
        note = self.paths[1].with_name("note.md")
        note.unlink()
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertIn("note.md", self.assert_invalid("--markdown", self.output))
        self.assertFalse(self.output.exists())
        note.write_text("# Hand-edited note\n", encoding="utf-8")
        self.assertIn("E3", self.assert_invalid("--markdown", self.output))
        self.assertFalse(self.output.exists())

    def test_render_preserves_existing_documents_and_inputs(self):
        self.output.write_text("handwritten", encoding="utf-8")
        for target in [self.output, self.input, self.paths[1], self.paths[0].with_name("note.md")]:
            with self.subTest(target=target):
                content = target.read_bytes()
                self.assert_invalid("--markdown", target)
                self.assertEqual(target.read_bytes(), content)

    def test_collection_language_follows_originals_and_explicit_override(self):
        del self.collection["language"]
        for source, path in zip(self.sources, self.paths):
            source["paper"]["original_language"] = "zh-CN"
            write_json(path, source)
        self.sources[0]["paper"]["original_language"] = "zh"
        write_json(self.paths[0], self.sources[0])
        self.save()
        self.assertEqual(self.run_cli("--markdown", self.output).returncode, 0)
        self.assertIn("## 读本", self.output.read_text(encoding="utf-8"))

        self.output.unlink()
        self.sources[1]["paper"]["original_language"] = "en"
        write_json(self.paths[1], self.sources[1])
        self.assertEqual(self.run_cli("--markdown", self.output).returncode, 0)
        self.assertIn("## Sources", self.output.read_text(encoding="utf-8"))

        self.output.unlink()
        self.collection.update(language="zh-CN", output_language="en")
        self.save()
        self.assertEqual(self.run_cli("--markdown", self.output).returncode, 0)
        self.assertIn("## Sources", self.output.read_text(encoding="utf-8"))

        self.output.unlink()
        del self.collection["language"], self.collection["output_language"]
        for source, path in zip(self.sources, self.paths):
            source["paper"]["original_language"] = "ja"
            write_json(path, source)
        self.collection["question"] = "二つの研究は一致するか。"
        self.save()
        self.assertEqual(self.run_cli("--markdown", self.output).returncode, 0)
        result = self.output.read_text(encoding="utf-8")
        self.assertIn(self.collection["question"], result)
        self.assertIn("## Sources", result)

    def test_relocatable_input_rejects_drive_relative_absolute_unc_and_remote_paths(self):
        for path in [str(self.paths[0].resolve()), r"C:trial\paper.json", r"\\host\share\paper.json",
                     "https://example.invalid/paper.json", "/mnt/papers/paper.json"]:
            with self.subTest(path=path):
                self.collection["papers"][0]["record"] = path
                self.save()
                self.assert_invalid()


if __name__ == "__main__":
    unittest.main()
