"""compared.json -> data/cds_admissions.csv, data/cds_aid.csv, data/cds_review.csv"""

import json
import sys
import csv
import os

SP, OUT = sys.argv[1], sys.argv[2]
RETRIEVED = sys.argv[3] if len(sys.argv) > 3 else "2026-12-26"
rows = [r for r in json.load(open(f"{SP}/compared.json")) if "fail" not in r]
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
    "volunteer_work",
    "work_experience",
    "applicant_interest",
]
ADM = (
    [
        "school_id",
        "cds_year",
        "applicants_total",
        "applicants_men",
        "applicants_women",
        "admits_total",
        "admits_men",
        "admits_women",
        "enrolled_total",
        "admit_rate",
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
        "gpa_average",
        "gpa_submitted_pct",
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
    ]
    + ["factor_" + f for f in FACTORS]
    + [
        "transfer_applicants",
        "transfer_admits",
        "transfer_enrolled",
        "federal_check",
        "transfer_source_url",
        "source_url",
        "source_page",
        "retrieved_on",
    ]
)
AIDMAP = [
    ("degree_seeking_ftfy", "h2_degree_seeking_ftfy"),
    ("degree_seeking_ft", "h2_degree_seeking_ft"),
    ("with_need_ftfy", "h2_need_ftfy"),
    ("with_need_ft", "h2_need_ft"),
    ("need_aid_awarded_ftfy", "h2_awarded_aid_ftfy"),
    ("need_aid_awarded_ft", "h2_awarded_aid_ft"),
    ("need_grant_awarded_ftfy", "h2_need_grant_ftfy"),
    ("need_grant_awarded_ft", "h2_need_grant_ft"),
    ("need_fully_met_ftfy", "h2_need_fully_met_ftfy"),
    ("need_fully_met_ft", "h2_need_fully_met_ft"),
    ("pct_need_met_ftfy", "pct_need_met_ftfy"),
    ("pct_need_met_ft", "pct_need_met_ft"),
    ("avg_aid_package_ftfy", "avg_aid_package_ftfy"),
    ("avg_aid_package_ft", "avg_aid_package_ft"),
    ("avg_need_grant_ftfy", "avg_need_grant_ftfy"),
    ("avg_need_grant_ft", "avg_need_grant_ft"),
    ("merit_recipients_ftfy", "merit_recipients_ftfy"),
    ("merit_recipients_ft", "merit_recipients_ft"),
    ("avg_merit_award_ftfy", "avg_merit_award_ftfy"),
    ("avg_merit_award_ft", "avg_merit_award_ft"),
]
AID = (
    ["school_id", "cds_year"]
    + [a for a, _ in AIDMAP]
    + ["pct_ftfy_need_aid", "pct_ftfy_merit_aid_no_need", "source_url", "source_page", "retrieved_on"]
)


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return (
            str(int(v))
            if v.is_integer()
            else (f"{v:.4g}" if abs(v) < 1 else f"{round(v, 2):.2f}".rstrip("0").rstrip("."))
        )
    return str(v)


def year_label(y):
    return f"{y}-{(y + 1) % 100:02d}"


adm_rows, aid_rows, review = [], [], []
for r in sorted(rows, key=lambda r: int(r["school_id"])):
    base = {
        "school_id": r["school_id"],
        "cds_year": year_label(r["cds_year"]),
        "source_url": r["source_url"],
        "source_page": r.get("source_page") if (r.get("source_page") or "").startswith("http") else "",
        "retrieved_on": RETRIEVED,
    }
    a = dict(base)
    for k in ADM:
        if k in a:
            continue
        if k.startswith("factor_"):
            a[k] = r.get("c7_" + k[7:])
        else:
            a[k] = r.get(k)
    a["admit_rate"] = round(r["admits_total"] / r["applicants_total"], 4)
    if a.get("gpa_pct_375_plus") is None and a.get("gpa_pct_4_0") is not None and a.get("gpa_pct_375_399") is not None:
        a["gpa_pct_375_plus"] = round(a["gpa_pct_4_0"] + a["gpa_pct_375_399"], 2)
    a["federal_check"] = r.get("federal_note") or ""
    a["transfer_source_url"] = r.get("transfer_source_url") or r["source_url"]
    adm_rows.append(a)
    d = dict(base)
    # section-by-section postings: cite the file that holds section H, not the first file of the set
    d["source_url"] = r.get("aid_source_url") or r["source_url"]
    for out, src in AIDMAP:
        d[out] = r.get(src)
    if d.get("need_aid_awarded_ftfy") is not None and d.get("degree_seeking_ftfy"):
        d["pct_ftfy_need_aid"] = round(100 * d["need_aid_awarded_ftfy"] / d["degree_seeking_ftfy"], 1)
    if d.get("merit_recipients_ftfy") is not None and d.get("degree_seeking_ftfy"):
        d["pct_ftfy_merit_aid_no_need"] = round(100 * d["merit_recipients_ftfy"] / d["degree_seeking_ftfy"], 1)
    for k in ("pct_ftfy_need_aid", "pct_ftfy_merit_aid_no_need"):
        if d.get(k) is not None and d[k] > 100:
            d[k] = None
    if any(d.get(out) is not None for out, _ in AIDMAP):
        aid_rows.append(d)  # no row (rather than an empty one) when the file had no confirmed section H values
    for k, f in sorted(r.get("flags", {}).items()):
        review.append(
            {
                "school_id": r["school_id"],
                "cds_year": base["cds_year"],
                "field": k,
                "parser_value": fmt(f.get("parser")),
                "ai_value": fmt(f.get("ai")),
                "reason": f.get("why", "methods disagree"),
                "source_url": r["source_url"],
            }
        )


def write(name, cols, data):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for row in data:
            w.writerow({c: fmt(row.get(c)) for c in cols})


write("cds_admissions.csv", ADM, adm_rows)
write("cds_aid.csv", AID, aid_rows)
write("cds_review.csv", ["school_id", "cds_year", "field", "parser_value", "ai_value", "reason", "source_url"], review)
print(len(adm_rows), "schools;", len(review), "values left empty because the two methods disagreed")
