"""Second, independent extraction: Claude reads pypdf (not pdfplumber) text of the CDS sections and returns JSON.
Usage: ai_extract.py SP build|submit|collect [ids...]"""

import json
import re
import sys
import os

SP, mode = sys.argv[1], sys.argv[2]
MODEL = "claude-opus-5-6"
FACTORS = [
    "rigor",
    "class_rank",
    "gpa",
    "test_scores",
    "essay",
    "recommendations",
    "interview",
    "extracurricular",
    "talent",
    "character",
    "first_generation",
    "alumni_relation",
    "geographical_residence",
    "state_residency",
    "religious_affiliation",
    "racial_ethnic_status",
    "volunteer_work",
    "work_experience",
    "applicant_interest",
]
NUMERIC = [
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
    "gpa_average",
    "gpa_submitted_pct",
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
    "pct_need_met_ftfy",
    "pct_need_met_ft",
    "avg_aid_package_ftfy",
    "avg_aid_package_ft",
    "avg_need_grant_ftfy",
    "avg_need_grant_ft",
    "merit_recipients_ftfy",
    "merit_recipients_ft",
    "avg_merit_award_ftfy",
    "avg_merit_award_ft",
]
LEVEL = ["very_important", "important", "considered", "not_considered"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        **{k: {"type": ["number", "null"]} for k in NUMERIC},
        **{"c7_" + f: {"anyOf": [{"type": "string", "enum": LEVEL}, {"type": "null"}]} for f in FACTORS},
        "cds_year": {"type": ["string", "null"]},
    },
    "required": NUMERIC + ["c7_" + f for f in FACTORS] + ["cds_year"],
}

INSTRUCTIONS = """You extract numbers from a college's Common Data Set (CDS). The text below was machine-extracted from the college's own CDS file (columns may be separated by runs of spaces). Copy values exactly as printed; never compute, estimate or guess. Use null when a value is blank, missing, not applicable, or you are not sure. Percentages: give the number 0-100 (62% -> 62; a spreadsheet value 0.62 that is formatted as a percent -> 62). Money: plain number without $ or commas.

Fields:
- C1: applicants_total, admits_total, enrolled_total = totals of first-time, first-year degree-seeking students who applied / were admitted / enrolled (full- and part-time together); if no total is printed, give the exact sum of the printed gender rows. applicants_men/_women, admits_men/_women: men (males) and women (females) rows.
- C2: waitlist_offered (qualified applicants offered a place on waiting list), waitlist_accepted (number accepting a place), waitlist_admitted (wait-listed students admitted).
- C21: ed_applicants (early decision applications received), ed_admits (applicants admitted under early decision). C22: ea_applicants, ea_admits (early action).
- C10 class rank percents: rank_top_tenth_pct, rank_top_quarter_pct, rank_top_half_pct, rank_bottom_half_pct, rank_bottom_quarter_pct, rank_submitted_pct (percent of first-years who submitted class rank).
- C11 GPA distribution, column for ALL enrolled students only (not the 'submitted scores' / 'did not submit' columns): gpa_pct_4_0 (GPA of 4.0, newer forms), gpa_pct_375_399 (3.75-3.99, newer forms), gpa_pct_375_plus (only for older forms that print '3.75 and higher'; else null), gpa_pct_350_374, gpa_pct_325_349, gpa_pct_300_324, gpa_pct_250_299, gpa_pct_200_249, gpa_pct_100_199, gpa_pct_below_100.
- C12: gpa_average (average high school GPA), gpa_submitted_pct (percent who submitted high school GPA).
- D2 transfer totals: transfer_applicants, transfer_admits, transfer_enrolled (Total row/column).
- H2 rows, column 1 = first-time full-time first-year (suffix _ftfy), column 2 = full-time undergraduates incl. first-year (suffix _ft): row A h2_degree_seeking, row C h2_need (determined to have need), row D h2_awarded_aid, row E h2_need_grant, row H h2_need_fully_met, row I pct_need_met, row J avg_aid_package, row K avg_need_grant. H2A row N merit_recipients, row O avg_merit_award.
- C7 relative importance (very_important / important / considered / not_considered) for: rigor of secondary school record, class rank, academic GPA, standardized test scores, application essay, recommendation(s), interview, extracurricular activities, talent/ability, character/personal qualities, first generation, alumni/ae relation, geographical residence, state residency, religious affiliation/commitment, racial/ethnic status, volunteer work, work experience, level of applicant's interest. Fields c7_<name>. A mark (X) sits under one of the four column headings; use the column positions to decide. null if unmarked or unclear.
- cds_year: the CDS year printed on the document, like '2025-2026'.
Return only the JSON object."""

