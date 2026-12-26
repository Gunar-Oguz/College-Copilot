"""Deterministic CDS parser: reads pdfplumber text (+ word positions for C7) or xlsx dumps."""

import re
import sys
import json
import os

NUM = r"\$?\d[\d,]*(?:\.\d+)?%?"
TRAIL = re.compile(r"((?:\s+" + NUM + r")+)\s*$")


def tok2num(t):
    t = t.replace("$", "").replace(",", "").strip()
    t = t.rstrip("%")
    try:
        v = float(t)
    except ValueError:
        return None
    return v


def trailing(line):
    line = re.sub(r"\$\s+(?=\d)", "$", line.replace("\t", " "))
    m = TRAIL.search(" " + line)
    if not m:
        return []
    return [tok2num(x) for x in m.group(1).split()]


def region(lines, start_re, end_re):
    out, on = [], False
    for ln in lines:
        if not on and re.search(start_re, ln):
            on = True
        elif on and re.search(end_re, ln):
            break
        if on:
            out.append(ln)
    return out


def find_value(lines, label_re, maxv=None):
    """Number at end of the label's line, or a lone number on the next line."""
    for i, ln in enumerate(lines):
        if re.search(label_re, ln, re.I):
            t = trailing(ln)
            if t:
                return t[-1] if len(t) == 1 else t[0]
            if i + 1 < len(lines):
                nxt = lines[i + 1].replace("\t", " ").strip()
                if re.fullmatch(r"(" + NUM + r")", nxt):
                    return tok2num(nxt)
            return None
    return None


def pct_fix(v, xlsx):
    if v is None:
        return None
    if xlsx and 0 < v <= 1.0:
        return round(v * 100, 2)
    return v


GENDER = [
    ("men", r"\b(men|males?)\b"),
    ("women", r"\b(women|females?)\b"),
    ("other", r"another gender|unknown|non-?binary|other gender|gender|\bsex\b"),
]


def join_wrapped(lines):
    """Rejoin C1 rows that wrap: 'Total ... students who' / '4,819 6,220' / 'applied in Fall 2023'."""
    verb = re.compile(r"\b(applied|admitted|enrolled)\b", re.I)
    starts = re.compile(r"\s*(C1\s+)?Total\s+first-time", re.I)
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if starts.match(ln) and not verb.search(ln):
            label, mid, j, done = [ln.strip()], [], i + 1, False
            while j < len(lines) and j <= i + 3:
                s = lines[j].replace("\t", " ").strip()
                if s and re.fullmatch(r"(" + NUM + r"\s*)+", s):
                    mid += s.split()
                    j += 1
                    continue
                if verb.search(s) and not starts.match(s):
                    m = TRAIL.search(" " + s)
                    tail = m.group(1).split() if m else []
                    head = s[: len(s) - len(m.group(1).strip())].strip() if m else s
                    out.append(" ".join(label + [head] + tail + mid))
                    i, done = j + 1, True
                break
            if not done:
                out.append(ln)
                i += 1
            continue
        out.append(ln)
        i += 1
    return out


def leading_numbers(rest):
    rest = re.sub(r"^\s*(in\s+fall\s+\d{4}|in\s+\d{4})\s*[:*]?", " ", rest.replace("\t", " "), flags=re.I)
    rest = rest.lstrip(" :*")
    out = []
    for tok in rest.split():
        if re.fullmatch(NUM, tok):
            v = tok2num(tok)
            if v is None:
                break
            out.append(v)
        else:
            break
    return out


