"""Validate a literature collection, render a synthesis or publish its reading and research files."""
import argparse
import hashlib
import json
import os
import re
import sys
from contextlib import ExitStack
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from urllib.parse import quote

import paper_package
import paper_record
from reading_text import collection_language, collection_reading
from paper_record import choice, fields, nonempty, require


COMPARABILITY = {"direct": ("Directly comparable", "可直接比较"),
                 "conditional": ("Conditionally comparable", "有条件可比"),
                 "not-comparable": ("Not comparable", "不可比"), "unknown": ("Unknown", "可比性待核")}
INDEPENDENCE = {"independent": ("Independent", "独立"), "shared": ("Shared", "共用"),
                "overlapping": ("Overlapping", "部分重叠"), "unknown": ("Unknown", "独立性待核")}


@dataclass
class Source:
    record: Path
    paper: dict
    evidence: dict
    manifest: dict = None

    @property
    def entry(self):
        return self.record.with_name("index.md" if self.record.name == "package.json" else "note.md")

    @property
    def evidence_page(self):
        if self.record.name == "package.json":
            return self.record.parent / "analysis" / "evidence.md"
        return self.entry

    @property
    def reading(self):
        if self.manifest and "reading.md" in self.manifest["files"]:
            return self.record.with_name("reading.md")
        return self.entry


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=paper_record.distinct_pairs)


def read_sources(rows, folder, packages_only=False):
    require(isinstance(rows, list) and rows, "Provide at least one paper record")
    sources = {}
    versions = set()
    paths = set()
    for row in rows:
        fields(row, "id record")
        ident, name = row["id"], row["record"]
        require(nonempty(ident) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", ident),
                f"Invalid paper reference ID: {ident!r}")
        require(ident not in sources, f"Duplicate paper reference ID: {ident}")
        require(nonempty(name), f"{ident}: missing record path")
        portable = PureWindowsPath(name)
        require(not portable.anchor and ":" not in name and portable.name in ("paper.json", "package.json"),
                f"{ident}: expected a relative path to paper.json or package.json: {name!r}")
        packaged = portable.name == "package.json"
        require(packaged or not packages_only, f"{ident}: use a local package.json for the collection package")
        try:
            if packaged:
                path = paper_package.member(folder, portable.as_posix())
            else:
                path = folder.joinpath(*portable.parts).resolve()
            require(path not in paths, f"Duplicate paper record path: {name}")
            if packaged:
                record = paper_package.load_package(path)
                manifest = read_json(path)
            else:
                record = read_json(path)
                paper_record.validate(record, path.parent)
                manifest = None
        except (OSError, ValueError) as error:
            raise ValueError(f"{ident} ({name}): {error}") from error
        paper = record["paper"]
        version = (paper["key"].strip(), paper["version"].strip())
        require(version not in versions, f"{ident}: duplicate research key and version: {version!r}")
        versions.add(version)
        paths.add(path)
        sources[ident] = Source(path, paper, {e["id"]: e for e in record["evidence"]}, manifest)
    return sources


def validate_comparison(row, sources):
    fields(row, "claim comparability basis independence provenance sides")
    for key in ("claim", "basis", "provenance"):
        require(nonempty(row[key]), f"Missing {key}")
    choice(row["comparability"], COMPARABILITY, "comparability")
    choice(row["independence"], INDEPENDENCE, "independence")
    sides = row["sides"]
    require(isinstance(sides, list) and len(sides) == 2, "A comparison needs two paper versions")
    seen = set()
    for side in sides:
        fields(side, "paper observation evidence")
        ident = side["paper"]
        require(nonempty(ident) and ident in sources, f"Unknown paper reference: {ident!r}")
        require(ident not in seen, "A comparison needs two distinct paper references")
        seen.add(ident)
        require(nonempty(side["observation"]), f"{ident}: missing observation")
        ids = side["evidence"]
        require(isinstance(ids, list) and ids, f"{ident}: missing supporting evidence")
        for eid in ids:
            require(nonempty(eid) and eid in sources[ident].evidence, f"{ident}: unknown evidence {eid!r}")
        require(len(ids) == len(set(ids)), f"{ident}: repeated evidence link")


