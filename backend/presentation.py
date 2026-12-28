"""Turn result rows into display blocks (stat tiles, bars, comparisons, tables).

Every number shown is formatted here from the rows, never written by the model.
"""

import re
from datetime import date

from clock import eastern_today
from column_labels import FORMATS, LABELS, VALUE_LABELS
from decimal import ROUND_HALF_UP, Decimal

HIDDEN_COLUMNS = {"id", "school_id", "unitid", "role", "year", "latitude", "longitude", "carnegie_class", "highest_degree",  # noqa: E501
                  "source_url", "transfer_source_url", "deadline_source_url", "source_page", "retrieved_on", "opeid",
                  "field_level", "loan_repayment_rate"}  # discontinued Scorecard field, never shown
TEXT_COLUMNS = {"name", "title", "soc_code", "city", "state", "program_name", "credential_name", "cip_code", "school_url"}  # noqa: E501
MAX_BARS = 25
MAX_COMPARE_SCHOOLS = 6
MIN_COMPARE_METRICS = 2
MAX_DEADLINE_SCHOOLS = 3  # more schools than this share one table

YES_NO = {True: "Yes", False: "No"}
DEADLINE_LABELS = {
    "early_decision": "Early Decision", "early_decision_2": "Early Decision II", "early_action": "Early Action",
    "restrictive_early_action": "Restrictive Early Action", "regular": "Regular Decision",
    "rolling": "Rolling admission", "priority": "Priority deadline",
}
OWNERSHIP_LABELS = {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}
DEADLINE_CONFIRM = "Confirm on the school's admissions site"
# Columns loaded only for some years of schools; elsewhere NULL means "not loaded", not "not reported".
LOADED_YEARS = {"completion_rate": {"2024-25"}, "earnings_median_10yr": {"2020-21", "2024-25"}}
NOT_AVAILABLE = "Not available for this year"

# column -> (label, format, better): better is "higher", "lower" or None
COLUMNS = {
    "name": ("School", "text", None),
    # program_awards (IPEDS Completions via College Scorecard): counts of degrees, so "most" is the top
    "awards_latest": ("Degrees awarded", "int", "higher"),
    "degrees_awarded": ("Degrees awarded", "int", "higher"),
    "awards_prior": ("Degrees awarded (year before)", "int", None),
    "prior_award_year": ("Earlier award year", "text", None),
    "city": ("City", "text", None),
    "state": ("State", "text", None),
    "ownership": ("Type", "ownership", None),
    "admission_rate": ("Acceptance rate", "percent", None),
    "sat_average": ("Average SAT", "int", None),
    "act_median": ("Median ACT", "int", None),
    "cost_avg_net_price": ("Average net price (after grants)", "net_price", "lower"),
    "cost_net_price_income_0_30k": ("Net price, income $0-30k", "net_price", "lower"),
    "cost_net_price_income_30_48k": ("Net price, income $30-48k", "net_price", "lower"),
    "cost_net_price_income_48_75k": ("Net price, income $48-75k", "net_price", "lower"),
    "cost_net_price_income_75_110k": ("Net price, income $75-110k", "net_price", "lower"),
    "cost_net_price_income_110k_plus": ("Net price, income $110k+", "net_price", "lower"),
    "completion_rate": ("Graduation rate", "percent", "higher"),
    "retention_rate": ("Retention rate", "percent", "higher"),
    "transfer_rate": ("Transfer rate", "percent", None),
    "earnings_median_10yr": ("Median earnings 10 yrs after starting college", "money", "higher"),
    "earnings_6yr": ("Median earnings (6 yrs)", "money", "higher"),
    "earnings_8yr": ("Median earnings (8 yrs)", "money", "higher"),
    # College Scorecard field of study: measured after completing the program (inspection M3)
    "earnings_median_1yr": ("Median earnings 1 yr after graduating", "money", "higher"),
    "earnings_median_4yr": ("Median earnings 4 yrs after graduating", "money", "higher"),
    "student_size": ("Students", "int", None),
    "undergraduate_size": ("Undergraduates", "int", None),
    "pell_grant_rate": ("Pell grant recipients", "percent", None),
    "federal_loan_rate": ("Students with federal loans", "percent", None),
    "avg_loan_amount": ("Median debt of graduates", "money", "lower"),
    "debt_median": ("Median debt", "money", "lower"),
    "debt_monthly_payment": ("Monthly loan payment", "money", "lower"),
    "first_gen_rate": ("First-generation (federal aid applicants, 2015-17)", "percent", None),
    "part_time_rate": ("Part-time students", "percent", None),
    "female_share": ("Women (federal aid students, 2015-17)", "percent", None),
    "distance_miles": ("Distance", "miles", None),
    "value_ratio": ("Earnings per $1 of net price", "number", "higher"),
    "copilot_score": ("CollegeCopilot Score", "score100", "higher"),
    "copilot_rank": ("CollegeCopilot rank", "rank", None),
    "criminal_offenses_per_1000_students": ("On-campus crimes per 1,000 students", "number", "lower"),
    "similarity": ("Similarity", "score", "higher"),
    "similar_on": ("Similar on", "list", None),
    # Common Data Set (each college's own report; percents are 0-100)
    "cds_year": ("Common Data Set year", "text", None),
    "admit_rate": ("Acceptance rate (CDS)", "percent", None),
    "applicants_total": ("Applicants", "int", None),
    "admits_total": ("Admitted", "int", None),
    "enrolled_total": ("Enrolled first-years", "int", None),
    "gpa_average": ("Average high school GPA", "gpa", None),
    "gpa_submitted_pct": ("First-years who sent a GPA", "pct100", None),
    "gpa_pct_4_0": ("First-years with a 4.0 GPA", "pct100", None),
    "gpa_pct_375_399": ("GPA 3.75-3.99", "pct100", None),
    "gpa_pct_375_plus": ("GPA 3.75 and higher", "pct100", None),
    "gpa_pct_350_374": ("GPA 3.50-3.74", "pct100", None),
    "gpa_pct_325_349": ("GPA 3.25-3.49", "pct100", None),
    "gpa_pct_300_324": ("GPA 3.00-3.24", "pct100", None),
    "gpa_pct_250_299": ("GPA 2.50-2.99", "pct100", None),
    "gpa_pct_200_249": ("GPA 2.00-2.49", "pct100", None),
    "gpa_pct_100_199": ("GPA 1.00-1.99", "pct100", None),
    "gpa_pct_below_100": ("GPA below 1.0", "pct100", None),
    "rank_top_tenth_pct": ("In top 10% of high school class", "pct100", None),
    "rank_top_quarter_pct": ("In top 25% of high school class", "pct100", None),
    "rank_top_half_pct": ("In top half of high school class", "pct100", None),
    "rank_submitted_pct": ("First-years who sent a class rank", "pct100", None),
    "ed_applicants": ("Early decision applicants", "int", None),
    "ed_admits": ("Admitted early decision", "int", None),
    "ed_admit_rate": ("Early decision acceptance rate", "percent", None),
    "ea_applicants": ("Early action applicants", "int", None),
    "ea_admits": ("Admitted early action", "int", None),
    "ea_admit_rate": ("Early action acceptance rate", "percent", None),
    "waitlist_offered": ("Offered a waitlist spot", "int", None),
    "waitlist_accepted": ("Accepted a waitlist spot", "int", None),
    "waitlist_admitted": ("Admitted from the waitlist", "int", None),
    "waitlist_admit_rate": ("Waitlist admit rate", "percent", None),
    "transfer_applicants": ("Transfer applicants", "int", None),
    "transfer_admits": ("Transfers admitted", "int", None),
    "transfer_enrolled": ("Transfers enrolled", "int", None),
    "transfer_admit_rate": ("Transfer acceptance rate", "percent", None),
    "pct_need_met_ftfy": ("Average share of need met (first-years)", "pct100", "higher"),
    "pct_need_met_ft": ("Average share of need met (all undergraduates)", "pct100", "higher"),
    "avg_aid_package_ftfy": ("Average aid package (first-years with need)", "money", "higher"),
    "avg_aid_package_ft": ("Average aid package (undergraduates with need)", "money", "higher"),
    "avg_need_grant_ftfy": ("Average need-based grant (first-years)", "money", "higher"),
    "avg_need_grant_ft": ("Average need-based grant (undergraduates)", "money", "higher"),
    "merit_recipients_ftfy": ("First-years without need given merit aid", "int", None),
    "avg_merit_award_ftfy": ("Average merit award (first-years without need)", "money", "higher"),
    "avg_merit_award_ft": ("Average merit award (undergraduates without need)", "money", "higher"),
    "pct_ftfy_merit_aid_no_need": ("First-years given merit aid without need", "pct100", None),
    "pct_ftfy_need_aid": ("First-years with need given aid", "pct100", None),
    "need_fully_met_ftfy": ("First-years with need fully met", "int", None),
    # Census PSEO (2023 dollars, measured after graduation)
    "y1_earnings_median": ("Median earnings 1 yr after graduation (2023 dollars)", "money", "higher"),
    "y5_earnings_median": ("Median earnings 5 yrs after graduation (2023 dollars)", "money", "higher"),
    "y10_earnings_median": ("Median earnings 10 yrs after graduation (2023 dollars)", "money", "higher"),
    "y1_earnings_p25": ("25th percentile earnings 1 yr after graduation (2023 dollars)", "money", None),
    "y1_earnings_p75": ("75th percentile earnings 1 yr after graduation (2023 dollars)", "money", None),
    "y5_earnings_p25": ("25th percentile earnings 5 yrs after graduation (2023 dollars)", "money", None),
    "y5_earnings_p75": ("75th percentile earnings 5 yrs after graduation (2023 dollars)", "money", None),
    "y10_earnings_p25": ("25th percentile earnings 10 yrs after graduation (2023 dollars)", "money", None),
    "y10_earnings_p75": ("75th percentile earnings 10 yrs after graduation (2023 dollars)", "money", None),
    "y1_graduates_employed": ("Graduates counted (1 yr)", "int", None),
    "y5_graduates_employed": ("Graduates counted (5 yrs)", "int", None),
    "y10_graduates_employed": ("Graduates counted (10 yrs)", "int", None),
    "y1_cohort": ("Graduating classes (1 yr)", "text", None),
    "y5_cohort": ("Graduating classes (5 yrs)", "text", None),
    "y10_cohort": ("Graduating classes (10 yrs)", "text", None),
    "field_name": ("Field of study", "text", None),
    "degree_level": ("Degree level", "text", None),
    # Federal Student Aid oversight
    "monitoring_level": ("Federal cash monitoring level", "text", None),
    "composite_score": ("Federal financial responsibility score (-1 to 3)", "score1", None),
    "financial_responsibility": ("Financial responsibility", "text", None),
    "closed_date": ("Closed on", "date", None),
    "as_of_date": ("As of", "date", None),
    "fiscal_year_end": ("Fiscal year ending", "date", None),
    # State grant programs
    "program_name": ("Program", "text", None),
    "award_amount": ("Award", "text", None),
    "award_year": ("Award year", "text", None),
    "aid_basis": ("Based on", "text", None),
    "application_deadline": ("How and when to apply", "text", None),
}