def parse_c1(lines):
    lines = join_wrapped([re.sub(r"\(cid:\d+\)", "", ln) for ln in lines])
    out = {}
    for verb, key in (("applied", "applicants"), ("were admitted|admitted", "admits"), ("enrolled", "enrolled")):
        totals, gender, colsum = [], {}, []
        for ln in lines:
            m = re.search(
                r"total\s+(?:number\s+of\s+)?first-time,?\s*first-year\s*(.*?)\s*(?:who\s+)?(?:" + verb + r")\b",
                ln,
                re.I,
            )
            if not m:
                continue
            who = m.group(1).lower()
            if "full-time" in who or "part-time" in who:
                continue
            nums = leading_numbers(ln[m.end() :])
            if not nums:
                continue
            g = next((name for name, rx in GENDER if re.search(rx, who)), None)
            if g:
                if g == "other":
                    gender["other"] = gender.get("other", 0) + nums[0]
                elif g not in gender:
                    gender[g] = nums[0]
                continue
            if nums[-1] == 0:
                continue  # an empty auto-total box
            if len(nums) == 1:
                totals.append(nums[0])
            elif abs(sum(nums[:-1]) - nums[-1]) <= 1:
                totals.append(nums[-1])
            elif re.fullmatch(r"(students)?", who.strip()) and len(nums) in (2, 3):
                colsum.append(sum(nums))  # older form: men / women / another gender columns, no total column
        if (
            "men" in gender
            and "women" in gender
            and gender.get("other")
            and abs(gender["other"] - gender["men"] - gender["women"]) <= 1
        ):
            totals.append(gender.pop("other"))  # the 'another gender' box holds the total (a known form quirk)
        gsum = sum(gender.values()) if ("men" in gender and "women" in gender) else None
        total = None
        if totals and len(set(totals)) == 1:
            total = totals[0]
            if gsum is not None and abs(gsum - total) > max(5, 0.005 * total):
                # internal consistency: the gender rows and the residency/total row of the same file disagree
                out["_c1_inconsistent_" + key] = f"gender rows sum to {gsum:.0f}, total row says {total:.0f}"
                total = None
            elif gsum is not None and abs(gsum - total) > 1:
                total = gsum  # a rounding-size gap (at most 5 students or 0.5%): the gender rows are the primary item
        elif len(set(totals)) > 1:
            out["_c1_inconsistent_" + key] = "total rows disagree: " + ", ".join(
                f"{t:.0f}" for t in sorted(set(totals))
            )
        elif not totals:
            total = gsum if gsum is not None else (colsum[0] if len(set(colsum)) == 1 else None)
        if total is not None:
            out[key + "_total"] = total
        if key != "enrolled":
            out[key + "_men"] = gender.get("men")
            out[key + "_women"] = gender.get("women")
    return out


def parse_c2(lines):
    return {
        "waitlist_offered": find_value(lines, r"offered a place on (the )?wait(ing)?[- ]?list"),
        "waitlist_accepted": find_value(lines, r"accepting a place on (the )?wait(ing)?[- ]?list"),
        "waitlist_admitted": find_value(lines, r"wait-?listed students admitted"),
    }


def parse_c21_22(lines):
    return {
        "ed_applicants": find_value(lines, r"early decision applications received"),
        "ed_admits": find_value(lines, r"admitted under early decision"),
        "ea_applicants": find_value(lines, r"early action applications received"),
        "ea_admits": find_value(lines, r"admitted under early action"),
    }


def parse_c10(lines, xlsx):
    keys = [
        ("rank_top_tenth_pct", r"top tenth"),
        ("rank_top_quarter_pct", r"top quarter"),
        ("rank_top_half_pct", r"top half"),
        ("rank_bottom_half_pct", r"bottom half"),
        ("rank_bottom_quarter_pct", r"bottom quarter"),
        ("rank_submitted_pct", r"submitted high school class"),
    ]
    out = {}
    for k, rx in keys:
        v = None
        for i, ln in enumerate(lines):
            if re.search(r"percent (in|of)", ln, re.I) and re.search(rx, ln, re.I):
                t = (
                    trailing(re.sub(r"Top half \+.*|bottom half = 100%.*", "", ln, flags=re.I))
                    if k in ("rank_top_half_pct", "rank_bottom_half_pct")
                    else trailing(ln)
                )
                if t:
                    v = t[0]
                elif i + 1 < len(lines):
                    t2 = trailing(lines[i + 1])
                    if t2 and re.fullmatch(r"\s*" + NUM + r"\s*", lines[i + 1].replace("\t", " ")):
                        v = t2[0]
                break
        out[k] = pct_fix(v, xlsx)
    if out.get("rank_submitted_pct") is None:
        joined = " ".join(ln.replace("\t", " ") for ln in lines)
        m = re.search(r"Percent of total first-time,?\s*first-year students who submitted", joined, re.I)
        if m:
            w = re.sub(r"high school class rank:?", " ", joined[m.end() : m.end() + 90], flags=re.I)
            x = re.search(r"(?<![\w.])(\d+(?:\.\d+)?)\s*%?", w)
            if x and 0 <= float(x.group(1)) <= 100:
                out["rank_submitted_pct"] = pct_fix(float(x.group(1)), xlsx)
    return out


