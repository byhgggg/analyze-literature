"""End-to-end checks for portable collection indexes and per-paper evidence links."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit


SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts"


class PackagedCollectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.archive = self.root / "reading"
        self.archive.mkdir()
        self.manifest = self.archive / "collection.json"
        self.index = self.archive / "index.md"
        self.synthesis = self.archive / "synthesis.md"
        self.collection = {
            "schema": 1, "language": "en", "question": "How did mean timing change?",
            "papers": [], "comparisons": [],
        }

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / name), *map(str, args)],
                              cwd=self.root, capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})

    def collect(self, *args):
        self.manifest.write_text(json.dumps(self.collection, ensure_ascii=False), encoding="utf-8")
        return self.run_script("collection_record.py", self.manifest, *args)

    def add_paper(self, version, slug, value, *, packaged=True):
        raw = self.root / ("input-" + version)
        raw.mkdir()
        title = "Trial timing " + version
        original = raw / "timing.txt"
        original.write_text(
            f"{title}\n\nMethods\nWe measured the time required to complete the trial in ten runs. "
            "Each run used the same test conditions.\n\n"
            f"Results\nThe mean time was {value} ms. We included all ten observations.\n\n"
            "Discussion\nVariation between runs limits interpretation of the mean. "
            "This short synthetic report is the complete text of the test fixture.\n",
            encoding="utf-8")
        record = raw / "paper.json"
        data = {
            "schema": 1,
            "paper": {"key": "timing", "title": title, "citation": title, "source": "timing.txt",
                      "version": version, "access": "full", "coverage": "Complete synthetic report."},
            "evidence": [{"id": "E1", "kind": "text", "at": "Results, paragraph 1",
                          "note": f"The mean time was {value} ms."}], "nodes": [], "edges": []}
        record.write_text(json.dumps(data), encoding="utf-8")
        if packaged:
            folder = self.archive / "papers" / slug
            folder.parent.mkdir(exist_ok=True)
            result = self.run_script("paper_package.py", "build", record, folder, "--original", original,
                                     "--source", "timing.txt")
            self.assertEqual(result.returncode, 0, result.stderr)
            relative = (folder / "package.json").relative_to(self.archive).as_posix()
        else:
            relative = os.path.relpath(record, self.archive)
        self.collection["papers"].append({"id": version, "record": relative})
        return record

    def two_versions(self):
        self.add_paper("v1", "early #1", 4)
        self.add_paper("v2", "修订 (2)", 3)
        self.collection["comparisons"].append({
            "claim": "The reported mean fell by 1 ms.", "comparability": "direct",
            "basis": "Both reports include ten trials.", "independence": "unknown",
            "provenance": "No run identifiers were provided.",
            "sides": [{"paper": "v1", "observation": "The first version reports 4 ms.", "evidence": ["E1"]},
                      {"paper": "v2", "observation": "The second version reports 3 ms.", "evidence": ["E1"]}],
        })

    def resolved_links(self, page):
        result = []
        for destination in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            url = urlsplit(destination)
            self.assertFalse(url.netloc or url.scheme, destination)
            target = (page.parent / unquote(url.path)).resolve() if url.path else page.resolve()
            self.assertTrue(target.is_relative_to(page.parent) and target.is_file(), destination)
            if url.fragment:
                self.assertIn(f'id="{url.fragment}"', target.read_text(encoding="utf-8"))
            result.append((target.relative_to(page.parent).as_posix(), url.fragment))
        return result

    def test_moving_archive_preserves_index_and_independent_synthesis(self):
        self.two_versions()
        result = self.collect("--package-index", self.index)
        self.assertEqual(result.returncode, 0, result.stderr)
        moved = self.root / "moved archive"
        self.archive.rename(moved)
        index = moved / "index.md"
        synthesis = moved / "synthesis.md"
        catalogs = [("papers/early #1/index.md", ""), ("papers/修订 (2)/index.md", "")]
        self.assertCountEqual(self.resolved_links(index), [("reading.md", ""), ("synthesis.md", ""),
                                                           ("data/resources.json", ""), *catalogs])
        self.assertNotIn("Complete synthetic report", index.read_text(encoding="utf-8"))
        self.assertEqual(self.run_script("collection_record.py", moved / "collection.json",
                                         "--verify-package").returncode, 0)
        self.assertCountEqual(self.resolved_links(synthesis), [
            ("papers/early #1/analysis/evidence.md", "e1"), ("papers/修订 (2)/analysis/evidence.md", "e1"),
            *catalogs])
        text = synthesis.read_text(encoding="utf-8")
        for field in ["claim", "basis", "provenance"]:
            self.assertIn(self.collection["comparisons"][0][field], text)
        self.assertFalse(list(moved.rglob("note.md")))

    def test_research_catalog_and_version_scoped_evidence(self):
        self.two_versions()
        published = self.collect("--package-index", self.index)
        self.assertEqual(published.returncode, 0, published.stderr)
        resources = json.loads((self.archive / "data/resources.json").read_text(encoding="utf-8"))
        self.assertEqual(resources["canonical_collection"], "collection.json")
        self.assertEqual(resources["paper_packages"], {row["id"]: row["record"]
                                                       for row in self.collection["papers"]})
        def rows(role):
            path = self.archive / resources["resources"][role]
            return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        catalog = {row["id"]: row for row in rows("catalog")}
        self.assertEqual(list(catalog), ["v1", "v2"])
        for ident, row in catalog.items():
            self.assertEqual((row["key"], row["version"], row["source"], row["access"]),
                             ("timing", ident, "timing.txt", "full"))
            self.assertEqual(row["coverage"], "Complete synthetic report.")
            for field in ["package", "reading", "evidence_page", "evidence_data", "original"]:
                self.assertTrue((self.archive / row[field]).is_file(), row[field])
        comparison, = rows("comparisons")
        self.assertEqual(comparison["sides"], self.collection["comparisons"][0]["sides"])
        self.assertEqual([ref["id"] for ref in comparison["evidence_links"]], ["v1:E1", "v2:E1"])
        for ref in comparison["evidence_links"]:
            ident, eid = ref["id"].split(":")
            url = urlsplit(ref["href"])
            self.assertEqual(unquote(url.path), catalog[ident]["evidence_page"])
            self.assertEqual(url.fragment, eid.lower())

    def test_compact_publication_links_readings_originals_and_database_after_move(self):
        self.two_versions()
        published = self.collect("--publish")
        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual({p.name for p in self.archive.iterdir()},
                         {"papers", "research", "reading.md", "comparisons.md", "collection.json"})
        resources = json.loads((self.archive / "research/resources.json").read_text(encoding="utf-8"))["resources"]
        self.assertEqual(resources["index"], resources["reading"])
        self.assertTrue(all((self.archive / name).is_file() for name in resources.values()))
        links = {name for name, _ in self.resolved_links(self.archive / "reading.md")}
        for folder in (self.archive / "papers").iterdir():
            relative = folder.relative_to(self.archive)
            self.assertIn((relative / "reading.md").as_posix(), links)
            self.assertIn((relative / "original/timing.txt").as_posix(), links)
        moved = self.root / "moved book"
        self.archive.rename(moved)
        result = self.run_script("collection_record.py", moved / "collection.json", "--verify-publication")
        self.assertEqual(result.returncode, 0, result.stderr)
        (moved / resources["database"]).unlink()
        result = self.run_script("collection_record.py", moved / "collection.json", "--verify-publication")
        self.assertNotEqual(result.returncode, 0)

    def test_compact_publication_preserves_an_existing_database(self):
        self.two_versions()
        database = self.archive / "research/measurements.sqlite"
        database.parent.mkdir()
        database.write_bytes(b"reader's existing database")
        result = self.collect("--publish")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(database.read_bytes(), b"reader's existing database")
        self.assertFalse((self.archive / "reading.md").exists())
        self.assertFalse((self.archive / "research/resources.json").exists())

    def test_v1_and_v2_packages_share_one_catalog(self):
        self.two_versions()
        old = self.archive / "papers" / "early #1"
        manifest = json.loads((old / "package.json").read_text(encoding="utf-8"))
        working = json.loads((self.root / "input-v1/paper.json").read_text(encoding="utf-8"))
        files = manifest["files"]
        # Build the exact original schema-1 member layout from the same raw paper.
        for name in list(files):
            if name == "reading.md" or name.endswith(".jsonl"):
                (old / name).unlink()
                del files[name]
        for part in ("nodes", "edges", "evidence"):
            name = f"data/{part}.json"
            payload = json.dumps(working[part]).encode("utf-8")
            (old / name).write_bytes(payload)
            files[name] = {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        manifest = {"schema": 1, "type": "paper-package", "original": manifest["original"], "files": files}
        (old / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
        result = self.collect("--package-index", self.index)
        self.assertEqual(result.returncode, 0, result.stderr)
        catalog = (self.archive / "data/catalog.jsonl").read_text(encoding="utf-8").splitlines()
        old_row, new_row = [json.loads(line) for line in catalog]
        self.assertEqual((old_row["package_schema"], new_row["package_schema"]), (1, 2))
        self.assertTrue(old_row["reading"].endswith("/index.md"))
        self.assertTrue(old_row["evidence_data"].endswith("/data/evidence.json"))
        self.assertTrue(new_row["reading"].endswith("/reading.md"))
        self.assertTrue(new_row["evidence_data"].endswith("/data/evidence.jsonl"))
        self.assertEqual(self.collect("--verify-package").returncode, 0)

    def test_verification_detects_changed_or_incomplete_delivery_and_preserves_old_validation(self):
        self.two_versions()
        self.assertEqual(self.collect().returncode, 0)
        self.assertEqual(self.collect("--verify-package").returncode, 1)
        self.assertEqual(self.collect("--package-index", self.index).returncode, 0)
        for name in ["data/catalog.jsonl", "data/comparisons.jsonl", "data/resources.json",
                     "reading.md", "index.md", "synthesis.md"]:
            with self.subTest(name=name):
                path = self.archive / name
                original = path.read_bytes()
                path.unlink()
                self.assertEqual(self.collect("--verify-package").returncode, 1)
                if name in ("data/catalog.jsonl", "data/comparisons.jsonl"):
                    self.assertEqual(self.collect().returncode, 1)
                path.write_bytes(original)
                if name.startswith("data/"):
                    path.write_bytes(original.replace(b'"v1"', b'"edited"') if name != "data/resources.json"
                                     else original.replace(b'collection.json', b'edited.json'))
                    self.assertEqual(self.collect().returncode, 1)
                    path.write_bytes(original)
        self.collection["comparisons"][0]["basis"] += " An additional qualification."
        self.assertEqual(self.collect().returncode, 1)

    def test_authored_reading_and_unused_evidence_id(self):
        self.two_versions()
        draft = self.root / "authored.json"
        authored = {"title": "Reading both reports", "paragraphs": [
            {"text": "The first version reports four milliseconds.", "evidence": ["v1:E1"]}]}
        draft.write_text(json.dumps(authored), encoding="utf-8")
        self.assertNotEqual(self.collect("--reading", draft).returncode, 0)
        authored["paragraphs"][0]["evidence"] = ["v2:E9"]
        draft.write_text(json.dumps(authored), encoding="utf-8")
        self.assertNotEqual(self.collect("--package-index", self.index, "--reading", draft).returncode, 0)
        self.assertFalse(self.index.exists() or (self.archive / "data").exists())
        authored["paragraphs"][0]["evidence"] = ["v1:E1"]
        draft.write_text(json.dumps(authored), encoding="utf-8")
        result = self.collect("--package-index", self.index, "--reading", draft)
        self.assertEqual(result.returncode, 0, result.stderr)
        reading = self.archive / "reading.md"
        self.assertIn("The first version reports four milliseconds.", reading.read_text(encoding="utf-8"))
        self.assertIn(("papers/early #1/analysis/evidence.md", "e1"), self.resolved_links(reading))

    def test_new_outputs_are_exclusive_and_custom_index_verifies(self):
        self.two_versions()
        for name in ["reading.md", "data/catalog.jsonl", "data/comparisons.jsonl", "data/resources.json"]:
            path = self.archive / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("User notes", encoding="utf-8")
            self.assertEqual(self.collect("--package-index", self.index).returncode, 1)
            self.assertEqual(path.read_text(encoding="utf-8"), "User notes")
            self.assertFalse(self.index.exists() or self.synthesis.exists())
            path.unlink()
        result = self.collect("--package-index", self.archive / "reading.md")
        self.assertEqual(result.returncode, 1)
        result = self.collect("--package-index", self.archive / "开始阅读.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.collect("--verify-package").returncode, 0)

    def test_package_index_rejects_legacy_record_even_if_legacy_validation_passes(self):
        self.add_paper("v1", "early", 4, packaged=False)
        result = self.collect()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.collect("--package-index", self.index)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("package.json", result.stderr)
        self.assertFalse(self.synthesis.exists() or self.index.exists())

    def test_standalone_synthesis_can_use_legacy_and_packaged_readers_together(self):
        legacy = self.add_paper("v1", "early", 4, packaged=False)
        self.add_paper("v2", "revision", 3)
        result = self.run_script("paper_record.py", legacy, "--markdown", legacy.with_name("note.md"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.collection["comparisons"] = [{
            "claim": "The mean falls by 1 ms.", "comparability": "direct",
            "basis": "The reports use the same unit.", "independence": "unknown",
            "provenance": "The runs are unidentified.",
            "sides": [{"paper": "v1", "observation": "4 ms", "evidence": ["E1"]},
                      {"paper": "v2", "observation": "3 ms", "evidence": ["E1"]}],
        }]
        result = self.collect("--markdown", self.synthesis)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.synthesis.read_text(encoding="utf-8")
        for link in ["../input-v1/note.md", "../input-v1/note.md#e1",
                     "papers/revision/index.md", "papers/revision/analysis/evidence.md#e1"]:
            self.assertIn("](" + link + ")", text)

    def test_outside_package_and_outside_index_are_rejected(self):
        self.add_paper("v1", "early", 4)
        result = self.collect("--package-index", self.root / "index.md")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(self.synthesis.exists() or (self.root / "index.md").exists())
        shutil.move(str(self.archive / "papers" / "early"), self.root / "outside")
        self.collection["papers"][0]["record"] = "../outside/package.json"
        for flags in [(), ("--markdown", self.synthesis), ("--package-index", self.index)]:
            result = self.collect(*flags)
            self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(self.synthesis.exists() or self.index.exists())

    def test_preexisting_outputs_are_preserved_and_pair_validation_precedes_writes(self):
        self.two_versions()
        for existing, other in [(self.synthesis, self.index), (self.index, self.synthesis)]:
            existing.write_text("Handwritten", encoding="utf-8")
            result = self.collect("--package-index", self.index)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(existing.read_text(encoding="utf-8"), "Handwritten")
            self.assertFalse(other.exists())
            existing.unlink()
        early = self.archive / "papers" / "early #1"
        evidence = early / "analysis" / "evidence.md"
        with evidence.open(encoding="utf-8") as file:
            original = file.read()
        evidence.write_text(original.replace('id="e1"', 'id="removed"'), encoding="utf-8")
        manifest = early / "package.json"
        working_manifest = manifest.read_bytes()
        data = json.loads(working_manifest)
        changed = evidence.read_bytes()
        data["files"]["analysis/evidence.md"] = {"sha256": hashlib.sha256(changed).hexdigest(), "size": len(changed)}
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.collect().returncode, 1)
        self.assertEqual(self.collect("--package-index", self.index).returncode, 1)
        self.assertFalse(self.synthesis.exists() or self.index.exists())
        evidence.write_text(original, encoding="utf-8")
        manifest.write_bytes(working_manifest)
        (early / "index.md").unlink()
        self.assertEqual(self.collect("--markdown", self.synthesis).returncode, 1)
        self.assertFalse(self.synthesis.exists())


if __name__ == "__main__":
    unittest.main()