def validate(data, folder, packages_only=False):
    fields(data, "schema question papers comparisons", ("language", "output_language"))
    require(type(data["schema"]) is int and data["schema"] == 1, "Unsupported collection schema")
    require(nonempty(data["question"]), "Provide a question")
    for key in ("language", "output_language"):
        if key in data:
            require(nonempty(data[key]), f"Provide a nonempty {key}")
    sources = read_sources(data["papers"], folder, packages_only)
    require(isinstance(data["comparisons"], list), "Expected a list of comparisons")
    for index, comparison in enumerate(data["comparisons"], 1):
        try:
            validate_comparison(comparison, sources)
        except ValueError as error:
            raise ValueError(f"Comparison {index}: {error}") from error
    return sources


class Anchors(HTMLParser):
    """Explicit HTML anchors as produced by paper_record.md."""

    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.ids.update(value for key, value in attrs if key == "id")

    def read_markdown(self, content):
        # Literal examples in a hand-edited note do not create link targets.
        visible = []
        fence = ""
        quote_depth = list_indent = 0
        for line in content.expandtabs(4).splitlines():
            container = re.match(r"^((?: {0,3}> ?)*)( {0,3}(?:[-+*]|[0-9]{1,9}[.)]) +)?", line)
            depth = container[1].count(">")
            body = line[len(container[1]):]
            if fence and (depth != quote_depth or (body.strip() and not body.startswith(" " * list_indent))):
                fence = ""
            indent = list_indent if fence else len(container[2] or "")
            body = body[indent:]
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", body)
            if fence:
                if marker and marker[1].startswith(fence) and not marker[2].strip():
                    fence = ""
                continue
            if marker and (marker[1].startswith("~") or "`" not in marker[2]):
                fence = marker[1]
                quote_depth, list_indent = depth, indent
                visible.append("")
            elif not body.startswith("    "):
                visible.append(line)
        for paragraph in re.split(r"\n[ \t]*\n", "\n".join(visible)):
            # Code spans can cross lines and use multiple backticks as a delimiter.
            self.feed(re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", " ", paragraph, flags=re.S))
            self.feed("\n\n")
        self.close()


def relative_link(path, folder):
    return quote(Path(os.path.relpath(path, folder)).as_posix(), safe="/")


def note_links(sources, folder, comparisons, packages_only=False, all_evidence=False):
    links = {}
    required = {ident: set(source.evidence) if all_evidence else set() for ident, source in sources.items()}
    for row in comparisons:
        for side in row["sides"]:
            required[side["paper"]].update(side["evidence"])
    for ident, source in sources.items():
        if packages_only and source.record.name != "package.json":
            continue
        note = source.evidence_page
        if source.record.name == "package.json":
            for page in (source.entry, note):
                require(page.is_file() and page.resolve().is_relative_to(source.record.parent),
                        f"{ident}: missing or external paper page {page}")
        anchors = Anchors()
        try:
            anchors.read_markdown(note.read_text(encoding="utf-8-sig"))
            links[ident] = relative_link(note, folder)
        except (ValueError, OSError) as error:
            raise ValueError(f"{ident}: cannot link {note}: {error}") from error
        missing = sorted(eid for eid in required[ident] if eid.lower() not in anchors.ids)
        require(not missing, f"{ident}: missing evidence anchors in {note}: {', '.join(missing)}")
    return links


def link_text(value):
    return value.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def language_index(data, sources):
    language = collection_language(data, sources).lower().split("-")[0]
    return int(language == "zh")


def catalog(sources, folder, lang):
    lines = ["", "## " + ("Sources", "读本")[lang], ""]
    for ident, source in sources.items():
        paper = source.paper
        access = (paper_record.ACCESS_LABEL, paper_record.ACCESS)[lang][paper["access"]]
        title = link_text(f"{paper['title']} ({paper['version']})")
        lines.append(f"- [{title}]({relative_link(source.entry, folder)}) · {ident} · {access} · {paper['coverage']}")
    return lines


def markdown(data, sources, folder, *, all_evidence=False):
    lang = language_index(data, sources)
    links = note_links(sources, folder, data["comparisons"], all_evidence=all_evidence)
    lines = ["# " + data["question"]]
    for row in data["comparisons"]:
        lines.extend(["", "## " + row["claim"], ""])
        for side in row["sides"]:
            ident = side["paper"]
            refs = []
            for eid in side["evidence"]:
                label = link_text(f"{eid} · {sources[ident].evidence[eid]['at']}")
                refs.append(f"[{label}]({links[ident]}#{eid.lower()})")
            lines.append(f"- **{ident}** {side['observation']} ({', '.join(refs)})")
        lines.extend(["", f"**{COMPARABILITY[row['comparability']][lang]}** · {row['basis']}", "",
                      f"**{('Evidence independence', '证据独立性')[lang]}** · "
                      f"{INDEPENDENCE[row['independence']][lang]} · {row['provenance']}"])
    lines.extend(catalog(sources, folder, lang))
    return "\n".join(lines) + "\n"


def publish_new(path, content):
    """Expose a complete file without replacing an existing reader's copy."""
    draft = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(draft.name)
    try:
        with draft:
            draft.write(content.encode("utf-8"))
        if os.name == "nt":
            temporary.rename(path)  # Windows rename fails if the destination exists.
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


RESOURCE_MANIFEST = "data/resources.json"
CATALOG = "data/catalog.jsonl"
COMPARISONS = "data/comparisons.jsonl"
LIBRARY_MANIFEST = "research/resources.json"
DATABASE = "research/measurements.sqlite"


def resource_marker(folder):
    names = [name for name in (RESOURCE_MANIFEST, LIBRARY_MANIFEST)
             if (folder / name).exists() or (folder / name).is_symlink()]
    require(len(names) <= 1, "Conflicting collection resource manifests")
    return names[0] if names else None


def reading_navigation(data, sources, folder):
    lang = language_index(data, sources)
    lines = ["", '<a id="papers"></a>', "", "## " + ("Papers and originals", "各篇文献与原文")[lang], ""]
    for source in sources.values():
        title = link_text(source.paper["title"])
        original = source.record.parent / source.manifest["original"]["path"]
        lines.append(f"- [{title}]({relative_link(source.reading, folder)}) · "
                     f"[{('Original', '原文')[lang]}]({relative_link(original, folder)})")
    return "\n".join(lines) + "\n"


def index_text(data, sources, folder):
    lang = language_index(data, sources)
    lines = ["# " + data["question"], "",
             f"- [{('Read the collection', '合集导读')[lang]}](reading.md)",
             f"- [{('Cross-paper synthesis', '跨篇综合')[lang]}](synthesis.md)",
             "", "## " + ("Papers", "各篇文献")[lang], ""]
    for source in sources.values():
        title = link_text(f"{source.paper['title']} ({source.paper['version']})")
        lines.append(f"- [{title}]({relative_link(source.entry, folder)})")
    lines.extend(["", f"[{('Research data', '研究数据')[lang]}]({RESOURCE_MANIFEST})"])
    return "\n".join(lines) + "\n"


def json_line(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def text_digest(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def research_views(data, sources, collection, index_name, reading, compact=False):
    folder = collection.parent.resolve()
    catalog_rows = []
    packages = {}
    package_digests = {}
    for ident, source in sources.items():
        manifest = source.manifest
        require(manifest is not None, f"{ident}: use a local package.json for a complete collection")
        package = source.record.relative_to(folder).as_posix()
        packages[ident] = package
        package_digests[ident] = text_digest(json_line(manifest))
        evidence_data = manifest.get("resources", {}).get("evidence", "data/evidence.json")
        catalog_rows.append({
            **source.paper, "id": ident, "package_schema": manifest["schema"], "package": package,
            "original": (source.record.parent / manifest["original"]["path"]).relative_to(folder).as_posix(),
            "original_source": manifest["original"]["source"],
            "reading": source.reading.relative_to(folder).as_posix(),
            "index": source.entry.relative_to(folder).as_posix(),
            "evidence_page": source.evidence_page.relative_to(folder).as_posix(),
            "evidence_data": (source.record.parent / evidence_data).relative_to(folder).as_posix(),
        })
    comparisons = []
    for row in data["comparisons"]:
        links = []
        for side in row["sides"]:
            ident = side["paper"]
            page = relative_link(sources[ident].evidence_page, folder)
            for eid in side["evidence"]:
                links.append({"id": f"{ident}:{eid}", "href": f"{page}#{eid.lower()}"})
        comparisons.append({**row, "evidence_links": links})
    manifest_name = LIBRARY_MANIFEST if compact else RESOURCE_MANIFEST
    catalog_name = "research/catalog.jsonl" if compact else CATALOG
    comparisons_name = "research/comparisons.jsonl" if compact else COMPARISONS
    resources = {
        "schema": 1, "type": "collection-research-resources",
        "path_base": "collection directory",
        "canonical_collection": collection.name, "paper_packages": packages,
        "resources": {"index": index_name, "reading": "reading.md",
                      "synthesis": "comparisons.md" if compact else "synthesis.md",
                      "catalog": catalog_name, "comparisons": comparisons_name},
        "derivation": "catalog follows canonical papers in order; comparisons follow canonical comparisons "
                      "in order, with paper-scoped evidence links. Both UTF-8 JSONL files are generated views.",
        "sha256": {"canonical_json": text_digest(json_line(data)), "paper_packages_json": package_digests,
                   "reading_text": text_digest(reading)},
    }
    if compact:
        resources["resources"]["database"] = DATABASE
    return {catalog_name: "".join(json_line(row) + "\n" for row in catalog_rows),
            comparisons_name: "".join(json_line(row) + "\n" for row in comparisons),
            manifest_name: json.dumps(resources, indent=2, ensure_ascii=False) + "\n"}


def check_index_name(name):
    require(nonempty(name) and Path(name).name == name and Path(name).suffix.lower() == ".md"
            and name.casefold() not in {"synthesis.md", "reading.md"},
            "Choose a separate .md filename for the collection index")


def write_package_index(data, sources, collection, index, authored=None):
    folder = collection.parent.resolve()
    compact = index is None
    require(not resource_marker(folder), "Destination already contains a published collection")
    synthesis = markdown(data, sources, folder, all_evidence=True)
    reading = collection_reading(data, sources, authored)
    if compact:
        lang = language_index(data, sources)
        title, body = reading.split("\n", 1)
        navigation = (f"[{('Papers and originals', '各篇文献与原文')[lang]}](#papers) · "
                      f"[{('Detailed comparisons', '逐项比较')[lang]}](comparisons.md) · "
                      f"[{('Research data', '研究数据')[lang]}]({LIBRARY_MANIFEST})")
        reading = title + "\n\n" + navigation + "\n" + body
        reading += reading_navigation(data, sources, folder)
        outputs = {"reading.md": reading, "comparisons.md": synthesis}
        index_name = "reading.md"
    else:
        require(index.parent.resolve() == folder, "Choose a new .md index beside the collection record")
        check_index_name(index.name)
        outputs = {"reading.md": reading, "synthesis.md": synthesis, index.name: index_text(data, sources, folder)}
        index_name = index.name
    outputs.update(research_views(data, sources, collection, index_name, reading, compact))
    # Publish the resource manifest last. A concurrent builder cannot replace any existing output.
    members = {paper_package.member(folder, name): content for name, content in outputs.items()}
    for path in members:
        require(not path.exists(), f"Destination already exists: {path}")
    with ExitStack() as rollback:
        directory = folder / ("research" if compact else "data")
        if not directory.exists():
            directory.mkdir()
            rollback.callback(directory.rmdir)
        if compact:
            from measurement_db import build
            database = paper_package.member(folder, DATABASE)
            build(database, [source.record for source in sources.values()])
            rollback.callback(database.unlink, missing_ok=True)
        for path, content in members.items():
            publish_new(path, content)
            rollback.callback(path.unlink, missing_ok=True)
        rollback.pop_all()


def verify_package(data, sources, collection):
    folder = collection.parent.resolve()
    marker = resource_marker(folder)
    require(marker is not None, "Missing collection resource manifest")
    compact = marker == LIBRARY_MANIFEST
    manifest = read_json(paper_package.member(folder, marker))
    require(isinstance(manifest, dict) and isinstance(manifest.get("resources"), dict),
            "Invalid collection resource manifest")
    index_name = manifest["resources"].get("index")
    reading = paper_package.member(folder, "reading.md").read_bytes().decode("utf-8")
    synthesis = markdown(data, sources, folder, all_evidence=True)
    if compact:
        require(index_name == "reading.md" and reading.endswith(reading_navigation(data, sources, folder)),
                "Invalid collection reading entry or paper links")
        require(paper_package.member(folder, DATABASE).is_file(), "Missing collection database")
        expected = {"comparisons.md": synthesis}
    else:
        check_index_name(index_name)
        expected = {index_name: index_text(data, sources, folder), "synthesis.md": synthesis}
    expected.update(research_views(data, sources, collection, index_name, reading, compact))
    for name, content in expected.items():
        actual = paper_package.member(folder, name).read_bytes()
        require(actual == content.encode("utf-8"), f"Published collection file differs from its sources: {name}")


def verify_member_proofs(sources, require_measurements):
    from pdf_evidence import check_rows
    failures = []
    for ident, source in sources.items():
        folder = source.record.parent
        manifest = source.manifest
        try:
            values = manifest.get("resources", {}).get("measurements")
            measurements = paper_package.read_json_lines(folder / values) if values else []
            require(measurements or not require_measurements, "no explicit measurement rows")
            original = folder / manifest["original"]["path"]
            if measurements and original.suffix.lower() == ".pdf":
                proofs = "data/page-proofs.json"
                require(proofs in manifest["files"], f"quantitative PDF needs fingerprinted {proofs}")
                print(f"Checking physical pages for {ident}")
                check_rows(original, source.evidence.values(), measurements, read_json(folder / proofs), publishing=True)
        except (OSError, ValueError, RuntimeError) as error:
            failures.append(f"{ident}: {error}")
    require(not failures, "\n".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", type=Path)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--publish", action="store_true",
                        help="publish a reading entry, detailed comparisons and one research directory including SQLite")
    output.add_argument("--markdown", type=Path, metavar="NEW_FILE.md", help="create a new UTF-8 Markdown file")
    output.add_argument("--package-index", type=Path, metavar="NEW_INDEX.md",
                        help="publish the index, reading, synthesis and research data beside the collection record")
    output.add_argument("--verify-package", action="store_true", help="require and verify the full published collection")
    output.add_argument("--verify-publication", action="store_true", help="check collection views and current member PDF proofs")
    parser.add_argument("--require-measurements", action="store_true", help="with --verify-publication, require numbers from each paper")
    parser.add_argument("--database", type=Path, help="with --verify-publication, require and verify this collection SQLite file")
    parser.add_argument("--reading", type=Path, metavar="PROSE.json", help="authored reading for --publish or --package-index")
    args = parser.parse_args()
    try:
        require(not args.reading or args.publish or args.package_index, "Use --reading with --publish or --package-index")
        require(not (args.require_measurements or args.database) or args.verify_publication,
                "Use --require-measurements and --database with --verify-publication")
        published = resource_marker(args.collection.parent) is not None
        verify_delivery = args.verify_package or args.verify_publication
        packaged = bool(args.publish or args.package_index or verify_delivery or published)
        if packaged:
            paper_package.member(args.collection.parent, args.collection.name)
        data = read_json(args.collection)
        sources = validate(data, args.collection.parent, packages_only=packaged)
        if published or verify_delivery:
            verify_package(data, sources, args.collection)
        if args.verify_publication:
            verify_member_proofs(sources, args.require_measurements)
            database = args.database or args.collection.parent / "research/measurements.sqlite"
            if args.database or database.exists():
                from measurement_db import verify_collection_database
                verify_collection_database(database, [s.record for s in sources.values()])
                print(f"Verified research database against member packages: {database}")
        if args.publish or args.package_index:
            authored = read_json(args.reading) if args.reading else None
            require(not args.reading or isinstance(authored, dict), "Expected an authored reading object")
            write_package_index(data, sources, args.collection, args.package_index, authored)
        elif args.markdown:
            require(args.markdown.suffix.lower() == ".md", "Choose a new .md file for the synthesis")
            content = markdown(data, sources, args.markdown.parent.resolve()).encode("utf-8")
            with args.markdown.open("xb") as output:
                output.write(content)
        elif not (published or verify_delivery):
            note_links(sources, args.collection.parent, data["comparisons"], packages_only=True)
    except (OSError, ValueError) as error:
        print(f"Collection error: {error}", file=sys.stderr)
        return 1
    print(f"Verified {len(sources)} paper record(s), {len(data['comparisons'])} comparison(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
