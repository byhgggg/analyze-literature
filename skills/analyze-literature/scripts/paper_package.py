"""Build or verify a self-contained paper package with a local original and linked reading notes."""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import paper_record as record
from publication_stage import staging_directory
from paper_record import fields, nonempty, require
from reading_text import link_label, paper_reading


RECORD_RESOURCES = {"nodes": "claims", "edges": "relations", "evidence": "evidence"}
RESOURCES = {"metadata": "data/metadata.json", "claims": "data/claims.jsonl",
             "evidence": "data/evidence.jsonl", "relations": "data/relations.jsonl",
             "measurements": "data/measurements.jsonl"}
TITLES = {"findings": "Main findings", "evidence": "Source evidence", "figures": "Figures and tables",
          "methods": "Methods", "argument": "Argument and evidence"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=record.distinct_pairs)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json_lines(path):
    def invalid_constant(token):
        raise ValueError(f"Invalid JSON number: {token}")

    rows = []
    with path.open("rb") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(line.decode("utf-8"), object_pairs_hook=record.distinct_pairs,
                                 parse_constant=invalid_constant)
                require(isinstance(row, dict), "Expected one JSON object per line")
            except ValueError as error:
                raise ValueError(f"{path.name}, line {line_number}: {error}") from error
            rows.append(row)
    return rows


def write_json_lines(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def finite_number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def input_for_paper(value, role, paper):
    """Unwrap an edition-bound input, or pass through the older unbound form."""
    if isinstance(value, dict) and ("paper" in value or role in value):
        fields(value, f"paper {role}")
        identity = value["paper"]
        fields(identity, "key version")
        require(identity["key"] == paper["key"] and identity["version"] == paper["version"],
                f"--{role} is for {identity['key']!r} {identity['version']!r}. "
                f"The working record is {paper['key']!r} {paper['version']!r}.")
        value = value[role]
    return value


def validate_measurements(rows, evidence):
    evidence_ids = {item["id"] for item in evidence}
    for key, row in record.unique_items(rows, "M").items():
        fields(row, "id observable subject kind value unit uncertainties evidence")
        require(all(nonempty(row[k]) for k in ("observable", "subject", "unit")),
                f"{key}: specify the observable, subject and unit")
        record.choice(row["kind"], {"measured", "extracted", "predicted", "derived"}, "measurement kind")
        require(finite_number(row["value"]), f"{key}: value must be a finite number")
        require(isinstance(row["uncertainties"], list), f"{key}: uncertainties must be a list")
        for component in row["uncertainties"]:
            fields(component, "label minus plus")
            require(nonempty(component["label"]), f"{key}: uncertainty needs a label")
            require(all(finite_number(component[k]) and component[k] >= 0 for k in ("minus", "plus")),
                    f"{key}: uncertainty magnitudes must be finite, nonnegative numbers")
        refs = row["evidence"]
        require(isinstance(refs, list) and refs and all(nonempty(ref) and ref in evidence_ids for ref in refs),
                f"{key}: reference at least one existing evidence ID")
        require(len(refs) == len(set(refs)), f"{key}: repeated evidence ID")


def member(root, name):
    """Resolve only unambiguous portable members. A moved package must own its regular files."""
    require(nonempty(name) and not re.search(r'[\\:<>"|?*\x00-\x1f]', name)
            and all(p not in {"", ".", ".."} and not p.endswith((".", " "))
                    and not re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(\..*)?", p, re.I)
                    for p in name.split("/")), f"Invalid package path: {name!r}")
    path = root.resolve() / name
    require(path == path.resolve(), f"Linked or external package path: {name}")
    return path


def fingerprint(path):
    require(path.is_file(), f"Missing package file: {path}")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"sha256": digest.hexdigest(), "size": size}


def embedded_url(value):
    target = value.strip()
    require(not target or target.startswith("#") or target.lower().startswith("data:"),
            "The original references a separate resource. Supply a self-contained document with embedded "
            "figures and styles, or the full PDF.")


def check_css(text):
    for match in re.finditer(r"""url\(\s*(['"]?)(.*?)\1\s*\)|@import\s+(['"])(.*?)\3""", text, re.I | re.S):
        embedded_url(match[2] or match[4] or "")


