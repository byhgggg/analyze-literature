"""Exercise host-specific destinations and offline installation through the public CLI."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import install_skill


class InstallSkillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name) / "sample project"
        self.project.mkdir()
        self.home = Path(temporary.name) / "sample profile"
        self.home.mkdir()

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/install_skill.py"), *map(str, args)],
            cwd=self.project, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1", "HOME": str(self.home), "USERPROFILE": str(self.home)},
        )

    def test_project_and_personal_locations_from_outside_the_checkout(self):
        for host, project, personal in (
            ("claude-code", ".claude", ".claude"), ("codex", ".agents", ".agents"),
            ("copilot-cli", ".github", ".copilot"), ("cursor", ".agents", ".agents"),
            ("gemini-cli", ".agents", ".agents"), ("opencode", ".agents", ".agents"),
            ("vscode-copilot", ".github", ".copilot"),
        ):
            for root, directory, args in ((self.project, project, ()), (self.home, personal, ("--user",))):
                with self.subTest(host=host, scope=directory, root=root):
                    run = self.cli(host, *args)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    installed = root / directory / "skills/analyze-literature"
                    self.assertEqual((installed / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
                    members = {p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file()}
                    self.assertEqual(members, set(install_skill.RUNTIME_FILES))
                    for member in members:
                        self.assertEqual((installed / member).read_bytes(), (install_skill.SOURCE / member).read_bytes())

    def test_reinstall_preserves_edits_and_extra_files(self):
        other = self.project / "another workspace"
        command = ("codex", "--project", other)
        self.assertEqual(self.cli(*command).returncode, 0)
        dest = other / ".agents/skills/analyze-literature"
        cache = dest / "scripts/__pycache__"
        cache.mkdir()
        (cache / "local.pyc").write_bytes(b"runtime cache")
        unchanged = self.cli(*command)
        self.assertEqual(unchanged.returncode, 0, unchanged.stderr)
        self.assertIn("Already installed", unchanged.stdout)
        extra = dest / "reader-notes.txt"
        extra.write_bytes(b"reader's notes")
        conflict = self.cli(*command)
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn(extra.name, conflict.stderr)
        self.assertEqual(extra.read_bytes(), b"reader's notes")
        extra.unlink()
        edited = dest / "SKILL.md"
        edited.write_bytes(b"local instructions")
        conflict = self.cli(*command)
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn(edited.name, conflict.stderr)
        self.assertEqual(edited.read_bytes(), b"local instructions")

    def test_staging_failure_exposes_no_partial_installation(self):
        parent = self.project / ".agents/skills"
        write_bytes = Path.write_bytes

        def fail_during_copy(file, data):
            if file.name == "paper_package.py":
                raise OSError("interrupted")
            return write_bytes(file, data)

        with patch.object(Path, "write_bytes", fail_during_copy), self.assertRaisesRegex(OSError, "interrupted"):
            install_skill.install(parent)
        self.assertEqual(list(parent.iterdir()), [])
        self.assertEqual(self.cli("codex").returncode, 0)


if __name__ == "__main__":
    unittest.main()