# Shorter column headings for answer tables (the full label stays as the heading's tooltip and in tiles).
# PSEO answers always carry a note saying the amounts are in 2023 dollars, measured after graduation.
TABLE_LABELS = {
    "y1_earnings_median": "Median, 1 yr after graduation",
    "y5_earnings_median": "Median, 5 yrs after graduation",
    "y10_earnings_median": "Median, 10 yrs after graduation",
    "y1_earnings_p25": "25th \1 graduation",
    "y1_earnings_p75": "75th \1 graduation",
    "y5_earnings_p25": "25th \1 graduation",
    "y5_earnings_p75": "75th \1 graduation",
    "y10_earnings_p25": "25th \1 graduation",
    "y10_earnings_p75": "75th \1 graduation",
}


# Database abbreviations spelled out when a computed column has no label (e.g. "with_need_ftfy" -> "with need
# (first-years)"). Inspection: cards showed "With need ftfy", "Sat 25th composite".
_ABBREVIATIONS = [
    (r"\bftfy\b", "(first-years)"), (r"\bft\b", "(full-time)"), (r"\bpct\b", "percent"),
    (r"\bavg\b", "average"), (r"\bnum\b", "number of"), (r"\bsat\b", "SAT"), (r"\bact\b", "ACT"),
    (r"\bgpa\b", "GPA"), (r"\bed\b", "early decision"), (r"\bea\b", "early action"), (r"\bcds\b", "CDS"),
    (r"\b(\d+)yr\b", r"\1-year"), (r"\b(25th|75th|10th|90th)\b", r"\1 percentile"), (r"\bamount\b", ""),
    (r"\bshare\b", "(share)"), (r"\btotal\b", "(total)"), (r"\bfy(\d{4})\b", r"\1"), (r"\brd\b", "research"),
]


def _humanize(key: str) -> str:
    text = key.replace("_", " ").strip().lower()
    for pattern, plain in _ABBREVIATIONS:
        text = re.sub(pattern, plain, text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1].upper() + text[1:]