class DocumentText(HTMLParser):
    """Check static resources and collect visible prose outside links, metadata and navigation."""
    ignored = {"head", "script", "style", "nav", "footer", "noscript", "template", "a", "button"}

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.text = []
        self.has_markup = False

    def handle_starttag(self, tag, attrs):
        self.has_markup = True
        for key, value in attrs:
            if not value:
                continue
            if key in {"src", "poster", "background"} or (key == "data" and tag == "object"):
                embedded_url(value)
            if key in {"href", "xlink:href"} and tag in {"link", "image", "use", "feimage"}:
                # Metadata links, including canonical article URLs, do not embed content.
                embedded_rels = {"stylesheet", "icon", "preload", "prefetch", "modulepreload", "manifest"}
                if tag != "link" or embedded_rels.intersection((dict(attrs).get("rel") or "").lower().split()):
                    embedded_url(value)
            if key in {"srcset", "imagesrcset"}:
                # The comma inside a data URL belongs to its payload. Descriptors follow whitespace.
                for candidate in re.finditer(r"(?:^|,\s*)(data:[^,\s]*,[^,\s]+|[^,\s]+)(?:\s+[^,]+)?",
                                             value.strip(), re.I):
                    embedded_url(candidate[1])
            if key == "style":
                check_css(value)
        if tag in self.ignored:
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if tag in self.hidden:
            del self.hidden[self.hidden.index(tag):]

    def handle_data(self, data):
        if "style" in self.hidden:
            check_css(data)
        if not self.hidden:
            self.text.append(data)


def check_markdown_images(text):
    # A reference-style image can share a link definition with ordinary citations.
    definitions = {label.casefold(): url for label, url in
                   re.findall(r"(?m)^ {0,3}\[([^\]\n]+)\]:\s*<?([^>\s]+)", text)}
    for image in re.finditer(r"(?<!\\)!\[((?:\\.|[^\]\\])*)\](?:\(\s*<?([^>\s)]+)|\[([^\]]*)\])?", text):
        target = image[2] or definitions.get((image[3] or image[1]).casefold())
        if target is not None:
            embedded_url(target)


def check_original(path):
    """Check document material. A reader must establish that it is the full, matching edition."""
    require(path.is_file(), f"Missing local original: {path}")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        size = path.stat().st_size
        with path.open("rb") as stream:
            header = stream.read(1024)
            stream.seek(max(0, size - 4096))
            trailer = re.search(rb"startxref\s+([0-9]{1,20})\s+%%EOF\s*\Z", stream.read())
            require(re.search(rb"%PDF-[12]\.\d", header) and trailer,
                    "The original PDF needs a PDF header, cross-reference offset and EOF marker")
            offset = int(trailer[1])
            require(offset < size, "Invalid PDF cross-reference offset")
            stream.seek(offset)
            xref = stream.read(65536).lstrip()
            table = re.match(rb"xref\s+\d+\s+\d+\s+\d+\s+\d+\s+[fn]\b", xref)
            dictionary = xref.split(b"stream", 1)[0]
            xref_stream = (re.match(rb"\d+\s+\d+\s+obj\s*<<", dictionary)
                           and re.search(rb"/Type\s*/XRef\b", dictionary))
            require(table or xref_stream,
                    "Missing PDF cross-reference table or stream")
        return
    require(suffix in {".txt", ".md", ".html", ".htm"},
            "Supply a full local PDF or a complete UTF-8 .txt, .md, .html or .htm document")
    body = path.read_text(encoding="utf-8-sig")
    require("\0" not in body, "Expected a UTF-8 document")
    if suffix in {".html", ".htm", ".md"}:
        if suffix == ".md":
            check_markdown_images(body)
        parser = DocumentText()
        parser.feed(body)
        parser.close()
        if suffix != ".md":
            require(parser.has_markup, "Expected a saved HTML document")
            body = " ".join(parser.text)
    prose = re.sub(r"(?:https?://|www\.)\S+", "", body, flags=re.I)
    words = " ".join(re.findall(r"\w+", prose)).casefold()
    pointer = re.fullmatch(r"(?:(?:click here to )?(?:view|read|download|open) )?(?:the )?"
                           r"(?:pdf|full text|full paper)(?: here)?|下载(?:原文|全文|pdf)|全文链接", words)
    require(any(c.isalnum() for c in words) and not pointer,
            "Supply the full local document with article text, rather than just a download link")


def assets(data):
    names = {e["anchor"]["file"] for e in data["evidence"] if "anchor" in e}
    for node in data["nodes"]:
        if "asset" in node:
            names.add(PurePosixPath(node["asset"].replace("\\", "/")).as_posix())
    return names


def node_section(node):
    if node["kind"] == "method":
        return "methods"
    if node["kind"] in {"figure", "table"}:
        return "figures"
    return "findings"