SPANS = [
    (r"\bC1\b", r"\bC3\b|C3-C5", 9000),
    (r"\bC7\b", r"\bC8\b|C8:|C8A", 6000),
    (r"\bC10\b", r"\bC13\b|C13-C20", 8000),
    (r"\bC21\b", r"\bD1\b|CDS-D|D1-D2", 6000),
    (r"\bD2\b", r"\bD3\b|D3-D11", 3000),
    (r"\bH2\b", r"\bH3\b|\bH4\b|Note: These are the graduates", 10000),
]


def squeeze(t):
    t = re.sub(r"[ \t]{4,}", "   ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t


def sections(text):
    parts = []
    for a, b, cap in SPANS:
        ms = [m for m in re.finditer(a, text)]
        best = None
        for m in ms:  # choose the occurrence followed by most digits (the data, not a table of contents)
            seg = text[m.start() : m.start() + cap]
            end = re.search(b, seg[10:])
            seg = seg[: 10 + end.start()] if end else seg
            score = len(re.findall(r"(?m)\s[Xx✓✔]\s*$", seg)) if a == r"\bC7\b" else len(re.findall(r"\d", seg))
            if best is None or score > best[0]:
                best = (score, seg)
        if best:
            parts.append(re.sub(r"\n\s*\n+", "\n", best[1]) if a == r"\bC7\b" else squeeze(best[1]))
    return "\n...\n".join(parts)


def doc_text(files):
    return "\n".join(open(p + ".pypdf.txt", errors="replace").read() for p in files)


def build(ids):
    fetched = json.load(open(f"{SP}/fetched.json"))
    reqs = []
    for sid, v in fetched.items():
        if ids and sid not in ids:
            continue
        for tag in ("latest",):
            c = v.get(tag)
            if not c or c["year"] < 2023:
                continue
            txt = sections(doc_text([f["path"] for f in c["files"]]))
            if len(txt) < 500:
                continue
            reqs.append(
                {
                    "custom_id": f"{sid}-{c['year']}",
                    "params": {
                        "model": MODEL,
                        "max_tokens": 6000,
                        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                        "system": [{"type": "text", "text": INSTRUCTIONS, "cache_control": {"type": "ephemeral"}}],
                        "messages": [{"role": "user", "content": "CDS text:\n" + txt}],
                    },
                }
            )
    return reqs


def client():
    from dotenv import dotenv_values
    import anthropic
    from pathlib import Path

    key = os.getenv("ANTHROPIC_API_KEY") or dotenv_values(Path(__file__).resolve().parents[2] / ".env").get(
        "ANTHROPIC_API_KEY"
    )
    return anthropic.Anthropic(api_key=key)


def build_pdf(ids):
    """Fallback: send the relevant PDF pages themselves (Claude reads the page images and text)."""
    import base64
    from pypdf import PdfReader, PdfWriter

    fetched = json.load(open(f"{SP}/fetched.json"))
    os.makedirs(f"{SP}/aipdf", exist_ok=True)
    reqs = []
    keys = [
        r"\bC1\b.*|who applied",
        r"Very Important",
        r"\bC1[012]\b|GPA of|top tenth",
        r"\bC2[12]\b|early decision applications",
        r"\bD2\b",
        r"\bH2A?\b|need was fully met|non-need-based",
    ]
    for sid in ids:
        c = fetched[sid]["latest"]
        pdfs = [
            f["path"]
            for f in c["files"]
            if f["path"].endswith(".pdf") and not os.path.exists(f["path"] + ".words.json")
        ]
        if not pdfs:
            continue
        w = PdfWriter()
        n = 0
        for p in pdfs:
            pages = open(p + ".plumber.txt", errors="replace").read().split("\f")
            rd = PdfReader(p)
            for i, t in enumerate(pages):
                if (
                    i < len(rd.pages)
                    and any(re.search(k, t) for k in keys)
                    and len(re.findall(r"\d", t)) > 20
                    and n < 14
                ):
                    w.add_page(rd.pages[i])
                    n += 1
        if n == 0:
            continue
        out = f"{SP}/aipdf/{sid}.pdf"
        with open(out, "wb") as fh:
            w.write(fh)
        data = base64.standard_b64encode(open(out, "rb").read()).decode()
        reqs.append(
            {
                "custom_id": f"{sid}-{c['year']}",
                "params": {
                    "model": MODEL,
                    "max_tokens": 6000,
                    "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                    "system": [
                        {
                            "type": "text",
                            "text": INSTRUCTIONS.replace(
                                "The text below was machine-extracted from", "The PDF pages below are from"
                            ),
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "document",
                                    "source": {"type": "base64", "media_type": "application/pdf", "data": data},
                                },
                                {"type": "text", "text": "Extract the fields from these CDS pages."},
                            ],
                        }
                    ],
                },
            }
        )
    return reqs


