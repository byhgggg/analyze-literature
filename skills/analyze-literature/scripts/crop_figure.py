"""Crop a physical PDF page and record enough information to verify the PNG."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def render(pdf, number, bounds, dpi):
    try:
        import pymupdf
    except ImportError as error:
        raise ValueError("Install PyMuPDF to render or verify the original page crop.") from error

    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        if not 1 <= number <= len(doc):
            raise ValueError("Page outside document.")
        page = doc[number - 1]
        rect = page.rect
        left, top, right, bottom = bounds
        clip = pymupdf.Rect(rect.x0 + left * rect.width, rect.y0 + top * rect.height,
                            rect.x0 + right * rect.width, rect.y0 + bottom * rect.height)
        return page.get_pixmap(clip=clip, dpi=dpi, alpha=False).tobytes("png")


def manifest_path(png):
    return Path(str(png) + ".json")


def check_record(record, pdf, image):
    """Check the source bytes, existing PNG, and a fresh rendering."""
    if not isinstance(record, dict) or not {"physical_page", "bounds", "dpi", "source_pdf",
                                          "source_sha256", "image_sha256"} <= record.keys():
        raise ValueError("Incomplete crop record")
    bounds = record["bounds"]
    if not (isinstance(bounds, list) and len(bounds) == 4
            and all(type(value) in (int, float) for value in bounds)
            and 0 <= bounds[0] < bounds[2] <= 1 and 0 <= bounds[1] < bounds[3] <= 1
            and type(record["physical_page"]) is int and record["physical_page"] > 0
            and type(record["dpi"]) is int and 36 <= record["dpi"] <= 600):
        raise ValueError("Invalid crop page, bounds, or DPI")
    source_bytes = pdf.read_bytes()
    if sha256(source_bytes) != record["source_sha256"]:
        raise ValueError("Original PDF SHA-256 differs from crop record")
    if sha256(image.read_bytes()) != record["image_sha256"]:
        raise ValueError("PNG SHA-256 differs from crop record")
    if sha256(render(source_bytes, record["physical_page"], bounds, record["dpi"])) != record["image_sha256"]:
        raise ValueError("Re-rendered page differs from recorded PNG")


def verify(argv):
    parser = argparse.ArgumentParser(description="Verify a crop against its original PDF and recorded image hash.")
    parser.add_argument("image", type=Path)
    parser.add_argument("--pdf", type=Path, help="Use this copy of the original PDF if it moved")
    args = parser.parse_args(argv)
    try:
        record = json.loads(manifest_path(args.image).read_text(encoding="utf-8"))
        pdf = args.pdf or args.image.parent / record["source_pdf"]
        check_record(record, pdf, args.image)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error))
    print("Verified PDF, physical page, crop, and PNG SHA-256")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "verify":
        return verify(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("page", type=int, help="1-based page")
    parser.add_argument("bounds", type=float, nargs=4, metavar="BOUND")
    parser.add_argument("output", type=Path)
    parser.add_argument("--dpi", type=int, default=180)
    args = parser.parse_args(argv)
    left, top, right, bottom = args.bounds
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        parser.error("Use fractions from 0 to 1 with left < right and top < bottom.")
    if not 36 <= args.dpi <= 600:
        parser.error("Choose a DPI between 36 and 600.")
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a PNG output filename.")
    try:
        import pymupdf
    except ImportError:
        parser.error("This helper needs PyMuPDF. Use another PDF renderer or a source link.")
    try:
        if args.output.exists() or manifest_path(args.output).exists():
            raise FileExistsError("Output PNG or crop record already exists")
        source_bytes = args.pdf.read_bytes()
        source_hash = sha256(source_bytes)
        encoded = render(source_bytes, args.page, args.bounds, args.dpi)
        try:
            source = Path(os.path.relpath(args.pdf.resolve(), args.output.parent.resolve())).as_posix()
        except ValueError:  # Different Windows drives: allow --pdf when verifying.
            source = args.pdf.name
        record = {
            "source_pdf": source,
            "source_sha256": source_hash,
            "physical_page": args.page,
            "bounds": args.bounds,
            "dpi": args.dpi,
            "image_sha256": sha256(encoded),
            "renderer": "PyMuPDF " + pymupdf.VersionBind,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with ExitStack() as rollback:
            with args.output.open("xb") as stream:
                rollback.callback(args.output.unlink, missing_ok=True)
                stream.write(encoded)
            receipt = manifest_path(args.output)
            with receipt.open("x", encoding="utf-8") as stream:
                rollback.callback(receipt.unlink, missing_ok=True)
                json.dump(record, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            rollback.pop_all()
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))

if __name__ == "__main__":
    main()