GPA_ROWS = [
    ("gpa_pct_4_0", r"GPA of 4\.0\b(?! and)"),
    ("gpa_pct_375_399", r"3\.75 and 3\.99"),
    ("gpa_pct_375_plus", r"3\.75 and higher"),
    ("gpa_pct_350_374", r"3\.50 and 3\.74|3\.50\s*-\s*3\.74"),
    ("gpa_pct_325_349", r"3\.25 and 3\.49|3\.25\s*-\s*3\.49"),
    ("gpa_pct_300_324", r"3\.00 and 3\.24|3\.00\s*-\s*3\.24"),
    ("gpa_pct_250_299", r"2\.50 and 2\.99|2\.50\s*-\s*2\.99"),
    ("gpa_pct_200_249", r"2\.0 and 2\.49|2\.0\s*-\s*2\.49"),
    ("gpa_pct_100_199", r"1\.0 and 1\.99|1\.0\s*-\s*1\.99"),
    ("gpa_pct_below_100", r"below 1\.0"),
]


THREE_COL = re.compile(r"did\s+not\s+submit|not\s+submit(ting)?\s+scores|non-?submitters?", re.I)


def _totals_row(lines):
    for ln in lines:
        if re.search(r"totals?\s+should", ln, re.I):
            return trailing(re.sub(r"=\s*100\s*%?", " ", ln))
    return []


def _single_column_index_from_words(files):
    """For a one-column GPA table on the three-column form: which column (0, 1, 2) the values sit under,
    from the x positions of the column headings and of the numbers. None when it cannot be told."""
    for p in files:
        pages = None
        if os.path.exists(p + ".words.json"):
            pages = json.load(open(p + ".words.json"))
        elif p.endswith(".pdf"):
            try:
                import pdfplumber

                with pdfplumber.open(p) as pdf:
                    pages = []
                    for page in pdf.pages[:120]:
                        txt = page.extract_text() or ""
                        if re.search(r"C11", txt) and re.search(r"3\.50", txt):
                            pages.append(
                                [
                                    {"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]}
                                    for w in page.extract_words()
                                ]
                            )
                        else:
                            pages.append([])
            except Exception:
                pages = None
        for words in pages or []:
            txt = " ".join(w["text"] for w in words)
            if "C11" not in txt or "3.50" not in txt:
                continue
            heads = sorted([w for w in words if re.fullmatch(r"\(?(Students|All)", w["text"])], key=lambda w: w["x0"])
            if len(heads) < 3:
                continue
            heads = heads[-3:]
            if not re.match(r"\(?All", heads[2]["text"]):
                continue
            centers = [(h["x0"] + h["x1"]) / 2 for h in heads]
            label = next((w for w in words if w["text"] == "3.50"), None)
            if not label:
                continue
            vals = [
                w
                for w in words
                if abs(w["top"] - label["top"]) <= 4
                and w["x0"] > label["x1"] + 20
                and re.fullmatch(r"\d+(\.\d+)?%?", w["text"])
            ]
            vals = [w for w in vals if w["text"] not in ("3.74",)]
            if len(vals) != 1:
                continue
            mx = (vals[0]["x0"] + vals[0]["x1"]) / 2
            return min(range(3), key=lambda j: abs(centers[j] - mx))
    return None


def parse_c11(lines, xlsx, files=()):
    rows = {}
    for k, rx in GPA_ROWS:
        for ln in lines:
            if re.search(rx, ln, re.I) and re.search(r"GPA|percent", ln, re.I):
                # drop the range numbers from the label before reading values
                lab = re.sub(r"(?<![\d.])(4\.0|3\.\d\d|2\.\d\d?|1\.\d\d?)(?=\s|$)(?!%)", " ", ln, count=0)
                t = [v for v in trailing(lab)]
                if t:
                    rows[k] = t
                break
    out = {k: None for k, _ in GPA_ROWS}
    if not rows:
        return out
    widths = {len(v) for v in rows.values()}
    if widths == {1}:
        # On the three-column form (test submitters / non-submitters / all enrolled) a lone column is only
        # taken when it is the "all enrolled students" column; otherwise the GPA stays empty.
        if THREE_COL.search("\n".join(lines)):
            tot = [t for t in _totals_row(lines) if t is not None]
            if xlsx and tot and max(tot) <= 1.01:
                tot = [round(t * 100, 2) for t in tot]
            is_all = len(tot) == 3 and tot[0] == 0 and tot[1] == 0 and 95 <= tot[2] <= 105
            if not is_all and len(tot) == 3 and tot[2] == 0 and (tot[0] or tot[1]):
                is_all = False
            elif not is_all and not xlsx:
                is_all = _single_column_index_from_words(files) == 2
            if not is_all:
                return out
        for k, v in rows.items():
            out[k] = pct_fix(v[0], xlsx)
    elif widths == {3}:
        # the "all students" column is the mixture of the other two: pick the column that lies between them
        score = [0, 0, 0]
        for v in rows.values():
            for j in range(3):
                o = [v[x] for x in range(3) if x != j]
                if min(o) - 0.15 <= v[j] <= max(o) + 0.15:
                    score[j] += 1
        best = max(range(3), key=lambda j: score[j])
        if sorted(score)[-1] == sorted(score)[-2]:
            return out  # ambiguous
        for k, v in rows.items():
            out[k] = pct_fix(v[best], xlsx)
    return out


def window_number(text, label_re, lo, hi, want_pct=False, span=260):
    m = re.search(label_re, text, re.I | re.S)
    if not m:
        return None
    w = text[m.end() : m.end() + span]
    w = (
        re.split(r"\n\s*(?:C1[3-9]|C2\d|Percent of total|CDS-)", w)[0]
        if not want_pct
        else re.split(r"\n\s*(?:C1[3-9]|C2\d|CDS-)", w)[0]
    )
    for x in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)(%?)", w):
        v = float(x.group(1))
        if lo <= v <= hi and (not want_pct or True):
            return v
    return None