def column_meta(key: str, sample=None) -> tuple[str, str, str | None]:
    if key in COLUMNS:
        return COLUMNS[key]
    label = LABELS.get(key) or _humanize(key)
    if key in FORMATS:
        return label, FORMATS[key], None
    if isinstance(sample, bool):
        return label, "yesno", None
    if isinstance(sample, date):
        return label, "date", None
    if key in TEXT_COLUMNS or isinstance(sample, str):
        return label, "text", None
    if isinstance(sample, list):
        return label, "list", None
    if re.search(r"rate|share|pct|percent", key):
        return label, "percent", None
    if re.search(r"price|cost|earning|salary|debt|loan|amount|payment|tuition|income", key):
        return label, "money", None
    if re.search(r"count|number|total|size", key):
        return label, "int", None
    return label, "number", None


def _to_float(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    return None


def format_value(value, fmt: str) -> str:
    if value is None:
        return "Not reported"
    if fmt == "list":
        return ", ".join(str(v) for v in value) if value else "-"
    if fmt == "ownership":
        return OWNERSHIP_LABELS.get(value, str(value))
    if fmt == "yesno":
        return YES_NO.get(value, str(value))
    if fmt == "date" and isinstance(value, date):
        return f"{value:%B} {value.day}, {value.year}"
    number = _to_float(value)
    if isinstance(value, str) and value in VALUE_LABELS:
        return VALUE_LABELS[value]  # "very_important" -> "Very important"
    if fmt == "text" or number is None:
        return str(value)
    if fmt == "pct100":  # already 0-100 (Common Data Set percents)
        return f"{Decimal(str(value)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"
    if fmt == "gpa":
        return f"{number:.2f}"
    if fmt == "score1":
        return f"{number:.1f}"
    if fmt == "percent":
        # Values above 1 are already percentages (e.g. a model computed rate * 100).
        pct = Decimal(str(value)) * (100 if abs(number) <= 1 else 1)
        return f"{pct.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"
    if fmt == "net_price" and number < 0:
        return "$0 (grants exceed cost)"  # grants are larger than the cost of attendance
    if fmt in ("money", "net_price"):
        sign = "-" if number < 0 else ""
        return f"{sign}${abs(number):,.0f}"
    if fmt == "int":
        return f"{number:,.0f}"
    if fmt == "miles":
        return f"{number:,.1f} mi"
    if fmt == "score":
        return f"{number * 100:.0f}%"
    if fmt == "score100":
        return f"{number:.1f}"
    if fmt == "rank":
        return f"#{number:,.0f}"
    return f"{number:,.0f}" if number == int(number) else f"{number:,.2f}"


def display_value(row: dict, key: str, fmt: str) -> str:
    """format_value, but a NULL in a year where the column isn't loaded at all says so."""
    if row.get(key) is None and key in LOADED_YEARS and row.get("year") and row["year"] not in LOADED_YEARS[key]:
        return NOT_AVAILABLE
    return format_value(row.get(key), fmt)


def _all_keys(rows: list[dict]) -> list[str]:
    return list(dict.fromkeys(k for row in rows for k in row))


def _visible_columns(rows: list[dict], highlight: str | None) -> list[str]:
    keys = [k for k in _all_keys(rows) if k not in HIDDEN_COLUMNS]
    if "field_name" in keys and "cip_code" in keys:
        keys.remove("cip_code")  # the field's name says the same thing in words
    if len({r.get("year") for r in rows}) > 1:
        keys.insert(0, "year")
    ordered = [k for k in ("name", "title", "field_name", "state") if k in keys]
    # Earnings 1, 5 and 10 years after graduation stay in time order rather than moving the asked one first.
    if highlight in keys and highlight not in ordered and not re.match(r"y(1|5|10)_", highlight):
        ordered.append(highlight)
    return ordered + [k for k in keys if k not in ordered]


def _metric_columns(rows: list[dict], columns: list[str]) -> list[str]:
    metrics = []
    for key in columns:
        sample = next((r[key] for r in rows if r.get(key) is not None), None)
        _, fmt, _ = column_meta(key, sample)
        if fmt not in ("text", "list", "ownership", "yesno", "date") and sample is not None:
            metrics.append(key)
    return metrics


def _school_id(row: dict) -> int | None:
    """The school a row describes (for the Save button), or None for non-school rows."""
    value = row.get("id", row.get("school_id", row.get("unitid")))
    return value if isinstance(value, int) and row.get("name") else None


def _label_for_row(row: dict) -> str:
    return str(row.get("name") or row.get("program_name") or row.get("title") or row.get("school_type") or row.get("state") or "Result")  # noqa: E501


def _stats_block(row: dict, columns: list[str]) -> dict:
    items = []
    for key in columns:
        if key in ("name",):
            continue
        label, fmt, _ = column_meta(key, row.get(key))
        items.append({"label": label, "display": display_value(row, key, fmt)})
    return {"type": "stats", "title": row.get("name"), "school_id": _school_id(row), "items": items}


def _bars_block(rows: list[dict], metric: str) -> dict | None:
    values = [r for r in rows if _to_float(r.get(metric)) is not None]
    if len(values) < 2 or len(values) > MAX_BARS:
        return None
    label, fmt, _ = column_meta(metric, values[0][metric])
    numbers = [_to_float(r[metric]) for r in values]
    if min(numbers) < 0:
        return None
    return {
        "type": "bars",
        "title": label,
        "max": max(numbers) or 1,
        "items": [
            {"label": _label_for_row(r), "school_id": _school_id(r), "value": _to_float(r[metric]),
             "display": format_value(r[metric], fmt)}
            for r in values
        ],
    }


def _compare_block(rows: list[dict], metrics: list[str]) -> dict:
    out_rows = []
    for key in metrics:
        sample = next((r[key] for r in rows if r.get(key) is not None), None)
        label, fmt, better = column_meta(key, sample)
        numbers = [_to_float(r.get(key)) for r in rows]
        present = [n for n in numbers if n is not None]
        best = None
        if better and len(present) >= 2 and len(set(present)) > 1:
            best = max(present) if better == "higher" else min(present)
        out_rows.append({
            "label": label,
            "cells": [
                {"display": display_value(r, key, fmt), "best": best is not None and n == best}
                for r, n in zip(rows, numbers)
            ],
        })
    return {
        "type": "compare",
        "schools": [_label_for_row(r) for r in rows],
        "school_ids": [_school_id(r) for r in rows],
        "rows": out_rows,
    }


def _table_block(rows: list[dict], columns: list[str]) -> dict:
    # Several rows for one school (earnings by major, say): the school's name goes above the table once,
    # and the rows start with what tells them apart, so the table fits without scrolling sideways.
    title = title_id = None
    names = {r.get("name") for r in rows}
    if len(rows) > 1 and len(names) == 1 and None not in names and "name" in columns and "field_name" in columns:
        title, title_id = rows[0]["name"], _school_id(rows[0])
        columns = [c for c in columns if c != "name"]
    metas = []
    for key in columns:
        sample = next((r[key] for r in rows if r.get(key) is not None), None)
        metas.append((key, *column_meta(key, sample)))
    block = {
        "type": "table",
        "columns": [{"label": TABLE_LABELS.get(key, label), "full_label": label,
                     "numeric": fmt not in ("text", "list", "ownership", "yesno", "date")}
                    for key, label, fmt, _ in metas],
        "rows": [
            {
                "reference": r.get("role") == "reference",
                "school_id": None if title else _school_id(r),
                "cells": [display_value(r, key, fmt) for key, _, fmt, _ in metas],
            }
            for r in rows
        ],
    }
    if title:
        block.update(title=title, title_school_id=title_id, first_is_school=False)
    return block


def _deadline_type(row: dict) -> str:
    kind = row.get("deadline_type")
    label = DEADLINE_LABELS.get(kind, _humanize(str(kind or "Deadline")))
    notes = str(row.get("notes") or "").lower()
    return f"{label} (binding)" if "binding" in notes and "non-binding" not in notes else label


def _deadline_date(row: dict) -> str:
    value = row.get("deadline_date")
    if value is None:
        return "Rolling" if row.get("deadline_type") == "rolling" else "Not reported"
    return format_value(value, "date")


def today() -> date:
    """Today in U.S. Eastern time, the same day the question limits use (a function so tests can fix it)."""
    return eastern_today()


def deadline_passed(day) -> bool:
    return isinstance(day, date) and day < today()


def mark_deadlines(rows: list[dict]) -> list[dict]:
    """Deadline rows with passed true/false, upcoming first, then by date (rolling and undated last)."""
    marked = [{**r, "passed": deadline_passed(r.get("deadline_date"))} for r in rows]
    return sorted(marked, key=lambda r: (r["passed"], *_by_date(r)))


def _by_date(row: dict) -> tuple:
    return row.get("deadline_date") is None, row.get("deadline_date") or date.min


def _deadline_blocks(rows: list[dict]) -> list[dict]:
    """Application deadlines: a "Deadline Type | Date" table per school, or one table for many schools."""
    groups: dict = {}
    for row in mark_deadlines(rows):
        key = row.get("id", row.get("school_id", row.get("unitid"))) or row.get("name")
        groups.setdefault(key, []).append(row)
    if len(groups) > MAX_DEADLINE_SCHOOLS:
        marked = [{**r, "passed": deadline_passed(r.get("deadline_date"))} for r in rows]  # keeps the query's order
        return [{
            "type": "table",
            "columns": [{"label": label, "numeric": False} for label in ("School", "Deadline Type", "Date")],
            "rows": [{"reference": False, "school_id": _school_id(r), "passed": r["passed"],
                      "cells": [str(r.get("name") or "Not reported"), _deadline_type(r),
                                _deadline_date(r) + (" (Passed)" if r["passed"] else "")]}
                     for r in sorted(marked, key=lambda r: r["passed"])],
            "cycle": next((r["cycle"] for r in rows if r.get("cycle")), None),
            "note": DEADLINE_CONFIRM,
        }]
    return [
        {
            "type": "deadlines",
            "title": school_rows[0].get("name"),
            "school_id": _school_id(school_rows[0]),
            "rows": [{"type": _deadline_type(r), "date": _deadline_date(r), "passed": r["passed"]}
                     for r in school_rows],
            "cycle": next((r["cycle"] for r in school_rows if r.get("cycle")), None),
            "note": DEADLINE_CONFIRM,
        }
        for school_rows in groups.values()
    ]


def pick_highlight(rows: list[dict], requested: str | None) -> str | None:
    if not rows:
        return None
    metrics = _metric_columns(rows, [k for k in _all_keys(rows) if k not in HIDDEN_COLUMNS])
    if requested in metrics:
        return requested
    if "similarity" in metrics:
        return "similarity"
    return metrics[0] if metrics else None


def build_blocks(rows: list[dict], highlight: str | None = None) -> list[dict]:
    if not rows:
        return []
    if all({"deadline_type", "deadline_date"} <= r.keys() for r in rows):
        return _deadline_blocks(rows)
    highlight = pick_highlight(rows, highlight)
    columns = _visible_columns(rows, highlight)
    metrics = _metric_columns(rows, columns)

    if len(rows) == 1:
        return [_stats_block(rows[0], columns)]

    is_similarity = any(r.get("role") == "reference" for r in rows)
    # Several rows for one school (e.g. earnings by major) are labeled by school name, so compare cards and
    # bars would show the same name twice: show them as a table, where field_name tells them apart.
    ids = [r.get("id") for r in rows]
    one_school_per_row = None in ids or len(set(ids)) == len(ids)
    if (not is_similarity and one_school_per_row and len(rows) <= MAX_COMPARE_SCHOOLS
            and len(metrics) >= MIN_COMPARE_METRICS):
        return [_compare_block(rows, metrics)]

    blocks = []
    if highlight in metrics and one_school_per_row:
        bars = _bars_block(rows, highlight)
        if bars:
            blocks.append(bars)
    blocks.append(_table_block(rows, columns))
    return blocks


_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?(?:k\b|\s(?:million|billion)\b)?", re.IGNORECASE)
_MULTIPLIERS = {"k": 1e3, "million": 1e6, "billion": 1e9}


def _canonical(number: float) -> str:
    return f"{abs(number):.2f}".rstrip("0").rstrip(".")


def _half_up(value, scale: int, digits: int) -> float:
    exponent = Decimal(1).scaleb(-digits)
    return float((Decimal(str(value)) * scale).quantize(exponent, rounding=ROUND_HALF_UP))


def _number_forms(value) -> set[str]:
    """Ways a number may appear in prose: raw, rounded, and as a percentage."""
    number = _to_float(value)
    if number is None:
        return set()
    candidates = [number, round(number), round(number, 1), _half_up(value, 1, 0), _half_up(value, 1, 1)]
    if abs(number) <= 1:
        pct = number * 100
        # Half-up like format_value: 0.0455 shows as 4.6%, which float round() would make 4.5.
        candidates += [pct, round(pct), round(pct, 1), _half_up(value, 100, 0), _half_up(value, 100, 1)]
    for scale in (1e6, 1e9):
        if abs(number) >= scale:
            candidates += [round(number / scale, digits) * scale for digits in (0, 1, 2)]
    return {_canonical(c) for c in candidates}


MAX_DIFFERENCE_ROWS = 6  # comparisons of a few schools may state the gap ("about $7,700 a year cheaper")


def difference_forms(rows: list[dict]) -> set[str]:
    """Gaps between two schools' values of the same measure, as a comparison may state them: exact, in percentage
    points for rates, and money rounded to the nearest $100 or $1,000 (inspection m8: name the cheaper school and
    by how much). Only for a handful of rows, so a wrong number rarely matches by chance."""
    if len(rows) < 2:
        return set()
    if len(rows) > MAX_DIFFERENCE_ROWS:
        rows = rows[:3]  # a long list: only the gaps between its top results ("$7,464 less than the top school")
    out: set[str] = set()
    for key in (k for k in _all_keys(rows) if k not in HIDDEN_COLUMNS):
        values = [v for v in (_to_float(r.get(key)) for r in rows) if v is not None]
        for i, a in enumerate(values):
            for b in values[i + 1:]:
                gap = abs(a - b)
                if gap == 0:
                    continue
                out |= _number_forms(gap)
                if abs(a) <= 1 and abs(b) <= 1:  # rates: the gap in percentage points
                    out |= _number_forms(gap * 100)
                if gap >= 1000:
                    out |= {_canonical(round(gap, -2)), _canonical(round(gap, -3))}
    return out


def _tokens(text: str) -> list[tuple[str, str]]:
    """(token, normalized value) for each number in text; "60k" is 60,000, "$2.5 billion" 2.5e9."""
    tokens = []
    for token in _NUMBER_RE.findall(text):
        digits, suffix = re.match(r"([\d,.]+)\s?([a-z]*)", token, re.IGNORECASE).group(1, 2)
        number = float(digits.replace(",", "")) * _MULTIPLIERS.get(suffix.lower(), 1)
        tokens.append((token, _canonical(number)))
    return tokens


# Claims the data can't support: outside rankings, and salaries "after graduation" (earnings are measured
# from when students started college).
_CLAIM_RE = re.compile(r"#\s?1\b|\branked\b|\bnumber one\b|\bafter graduation\b|\bstarting salar(?:y|ies)\b",
                       re.IGNORECASE)
_UNITS = "one|two|three|four|five|six|seven|eight|nine"
_TEENS = "ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
# Spelled-out numbers can't be checked against the data, so the summary must use digits. A bare "one" is
# left alone: "one of the most selective" and "no one" are ordinary English.
_WORD_VALUES = {w: i for i, w in enumerate(_UNITS.split("|"), 1)} | \
    {w: i for i, w in enumerate(_TEENS.split("|"), 10)} | {w: i * 10 for i, w in enumerate(_TENS.split("|"), 2)}


def _word_value(word: str) -> str | None:
    """'six' -> '6', 'twenty-five' -> '25' (None for 'half', 'percent', ...)."""
    parts = re.split(r"[\s-]+", word.lower())
    if not all(p in _WORD_VALUES for p in parts):
        return None
    return str(sum(_WORD_VALUES[p] for p in parts))


_NUMBER_WORD_RE = re.compile(rf"\b(?:(?:{_TENS})(?:[\s-](?:{_UNITS}))?|{_TEENS}|{_UNITS.removeprefix('one|')}|"
                             rf"hundred|thousand|half|quarter|thirds?|percent)\b", re.IGNORECASE)


def _words(text: str) -> set[str]:
    return {w.lower() for w in _NUMBER_WORD_RE.findall(text)}


def unsupported_numbers(summary: str, rows: list[dict], context: str) -> list[str]:
    """Numbers in the summary that don't appear in the rows or the context text.

    Also returned: spelled-out numbers not in the rows or context ("ninety percent"), claims the data
    can't support ("#1", "ranked", "after graduation") and, for one school, a percentage credited to the
    wrong measure ("graduation rate" with the retention rate's value).
    """
    # Numbers inside column names and labels ("10 yrs", "income $48-75k") are allowed too.
    keys = _all_keys(rows)
    labels = " ".join(keys + [column_meta(k)[0] for k in keys])
    allowed = {str(len(rows))} | {norm for _, norm in _tokens(f"{context} {labels}")}
    allowed_words = _words(f"{context} {labels}")
    for row in rows:
        for value in row.values():
            for v in value if isinstance(value, list) else [value]:
                if isinstance(v, str) or hasattr(v, "isoformat"):  # text, dates
                    allowed |= {norm for _, norm in _tokens(str(v))}
                    allowed_words |= _words(str(v))
                else:
                    allowed |= _number_forms(v)
    if any(re.search(r"_(?:25th|75th)\b", k) for k in keys):
        allowed.add("50")  # 25th-75th percentile = the "middle 50%" (QA v3: Michigan SAT range summary dropped)
    if any("ratio" in k for k in keys):
        allowed.add("1")  # a student-faculty ratio of 6 is written "6 to 1"
    if any(k.startswith("cost_net_price_income_") for k in keys):  # "families earning $75,001 to $110,000"
        allowed |= {"30000", "30001", "48000", "48001", "75000", "75001", "110000", "110001"}
    allowed |= difference_forms(rows)
    allowed |= derived_forms(summary, rows, allowed)
    bad = [token for token, norm in _tokens(summary) if norm not in allowed]
    # "percent" after digits ("92.6 percent") is a number already checked above.
    text = re.sub(r"(\d)\s+percent\b", r"\1%", summary, flags=re.IGNORECASE)
    # PSEO earnings are measured 1, 5 and 10 years after graduation, so "five years"/"ten-year" names a column.
    # So are College Scorecard field-of-study earnings (programs.earnings_median_1yr/4yr), measured after completion.
    after_graduation_ok = any(re.match(r"y(1|5|10)_earnings|earnings_median_[14]yr$", k) for k in keys)
    words_text = (re.sub(r"\b(?:five|ten)(?=[\s-]+years?\b)", "", text, flags=re.IGNORECASE)
                  if after_graduation_ok else text)
    # A spelled-out number is fine when its digits are (e.g. "six-year graduation rate" for a "6-year" column, "two
    # programs" for two results): QA v3 found good summaries dropped for these.
    bad += [m.group(0) for m in _NUMBER_WORD_RE.finditer(words_text)
            if m.group(0).lower() not in allowed_words and _word_value(m.group(0)) not in allowed
            and not (m.group(0).lower() == "third" and not re.match(r"\s+of\b", words_text[m.end():]))]  # ordinal
    # PSEO earnings are measured after graduation, so that phrase is true for them (and only for them).
    bad += [m.group(0) for m in _CLAIM_RE.finditer(summary)
            if not (after_graduation_ok and m.group(0).lower() == "after graduation")]
    return bad + mislabeled_percentages(text, rows) + derived_stat_problems(text, rows, context)


# ---------- derived statistics: percentages, "A of B" and "N times" must agree with the rows ----------
# Inspection B2 (2026-12-27): "65.3% of first-year students with need had their need fully met (549 of 3,311)".
# Every number was in the data, but 549 / 3,311 is 16.6%: 65.3% is the average share of need met.

_OF_PAIR = r"(\d[\d,]*)\s+(?:of|out of)\s+(?:the\s+|its\s+|their\s+|all\s+)?(\d[\d,]*)(?![\d.]|\s?%)"
_OF_RE = re.compile(_OF_PAIR, re.IGNORECASE)
_PCT_TOKEN_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?%")
_TIMES_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:times|x)\b|\b(twice|double|triple)\b(?=\s+(?:as|the|that))",
                       re.IGNORECASE)
