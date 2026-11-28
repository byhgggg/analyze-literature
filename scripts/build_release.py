"""Build the installable skill and its SHA-256 checksum from a public checkout."""
import argparse
import hashlib
import re
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
SKILL = "analyze-literature"
# Explicit members keep private inputs, caches and newly added files out of releases.
RUNTIME_FILES = (
    "LICENSE",
    "agents/openai.yaml",
    "assets/icon.svg",
    "references/collection.md",
    "references/comparison.md",
    "references/figures.md",
    "references/records.md",
    "references/research-data.md",
    "references/search.md",
    "references/selection.md",
    "scripts/check_selection.py",
    "scripts/collection_record.py",
    "scripts/crop_figure.py",
    "scripts/measurement_db.py",
    "scripts/paper_package.py",
    "scripts/paper_record.py",
    "scripts/pdf_evidence.py",
    "scripts/publication_stage.py",
    "scripts/reading_text.py",
    "scripts/review_measurements.py",
    "SKILL.md",
)


def build(output):
    sys.path.insert(0, str(ROOT / "skills" / SKILL / "scripts"))
    from publication_stage import staging_directory

    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", version):
        raise ValueError("VERSION must contain a three-part release number")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{SKILL}-v{version}.zip"
    source = (ROOT / "skills" / SKILL).resolve(strict=True)
    license_text = (ROOT / "LICENSE").read_bytes()
    if (source / "LICENSE").read_bytes() != license_text:
        raise ValueError("The skill LICENSE must match the repository LICENSE")
    with staging_directory(output, ".release-") as temp:
        stage = temp / target.name
        with ZipFile(stage, "x") as archive:
            for name in RUNTIME_FILES:
                path = source / name
                if path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError(f"Expected a regular skill file: {name}")
                contents = path.read_bytes()
                member = ZipInfo(f"{SKILL}/{name}", (1980, 1, 1, 0, 0, 0))
                member.create_system = 3
                member.external_attr = 0o100644 << 16
                # Stored bytes reproduce even when Python builds use different deflaters.
                archive.writestr(member, contents, compress_type=ZIP_STORED)
        digest = hashlib.sha256(stage.read_bytes()).hexdigest()
        checksum = f"{digest}  {target.name}\n"
        sums = temp / "SHA256SUMS"
        sums.write_text(checksum, encoding="ascii", newline="\n")
        notice = temp / "LICENSE"
        notice.write_bytes(license_text)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Different archive already exists for v{version}: {target}")
        else:
            stage.replace(target)
        sums.replace(output / sums.name)
        notice.replace(output / notice.name)
    return checksum.rstrip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    print(build(parser.parse_args().output_dir))
