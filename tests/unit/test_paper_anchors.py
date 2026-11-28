"""CLI checks for evidence transcriptions and portable UTF-8 paper notes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts" / "paper_record.py"


class PaperArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "sources" / "摘要 A.txt"
        self.source.parent.mkdir()
        self.source.write_text("Old result: 0.014.\nObserved error\nwas 0.013 (systematic).\n", encoding="utf-8")
        self.item = {"id": "E1", "kind": "abstract", "at": "v1 摘要末句",
                     "note": "系统误差为 0.013。",
                     "anchor": {"file": "sources/摘要 A.txt", "lines": [2, 3],
                                "quote": "Observed error was 0.013 (systematic)."}}
        self.paper = {"schema": 1, "paper": {"key": "mock", "title": "文献记录",
                      "citation": "自拟测试", "source": "本地摘录", "version": "v1",
                      "access": "abstract", "coverage": "摘要", "language": "zh-CN"},
                      "evidence": [self.item], "nodes": [], "edges": []}

    def cli(self, *args):
        record = self.folder / "paper.json"
        record.write_text(json.dumps(self.paper, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(record), *args], cwd=self.folder,
                              capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_legacy_and_new_record_render_with_working_source_link(self):
        self.assertEqual(self.cli().returncode, 0)
        result = self.cli("--markdown", str(self.folder / "note.md"))
        self.assertEqual(result.returncode, 0, result.stderr)
        note = (self.folder / "note.md").read_text(encoding="utf-8")
        self.assertIn("系统误差为 0.013", note)
        self.assertIn("2–3", note)
        self.assertIn("sources/", note)
        del self.item["anchor"]
        self.assertIn("读本", self.cli("--markdown").stdout)

    def test_quote_from_wrong_location_rejected_even_if_present_elsewhere(self):
        self.item["anchor"]["quote"] = "Old result: 0.014."
        result = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("E1", result.stderr)
        self.assertIn("quote", result.stderr)

    def test_do_not_normalize_scientific_symbols_or_digits(self):
        self.item["anchor"]["quote"] = "was 0.014 (systematic)."
        self.assertNotEqual(self.cli().returncode, 0)

    def test_invalid_line_ranges_and_missing_snapshot(self):
        for lines in ([0, 1], [3, 2], [2, 15], [True, 3], "2:3"):
            with self.subTest(lines=lines):
                self.item["anchor"]["lines"] = lines
                self.assertNotEqual(self.cli().returncode, 0)
        self.item["anchor"]["lines"] = [2, 3]
        self.source.unlink()
        self.assertNotEqual(self.cli().returncode, 0)

    def test_source_path_must_stay_in_sources(self):
        for name in ("../paper.json", "sources/../paper.json", "C:/outside.txt", "sources\\outside.txt"):
            with self.subTest(name=name):
                self.item["anchor"]["file"] = name
                self.assertNotEqual(self.cli().returncode, 0)

    def test_existing_or_misplaced_note_is_preserved(self):
        del self.item["anchor"]
        note = self.folder / "note.md"
        note.write_text("我的批注", encoding="utf-8")
        self.assertNotEqual(self.cli("--markdown", str(note)).returncode, 0)
        self.assertEqual(note.read_text(encoding="utf-8"), "我的批注")
        misplaced = self.source.parent / "note.md"
        self.assertNotEqual(self.cli("--markdown", str(misplaced)).returncode, 0)
        self.assertFalse(misplaced.exists())


if __name__ == "__main__":
    unittest.main()
