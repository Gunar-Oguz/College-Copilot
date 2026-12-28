"""
Data for school profile pages, the compare tool and "I don't know" fallbacks.

Everything is read with application-written SQL from the latest year of schools plus the
source tables (IPEDS, Clery, CollegeCopilot Score, deadlines, reviews, photos).
"""

import logging
import re
import unicodedata

import federal_oversight
from database import backend, execute_sql, get_data_sources, get_latest_year, table_exists
from presentation import mark_deadlines
from school_lookup import resolve_school

logger = logging.getLogger(__name__)

NO_REVIEWS = {"average": None, "count": 0, "recent": []}

CREDENTIAL_LABELS = {
    1: "Certificates", 2: "Associate's", 3: "Bachelor's", 4: "Post-bacc certificates",
    5: "Master's", 6: "Doctoral", 7: "Professional", 8: "Graduate certificates",
}
OWNERSHIP = {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}


def slugify(name: str | None) -> str:
    """'University of California-Los Angeles' -> 'university-of-california-los-angeles' (ASCII, at most 80 chars)."""
    spaced = "".join(" " if unicodedata.category(c)[0] in "PZS" and c != "&" else c for c in name or "")  # dashes too
    text = unicodedata.normalize("NFKD", spaced).encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("&", " and ")
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(slug) > 80:
        slug = slug[:80].rsplit("-", 1)[0]
    return slug or "college"


def school_path(unitid: int, name: str | None) -> str:
    """The one canonical path of a school page."""
    return f"/school/{int(unitid)}/{slugify(name)}"


def graduation_window(highest_degree) -> str:
    """How long the Scorecard graduation rate waits: 150% of normal time, which is 6 years at four-year schools
    (Scorecard uses the four-year rate for any school that awards bachelor's degrees) and 3 years for a two-year
    degree, less for short certificates."""
    return "within 6 years" if (highest_degree or 0) >= 3 else "within 150% of normal time"


def _reported(value):
    """Measures where a zero can only mean "not reported" (a real school never has 0 students, admits 0% or
    has 0% of students transfer out; College Scorecard writes 0 for suppressed values). None shows "Not reported"."""
    return None if value == 0 else value


BASICS_SQL = """
SELECT s.id, s.name, s.city, s.state, s.ownership, s.student_size, s.undergraduate_size,
       s.admission_rate, s.completion_rate, s.retention_rate, s.earnings_median_10yr,
       s.cost_avg_net_price, s.sat_average, s.school_url, s.highest_degree,
       p.website, p.locale, p.carnegie_basic, p.religious_affiliation, p.hbcu,
       c.tuition_fees_in_state, c.tuition_fees_out_of_state, c.room_board_on_campus_cost,
       e.student_faculty_ratio, e.total_enrollment,
       cs.copilot_score, cs.copilot_rank, cs.graduation_score, cs.earnings_score,
       cs.selectivity_score, cs.student_faculty_score,
       (SELECT count(*) FROM copilot_scores) AS scored_schools
FROM schools s
LEFT JOIN ipeds_profile p ON p.school_id = s.id
LEFT JOIN ipeds_costs c ON c.school_id = s.id
LEFT JOIN ipeds_enrollment e ON e.school_id = s.id
LEFT JOIN copilot_scores cs ON cs.school_id = s.id
WHERE s.id = ANY(%s) AND s.year = (SELECT max(year) FROM schools)
"""

SAFETY_SQL = """
SELECT criminal_offenses_total, criminal_offenses_per_1000_students, criminal_offenses_total_2023,
       criminal_offenses_total_2022, sex_offenses_total, robbery_count, aggravated_assault_count,
       burglary_count, motor_vehicle_theft_count, stalking_count, dating_violence_count,
       hate_crimes_count, liquor_referrals_count, drug_referrals_count
FROM campus_crime WHERE school_id = %s
"""


def _table_exists(name: str) -> bool:
    return table_exists(name)


def review_summary(unitid: int, limit: int = 10) -> dict:
    """Reviews live in PostgreSQL with the user tables; the DuckDB demo has none."""
    if backend() == "duckdb":
        return dict(NO_REVIEWS)
    from user_data import review_summary as reviews
    return reviews(unitid, limit=limit)


def get_photo(unitid: int) -> dict | None:
    """Wikimedia photo, cached in PostgreSQL; the DuckDB demo shows none (no writes, no network)."""
    if backend() == "duckdb":
        return None
    from photos import get_photo as photo
    return photo(unitid)


