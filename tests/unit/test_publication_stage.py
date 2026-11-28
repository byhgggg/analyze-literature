"""Check the publishing stage's cleanup and Windows ACL inheritance."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from publication_stage import staging_directory


class PublicationStageTest(unittest.TestCase):
    def test_failed_stage_is_removed_and_existing_destination_is_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            destination = parent / "published"
            destination.write_text("existing", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with staging_directory(parent, ".test-") as stage:
                    self.assertEqual(stage.parent, parent.resolve())
                    (stage / "draft").write_text("partial", encoding="utf-8")
                    raise RuntimeError("interrupted")
            self.assertEqual(destination.read_text(encoding="utf-8"), "existing")
            self.assertEqual(sorted(path.name for path in parent.iterdir()), ["published"])

    @unittest.skipUnless(os.name == "nt", "Windows DACL test")
    def test_windows_stage_and_published_file_inherit_parent_acl(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            with staging_directory(parent, ".test-") as stage:
                staged = stage / "index.sqlite"
                staged.write_bytes(b"example")
                destination = parent / "published.sqlite"
                staged.rename(destination)
                for path in (stage, destination):
                    result = subprocess.run(["icacls", str(path)], capture_output=True, text=True, check=True)
                    self.assertIn("(I)", result.stdout)
            self.assertEqual(destination.read_bytes(), b"example")


if __name__ == "__main__":
    unittest.main()
