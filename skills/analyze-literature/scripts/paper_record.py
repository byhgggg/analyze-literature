"""Validate one literature record. Optionally render its human-readable Markdown."""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

ACCESS = {"full": "全文", "partial": "部分材料", "abstract": "摘要", "metadata": "书目信息"}
STATUS = {"reported": "作者明示", "reconstructed": "据文重建", "open": "证据不足"}
VIEWS = {"inspected": "已核对原图表", "text-only": "仅有文字说明", "unavailable": "图表未取得"}
KINDS = {"question": "问题", "premise": "前提", "figure": "图", "table": "表", "method": "方法",
         "result": "结果", "claim": "主张", "assessment": "评估"}
EVIDENCE = {"text", "visual", "caption", "table", "equation", "abstract", "metadata"}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def nonempty(value):
    return isinstance(value, str) and bool(value.strip())

def fields(obj, required, optional=()):
    require(isinstance(obj, dict), "Expected a JSON object")
    required = set(required.split())
    require(required <= obj.keys(), f"Missing fields: {sorted(required - obj.keys())}")
    extra = obj.keys() - required - set(optional)
    require(not extra, f"Unrecognized fields: {sorted(extra)}")

def choice(value, options, label):
    require(nonempty(value) and value in options, f"Invalid {label}: {value!r}")

def unique_items(items, prefix):
    require(isinstance(items, list), f"Expected a list of {prefix} records")
    result = {}
    for obj in items:
        ident = obj.get("id") if isinstance(obj, dict) else None
        require(nonempty(ident) and re.fullmatch(prefix + r"[1-9][0-9]*", ident),
                f"Invalid {prefix} ID: {ident!r}")
        require(ident not in result, f"Duplicate ID: {ident}")
        result[ident] = obj
    return result

def links(obj, evidence):
    choice(obj["status"], STATUS, "attribution")
    ids = obj["evidence"]
    require(isinstance(ids, list) and all(nonempty(key) and key in evidence for key in ids),
            f"Invalid evidence list: {ids!r}")
    require(len(ids) == len(set(ids)), f"Duplicate evidence link: {ids!r}")
    require(ids or obj["status"] == "open", "A supported statement needs a source")
    return {evidence[key]["kind"] for key in ids}

def check_anchor(item, folder, snapshots):
    anchor = item["anchor"]
    fields(anchor, "file lines quote")
    key = item["id"]
    name = anchor["file"]
    require(nonempty(name) and "\\" not in name and ":" not in name and
            name.startswith("sources/") and
            all(part not in {"", ".", ".."} for part in name.split("/")),
            f"{key}: use a portable file path under sources/")
    path = (folder / name).resolve()
    require(path.is_relative_to(folder.resolve() / "sources") and path.is_file(),
            f"{key}: missing or external snapshot {name}")
    if path not in snapshots:
        snapshots[path] = path.read_text(encoding="utf-8-sig").splitlines()
    source = snapshots[path]
    bounds = anchor["lines"]
    require(isinstance(bounds, list) and len(bounds) == 2 and
            all(type(n) is int for n in bounds) and 1 <= bounds[0] <= bounds[1] <= len(source),
            f"{key}: invalid snapshot lines {bounds!r}")
    require(nonempty(anchor["quote"]), f"{key}: empty source quote")
    # Tolerate PDF line wrapping. Preserve case, signs, decimals and Unicode symbols.
    excerpt = " ".join(" ".join(source[bounds[0]-1:bounds[1]]).split())
    require(" ".join(anchor["quote"].split()) in excerpt,
            f"{key}: quote not found at {name} lines {bounds[0]}–{bounds[1]}")