def _website(row: dict) -> str | None:
    url = row.get("website") or row.get("school_url")
    if not url:
        return None
    return url if url.startswith("http") else f"https://{url.rstrip('/')}"


def _shape(row: dict) -> dict:
    """Basics in display-ready groups."""
    score = None
    if row["copilot_score"] is not None:
        score = {
            "score": row["copilot_score"], "rank": row["copilot_rank"], "out_of": row["scored_schools"],
            "components": [
                {"label": "Graduation rate", "weight": 40, "score": row["graduation_score"]},
                {"label": "Median earnings", "weight": 30, "score": row["earnings_score"]},
                {"label": "Selectivity", "weight": 20, "score": row["selectivity_score"]},
                {"label": "Student-faculty ratio", "weight": 10, "score": row["student_faculty_score"]},
            ],
        }
    return {
        "id": row["id"], "name": row["name"], "city": row["city"], "state": row["state"],
        "type": OWNERSHIP.get(row["ownership"]), "website": _website(row), "url": school_path(row["id"], row["name"]),
        "locale": row["locale"], "carnegie": row["carnegie_basic"], "religious_affiliation": row["religious_affiliation"],  # noqa: E501
        "hbcu": row["hbcu"], "score": score,
        "stats": {
            "graduation_rate": row["completion_rate"],
            "graduation_window": graduation_window(row.get("highest_degree")),
            "acceptance_rate": _reported(row["admission_rate"]),
            "retention_rate": row["retention_rate"], "median_earnings": row["earnings_median_10yr"],
            "net_price": row["cost_avg_net_price"], "tuition_in_state": row["tuition_fees_in_state"],
            "tuition_out_of_state": row["tuition_fees_out_of_state"], "room_board": row["room_board_on_campus_cost"],
            "students": _reported(row["total_enrollment"] or row["student_size"]),
            "undergraduates": _reported(row["undergraduate_size"]),
            "student_faculty_ratio": row["student_faculty_ratio"], "sat_average": row["sat_average"],
        },
    }


def school_basics(ids: list[int]) -> list[dict]:
    rows = {r["id"]: _shape(r) for r in execute_sql(BASICS_SQL, (ids,))}
    return [rows[i] for i in ids if i in rows]


def school_profile(unitid: int, review_limit: int = 10) -> dict | None:
    found = school_basics([unitid])
    if not found:
        return None
    profile = found[0]
    programs = execute_sql(
        "SELECT credential_level, array_agg(DISTINCT program_name ORDER BY program_name) AS names "
        "FROM programs WHERE school_id = %s AND year = (SELECT max(year) FROM programs) "
        "AND program_name IS NOT NULL GROUP BY credential_level ORDER BY credential_level",
        (unitid,),
    )
    profile["majors"] = [
        {"level": CREDENTIAL_LABELS.get(p["credential_level"], "Other"), "programs": p["names"]}
        for p in programs
    ]
    safety = execute_sql(SAFETY_SQL, (unitid,))
    profile["safety"] = safety[0] if safety else None
    profile["deadlines"] = mark_deadlines(execute_sql(
        "SELECT deadline_type, deadline_date, notes, source_url, cycle FROM school_deadlines "
        "WHERE unitid = %s ORDER BY deadline_date NULLS LAST", (unitid,),
    )) if _table_exists("school_deadlines") else []
    profile["designations"] = [
        r["designation"] for r in execute_sql(
            "SELECT DISTINCT designation FROM school_designations WHERE school_id = %s ORDER BY 1", (unitid,))
    ] if _table_exists("school_designations") else []
    profile["reviews"] = review_summary(unitid, limit=review_limit)
    profile["photo"] = get_photo(unitid)
    profile.update(profile_details(unitid))
    profile["data_years"] = data_years(deadlines=bool(profile["deadlines"])) + profile_data_years()
    profile["oversight"] = federal_oversight.oversight([unitid]).get(unitid, [])
    closed = federal_oversight.closed_schools([unitid]).get(unitid)
    profile["closed"] = federal_oversight.closed_banner(closed, profile["name"]) if closed else None
    profile["cds"] = cds_details(unitid)
    profile["pseo"] = pseo_details(unitid)
    profile["oversight_checked"] = [{"source": s["source"], "year": s["year"], "url": s["url"]}
                                    for s in federal_oversight.checked_sources()]
    return profile


