# Analyze Literature

An agent skill for reading research papers and building reviews grounded in evidence. It traces claims, numbers, figures, and comparisons to the version of a paper actually read. For archival work, it can save a paper package with the original document and a readable `reading.md`. Collections add comparisons across papers and a queryable SQLite database.

The skill instructions are in Chinese. Chat replies follow your language. Saved analyses use each paper's main language by default. For a multilingual collection, the overview defaults to English. You can request another language.

## Install

Download the installable ZIP from the [latest release](https://github.com/byhgggg/analyze-literature/releases/latest) and extract it into your skill root. The ZIP includes the full MIT license. To verify the download first, place the companion `SHA256SUMS` in the same folder. The examples below use v0.1.1; substitute the filename for your release. For a project installation, use the project's `.agents/skills/` directory. [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

On Linux, run these commands in the folder containing the ZIP and checksum. On macOS, substitute `shasum -a 256` for `sha256sum`.

```bash
mkdir -p ~/.agents/skills
sha256sum -c SHA256SUMS && unzip analyze-literature-v0.1.1.zip -d ~/.agents/skills
```

In PowerShell, run the following in the same folder.

```powershell
$archive = 'analyze-literature-v0.1.1.zip'
$expected = (Get-Content -LiteralPath SHA256SUMS).Split(' ')[0]
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) {
    throw 'Checksum mismatch'
}
Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $HOME '.agents/skills')
```

For a manual source installation, copy `skills/analyze-literature/` into the skill root and place the repository's `LICENSE` beside its `SKILL.md`.

## First use

To create a paper package, attach a PDF and ask your agent.

> Use $analyze-literature to make a saved single-paper package from the attached PDF. In `reading.md`, explain its main result, supporting method, and most important limitation. Check the key numbers against this version of the paper and link them to the relevant pages, figures, or tables.

For a comparison, attach the papers and specify a research question.

> Use $analyze-literature to save a collection of these papers about [research question]. Compare their results, separate measurements from results derived using models, check whether they reuse data, and explain what remains uncertain.

You can supply a PDF, DOI, arXiv version, text, or a fixed list of papers. State any language or output directory requirements in the prompt. The skill limits claims to the available evidence and records gaps when the full text cannot be obtained.

## What it produces

For a saved single paper package, `reading.md` is the starting point. The package can also contain `index.md`, `original/` for the source document, `analysis/` for findings and evidence, `data/` for structured claims and measurements, and verified figure crops. A collection has its own `reading.md`, `comparisons.md`, `collection.json`, `research/measurements.sqlite`, and complete member packages under `papers/`. The output varies with the available source material and the task.

The main workflow is in [`SKILL.md`](skills/analyze-literature/SKILL.md). See the [single paper guide](skills/analyze-literature/references/records.md), [collection guide](skills/analyze-literature/references/collection.md), and [research data guide](skills/analyze-literature/references/research-data.md) for working formats and commands.

## Python tools

The record, package, collection, selection, and SQLite scripts use Python 3 and its standard library. PDF text extraction needs either `PyMuPDF` or `pypdf` (PyMuPDF is tried first). Rendering and verifying PDF page crops requires `PyMuPDF`:

```bash
python -m pip install PyMuPDF
```

The [single paper guide](skills/analyze-literature/references/records.md) shows `paper_package.py author` and `verify`; the [collection guide](skills/analyze-literature/references/collection.md) shows `collection_record.py --publish` and `--verify-publication`. For quantitative PDFs, follow the guides to provide measurement records and checks against physical pages. Other source formats have different evidence requirements.

## Develop and package

The public checkout contains `skills/analyze-literature/`, `tests/unit/`, `VERSION`, and `scripts/build_release.py`. From the repository root:

```bash
python -m unittest discover -s tests/unit
python scripts/build_release.py
```

The build command writes the installable ZIP, `SHA256SUMS` and `LICENSE` to `dist/` by default. Use `python scripts/build_release.py --output-dir DIR` to choose another destination. [Changelog](CHANGELOG.md)

## Publish a release

Tag the commit you want to ship and push that tag. Use the next available stable version in the form `vMAJOR.MINOR.PATCH`. For example, to publish version 0.1.2:

```bash
git tag v0.1.2
git push origin v0.1.2
```

The tag supplies the release version. `VERSION` supplies the default for local and branch builds. Actions runs the Windows and Ubuntu tests, checks every ZIP member against the tagged sources (including the complete MIT notice), and verifies the checksum. It publishes the verified ZIP, `SHA256SUMS` and `LICENSE`, then downloads all three and compares their bytes. If that tag already has a published release, Actions compares the existing files. A mismatch or an existing draft stops the job for review.

To rehearse, open **Actions → CI → Run workflow**, choose the default branch, and enter an existing release tag such as `v0.1.1`. This read-only run tests and builds the tagged source and compares the result with its public downloads.

## License

The MIT License covers the project's original skill instructions, code, documentation, artwork and tests, including the materials published in v0.1.0. When redistributing the skill or a substantial portion of it, include the accompanying copyright and permission notice. The v0.1.1 ZIP carries this notice inside the skill directory. For v0.1.0, keep its separate `LICENSE` attachment with the ZIP. [MIT License](LICENSE)

Papers and third-party figures retain their original terms. Separately installed dependencies have their own licenses. PyMuPDF is available under the AGPL or a commercial license. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
