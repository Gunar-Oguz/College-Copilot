"""Run the deterministic parser, compare with the AI extraction, apply range and federal checks, write CSVs."""

import json
import sys
import os
import re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_cds import parse

SP = sys.argv[1]
fetched = json.load(open(f"{SP}/fetched.json"))
ai = json.load(open(f"{SP}/ai_results.json")) if os.path.exists(f"{SP}/ai_results.json") else {}
ref = json.load(open(f"{SP}/federal.json"))  # {sid: {ipeds2023: {app, adm}, sc2024_rate, name}}
names = json.load(open(f"{SP}/names.json")) if os.path.exists(f"{SP}/names.json") else {}  # {sid: IPEDS name}
det_cache_path = f"{SP}/det_cache.json"
HERE = os.path.dirname(os.path.abspath(__file__))


def load_hand_checked():
    """C1 numbers checked by a person against the file (required for the wider-tolerance path)."""
    import csv

    path = os.path.join(HERE, "hand_checked_c1.csv")
    if not os.path.exists(path):
        return {}
    with open(path, newline="") as fh:
        return {r["school_id"]: r for r in csv.DictReader(fh)}


HAND = load_hand_checked()
det_cache = json.load(open(det_cache_path)) if os.path.exists(det_cache_path) else {}

COUNT_FIELDS = {
    "applicants_total",
    "applicants_men",
    "applicants_women",
    "admits_total",
    "admits_men",
    "admits_women",
    "enrolled_total",
    "waitlist_offered",
    "waitlist_accepted",
    "waitlist_admitted",
    "ed_applicants",
    "ed_admits",
    "ea_applicants",
    "ea_admits",
    "transfer_applicants",
    "transfer_admits",
    "transfer_enrolled",
    "h2_degree_seeking_ftfy",
    "h2_degree_seeking_ft",
    "h2_need_ftfy",
    "h2_need_ft",
    "h2_awarded_aid_ftfy",
    "h2_awarded_aid_ft",
    "h2_need_grant_ftfy",
    "h2_need_grant_ft",
    "h2_need_fully_met_ftfy",
    "h2_need_fully_met_ft",
    "merit_recipients_ftfy",
    "merit_recipients_ft",
}
MONEY = {
    "avg_aid_package_ftfy",
    "avg_aid_package_ft",
    "avg_need_grant_ftfy",
    "avg_need_grant_ft",
    "avg_merit_award_ftfy",
    "avg_merit_award_ft",
}
PCT = {
    k
    for k in [
        "rank_top_tenth_pct",
        "rank_top_quarter_pct",
        "rank_top_half_pct",
        "rank_bottom_half_pct",
        "rank_bottom_quarter_pct",
        "rank_submitted_pct",
        "gpa_pct_4_0",
        "gpa_pct_375_399",
        "gpa_pct_375_plus",
        "gpa_pct_350_374",
        "gpa_pct_325_349",
        "gpa_pct_300_324",
        "gpa_pct_250_299",
        "gpa_pct_200_249",
        "gpa_pct_100_199",
        "gpa_pct_below_100",
        "gpa_submitted_pct",
        "pct_need_met_ftfy",
        "pct_need_met_ft",
    ]
}


def det_for(files, key, with_c7=True):
    if key not in det_cache:
        try:
            det_cache[key] = parse([f["path"] for f in files], with_c7)
        except Exception as e:
            det_cache[key] = {"_error": repr(e)}
    return det_cache[key]


def agree(k, a, b):
    if a is None or b is None:
        return False
    if k in PCT or k == "gpa_average":
        return abs(float(a) - float(b)) <= 0.051
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    return abs(float(a) - float(b)) < 0.5


def in_range(k, v):
    if v is None:
        return True
    if isinstance(v, str):
        return True
    if k in PCT:
        return 0 <= v <= 100
    if k == "gpa_average":
        return 1.0 <= v <= 5.0
    if k in MONEY:
        return 0 <= v <= 120000
    return 0 <= v <= 500000


def close(a, b, rel=0.02, absol=10):
    return a is not None and b is not None and abs(a - b) <= max(absol, rel * b)


