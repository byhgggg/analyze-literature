"""Find quotes on physical PDF pages and cross-check a package's measurement evidence."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from paper_package import load_research, read_json
from paper_record import fields, nonempty, require


def pdf_pages(path, allow_manual=False):
    require(path.is_file() and path.suffix.lower() == ".pdf", f"Expected a local PDF: {path}")
    try:
        import pymupdf
    except ImportError:
        try:
            from pypdf import PdfReader
        except ImportError:
            if allow_manual:
                return None
            raise ValueError("PDF text checks require PyMuPDF or pypdf. Inspect the physical pages manually "
                             "if neither library is available.") from None
        with path.open("rb") as stream:
            return [page.extract_text() or "" for page in PdfReader(stream).pages]
    with pymupdf.open(path) as document:
        return [page.get_text() for page in document]


LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})


def text_forms(text):
    text = text.translate(LIGATURES)
    # Keep a literal reading as well, since a hyphen at a line end can be intentional.
    joined = re.sub(r"(?<=[A-Za-z])[-\u00ad][ \t]*\r?\n[ \t]*(?=[A-Za-z])", "", text)
    return tuple(dict.fromkeys(" ".join(t.split()) for t in (text, joined)))


def page_hits(pages, quote):
    require(nonempty(quote), "Supply a nonempty passage from the physical PDF")
    forms = text_forms(quote)
    patterns = []
    for form in forms:
        # A bare positive magnitude must not match the tail of a signed value or another number.
        left = r"(?<![0-9.+−–-])" if form[0].isdigit() else ""
        right = r"(?![0-9]|\.[0-9])" if form[-1].isdigit() else ""
        patterns.append(re.compile(left + re.escape(form) + right))
    for number, page_forms in enumerate(pages, 1):
        for form in page_forms:
            hit = next((m for pattern in patterns if (m := pattern.search(form))), None)
            if hit:
                start = max(0, hit.start() - 75)
                end = min(len(form), hit.end() + 75)
                yield number, form[start:end].strip()
                break


def matches(pages, quote):
    return [page for page, _ in page_hits(pages, quote)]


NUMBERS = r"\d+(?:\s*(?:[–—~～至到-]|[、,，])\s*\d+)*"
ZH_PAGE = rf"第\s*(?P<zh>{NUMBERS})\s*页"
EN_PAGE = rf"\b(?:pp?\.|pages?)\s*(?P<en>{NUMBERS})\b"


def page_intervals(locator):
    # When both file pages and journal page labels are present, use only the file-page part.
    if re.search(r"\bPDF\b|PDF(?=第)", locator, re.I):
        chunks = re.split(r"\bPDF\b|PDF(?=第)", locator, flags=re.I)[1:]
    else:
        chunks = [locator]
    for chunk in chunks:
        physical = re.split(r"\b(?:journal|printed)\b|印刷页|期刊页", chunk, flags=re.I)[0]
        for match in re.finditer(ZH_PAGE + "|" + EN_PAGE, physical, re.I):
            for interval in re.split(r"[、,，]", match["zh"] or match["en"]):
                bounds = [int(n) for n in re.findall(r"\d+", interval)]
                yield bounds[0], bounds[-1]


def has_local_page(item):
    locator = item["at"]
    local = re.search(r"\bPDF\b|PDF(?=第)", locator, re.I)
    cited_elsewhere = re.search(r"\b(?:external|ref(?:erence)?s?)\b|外部|参考文献|被引文献", locator, re.I)
    if not local and (cited_elsewhere or item["kind"] == "metadata"):
        return False
    return any(page_intervals(locator))


def locations(numbers):
    return ", ".join(f"p. {n}" for n in numbers) or "no text hit"


def external_page_count(pdf):
    binary = shutil.which("pdfinfo")
    if binary:
        try:
            info = subprocess.run([binary, str(pdf)], capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return None
        hit = re.search(rb"^Pages:\s*(\d+)\s*$", info.stdout, re.M)
        if info.returncode == 0 and hit:
            return int(hit[1])
    return None


def contextual_quote(quote):
    # An isolated number can hit a page footer, an axis tick or an unrelated row.
    # Numeric table rows are legitimate even when their labels are on an adjacent line.
    return nonempty(quote) and (any(c.isalpha() for c in quote) or
                                len(re.findall(r"(?<!\S)[+-]?\d+(?:\.\d+)?(?:\(\d+\))?(?!\S)", quote)) >= 2)


def match_one_page(pages, passage, page, eid):
    found = matches(pages, passage)
    require(page in found, f"{eid}: quote absent on physical p. {page}; actual hits: {locations(found)}. "
            "Use page PDF PAGE to copy native text; inspect the rendered page for graphics or scans.")
    require(len(found) == 1, f"{eid}: quote occurs on multiple physical pages ({locations(found)}). "
            "Extend the quote with distinguishing table or sentence context.")


def check_rows(pdf, evidence_rows, measurements, proofs, *, publishing=False):
    require(isinstance(proofs, list), "Proofs must be an array of evidence, page and quote or visual objects")
    texts = pdf_pages(pdf, allow_manual=True)
    pages = [text_forms(text) for text in texts] if texts is not None else None
    count = len(pages) if pages is not None else external_page_count(pdf)
    if pages is None:
        count_note = f"page count checked with pdfinfo ({count})" if count is not None else "no automated page-count check"
        print(f"MANUAL backend: no PDF text search; {count_note}.")
    evidence = {e["id"]: e for e in evidence_rows}
    users = {eid: {m["id"] for m in measurements if eid in m["evidence"]} for eid in evidence}
    coverage = {m["id"]: [] for m in measurements}
    located = set()
    issues = []
    for position, proof in enumerate(proofs, 1):
        try:
            fields(proof, "evidence page", ("quote", "visual", "measurement", "context"))
            require(("quote" in proof) != ("visual" in proof), "Supply exactly one of quote or visual")
            require("context" not in proof or "visual" in proof, "Provide context together with a visual observation")
            eid, page = proof["evidence"], proof["page"]
            require(nonempty(eid) and eid in evidence, f"Unknown evidence: {eid!r}")
            require(type(page) is int and page >= 1 and (count is None or page <= count),
                    f"{eid}: invalid physical PDF page: {page!r} (page count {count})")
            owners = users[eid]
            if "measurement" in proof:
                mid = proof["measurement"]
                require(nonempty(mid) and mid in owners, f"{eid}: unknown or unrelated measurement: {mid!r}")
                owners = {mid}
            elif publishing:
                require(len(owners) <= 1, f"{eid}: shared by {', '.join(sorted(owners))}; give each proof a measurement ID")
            if "visual" in proof:
                detail = proof["visual"]
                require(nonempty(detail), f"{eid}: describe the actual figure, table, object or value inspected")
                searchable = pages is not None and any(contextual_quote(t) for t in pages[page-1])
                require(not searchable or
                        evidence[eid]["kind"] in {"visual", "table", "caption", "equation"},
                        f"{eid}: use a text quote for this searchable text evidence")
                if searchable and (publishing or "context" in proof):
                    context = proof.get("context")
                    require(contextual_quote(context), f"{eid}: on a searchable page, give distinctive source text "
                            "in context (a caption, column heading or nearby sentence)")
                    match_one_page(pages, context, page, eid)
                    mode = "MANUAL visual, context matched"
                    detail += f" | page context: {context}"
                elif searchable:
                    mode = "MANUAL visual, legacy unchecked context"
                else:
                    reason = "no PDF text search" if pages is None else "no usable page text"
                    mode = "MANUAL visual, " + reason
            else:
                detail = proof["quote"]
                require(pages is not None, f"{eid}: no PDF text search is available. Visually inspect the PDF, then "
                        "supply a visual description of the page, object and result in place of quote.")
                require(not publishing or contextual_quote(detail), f"{eid}: extend the number with its row or sentence context")
                match_one_page(pages, detail, page, eid)
                mode = "TEXT hit"
            at = evidence[eid]["at"]
            require(any(low <= page <= high for low, high in page_intervals(at)),
                    f"{eid}: physical p. {page} is absent from evidence locator {at!r}")
            located.add(eid)
            print(f"{mode} | {eid} | PDF p. {page} | {detail}")
            for mid in owners:
                coverage[mid].append((eid, page, mode))
        except ValueError as error:
            issues.append(f"Proof {position}: {error}")
    for row in measurements:
        covered = coverage[row["id"]]
        if not covered:
            issues.append(f"{row['id']}: no passing physical-page proof for {', '.join(row['evidence'])}")
        for eid, page, mode in covered:
            print(f"{row['id']} | locator coverage | {eid} | PDF p. {page} | {mode}")
    if publishing and measurements:
        for eid, item in evidence.items():
            if eid not in located and has_local_page(item):
                issues.append(f"{eid}: no passing proof for claimed PDF locator {item['at']!r}")
    require(not issues, "\n".join(issues))
    print(f"PDF locator check passed for {len(proofs)} proof(s), {len(measurements)} measurement(s). "
          "Check numerical meaning, table columns and uncertainties on the original pages.")


def verify(folder, proof_file, publishing=False):
    manifest = folder / "package.json"
    record, measurements = load_research(manifest)
    pdf = folder / read_json(manifest)["original"]["path"]
    if not publishing:
        print("Compatibility check. Use --publication to test all current authoring requirements.")
    check_rows(pdf, record["evidence"], measurements, read_json(proof_file), publishing=publishing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    page = commands.add_parser("page", help="show the checker's native text, one JSON-quoted line at a time")
    page.add_argument("pdf", type=Path)
    page.add_argument("number", type=int, metavar="PAGE", help="one-based physical page")
    find = commands.add_parser("find", help="list every one-based PDF file page containing the quote")
    find.add_argument("pdf", type=Path)
    find.add_argument("quote")
    check = commands.add_parser("check", help="verify original-page quotes and explicit measurement coverage")
    check.add_argument("package", type=Path)
    check.add_argument("proofs", nargs="?", type=Path, help="defaults to the package's data/page-proofs.json")
    check.add_argument("--publication", action="store_true", help="apply current authoring checks to this package")
    args = parser.parse_args()
    try:
        if args.command == "check":
            verify(args.package, args.proofs or args.package / "data/page-proofs.json", args.publication)
        elif args.command == "page":
            pages = pdf_pages(args.pdf)
            require(1 <= args.number <= len(pages), f"Choose a physical page from 1 to {len(pages)}")
            print(f"PDF p. {args.number}/{len(pages)} | native text | line number, JSON string")
            lines = pages[args.number - 1].splitlines()
            if not any(line.strip() for line in lines):
                print("No native text on this page. Inspect the rendered PDF for a visual observation.")
            for number, line in enumerate(lines, 1):
                print(f"{number:04d}\t{json.dumps(line, ensure_ascii=False)}")
        else:
            hits = list(page_hits([text_forms(t) for t in pdf_pages(args.pdf)], args.quote))
            require(hits, "Quote not found. Use page PDF PAGE to copy the original text layer, including "
                    "signs and digit spacing. Inspect the rendered page for figures or scans.")
            for number, surrounding in hits:
                print(f"PDF p. {number} | context: {json.dumps(surrounding, ensure_ascii=False)}")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"PDF evidence error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
