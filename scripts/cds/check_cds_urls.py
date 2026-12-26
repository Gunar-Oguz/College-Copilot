#!/usr/bin/env python3
"""
Re-check the Common Data Set sources behind data/cds_admissions.csv (run once a year, or monthly
from November to March when colleges post the new year's CDS).

For every school it
  1. downloads the source file and checks that it is still a PDF/Excel file on the college's .edu site;
  2. reads the linking page (source_page) and reports any link to a newer CDS year than the one loaded.

It changes nothing: it prints a report (and writes it as CSV with --out). Schools with a newer CDS
should go through the extraction pipeline again (docs/data/COMMON_DATA_SET.md, "Refresh").
Downloaded files are only inspected (first bytes), never opened or executed.

    python scripts/cds/check_cds_urls.py [--out logs/cds_url_check.csv] [--limit 20]
"""

import argparse
import csv
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = ROOT / "data" / "cds_admissions.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CollegeCopilot data check)"}
YEAR = re.compile(r"(?<!\d)(20[12]\d)\s*[-_–/ ]\s*(20[12]\d|[12]\d)(?!\d)")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self._href, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def start_year(text: str) -> int | None:
    """First year of a 'YYYY-YY' or 'YYYY-YYYY' range in text, if the two years are consecutive."""
    best = None
    for a, b in YEAR.findall(text):
        a = int(a)
        b = int(b) if len(b) == 4 else 2000 + int(b)
        if b == a + 1:
            best = max(best or 0, a)
    return best


def is_document(first_bytes: bytes) -> bool:
    return first_bytes[:4] == b"%PDF" or first_bytes[:2] == b"PK" or first_bytes[:4] == b"\xd0\xcf\x11\xe0"


def newer_links(page_html: str, page_url: str, loaded_year: int) -> list[str]:
    parser = Links()
    parser.feed(page_html)
    out = []
    for href, text in parser.links:
        if not href:
            continue
        url = urljoin(page_url, href)
        if not re.search(r"\.(pdf|xlsx?)(\?|$)", url, re.I):
            continue
        year = start_year(text + " " + url.rsplit("/", 1)[-1])
        if year and year > loaded_year and not re.search(r"definition|changes|template", url + text, re.I):
            out.append(url)
    return out


def check(row: dict, session=requests) -> dict:
    result = {
        "school_id": row["school_id"],
        "cds_year": row["cds_year"],
        "source_url": row["source_url"],
        "file_ok": "",
        "newer_cds": "",
    }
    host = urlparse(row["source_url"]).netloc
    if not host.endswith(".edu"):
        result["file_ok"] = "not a .edu host"
        return result
    try:
        with session.get(row["source_url"], headers=HEADERS, timeout=45, stream=True) as response:
            first = next(response.iter_content(8), b"")
            result["file_ok"] = (
                "ok" if response.status_code == 200 and is_document(first) else f"HTTP {response.status_code}"
            )
    except requests.RequestException as error:
        result["file_ok"] = type(error).__name__
    page = row.get("source_page") or ""
    if page.startswith("http"):
        try:
            response = session.get(page, headers=HEADERS, timeout=45)
            if response.ok and "html" in response.headers.get("content-type", ""):
                newer = newer_links(response.text, response.url, int(row["cds_year"][:4]))
                result["newer_cds"] = " ".join(sorted(set(newer))[:3])
        except requests.RequestException:
            pass
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, help="Write the report as CSV here")
    parser.add_argument("--limit", type=int, help="Check only the first N schools")
    args = parser.parse_args(argv)
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))[: args.limit]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(check, rows))
    broken = [r for r in results if r["file_ok"] != "ok"]
    newer = [r for r in results if r["newer_cds"]]
    for r in broken:
        print(f"BROKEN  {r['school_id']} {r['file_ok']}: {r['source_url']}")
    for r in newer:
        print(f"NEWER   {r['school_id']} loaded {r['cds_year']}: {r['newer_cds']}")
    print(f"{len(results)} checked, {len(broken)} broken links, {len(newer)} with a newer CDS posted")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0]) if results else ["school_id"])
            writer.writeheader()
            writer.writerows(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
