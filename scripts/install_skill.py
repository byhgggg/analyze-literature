"""Install the skill from a source checkout into a local agent's skills directory."""
import argparse
from pathlib import Path
import sys

from build_release import ROOT, RUNTIME_FILES, SKILL

SOURCE = ROOT / "skills" / SKILL
sys.path.insert(0, str(SOURCE / "scripts"))
from publication_stage import staging_directory


# Each pair contains the project directory and the personal directory.
LOCATIONS = {
    "claude-code": (".claude/skills", ".claude/skills"),
    "codex": (".agents/skills", ".agents/skills"),
    "copilot-cli": (".github/skills", ".copilot/skills"),
    "cursor": (".agents/skills", ".agents/skills"),
    "gemini-cli": (".agents/skills", ".agents/skills"),
    "opencode": (".agents/skills", ".agents/skills"),
    "vscode-copilot": (".github/skills", ".copilot/skills"),
}


def check_existing(target, files):
    if target.is_symlink() or not target.is_dir() or target.resolve() != target:
        raise ValueError(f"Installation conflict at {target}: expected an ordinary directory")
    directories = {parent for member in files for parent in member.parents}
    for directory in sorted(directories):
        folder = target / directory
        if not folder.is_dir() or folder.resolve() != folder:
            raise ValueError(f"Missing or conflicting directory: {folder}")
        for item in folder.iterdir():
            relative = item.relative_to(target)
            if relative in files or relative in directories:
                continue
            if item.name == "__pycache__" and item.is_dir() and not item.is_symlink():
                continue
            raise ValueError(f"Unexpected file or directory in existing installation: {item}")
    for member, contents in files.items():
        path = target / member
        if not path.is_file() or path.resolve() != path or path.read_bytes() != contents:
            raise ValueError(f"Missing or differing installed file: {path}")


def install(parent):
    parent = parent.expanduser().resolve()
    target = parent / SKILL
    files = {}
    for name in RUNTIME_FILES:
        path = SOURCE / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Missing or invalid skill source file: {path}")
        files[Path(name)] = path.read_bytes()

    if target.exists() or target.is_symlink():
        check_existing(target, files)
        return f"Already installed: {target}"

    parent.mkdir(parents=True, exist_ok=True)
    with staging_directory(parent, ".skill-install-") as stage:
        prepared = stage / SKILL
        for member, contents in files.items():
            file = prepared / member
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(contents)
        try:
            prepared.rename(target)
        except OSError:
            if not target.exists() and not target.is_symlink():
                raise
            # A concurrent installer may already have published this copy.
            check_existing(target, files)
            return f"Already installed: {target}"
    return f"Installed: {target}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=sorted(LOCATIONS))
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--project", type=Path, metavar="DIR", help="project root (default: current directory)")
    scope.add_argument("--user", action="store_true", help="install in the current user's skills directory")
    args = parser.parse_args()
    project_location, user_location = LOCATIONS[args.host]
    parent = Path.home() / user_location if args.user else (args.project or Path.cwd()) / project_location
    try:
        print(install(parent))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Install failed: {error}\n")


if __name__ == "__main__":
    main()