def section_names(data):
    sections = {"findings", "evidence", *(node_section(n) for n in data["nodes"])}
    if data.get("inventory"):
        sections.add("figures")
    if data["edges"]:
        sections.add("argument")
    return [name for name in TITLES if name in sections]


def markdown_pages(data, original, translations, reading_title=None, page_proofs=None):
    paper = data["paper"]
    label = record.markdown_labels(data, translations)
    if translations is None:
        original_label = "Original document" if label is str else "原文"
        reading_label = "Read the paper analysis" if label is str else "阅读论文解读"
        online_label = "Online source" if label is str else "在线来源"
    else:
        original_label = translations.get("Original document")
        require(nonempty(original_label), "Provide the Markdown translation for 'Original document'")
        reading_label = translations.get("Read the paper analysis", label("Main findings"))
        online_label = translations.get("Online source", label("Source evidence"))
    names = section_names(data)
    nodes = {n["id"]: n for n in data["nodes"]}
    title = link_label(" ".join(paper["title"].split()))
    pages = {name: [f"# {label(TITLES[name])}", "", f"[{title}](../index.md)", ""] for name in names}
    for name in {"evidence", "figures"}.intersection(pages):
        pages[name] += [f'[{original_label}](<../{quote(original["path"])}>)', ""]
    document_links = [f'[{link_label(original_label)}](<{quote(original["path"])}>)']
    for source in (paper["source"], original["source"]):
        if source.lower().startswith(("https://", "http://")):
            url = quote(source, safe=":/?#[]@!$&'()*+,;=%")
            document_links.append(f"[{link_label(online_label)}](<{url}>)")
            break
    index = [f'# {paper["title"]}', "", f"**[{link_label(reading_title or reading_label)}](reading.md)**", "",
             paper["citation"], "", f'{paper["version"]} · {label(record.ACCESS_LABEL[paper["access"]])}', "",
             paper["coverage"], "", " · ".join(document_links), ""]
    index += [f"- [{label(TITLES[name])}](analysis/{name}.md)" for name in names]

    def jump(key):
        section = "evidence" if key.startswith("E") else node_section(nodes[key])
        return f"[{key}]({section}.md#{key.lower()})"

    def attribution(item):
        refs = ", ".join(jump(key) for key in item["evidence"]) or label("No source located")
        return f'{label(record.STATUS_LABEL[item["status"]])} · {refs}'

    if data.get("lead"):
        for key in data["lead"]:
            node = nodes[key]
            pages["findings"].append(f'- {node["text"]} ({jump(key)} · {attribution(node)})')
        pages["findings"].append("")
    if data.get("inventory"):
        pages["figures"] += ["## " + label("Figure and table inventory"), "",
                             *["- " + row for row in data["inventory"]], ""]
    for key, node in nodes.items():
        page = pages[node_section(node)]
        page += [f'<a id="{key.lower()}"></a>', "", f'## {key} · {label(node["kind"].title())}',
                 "", node["text"], "", attribution(node), ""]
        if "view" in node:
            page += [label(record.VIEW_LABEL[node["view"]]), ""]
        if "asset" in node:
            path = quote(PurePosixPath(node["asset"].replace("\\", "/")).as_posix())
            page += [f"![{key}](<../{path}>)", ""]
        for detail, value in node.get("details", {}).items():
            page += [f"**{detail}** {value}", ""]
    for edge in data["edges"]:
        src, dst = edge["from"], edge["to"]
        pages["argument"] += [f'- **{edge["relation"]}** {jump(src)} {nodes[src]["text"]} → '
                              f'{jump(dst)} {nodes[dst]["text"]}', f'  {edge["why"]} ({attribution(edge)})', ""]
    physical_pages = {}
    for proof in page_proofs or ():
        physical_pages.setdefault(proof["evidence"], set()).add(proof["page"])
    for item in data["evidence"]:
        key = item["id"]
        links = [f'[PDF p. {page}](<../{quote(original["path"])}#page={page}>)'
                 for page in sorted(physical_pages.get(key, ()))]
        entry = f'- <a id="{key.lower()}"></a>**{key}** {item["at"]} {item["note"]}'
        pages["evidence"] += [" · ".join([entry, *links]), ""]
        if "anchor" in item:
            anchor = item["anchor"]
            first, last = anchor["lines"]
            pages["evidence"] += [f'  [L{first}–{last}](<../{quote(anchor["file"])}>)', "",
                                  *["> " + line for line in anchor["quote"].splitlines()], ""]
    if not data["evidence"]:
        pages["evidence"].append(label("No source located"))
    return {"index.md": index, **{f"analysis/{k}.md": v for k, v in pages.items()}}