def parse_c12(text, xlsx):
    gpa = window_number(
        text,
        r"Average high school GPA of all degree-seeking,?\s*first-time,?\s*first-year\s*students(?:\s*who)?(?:\s*submitted)?(?:\s*GPA:?)?",
        1.0,
        5.0,
        span=120,
    )
    sub = window_number(
        text,
        r"Percent of total first-time,?\s*first-year students who submitted\s*(?:high school GPA:?)?",
        0,
        100,
        want_pct=True,
    )
    return {"gpa_average": gpa, "gpa_submitted_pct": pct_fix(sub, xlsx)}


def parse_d2(lines):
    out = {}
    for ln in lines:
        if re.match(r"\s*Total\b", ln):
            t = trailing(ln)
            if len(t) == 3:
                out = {"transfer_applicants": t[0], "transfer_admits": t[1], "transfer_enrolled": t[2]}
                return out
    for key, rx in (
        ("transfer_applicants", r"^\s*(total\s+)?applicants\b"),
        ("transfer_admits", r"^\s*(total\s+)?admitted\s+applicants\b"),
        ("transfer_enrolled", r"^\s*(total\s+)?enrolled\s+applicants\b"),
    ):
        for ln in lines:
            if re.search(rx, ln, re.I):
                t = trailing(ln)
                if len(t) >= 3 and abs(sum(t[:-1]) - t[-1]) < 0.5:
                    out[key] = t[-1]
                break
    return out


H2_ROWS = "abcdefghijklm"


def parse_h2(lines, xlsx):
    blocks, cur = {}, None
    for ln in lines:
        s = ln.replace("\t", " ").strip()
        m = re.match(r"^(?:H2A?\s*)?([A-Qa-q])(?:\)|\.|\s)\s*", s)
        if m and (len(s) < 3 or not re.match(r"^[A-Za-z]{2,}", s[0:2])):
            letter = m.group(1).lower()
            if letter in "abcdefghijklmnopq" and (cur is None or letter > cur):
                cur = letter
                blocks.setdefault(cur, [])
        if cur:
            blocks[cur].append(ln)
    vals = {}
    for letter, bl in blocks.items():
        for ln in bl:
            t = trailing(ln)
            if len(t) >= 2:
                vals[letter] = t[:3]
                break

    def g(letter, col, is_pct=False):
        v = vals.get(letter)
        if not v or col >= len(v):
            return None
        x = v[col]
        return pct_fix(x, xlsx) if is_pct else x

    return {
        "h2_degree_seeking_ftfy": g("a", 0),
        "h2_degree_seeking_ft": g("a", 1),
        "h2_need_ftfy": g("c", 0),
        "h2_need_ft": g("c", 1),
        "h2_awarded_aid_ftfy": g("d", 0),
        "h2_awarded_aid_ft": g("d", 1),
        "h2_need_grant_ftfy": g("e", 0),
        "h2_need_grant_ft": g("e", 1),
        "h2_need_fully_met_ftfy": g("h", 0),
        "h2_need_fully_met_ft": g("h", 1),
        "pct_need_met_ftfy": g("i", 0, True),
        "pct_need_met_ft": g("i", 1, True),
        "avg_aid_package_ftfy": g("j", 0),
        "avg_aid_package_ft": g("j", 1),
        "avg_need_grant_ftfy": g("k", 0),
        "avg_need_grant_ft": g("k", 1),
        "merit_recipients_ftfy": g("n", 0),
        "merit_recipients_ft": g("n", 1),
        "avg_merit_award_ftfy": g("o", 0),
        "avg_merit_award_ft": g("o", 1),
    }