def federal_check(sid, year, d):
    """Year-aligned check of C1 numbers against federal data. Returns (ok, note) or (None, note) if no data for that year."""
    r = ref.get(sid, {})
    app, adm = d.get("applicants_total"), d.get("admits_total")
    if not ((year == 2023 and r.get("ipeds2023_app")) or (year == 2024 and r.get("sc2024_rate") is not None)):
        return None, "no federal data for this year"
    if not app or not adm:
        return False, f"{year} C1 not readable"
    if year == 2023 and r.get("ipeds2023_app"):
        ok = close(app, r["ipeds2023_app"]) and close(adm, r["ipeds2023_adm"])
        return (
            ok,
            f"IPEDS fall 2023 applicants {r['ipeds2023_app']} admits {r['ipeds2023_adm']} vs CDS {app:.0f}/{adm:.0f}",
        )
    if year == 2024 and r.get("sc2024_rate") is not None:
        rate = adm / app
        ok = abs(rate - r["sc2024_rate"]) <= 0.015
        return ok, f"IPEDS fall 2024 admit rate (College Scorecard) {r['sc2024_rate']:.4f} vs CDS {rate:.4f}"
    return None, "no federal data for this year"


def file_text(f):
    try:
        return open(f["path"] + ".plumber.txt", errors="replace").read()
    except OSError:
        return ""


def section_url(files, pattern):
    """URL of the file (in a section-by-section posting) that actually holds the section."""
    for f in files:
        if re.search(pattern, file_text(f), re.I | re.M):
            return f["url"]
    return None


C1_RX = r"first-?\s*year\s*(students\s*)?(who\s+)?applied"
D2_RX = r"^\s*D2\b|Provide the number of students who applied, were admitted, and enrolled as degree-seeking transfer"
H2_RX = r"^\s*H2\b(?!A)|Number of Enrolled Students Awarded Aid"


def c1_falls(files):
    text = "\n".join(file_text(f) for f in files)
    return set(
        re.findall(
            r"admitted,?\s*and\s*(?:C1\s*)?enrolled\s*\(full-?\s*or\s*part-?\s*time\)\s*in\s*fall\s*(\d{4})", text, re.I
        )
    )


def c1_names_fall(files, year):
    """Check (c): the C1 text names the fall that matches cds_year."""
    text = "\n".join(file_text(f) for f in files)
    falls = re.findall(
        r"admitted,?\s*and\s*(?:C1\s*)?enrolled\s*\(full-?\s*or\s*part-?\s*time\)\s*in\s*fall\s*(\d{4})", text, re.I
    )
    if falls:
        return str(year) in falls
    m = re.search(r"C1\b", text)
    win = text[m.start() : m.start() + 6000] if m else text
    return bool(re.search(rf"fall\s*(term\s*)?{year}\b", win, re.I))