def check_fingerprint(value, name):
    fields(value, "sha256 size")
    require(nonempty(value["sha256"]) and re.fullmatch(r"[0-9a-f]{64}", value["sha256"])
            and type(value["size"]) is int and value["size"] >= 0, f"Invalid file fingerprint: {name}")


def load_research(manifest_path: Path) -> tuple[dict, list]:
    """Verify a package and return its working paper record and explicit measurement rows."""
    root = manifest_path.parent
    require(manifest_path.name == "package.json", "Expected a package.json manifest")
    manifest = read_json(member(root, "package.json"))
    fields(manifest, "schema type original files", ("resources",))
    schema = manifest["schema"]
    require(type(schema) is int and schema in (1, 2)
            and manifest["type"] == "paper-package", "Unsupported paper package")
    if schema == 2:
        require(manifest.get("resources") == RESOURCES, "Missing or invalid paper resource paths")
    else:
        require("resources" not in manifest, "Unexpected resources in a schema-1 manifest")
    original = manifest["original"]
    fields(original, "path source version sha256 size")
    name = original["path"]
    require(nonempty(name) and name.startswith("original/") and name.count("/") == 1
            and nonempty(original["source"]) and nonempty(original["version"]), "Invalid original provenance")
    original_path = member(root, name)
    original_hash = {key: original[key] for key in ("sha256", "size")}
    check_fingerprint(original_hash, name)
    files = manifest["files"]
    require(isinstance(files, dict) and files.get(name) == original_hash, "Original manifest fingerprint mismatch")
    for filename, expected in files.items():
        path = member(root, filename)
        check_fingerprint(expected, filename)
        require(fingerprint(path) == expected, f"Size or SHA-256 mismatch: {filename}")
    check_original(original_path)
    required = {"index.md", name, RESOURCES["metadata"]}
    if schema == 2:
        required.update({"reading.md", *RESOURCES.values()})
    else:
        required.update(f"data/{k}.json" for k in RECORD_RESOURCES)
    require(required <= files.keys(), "Missing required files in the manifest")
    data = read_json(root / RESOURCES["metadata"])
    fields(data, "schema paper", ("lead", "inventory", "output_language"))
    for part, role in RECORD_RESOURCES.items():
        data[part] = read_json_lines(root / RESOURCES[role]) if schema == 2 else read_json(root / f"data/{part}.json")
    record.validate(data, root)
    measurements = read_json_lines(root / RESOURCES["measurements"]) if schema == 2 else []
    validate_measurements(measurements, data["evidence"])
    require(data["paper"]["version"] == original["version"], "Original and record versions differ")
    required.update(assets(data))
    for asset in assets(data):
        receipt = asset + ".json"
        if asset.lower().endswith(".png") and receipt in files:
            from crop_figure import check_record
            expected_source = Path(os.path.relpath(original_path, member(root, asset).parent)).as_posix()
            crop = read_json(member(root, receipt))
            require(isinstance(crop, dict) and crop.get("source_pdf") == expected_source,
                    f"Crop record source path differs from package original: {receipt}")
            check_record(crop, original_path, member(root, asset))
            required.add(receipt)
    if schema == 2 and "data/page-proofs.json" in files:
        required.add("data/page-proofs.json")
    required.update(f"analysis/{s}.md" for s in section_names(data))
    require(required == files.keys(), "Manifest file list does not match the record and reading pages")
    return data, measurements


def load_package(manifest_path: Path) -> dict:
    """Return the original schema-1 analysis record for callers of either package format."""
    data, _ = load_research(manifest_path)
    return data


