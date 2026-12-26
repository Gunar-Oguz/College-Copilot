"""For unflattened fillable CDS PDFs: put each form field's value at its position on the page so text
readers can see it. Writes <pdf>.plumber.txt (single-spaced lines), <pdf>.pypdf.txt (layout spacing) and
<pdf>.words.json (word boxes, for the C7 column reader)."""

import sys
import json
import pdfplumber
from pypdf import PdfReader

path = sys.argv[1]
reader = PdfReader(path)


def value_of(obj):
    ft = obj.get("/FT") or (obj.get("/Parent") or {}).get("/FT")
    if ft == "/Btn":
        state = obj.get("/AS")
        return "X" if state not in (None, "/Off", "Off") else None
    v = obj.get("/V")
    if v is None and obj.get("/Parent") is not None:
        v = obj["/Parent"].get_object().get("/V")
    if v is None:
        return None
    v = str(v).strip()
    if not v or v.startswith("/"):
        return None
    return v


pages_words = []
with pdfplumber.open(path) as pdf:
    for i, page in enumerate(pdf.pages[:120]):
        h = float(page.height)
        words = [{"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]} for w in page.extract_words()]
        annots = reader.pages[i].get("/Annots") or []
        for a in annots:
            obj = a.get_object()
            if obj.get("/Subtype") != "/Widget":
                continue
            v = value_of(obj)
            if v is None:
                continue
            x0, y0, x1, y1 = [float(z) for z in obj["/Rect"]]
            top = h - max(y0, y1)
            for j, part in enumerate(v.split()):
                words.append(
                    {
                        "text": part,
                        "x0": min(x0, x1) + 2 + j * 30,
                        "x1": min(x0, x1) + 2 + j * 30 + 5 * len(part),
                        "top": top + max(0, (abs(y1 - y0) - 9) / 2),
                    }
                )
        pages_words.append(words)


def lines_of(words, layout):
    rows = {}
    for w in sorted(words, key=lambda w: w["top"]):
        key = None
        for k in rows:
            if abs(k - w["top"]) <= 3.5:
                key = k
                break
        rows.setdefault(key if key is not None else w["top"], []).append(w)
    out = []
    for k in sorted(rows):
        ws = sorted(rows[k], key=lambda w: w["x0"])
        if layout:
            s = ""
            for w in ws:
                col = int(w["x0"] / 4.2)
                s += " " * max(1, col - len(s)) + w["text"]
            out.append(s)
        else:
            out.append(" ".join(w["text"] for w in ws))
    return "\n".join(out)


open(path + ".plumber.txt", "w").write("\n\f".join(lines_of(w, False) for w in pages_words))
open(path + ".pypdf.txt", "w").write("\n\f".join(lines_of(w, True) for w in pages_words))
json.dump(pages_words, open(path + ".words.json", "w"))
