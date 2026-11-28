"""Render a standalone reading with paragraph-level links to checked evidence."""
import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import quote

from paper_record import ACCESS_LABEL, fields, markdown_labels, nonempty, output_language, require


@dataclass
class Paragraph:
    text: str
    evidence: list
    illustration: str = ""


def link_label(value):
    return value.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def one_paragraph(value):
    return nonempty(value) and not re.search(r"\n[ \t\r]*\n", value.strip())


def authored_parts(article, citations, figures=None):
    fields(article, "title paragraphs")
    title = article["title"]
    require(nonempty(title) and len(title.strip().splitlines()) == 1, "Provide a one-line reading title")
    parts = article["paragraphs"]
    require(isinstance(parts, list) and parts, "Provide at least one reading paragraph")
    seen = set()
    paragraphs = []
    for index, part in enumerate(parts, 1):
        fields(part, "text evidence", ("figure",) if figures is not None else ())
        line, refs = part["text"], part["evidence"]
        require(one_paragraph(line), f"Reading paragraph {index}: provide one nonempty paragraph")
        normalized = " ".join(line.split())
        require(normalized not in seen, f"Reading paragraph {index}: duplicate paragraph")
        seen.add(normalized)
        require(isinstance(refs, list), f"Reading paragraph {index}: expected an evidence list")
        for ref in refs:
            require(nonempty(ref) and ref in citations, f"Reading paragraph {index}: unknown evidence {ref!r}")
        require(len(refs) == len(set(refs)), f"Reading paragraph {index}: repeated evidence reference")
        illustration = ""
        if "figure" in part:
            key = part["figure"]
            require(nonempty(key) and key in figures,
                    f"Reading paragraph {index}: figure must identify an inspected figure or table with a local asset")
            alt, asset = figures[key]
            illustration = f"![{link_label(alt)}]({asset})"
        # An explicitly empty reference list keeps a framing question or coverage statement uncited.
        paragraphs.append(Paragraph(line.strip(), refs, illustration))
    return title.strip(), paragraphs


def locator(item, zh, compact=False):
    """Use a compact label for identifiable PDF locations. Keep arbitrary source locators verbatim."""
    location = " ".join(item["at"].split())
    if zh and item.get("kind") == "abstract":
        sentence = re.match(r"(?:v\d+\s*)?摘要(第\s*\d+\s*句(?:开头|末尾|末)?|末句)", location)
        if sentence and compact:
            return sentence[1].replace(" ", "")
        if sentence:
            return location[location.index("摘要"):]
    if zh and location.startswith("PDF"):
        pages = list(dict.fromkeys(re.findall(r"第\s*(\d+)\s*页", location)))
        if pages:
            page = f"第 {'、'.join(pages)} 页"
            if item.get("kind") in ("visual", "table", "caption"):
                ref = re.search(r"\b(Fig(?:ure)?\.?|Table)\s+([A-Za-z0-9]+)", location, re.I)
                if ref:
                    return f"{page}{'表' if ref[1].lower() == 'table' else '图'} {ref[2]}"
            return "原文" + page
    return location


def render(title, paragraphs, citations, footer="", source_names=None, zh=False):
    body = ["# " + title]
    notes = []
    for paragraph in paragraphs:
        refs = paragraph.evidence
        if source_names is None:
            links = " · ".join(citations[ref] for ref in refs)
        elif refs:
            # Each study is named once per paragraph, even when two locations in it are needed.
            by_source = {}
            for ref in refs:
                by_source.setdefault(ref.partition(":")[0], []).append(citations[ref])
            separator = "、" if zh else ", "
            sources = " · ".join(f"{source_names[key]} {separator.join(group)}" for key, group in by_source.items())
            num = len(notes) + 1
            links = f"[〔{num}〕](#source-{num})" if zh else f"[({num})](#source-{num})"
            notes.append(f'<a id="source-{num}"></a>{num}. {sources}')
        else:
            links = ""
        body.append(f"{paragraph.text} {links}" if links else paragraph.text)
        if paragraph.illustration:
            body.append(paragraph.illustration)
    if notes:
        body.extend(["## " + ("原文位置" if zh else "Sources"), *notes])
    if footer:
        body.append(footer)
    return "\n\n".join(body) + "\n"


def sentences(parts, zh):
    """Punctuate legacy record fragments without inventing transitions between claims."""
    result = ""
    for part in dict.fromkeys(p.strip() for p in parts if p.strip()):
        if not re.search(r'[.!?。！？…][”’"\')）]*$', part):
            part += "。" if zh else "."
        result += ("" if not result or zh else " ") + part
    return result


