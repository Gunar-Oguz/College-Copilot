"""
Load two Federal Student Aid oversight datasets (studentaid.gov Data Center):

- heightened_cash_monitoring: institutions on Heightened Cash Monitoring (HCM1, HCM2) or
  Reimbursement, from FSA's quarterly list. FSA places a school on HCM for compliance concerns
  (late audits, severe findings, weak finances, accreditation trouble, ...); HCM2 is the stricter
  level (the school must pay students from its own funds before drawing federal aid).
- financial_responsibility_scores: financial responsibility composite scores (-1.0 to 3.0) for
  private nonprofit and for-profit institutions, from audited financial statements. 1.5-3.0 =
  financially responsible, 1.0-1.4 = "zone" (responsible with extra oversight), below 1.0 = not
  financially responsible. Public institutions are not scored.

Both lists are published per OPEID (institution-wide). Every IPEDS campus sharing the 6-digit
OPEID gets the row; branch campuses have shared_with_main_campus = true (federal_ids.Crosswalk).

The file names change with every release. HCM_URL / COMPOSITE_URLS pin the latest files seen
(December 2026); pass --hcm-url to use a newer quarterly list (see docs/data/FEDERAL_ADDITIONS.md).

Usage (from backend/):
    python load_fsa_oversight.py [--hcm-url URL --hcm-as-of YYYY-MM-DD]
"""

import argparse
import re
from datetime import date

from dotenv import load_dotenv

from database import get_db_connection
from federal_guard import guarded
from federal_ids import clean_opeid, load_crosswalk
from fsa_files import excel_date, read_sheets, table
from source_data import DATA_DIR, ROOT_DIR, download, replace_table

load_dotenv(ROOT_DIR / ".env")

FOLDER = DATA_DIR / "fsa"
HCM_URL = "https://studentaid.gov/sites/default/files/Schools-on-hcm-sep-2026.xlsx"
HCM_AS_OF = "2026-09-01"
HCM_SOURCE = {"name": "Heightened Cash Monitoring list, Federal Student Aid",
              "url": "https://studentaid.gov/data-center/school/hcm",
              "year": f"as of {HCM_AS_OF} (published quarterly)"}

# Award year label -> file; the first is the most recent (fiscal years ending 7/1/2022-6/30/2023).
COMPOSITE_URLS = {
    "2022_23": "https://studentaid.gov/sites/default/files/ay-22-23-composite-scores.xls",
    "2021_22": "https://studentaid.gov/sites/default/files/ay-21-22-composite-scores.xls",
    "2020_21": "https://studentaid.gov/sites/default/files/ay-20-21-composite-scores.xls",
}
COMPOSITE_SOURCE = {"name": "Financial Responsibility Composite Scores, Federal Student Aid",
                    "url": "https://studentaid.gov/data-center/school/composite-scores",
                    "year": "award year 2022-23 (fiscal years ending 7/2022-6/2023), with 2021-22 and 2020-21"}

HCM_COLUMNS = [
    ("school_id", "INTEGER PRIMARY KEY", "IPEDS UNITID, joins to schools.id. A school absent from this table was not on the list on as_of_date"),
    ("opeid", "TEXT", "8-digit OPEID on the FSA list"),
    ("fsa_institution_name", "TEXT", "Institution name on the FSA list"),
    ("shared_with_main_campus", "BOOLEAN", "True for a branch campus: the status belongs to the whole institution (all campuses sharing the 6-digit OPEID)"),
    ("monitoring_level", "TEXT", "'HCM1' (heightened cash monitoring 1), 'HCM2' (stricter: school pays students before drawing federal aid) or 'Reimbursement'"),
    ("reason", "TEXT", "FSA's reason, e.g. 'Financial Responsibility', 'Compliance Audit Late or Missing', 'Audit, Severe Findings', 'Administrative Capability', 'Accreditation Issues'"),
    ("institution_type", "TEXT", "Control per FSA: 'Public', 'Private Non-Profit', 'Proprietary' (for-profit), or foreign"),
    ("as_of_date", "DATE", "Date the list describes (FSA publishes it quarterly)"),
]

