"""Step 2: download the latest CDS (and a 2024-25 or 2023-24 CDS for the federal check) into WORKDIR/dl/<id>/<year>/.
Files are only read as data (PDF/XLSX magic bytes checked), never executed. Run with python -I.
Usage: python -I fetch.py WORKDIR [ids...]    |    python -I fetch.py WORKDIR VERIFY"""

import json
import re
import sys
import os
import subprocess
import concurrent.futures as cf
from urllib.parse import urlparse
import requests

SP = sys.argv[1]
only = set(sys.argv[2:])
UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
}
disc = json.load(open(f"{SP}/discovered.json"))
BAD = re.compile(
    r"definition|changes|profile|factbook|fact[-_ ]?book|ipeds|template|instruction|glossary|summary|brochure|viewbook|dashboard|a1\b|presentation",
    re.I,
)
SECTION_OK = re.compile(
    r"(^|[^a-z])(c|d|h)(\.pdf|\.xlsx|$)|section[-_ %20]*[cdh]\b|admission|financial|transfer|cds", re.I
)


def kind(b):
    if b[:4] == b"%PDF":
        return "pdf"
    if b[:2] == b"PK":
        return "xlsx"
    if b[:4] == b"\xd0\xcf\x11\xe0":
        return "xls"
    return None


def fetch(u, dest):
    try:
        r = requests.get(u, headers=UA, timeout=60, stream=True)
        if r.status_code != 200:
            return None, f"http {r.status_code}"
        data = b""
        for chunk in r.iter_content(1 << 16):
            data += chunk
            if len(data) > 40_000_000:
                return None, "too big"
        k = kind(data)
        if not k:
            return None, "not a pdf/xlsx"
        host = urlparse(r.url).netloc.lower()
        path = f"{dest}.{k}"
        open(path, "wb").write(data)
        return {"path": path, "final_url": r.url, "final_host": host, "bytes": len(data)}, None
    except Exception as e:
        return None, type(e).__name__


def text_of(path):
    try:
        out = subprocess.run(
            [sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "totext.py"), path],
            capture_output=True,
            timeout=180,
            text=True,
        )
        return out.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def has_c1(paths):
    for p in paths:
        t = p + ".plumber.txt"
        if os.path.exists(t):
            s = open(t, errors="replace").read()
            if (
                re.search(r"first[- ]time,?\s*first[- ]year", s, re.I)
                and re.search(r"applied|applicants", s, re.I)
                and re.search(r"admitted", s, re.I)
            ):
                return True
    return False


def year_files(files):
    good = [f for f in files if not BAD.search(f["url"] + " " + f["label"])]
    if len(good) > 3:  # split by section: keep the C, D, H parts
        sec = [f for f in good if SECTION_OK.search(f["url"].rsplit("/", 1)[-1] + " " + f["label"])]
        good = sec or good
    return good[:8]


def do(sid):
    r = disc[sid]
    years = sorted((int(y) for y in r["years"]), reverse=True)
    result = {"school_id": sid, "tried": []}
    chosen = None
    for y in years[:3]:
        files = year_files(r["years"][str(y)])
        if not files:
            continue
        d = f"{SP}/dl/{sid}/{y}"
        os.makedirs(d, exist_ok=True)
        got = []
        for i, f in enumerate(files):
            info, err = fetch(f["url"], f"{d}/f{i}")
            if info:
                info.update(url=f["url"], label=f["label"], page=f["page"])
                text_of(info["path"])
                got.append(info)
            else:
                result["tried"].append({"url": f["url"], "err": err})
        if got and has_c1([g["path"] for g in got]):
            chosen = {"year": y, "files": got}
            break
        result["tried"].append({"year": y, "err": "no C1 in files"})
    result["latest"] = chosen
    if chosen and chosen["year"] != 2023 and "2023" in r["years"]:
        files = year_files(r["years"]["2023"])
        d = f"{SP}/dl/{sid}/2023"
        os.makedirs(d, exist_ok=True)
        got = []
        for i, f in enumerate(files):
            info, err = fetch(f["url"], f"{d}/f{i}")
            if info:
                info.update(url=f["url"], label=f["label"])
                text_of(info["path"])
                got.append(info)
        result["y2023"] = {"year": 2023, "files": got} if got and has_c1([g["path"] for g in got]) else None
    return sid, result


def verify(sid):
    r = disc[sid]
    v = out.get(sid, {})
    c = v.get("latest")
    if not c or c["year"] <= 2024 or "2024" not in r["years"]:
        return sid, None
    files = year_files(r["years"]["2024"])
    d = f"{SP}/dl/{sid}/2024"
    os.makedirs(d, exist_ok=True)
    got = []
    for i, f in enumerate(files):
        info, err = fetch(f["url"], f"{d}/f{i}")
        if info:
            info.update(url=f["url"], label=f["label"])
            text_of(info["path"])
            got.append(info)
    return sid, ({"year": 2024, "files": got} if got and has_c1([g["path"] for g in got]) else None)


if only == {"VERIFY"}:
    out = json.load(open(f"{SP}/fetched.json"))
    with cf.ThreadPoolExecutor(12) as ex:
        for sid, res in ex.map(verify, list(out)):
            if res:
                out[sid]["y2024"] = res
    json.dump(out, open(f"{SP}/fetched.json", "w"), indent=1)
    print("2024 files:", sum(1 for v in out.values() if v.get("y2024")))
    sys.exit(0)
ids = [k for k, v in disc.items() if v["years"] and (not only or k in only)]
out = {}
if os.path.exists(f"{SP}/fetched.json"):
    out = json.load(open(f"{SP}/fetched.json"))
with cf.ThreadPoolExecutor(12) as ex:
    for sid, res in ex.map(do, ids):
        out[sid] = res
json.dump(out, open(f"{SP}/fetched.json", "w"), indent=1)
ok = [v for v in out.values() if v.get("latest")]
print("fetched", len(ids), "with valid CDS:", len(ok), "with 2023 file:", sum(1 for v in ok if v.get("y2023")))