if mode == "buildpdf":
    reqs = build_pdf(sys.argv[3:])
    json.dump(reqs, open(f"{SP}/ai_requests.json", "w"))
    print(len(reqs), "pdf requests")
elif mode == "build":
    reqs = build(set(sys.argv[3:]))
    json.dump(reqs, open(f"{SP}/ai_requests.json", "w"))
    chars = sum(len(r["params"]["messages"][0]["content"]) for r in reqs)
    print(len(reqs), "requests,", chars, "chars")
elif mode == "count":
    reqs = json.load(open(f"{SP}/ai_requests.json"))
    c = client()
    tot = 0
    for r in reqs[:5]:
        p = r["params"]
        n = c.messages.count_tokens(
            model=p["model"], system=p["system"], messages=p["messages"], output_config=p["output_config"]
        ).input_tokens
        tot += n
        print(r["custom_id"], n)
    print("avg", tot / min(5, len(reqs)))
elif mode == "one":
    reqs = json.load(open(f"{SP}/ai_requests.json"))
    r = [x for x in reqs if x["custom_id"] == sys.argv[3]][0]
    resp = client().messages.create(**r["params"])
    print(resp.usage)
    print(resp.stop_reason)
    print(next(b.text for b in resp.content if b.type == "text"))
elif mode == "submit":
    reqs = json.load(open(f"{SP}/ai_requests.json"))
    b = client().messages.batches.create(requests=reqs)
    open(f"{SP}/batch_id.txt", "a").write(b.id + "\n")
    print(b.id, b.processing_status)
elif mode == "collect":
    c = client()
    out = json.load(open(f"{SP}/ai_results.json")) if os.path.exists(f"{SP}/ai_results.json") else {}
    usage = json.load(open(f"{SP}/ai_usage.json")) if os.path.exists(f"{SP}/ai_usage.json") else {}
    for bid in open(f"{SP}/batch_id.txt").read().split():
        if bid in usage:
            continue
        b = c.messages.batches.retrieve(bid)
        print(bid, b.processing_status, b.request_counts)
        if b.processing_status != "ended":
            continue
        u = {"in": 0, "out": 0, "cw": 0, "cr": 0}
        for r in c.messages.batches.results(bid):
            if r.result.type != "succeeded":
                out[r.custom_id] = {"_error": r.result.type}
                continue
            m = r.result.message
            u["in"] += m.usage.input_tokens
            u["out"] += m.usage.output_tokens
            u["cw"] += m.usage.cache_creation_input_tokens or 0
            u["cr"] += m.usage.cache_read_input_tokens or 0
            if m.stop_reason != "end_turn":
                out[r.custom_id] = {"_error": m.stop_reason}
                continue
            t = next((x.text for x in m.content if x.type == "text"), "")
            try:
                out[r.custom_id] = json.loads(t)
            except Exception:
                out[r.custom_id] = {"_error": "bad json"}
        usage[bid] = u
    json.dump(out, open(f"{SP}/ai_results.json", "w"), indent=1)
    json.dump(usage, open(f"{SP}/ai_usage.json", "w"))
    tin = sum(u["in"] for u in usage.values())
    tout = sum(u["out"] for u in usage.values())
    cw = sum(u.get("cw", 0) for u in usage.values())
    cr = sum(u.get("cr", 0) for u in usage.values())
    cost = tin * 2e-6 + cw * 2.5e-6 + cr * 0.2e-6 + tout * 10e-6
    print(
        "results",
        len(out),
        "tokens in",
        tin,
        "cache write",
        cw,
        "cache read",
        cr,
        "out",
        tout,
        "batch cost USD %.2f" % cost,
    )
