"""Step 1 (needs the search results file): find each college's CDS files on its own .edu site.
Usage: python -I discover.py WORKDIR   (reads WORKDIR/schools500.csv and WORKDIR/search.json, writes WORKDIR/discovered.json)
search.json maps school_id -> {"urls": [...]} from a web search restricted to the school's domain
(query "<name> Common Data Set"). Only links on the school's own domain are followed."""

import json
import re
import sys
import csv
import concurrent.futures as cf
from urllib.parse import urljoin, urlparse
from html.parser import HTMLParser
import requests

SP = sys.argv[1]
UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
}
schools = list(csv.DictReader(open(f"{SP}/schools500.csv")))
for s in schools:
    w = re.sub(r"^https?://", "", s["website"]).split("/")[0].lower()
    s["domain"] = re.sub(r"^www\d?\.", "", w)
search = json.load(open(f"{SP}/search.json"))


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self._a = None
        self._t = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._a = dict(attrs).get("href")
            self._t = []

    def handle_data(self, d):
        if self._a is not None:
            self._t.append(d)

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a, " ".join("".join(self._t).split())))
            self._a = None


YEAR_PATTERNS = [
    re.compile(r"(?<!\d)(20[12]\d)\s*[-_–/ ]\s*(20[12]\d)(?!\d)"),
    re.compile(r"(?<!\d)(20[12]\d)\s*[-_–/ ]\s*([12]\d)(?!\d)"),
    re.compile(r"(?<!\d)([12]\d)\s*[-_–]\s*([12]\d)(?!\d)"),
    re.compile(r"(?<![\d])(?:cds|CDS)[_-]?([12]\d)([12]\d)(?!\d)"),
]


def year_of(text):
    best = None
    for p in YEAR_PATTERNS:
        for m in p.finditer(text):
            a, b = m.group(1), m.group(2)
            a = int(a) if len(a) == 4 else 2000 + int(a)
            b = int(b) if len(b) == 4 else 2000 + int(b)
            if b == a + 1 and 2015 <= a <= 2026:
                best = max(best or 0, a)
        if best:
            return best
    return None


def own(host, domain):
    host = (host or "").lower()
    return host == domain or host.endswith("." + domain)


FILE_RE = re.compile(r"\.(pdf|xlsx|xls)(\?|$)", re.I)
CDS_RE = re.compile(r"common[\s_\-%20]*data[\s_\-%20]*set|(^|[^a-z])cds([^a-z]|$)", re.I)


def get(url, timeout=25):
    try:
        r = requests.get(url, headers=UA, timeout=timeout, allow_redirects=True)
        return r
    except Exception:
        return None


def discover(s):
    sid = s["school_id"]
    domain = s["domain"]
    res = search.get(sid, {})
    urls = res.get("urls", [])
    files = {}  # url -> (year, label, page)
    pages_seen = set()

    def consider_file(u, label, page):
        host = urlparse(u).netloc
        if not own(host, domain):
            return
        y = year_of(label + " " + urlparse(u).path.split("/")[-1]) or year_of(u)
        if y is None:
            return
        if not (CDS_RE.search(label) or CDS_RE.search(u) or CDS_RE.search(page_title.get(page, ""))):
            return
        files.setdefault(u, (y, label, page))

    page_title = {}

    def scan(page, depth):
        if page in pages_seen or len(pages_seen) > 8:
            return
        pages_seen.add(page)
        r = get(page)
        if r is None or r.status_code != 200:
            return
        ct = r.headers.get("content-type", "")
        if "html" not in ct:
            return
        if not own(urlparse(r.url).netloc, domain):
            return
        p = Links()
        try:
            p.feed(r.text[:3_000_000])
        except Exception:
            return
        page_title[page] = "common data set" if CDS_RE.search(r.text[:20000]) else ""
        sub = []
        for href, text in p.links:
            if not href or href.startswith(("mailto:", "javascript:", "#")):
                continue
            u = urljoin(r.url, href.strip())
            if FILE_RE.search(u):
                consider_file(u, text, page)
            elif depth > 0 and (CDS_RE.search(text) or CDS_RE.search(u)) and own(urlparse(u).netloc, domain):
                sub.append(u)
        for u in sub[:4]:
            scan(u, depth - 1)

    for u in urls:
        if not own(urlparse(u).netloc, domain):
            continue
        if FILE_RE.search(u):
            if CDS_RE.search(u):
                consider_file(u, "", "search")
        elif CDS_RE.search(u) or "institutional" in u.lower() or "research" in u.lower() or "/ir" in u.lower():
            scan(u, 1)
    by_year = {}
    for u, (y, label, page) in files.items():
        by_year.setdefault(y, []).append({"url": u, "label": label, "page": page})
    return sid, {"years": {str(k): v for k, v in sorted(by_year.items())}, "pages": sorted(pages_seen)}


out = {}
with cf.ThreadPoolExecutor(20) as ex:
    for sid, r in ex.map(discover, schools):
        out[sid] = r
json.dump(out, open(f"{SP}/discovered.json", "w"), indent=1)
have = sum(1 for r in out.values() if r["years"])
latest = {}
for r in out.values():
    if r["years"]:
        y = max(int(k) for k in r["years"])
        latest[y] = latest.get(y, 0) + 1
print("schools with a CDS file:", have, "latest year counts:", sorted(latest.items()))