_TIMES_WORDS = {"twice": 2.0, "double": 2.0, "triple": 3.0}
_CLAUSE_SPLIT_RE = re.compile(r";|(?<=[.!?])\s+(?=[A-Z])")
# A phrase that names one measure, and the columns that hold a different measure it must not be given.
_PHRASE_MISMATCHES = [
    (re.compile(r"fully met|full need met|need met in full|meets? (?:full|all|100%) (?:of )?(?:their |its )?need",
                re.IGNORECASE),
     re.compile(r"^pct_need_met"), re.compile(r"fully met|fully_met"),
     "the average share of need met, not the share of students whose need was fully met"),
]
# Words that say the percentage is the average share of need met (so "full need met" nearby is another figure).
_AVERAGE_NEED_RE = re.compile(r"\baverage\b|share of (?:their |its )?need|percent of (?:their |its )?need|of need met",
                              re.IGNORECASE)
_NOT_PERCENT_FORMATS = {"money", "net_price", "int", "gpa", "miles", "rank", "score1"}


def _pct_tolerance(token: str) -> float:
    decimals = len(token.split(".")[1]) if "." in token else 0
    return 0.5 * 10 ** -decimals + 1e-9


def _ratio_pct(a: str, b: str) -> float | None:
    numerator, denominator = float(a.replace(",", "")), float(b.replace(",", ""))
    return None if denominator <= 0 or numerator > denominator else 100 * numerator / denominator


