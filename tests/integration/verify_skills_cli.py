"""Install through the public Skills CLI and compare the resulting trees with the ZIP."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SKILL = "analyze-literature"
CLIENTS = ("codex", "claude-code", "cursor", "gemini-cli", "github-copilot", "opencode")


def verify(archive, source):
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not npx:
        raise RuntimeError("The Skills CLI integration check requires Node.js and npx")
    with ZipFile(archive) as bundle:
        expected = {name.removeprefix(SKILL + "/"): bundle.read(name) for name in bundle.namelist()}

    with tempfile.TemporaryDirectory() as temporary:
        base = Path(temporary)
        home, project = base / "profile", base / "Research 项目"
        home.mkdir()
        project.mkdir()
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
               "XDG_CONFIG_HOME": str(home / ".config"), "XDG_STATE_HOME": str(home / ".local/state"),
               "CI": "1", "DISABLE_TELEMETRY": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run(["git", "init", "--quiet"], cwd=project, env=env, check=True)
        subprocess.run([npx, "--yes", "skills@1.9.1", "add", source, "--skill", SKILL,
                        "--agent", *CLIENTS, "--copy", "-y"], cwd=project, env=env, check=True)
        for folder in (".agents/skills", ".claude/skills"):
            installed = project / folder / SKILL
            contents = {p.relative_to(installed).as_posix(): p.read_bytes()
                        for p in installed.rglob("*") if p.is_file()}
            if contents != expected:
                different = sorted(k for k in expected.keys() | contents.keys()
                                   if contents.get(k) != expected.get(k))
                raise ValueError(f"Installation differs from release at {folder}: {different}")
            subprocess.run([sys.executable, "-B", str(installed / "scripts/check_selection.py"),
                            "A=one", "B=two", "--use", "A", "B", "--expect", "2"],
                           cwd=project, env=env, check=True)
            print(f"{folder}: verified {len(contents)} files and invoked the installed helper")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source", default=str(ROOT), help="local repository or GitHub owner/repo")
    args = parser.parse_args()
    verify(args.archive, args.source)
