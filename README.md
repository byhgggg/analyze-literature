# Analyze Literature

An agent skill for reading research papers and building reviews grounded in evidence. It traces claims, numbers, figures, and comparisons to the version of a paper actually read. For archival work, it can save a paper package with the original document and a readable `reading.md`. Collections add comparisons across papers and a queryable SQLite database.

The skill instructions are in Chinese. Chat replies follow your language. Saved analyses use each paper's main language by default. For a multilingual collection, the overview defaults to English. You can request another language.

## Install

The same Agent Skill works in Codex, Claude Code, Gemini CLI, OpenCode, GitHub Copilot CLI, VS Code Copilot and Cursor. Choose a project install to share it with one repository, or a personal install to make it available across projects.

### Install from GitHub

From your research project, run the following for Claude Code. Replace `claude-code` with `codex`, `gemini-cli`, `opencode`, `github-copilot` (Copilot CLI), or `cursor` as needed. You can name several agents after `--agent`. This command installs the current repository skill, uses Node.js 22.20+ and copies the full folder, including its license. [Skills CLI](https://github.com/vercel-labs/skills)

```sh
npx --yes skills@1.9.1 add byhgggg/analyze-literature --skill analyze-literature --agent claude-code --copy -y
```

### Install from a checkout or ZIP

For an offline installation from a source checkout, run the Python installer in the checkout. For example, to install for VS Code Copilot in a research project:

```sh
python scripts/install_skill.py vscode-copilot --project "/path/to/research-project"
```

Use `--user` in place of `--project DIR` for your personal profile. A repeated installation verifies the files. If a previous copy has edits or a different version, the installer reports the conflicting path. Move the previous skill folder aside before installing the new one.

For a [release ZIP](https://github.com/byhgggg/analyze-literature/releases/latest), extract it into the appropriate **skills directory** below. Project paths are relative to the research repository. For example, a Claude Code project should end up with `.claude/skills/analyze-literature/SKILL.md`. The companion `SHA256SUMS` contains the ZIP's SHA-256 checksum.

| Host | Python installer argument | Project skills directory | Personal skills directory | Find it in the host |
|---|---|---|---|---|
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `codex` | `.agents/skills/` | `~/.agents/skills/` | `/skills` or mention `$analyze-literature` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `claude-code` | `.claude/skills/` | `~/.claude/skills/` | `/analyze-literature` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `gemini-cli` | `.agents/skills/` | `~/.agents/skills/` | Run `gemini skills list` in a trusted project |
| [OpenCode](https://opencode.ai/docs/skills/) | `opencode` | `.agents/skills/` | `~/.agents/skills/` | `opencode debug skill` |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `copilot-cli` | `.github/skills/` | `~/.copilot/skills/` | `copilot skill list` |
| [VS Code Copilot](https://code.visualstudio.com/docs/agent-customization/agent-skills) | `vscode-copilot` | `.github/skills/` | `~/.copilot/skills/` | Type `/analyze-literature` in agent chat |
| [Cursor](https://cursor.com/docs/skills) | `cursor` | `.agents/skills/` | `~/.agents/skills/` | Find `analyze-literature` in the chat slash menu |

These directories are the destinations used by the Python installer. Hosts with a shared directory can use the same copy. The Skills CLI also uses the shared `.agents/skills/` directory for Copilot CLI project installs. For VS Code Copilot, use the Python installer or ZIP path in the table.

## First use

To create a paper package, attach a PDF and ask your agent.

> Use the analyze-literature skill to make a saved single-paper package from the attached PDF. In `reading.md`, explain its main result, supporting method, and most important limitation. Check the key numbers against this version of the paper and link them to the relevant pages, figures, or tables.

For a comparison, attach the papers and specify a research question.

> Use the analyze-literature skill to save a collection of these papers about [research question]. Compare their results, separate measurements from results derived using models, check whether they reuse data, and explain what remains uncertain.

You can supply a PDF, DOI, arXiv version, text, or a fixed list of papers. State any language or output directory requirements in the prompt. The skill limits claims to the available evidence and records gaps when the full text cannot be obtained.

## What it produces

For a saved single paper package, `reading.md` is the starting point. An inspected crop of a source table or figure can appear beside the paragraph that explains it. The package can also contain `index.md`, `original/` for the source document, `analysis/` for findings and evidence, and `data/` for structured claims and measurements. A collection has its own `reading.md`, `comparisons.md`, `collection.json`, `research/measurements.sqlite`, and complete member packages under `papers/`. The output varies with the available source material and the task.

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

The MIT License covers the project's original skill instructions, code, documentation, artwork and tests, including the materials published in v0.1.0. When redistributing the skill or a substantial portion of it, include the accompanying copyright and permission notice. Starting with v0.1.1, the ZIP carries this notice inside the skill directory. For v0.1.0, keep its separate `LICENSE` attachment with the ZIP. [MIT License](LICENSE)

Papers and third-party figures retain their original terms. Separately installed dependencies have their own licenses. PyMuPDF is available under the AGPL or a commercial license. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