def _pair_percent_with_of(clause: str) -> list[tuple[str, str, str]]:
    """(percent token, A, B) pairs a reader would take as the same statistic: "P% ... (A of B)", "A of B (P%)",
    "A of B, or P%", "P%, or A of B"."""
    pairs = []
    percents = list(_PCT_TOKEN_RE.finditer(clause))
    for of in _OF_RE.finditer(clause):
        start = of.start()
        before = clause[:start].rstrip()
        after = clause[of.end():]
        if before.endswith("("):  # "(A of B)": the nearest percent before it, with no other "A of B" between
            prior = [p for p in percents if p.end() <= start and not _OF_RE.search(clause, p.end(), start - 1)]
            if prior:
                pairs.append((prior[-1].group(1), of.group(1), of.group(2)))
                continue
        follow = re.match(r"[^\d%()]{0,25}?\(\s*(\d[\d,]*(?:\.\d+)?)\s?%\s*\)", after) or \
            re.match(r"\s*(?:[\w'-]+\s*){0,3}?(?:,\s*)?(?:or|which is|that is|i\.e\.)\s+(\d[\d,]*(?:\.\d+)?)\s?%",
                     after)
        if follow:
            pairs.append((follow.group(1), of.group(1), of.group(2)))
            continue
        lead = re.search(r"(\d[\d,]*(?:\.\d+)?)\s?%\s*,?\s*(?:or|that is)?\s*\(?\s*$", before)
        if lead and re.search(r"\(\s*$|,\s*or\s*$|\bor\s*$", before):
            pairs.append((lead.group(1), of.group(1), of.group(2)))
    return pairs