DETAILS_SQL = """
SELECT s.cost_net_price_income_0_30k AS inc_0_30, s.cost_net_price_income_30_48k AS inc_30_48,
       s.cost_net_price_income_48_75k AS inc_48_75, s.cost_net_price_income_75_110k AS inc_75_110,
       s.cost_net_price_income_110k_plus AS inc_110, s.pell_grant_rate, s.federal_loan_rate,
       s.avg_loan_amount AS median_debt, s.earnings_6yr, s.earnings_8yr, s.first_gen_rate, s.part_time_rate,
       s.female_share, s.transfer_rate
FROM schools s WHERE s.id = %s AND s.year = (SELECT max(year) FROM schools)
"""

ADMISSIONS_SQL = """
SELECT applicants_total, admitted_total, enrolled_first_year_total, yield_rate, sat_submit_rate, act_submit_rate,
       sat_reading_25th, sat_reading_75th, sat_math_25th, sat_math_75th, act_composite_25th, act_composite_75th,
       test_score_policy, hs_gpa_policy, recommendations_policy, essay_policy
FROM ipeds_admissions WHERE school_id = %s
"""

ATHLETICS_SQL = """
SELECT classification, sports_count, men_teams_count, women_teams_count, men_athletes_count,
       women_athletes_count, athletes_total, athletic_aid_total_amount
FROM athletics WHERE school_id = %s
"""

INCOME_BRACKETS = [("inc_0_30", "$0–30k"), ("inc_30_48", "$30k–48k"), ("inc_48_75", "$48k–75k"),
                   ("inc_75_110", "$75k–110k"), ("inc_110", "Over $110k")]


def _pair(row: dict, low: str, high: str) -> list | None:
    if row.get(low) is None or row.get(high) is None:
        return None
    return [int(row[low]), int(row[high])]


def _optional_rows(sql: str, params: tuple) -> list[dict]:
    """Extra profile sections are optional: older or demo databases may lack a table or column."""
    try:
        return execute_sql(sql, params)
    except Exception as e:  # noqa: BLE001 - any database error just hides that section
        logger.warning("Optional profile data unavailable: %s", e)
        return []


def profile_details(unitid: int) -> dict:
    """Extra profile sections (cost by income, aid, admissions, outcomes, athletics), all straight from the data.

    Missing values stay None so the page can say "Not reported"; nothing is estimated here.
    """
    row = (_optional_rows(DETAILS_SQL, (unitid,)) or [{}])[0]
    details = {
        "net_price_by_income": [{"label": label, "value": row.get(key)} for key, label in INCOME_BRACKETS],
        "aid": {k: row.get(k) for k in ("pell_grant_rate", "federal_loan_rate", "median_debt")},
        "outcomes": {"earnings_6yr": row.get("earnings_6yr"), "earnings_8yr": row.get("earnings_8yr"),
                     "transfer_rate": _reported(row.get("transfer_rate"))},
        "students": {k: row.get(k) for k in ("first_gen_rate", "part_time_rate", "female_share")},
        "admissions": None, "athletics": None, "athletics_sports": [],
    }
    if _table_exists("ipeds_admissions"):
        adm = (_optional_rows(ADMISSIONS_SQL, (unitid,)) or [None])[0]
        if adm:
            sat = None
            reading = _pair(adm, "sat_reading_25th", "sat_reading_75th")
            math = _pair(adm, "sat_math_25th", "sat_math_75th")
            if reading and math:
                sat = [reading[0] + math[0], reading[1] + math[1]]
            details["admissions"] = {
                **{k: _reported(adm[k]) for k in ("applicants_total", "admitted_total",
                                                  "enrolled_first_year_total", "yield_rate")},
                **{k: adm[k] for k in ("sat_submit_rate", "act_submit_rate", "test_score_policy",
                                       "hs_gpa_policy", "recommendations_policy", "essay_policy")},
                "sat_range": sat, "sat_reading_range": _pair(adm, "sat_reading_25th", "sat_reading_75th"),
                "sat_math_range": _pair(adm, "sat_math_25th", "sat_math_75th"),
                "act_range": _pair(adm, "act_composite_25th", "act_composite_75th"),
            }
    if _table_exists("athletics"):
        details["athletics"] = (_optional_rows(ATHLETICS_SQL, (unitid,)) or [None])[0]
    if details["athletics"] and _table_exists("athletics_sports"):
        details["athletics_sports"] = _optional_rows(
            "SELECT sport, men_participants_count AS men, women_participants_count AS women FROM athletics_sports "
            "WHERE school_id = %s ORDER BY coalesce(men_participants_count, 0) + coalesce(women_participants_count, 0) "
            "DESC, sport LIMIT 25", (unitid,))
    return details


