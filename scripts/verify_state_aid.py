#!/usr/bin/env python3
"""
Check that every quote in data/state_aid_programs.csv is really on its official state agency page.

    python scripts/verify_state_aid.py            # report
    python scripts/verify_state_aid.py --update   # also fill the verification column for rows that pass

Each award_quote (several quotes are separated by " || ") is looked for in source_url and each
deadline_quote in deadline_source_url (or source_url). Pages are downloaded as data with a generic
research user agent and reduced to text (HTML with backend/deadline_extract.html_to_blocks; PDFs with
pypdf when installed, or macOS PDFKit); nothing in them is executed. Whitespace and case are ignored
when comparing. Every dollar amount and date in award_amount and application_deadline must also
appear in a quote; rows that break this are reported.
"""

import argparse
import csv
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from deadline_extract import html_to_blocks, page_text  # noqa: E402
from load_state_aid import unquoted_numbers  # noqa: E402

CSV_PATH = ROOT_DIR / "data" / "state_aid_programs.csv"
USER_AGENT = "ResearchDataClient/1.0 (education data research)"
PDFKIT_JS = ("ObjC.import('PDFKit'); function run(a){var d=$.PDFDocument.alloc.initWithURL("
             "$.NSURL.fileURLWithPath(a[0])); return d.string.js;}")


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split()).lower()


def pdf_text(data: bytes) -> str | None:
    try:
        import io

        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    except ImportError:
        pass
    if sys.platform != "darwin":
        return None
    with tempfile.TemporaryDirectory() as tmp:
        pdf, js = Path(tmp) / "page.pdf", Path(tmp) / "pdf.js"
        pdf.write_bytes(data)
        js.write_text(PDFKIT_JS)
        out = subprocess.run(["osascript", "-l", "JavaScript", str(js), str(pdf)], capture_output=True, text=True)
        return out.stdout or None


def fetch_text(url: str) -> str | None:
    import requests

    r = requests.get(url, timeout=60, headers={"User-Agent": USER_AGENT})
    if r.status_code != 200:
        return None
    if r.content[:4] == b"%PDF" or "pdf" in r.headers.get("content-type", ""):
        return pdf_text(r.content)
    return page_text(html_to_blocks(r.text))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args(argv)
    rows = list(csv.DictReader(CSV_PATH.open(newline="", encoding="utf-8")))
    cache: dict[str, str | None] = {}
    failures = 0
    for row in rows:
        checks = [(row["award_quote"], row["source_url"]),
                  (row["deadline_quote"], row["deadline_source_url"] or row["source_url"])]
        results = []
        for quote, url in checks:
            if not quote:
                continue
            if url not in cache:
                try:
                    cache[url] = fetch_text(url)
                except Exception as error:  # report network problems, keep going
                    print(f"  could not fetch {url}: {error}")
                    cache[url] = None
                time.sleep(1)
            text = cache[url]
            results += [text is not None and norm(part) in norm(text) for part in quote.split(" || ")]
        loose = unquoted_numbers(row)
        status = "no quotes" if not results else ("ok" if all(results) else "QUOTE NOT FOUND")
        if loose:
            status += f"; numbers without a quote: {', '.join(loose)}"
        if "NOT FOUND" in status or loose:
            failures += 1
        print(f"{row['state']} {row['program_name']}: {status}")
        if args.update and results and all(results) and not loose:
            row["verification"] = f"quotes found on the official page by scripts/verify_state_aid.py on {date.today()}"
    if args.update:
        with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
    print(f"{failures} row(s) need attention")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