FACTORS = [
    ("rigor", r"rigor of secondary"),
    ("class_rank", r"^\s*class rank"),
    ("gpa", r"academic gpa"),
    ("test_scores", r"standardized test"),
    ("essay", r"application essay"),
    ("recommendations", r"recommendation"),
    ("interview", r"^\s*interview"),
    ("extracurricular", r"extracurricular"),
    ("talent", r"talent"),
    ("character", r"character"),
    ("first_generation", r"first generation"),
    ("alumni_relation", r"alumni"),
    ("geographical_residence", r"geographic"),
    ("state_residency", r"state residency"),
    ("religious_affiliation", r"religious"),
    ("racial_ethnic_status", r"racial|ethnic"),
    ("volunteer_work", r"volunteer"),
    ("work_experience", r"work experience"),
    ("applicant_interest", r"level of applicant"),
]
LEVELS = ["very_important", "important", "considered", "not_considered"]

MARKS = ("x", "✓", "✔", "■", "☒", "☑")


def c7_from_words(words):
    res = {}
    words = [dict(w, text=re.sub(r"\(cid:\d+\)", "", w["text"])) for w in words]
    words = [w for w in words if w["text"].strip()]
    # header bands
    bands = []
    for w in words:
        if w["text"] == "Very":
            band = [v for v in words if w["top"] - 4 <= v["top"] <= w["top"] + 16]
            imp = sorted([v for v in band if v["text"].startswith("Important")], key=lambda v: v["x0"])
            con = sorted([v for v in band if v["text"].startswith("Considered")], key=lambda v: v["x0"])
            if len(imp) < 2 or len(con) < 2:
                continue
            vi_imp = min(imp, key=lambda v: abs(v["x0"] - w["x1"]))
            others = [v for v in imp if v is not vi_imp]
            cols = {
                "very_important": (w["x0"] + vi_imp["x1"]) / 2,
                "important": (others[0]["x0"] + others[0]["x1"]) / 2,
                "considered": (con[0]["x0"] + con[0]["x1"]) / 2,
                "not_considered": (con[-1]["x0"] + con[-1]["x1"]) / 2,
            }
            if not cols["very_important"] < cols["important"] < cols["considered"] < cols["not_considered"]:
                continue
            bands.append((w["top"], cols))
    if not bands:
        return res
    labels = [w for w in words if w["text"].lower() not in MARKS and w["text"] != "☐"]
    marks = [w for w in words if w["text"].strip().lower() in MARKS]
    for fk, rx in FACTORS:
        best = None
        for w in labels:
            line = [v for v in labels if abs(v["top"] - w["top"]) <= 3 and v["x0"] >= w["x0"] - 1 and v["x0"] < 330]
            text = " ".join(v["text"] for v in sorted(line, key=lambda v: v["x0"]))
            if re.search(rx, text, re.I) and len(text) < 60 and w["x0"] < 200:
                best = (w, line)
                break
        if not best:
            continue
        w, line = best
        above = [b for b in bands if b[0] < w["top"]]
        if not above:
            continue
        cols = max(above, key=lambda b: b[0])[1]
        right = max(v["x1"] for v in line)
        m = [
            k
            for k in marks
            if abs(k["top"] - w["top"]) <= 7 and k["x0"] > right - 5 and k["x0"] > cols["very_important"] - 60
        ]
        if m:
            nearest = min(abs(k["top"] - w["top"]) for k in m)
            m = [k for k in m if abs(abs(k["top"] - w["top"]) - nearest) < 1.5]
        if len(m) == 1:
            mx = (m[0]["x0"] + m[0]["x1"]) / 2
            res[fk] = min(cols, key=lambda c: abs(cols[c] - mx))
        elif len(m) > 1:
            res[fk] = "AMBIGUOUS"
        else:
            res[fk] = None
    return res