# (source table, name shown, what the page uses it for); the year comes from data_sources.
DATA_YEAR_SOURCES = [
    ("ipeds_costs", "IPEDS", "tuition, room and board, students, student-faculty ratio"),
    ("campus_crime", "Clery Act", "campus safety"),
    ("copilot_scores", "CollegeCopilot Score", "computed from College Scorecard and IPEDS"),
]
# Only on school profile pages.
PROFILE_YEAR_SOURCES = [
    ("ipeds_admissions", "IPEDS admissions", "applicants, SAT/ACT ranges, test policy"),
    ("athletics", "Equity in Athletics", "teams and athletes"),
    ("pseo_earnings", "Census PSEO", "earnings by major after graduation"),
]


# ---------- Common Data Set (each college's own file) and Census PSEO earnings by major ----------

CDS_FACTOR_LABELS = [
    ("rigor", "Rigor of high school record"), ("gpa", "Academic GPA"), ("class_rank", "Class rank"),
    ("test_scores", "Standardized test scores"), ("essay", "Application essay"),
    ("recommendations", "Recommendations"), ("interview", "Interview"),
    ("extracurricular", "Extracurricular activities"),
    ("talent", "Talent or ability"), ("character", "Character and personal qualities"),
    ("first_generation", "First-generation status"), ("alumni_relation", "Alumni relation (legacy)"),
    ("geographical_residence", "Geographic residence"), ("state_residency", "State residency"),
    ("religious_affiliation", "Religious affiliation"), ("volunteer_work", "Volunteer work"),
    ("work_experience", "Work experience"), ("applicant_interest", "Demonstrated interest"),
]
CDS_LEVELS = {"very_important": "Very important", "important": "Important", "considered": "Considered",
              "not_considered": "Not considered"}
GPA_BANDS = [("gpa_pct_4_0", "4.0"), ("gpa_pct_375_399", "3.75-3.99"), ("gpa_pct_375_plus", "3.75 and higher"),
             ("gpa_pct_350_374", "3.50-3.74"), ("gpa_pct_325_349", "3.25-3.49"), ("gpa_pct_300_324", "3.00-3.24"),
             ("gpa_pct_250_299", "2.50-2.99"), ("gpa_pct_200_249", "2.00-2.49"), ("gpa_pct_100_199", "1.00-1.99"),
             ("gpa_pct_below_100", "Below 1.0")]


def _rate(part, whole):
    """part / whole as a decimal 0-1, or None when either is missing (never a guess)."""
    if part is None or not whole:
        return None
    return round(float(part) / float(whole), 4)