def build_package(record_path, dest, original_path, source, translations=None, *, reading=None, measurements=None,
                  authoring=False, page_proofs=None):
    require(not dest.exists() and not dest.is_symlink(), f"Destination already exists: {dest}")
    require(nonempty(source), "Provide the source URL or the original user filename")
    data = read_json(record_path)
    record.validate(data, record_path.parent)
    if reading is not None:
        reading = input_for_paper(reading, "reading", data["paper"])
        require(isinstance(reading, dict), "--reading needs a reading object")
    if measurements is None:
        measurements = []
    measurements = input_for_paper(measurements, "measurements", data["paper"])
    validate_measurements(measurements, data["evidence"])
    if authoring and measurements and original_path.suffix.lower() == ".pdf":
        require(page_proofs is not None, "For a PDF with measurements, author requires --page-proofs PROOFS.json")
    require(original_path.is_file(), f"Missing local original: {original_path}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with staging_directory(dest.parent, ".paper-") as stage:
        for subdir in ("analysis", "data", "original"):
            (stage / subdir).mkdir(parents=True)
        original_name = "original/" + original_path.name
        original_copy = member(stage, original_name)
        shutil.copyfile(original_path, original_copy)
        original = {"path": original_name, "source": source, "version": data["paper"]["version"],
                    **fingerprint(original_copy)}
        for name in assets(data):
            destination = member(stage, name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            source_asset = member(record_path.parent, name)
            shutil.copyfile(source_asset, destination)
            receipt_source = Path(str(source_asset) + ".json")
            if name.lower().endswith(".png") and receipt_source.is_file():
                from crop_figure import check_record
                crop = read_json(receipt_source)
                check_record(crop, original_path, source_asset)
                crop["source_pdf"] = Path(os.path.relpath(original_copy, destination.parent)).as_posix()
                write_json(Path(str(destination) + ".json"), crop)
        write_json(stage / RESOURCES["metadata"], {k: v for k, v in data.items() if k not in RECORD_RESOURCES})
        for part, role in RECORD_RESOURCES.items():
            write_json_lines(stage / RESOURCES[role], data[part])
        write_json_lines(stage / RESOURCES["measurements"], measurements)
        if page_proofs is not None:
            from pdf_evidence import check_rows
            check_rows(original_copy, data["evidence"], measurements, page_proofs, publishing=True)
            write_json(stage / "data/page-proofs.json", page_proofs)
        narrative = paper_reading(data, original, reading, translations)
        (stage / "reading.md").write_text(narrative.rstrip() + "\n", encoding="utf-8")
        reading_title = reading["title"].strip() if reading is not None else None
        for name, lines in markdown_pages(data, original, translations, reading_title, page_proofs).items():
            (stage / name).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        files = {p.relative_to(stage).as_posix(): fingerprint(p) for p in sorted(stage.rglob("*")) if p.is_file()}
        write_json(stage / "package.json", {"schema": 2, "type": "paper-package", "original": original,
                                            "resources": RESOURCES, "files": files})
        load_package(stage / "package.json")
        require(not dest.exists() and not dest.is_symlink(), f"Destination already exists: {dest}")
        stage.rename(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command, description in (("author", "publish a paper with an authored reading"),
                                 ("build", "build from an existing record; without --reading, create a migration draft")):
        build = subparsers.add_parser(command, help=description)
        build.add_argument("record", type=Path, help="schema-1 working paper record")
        build.add_argument("destination", type=Path, help="new package directory")
        build.add_argument("--original", type=Path, required=True,
                           help="local complete paper of this edition (PDF or full UTF-8 text/Markdown/HTML)")
        build.add_argument("--source", required=True, help="source URL or user-provided original filename")
        build.add_argument("--labels", type=Path, help="JSON translation map including 'Original document'")
        build.add_argument("--reading", type=Path, required=command == "author",
                           help="authored reading object, optionally wrapped as {paper: {key, version}, reading: ...}")
        build.add_argument("--measurements", type=Path,
                           help="explicit results array, optionally wrapped as {paper: {key, version}, measurements: ...}")
        if command == "author":
            build.add_argument("--page-proofs", type=Path, help="physical PDF page proofs; required for quantitative PDFs")
    verify = subparsers.add_parser("verify", help="check a package after moving or copying it")
    verify.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.command in {"author", "build"}:
            labels = read_json(args.labels) if args.labels else None
            reading = read_json(args.reading) if args.reading else None
            require(not args.reading or isinstance(reading, dict), "--reading needs a JSON object")
            measurements = read_json(args.measurements) if args.measurements else []
            require(isinstance(measurements, (list, dict)), "--measurements needs a JSON array or edition-bound object")
            authoring = args.command == "author"
            proofs = None
            if authoring and args.page_proofs:
                proofs = read_json(args.page_proofs)
                require(isinstance(proofs, list), "--page-proofs needs a JSON array")
            build_package(args.record, args.destination, args.original, args.source, labels,
                          reading=reading, measurements=measurements, authoring=authoring, page_proofs=proofs)
            if reading is None:
                print("Migration draft: reading.md was generated from the record. "
                      "For a finished paper, use author with --reading.")
        else:
            load_package(args.destination / "package.json")
    except (OSError, ValueError) as error:
        print(f"Invalid paper package: {error}", file=sys.stderr)
        return 1
    print("Paper package verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