COMPOSITE_COLUMNS = [
    ("school_id", "INTEGER PRIMARY KEY", "IPEDS UNITID, joins to schools.id"),
    ("opeid", "TEXT", "8-digit OPEID on the FSA list"),
    ("fsa_institution_name", "TEXT", "Institution name on the FSA list"),
    ("shared_with_main_campus", "BOOLEAN", "True for a branch campus: the score belongs to the whole institution (all campuses sharing the 6-digit OPEID)"),
    ("institution_type", "TEXT", "'Non Profit' or 'Proprietary' (for-profit); public institutions are not scored"),
    ("composite_score", "NUMERIC", "Most recent composite score (-1.0 to 3.0), award year 2022-23 = fiscal year ending 7/1/2022-6/30/2023. NULL when the school was not in that year's list"),
    ("fiscal_year_end", "DATE", "End of the institution's fiscal year behind composite_score"),
    ("financial_responsibility", "TEXT", "From composite_score: 'Financially responsible' (1.5-3.0), 'Zone' (1.0-1.4, responsible with extra oversight), 'Not financially responsible' (below 1.0)"),
    ("composite_score_2021_22", "NUMERIC", "Composite score for fiscal years ending 7/1/2021-6/30/2022"),
    ("composite_score_2020_21", "NUMERIC", "Composite score for fiscal years ending 7/1/2020-6/30/2021"),
]

# Load guards (federal_guard). Sep 2026 HCM list: 502 rows; 2022-23 composite scores: 3,851 rows.
HCM_MIN_ROWS = 250
COMPOSITE_MIN_ROWS = 2000

LEVELS = {"HCM - Cash Monitoring 1": "HCM1", "HCM - Cash Monitoring 2": "HCM2"}


def monitoring_level(text) -> str | None:
    text = " ".join(str(text or "").split())
    if text in LEVELS:
        return LEVELS[text]
    if "reimburse" in text.lower():
        return "Reimbursement"
    match = re.search(r"Monitoring\s*([12])", text)
    return f"HCM{match.group(1)}" if match else None


def responsibility(score) -> str | None:
    if score is None:
        return None
    if score >= 1.5:
        return "Financially responsible"
    if score >= 1.0:
        return "Zone"
    return "Not financially responsible"


def hcm_records(sheets: dict[str, list[list]]) -> list[dict]:
    """One record per OPEID from the 'All HCM' and 'Reimbursement' sheets."""
    records = {}
    for name, rows in sheets.items():
        lowered = name.lower()
        if not (lowered.startswith("all hcm") or lowered.startswith("reimbursement")):
            continue
        for row in table(rows, "OPEID"):
            values = {k.replace(" ", "").upper(): v for k, v in row.items()}
            opeid = clean_opeid(values.get("OPEID"))
            level = monitoring_level(values.get("MONITORMETHOD") or values.get("STOPPAY/MONITORMETHOD")
                                     or ("Reimbursement" if lowered.startswith("reimbursement") else None))
            if not opeid or not level:
                continue
            records[opeid] = {
                "opeid": opeid, "name": str(values.get("INSTITUTIONNAME") or "").strip(), "level": level,
                "reason": " ".join(str(values.get("REASONONDESCRIPTION") or "").split()) or None,
                "type": str(values.get("INSTITUTIONTYPEDESC") or "").strip() or None,
            }
    return list(records.values())


def score_value(raw) -> float | None:
    """A composite score rounded to 0.1 (scores can be negative, so source_data.num is not used)."""
    try:
        return round(float(str(raw).strip()), 1)
    except (TypeError, ValueError):
        return None


def score_column(row: dict) -> str:
    return next(k for k in reversed(list(row)) if k.lower().startswith("composite score"))


def composite_records(rows: list[list]) -> dict[str, dict]:
    """OPEID -> {name, type, score, fiscal_year_end} for one award year's file."""
    out = {}
    for row in table(rows, "OPEID"):
        opeid = clean_opeid(row.get("OPEID"))
        if not opeid:
            continue
        out[opeid] = {"name": str(row.get("Institution Name") or "").strip(), "type": row.get("Institution Type"),
                      "score": score_value(row.get(score_column(row))),
                      "fiscal_year_end": excel_date(row.get("Institution Fiscal Year End"))}
    return out


def assign(crosswalk, opeids_in_order: list[str]) -> dict[int, tuple[str, bool]]:
    """UNITID -> (OPEID, shared) keeping a main-campus match over a branch match."""
    best: dict[int, tuple[str, bool]] = {}
    for opeid in opeids_in_order:
        for unitid, shared in crosswalk.institution(opeid):
            if unitid not in best or (best[unitid][1] and not shared):
                best[unitid] = (opeid, shared)
    return best