def validate(data, folder):
    fields(data, "schema paper evidence nodes edges", ("inventory", "lead", "output_language"))
    require(type(data["schema"]) is int and data["schema"] == 1, "Unsupported schema")
    paper = data["paper"]
    fields(paper, "key title citation source version access coverage", ("language", "original_language"))
    require(all(nonempty(val) for val in paper.values()), "Incomplete paper metadata")
    if "output_language" in data:
        require(nonempty(data["output_language"]), "Provide a nonempty output language")
    access = paper["access"]
    choice(access, ACCESS, "access")
    ev = unique_items(data["evidence"], "E")
    nodes = unique_items(data["nodes"], "N")
    snapshots = {}
    for item in ev.values():
        fields(item, "id kind at note", ("anchor",))
        choice(item["kind"], EVIDENCE, "source type")
        require(all(nonempty(item[k]) for k in ("at", "note")), "Missing source location or note")
        if "anchor" in item:
            check_anchor(item, folder, snapshots)
        if access == "abstract":
            choice(item["kind"], {"abstract","metadata"}, "abstract-only source type")
        if access == "metadata":
            choice(item["kind"], {"metadata"}, "metadata-only source type")
    for node in nodes.values():
        fields(node, "id kind text status evidence", ("details", "asset", "view"))
        choice(node["kind"], KINDS, "node type")
        require(nonempty(node["text"]), "Empty node")
        seen = links(node, ev)
        details = node.get("details", {})
        require(isinstance(details, dict) and all(nonempty(k) and nonempty(v) for k,v in details.items()),
                "Details must map labels to nonempty text")
        if node["kind"] in ("figure", "table"):
            view = node.get("view")
            choice(view, VIEWS, "figure/table access")
            if view == "inspected":
                usable = {"visual"} if node["kind"] == "figure" else {"visual", "table"}
                require(bool(seen & usable), "Inspected figure/table needs direct visual or table evidence")
        else:
            require("view" not in node and "asset" not in node, "Unexpected visual attachment")
        if "asset" in node:
            name = node["asset"]
            require(node.get("view") == "inspected" and nonempty(name), "Invalid visual attachment")
            path = Path(name.replace("\\", "/"))
            require(not path.is_absolute() and path.parts[:1] == ("figures",) and ".." not in path.parts,
                    "Use a relative path under figures/")
            asset = (folder / path).resolve()
            require(asset.is_relative_to(folder.resolve()) and asset.is_file(), f"Missing local asset: {name}")
    require(isinstance(data["edges"], list), "Expected a list of edges")
    for edge in data["edges"]:
        fields(edge, "from to relation why status evidence")
        for end in ("from","to"):
            require(nonempty(edge[end]) and edge[end] in nodes, f"Unknown endpoint: {edge[end]!r}")
        require(edge["from"] != edge["to"], "Use distinct endpoints")
        require(nonempty(edge["why"]) and nonempty(edge["relation"]), "Missing relation or rationale")
        links(edge, ev)
    inventory = data.get("inventory", [])
    require(isinstance(inventory, list) and all(nonempty(row) for row in inventory), "Invalid inventory")
    lead = data.get("lead", [])
    require(isinstance(lead, list) and all(nonempty(key) and key in nodes for key in lead), "Invalid lead IDs")

ACCESS_LABEL = {"full": "Full text", "partial": "Partial text", "abstract": "Abstract", "metadata": "Metadata"}
STATUS_LABEL = {"reported": "Reported by the authors", "reconstructed": "Reader inference", "open": "Open question"}
VIEW_LABEL = {"inspected": "Figure or table inspected", "text-only": "Text description only",
              "unavailable": "Figure or table unavailable"}

# English keys also form the template for additional output languages.
ZH_LABELS = {
    "Reading version": "读本", "Coverage": "覆盖范围", "Main findings": "主要判断",
    "Figure and table inventory": "图表目录", "Figures and tables": "关键图表",
    "Methods": "关键方法", "Questions, results and limits": "问题、结果与边界",
    "Argument and evidence": "研究思路", "Source evidence": "原文证据",
    "No source located": "暂无可定位证据",
    **{ACCESS_LABEL[k]: v for k, v in ACCESS.items()},
    **{STATUS_LABEL[k]: v for k, v in STATUS.items()},
    **{VIEW_LABEL[k]: v for k, v in VIEWS.items()},
    **{k.title(): v for k, v in KINDS.items()}
}
def output_language(data):
    """Resolve the essay language without inferring it from quoted or note text."""
    paper = data["paper"]
    return data.get("output_language") or paper.get("language") or paper.get("original_language") or "en"


def markdown_labels(data, translations):
    if translations is not None:
        require(isinstance(translations, dict) and ZH_LABELS.keys() <= translations.keys()
                and all(nonempty(v) for v in translations.values()), "Incomplete Markdown label translations")
        return translations.__getitem__
    language = output_language(data)
    primary = language.lower().split("-")[0]
    # English layout words are the safe fallback when no built-in label set exists.
    return ZH_LABELS.__getitem__ if primary == "zh" else str

