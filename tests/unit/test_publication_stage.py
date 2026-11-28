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
            # Add a recognizable read-only rule to this disposable fixture.
            # Windows spells the well-known Local Service SID as LS in SDDL.
            marker_sid = "S-1-5-19"
            subprocess.run(["icacls", str(parent), "/grant", f"*{marker_sid}:(OI)(CI)(R)"],
                           capture_output=True, check=True)
            with staging_directory(parent, ".test-") as stage:
                staged = stage / "index.sqlite"
                staged.write_bytes(b"example")
                destination = parent / "published.sqlite"
                staged.rename(destination)
                for path in (stage, destination):
                    saved = parent / "permissions.txt"
                    subprocess.run(["icacls", str(path), "/save", str(saved)],
                                   capture_output=True, check=True)
                    descriptor = saved.read_text(encoding="utf-16-le").splitlines()[1]
                    self.assertRegex(descriptor, r"\(A;[^;]*;FR;;;(?:LS|S-1-5-19)\)")
            self.assertEqual(destination.read_bytes(), b"example")


if __name__ == "__main__":
    unittest.main()
