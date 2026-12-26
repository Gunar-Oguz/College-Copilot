"""Find PDFs whose C1 lines have no numbers but which carry form-field values, and rebuild their text."""

import json
import re
import sys
import os
import subprocess
import concurrent.futures as cf

SP = sys.argv[1]
fetched = json.load(open(f"{SP}/fetched.json"))
todo = []
for sid, v in fetched.items():
    for tag in ("latest", "y2024", "y2023"):
        c = v.get(tag)
        if not c:
            continue
        for f in c["files"]:
            p = f["path"]
            if not p.endswith(".pdf") or os.path.exists(p + ".words.json"):
                continue
            t = open(p + ".plumber.txt", errors="replace").read()
            lines = [ln for ln in t.splitlines() if re.search(r"first-time,?\s*first-year.*who applied", ln, re.I)]
            if lines and not any(re.search(r"\d[\d,]*\s*$", ln) for ln in lines):
                todo.append(p)


def run(p):
    try:
        r = subprocess.run(
            [sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fillform.py"), p],
            capture_output=True,
            timeout=300,
            text=True,
        )
        return p, r.returncode, r.stderr[-200:]
    except subprocess.TimeoutExpired:
        return p, -1, "timeout"


ok = 0
with cf.ThreadPoolExecutor(8) as ex:
    for p, code, err in ex.map(run, todo):
        ok += code == 0
        if code:
            print("FAIL", p, err)
print("form PDFs rebuilt:", ok, "of", len(todo))