def _norm(s):
    import unicodedata

    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if ord(ch) < 128)
    s = s.lower().replace("&", " and ").replace("-", " ").replace(",", " ")
    s = re.sub(r"\bthe\b|\bst\b\.?|\bsaint\b", " ", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", s)).strip()


def name_matches(files, sid):
    """Check (d): the institution name in the file matches the IPEDS name (or its campus)."""
    want = names.get(sid)
    if not want:
        return False
    want = re.sub(r"-Main( Campus)?$", "", want)
    text = _norm(" ".join(file_text(f)[:20000] for f in files))
    full = _norm(want)
    if full in text or full.replace(" ", "") in text.replace(" ", ""):
        return True
    parts = [p for p in re.split(r"\s+(?:at|in)\s+|\s+-\s+|\s*-\s*", want) if p]
    return all(_norm(p) in text for p in parts)


def wider_tolerance_check(sid, d):
    """Check (b) for files newer than any federal year with no same-site earlier CDS (docs/data/AUDIT_CDS.md)."""
    r = ref.get(sid, {})
    app, adm = d.get("applicants_total"), d.get("admits_total")
    if not app or not adm or r.get("sc2024_rate") is None or not r.get("ipeds2023_app"):
        return False, "no federal data for the wider check"
    rate = adm / app
    dr = abs(rate - r["sc2024_rate"])
    da = abs(app / r["ipeds2023_app"] - 1)
    ok = dr <= 0.08 and da <= 0.35
    return ok, (
        f"wider tolerance: admit rate {rate:.4f} vs IPEDS fall 2024 {r['sc2024_rate']:.4f} ({100 * dr:.1f} points); "
        f"applicants {app:.0f} vs IPEDS fall 2023 {r['ipeds2023_app']} ({100 * da:.0f}% apart)"
    )


def consistency_flags(kept):
    """Internal consistency within one file. Returns {field: reason} for values to drop (kept as printed is not
    good enough when two items of the same file contradict each other)."""
    bad = {}

    def gt(x, y):
        return kept.get(x) is not None and kept.get(y) is not None and kept[x] > kept[y] + 0.5

    for x, y in (
        ("ed_applicants", "applicants_total"),
        ("ea_applicants", "applicants_total"),
        ("ed_admits", "admits_total"),
        ("ea_admits", "admits_total"),
        ("enrolled_total", "admits_total"),
        ("h2_need_ftfy", "h2_degree_seeking_ftfy"),
        ("h2_need_ft", "h2_degree_seeking_ft"),
        ("h2_awarded_aid_ftfy", "h2_need_ftfy"),
        ("h2_awarded_aid_ft", "h2_need_ft"),
        ("h2_need_fully_met_ftfy", "h2_awarded_aid_ftfy"),
        ("h2_need_fully_met_ft", "h2_awarded_aid_ft"),
        ("h2_degree_seeking_ftfy", "h2_degree_seeking_ft"),
    ):
        if gt(x, y):
            bad[x] = f"larger than {y} in the same file"
    for key in ("applicants", "admits"):
        m, w, t = kept.get(key + "_men"), kept.get(key + "_women"), kept.get(key + "_total")
        if m is not None and w is not None and t is not None and m + w > t + 1:
            bad[key + "_men"] = bad[key + "_women"] = f"men + women larger than {key}_total"
    return bad


def _work(job):
    key, paths, c7 = job
    try:
        return key, parse(paths, c7)
    except Exception as e:
        return key, {"_error": repr(e)}


def precompute():
    import concurrent.futures as cf

    jobs = []
    for sid, v in fetched.items():
        for tag in ("latest", "y2024", "y2023"):
            c = v.get(tag)
            if c and f"{sid}-{c['year']}" not in det_cache and (tag != "latest" or c["year"] >= 2023):
                jobs.append((f"{sid}-{c['year']}", [f["path"] for f in c["files"]], tag == "latest"))
    with cf.ProcessPoolExecutor(8) as ex:
        for key, res in ex.map(_work, jobs, chunksize=2):
            det_cache[key] = res
    json.dump(det_cache, open(det_cache_path, "w"))


def main():
    global rows
    rows, report = [], {"schools": 0, "loaded": 0, "fail": {}}
    for sid, v in fetched.items():
        c = v.get("latest")
        if not c:
            continue
        report["schools"] += 1
        year = c["year"]
        status = {"school_id": sid, "cds_year": year}

        def fail(why):
            report["fail"][why] = report["fail"].get(why, 0) + 1
            status["fail"] = why
            rows.append(status)

        if year < 2023:
            fail("latest CDS older than 2023-24")
            continue
        d = det_for(c["files"], f"{sid}-{year}")
        a = ai.get(f"{sid}-{year}")
        if not a or "_error" in a:
            fail("no AI result")
            continue
        if a.get("cds_year") and not re.search(str(year), a["cds_year"]):
            fail("AI read a different CDS year")
            continue
        falls = c1_falls(c["files"])
        if falls and str(year) not in falls:
            fail("C1 names a different fall than the CDS year label")
            status["note"] = "C1 fall " + ", ".join(sorted(falls))
            continue
        # federal check, year aligned
        ok, note = federal_check(sid, year, d)
        vnote = ""
        wider = False
        if ok is None:
            for vk in ("y2024", "y2023"):
                vc = v.get(vk)
                if vc:
                    dv = det_for(vc["files"], f"{sid}-{vc['year']}", False)
                    ok, vnote = federal_check(sid, vc["year"], dv)
                    if ok is not None:
                        vnote = f"{vc['year']}-{(vc['year'] + 1) % 100:02d} CDS from same site: " + vnote
                        break
            if ok is None:
                # Newer-year-only file: audit conditions (b) admit rate within 8 points of fall 2024 and applicants
                # within 35% of fall 2023, (c) C1 names the matching fall, (d) the name matches, (e) a person checked
                # the C1 numbers against the file (scripts/cds/hand_checked_c1.csv). (a) two-method agreement below.
                ok, vnote = wider_tolerance_check(sid, d)
                status["note"] = vnote
                if not ok:
                    fail("newer-year-only: outside the wider tolerance")
                    continue
                if not c1_names_fall(c["files"], year):
                    fail("newer-year-only: C1 does not name the matching fall")
                    continue
                if not name_matches(c["files"], sid):
                    fail("newer-year-only: institution name not found in the file")
                    continue
                wider = True
        if not ok:
            fail("federal cross-check failed")
            status["note"] = vnote or note
            continue
        # plausibility of the latest year vs the most recent federal year
        r = ref.get(sid, {})
        app, adm = d.get("applicants_total"), d.get("admits_total")
        if r.get("sc2024_rate") is not None and app and adm and abs(adm / app - r["sc2024_rate"]) > 0.15:
            fail("latest admit rate implausible vs fall 2024")
            continue
        # per value agreement
        kept, flagged = {}, {}
        for k in set(d) | set(a):
            if k.startswith("_") or k == "cds_year":
                continue
            dv, av = d.get(k), a.get(k)
            if dv is None and av is None:
                kept[k] = None
            elif agree(k, dv, av) and in_range(k, dv):
                kept[k] = (
                    av
                    if isinstance(av, str)
                    else (round(float(dv), 2) if (k in PCT or k == "gpa_average") else float(dv))
                )
            else:
                kept[k] = None
                flagged[k] = {"parser": dv, "ai": av}
        for key in ("applicants", "admits", "enrolled"):
            why = d.get("_c1_inconsistent_" + key)
            if why:
                for k in (key + "_total", key + "_men", key + "_women"):
                    if kept.get(k) is not None:
                        flagged[k] = {
                            "parser": kept[k],
                            "ai": a.get(k),
                            "why": "C1 inconsistent within the file: " + why,
                        }
                        kept[k] = None
        if kept.get("applicants_total") is None or kept.get("admits_total") is None:
            fail(
                "C1 totals inconsistent within the file"
                if (d.get("_c1_inconsistent_applicants") or d.get("_c1_inconsistent_admits"))
                else "C1 applicants/admits: methods disagree"
            )
            status["flags"] = flagged
            continue
        if wider:
            h = HAND.get(sid)
            if not h or h.get("cds_year") != f"{year}-{(year + 1) % 100:02d}":
                fail("newer-year-only: waiting for the hand check of C1")
                status["hand_check_needed"] = {
                    k: kept.get(k) for k in ("applicants_total", "admits_total", "enrolled_total")
                }
                continue
            hv = {
                k: (float(h[k]) if h.get(k) else None) for k in ("applicants_total", "admits_total", "enrolled_total")
            }
            if any(hv[k] is not None and kept.get(k) is not None and abs(hv[k] - kept[k]) > 0.5 for k in hv) or (
                hv["applicants_total"] is None or hv["admits_total"] is None
            ):
                fail("newer-year-only: hand check of C1 disagrees")
                continue
        if kept["admits_total"] > kept["applicants_total"]:
            fail("admits > applicants")
            continue
        for x, y in (
            ("ed_admits", "ed_applicants"),
            ("ea_admits", "ea_applicants"),
            ("transfer_admits", "transfer_applicants"),
            ("waitlist_admitted", "waitlist_offered"),
        ):
            if kept.get(x) is not None and kept.get(y) is not None and kept[x] > kept[y]:
                flagged[x] = {"parser": kept[x], "ai": kept[x], "why": f"> {y}"}
                kept[x] = None
        for k, why in consistency_flags(kept).items():
            flagged[k] = {"parser": kept[k], "ai": kept[k], "why": why}
            kept[k] = None
        gp = [
            kept.get(k)
            for k in (
                "gpa_pct_4_0",
                "gpa_pct_375_399",
                "gpa_pct_375_plus",
                "gpa_pct_350_374",
                "gpa_pct_325_349",
                "gpa_pct_300_324",
                "gpa_pct_250_299",
                "gpa_pct_200_249",
                "gpa_pct_100_199",
                "gpa_pct_below_100",
            )
        ]
        if any(x is not None for x in gp) and not (97 <= sum(x or 0 for x in gp) <= 103):
            for k in [k for k in kept if k.startswith("gpa_pct_")]:
                if kept[k] is not None:
                    flagged[k] = {"parser": kept[k], "ai": kept[k], "why": "GPA bands do not total 100"}
                kept[k] = None
        status.update(kept)
        status["flags"] = flagged
        status["federal_note"] = note if note != "no federal data for this year" else vnote
        status["source_url"] = section_url(c["files"], C1_RX) or c["files"][0]["url"]
        status["aid_source_url"] = section_url(c["files"], H2_RX) or status["source_url"]
        status["transfer_source_url"] = section_url(c["files"], D2_RX) or status["source_url"]
        status["source_urls"] = [f["url"] for f in c["files"]]
        status["source_page"] = c["files"][0].get("page")
        rows.append(status)
        report["loaded"] += 1

    json.dump(det_cache, open(det_cache_path, "w"))
    json.dump(rows, open(f"{SP}/compared.json", "w"), indent=1)
    nflags = sum(len(r.get("flags", {})) for r in rows if "fail" not in r)
    nkept = sum(
        sum(
            1
            for k, x in r.items()
            if x is not None
            and k
            not in (
                "school_id",
                "cds_year",
                "flags",
                "federal_note",
                "source_url",
                "aid_source_url",
                "transfer_source_url",
                "source_urls",
                "source_page",
                "note",
            )
        )
        for r in rows
        if "fail" not in r
    )
    print(json.dumps(report, indent=1))
    print("values kept", nkept, "values flagged (disagree)", nflags)


if __name__ == "__main__":
    precompute()
    main()