def _column_formats(rows: list[dict]) -> dict[str, str]:
    formats = {}
    for key in _all_keys(rows):
        sample = next((r[key] for r in rows if r.get(key) is not None), None)
        formats[key] = column_meta(key, sample)[1]
    return formats


def _ratios(rows: list[dict]) -> list[float]:
    """Ratios of two values a summary may state as "N times": the same column across rows, or two columns of one
    row."""
    numeric = [{k: _to_float(v) for k, v in r.items() if _to_float(v) not in (None, 0.0)} for r in rows[:50]]
    out = []
    keys = {k for r in numeric for k in r}
    for key in keys:
        values = [r[key] for r in numeric if key in r]
        out += [a / b for a in values for b in values if b and a != b]
    for r in numeric:
        values = list(r.values())[:40]
        out += [a / b for a in values for b in values if b and a != b]
    return [abs(x) for x in out]


def derived_forms(summary: str, rows: list[dict], allowed: set[str]) -> set[str]:
    """Computed numbers that check out: a percentage written next to "A of B" (both in the data) that equals A/B,
    and "N times" that is the ratio of two values in the data."""
    out = set()
    for sentence in _CLAUSE_SPLIT_RE.split(summary):
        # "Of 3,311 first-years with need, 549 had their need fully met (about 16.6%)": a percentage that is the
        # ratio of two numbers from the data written in the same sentence.
        numbers = [float(n) for _, n in _tokens(_PCT_TOKEN_RE.sub("", sentence)) if n in allowed]
        for match in _PCT_TOKEN_RE.finditer(sentence):
            pct = float(match.group(1).replace(",", ""))
            if any(0 < a < b and abs(100 * a / b - pct) <= _pct_tolerance(match.group(1))
                   for a in numbers for b in numbers):
                out.add(_canonical(pct))
    for clause in _CLAUSE_SPLIT_RE.split(summary):
        for pct, a, b in _pair_percent_with_of(clause):
            ratio = _ratio_pct(a, b)
            in_data = all(_canonical(float(x.replace(",", ""))) in allowed for x in (a, b))
            if in_data and ratio is not None and abs(float(pct.replace(",", "")) - ratio) <= _pct_tolerance(pct):
                out.add(_canonical(float(pct.replace(",", ""))))
    ratios = None
    for match in _TIMES_RE.finditer(summary):
        if match.group(1):
            n = float(match.group(1))
            ratios = _ratios(rows) if ratios is None else ratios
            if any(abs(r - n) <= max(0.1 * n, 0.05) for r in ratios):
                out.add(_canonical(n))
    return out