def paper_fallback(data, label, zh):
    nodes = data["nodes"]
    lead = data.get("lead", [])
    priority = {key: i for i, key in enumerate(lead)}
    ordered = sorted(nodes, key=lambda n: priority.get(n["id"], len(lead)))
    # Prefer the main finding and a small amount of context. The detailed reading retains every node.
    stages = [({"question", "premise"}, 2), ({"method"}, 1), ({"result", "claim", "figure", "table"}, 3),
              ({"assessment"}, 2)]
    selected = []
    seen = set()
    for kinds, limit in stages:
        used = 0
        for node in ordered:
            line = node["text"].strip()
            if node["kind"] not in kinds or line in seen:
                continue
            seen.add(line)
            selected.append(node)
            used += 1
            if used == limit:
                break
    related = {frozenset((edge["from"], edge["to"])) for edge in data["edges"] if edge["status"] != "open"}
    groups = []
    for node in selected:
        if groups:
            previous = groups[-1][-1]
            connected = (frozenset((previous["id"], node["id"])) in related
                         or bool(set(previous["evidence"]).intersection(node["evidence"])))
            if connected and len(groups[-1]) < 3 and previous["status"] == node["status"] == "reported":
                groups[-1].append(node)
                continue
        groups.append([node])
    paragraphs = []
    for group in groups:
        line = sentences((n["text"] for n in group), zh)
        status = group[0]["status"]
        if status == "reconstructed":
            line = f'{line} ({label("Reader inference")})'
        elif status == "open" and group[0]["kind"] != "question":
            line = f'{line} ({label("Open question")})'
        refs = list(dict.fromkeys(ref for n in group for ref in n["evidence"]))
        paragraphs.append(Paragraph(line, refs))
    if not selected:
        for item in data["evidence"][:2]:
            line = item["note"].strip()
            if line not in seen:
                paragraphs.append(Paragraph(line, [item["id"]]))
                seen.add(line)
    coverage = data["paper"]["coverage"].strip()
    if coverage not in seen:
        paragraphs.append(Paragraph(coverage, []))
    return data["paper"]["title"], paragraphs


def paper_reading(data, original, authored=None, translations=None):
    """Return the Markdown essay read at the root of one paper package."""
    label = markdown_labels(data, translations)
    zh = output_language(data).lower().split("-")[0] == "zh"
    citations = {item["id"]: f'[{link_label(locator(item, zh))}](analysis/evidence.md#{item["id"].lower()})'
                 for item in data["evidence"]}
    if authored is None:
        title, paragraphs = paper_fallback(data, label, zh)
    else:
        figures = {n["id"]: (n["text"], quote(n["asset"].replace("\\", "/"), safe="/"))
                   for n in data["nodes"]
                   if n["kind"] in {"figure", "table"} and n.get("view") == "inspected" and nonempty(n.get("asset"))}
        title, paragraphs = authored_parts(authored, citations, figures)
    original_label = translations.get("Original document") if translations is not None else (
        "原文" if zh else "Original document")
    require(nonempty(original_label), "Provide the Markdown translation for 'Original document'")
    paper = data["paper"]
    access = label(ACCESS_LABEL[paper["access"]])
    scope = f'{label("Coverage")}（{access}）' if zh else f'{label("Coverage")} ({access})'
    footer = f'[{link_label(original_label)}]({quote(original["path"], safe="/")}) · {paper["version"]} · {scope}'
    return render(title, paragraphs, citations, footer)


def source_label(paper):
    # Short author/year citations keep a paragraph legible when several studies support one comparison.
    citation = paper.get("citation", "")
    match = re.match(r"([^，,]+)[，,]\s*((?:19|20)\d{2})\b", citation)
    if match:
        author = re.sub(r"^(?:[A-Z]\.\s*)+", "", match[1]).removesuffix(" 等")
        return f"{author} {match[2]}"
    return paper["title"]


def collection_fallback(data, zh):
    paragraphs = []
    for row in data["comparisons"]:
        refs = list(dict.fromkeys(f'{side["paper"]}:{key}'
                                  for side in row["sides"] for key in side["evidence"]))
        parts = [row["claim"], *(s["observation"] for s in row["sides"]), row["basis"], row["provenance"]]
        paragraphs.append(Paragraph(sentences(parts, zh), refs))
    if not paragraphs:
        paragraphs.append(Paragraph("现有读本尚无跨篇比较。" if zh else "No cross-paper comparison has been recorded.", []))
    return data["question"], paragraphs


def collection_language(data, sources):
    """An explicit language wins; otherwise follow unanimous original language."""
    explicit = data.get("output_language") or data.get("language")
    if explicit:
        return explicit
    originals = {(source.paper.get("original_language") or "en").lower().split("-")[0]
                 for source in sources.values()}
    return originals.pop() if len(originals) == 1 else "en"


def collection_reading(data, sources, authored=None):
    """Return a root-level essay using the collection's own relative paths, even after a move."""
    language = collection_language(data, sources).lower().split("-")[0]
    zh = language == "zh"
    citations = {}
    source_names = {}
    for row in data["papers"]:
        ident = row["id"]
        source = sources[ident]
        folder = PurePosixPath(PureWindowsPath(row["record"]).as_posix()).parent
        relative_page = source.evidence_page.relative_to(source.record.parent).as_posix()
        page = quote((folder / relative_page).as_posix(), safe="/")
        source_names[ident] = link_label(source_label(source.paper))
        for key, item in source.evidence.items():
            label = link_label(locator(item, zh, compact=True))
            citations[f"{ident}:{key}"] = f"[{label}]({page}#{key.lower()})"
    if authored is None:
        title, paragraphs = collection_fallback(data, zh)
    else:
        title, paragraphs = authored_parts(authored, citations)
    return render(title, paragraphs, citations, source_names=source_names, zh=zh)