def cds_details(unitid: int) -> dict | None:
    """The school's Common Data Set sections (GPA, early decision/action, waitlist, admission factors, transfers,
    aid generosity), each value as printed in the college's own file; None when the school has no CDS row."""
    if not _table_exists("cds_admissions"):
        return None
    adm = (_optional_rows("SELECT * FROM cds_admissions WHERE school_id = %s", (unitid,)) or [None])[0]
    aid = (_optional_rows("SELECT * FROM cds_aid WHERE school_id = %s", (unitid,)) or [None])[0] \
        if _table_exists("cds_aid") else None
    if not adm and not aid:
        return None
    adm = adm or {}
    bands = [{"label": label, "pct": adm.get(key)} for key, label in GPA_BANDS
             if not (key == "gpa_pct_375_plus" and adm.get("gpa_pct_4_0") is not None)
             and not (key in ("gpa_pct_4_0", "gpa_pct_375_399") and adm.get("gpa_pct_4_0") is None)]
    out = {
        "year": adm.get("cds_year") or (aid or {}).get("cds_year"),
        "source_url": adm.get("source_url"), "transfer_source_url": adm.get("transfer_source_url"),
        "retrieved_on": adm.get("retrieved_on") or (aid or {}).get("retrieved_on"),
        "federal_check": adm.get("federal_check"),
        "applicants": adm.get("applicants_total"), "admits": adm.get("admits_total"),
        "enrolled": adm.get("enrolled_total"), "admit_rate": adm.get("admit_rate"),
        "gpa": {"average": adm.get("gpa_average"), "submitted_pct": adm.get("gpa_submitted_pct"),
                "bands": bands if any(b["pct"] is not None for b in bands) else []},
        "class_rank": {k: adm.get(k) for k in ("rank_top_tenth_pct", "rank_top_quarter_pct", "rank_top_half_pct",
                                                "rank_submitted_pct")},
        "early_decision": {"applicants": adm.get("ed_applicants"), "admits": adm.get("ed_admits"),
                           "rate": _rate(adm.get("ed_admits"), adm.get("ed_applicants"))},
        "early_action": {"applicants": adm.get("ea_applicants"), "admits": adm.get("ea_admits"),
                         "rate": _rate(adm.get("ea_admits"), adm.get("ea_applicants"))},
        "waitlist": {"offered": adm.get("waitlist_offered"), "accepted": adm.get("waitlist_accepted"),
                     "admitted": adm.get("waitlist_admitted"),
                     "admitted_rate": _rate(adm.get("waitlist_admitted"), adm.get("waitlist_accepted"))},
        "factors": [{"label": label, "level": CDS_LEVELS.get(adm.get("factor_" + key))}
                    for key, label in CDS_FACTOR_LABELS if adm.get("factor_" + key)],
        "transfers": {"applicants": adm.get("transfer_applicants"), "admits": adm.get("transfer_admits"),
                      "enrolled": adm.get("transfer_enrolled"),
                      "rate": _rate(adm.get("transfer_admits"), adm.get("transfer_applicants"))},
        "aid": None,
    }
    if aid:
        out["aid"] = {
            "year": aid.get("cds_year"), "source_url": aid.get("source_url"),
            **{k: aid.get(k) for k in ("pct_need_met_ftfy", "pct_need_met_ft", "avg_aid_package_ftfy",
                                       "avg_need_grant_ftfy", "need_fully_met_ftfy", "with_need_ftfy",
                                       "degree_seeking_ftfy", "merit_recipients_ftfy", "avg_merit_award_ftfy",
                                       "pct_ftfy_need_aid", "pct_ftfy_merit_aid_no_need")},
        }
    return out


PSEO_LEVEL_ORDER = ["Bachelor's", "Associate's", "Master's", "Doctoral - professional practice",
                    "Doctoral - research/scholarship"]
PSEO_SQL = """
SELECT degree_level, field_level, cip_code, field_name,
       y1_earnings_median, y5_earnings_median, y10_earnings_median,
       y1_graduates_employed, y5_graduates_employed, y10_graduates_employed, y1_cohort, y5_cohort, y10_cohort
FROM pseo_earnings WHERE school_id = %s AND field_level IN ('all', '2')
"""


def pseo_details(unitid: int, limit: int = 12) -> dict | None:
    """Census PSEO median earnings 1, 5 and 10 years after graduation (2023 dollars) for the school's main degree
    level: all fields together plus the broad fields of study (2-digit CIP). None when not covered."""
    if not _table_exists("pseo_earnings"):
        return None
    rows = _optional_rows(PSEO_SQL, (unitid,))
    if not rows:
        return None
    levels = {r["degree_level"] for r in rows}
    level = next((lv for lv in PSEO_LEVEL_ORDER if lv in levels), sorted(levels)[0])
    mine = [r for r in rows if r["degree_level"] == level]
    overall = next((r for r in mine if r["field_level"] == "all"), None)

    def shape(r):
        return {"field": r["field_name"], "cip_code": r["cip_code"], "y1": r["y1_earnings_median"],
                "y5": r["y5_earnings_median"], "y10": r["y10_earnings_median"],
                "graduates": r["y1_graduates_employed"] or r["y5_graduates_employed"] or r["y10_graduates_employed"]}

    fields = sorted((shape(r) for r in mine if r["field_level"] == "2"
                     and any(r[k] is not None for k in ("y1_earnings_median", "y5_earnings_median",
                                                       "y10_earnings_median"))),
                    key=lambda f: -(f["y5"] or f["y1"] or f["y10"] or 0))
    cohorts = overall or (mine[0] if mine else {})
    return {"degree_level": level, "levels": sorted(levels, key=lambda lv: (lv not in PSEO_LEVEL_ORDER, lv)),
            "overall": shape(overall) if overall else None, "fields": fields[:limit],
            "more_fields": max(0, len(fields) - limit),
            "cohorts": {k: cohorts.get(k + "_cohort") for k in ("y1", "y5", "y10")},
            "dollars": "2023 dollars", "source": "U.S. Census Bureau, Post-Secondary Employment Outcomes (PSEO)",
            "url": "https://lehd.ces.census.gov/data/pseo_experimental.html"}