def derived_stat_problems(summary: str, rows: list[dict], context: str = "") -> list[str]:
    """Computed claims that disagree with the rows: a percentage next to "A of B" that isn't A/B, "N times" that is
    no ratio of two values, a percentage that is really a dollar amount or count, or a percentage given a meaning
    its column doesn't have ("had their need fully met" with the average share of need met)."""
    if not rows:
        return []
    problems = []
    context_numbers = {norm for _, norm in _tokens(context)}
    for clause in _CLAUSE_SPLIT_RE.split(summary):
        for pct, a, b in _pair_percent_with_of(clause):
            ratio = _ratio_pct(a, b)
            if ratio is not None and abs(float(pct.replace(",", "")) - ratio) > _pct_tolerance(pct):
                problems.append(f"{pct}% does not match {a} of {b} (that is {ratio:.1f}%): a percentage next to "
                                f"\"A of B\" must be A divided by B")
    formats = _column_formats(rows)
    forms_by_key: dict[str, set[str]] = {}
    for row in rows:
        for key, forms in _row_forms(row).items():
            forms_by_key.setdefault(key, set()).update(forms)
    for match in _PCT_TOKEN_RE.finditer(summary):
        norm = _canonical(float(match.group(1).replace(",", "")))
        if norm in context_numbers:
            continue
        holders = [k for k, forms in forms_by_key.items() if norm in forms]
        if holders and all(formats.get(k) in _NOT_PERCENT_FORMATS for k in holders):
            problems.append(f"{match.group(0)} is not a percentage in the data (it is the "
                            f"{column_meta(holders[0])[0].lower()})")
    for clause in _CLAUSE_SPLIT_RE.split(summary):
        percents = list(_PCT_TOKEN_RE.finditer(clause))
        for phrase, wrong, right, why in _PHRASE_MISMATCHES:
            for i, match in enumerate(percents):
                # The words around this percentage only (up to the percentages before and after it).
                window = clause[percents[i - 1].end() if i else 0: percents[i + 1].start() if i + 1 < len(percents)
                                else len(clause)]
                if not phrase.search(window) or _AVERAGE_NEED_RE.search(window):
                    continue
                norm = _canonical(float(match.group(1).replace(",", "")))
                holders = [k for k, forms in forms_by_key.items() if norm in forms]
                others = [k for k in holders if not wrong.search(k)]
                if len(others) < len(holders) and \
                        not any(right.search(f"{k} {column_meta(k)[0].lower()}") for k in others):
                    problems.append(f"{match.group(0)} is {why}")
    ratios = None
    for match in _TIMES_RE.finditer(summary):
        n = _TIMES_WORDS[match.group(2).lower()] if match.group(2) else float(match.group(1))
        if n <= 1 or _canonical(n) in context_numbers:
            continue
        ratios = _ratios(rows) if ratios is None else ratios
        if not any(abs(r - n) <= max(0.1 * n, 0.05) for r in ratios):
            problems.append(f"\"{match.group(0)}\" is not the ratio of two values in the data")
    return problems


# A measure named in prose -> pattern for the columns (key or label) that hold it.
_MEASURES = [
    (re.compile(r"graduat|complet", re.IGNORECASE), re.compile(r"graduat|completion")),
    (re.compile(r"retention|retain|return", re.IGNORECASE), re.compile(r"retention")),
    (re.compile(r"accept|admi(?:t|ssion)", re.IGNORECASE), re.compile(r"admission|accept|admit")),
]
_PERCENT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?%")
_MEASURE_AFTER_RE = re.compile(r"\)?\s*(?:[\w-]+\s+)?(graduat\w*|complet\w*|retention|accept\w*|admi(?:t|ssion)\w*)",
                               re.IGNORECASE)
_MEASURE_ANY_RE = re.compile(r"graduat|complet|retention|retain|return|accept|admi(?:t|ssion)", re.IGNORECASE)


def _measure_columns(rows: list[dict], word: str) -> set[str]:
    pattern = next(cols for said, cols in _MEASURES if said.search(word))
    return {k for k in _all_keys(rows) if pattern.search(f"{k} {column_meta(k)[0]}".lower())}


def mislabeled_percentages(summary: str, rows: list[dict]) -> list[str]:
    """For one school: percentages next to a measure (graduation, retention, acceptance) that are another
    column's value, e.g. the retention rate called the graduation rate."""
    names = {r.get("id", r.get("school_id")) or r.get("name") for r in rows}
    if not rows or len(names) != 1:
        return []
    forms = {k: set() for k in _all_keys(rows)}
    for row in rows:
        for k, f in _row_forms(row).items():
            forms[k] |= f
    bad = []
    for sentence in _SENTENCE_RE.split(summary):
        matches = list(_PERCENT_RE.finditer(sentence))
        for i, match in enumerate(matches):
            # The measure right after the number ("92.6% graduation rate"), else the last one before it.
            after = _MEASURE_AFTER_RE.match(sentence, match.end())
            before = _MEASURE_ANY_RE.findall(sentence, matches[i - 1].end() if i else 0, match.start())
            word = after.group(1) if after else (before[-1] if before else None)
            if not word:
                continue
            norm = _canonical(float(match.group(1).replace(",", "")))
            own = _measure_columns(rows, word)
            if any(norm in forms.get(k, ()) for k in own):
                continue
            others = [k for k, f in forms.items() if k not in own and norm in f]
            if others:
                bad.append(f"{match.group(0)} is the {column_meta(others[0])[0].lower()}, not {word}")
    return bad


# ---------- attribution: is each number credited to the right school? ----------

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_CLAUSE_RE = re.compile(r";\s*(?:however,?\s*)?|,\s*(?:while|whereas|but|and|followed by)\s+|\s+while\s+|\s+whereas\s+",
                        re.IGNORECASE)
_COMPARISON_RE = re.compile(r"\b(vs\.?|versus|compared (?:to|with)|than|relative to)\b", re.IGNORECASE)
_SUPERLATIVE_RE = re.compile(
    r"\b(most expensive|least expensive|most affordable|most selective|least selective|"
    r"highest|lowest|most|least|cheapest|largest|smallest|biggest|fewest|greatest)\b", re.IGNORECASE)
_MIN_WORDS = {"lowest", "least", "cheapest", "smallest", "fewest", "least expensive", "most affordable",
              "most selective"}
_MAX_WORDS = {"highest", "most", "largest", "biggest", "greatest", "most expensive", "least selective"}
# "More selective" means a lower acceptance rate; multi-word phrases are matched before single words.
_HIGHER_PHRASES = ["more expensive", "less affordable", "less selective"]
_LOWER_PHRASES = ["more affordable", "less expensive", "more selective"]
_HIGHER_WORDS = ["higher", "more", "greater", "larger", "bigger", "pricier"]
_LOWER_WORDS = ["lower", "less", "fewer", "smaller", "cheaper"]
_HIGHER_RE = re.compile("|".join(_HIGHER_PHRASES + _HIGHER_WORDS), re.IGNORECASE)
_COMPARATIVE_RE = re.compile(r"\b(" + "|".join(_HIGHER_PHRASES + _LOWER_PHRASES + _HIGHER_WORDS + _LOWER_WORDS)
                             + r")\b", re.IGNORECASE)
_ORDINAL_BEFORE_RE = re.compile(r"\b(second|third|fourth|fifth|next)[\s-]*$", re.IGNORECASE)
_NUMBER_TEXT = r"\$?\d[\d,]*(?:\.\d+)?%?(?:k\b|\s(?:million|billion)\b)?"
_PAIR_RE = re.compile(rf"({_NUMBER_TEXT})\)?,?\s*(?:vs\.?|versus|compared (?:to|with)|than)\s+"
                      rf"[^\d$]{{0,40}}?({_NUMBER_TEXT})", re.IGNORECASE)
_NAME_SUFFIXES = (" University", " College", " Institute of Technology")
_NAME_PREFIXES = ("University of ", "The ")