def c7_from_pdf(pdf_path):
    import pdfplumber

    filled = pdf_path + ".words.json"
    if os.path.exists(filled):
        pages = json.load(open(filled))
        for words in pages:
            txt = " ".join(w["text"] for w in words)
            if "C7" in txt and "Very" in txt:
                r = c7_from_words(words)
                if r:
                    return r
        return {}
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages[:120]:
            txt = page.extract_text() or ""
            if not re.search(r"C7\b", txt) or "Very Important" not in txt:
                continue
            words = [{"text": w["text"], "x0": w["x0"], "x1": w["x1"], "top": w["top"]} for w in page.extract_words()]
            r = c7_from_words(words)
            if r:
                return r
    return {}


def c7_from_xlsx(lines):
    res, cols = {}, None
    for ln in lines:
        cells = ln.split("\t")
        low = [c.strip().lower() for c in cells]
        if "very important" in low and "not considered" in low:
            cols = {
                "very_important": low.index("very important"),
                "important": low.index("important"),
                "considered": low.index("considered"),
                "not_considered": low.index("not considered"),
            }
            continue
        if cols:
            label = next((c for c in cells if c.strip() and c.strip().lower() not in ("x",)), "")
            for fk, rx in FACTORS:
                if fk in res:
                    continue
                if re.search(rx, label, re.I) and len(label) < 60:
                    marks = [i for i, c in enumerate(low) if c in ("x", "✓", "✔", "1", "yes")]
                    hit = [k for k, i in cols.items() if i in marks]
                    res[fk] = hit[0] if len(hit) == 1 else (None if not hit else "AMBIGUOUS")
                    break
    return res


def parse(files, with_c7=True):
    """files: list of paths of the downloaded CDS file(s) for one school-year."""
    text = "\n".join(open(p + ".plumber.txt", errors="replace").read() for p in files)
    xlsx = any(p.endswith((".xlsx", ".xls")) for p in files)
    lines = [ln for ln in text.splitlines()]
    out = {}
    c1 = region(lines, r"^\s*C1\b|C1\s+(First-time|Applications)", r"^\s*C2\b|C2\s+First-time")
    out.update(parse_c1(c1 or lines))
    c2 = region(lines, r"^\s*C2\b", r"^\s*C3\b|C3-C5|C3\s")
    out.update(parse_c2(c2))
    c10 = region(lines, r"^\s*C10\b", r"^\s*C11\b")
    out.update(parse_c10(c10, xlsx))
    c11 = region(lines, r"^\s*C11\b", r"^\s*C12\b")
    out.update(parse_c11(c11, xlsx, files))
    c12 = "\n".join(region(lines, r"^\s*C12\b", r"^\s*C13\b|C13-C20|CDS-C"))
    c12v = parse_c12(c12 or text, xlsx)
    if c12v["gpa_average"] is None or c12v["gpa_submitted_pct"] is None:
        whole = parse_c12(text, xlsx)
        c12v = {k: (v if v is not None else whole[k]) for k, v in c12v.items()}
    out.update(c12v)
    c21 = region(lines, r"^\s*C21\b", r"^\s*D1\b|D1\s|CDS-D|^\s*D\.")
    out.update(parse_c21_22(c21))
    d2 = region(lines, r"^\s*D2\b", r"^\s*D3\b|D3-D11")
    out.update(parse_d2(d2))
    h2 = region(lines, r"^\s*H2\s+Number of Enrolled|^\s*H2\b(?!A)", r"^\s*H3\b|^\s*H4\b|Note: These are the graduates")
    out.update(parse_h2(h2, xlsx))
    c7 = {}
    if not with_c7:
        pass
    elif xlsx:
        c7 = c7_from_xlsx(lines)
    else:
        for p in files:
            if p.endswith(".pdf"):
                try:
                    c7 = c7_from_pdf(p)
                except Exception:
                    c7 = {}
                if c7:
                    break
    for fk, _ in FACTORS:
        v = c7.get(fk)
        out["c7_" + fk] = None if v == "AMBIGUOUS" else v
    return out


if __name__ == "__main__":
    print(json.dumps(parse(sys.argv[1:]), indent=1))