def data_years(deadlines: bool = False) -> list[dict]:
    """The data year of each source on school and compare pages, e.g. College Scorecard 2024-25."""
    years = {s["table_name"]: s["data_year"] for s in get_data_sources()}
    out = [{"source": "College Scorecard", "year": get_latest_year(),
            "covers": "acceptance, retention, net price; graduation and earnings follow students who started earlier"}]
    sources = DATA_YEAR_SOURCES + ([("school_deadlines", "Application deadlines", "colleges' own admissions pages")]
                                   if deadlines else [])
    for table, name, covers in sources:
        if years.get(table):
            out.append({"source": name, "year": years[table].removeprefix("Calendar year "), "covers": covers})
    for item in out:
        item["text"] = f"{item['source']} {item['year']} ({item['covers']})"
    return out



def profile_data_years() -> list[dict]:
    """Extra sources shown only on school profile pages (admissions detail, athletics)."""
    years = {s["table_name"]: s["data_year"] for s in get_data_sources()}
    return [{"source": name, "year": years[table], "covers": covers, "text": f"{name} {years[table]} ({covers})"}
            for table, name, covers in PROFILE_YEAR_SOURCES if years.get(table)]


def search_schools(query: str, limit: int = 8) -> list[dict]:
    """Name search for the compare tool (same matching as the planner)."""
    if len(query.strip()) < 2:
        return []
    return [
        {"id": c["id"], "name": c["name"], "city": c["city"], "state": c["state"]}
        for c in resolve_school(query, limit=limit)
    ]


# Compare tool: (stat key, label, format, better)
COMPARE_METRICS = [
    ("copilot_score", "CollegeCopilot Score", "score", "higher"),
    ("graduation_rate", "Graduation rate", "percent", "higher"),
    ("acceptance_rate", "Acceptance rate", "percent", "lower"),
    ("median_earnings", "Median earnings 10 yrs after starting college", "money", "higher"),
    ("net_price", "Average net price (after grants)", "net_price", "lower"),
    ("tuition_in_state", "In-state tuition", "money", "lower"),
    ("tuition_out_of_state", "Out-of-state tuition", "money", "lower"),
    ("room_board", "Room and board", "money", "lower"),
    ("retention_rate", "Retention rate", "percent", "higher"),
    ("student_faculty_ratio", "Student-faculty ratio", "ratio", "lower"),
    ("students", "Students", "int", None),
    ("crimes_per_1000", "On-campus crimes per 1,000 students", "number", "lower"),
    ("rating", "Average review", "rating", "higher"),
]


METRIC_NOTES = {
    "median_earnings": "Former students who received federal aid; measured 10 years after they started college, "
                       "not current salaries.",
    "net_price": "For students receiving federal aid. At public schools: in-state students only.",
    "copilot_score": "Selectivity: a lower acceptance rate scores higher. Our own formula, not an official ranking.",
}


def compare_schools(ids: list[int]) -> dict:
    schools = school_basics(ids)
    crime = {r["school_id"]: r["criminal_offenses_per_1000_students"] for r in execute_sql(
        "SELECT school_id, criminal_offenses_per_1000_students FROM campus_crime WHERE school_id = ANY(%s)", (ids,))}
    for school in schools:
        school["stats"]["copilot_score"] = school["score"]["score"] if school["score"] else None
        school["stats"]["crimes_per_1000"] = crime.get(school["id"])
        school["stats"]["rating"] = review_summary(school["id"], limit=0)["average"]
    rows = []
    for key, label, fmt, better in COMPARE_METRICS:
        values = [s["stats"].get(key) for s in schools]
        present = [float(v) for v in values if v is not None]
        best = worst = None
        if better and len(present) >= 2 and len(set(present)) > 1:
            best = max(present) if better == "higher" else min(present)
            worst = min(present) if better == "higher" else max(present)
        rows.append({
            "key": key, "label": label, "format": fmt, "better": better, "note": METRIC_NOTES.get(key),
            "cells": [{"value": v, "best": v is not None and float(v) == best,
                       "worst": v is not None and float(v) == worst} for v in values],
        })
    badges = federal_oversight.oversight(ids)
    return {"schools": [{**{k: s[k] for k in ("id", "name", "city", "state", "type", "url")},
                         "oversight": badges.get(s["id"], [])} for s in schools],
            "rows": rows, "data_years": data_years(),
            "oversight_checked": [{"source": s["source"], "year": s["year"], "url": s["url"]}
                                  for s in federal_oversight.checked_sources()]}