def _name_variants(name: str) -> set[str]:
    """Ways a summary may name a school: full name, campus, short name ("Harvard", "Berkeley", "UC Berkeley")."""
    variants = {name}
    parts = [p.strip() for p in name.split("-") if p.strip()]
    if len(parts) > 1:
        variants |= {parts[0], parts[-1]}
        if parts[0] == "University of California":
            variants.add(f"UC {parts[-1]}")
    for base in list(variants):
        for prefix in _NAME_PREFIXES:
            if base.startswith(prefix) and len(base) > len(prefix) + 2:
                variants.add(base[len(prefix):])
        for suffix in _NAME_SUFFIXES:
            if base.endswith(suffix) and len(base) > len(suffix) + 2:
                variants.add(base[: -len(suffix)])
    return {v for v in variants if len(v) >= 3}


def _entities(rows: list[dict], aliases: dict[int, list[str]] | None) -> list[tuple[int, re.Pattern]]:
    """(row index, pattern matching any unambiguous name of that row's school)."""
    names: dict[int, set[str]] = {}
    for i, row in enumerate(rows):
        if not row.get("name"):
            continue
        variants = _name_variants(str(row["name"]))
        school_id = row.get("id", row.get("school_id"))
        variants |= {a for a in (aliases or {}).get(school_id, []) if len(a) >= 2}
        names[i] = variants
    counts: dict[str, int] = {}
    for variants in names.values():
        for v in {x.lower() for x in variants}:
            counts[v] = counts.get(v, 0) + 1
    # A school's exact full name always names it when no other row has that exact name, even if a shorter variant
    # is shared: "University of Florida" next to "University of Florida-Online" (QA: the University of Florida had
    # no name of its own, so its 91.3% was credited to the next school in the clause). A full name never matches
    # inside a longer hyphenated one ("University of Florida" in "University of Florida-Online").
    exact: dict[str, int] = {}
    for i in names:
        exact[str(rows[i]["name"]).lower()] = exact.get(str(rows[i]["name"]).lower(), 0) + 1
    entities = []
    for i, variants in names.items():
        unique = {v for v in variants if counts[v.lower()] == 1}
        if exact[str(rows[i]["name"]).lower()] == 1:
            unique.add(str(rows[i]["name"]))
        if unique:
            ordered = sorted(unique, key=len, reverse=True)
            entities.append((i, re.compile(r"(?<![\w])(" + "|".join(map(re.escape, ordered)) + r")(?![\w]|-\w)",
                                           re.IGNORECASE)))
    return entities


def _row_forms(row: dict) -> dict[str, set[str]]:
    """Each numeric column of a row -> the ways its value may be written."""
    return {k: _number_forms(v) for k, v in row.items() if _to_float(v) is not None}


def _extreme_ok(rows: list[dict], row: dict, column: str, word: str) -> bool:
    values = [_to_float(r.get(column)) for r in rows]
    values = [v for v in values if v is not None]
    mine = _to_float(row.get(column))
    if mine is None or len(values) < 2:
        return True
    return mine == (min(values) if word in _MIN_WORDS else max(values))


def attribution_problems(summary: str, rows: list[dict], context: str = "",
                         aliases: dict[int, list[str]] | None = None) -> list[str]:
    """Problems with who the summary credits each number to; empty when it is consistent with the rows.

    The summary is split into sentences and clauses. A clause that names schools may only cite numbers
    from those schools' rows (a clause naming none continues the previous clause's subject; a "vs" clause
    may also use the sentence's other schools). Superlatives ("highest graduation rate at 93.2%") must be
    true for the school holding that value, and "higher/lower ... A vs B" must match the order of A and B.
    Numbers from the question, column labels and small counts are always allowed.
    """
    entities = _entities(rows, aliases)
    if len(entities) < 2:
        return []  # nothing to confuse
    keys = _all_keys(rows)
    free = {norm for _, norm in _tokens(f"{context} {' '.join(keys + [column_meta(k)[0] for k in keys])}")}
    free |= {str(n) for n in range(0, max(len(rows), 10) + 1)}
    free |= difference_forms(rows)
    if any(k.startswith("cost_net_price_income_") for k in keys):  # income bracket bounds name no school
        free |= {"30000", "30001", "48000", "48001", "75000", "75001", "110000", "110001"}
    forms = [_row_forms(r) for r in rows]
    problems = []
    for sentence in _SENTENCE_RE.split(summary.strip()):
        clauses = [c for c in _CLAUSE_RE.split(sentence) if c and c.strip()]
        in_sentence = {i for i, pattern in entities if pattern.search(sentence)}
        subject: set[int] = set()
        for clause in clauses:
            named = {i for i, pattern in entities if pattern.search(clause)}
            subject = named or subject
            allowed = subject | (in_sentence if _COMPARISON_RE.search(clause) else set())
            if not allowed:
                continue
            numbers = [(token, norm) for token, norm in _tokens(clause) if norm not in free]
            for token, norm in numbers:
                if not any(norm in f for i in allowed for f in forms[i].values()):
                    problems.append(f"{token} is not a value of the school(s) named in: {clause.strip()!r}")
            # Superlatives: the first number after "highest"/"lowest"/... must be the extreme of its column.
            for match in _SUPERLATIVE_RE.finditer(clause):
                if _ORDINAL_BEFORE_RE.search(clause[:match.start()]):
                    continue  # "second-highest" ranks, it doesn't claim the top
                word = match.group(1).lower()
                after = [norm for _, norm in _tokens(clause[match.end():]) if norm not in free][:1]
                if not after:
                    # "X is the most selective" with no number: check the acceptance rate itself.
                    if word.endswith("selective") and named and "admission_rate" in keys and \
                            not any(_extreme_ok(rows, rows[i], "admission_rate", word) for i in named):
                        problems.append(f"'{word}' is not true for the school named in: {clause.strip()!r}")
                    continue
                holders = [(i, col) for i in allowed for col, f in forms[i].items() if after[0] in f]
                if holders and not any(_extreme_ok(rows, rows[i], col, word) for i, col in holders):
                    problems.append(f"'{word}' is not true for {after[0]} in: {clause.strip()!r}")
            # "higher ... A vs B": A must be larger than B (and the reverse for "lower").
            for pair in _PAIR_RE.finditer(clause):
                words = list(_COMPARATIVE_RE.finditer(clause[:pair.start()]))
                a, b = (_tokens(pair.group(g)) for g in (1, 2))
                if not words or not a or not b or a[0][1] == b[0][1]:
                    continue
                says_higher = bool(_HIGHER_RE.fullmatch(words[-1].group(1)))
                if (float(a[0][1]) > float(b[0][1])) != says_higher:
                    problems.append(f"'{words[-1].group(1)}' contradicts {pair.group(0)!r} in: {clause.strip()!r}")
    return problems
