"""Build and verify a portable, independently readable paper archive through its CLI."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import zipfile
from urllib.parse import quote

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts"
sys.path.insert(0, str(SCRIPTS))


class PaperPackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.record = self.base / "draft" / "paper.json"
        self.dest = self.base / "archive" / "one"
        self.original = self.base / "Study #1 (v2).txt"
        self.original.write_bytes((
            "A short experiment\r\n\r\nMethods\r\nWe measured the two samples at the same temperature. "
            "We repeated the measurement three times in each trial.\r\n\r\n"
            "Results\r\nThe mean difference was 3 units. The second trial gave the same result.\r\n"
        ).encode())
        self.snapshot = "sources/excerpt A.txt"
        self.image = "figures/曲线 #2 (A).png"
        for name, content in [(self.snapshot, b"The mean difference was 3 units.\n"),
                              (self.image, b"figure crop bytes")]:
            path = self.record.parent / name
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
        self.data = {
            "schema": 1,
            "paper": {"key": "trial", "title": "A short experiment", "citation": "Test, 2026",
                      "source": "User's reading copy", "version": "v2", "access": "partial",
                      "coverage": "Only the results and figure 1 were examined.", "language": "en"},
            "lead": ["N4", "N1"], "inventory": ["Fig. 1, measurements, p. 3."],
            "evidence": [{"id": "E1", "kind": "text", "at": "v2, p. 3", "note": "Difference of 3.",
                          "anchor": {"file": self.snapshot, "lines": [1, 1], "quote": "was 3 units."}},
                         {"id": "E2", "kind": "visual", "at": "v2, Fig. 1a", "note": "Pairs of dots."}],
            "nodes": [{"id": "N1", "kind": "result", "text": "Measured difference.", "status": "reported",
                       "evidence": ["E1"]},
                      {"id": "N4", "kind": "figure", "text": "Measured pairs.", "status": "reported",
                       "evidence": ["E2"], "view": "inspected", "asset": self.image.replace("/", "\\"),
                       "details": {"Axes": "Sample and reading."}},
                      {"id": "N3", "kind": "method", "text": "Replicated trial.", "status": "reported",
                       "evidence": ["E1"], "details": {"Input": "Two samples."}}],
            "edges": [{"from": "N3", "to": "N1", "relation": "supports", "why": "A repeat confirmed it.",
                       "status": "reconstructed", "evidence": ["E1"]}]}

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "paper_package.py"), *map(str, args)],
                              capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def build(self, *options):
        self.record.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        return self.cli("build", self.record, self.dest, "--original", self.original,
                        "--source", "https://example.org/study/v2", *options)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)



    def test_author_carries_crop_receipt_through_move_and_rejects_unrelated_receipt(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF unavailable")
        pdf = self.base / "study.pdf"
        with pymupdf.open() as document:
            for page_text in ("First page: methods", "Second page: comparison", "Third page: figure"):
                document.new_page().insert_text((72, 72), page_text)
            document.save(pdf)
        image = self.record.parent / self.image
        image.unlink()
        self.assert_ok(subprocess.run(
            [sys.executable, str(SCRIPTS / "crop_figure.py"), str(pdf), "3", "0", "0", "1", "1", str(image)],
            capture_output=True, text=True))
        reading = self.base / "reading.json"
        reading.write_text(json.dumps({"paper": {"key": "trial", "version": "v2"},
                                       "reading": {"title": "Figure 1", "paragraphs": [
                                           {"text": "The figure displays the experiment.", "evidence": ["E2"]}]}}),
                           encoding="utf-8")
        self.record.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        args = ("author", self.record, self.dest, "--original", pdf,
                "--source", "study.pdf", "--reading", reading)
        self.assert_ok(self.cli(*args))
        receipt = self.dest / (self.image + ".json")
        self.assertTrue(receipt.is_file())
        self.assertEqual(json.loads(receipt.read_text(encoding="utf-8"))["source_pdf"],
                         "../original/study.pdf")
        moved = self.base / "moved"
        self.dest.rename(moved)
        self.assert_ok(self.cli("verify", moved))
        manifest = json.loads((moved / "package.json").read_text(encoding="utf-8"))
        self.assertIn(self.image + ".json", manifest["files"])
        changed = json.loads((moved / (self.image + ".json")).read_text(encoding="utf-8"))
        changed["physical_page"] = 2
        receipt_bytes = (json.dumps(changed, ensure_ascii=False) + "\n").encode("utf-8")
        (moved / (self.image + ".json")).write_bytes(receipt_bytes)
        manifest["files"][self.image + ".json"] = {
            "sha256": hashlib.sha256(receipt_bytes).hexdigest(), "size": len(receipt_bytes)}
        (moved / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assertNotEqual(self.cli("verify", moved).returncode, 0)

        self.dest = self.base / "archive" / "wrong"
        record = json.loads((image.parent / (image.name + ".json")).read_text(encoding="utf-8"))
        record["image_sha256"] = "0" * 64
        (image.parent / (image.name + ".json")).write_text(json.dumps(record), encoding="utf-8")
        bad = self.cli(*("author", self.record, self.dest, "--original", pdf,
                         "--source", "study.pdf", "--reading", reading))
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("crop", bad.stderr.lower())

    def test_v1_package_from_original_builder_remains_readable(self):
        # Frozen before the default writer changed, independent of today's example outputs.
        fixture = Path(__file__).resolve().parents[1] / "fixtures" / "paper-package-v1.zip"
        with zipfile.ZipFile(fixture) as archive:
            archive.extractall(self.dest)
        self.assert_ok(self.cli("verify", self.dest))
        from paper_package import load_package, load_research
        self.assertEqual(load_package(self.dest / "package.json"), self.data)
        self.assertEqual(load_research(self.dest / "package.json"), (self.data, []))

    def test_manifest_exposes_ordered_json_lines_and_no_inferred_measurements(self):
        self.assert_ok(self.build())
        manifest = json.loads((self.dest / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], 2)
        resources = manifest["resources"]
        self.assertEqual(resources["metadata"], "data/metadata.json")
        for role, part in [("claims", "nodes"), ("evidence", "evidence"), ("relations", "edges")]:
            self.assertEqual(resources[role], f"data/{role}.jsonl")
            with (self.dest / resources[role]).open(encoding="utf-8") as stream:
                self.assertEqual([json.loads(line) for line in stream], self.data[part])
        self.assertEqual(resources["measurements"], "data/measurements.jsonl")
        self.assertEqual((self.dest / resources["measurements"]).read_bytes(), b"")

    def test_author_requires_valid_prose_before_publishing(self):
        self.record.write_text(json.dumps(self.data), encoding="utf-8")
        args = ["author", self.record, self.dest, "--original", self.original, "--source", "Study v2"]
        missing = self.cli(*args)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("--reading", missing.stderr)
        self.assertFalse(self.dest.parent.exists())
        reading = self.base / "article.json"
        payload = {"paper": {"key": "trial", "version": "v2"}, "reading": {"title": "How do the samples differ?",
                   "paragraphs": [{"text": "The average difference was three units.", "evidence": ["E1"]}]}}
        for invalid in [None, dict(payload, paper={"key": "another", "version": "v2"})]:
            reading.write_text(json.dumps(invalid), encoding="utf-8")
            self.assertNotEqual(self.cli(*args, "--reading", reading).returncode, 0)
            self.assertFalse(self.dest.exists())
        reading.write_text(json.dumps(payload), encoding="utf-8")
        result = self.cli(*args, "--reading", reading)
        self.assert_ok(result)
        self.assertNotIn("migration draft", result.stdout.lower())
        self.assertIn("The average difference was three units.", (self.dest / "reading.md").read_text(encoding="utf-8"))
        self.assert_ok(self.cli("verify", self.dest))

    def test_build_without_prose_identifies_its_migration_draft(self):
        result = self.build()
        self.assert_ok(result)
        self.assertIn("migration draft", result.stdout.lower())
        self.assertIn("author", result.stdout)
        self.assert_ok(self.cli("verify", self.dest))

    def test_author_embeds_an_inspected_table_crop_after_its_paragraph(self):
        table = next(node for node in self.data["nodes"] if node["id"] == "N4")
        table.update(kind="table", text="Table of measured pairs.")
        self.data["evidence"][1].update(kind="table", at="v2, Table 1", note="The two columns list the pairs.")
        self.record.write_text(json.dumps(self.data), encoding="utf-8")
        reading = self.base / "reading.json"
        reading.write_text(json.dumps({"paper": {"key": "trial", "version": "v2"},
                                      "reading": {"title": "Paired samples", "paragraphs": [
                                          {"text": "Read the pairs across the columns.",
                                           "evidence": ["E2"], "figure": "N4"}]}}), encoding="utf-8")
        self.assert_ok(self.cli("author", self.record, self.dest, "--original", self.original,
                                "--source", "Study v2", "--reading", reading))
        markdown = (self.dest / "reading.md").read_text(encoding="utf-8")
        self.assertIn(f'\n\n![Table of measured pairs.]({quote(self.image)})\n', markdown)
        self.assertLess(markdown.index("Read the pairs"), markdown.index("![Table of measured pairs.]"))
        self.assert_ok(self.cli("verify", self.dest))

    def test_authored_reading_and_explicit_measurements(self):
        self.data["paper"]["source"] = "https://example.org/study/summary"
        authored = self.base / "reading.json"
        authored.write_text(json.dumps({"title": "Where the samples differed", "paragraphs": [
            {"text": "Repetition exposed a difference between samples.", "evidence": ["E1"]}]}),
            encoding="utf-8")
        rows = [{"id": "M1", "observable": "Mean difference", "subject": "sample pair",
                 "kind": "measured", "value": 3.0, "unit": "units",
                 "uncertainties": [{"label": "statistical", "minus": 0.2, "plus": 0.4}],
                 "evidence": ["E1", "E2"]}]
        measurements = self.base / "values.json"
        measurements.write_text(json.dumps(rows), encoding="utf-8")
        self.assert_ok(self.build("--reading", authored, "--measurements", measurements))
        reading = (self.dest / "reading.md").read_text(encoding="utf-8")
        self.assertIn("Repetition exposed a difference", reading)
        self.assertIn("analysis/evidence.md#e1", reading)
        index = (self.dest / "index.md").read_text(encoding="utf-8")
        self.assertIn("[Where the samples differed](reading.md)", index)
        self.assertFalse(any(line.startswith("https://") for line in index.splitlines()))
        self.assertIn(self.data["paper"]["source"], index)
        self.assertNotIn("https://example.org/study/v2", index)
        self.assertLess(index.index("](reading.md)"), index.index("analysis/findings.md"))
        with (self.dest / "data/measurements.jsonl").open(encoding="utf-8") as stream:
            self.assertEqual([json.loads(line) for line in stream], rows)
        from paper_package import load_package, load_research
        self.assertEqual(load_package(self.dest / "package.json"), self.data)
        self.assertEqual(load_research(self.dest / "package.json"), (self.data, rows))

    def test_explicit_quantities_need_finite_values_uncertainties_and_evidence(self):
        valid = {"id": "M1", "observable": "time", "subject": "trial", "kind": "measured",
                 "value": 1, "unit": "s", "uncertainties": [], "evidence": ["E1"]}
        changes = [{"id": "M0"}, {"kind": "assumed"}, {"observable": ""}, {"subject": " "}, {"unit": ""},
                   {"value": True}, {"value": float("nan")}, {"value": float("inf")}, {"value": "1.2"},
                   {"uncertainties": [{"label": "", "minus": 0, "plus": 0}]},
                   {"uncertainties": [{"label": "sys", "minus": -0.5, "plus": 0.5}]},
                   {"uncertainties": [{"label": "sys", "minus": 0, "plus": True}]},
                   {"evidence": []}, {"evidence": ["E404"]}, {"evidence": ["E1", "E1"]}]
        path = self.base / "measurements.json"
        cases = [[dict(valid, **change)] for change in changes] + [[valid, valid], None, {}]
        for rows in cases:
            with self.subTest(rows=rows):
                path.write_text(json.dumps(rows), encoding="utf-8")
                result = self.build("--measurements", path)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.dest.exists())

    def test_bound_inputs_match_the_paper_and_edition_even_with_shared_evidence_ids(self):
        scope = {"key": "trial", "version": "v2"}
        reading = {"title": "Sample difference", "paragraphs": [{"text": "The samples differ.", "evidence": ["E1"]}]}
        values = [{"id": "M1", "observable": "difference", "subject": "samples", "kind": "measured",
                   "value": 3, "unit": "units", "uncertainties": [], "evidence": ["E1"]}]
        for role, payload in [("reading", reading), ("measurements", values)]:
            path = self.base / (role + ".json")
            path.write_text(json.dumps({"paper": scope, role: payload}), encoding="utf-8")
            self.dest = self.base / ("matching-" + role)
            self.assert_ok(self.build("--" + role, path))
            if role == "reading":
                self.assertIn("The samples differ.", (self.dest / "reading.md").read_text(encoding="utf-8"))
            else:
                from paper_package import load_research
                self.assertEqual(load_research(self.dest / "package.json")[1], values)
            for other in [{"key": "other-paper", "version": "v2"}, {"key": "trial", "version": "v1"}]:
                with self.subTest(role=role, other=other):
                    self.dest = self.base / ("mismatch-" + role)
                    path.write_text(json.dumps({"paper": other, role: payload}), encoding="utf-8")
                    result = self.build("--" + role, path)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(role, result.stderr)
                    self.assertIn(other["key"], result.stderr)
                    self.assertIn(other["version"], result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertFalse(self.dest.exists())


    def test_verify_checks_json_lines_and_references_even_when_hash_matches(self):
        self.assert_ok(self.build())
        manifest_path = self.dest / "package.json"
        initial = manifest_path.read_bytes()
        claims = (self.dest / "data/claims.jsonl").read_bytes()
        duplicate_id_field = claims.replace(b'{"id"', b'{"id":"N9","id"', 1)
        self.assertNotEqual(claims, duplicate_id_field)
        for role, content in [
                ("claims", duplicate_id_field),
                ("claims", b'null\n' + claims), ("claims", b'[]\n' + claims), ("claims", b'\n' + claims),
                ("evidence", b'{"id":"\xff"}\n'), ("evidence", b""),
                ("relations", json.dumps(dict(self.data["edges"][0], to="N999")).encode()),
                ("measurements", b'{"id":"M1","observable":"a","subject":"b","kind":"extracted",'
                 b'"value":1e999,"unit":"s","uncertainties":[],"evidence":["E1"]}\n'),
                ("measurements", b'{"id":"M1","observable":"a","subject":"b","kind":"extracted",'
                 b'"value":2,"unit":"s","uncertainties":[],"evidence":["E999"]}\n')]:
            with self.subTest(role=role, content=content):
                manifest = json.loads(initial)
                name = manifest["resources"][role]
                resource = self.dest / name
                original = resource.read_bytes()
                resource.write_bytes(content)
                manifest["files"][name] = {"sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                result = self.cli("verify", self.dest)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                resource.write_bytes(original)
        manifest = json.loads(initial)
        manifest["resources"]["claims"] = manifest["resources"]["evidence"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(self.cli("verify", self.dest).returncode, 1)

    def test_non_json_constant_reports_its_input_line(self):
        from paper_package import read_json_lines
        path = self.base / "measurements.jsonl"
        path.write_text('{"value":3}\n{"value":NaN}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"measurements\.jsonl, line 2"):
            read_json_lines(path)

    def test_round_trip_after_removing_inputs_and_moving_archive(self):
        self.assert_ok(self.build())
        original_bytes = self.original.read_bytes()
        self.original.unlink()
        shutil.rmtree(self.record.parent)
        moved = self.base / "work moved"
        self.dest.rename(moved)
        manifest = json.loads((moved / "package.json").read_text(encoding="utf-8"))
        entry = manifest["original"]
        self.assertEqual(entry, {"path": "original/" + self.original.name,
                                 "sha256": hashlib.sha256(original_bytes).hexdigest(),
                                 "size": len(original_bytes), "version": "v2",
                                 "source": "https://example.org/study/v2"})
        self.assertEqual((moved / entry["path"]).read_bytes(), original_bytes)
        self.assertEqual((moved / self.snapshot).read_text(), "The mean difference was 3 units.\n")
        self.assertEqual((moved / self.image).read_bytes(), b"figure crop bytes")
        self.assert_ok(self.cli("verify", moved))
        from paper_package import load_package
        self.assertEqual(load_package(moved / "package.json"), self.data)
        self.assertFalse(list(moved.rglob("paper.json")))
        self.assertFalse(list(moved.rglob("note.md")))

        def read(name):
            return (moved / name).read_text(encoding="utf-8")

        index = read("index.md")
        self.assertIn(quote(entry["path"]), index)
        self.assertIn("Partial text", index)
        self.assertIn(self.data["paper"]["coverage"], index)
        self.assertNotIn("A repeat confirmed it", index)
        for part in ("findings", "evidence", "methods", "figures", "argument"):
            self.assertIn(f"analysis/{part}.md", index)
            self.assertIn("../index.md", read(f"analysis/{part}.md"))
        findings = read("analysis/findings.md")
        evidence = read("analysis/evidence.md")
        self.assertIn("figures.md#n4", findings)
        self.assertIn("evidence.md#e1", findings)
        self.assertIn('id="e1"', evidence)
        self.assertIn("was 3 units.", evidence)
        self.assertIn("../" + quote(entry["path"]), evidence)
        self.assertIn("../" + quote(entry["path"]), read("analysis/figures.md"))
        self.assertIn("../" + quote(self.snapshot), evidence)
        self.assertIn("../" + quote(self.image), read("analysis/figures.md"))
        self.assertIn("Sample and reading.", read("analysis/figures.md"))
        self.assertIn("p. 3.", read("analysis/figures.md"))
        self.assertIn("Two samples.", read("analysis/methods.md"))
        self.assertIn("methods.md#n3", read("analysis/argument.md"))
        self.assertIn("findings.md#n1", read("analysis/argument.md"))

    def test_sparse_record_coverage_and_both_label_modes(self):
        self.data["paper"].update(language="zh-CN", access="metadata", coverage="仅核对题录。")
        self.data["evidence"] = self.data["nodes"] = self.data["edges"] = []
        del self.data["lead"], self.data["inventory"]
        self.assert_ok(self.build())
        index = (self.dest / "index.md").read_text(encoding="utf-8")
        self.assertIn("书目信息", index)
        self.assertIn("原文", index)
        analysis = self.dest / "analysis"
        self.assertEqual({p.name for p in analysis.iterdir()}, {"findings.md", "evidence.md"})
        from paper_package import load_package
        self.assertEqual(load_package(self.dest / "package.json"), self.data)
        import paper_record
        self.data["paper"]["language"] = "test"
        self.dest = self.dest.with_name("translated")
        labels = self.base / "labels.json"
        labels.write_text(json.dumps({k: f"Translated {k}" for k in
                                      [*paper_record.ZH_LABELS, "Original document"]}), encoding="utf-8")
        self.assert_ok(self.build("--labels", labels))
        self.assertIn("Translated Original document", (self.dest / "index.md").read_text(encoding="utf-8"))

    def test_original_language_default_and_explicit_output_language(self):
        del self.data["paper"]["language"]
        self.data["paper"]["coverage"] = "已读正文及图注。"
        self.data["nodes"][0]["text"] = "测量差值。"
        self.assert_ok(self.build())
        index = (self.dest / "index.md").read_text(encoding="utf-8")
        reading = (self.dest / "reading.md").read_text(encoding="utf-8")
        self.assertIn("Read the paper analysis", index)
        self.assertIn("Main findings", index)
        self.assertIn("Original document", reading)
        self.assertNotIn("原文", index + reading)
        self.assert_ok(self.cli("verify", self.dest))

        self.dest = self.dest.with_name("chinese")
        self.data["paper"]["original_language"] = "en"
        self.data["output_language"] = "zh-CN"
        self.assert_ok(self.build())
        index = (self.dest / "index.md").read_text(encoding="utf-8")
        self.assertIn("阅读论文解读", index)
        self.assertIn("主要判断", index)
        self.assert_ok(self.cli("verify", self.dest))

    def test_failed_build_does_not_publish_or_replace_existing_folder(self):
        self.data["evidence"][0]["anchor"]["quote"] = "invented detail"
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("quote", result.stderr)
        self.assertFalse(self.dest.exists())
        self.data["evidence"][0]["anchor"]["quote"] = "was 3 units."
        self.dest.mkdir(parents=True)
        private = self.dest / "index.md"
        private.write_text("my notes")
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(private.read_text(), "my notes")
        self.assertFalse((self.dest / "package.json").exists())

    def test_original_must_contain_a_document(self):
        for name, body in [("missing.pdf", None), ("empty.txt", b"   "), ("landing.txt", b"https://example.org/x"),
                           ("saved.html", b"<html><head><script>" + b"script " * 100 + b"</script></head>"
                            b"<body><a href='/file.pdf'>Download PDF</a></body></html>"),
                           ("bad.pdf", b"%PDF-1.7\njust a marker\n%%EOF"),
                           ("empty-xref.pdf", b"%PDF-1.7\nxref\nstartxref\n9\n%%EOF\n"),
                           ("binary.txt", b"\x00" * 1024)]:
            with self.subTest(name=name):
                self.original = self.base / name
                if body is not None:
                    self.original.write_bytes(body)
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.dest.exists())

    def test_html_article_preserved_in_original_encoding_and_markup(self):
        self.original = self.base / "full.htm"
        html = "<html><body><article><h1>The article</h1><p>" + (
            "We repeated the measurement on two samples and recorded the difference. " * 4
        ) + "</p></article></body></html>"
        self.original.write_bytes(html.encode("utf-8"))
        self.assert_ok(self.build())
        self.assertEqual((self.dest / "original" / self.original.name).read_bytes(), self.original.read_bytes())

    def test_short_originals_and_ordinary_links_remain_usable(self):
        examples = [("short.txt", "结论：差值为零。"),
                    ("article.html", "<p>短文的结论。<a href='https://example.org'>引文</a></p>"
                     "<img src='data:image/png;base64,AAAA'>"),
                    ("article.md", "# 观测\n\n读数相同。[引文](https://example.org)")]
        for name, body in examples:
            with self.subTest(name=name):
                self.original = self.base / name
                self.dest = self.dest.with_name(name.replace(".", "-"))
                self.original.write_text(body, encoding="utf-8")
                self.assert_ok(self.build())

    def test_dependency_on_a_separate_media_file_is_reported_before_publish(self):
        for name, embed in [("a.html", "<img src='assets/plot.png'>"),
                            ("a.htm", "<video poster='plot.jpg'></video>"),
                            ("a.html", "<svg><image href='plot.svg'/></svg>"),
                            ("a.html", "<picture><source srcset='big.png 2x'></picture>"),
                            ("a.html", "<div style='background: url(figure.png)'></div>"),
                            ("a.html", "<link rel='stylesheet' href='resources/paper.css'>"),
                            ("a.md", "![Fig 1](figures/plot.png)"),
                            ("a.md", "![Fig 1][fig]\n\n[fig]: figures/plot.png"),
                            ("a.md", "<img src='https://example.org/fig.png'>")]:
            with self.subTest(embed=embed):
                self.original = self.base / name
                self.original.write_text("The two samples gave the same result. " * 4 + "\n" + embed,
                                         encoding="utf-8")
                result = self.build()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("self-contained", result.stderr)
                self.assertFalse(self.dest.exists())

    def test_pdf_original_preserved_with_catalog_pages_and_cross_reference_table(self):
        self.original = self.base / "One page.pdf"
        pdf = bytearray(b"%PDF-1.4\n")
        content = b"BT /F1 12 Tf 42 90 Td (Measured difference: 3 units.) Tj ET"
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
                   b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
                   b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 180] /Contents 4 0 R "
                   b"/Resources << /Font << /F1 5 0 R >> >> >>",
                   b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        offsets = []
        for i, obj in enumerate(objects, 1):
            offsets.append(len(pdf))
            pdf.extend(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
        xref = len(pdf)
        pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
        for offset in offsets:
            pdf.extend(b"%010d 00000 n \n" % offset)
        pdf.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
        self.original.write_bytes(pdf)
        self.assert_ok(self.build())
        self.assertEqual((self.dest / "original" / self.original.name).read_bytes(), pdf)

    def test_verify_requires_integrity_and_all_referenced_files(self):
        self.assert_ok(self.build())
        path = self.dest / "package.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for name in [self.snapshot, self.image, manifest["original"]["path"], "analysis/evidence.md",
                     "reading.md", *manifest["resources"].values()]:
            with self.subTest(changed=name):
                changed = self.dest / name
                original = changed.read_bytes()
                changed.write_bytes(original + b" ")
                self.assertNotEqual(self.cli("verify", self.dest).returncode, 0)
                changed.write_bytes(original)
        files = manifest["files"]
        for required in ("analysis/findings.md", "reading.md", "data/measurements.jsonl"):
            with self.subTest(unlisted=required):
                entry = files.pop(required)
                path.write_text(json.dumps(manifest))
                self.assertNotEqual(self.cli("verify", self.dest).returncode, 0)
                files[required] = entry
        files["../outside.txt"] = {"sha256": "0" * 64, "size": 0}
        path.write_text(json.dumps(manifest))
        result = self.cli("verify", self.dest)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
