"""Audit the indexed curriculum PDF and text pairs using PDFium."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def audit(root):
    root = root.resolve()
    index = root / "index.json"
    raw = index.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Expected an array of indexed sources")
    counts = Counter()
    paths = set()
    keys = set()
    report = []
    for row in rows:
        year, number = row["year"], row["index"]
        key = (year, number)
        if (year not in (2024, 2025) or type(year) is not int
                or not isinstance(number, str) or not re.fullmatch(r"[0-9]{2}", number)
                or not isinstance(row["title"], str) or not row["title"].strip()
                or any(type(row[f]) is not int or row[f] <= 0 for f in ("pages", "chars"))
                or key in keys):
            raise ValueError(f"Invalid or duplicate index entry: {key}")
        keys.add(key)
        counts[year] += 1
        entry = dict(row, issues=[], table_layout="UNKNOWN")
        report.append(entry)
        for field, prefix, suffix in (("pdf", str(year), ".pdf"), ("text", f"text/{year}", ".txt")):
            relative = Path(row[field])
            path = (root / relative).resolve()
            if (relative.parent.as_posix() != prefix or relative.suffix != suffix
                    or not relative.name.startswith(number + "_")
                    or not path.is_relative_to(root) or path in paths):
                raise ValueError(f"Invalid or duplicate path: {relative}")
            paths.add(path)
            if not path.is_file():
                entry["issues"].append(f"missing_{field}")
            elif not path.stat().st_size:
                entry["issues"].append(f"empty_{field}")
            else:
                entry[field + "_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        pdf, txt = root / row["pdf"], root / row["text"]
        text = None
        if "text_sha256" in entry:
            try:
                text = txt.read_text(encoding="utf-8")
            except UnicodeError:
                entry["issues"].append("invalid_text_encoding")
            else:
                entry["actual_chars"] = len(text)
                if len(text) != row["chars"] or not text.strip():
                    entry["issues"].append("text_length_or_empty")
        if "pdf_sha256" not in entry:
            continue
        import pypdfium2 as pdfium

        try:
            with pdfium.PdfDocument(pdf) as document:
                pages = []
                for page in document:
                    textpage = page.get_textpage()
                    try:
                        pages.append(textpage.get_text_range())
                    finally:
                        textpage.close()
                        page.close()
        except (pdfium.PdfiumError, UnicodeError) as exc:
            entry["issues"].append(f"pdf_extraction_failed: {exc}")
            continue
        entry["actual_pages"] = len(pages)
        if len(pages) != row["pages"]:
            entry["issues"].append("page_count")
        entry["no_text_pages"] = [i for i, page in enumerate(pages, 1) if not page.strip()]
        if entry["no_text_pages"]:
            entry["issues"].append("blank_or_image_pages_need_review")
        if text is None:
            continue
        compact = re.sub(r"\s+", "", text)
        extracted_compact = re.sub(r"\s+", "", "".join(pages))
        entry["text_match"] = "PASS" if compact == extracted_compact else "UNKNOWN"
        if entry["text_match"] == "UNKNOWN":
            entry["issues"].append("text_diff_needs_review")
    if counts != {2024: 22, 2025: 23}:
        raise ValueError(f"Unexpected cohort distribution: {dict(counts)}")
    if {p.resolve() for p in root.rglob("*") if p.is_file() and p.suffix in {".pdf", ".txt"}} - paths:
        raise ValueError("Unindexed PDF or text files on disk")
    return {"index_sha256": hashlib.sha256(raw).hexdigest(), "counts": dict(counts), "files": report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(audit(args.source), ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
