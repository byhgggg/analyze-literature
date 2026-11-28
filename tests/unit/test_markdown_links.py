"""Regression checks for image URLs and active evidence anchors in paper notes."""
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts"))
import collection_record
import paper_record


class MarkdownLinksTests(unittest.TestCase):
    def test_image_url_resolves_to_exact_file_for_windows_or_posix_asset_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = "figures/试样 #2%20 (A).png"
            asset = root / relative
            asset.parent.mkdir()
            asset.touch()
            node = {"id": "N1", "kind": "figure", "text": "Plot", "status": "reported",
                    "evidence": ["E1"], "view": "inspected"}
            record = {"schema": 1, "paper": {"key": "k", "title": "Example", "citation": "Test",
                      "source": "Test", "version": "v1", "access": "full", "coverage": "Figure"},
                      "evidence": [{"id": "E1", "kind": "visual", "at": "Figure 1", "note": "Plot"}],
                      "nodes": [node], "edges": []}
            for spelling in (relative, relative.replace("/", "\\")):
                with self.subTest(spelling=spelling):
                    node["asset"] = spelling
                    paper_record.validate(record, root)
                    line = next(s for s in paper_record.md(record).splitlines() if s.startswith("![N1]"))
                    url = urlsplit(line.split("](<", 1)[1][:-2])
                    self.assertFalse(url.fragment or url.query, line)
                    self.assertEqual(unquote(url.path), relative)
                    self.assertTrue((root / unquote(url.path)).is_file())

    def test_code_examples_cannot_supply_a_missing_evidence_anchor(self):
        anchor = '<a id="e1"></a>'
        examples = [
            f"```html\n{anchor}\n```\n",
            f"~~~~text\n{anchor}\n~~~\n",
            f"> ~~~html\n> {anchor}\n> ~~~\n",
            f"- ~~~html\n  {anchor}\n  ~~~\n",
            f"Use `{anchor}` for evidence.\n",
            f"Sample: ``one ` marker\n{anchor}``\n",
            f"Illustration\n\n    {anchor}\n",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            note = root / "note.md"
            sources = {"a": collection_record.Source(root / "paper.json", {}, {"E1": {}})}
            comparisons = [{"sides": [{"paper": "a", "evidence": ["E1"]}]}]
            for sample in examples:
                with self.subTest(sample=sample):
                    note.write_text(sample, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "missing evidence anchors.*E1"):
                        collection_record.note_links(sources, root, comparisons)
            note.write_text(examples[0] + f"\n- {anchor}**E1** Original observation.\n",
                            encoding="utf-8")
            self.assertEqual(collection_record.note_links(sources, root, comparisons), {"a": "note.md"})
            note.write_text(f"> ~~~html\n> Sample code without a closing fence\n\n{anchor}Real evidence.\n",
                            encoding="utf-8")
            self.assertEqual(collection_record.note_links(sources, root, comparisons), {"a": "note.md"})


if __name__ == "__main__":
    unittest.main()
