"""A crop remains traceable to the same physical page and PDF bytes."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import pymupdf
except ImportError:
    pymupdf = None


SCRIPT = Path(__file__).resolve().parents[2] / "skills/analyze-literature/scripts/crop_figure.py"


@unittest.skipIf(pymupdf is None, "PyMuPDF unavailable")
class CropFigureTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *(str(a) for a in args)],
                              capture_output=True, text=True)

    def test_manifest_and_verification_bind_original_pdf_page_and_png(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "original.pdf"
            png = root / "figure.png"
            doc = pymupdf.open()
            doc.new_page().insert_text((72, 72), "different first page")
            doc.new_page().insert_text((72, 72), "Figure 2 original evidence")
            doc.save(pdf)
            doc.close()

            cropped = self.run_cli(pdf, 2, 0.1, 0.1, 0.9, 0.5, png, "--dpi", 144)
            self.assertEqual(cropped.returncode, 0, cropped.stderr)
            manifest = json.loads((root / "figure.png.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_pdf"], "original.pdf")
            self.assertEqual(manifest["source_sha256"], hashlib.sha256(pdf.read_bytes()).hexdigest())
            self.assertEqual(manifest["physical_page"], 2)
            self.assertEqual(manifest["bounds"], [0.1, 0.1, 0.9, 0.5])
            self.assertEqual(manifest["dpi"], 144)
            self.assertEqual(manifest["image_sha256"], hashlib.sha256(png.read_bytes()).hexdigest())
            self.assertEqual(self.run_cli("verify", png).returncode, 0)

            png.write_bytes(b"changed image")
            self.assertNotEqual(self.run_cli("verify", png).returncode, 0)
            png.unlink()
            pdf.write_bytes(b"changed pdf")
            self.assertNotEqual(self.run_cli("verify", png).returncode, 0)

    def test_verification_can_use_a_moved_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "original.pdf"
            png = root / "figure.png"
            doc = pymupdf.open()
            doc.new_page()
            doc.save(pdf)
            doc.close()
            self.assertEqual(self.run_cli(pdf, 1, 0, 0, 1, 1, png).returncode, 0)
            moved = root / "moved.pdf"
            pdf.rename(moved)
            self.assertEqual(self.run_cli("verify", png, "--pdf", moved).returncode, 0)


if __name__ == "__main__":
    unittest.main()