def hcm_rows(records: list[dict], crosswalk, as_of: date) -> list[tuple]:
    by_opeid = {r["opeid"]: r for r in records}
    rows = []
    for unitid, (opeid, shared) in sorted(assign(crosswalk, list(by_opeid)).items()):
        r = by_opeid[opeid]
        rows.append((unitid, opeid, r["name"], shared, r["level"], r["reason"], r["type"], as_of))
    return rows


def composite_rows(years: dict[str, dict[str, dict]], crosswalk) -> list[tuple]:
    labels = list(COMPOSITE_URLS)
    latest = years[labels[0]]
    opeids = list(latest) + [o for label in labels[1:] for o in years.get(label, {}) if o not in latest]
    rows = []
    for unitid, (opeid, shared) in sorted(assign(crosswalk, list(dict.fromkeys(opeids))).items()):
        current = latest.get(opeid)
        any_year = current or next(years[label][opeid] for label in labels[1:] if opeid in years.get(label, {}))
        score = current["score"] if current else None
        rows.append((unitid, opeid, any_year["name"], shared, any_year["type"], score,
                     current["fiscal_year_end"] if current else None, responsibility(score),
                     *[years.get(label, {}).get(opeid, {}).get("score") for label in labels[1:]]))
    return rows


def report_matches(label: str, records: list[dict], crosswalk) -> None:
    domestic = [r for r in records if not str(r.get("type") or "").startswith("Foreign")]
    matched = sum(1 for r in domestic if crosswalk.institution(r["opeid"]))
    print(f"  {label}: {len(records):,} institutions ({len(records) - len(domestic)} foreign), "
          f"{matched:,} of {len(domestic):,} U.S. institutions matched to IPEDS")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hcm-url", default=HCM_URL, help="Quarterly HCM list (.xlsx/.xls) on studentaid.gov")
    parser.add_argument("--hcm-as-of", default=HCM_AS_OF, help="Date the HCM list describes (YYYY-MM-DD)")
    parser.add_argument("--allow-shrink", action="store_true",
                        help="Accept a load more than 20%% smaller than the current tables (check the source first)")
    args = parser.parse_args(argv)

    crosswalk = load_crosswalk()
    hcm_file = download(args.hcm_url, FOLDER / args.hcm_url.rsplit("/", 1)[-1].replace(" ", "_"))
    hcm = hcm_rows(hcm_records(read_sheets(hcm_file)), crosswalk, date.fromisoformat(args.hcm_as_of))

    years = {}
    for label, url in COMPOSITE_URLS.items():
        sheets = read_sheets(download(url, FOLDER / url.rsplit("/", 1)[-1]))
        years[label] = composite_records(next(iter(sheets.values())))
    composite = composite_rows(years, crosswalk)
    report_matches("HCM list", hcm_records(read_sheets(hcm_file)), crosswalk)
    report_matches("composite scores (latest year)", [{"opeid": o} for o in years[next(iter(COMPOSITE_URLS))]], crosswalk)

    source = dict(HCM_SOURCE, year=f"as of {args.hcm_as_of} (published quarterly)")
    with get_db_connection() as conn:
        # Both tables are checked before either is replaced, so a bad file never leaves them out of step.
        guarded(conn, "heightened_cash_monitoring", HCM_COLUMNS, hcm, args.allow_shrink, min_rows=HCM_MIN_ROWS,
                required=("school_id", "opeid", "monitoring_level", "as_of_date"))
        guarded(conn, "financial_responsibility_scores", COMPOSITE_COLUMNS, composite, args.allow_shrink,
                min_rows=COMPOSITE_MIN_ROWS, required=("school_id", "opeid"), min_share={"composite_score": 0.5})
        replace_table(
            conn, "heightened_cash_monitoring", HCM_COLUMNS, hcm,
            "Schools on Federal Student Aid Heightened Cash Monitoring (HCM1/HCM2) or Reimbursement on "
            "as_of_date: a federal oversight status for compliance or financial concerns. Only listed schools "
            "appear; a school not in this table was not on the list. HCM is not a closure or a loss of aid "
            "eligibility, and it says nothing about teaching quality.",
            source,
        )
        replace_table(
            conn, "financial_responsibility_scores", COMPOSITE_COLUMNS, composite,
            "Federal Student Aid financial responsibility composite scores (-1.0 to 3.0) of private nonprofit "
            "and for-profit institutions, computed from audited financial statements: 1.5-3.0 financially "
            "responsible, 1.0-1.4 'zone', below 1.0 not financially responsible. Public colleges are not "
            "scored. Measures financial health, not educational quality.",
            COMPOSITE_SOURCE,
        )


if __name__ == "__main__":
    main()