def md(data, translations=None):
    paper = data["paper"]
    nodes = {n["id"]:n for n in data["nodes"]}
    label = markdown_labels(data, translations)
    def jump(key):
        return f'[{key}](#{key.lower()})'

    def ref(item):
        return ", ".join(jump(key) for key in item["evidence"]) or label("No source located")
    def info(item):
        return f'{label(STATUS_LABEL[item["status"]])} · {ref(item)}'
    out = [f'# {paper["title"]}', "", paper["citation"], "", paper["source"], "",
           f'**{label("Reading version")}** {paper["version"]} · {label(ACCESS_LABEL[paper["access"]])} · {paper["key"]}', "",
           f'**{label("Coverage")}** {paper["coverage"]}', ""]
    if data.get("lead"):
        out += ["## " + label("Main findings"), ""]
        for key in data["lead"]:
            n = nodes[key]
            out += [f'- {n["text"]} ({jump(key)} · {info(n)})']
        out += [""]
    if data.get("inventory"):
        out += ["## " + label("Figure and table inventory"), "", *["- "+row for row in data["inventory"]], ""]
    sections = [(label("Figures and tables"), ("figure","table")), (label("Methods"), ("method",)),
                (label("Questions, results and limits"), ("question","premise","result","claim","assessment"))]
    for title, kinds in sections:
        group = [n for n in nodes.values() if n["kind"] in kinds]
        if not group:
            continue
        out += ["## "+title, ""]
        for n in group:
            out += [f'<a id="{n["id"].lower()}"></a>', "", f'### {n["id"]} · {label(n["kind"].title())}',
                    "", n["text"], "", info(n), ""]
            if "view" in n:
                out += [label(VIEW_LABEL[n["view"]]), ""]
            if "asset" in n:
                link = quote(n["asset"].replace("\\", "/"), safe="/")
                out += [f'![{n["id"]}](<{link}>)', ""]
            for detail, value in n.get("details", {}).items():
                out += [f'**{detail}** {value}', ""]
    if data["edges"]:
        out += ["## " + label("Argument and evidence"), ""]
        for e in data["edges"]:
            src, dst = nodes[e["from"]], nodes[e["to"]]
            out += [f'- **{e["relation"]}** {jump(src["id"])} {src["text"]} → {jump(dst["id"])} {dst["text"]}',
                    f'  {e["why"]} ({info(e)})', ""]
        out += [""]
    if data["evidence"]:
        out += ["## " + label("Source evidence"), ""]
        for e in data["evidence"]:
            line = f'- <a id="{e["id"].lower()}"></a>**{e["id"]}** {e["at"]} {e["note"]}'
            if "anchor" in e:
                anchor = e["anchor"]
                first, last = anchor["lines"]
                link = quote(anchor["file"], safe="/")
                line += f' ([L{first}–{last}]({link}))'
            out.append(line)
    return "\n".join(out).rstrip()

def distinct_pairs(pairs):
    result = {}
    for key, val in pairs:
        require(key not in result, f"Duplicate JSON field: {key}")
        result[key] = val
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--markdown", nargs="?", const="-", metavar="NOTE.md",
                        help="print Markdown or create a new UTF-8 note beside the record")
    parser.add_argument("--labels", type=Path, help="JSON mapping English layout labels to the output language")
    args = parser.parse_args()
    try:
        data = json.loads(args.record.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_pairs)
        validate(data, args.record.parent)
        labels = json.loads(args.labels.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_pairs) if args.labels else None
        output = md(data, labels) if args.markdown is not None else "Record structure and local references verified."
        if args.markdown not in (None, "-"):
            note = Path(args.markdown)
            require(note.suffix.lower() == ".md" and note.resolve().parent == args.record.resolve().parent,
                    "Choose a new .md file beside the paper record to preserve relative links")
            with note.open("x", encoding="utf-8") as stream:
                stream.write(output + "\n")
            return 0
    except (OSError, ValueError) as error:
        print(f"Invalid paper record: {error}", file=sys.stderr)
        return 1
    print(output)
    return 0

if __name__ == "__main__":
    sys.exit(main())
