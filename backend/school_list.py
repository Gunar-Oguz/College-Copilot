"""
Personalized school list: reach / match / likely schools for one student, from public data only.

The rules follow the lead counselor's method in docs/counseling/LIST_METHOD.md (section numbers in the
comments below point there). Every number comes from the database (College Scorecard, IPEDS, the colleges'
own Common Data Sets, program_awards); the code only filters, compares and explains. No AI is involved.

Steps for one list:
  1. Major text -> CIP codes (MAJOR_CIPS, section 4). A school offers the major when program_awards has a
     recent bachelor's row in a primary CIP; related CIPs are used (and labeled) only when the primary ones
     leave too few schools.
  2. Placement (place(), section 3): an admit band from the acceptance rate and a score position
     p = (score - p25) / (p75 - p25) in the middle 50%, then one-step adjustments (test-optional reporting,
     CDS GPA, GPA and rigor caps, residency at publics, competitive majors). Long shots are never suggested.
  3. Price (price_for(), section 5): the family's income-bracket net price, or the full cost of attendance
     when no income is given (then never "within your budget"), with a financial-fit label against the budget.
  4. Fit ranking (section 6), never by prestige, admission rate or copilot_score, and a greedy, balanced pick
     (section 7): default 3 reach, 5 match, 4 likely, a financial safety, a home-state public, community
     colleges when no four-year school fits the budget.

The API keeps the old category keys: "safety" is the "Likely" group on the page.
"""

import math
import os
import re
import time

from database import database_token, execute_sql
from planner import INCOME_BRACKETS

REACH, MATCH, SAFETY = "reach", "match", "safety"
CATEGORIES = (REACH, MATCH, SAFETY)
LONG_SHOT = "long_shot"
LABELS = {REACH: "Reach", MATCH: "Match", SAFETY: "Likely"}
_ORDER = (LONG_SHOT, REACH, MATCH, SAFETY)  # hardest to easiest

RULES = [
    "Schools admitting under 20% are reaches for every applicant.",
    "Your SAT/ACT is compared with each school's middle 50% of enrolled students, together with its "
    "acceptance rate. Schools where your score is well below the middle 50% are long shots and are not suggested.",
    "Where most admitted students did not send scores, a score in the lower half of the range counts as below it.",
    "Your GPA moves a school one step harder when it is well below the college's own reported average (Common "
    "Data Set) and caps placements when it is under 3.3; standard course rigor caps them too.",
    "Selective public universities that admit mostly residents are one step harder from out of state and one "
    "step easier in state.",
    "Popular capped majors (computer science, engineering, nursing, business) are one step harder at large or "
    "selective schools with big programs.",
    "Without your family income, prices are the full cost of attendance; 'within your budget' is only said when "
    "the price basis is certain.",
    "Schools are chosen by fit (your academic level, the major, price, outcomes, your preferences), never by "
    "rankings or prestige.",
]

SIZES = {"small": (0, 5000), "medium": (5000, 15000), "large": (15000, 10**7)}
SIZE_ORDER = ("small", "medium", "large")
OWNERSHIP = {"public": (1,), "private": (2, 3), "private_nonprofit": (2,)}
OWNERSHIP_LABELS = {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}
SETTINGS = ("city", "suburb", "town", "rural")
DEFAULT_TARGETS = {REACH: 3, MATCH: 5, SAFETY: 4}
MAX_PER_CATEGORY = 10
RELATED_FILL_BELOW = 25   # use related CIPs only when fewer primary-major schools pass the filters (4.2)

# Representative incomes for the bracket keys the form and the workspace send.
INCOME_KEYS = {"0_30k": 20_000, "30_48k": 40_000, "48_75k": 62_000, "75_110k": 95_000,
               "110_150k": 130_000, "150_200k": 175_000, "200k_plus": 250_000, "110k_plus": 150_000}


class ListError(ValueError):
    """The request can't be answered as given (e.g. an unknown ZIP code); the message is for the user."""


# ---------- Majors (section 4.1) ----------

# (key, label, pattern, primary CIPs, related CIPs, last-resort CIPs, competitive, note). First match wins,
# so specific entries come before general ones. "14.*" means every engineering CIP.
MAJOR_CIPS = [
    ("neuroscience", "Neuroscience", r"neuro", ["26.15"], ["30.10", "30.25", "42.27"], ["26.01"], False, None),
    ("nursing", "Nursing", r"nurs|\bbsn\b|registered nurse|\brn\b", ["51.38"], [], [], True, None),
    ("premed", "Pre-med", r"pre-?med|pre-?health|medicine|doctor", ["26.01", "26.02"], ["26.15", "40.05"], [],
     False, "Pre-med is a path, not a major: we look for biology programs."),
    ("biomedical_engineering", "Biomedical engineering", r"biomedical eng|bioengineer|\bbme\b", ["14.05"],
     ["14.01"], [], True, None),
    ("computer_engineering", "Computer engineering", r"computer eng", ["14.09"], ["11.07", "14.10"], [], True, None),
    ("mechanical_engineering", "Mechanical engineering", r"mechanical", ["14.19"], ["14.01"], [], True, None),
    ("electrical_engineering", "Electrical engineering", r"electrical|electronics|\bece\b", ["14.10"],
     ["14.01", "14.09"], [], True, None),
    ("civil_engineering", "Civil engineering", r"civil eng", ["14.08"], ["14.01"], [], True, None),
    ("chemical_engineering", "Chemical engineering", r"chemical eng", ["14.07"], ["14.01"], [], True, None),
    ("aerospace_engineering", "Aerospace engineering", r"aerospace|aeronautic|astronautic", ["14.02"], ["14.01"],
     [], True, None),
    ("industrial_engineering", "Industrial engineering", r"industrial eng", ["14.35"], ["14.01"], [], True, None),
    ("engineering", "Engineering", r"engineer", ["14.*"], [], [], True, None),
    ("data_science", "Data science", r"data sci|analytics", ["30.70"], ["11.07", "27.05"], [], True, None),
    ("computer_science", "Computer science", r"computer|\bcs\b|software|programming|coding|comp sci",
     ["11.07", "11.01"], ["14.09", "11.04"], [], True, None),
    ("information_technology", "Information technology", r"information tech|\bit\b|cyber", ["11.10", "11.01"],
     ["11.07"], [], False, None),
    ("finance", "Finance", r"financ", ["52.08"], ["52.02"], [], True, None),
    ("accounting", "Accounting", r"account", ["52.03"], ["52.02"], [], True, None),
    ("marketing", "Marketing", r"marketing", ["52.14"], ["52.02"], [], True, None),
    ("economics", "Economics", r"econom", ["45.06"], ["52.06", "52.01"], [], False, None),
    ("business", "Business", r"business|management|commerce|entrepreneur", ["52.02", "52.01"],
     ["52.03", "52.08", "52.14", "45.06"], [], True, None),
    ("education", "Education", r"educat|teach", ["13.12", "13.13", "13.10", "13.01"], [], [], False, None),
    ("graphic_design", "Design", r"design", ["50.04"], ["50.07"], [], False, None),
    ("art", "Studio art", r"studio art|fine art|\bart\b|\barts\b|painting|drawing|sculpt", ["50.07"], ["50.04"], [],
     False, None),
    ("music", "Music", r"music", ["50.09"], [], [], False, None),
    ("theatre", "Theatre", r"theat|drama|acting", ["50.05"], [], [], False, None),
    ("film", "Film", r"\bfilm|cinema", ["50.06"], ["09.07"], [], False, None),
    ("psychology", "Psychology", r"psych", ["42.01"], ["42.27"], [], False, None),
    ("biology", "Biology", r"biolog|life sci", ["26.01", "26.02"], ["26.15", "26.13"], [], False, None),
    ("environmental", "Environmental science", r"environment|sustainab|ecolog|conservation", ["03.01", "26.13"],
     ["03.02", "40.06"], [], False, None),
    ("chemistry", "Chemistry", r"chemist", ["40.05"], [], [], False, None),
    ("physics", "Physics", r"physics", ["40.08"], [], [], False, None),
    ("math", "Mathematics", r"\bmath", ["27.01"], ["27.05"], [], False, None),
    ("statistics", "Statistics", r"statistic", ["27.05"], ["27.01"], [], False, None),
    ("political_science", "Political science", r"politic|government|pre-?law", ["45.10"], ["45.09"], [], False,
     None),
    ("international_relations", "International relations", r"international", ["45.09"], ["45.10"], [], False, None),
    ("history", "History", r"histor", ["54.01"], [], [], False, None),
    ("english", "English", r"english|literature|creative writing|writing", ["23.01", "23.13"], [], [], False, None),
    ("communications", "Communication", r"communicat|media|journalis|public relations", ["09.01", "09.04", "09.09"],
     [], [], False, None),
    ("sociology", "Sociology", r"sociolog", ["45.11"], [], [], False, None),
    ("anthropology", "Anthropology", r"anthropolog", ["45.02"], [], [], False, None),
    ("philosophy", "Philosophy", r"philosoph", ["38.01"], [], [], False, None),
    ("criminal_justice", "Criminal justice", r"criminal|criminolog|forensic|law enforcement", ["43.01"], ["45.04"],
     [], False, None),
    ("kinesiology", "Kinesiology", r"kinesiolog|exercise|sports? sci", ["31.05"], [], [], False, None),
    ("public_health", "Public health", r"public health", ["51.22"], [], [], False, None),
    ("social_work", "Social work", r"social work", ["44.07"], [], [], False, None),
    ("architecture", "Architecture", r"architect", ["04.02"], ["04.09"], [], False, None),
    ("pharmacy", "Pharmacy", r"pharma", ["51.20"], [], [], True, None),
]
UNDECIDED = r"undecided|undeclared|exploring|not sure|unsure|don.?t know|no idea|open|general studies|any"
STOP_WORDS = {"and", "the", "studies", "general", "major", "degree", "bachelor", "bachelors", "science", "sciences",
              "in", "of"}


def resolve_major(text: str | None) -> dict | None:
    """The CIP groups for a major text, or None when no major was given. See MAJOR_CIPS."""
    text = (text or "").strip()
    if not text:
        return None
    low = text.lower()
    if re.fullmatch(rf"\s*({UNDECIDED})\s*", low):
        return {"key": "undecided", "label": "Undecided", "text": text, "primary": [], "related": [], "last": [],
                "competitive": False, "note": None, "undecided": True}
    for key, label, pattern, primary, related, last, competitive, note in MAJOR_CIPS:
        if re.search(pattern, low):
            return {"key": key, "label": label, "text": text, "primary": primary, "related": related, "last": last,
                    "competitive": competitive, "note": note, "undecided": False}
    words = [w for w in re.findall(r"[a-z]{3,}", low) if w not in STOP_WORDS][:4]
    return {"key": "search", "label": text, "text": text, "primary": [], "related": [], "last": [],
            "competitive": False, "note": None, "undecided": False, "words": words}


def _cip_sql(cips: list[str], column: str = "cip_code") -> tuple[str, list]:
    parts, params = [], []
    for cip in cips:
        if cip.endswith(".*"):
            parts.append(f"{column} LIKE %s")
            params.append(cip[:-1] + "%")
        else:
            parts.append(f"{column} = %s")
            params.append(cip)
    return "(" + " OR ".join(parts) + ")", params


def _cip_in(cip: str, cips: list[str]) -> bool:
    return any(cip.startswith(c[:-1]) if c.endswith(".*") else cip == c for c in cips)


def _search_cips(major: dict) -> None:
    """Unrecognized major text: find bachelor's CIPs whose title contains every word (4.1 fallback)."""
    words = major.get("words") or []
    if not words or "program_awards" not in _columns():
        return
    where = " AND ".join(["program_name ILIKE %s"] * len(words))
    rows = execute_sql(f"SELECT cip_code, min(program_name) AS program_name, count(*) AS n FROM program_awards "
                       f"WHERE credential_level = 3 AND {where} GROUP BY cip_code ORDER BY n DESC LIMIT 3",
                       tuple(f"%{w}%" for w in words))
    major["primary"] = [r["cip_code"] for r in rows]
    if rows:
        major["label"] = rows[0]["program_name"].rstrip(".")
        major["note"] = (f"We matched \"{major['text']}\" to "
                         f"{', '.join(r['program_name'].rstrip('.') for r in rows)}. Check that this is the major "
                         "you mean.")


# ---------- Inputs ----------

def income_column(family_income: int | None) -> tuple[str, str | None]:
    """(net price column, bracket label) for a family income; the average when no income is given."""
    if family_income is None:
        return "cost_avg_net_price", None
    for upper, column, label in INCOME_BRACKETS:
        if family_income <= upper:
            return column, label
    raise AssertionError("unreachable")


def _as_list(value) -> list:
    if value in (None, "", "any"):
        return []
    return [v for v in (value if isinstance(value, (list, tuple)) else [value]) if v not in (None, "", "any")]


def normalize(profile: dict) -> dict:
    """Accept the old and the new field names; every field is optional (LIST_METHOD.md section 2)."""
    p = dict(profile)
    note = None
    gpa = p.get("gpa_unweighted")
    if gpa is None and p.get("gpa") is not None:
        gpa = float(p["gpa"])
        if gpa > 4.0:  # a weighted GPA typed into the GPA field (2.3 validation)
            gpa, note = round(min(gpa, 4.0) - 0.15, 2), "weighted"
    if gpa is None and p.get("gpa_weighted") is not None:
        gpa, note = round(min(float(p["gpa_weighted"]), 4.0) - 0.15, 2), "weighted"
    p["_gpa"], p["_gpa_note"] = (float(gpa) if gpa is not None else None), note
    p["_test_optional"] = bool(p.get("test_optional_intent") or p.get("test_optional"))
    if p.get("income_bracket") and p.get("family_income") is None:
        p["family_income"] = INCOME_KEYS.get(p["income_bracket"])
    p["_full_pay"] = bool(p.get("full_pay")) or p.get("income_bracket") == "full_pay"
    state = (p.get("home_state") or "").upper() or None
    p["home_state"] = state
    p["_us_state"] = state if state and state != "INTL" else None
    p["_sizes"] = [s for s in _as_list(p.get("size_pref") or p.get("size")) if s in SIZES]
    p["_size_only"] = p.get("size_mode") == "only"
    p["_settings"] = [s for s in _as_list(p.get("setting_pref") or p.get("setting")) if s in SETTINGS]
    own = p.get("ownership_pref") or p.get("ownership") or "any"
    p["_ownership"] = own if own in OWNERSHIP else None
    p["_states"] = [s.upper() for s in _as_list(p.get("states"))]
    p["_states_only"] = bool(p["_states"]) and (p.get("state_mode") or "only") == "only"
    p["_rigor"] = p.get("rigor") or None
    p["_exclude"] = {int(i) for i in p.get("exclude_ids") or []}
    return p


# ---------- Data ----------

_COLUMNS: dict = {}
_CACHE: dict = {}
CACHE_SECONDS = 600


def _token() -> tuple:
    return database_token(), os.getenv("DUCKDB_PATH")


def _columns() -> dict:
    """{table: set(columns)} for the tables the list reads, so a smaller database (tests, the demo) still works."""
    token = _token()
    if token not in _COLUMNS:
        rows = execute_sql("SELECT table_name, column_name FROM information_schema.columns WHERE table_name IN "
                           "('schools', 'ipeds_admissions', 'ipeds_costs', 'ipeds_profile', 'ipeds_enrollment', "
                           "'ipeds_outcomes', 'cds_admissions', 'cds_aid', 'program_awards', 'programs', "
                           "'program_accreditation', 'school_designations', 'closed_schools', "
                           "'heightened_cash_monitoring', 'state_aid_programs', 'school_deadlines', "
                           "'regional_tuition')")
        found: dict = {}
        for r in rows:
            found.setdefault(r["table_name"], set()).add(r["column_name"])
        _COLUMNS[token] = found
    return _COLUMNS[token]


def clear_cache() -> None:
    """Forget cached rows and table columns (after a data reload; tests switch databases)."""
    _COLUMNS.clear()
    _CACHE.clear()


BASE_COLUMNS = {
    "s": ("schools", ["id", "name", "city", "state", "ownership", "student_size", "admission_rate", "completion_rate",
                      "retention_rate", "earnings_median_10yr", "copilot_score", "latitude", "longitude", "online_only",
                      "highest_degree", "cost_avg_net_price", "cost_net_price_income_0_30k",
                      "cost_net_price_income_30_48k", "cost_net_price_income_48_75k", "cost_net_price_income_75_110k",
                      "cost_net_price_income_110k_plus"]),
    "a": ("ipeds_admissions", ["admit_rate", "sat_submit_rate", "act_submit_rate", "sat_reading_25th",
                               "sat_reading_75th", "sat_math_25th", "sat_math_75th", "act_composite_25th",
                               "act_composite_75th", "test_score_policy"]),
    "c": ("ipeds_costs", ["tuition_fees_in_state", "tuition_fees_out_of_state", "total_price_in_state_on_campus",
                          "total_price_out_of_state_on_campus"]),
    "p": ("ipeds_profile", ["open_admission", "locale", "net_price_calculator_url", "religious_affiliation",
                           "carnegie_basic"]),
    "e": ("ipeds_enrollment", ["first_year_in_state_share"]),
    "o": ("ipeds_outcomes", ["bachelor_grad_rate_6yr", "grad_rate_pell"]),
    "cds": ("cds_admissions", ["gpa_average", "gpa_pct_375_plus", "cds_year", "ed_applicants", "ed_admits",
                               "factor_rigor"]),
    "aid": ("cds_aid", ["pct_ftfy_merit_aid_no_need", "avg_merit_award_ftfy", "pct_need_met_ftfy", "cds_year"]),
}
RENAMES = {("a", "admit_rate"): "ipeds_admit_rate", ("aid", "cds_year"): "aid_year"}


def _base_sql(where: list[str]) -> str:
    cols = _columns()
    select = []
    for alias, (table, names) in BASE_COLUMNS.items():
        have = cols.get(table, set())
        for name in names:
            out = RENAMES.get((alias, name), name)
            select.append(f"{alias}.{name} AS {out}" if name in have else f"NULL AS {out}")
    joins = []
    for alias, (table, _) in list(BASE_COLUMNS.items())[1:]:
        if table not in cols:
            continue
        if alias in ("cds", "aid") and "cds_year" in cols[table]:
            joins.append(f"LEFT JOIN {table} {alias} ON {alias}.school_id = s.id AND {alias}.cds_year = "
                         f"(SELECT max(x.cds_year) FROM {table} x WHERE x.school_id = s.id)")
        else:
            joins.append(f"LEFT JOIN {table} {alias} ON {alias}.school_id = s.id")
    flags = []
    if "closed_schools" in cols:
        flags.append("EXISTS (SELECT 1 FROM closed_schools cl WHERE cl.school_id = s.id) AS closed")
    if "heightened_cash_monitoring" in cols:
        flags.append("EXISTS (SELECT 1 FROM heightened_cash_monitoring h WHERE h.school_id = s.id "
                     "AND h.monitoring_level = 'HCM2') AS hcm2")
    if "program_accreditation" in cols:
        flags.append("EXISTS (SELECT 1 FROM program_accreditation pa WHERE pa.school_id = s.id AND "
                     "(pa.accreditor ILIKE '%%Collegiate Nursing%%' OR pa.accreditor ILIKE '%%Education in Nursing%%' "
                     "OR pa.accreditor ILIKE '%%Nurse Education Accreditation%%' OR "
                     "(pa.accreditor ILIKE '%%Regents%%' AND pa.program_name ILIKE '%%nurs%%'))) AS nursing_accredited")
    if "school_designations" in cols:
        flags.append("EXISTS (SELECT 1 FROM school_designations d WHERE d.school_id = s.id AND "
                     "d.designation ILIKE 'AACSB%%') AS aacsb")
    return (f"SELECT {', '.join(select + flags)} FROM schools s {' '.join(joins)} "
            f"WHERE s.year = (SELECT max(year) FROM schools) AND {' AND '.join(where)}")


def _cached(key, loader):
    key = (_token(), key)
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = loader()
    _CACHE[key] = (time.monotonic(), value)
    return value


def _all_rows(level: str) -> list[dict]:
    """Every school of a level ("four_year": bachelor's or more; "two_year": public two-year), cached 10 min.

    These rows are the same for every student; only the comparisons differ, so they are loaded once.
    """
    where = ["s.highest_degree >= 3"] if level == "four_year" else ["s.highest_degree = 2", "s.ownership = 1"]
    return _cached(("rows", level), lambda: execute_sql(_base_sql(where), ()))


def _rows_for_ids(ids: list[int]) -> list[dict]:
    return execute_sql(_base_sql([f"s.id IN ({', '.join(['%s'] * len(ids))})"]), tuple(ids))


def _total_awards() -> dict:
    """{school id: bachelor's awards in all programs} for the program depth score (4.3)."""
    if "program_awards" not in _columns():
        return {}
    return _cached("total_awards", lambda: {
        r["school_id"]: float(r["n"] or 0) for r in execute_sql(
            "SELECT school_id, sum(greatest(coalesce(awards_latest, 0), coalesce(awards_prior, 0))) AS n "
            "FROM program_awards WHERE credential_level = 3 GROUP BY school_id")})


def _breadth() -> dict:
    """{school id: distinct bachelor's programs with recent graduates} for undecided students (4.3)."""
    if "program_awards" not in _columns():
        return {}
    return _cached("breadth", lambda: {
        r["school_id"]: int(r["n"]) for r in execute_sql(
            "SELECT school_id, count(DISTINCT cip_code) AS n FROM program_awards WHERE credential_level = 3 "
            "AND (coalesce(awards_latest, 0) > 0 OR coalesce(awards_prior, 0) > 0) GROUP BY school_id")})


def _awards(cips: list[str], level: int = 3, ids: list[int] | None = None) -> dict:
    """{school id: {cip: (program name, awards or None when suppressed, offered)}} for some CIPs."""
    if not cips or "program_awards" not in _columns():
        return {}
    cond, params = _cip_sql(cips)
    sql = ("SELECT school_id, cip_code, program_name, awards_latest, awards_prior FROM program_awards "
           f"WHERE credential_level = %s AND {cond}")
    params = [level, *params]
    if ids:
        sql += f" AND school_id IN ({', '.join(['%s'] * len(ids))})"
        params += list(ids)

    def load():
        found: dict = {}
        for r in execute_sql(sql, tuple(params)):
            latest, prior = r.get("awards_latest"), r.get("awards_prior")
            if latest is None and prior is None:
                n, offered = None, True          # privacy-suppressed small program: offered, size unknown
            else:
                n = max(latest or 0, prior or 0)
                offered = n > 0 or latest is None
            found.setdefault(r["school_id"], {})[r["cip_code"]] = (r["program_name"], n, offered)
        return found
    return load() if ids else _cached(("awards", level, tuple(cips)), load)


def _program_earnings(cips: list[str]) -> dict:
    cols = _columns().get("programs", set())
    if not cips or "earnings_median_4yr" not in cols or "cip_code" not in cols:
        return {}
    cond, params = _cip_sql(cips, "cip_code")
    return _cached(("earn", tuple(cips)), lambda: {
        r["school_id"]: float(r["e"]) for r in execute_sql(
            f"SELECT school_id, max(earnings_median_4yr) AS e FROM programs WHERE credential_level = 3 AND {cond} "
            "AND year = (SELECT max(year) FROM programs) AND earnings_median_4yr IS NOT NULL GROUP BY school_id",
            tuple(params))})


def home_coordinates(zip_code: str) -> dict:
    rows = execute_sql("SELECT zip, city, state, latitude, longitude FROM zip_codes WHERE zip = %s", (zip_code,))
    if not rows or rows[0]["latitude"] is None:
        raise ListError(f"ZIP code {zip_code} wasn't found. Check it and try again.")
    return rows[0]


def miles(lat1, lon1, lat2, lon2) -> float | None:
    if None in (lat1, lon1, lat2, lon2):
        return None
    lat1, lon1, lat2, lon2 = (math.radians(float(v)) for v in (lat1, lon1, lat2, lon2))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(3958.8 * 2 * math.asin(math.sqrt(h)), 1)


# ---------- Where a list looks (section 6.1b) ----------

# Neighboring states (shared land border; US Census Bureau TIGER/Line state boundaries). Used for the out-of-state
# public rule below; DC counts as a neighbor of MD and VA.
STATE_NEIGHBORS = {
    "AL": "FL GA MS TN", "AK": "", "AZ": "CA CO NM NV UT", "AR": "LA MO MS OK TN TX", "CA": "AZ NV OR",
    "CO": "AZ KS NE NM OK UT WY", "CT": "MA NY RI", "DE": "MD NJ PA", "DC": "MD VA", "FL": "AL GA",
    "GA": "AL FL NC SC TN", "HI": "", "ID": "MT NV OR UT WA WY", "IL": "IA IN KY MO WI", "IN": "IL KY MI OH",
    "IA": "IL MN MO NE SD WI", "KS": "CO MO NE OK", "KY": "IL IN MO OH TN VA WV", "LA": "AR MS TX",
    "ME": "NH", "MD": "DC DE PA VA WV", "MA": "CT NH NY RI VT", "MI": "IN OH WI", "MN": "IA ND SD WI",
    "MS": "AL AR LA TN", "MO": "AR IA IL KS KY NE OK TN", "MT": "ID ND SD WY", "NE": "CO IA KS MO SD WY",
    "NV": "AZ CA ID OR UT", "NH": "MA ME VT", "NJ": "DE NY PA", "NM": "AZ CO OK TX UT",
    "NY": "CT MA NJ PA VT", "NC": "GA SC TN VA", "ND": "MN MT SD", "OH": "IN KY MI PA WV",
    "OK": "AR CO KS MO NM TX", "OR": "CA ID NV WA", "PA": "DE MD NJ NY OH WV", "RI": "CT MA",
    "SC": "GA NC", "SD": "IA MN MT ND NE WY", "TN": "AL AR GA KY MO MS NC VA", "TX": "AR LA NM OK",
    "UT": "AZ CO ID NM NV WY", "VT": "MA NH NY", "VA": "DC KY MD NC TN WV", "WA": "ID OR",
    "WV": "KY MD OH PA VA", "WI": "IA IL MI MN", "WY": "CO ID MT NE SD UT",
}
STATE_NEIGHBORS = {k: set(v.split()) for k, v in STATE_NEIGHBORS.items()}
# Out-of-state public universities with a national draw: research universities (Carnegie 2021 basic
# classification R1, "highest research activity"). Regional publics elsewhere are rarely a sensible out-of-state
# choice (no state aid, full out-of-state tuition, little merit money): we suggest them only next door or through
# a tuition exchange.
NATIONAL_PUBLIC_TYPES = ("Doctoral Universities: Highest Research Activity",)
# Not auto-suggested (the school's own admission process or mission doesn't fit a general list): federal service
# academies (admission needs a congressional nomination and medical/fitness clearance), faith-related special-focus
# institutions (seminaries, rabbinical and bible colleges), and very small institutions.
SERVICE_ACADEMY = re.compile(r"^United States (Military|Naval|Air Force|Coast Guard|Merchant Marine) Academy$")
NOT_SUGGESTED_TYPES = ("Special Focus Four-Year: Faith-Related Institutions",)
MIN_UNDERGRADS = 300
# Home-state publics are the backbone of an affordable list; their graduation rates reflect open-access commuter
# populations, so they use this lower floor (6.6) instead of the student's floor.
HOME_PUBLIC_FLOOR = 0.40


EXCHANGE_NAMES = {"WUE": "Western Undergraduate Exchange (WUE)", "MSEP": "Midwest Student Exchange Program (MSEP)",
                  "MN_RECIPROCITY": "Minnesota tuition reciprocity"}


def _exchanges() -> dict:
    """{school id: [(program, home states, tuition share of in-state, source url)]} from regional_tuition (5.5)."""
    if "home_states" not in _columns().get("regional_tuition", set()):
        return {}

    def load():
        found: dict = {}
        for r in execute_sql("SELECT school_id, program, home_states, max_tuition_share_of_in_state, source_url "
                             "FROM regional_tuition"):
            found.setdefault(r["school_id"], []).append(
                (r["program"], set((r["home_states"] or "").split()), float(r["max_tuition_share_of_in_state"]),
                 r["source_url"]))
        return found
    return _cached("exchanges", load)


def exchange_for(profile: dict, row: dict) -> dict | None:
    """The regional tuition deal this student could get at an out-of-state public, cheapest first, or None."""
    home = profile.get("_us_state")
    if not home or row.get("ownership") != 1 or row.get("state") == home or row.get("id") is None:
        return None
    deals = [d for d in _exchanges().get(row["id"], []) if home in d[1]]
    if not deals:
        return None
    program, _, share, url = min(deals, key=lambda d: d[2])
    return {"program": program, "name": EXCHANGE_NAMES.get(program, program), "share": share, "url": url}


def suggestible(row: dict) -> bool:
    """False for schools a list never suggests on its own (they can still be saved and placed)."""
    if SERVICE_ACADEMY.match(row.get("name") or "") or row.get("carnegie_basic") in NOT_SUGGESTED_TYPES:
        return False
    size = _num(row.get("student_size"))
    return size is None or size >= MIN_UNDERGRADS


def out_of_state_public_ok(profile: dict, row: dict, distance: float | None, exchange: dict | None) -> bool:
    """An out-of-state public is suggested when it has a national draw, is next door, or offers a tuition deal."""
    if row.get("ownership") != 1:
        return True
    home, state = profile.get("_us_state"), row.get("state")
    if home and state == home:
        return True
    if row.get("carnegie_basic") in NATIONAL_PUBLIC_TYPES or exchange or state in profile["_states"]:
        return True
    if home and state in STATE_NEIGHBORS.get(home, ()):
        return True
    limit = profile.get("max_distance_miles")
    return bool(limit and distance is not None and distance <= limit)


# ---------- Placement (section 3) ----------

def _num(value) -> float | None:
    return float(value) if value is not None else None


def _int(value) -> int | None:
    return round(float(value)) if value is not None else None


ACT_TO_SAT = {36: 1590, 35: 1540, 34: 1500, 33: 1460, 32: 1430, 31: 1400, 30: 1370, 29: 1340, 28: 1310, 27: 1280,
              26: 1240, 25: 1210, 24: 1180, 23: 1140, 22: 1110, 21: 1080, 20: 1040, 19: 1010, 18: 970, 17: 930,
              16: 890, 15: 850, 14: 800, 13: 760, 12: 710, 11: 670, 10: 630, 9: 590}
SAT_TO_ACT = [(1570, 36), (1530, 35), (1490, 34), (1450, 33), (1420, 32), (1390, 31), (1360, 30), (1330, 29),
              (1300, 28), (1260, 27), (1230, 26), (1200, 25), (1160, 24), (1130, 23), (1100, 22), (1060, 21),
              (1030, 20), (990, 19), (960, 18), (920, 17), (880, 16), (830, 15), (780, 14), (730, 13), (690, 12),
              (650, 11), (620, 10), (590, 9)]


def act_to_sat(act: int) -> int:
    """ACT/College Board 2018 concordance (3.2)."""
    return ACT_TO_SAT.get(int(act), 590 if act < 9 else 1590)


def sat_to_act(sat: int) -> int:
    return next((a for floor, a in SAT_TO_ACT if sat >= floor), 9)


def score_ranges(row: dict) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """(SAT composite 25th-75th, ACT composite 25th-75th) from IPEDS; None when not reported."""
    sat = None
    if None not in (row.get("sat_reading_25th"), row.get("sat_math_25th"),
                    row.get("sat_reading_75th"), row.get("sat_math_75th")):
        sat = (int(row["sat_reading_25th"] + row["sat_math_25th"]), int(row["sat_reading_75th"] + row["sat_math_75th"]))
    act = None
    if row.get("act_composite_25th") is not None and row.get("act_composite_75th") is not None:
        act = (int(row["act_composite_25th"]), int(row["act_composite_75th"]))
    return sat, act


def admit_rate(row: dict) -> float | None:
    """IPEDS rate (same year as the score ranges), else Scorecard; 0 is a reporting error (3.1)."""
    for key in ("ipeds_admit_rate", "admission_rate"):
        rate = _num(row.get(key))
        if rate is not None and rate > 0:
            return rate
    return None


def band(rate: float) -> str:
    return "A" if rate < 0.20 else "B" if rate < 0.35 else "C" if rate < 0.60 else "D" if rate < 0.80 else "E"


def zone(p: float) -> str:
    return "far_below" if p < -0.5 else "below" if p < 0 else "low" if p < 0.5 else "high" if p <= 1.0 else "above"


ZONE_WORDS = {"far_below": "well below the middle 50%", "below": "just below the middle 50%",
              "low": "in the lower half of the middle 50%", "high": "in the upper half of the middle 50%",
              "above": "above the middle 50%"}

# 3.5, calibrated against the two counselors' 537 consensus ratings (docs/counseling/BENCHMARK_RESULTS.md):
# both experts place band B with a score in the upper half of the middle 50% as a match (the first draft said reach).
GRID = {  # band -> zone -> category
    "A": {"far_below": LONG_SHOT, "below": LONG_SHOT, "low": REACH, "high": REACH, "above": REACH},
    "B": {"far_below": LONG_SHOT, "below": REACH, "low": REACH, "high": MATCH, "above": MATCH},
    "C": {"far_below": REACH, "below": REACH, "low": MATCH, "high": MATCH, "above": SAFETY},
    "D": {"far_below": REACH, "below": MATCH, "low": MATCH, "high": SAFETY, "above": SAFETY},
    "E": {"far_below": MATCH, "below": MATCH, "low": SAFETY, "high": SAFETY, "above": SAFETY},
}
NO_SCORE = {  # 3.10: band -> (no GPA comparison, CDS GPA at or above average, CDS GPA well below)
    "A": (REACH, REACH, LONG_SHOT), "B": (REACH, REACH, LONG_SHOT), "C": (REACH, MATCH, REACH),
    "D": (MATCH, SAFETY, REACH), "E": (SAFETY, SAFETY, MATCH),
}
# Without any score comparison and without the college's own GPA figure, a student's GPA still says something:
# both experts place band D as likely for students with at least a 3.0, and band C as a match from 3.7 (3.10).
NO_SCORE_GPA = {"C": (3.70, MATCH), "D": (3.00, SAFETY)}
# Competitive majors (3.7) move a school one step harder only where the university itself is very selective
# (under this acceptance rate: both experts did not move band C-E schools for CS, engineering or business);
# nursing programs at large publics are capped even at broadly open universities.
COMPETITIVE_MAX_RATE = 0.35
# 3.3: where most admitted students sent no scores, a lower-half score is treated as below the range in these
# bands. Both experts placed such students as the plain grid does in bands A-D, so only the advice line is kept
# there.
SUBMITTER_SHIFT_BANDS = ("E",)
# Band A: a score just under the middle 50% (p from this value to 0) is still a reach for both experts.
BAND_A_REACH_FROM = -0.25
# Band C with a score in the lower half of the middle 50% is still a Reach below this acceptance rate (3.5c).
BAND_C_LOW_REACH_BELOW = 0.45
NURSING_ANY_SCHOOL = True


# Band A/B schools with no score comparison (test-blind, a test-optional student, no range reported) and no CDS
# GPA: a student below these marks (unweighted GPA, or SAT/ACT as SAT) is a long shot there, not a reach.
NO_POSITION_BAR = {"A": (3.90, 1300), "B": (3.75, 1200)}


def _below_selective_bar(profile: dict, b: str, g: float | None) -> bool:
    if g is not None:
        return False   # the college's own GPA figure decides (3.10)
    gpa_bar, score_bar = NO_POSITION_BAR[b]
    gpa = profile.get("_gpa")
    score = profile.get("sat") or (act_to_sat(profile["act"]) if profile.get("act") else None)
    if profile.get("sat") and profile.get("act"):
        score = max(profile["sat"], act_to_sat(profile["act"]))
    return (gpa is not None and gpa < gpa_bar) or (score is not None and score < score_bar)


def _step(category: str, delta: int) -> str:
    """One step easier (+1) or harder (-1); harder moves stop at Reach, long shots stay long shots."""
    if category == LONG_SHOT:
        return LONG_SHOT
    return _ORDER[max(1, min(_ORDER.index(category) + delta, len(_ORDER) - 1))]


def _cap(category: str, best: str) -> str:
    return best if _ORDER.index(category) > _ORDER.index(best) else category


def best_position(profile: dict, row: dict) -> dict | None:
    """The student's best score position among the tests the school reports (3.2), or None."""
    sat_range, act_range = score_ranges(row)
    sat, act = profile.get("sat"), profile.get("act")
    found = []
    for test, rng, score, converted in (
            ("SAT", sat_range, sat if sat else (act_to_sat(act) if act else None), not sat),
            ("ACT", act_range, act if act else (sat_to_act(sat) if sat else None), not act)):
        if rng is None or score is None:
            continue
        lo, hi = rng
        width = hi - lo if hi > lo else (40 if test == "SAT" else 2)
        found.append({"test": test, "score": int(score), "range": rng, "p": (score - lo) / width,
                      "converted": converted})
    if not found:
        return None
    best = max(found, key=lambda f: (round(f["p"], 6), not f["converted"]))
    best["where"] = zone(best["p"])
    return best


def place(profile: dict, row: dict, major: dict | None = None, program_awards: float | None = None) -> dict:
    """Category and the path to it for one school (section 3). profile must be normalize()d.

    Returns {category (reach/match/safety/long_shot/None), band, basis, position, zone, adjustments (rule ids),
    lines (card text), competitive_fired, reason (why None)}.
    """
    out = {"category": None, "band": None, "basis": None, "position": None, "zone": None, "adjustments": [],
           "lines": [], "competitive_fired": False, "reason": None}
    rate = admit_rate(row)
    gpa = profile.get("_gpa")
    if row.get("open_admission"):
        out.update(category=SAFETY, band="E", basis="open admission")
        out["lines"].append("Open admission: admits every qualified applicant.")
        return out
    if rate is None:
        out["reason"] = "no acceptance rate"
        return out
    b = band(rate)
    out["band"] = b
    policy = row.get("test_score_policy")
    if profile.get("_test_optional") and policy == "Required":
        out["reason"] = "requires scores"
        return out
    position = None if (profile.get("_test_optional") or policy == "Not considered") else best_position(profile, row)
    cds_gpa = _num(row.get("gpa_average"))
    g = (gpa - cds_gpa) if (gpa is not None and cds_gpa is not None) else None
    no_score = NO_SCORE[b][2 if g is not None and g <= -0.30 else 1 if g is not None and g >= 0.05 else 0]
    as_test_optional = no_score   # 3.3: what the student would get by not sending scores
    if g is None and gpa is not None and b in NO_SCORE_GPA and gpa >= NO_SCORE_GPA[b][0]:
        no_score = NO_SCORE_GPA[b][1]

    if position:
        z = position["where"]
        submit = _num(row.get("sat_submit_rate" if position["test"] == "SAT" else "act_submit_rate"))
        if policy == "Considered but not required" and submit is not None and submit < 0.50 and z == "low":
            if b in SUBMITTER_SHIFT_BANDS:
                z = "below"
                out["adjustments"].append("to_submitter")
            out["lines"].append("Most admitted students did not send scores; consider applying test-optional here "
                                "if your score is below the middle of this range.")
        category = GRID[b][z]
        if b == "A" and z == "below" and position["p"] >= BAND_A_REACH_FROM:
            category = REACH
        if b == "C" and z == "above" and rate < 0.50:
            category = MATCH
        if b == "C" and z == "low" and rate < BAND_C_LOW_REACH_BELOW:
            category = REACH
        out.update(basis="scores", position=position, zone=z)
        if z in ("below", "far_below") and policy == "Considered but not required" and b in ("C", "D", "E") \
                and _ORDER.index(as_test_optional) > _ORDER.index(category):
            category = as_test_optional
            out["basis"] = "test-optional"
            out["adjustments"].append("test_optional")
            out["lines"].append("Placed as a test-optional applicant: send scores only where they help.")
    else:
        category = no_score
        out["basis"] = "acceptance rate only" if g is None else "acceptance rate and CDS GPA"
        if g is not None and (g >= 0.05 or g <= -0.30):
            out["adjustments"].append("cds_gpa")
    grid = category

    if out["basis"] == "scores" and g is not None and g <= -0.30:
        category = _step(category, -1)
        out["adjustments"].append("cds_gpa")
    if g is not None and g <= -0.30:
        out["lines"].append(f"Your GPA is below this college's average of {cds_gpa:.2f} ({row.get('cds_year')} "
                            "Common Data Set; colleges report GPA differently).")
    if b in ("A", "B") and not position and category != LONG_SHOT and _below_selective_bar(profile, b, g):
        category = LONG_SHOT     # nothing to compare at this school, and the student's own record is below
        out["adjustments"].append("selective_bar")   # what such schools admit (NO_POSITION_BAR)
    if gpa is not None and gpa < 3.30:
        capped = category
        if gpa < 3.00:
            if b == "C":
                capped = LONG_SHOT
            elif b == "D":
                capped = _cap(capped, MATCH)
        elif b == "C":
            capped = _cap(capped, MATCH)
        if capped != category:
            category = capped
            out["adjustments"].append("gpa_cap")
    if profile.get("_rigor") == "standard":
        if b in ("A", "B"):
            category = LONG_SHOT
            out["adjustments"].append("rigor_cap")
        elif b == "C" and category == SAFETY:
            category = MATCH
            out["adjustments"].append("rigor_cap")

    share = _num(row.get("first_year_in_state_share"))
    home = profile.get("home_state")
    if row.get("ownership") == 1 and share is not None and share >= 0.75 and category != LONG_SHOT:
        pct = f"{share * 100:.0f}%"
        if home and home != row.get("state"):
            if rate < 0.50:
                category = _step(category, -1)
                out["adjustments"].append("residency")
            if rate < 0.80:
                out["lines"].append(f"Mostly in-state students ({pct} of first-years); admission is harder from "
                                    "out of state.")
        elif home and b in ("B", "C"):
            easier = _step(category, +1)
            if b == "B":
                easier = _cap(easier, MATCH)
            if easier != category:
                category = easier
                out["adjustments"].append("residency")
                out["lines"].append(f"You're in-state: this university admits mostly residents ({pct} of "
                                    "first-years).")
        elif not home and rate < 0.80:
            out["lines"].append(f"Mostly in-state students ({pct} of first-years): add your home state, since "
                                "admission is usually harder from out of state.")

    if major and major.get("competitive") and category != LONG_SHOT and program_awards is not None \
            and program_awards >= 100:
        size = _num(row.get("student_size")) or 0
        large_public = row.get("ownership") == 1 and size >= 15000
        if rate < COMPETITIVE_MAX_RATE and (large_public or rate < 0.50) \
                or (major.get("key") == "nursing" and (large_public or NURSING_ANY_SCHOOL)):
            category = _step(category, -1)
            out["adjustments"].append("competitive_major")
            out["competitive_fired"] = True
            out["lines"].append("Popular majors like this can be more selective than the university as a whole. "
                                f"Check whether {row.get('name') or 'the school'} admits directly to the major.")

    if category != LONG_SHOT:   # at most two steps from the grid; band A is only Reach; band B never Likely
        i = min(max(_ORDER.index(category), _ORDER.index(grid) - 2, 1), _ORDER.index(grid) + 2)
        category = _ORDER[i]
        if b == "A":
            category = REACH
        elif b == "B":
            category = _cap(category, MATCH)
    out["category"] = category
    return out


def classify(profile: dict, row: dict) -> tuple[str | None, str, dict | None]:
    """(category or None, basis, score position) for one school; long shots come back as None."""
    placed = place(normalize(profile), row)
    category = placed["category"] if placed["category"] != LONG_SHOT else None
    return category, placed["basis"] or placed["reason"] or "long shot", placed["position"]


def ease(placed: dict, row: dict) -> float:
    """How easy admission looks, only to order schools inside a group (higher = easier). Not a probability."""
    rate = admit_rate(row) or (1.0 if row.get("open_admission") else 0.0)
    pos = placed.get("position")
    p = min(max((pos["p"] + 0.5) / 2.0, 0.0), 1.0) if pos else 0.5
    harder = sum(1 for a in placed["adjustments"] if a in ("residency", "competitive_major", "cds_gpa", "gpa_cap"))
    return round(0.5 * rate + 0.5 * p - 0.1 * harder, 4)


# ---------- Price (section 5) ----------

def _coa(profile: dict, row: dict) -> tuple[float | None, bool]:
    """(cost of attendance for this student, out of state at a public)."""
    out_of_state = row.get("ownership") == 1 and profile.get("home_state") != row.get("state")
    ins, oos = _num(row.get("total_price_in_state_on_campus")), _num(row.get("total_price_out_of_state_on_campus"))
    if out_of_state:
        if oos is None and ins is not None:
            ti, to = _num(row.get("tuition_fees_in_state")), _num(row.get("tuition_fees_out_of_state"))
            oos = ins + max(to - ti, 0) if to is not None and ti is not None else None
        return oos, True
    return ins, False


def price_for(profile: dict, row: dict) -> dict:
    """The price shown to this family and how sure it is (5.1). profile must be normalize()d.

    basis: exchange (a regional tuition deal applies: WUE, MSEP, Minnesota reciprocity; estimate),
    out_of_state_range (income up to 110K at an out-of-state public: in-state net price plus the tuition
    difference to the out-of-state cost, midpoint used), cost_of_attendance (full pay, income 200K+, or no other
    figure), full_price_no_income (income
    missing: the cost of attendance, never compared as "within budget" on aid), income (the bracket's net price),
    average_fallback (bracket not reported), range (income 110-200K: midpoint of the 110K+ net price and cost).
    """
    coa, oos = _coa(profile, row)
    income = profile.get("family_income")
    avg = _num(row.get("cost_avg_net_price"))
    diff = 0.0
    if oos:
        ti, to = _num(row.get("tuition_fees_in_state")), _num(row.get("tuition_fees_out_of_state"))
        diff = max(to - ti, 0.0) if to is not None and ti is not None else 0.0
    result = {"value": None, "low": None, "high": None, "basis": "unknown", "certain": False, "estimate": False,
              "coa": coa, "average_net": max(avg, 0.0) if avg is not None else None, "out_of_state": oos,
              "exchange": None}
    deal = exchange_for(profile, row) if oos else None
    ti = _num(row.get("tuition_fees_in_state"))
    if deal and ti is not None and coa is not None:
        # 5.5: a regional tuition deal caps tuition at a share of in-state tuition. The price is the in-state
        # figure plus that extra tuition: an estimate, since each college decides who gets the rate.
        extra = min(max(deal["share"] - 1.0, 0.0) * ti, diff)
        deal_coa = coa - diff + extra
        value, low = deal_coa, None
        if not profile.get("_full_pay") and income is not None and income < 200_000:
            column = income_column(income)[0] if income <= 110_000 else "cost_net_price_income_110k_plus"
            base = _num(row.get(column))
            if base is None:
                base = _num(row.get("cost_avg_net_price"))
            if base is not None:
                low = min(max(base, 0.0) + extra, deal_coa)
                value = low if income <= 110_000 else round((low + deal_coa) / 2)
        result.update(value=value, low=low if income is not None and 110_000 < income < 200_000 else None,
                      high=deal_coa if income is not None and 110_000 < income < 200_000 else None,
                      basis="exchange", estimate=True, exchange={**deal, "coa": deal_coa})
        return result

    def net(column):
        value = _num(row.get(column))
        if value is None:
            return None
        value = max(value, 0.0) + diff
        return min(value, coa) if coa is not None else value

    if profile.get("_full_pay") or (income is not None and income >= 200_000):
        if coa is not None:
            result.update(value=coa, basis="cost_of_attendance", certain=True)
        return result
    if income is None:
        if coa is not None:
            result.update(value=coa, basis="full_price_no_income")
        return result
    if income <= 110_000:
        column, _ = income_column(income)
        value = net(column)
        if value is not None and oos and diff and coa is not None:
            # 5.1b: an out-of-state public's net price for your income isn't published. The in-state figure plus
            # the tuition difference is a floor (it still counts state grants you won't get); the out-of-state cost
            # of attendance is the ceiling. We show both and use the midpoint, never as a certain price.
            result.update(value=round((value + coa) / 2), low=value, high=coa, basis="out_of_state_range",
                          estimate=True)
        elif value is not None:
            result.update(value=value, basis="income", certain=True, estimate=bool(oos and diff))
        elif avg is not None:
            result.update(value=net("cost_avg_net_price"), basis="average_fallback", estimate=True)
        elif coa is not None:
            result.update(value=coa, basis="cost_of_attendance", certain=True)
        return result
    low = net("cost_net_price_income_110k_plus")
    if low is None:
        low = net("cost_avg_net_price")
    if low is not None and coa is not None:
        result.update(value=round((low + coa) / 2), low=low, high=coa, basis="range", estimate=True)
    elif coa is not None:
        result.update(value=coa, basis="cost_of_attendance", certain=True)
    return result


def budget_fit(price: dict, budget) -> str | None:
    """fits / stretch / over / unknown against the budget (5.2); None without a budget."""
    if budget is None:
        return None
    value = price["value"]
    if value is None:
        return "unknown"
    if value <= budget:
        return "fits"
    if value <= budget * 1.15 or value - budget <= 5000:
        return "stretch"
    return "over"


# ---------- Texts (section 8) ----------

def _money(value: float) -> str:
    return "$" + f"{round(value):,}"


def _pct(rate: float) -> str:
    return f"{rate * 100:.0f}%"


def _schools(n: int) -> str:
    return f"{n:,} school{'' if n == 1 else 's'}"


def why_line(placed: dict, row: dict) -> str:
    category = placed["category"]
    rate = admit_rate(row)
    pos = placed.get("position")
    if placed["basis"] == "open admission":
        return "Likely: open admission."
    if rate is None:
        return "We can't place this school: it reports no acceptance rate."
    if category == LONG_SHOT:
        if pos and pos["where"] in ("far_below", "below"):
            return f"Long shot: your {pos['test']} {pos['score']} is {ZONE_WORDS[pos['where']]} here."
        return "Long shot: your odds look well below this school's own acceptance rate."
    label = LABELS[category]
    adjusted = " (adjusted)" if set(placed["adjustments"]) - {"to_submitter", "test_optional"} else ""
    if pos and placed["basis"] == "scores":
        lo, hi = pos["range"]
        conv = f" (converted from your {'ACT' if pos['test'] == 'SAT' else 'SAT'})" if pos["converted"] else ""
        if placed["band"] == "A":
            return (f"Reach: admits {_pct(rate)} of applicants, so it's a reach for everyone. Your {pos['test']} "
                    f"{pos['score']}{conv} is {ZONE_WORDS[pos['where']]} ({lo}-{hi}).")
        return (f"{label}{adjusted}: your {pos['test']} {pos['score']}{conv} is {ZONE_WORDS[pos['where']]} "
                f"({lo}-{hi}); {_pct(rate)} admitted.")
    if placed["basis"] == "test-optional":
        return f"{label}{adjusted}: {_pct(rate)} admitted; placed as a test-optional applicant."
    return f"{label}{adjusted}: {_pct(rate)} admitted; placed by acceptance rate only (no score comparison)."


def price_line(price: dict, fit: str | None) -> str:
    if price["value"] is None:
        return "Price not reported."
    basis = price["basis"]
    if basis == "range":
        text = (f"Between {_money(price['low'])} and {_money(price['high'])} a year depending on aid; use the net "
                "price calculator.")
    elif basis == "merit_estimate":
        text = (f"Estimated with merit aid: about {_money(price['value'])} a year (price before merit "
                f"{_money(price['before_merit'])}; {price['merit_share']:.0f}% of first-years without financial need "
                f"got merit aid averaging {_money(price['merit_award'])}, Common Data Set). Merit aid isn't "
                "guaranteed.")
    elif basis == "exchange":
        deal = price["exchange"]
        pct = f"{deal['share'] * 100:.0f}% of in-state tuition" if deal["share"] > 1 else "about in-state tuition"
        text = (f"With the {deal['name']} rate: about {_money(price['value'])} a year (tuition capped at {pct}; "
                f"full out-of-state cost {_money(price['coa'])}). Each college decides who gets the rate, and for "
                "which majors: check its exchange page.")
    elif basis == "out_of_state_range":
        text = (f"Out of state: between {_money(price['low'])} and {_money(price['high'])} a year (in-state net price "
                "for your income plus the out-of-state tuition difference, up to the full out-of-state cost); "
                "out-of-state aid is limited, so check the net price calculator.")
    else:
        label = {"cost_of_attendance": "Full price (cost of attendance)",
                 "full_price_no_income": "Full price (cost of attendance)",
                 "income": "Typical net price for your income (aided students)",
                 "average_fallback": "Average net price for aided students (estimate: no figure for your income)",
                 }[basis]
        text = f"{label}: {_money(price['value'])} a year"
        if price["out_of_state"] and price["estimate"] and basis in ("income", "average_fallback"):
            text += " (out-of-state estimate)"
        text += "."
    if basis == "full_price_no_income" and price.get("average_net") is not None:
        text += (f" Many families pay less: average net price for aided students {_money(price['average_net'])}. "
                 "Add your income for your price.")
    if fit == "fits" and basis == "out_of_state_range":
        text += " May fit your budget depending on aid."
    elif fit == "fits" and basis == "merit_estimate":
        text += " Fits your budget only with merit aid like this."
    elif fit == "fits" and basis == "exchange":
        text += " Fits your budget if you get the exchange rate."
    elif fit == "fits":
        text += {"full_price_no_income": " Fits your budget at full price.",
                 "average_fallback": " Estimated to fit your budget (aided students' average)."}.get(
                     basis, " Within your budget.")
    elif fit == "stretch":
        text += " A stretch for your budget."
    elif fit == "over":
        text += (" Over your budget at full price; you may qualify for aid: add your income."
                 if basis == "full_price_no_income" else " Over your budget.")
    elif fit == "unknown":
        text += " Can't compare with your budget."
    return text


def major_line(info: dict | None) -> str | None:
    if not info:
        return None
    if info.get("community_college"):
        return info["label"]
    if info.get("related"):
        return f"No {info['major_label'].lower()} major here: related program in {info['name']}."
    if info["awards"] is None:
        return f"{info['name']}: small program (counts withheld for privacy)."
    return f"{info['name']}: {info['awards']:,} bachelor's degrees in 2023-24."


# ---------- Building the list (sections 6 and 7) ----------

def _pct_rank(values: dict) -> dict:
    """{key: percentile 0-1} of the numeric values (ties share the average rank)."""
    items = sorted((v, k) for k, v in values.items() if v is not None)
    n = len(items)
    if n <= 1:
        return {k: 1.0 for _, k in items}
    ranks: dict = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][0] == items[i][0]:
            j += 1
        for t in range(i, j + 1):
            ranks[items[t][1]] = ((i + j) / 2) / (n - 1)
        i = j + 1
    return ranks


def _size_class(size) -> str | None:
    if size is None:
        return None
    return "small" if size < 5000 else "medium" if size < 15000 else "large"


def _grad(row: dict) -> float | None:
    value = row.get("bachelor_grad_rate_6yr")
    return _num(value) if value is not None else _num(row.get("completion_rate"))


def _floor(profile: dict) -> float:
    """Graduation-rate floor for suggested schools (6.6)."""
    sat, act, gpa = profile.get("sat"), profile.get("act"), profile.get("_gpa")
    if (sat and sat >= 1350) or (act and act >= 29) or (gpa and gpa >= 3.8):
        return 0.65
    if (sat and sat >= 1150) or (act and act >= 23):
        return 0.55
    return 0.45


def targets_for(per_category: int) -> dict:
    """List size: 5 -> the default 3 reach / 5 match / 4 likely (same ratios above); under 5 -> n of each."""
    if per_category >= DEFAULT_TARGETS[MATCH]:
        scale = per_category / DEFAULT_TARGETS[MATCH]
        return {c: max(1, round(n * scale)) for c, n in DEFAULT_TARGETS.items()}
    return {c: per_category for c in CATEGORIES}


def _prepare(major: dict | None) -> dict:
    data = {"primary": {}, "related": {}, "earnings": {}}
    if major and not major["undecided"]:
        if major["key"] == "search":
            _search_cips(major)
        data["primary"] = _awards(major["primary"])
        data["related"] = _awards(major["related"] + major["last"])
        data["earnings"] = _program_earnings(major["primary"])
    return data


def _major_info(major: dict | None, school_id, data: dict, allow_related: bool):
    """Major facts for a school: a dict, None (no major asked, or undecided), or False (not offered)."""
    if not major or major["undecided"] or (major["key"] == "search" and not major["primary"]):
        return None
    offered = [(cip, v) for cip, v in data["primary"].get(school_id, {}).items() if v[2]]
    if offered:
        sizes = [v[1] for _, v in offered]
        awards = None if all(s is None for s in sizes) else sum(s or 0 for s in sizes)
        name = max(offered, key=lambda cv: cv[1][1] or 0)[1][0]
        return {"name": name.rstrip("."), "awards": awards, "related": False, "major_label": major["label"]}
    if allow_related:
        rel = [(cip, v) for cip, v in data["related"].get(school_id, {}).items() if v[2]]
        for group in (major["related"], major["last"]):
            hits = [(cip, v) for cip, v in rel if _cip_in(cip, group)]
            if hits:
                _, v = max(hits, key=lambda cv: cv[1][1] or 0)
                return {"name": v[0].rstrip("."), "awards": v[1], "related": True, "major_label": major["label"]}
    return False


def _setting(row: dict) -> str | None:
    locale = (row.get("locale") or "").split(":")[0].strip().lower()
    return locale if locale in SETTINGS else None


def _pref_score(profile: dict, row: dict, distance: float | None) -> float:
    """S_prefs (6.5): the mean over the preferences given; 0.5 when none were given."""
    scores = []
    if profile["_sizes"]:
        cls = _size_class(_num(row.get("student_size")))
        if cls in profile["_sizes"]:
            scores.append(1.0)
        elif cls and any(abs(SIZE_ORDER.index(cls) - SIZE_ORDER.index(s)) == 1 for s in profile["_sizes"]):
            scores.append(0.5)
        else:
            scores.append(0.0)
    if profile["_settings"]:
        st = _setting(row)
        adjacent = {"city": "suburb", "suburb": "city", "town": "rural", "rural": "town"}
        scores.append(1.0 if st in profile["_settings"] else
                      0.5 if st and any(adjacent[s] == st for s in profile["_settings"]) else 0.0)
    limit = profile.get("max_distance_miles")
    if limit and distance is not None:
        scores.append(1.0 if distance <= limit / 2 else max(0.5, 1 - 0.5 * (distance - limit / 2) / (limit / 2)))
    if profile["_states"] and not profile["_states_only"]:
        scores.append(1.0 if row.get("state") in profile["_states"] else 0.0)
    return sum(scores) / len(scores) if scores else 0.5


def _is_home_public(profile: dict, c: dict) -> bool:
    return c["row"].get("ownership") == 1 and c["row"].get("state") == profile.get("_us_state")


def _candidates(profile: dict, major: dict | None, data: dict, rows: list[dict]) -> tuple[list[dict], dict]:
    """Every school that passes the hard filters (6.1), placed and priced, plus counts of what was left out."""
    left = {"no_admission_rate": 0, "no_program": 0, "long_shot": 0, "over_budget": 0, "requires_scores": 0,
            "quality": 0, "no_price": 0, "not_accredited": 0, "out_of_state_public": 0}
    home = profile.get("_home")
    budget = profile.get("budget")
    nursing = bool(major and major["key"] == "nursing")
    filtered = []
    for row in rows:
        if row.get("closed") or row.get("hcm2") or row.get("online_only") or row["id"] in profile["_exclude"]:
            continue
        if profile["_ownership"] and row.get("ownership") not in OWNERSHIP[profile["_ownership"]]:
            continue
        if profile["_states_only"] and row.get("state") not in profile["_states"]:
            continue
        if profile["_size_only"] and profile["_sizes"] \
                and _size_class(_num(row.get("student_size"))) not in profile["_sizes"]:
            continue
        distance = miles(home["latitude"], home["longitude"], row.get("latitude"), row.get("longitude")) \
            if home else None
        limit = profile.get("max_distance_miles")
        if home and limit and (distance is None or distance > limit):
            continue
        if not suggestible(row):
            continue
        if not out_of_state_public_ok(profile, row, distance, exchange_for(profile, row)):
            left["out_of_state_public"] += 1
            continue
        if nursing and row.get("nursing_accredited") is False:
            left["not_accredited"] += 1
            continue
        filtered.append((row, distance))

    primary_count = sum(1 for row, _ in filtered if _major_info(major, row["id"], data, False))
    allow_related = bool(major and major["primary"]) and primary_count < RELATED_FILL_BELOW
    out = []
    for row, distance in filtered:
        info = _major_info(major, row["id"], data, allow_related)
        related_home = False
        if info is False:
            # A home-state public may stay through a related program (labeled), so the student still sees
            # their in-state public option (7.2 forced pick); it is used only for that pick.
            if row.get("ownership") == 1 and row.get("state") == profile.get("_us_state"):
                info = _major_info(major, row["id"], data, True)
                related_home = bool(info)
            if not info:
                left["no_program"] += 1
                continue
        awards = info["awards"] if info and not info["related"] else None
        placed = place(profile, row, major, awards)
        if placed["category"] is None:
            left["requires_scores" if placed["reason"] == "requires scores" else "no_admission_rate"] += 1
            continue
        if placed["category"] == LONG_SHOT:
            left["long_shot"] += 1
            continue
        price = price_for(profile, row)
        fit = budget_fit(price, budget)
        if fit == "over" and (price["certain"] or placed["category"] == SAFETY
                              or price["basis"] in ("out_of_state_range", "exchange", "merit_estimate")
                              or (price["basis"] == "average_fallback" and placed["category"] != REACH)):
            # 5.2: over budget is only shown when aid could change the price (income missing, or the 110-200K
            # range), and then only as a reach or match.
            left["over_budget"] += 1      # 5.2: certain prices over budget; likely schools over at full price
            continue
        if fit == "over" and price["basis"] == "full_price_no_income" and price["out_of_state"] \
                and not _merit(profile, row, placed):
            # 5.2b: aid could bring a private college under the budget, but public universities rarely meet
            # need for out-of-state students; over budget at full price, they stay out unless merit aid is common.
            left["over_budget"] += 1
            continue
        if price["value"] is None or (fit == "unknown" and placed["category"] != REACH):
            left["no_price"] += 1
            continue
        out.append({"row": row, "distance": distance, "major": info, "placed": placed, "price": price,
                    "fit": fit, "related_home": related_home})
    return out, left


MERIT_PRICE_MIN_SHARE = 20   # 5.4b: % of first-years without need who got merit aid (CDS H2A) to estimate with merit


def merit_price(profile: dict, row: dict, placed: dict, price: dict) -> dict | None:
    """The price with the college's average merit award (CDS) for a strong applicant, or None (5.4b).

    Only where the college's own Common Data Set shows merit aid is common for students without need and the
    student is in the top half of its range (or above its average GPA). Always an estimate, never certain, never the
    financial safety."""
    share, award = _num(row.get("pct_ftfy_merit_aid_no_need")), _num(row.get("avg_merit_award_ftfy"))
    if price["value"] is None or share is None or award is None or share < MERIT_PRICE_MIN_SHARE:
        return None
    if not _merit(profile, row, placed):
        return None
    value = max(price["value"] - award, 0.0)
    return {**price, "value": value, "basis": "merit_estimate", "certain": False, "estimate": True,
            "before_merit": price["value"], "merit_award": award, "merit_share": share,
            "low": None, "high": None}


def _merit(profile: dict, row: dict, placed: dict) -> str | None:
    """Merit line only from the college's CDS and only for strong applicants (5.4)."""
    share = _num(row.get("pct_ftfy_merit_aid_no_need"))
    if share is None or share < 15:
        return None
    pos = placed.get("position")
    gpa, cds = profile.get("_gpa"), _num(row.get("gpa_average"))
    if not ((pos and pos["where"] in ("high", "above")) or (gpa is not None and cds is not None and gpa > cds)):
        return None
    award = _num(row.get("avg_merit_award_ftfy"))
    text = f"Merit aid possible: {share:.0f}% of first-years without financial need received merit aid"
    year = f"{row['aid_year']} " if row.get("aid_year") else ""
    return text + (f", averaging {_money(award)}" if award else "") + f" ({year}Common Data Set)."


# 6.3: where in each group the student's position p fits best, and how fast the score falls off.
ACADEMIC_CENTERS = {REACH: 0.35, MATCH: 0.75, SAFETY: 1.10}
ACADEMIC_SCALE = 1.0


def _score(profile: dict, major: dict | None, cands: list[dict], data: dict, all_rows: list[dict]) -> None:
    """Fit 0-100 (6.2): 30 academic + 25 major + 20 money + 15 outcomes + 10 preferences. No prestige term."""
    grad_rank = _cached("grad_rank", lambda: _pct_rank({r["id"]: _grad(r) for r in all_rows}))
    pell_rank = _cached("pell_rank", lambda: _pct_rank({r["id"]: _num(r.get("grad_rate_pell")) for r in all_rows}))
    ret_rank = _cached("ret_rank", lambda: _pct_rank({r["id"]: _num(r.get("retention_rate")) for r in all_rows}))
    earn_rank = _cached("earn_rank", lambda: _pct_rank({r["id"]: _num(r.get("earnings_median_10yr"))
                                                        for r in all_rows}))
    totals = _total_awards()
    offered = [c for c in cands if c["major"] and not c["major"]["related"]]

    def awards(c):
        return c["major"]["awards"] if c["major"]["awards"] is not None else 5

    size_rank = _pct_rank({c["row"]["id"]: math.log1p(awards(c)) for c in offered})
    depth_rank = _pct_rank({c["row"]["id"]: awards(c) / max(totals.get(c["row"]["id"], 0), 1) for c in offered})
    earn_major = _pct_rank({c["row"]["id"]: data["earnings"].get(c["row"]["id"]) for c in offered})
    undecided = bool(major and major["undecided"])
    breadth_rank = _pct_rank({c["row"]["id"]: _breadth().get(c["row"]["id"]) for c in cands}) if undecided else {}
    prices = _pct_rank({c["row"]["id"]: c["price"]["value"] for c in cands})
    low_income = (profile.get("family_income") is not None and profile["family_income"] < 48_000) \
        or bool(profile.get("pell_eligible"))
    centers = ACADEMIC_CENTERS
    for c in cands:
        sid, row, placed = c["row"]["id"], c["row"], c["placed"]
        pos = placed["position"]
        if pos:
            s_acad = max(0.0, 1 - abs(pos["p"] - centers[placed["category"]]) / ACADEMIC_SCALE)
        else:
            gpa, cds = profile.get("_gpa"), _num(row.get("gpa_average"))
            s_acad = min(1.0, 0.5 + (0.2 if gpa is not None and cds is not None and gpa >= cds else 0))
        if c["major"] is None:
            s_major = breadth_rank.get(sid, 0.5) if undecided else 0.5
        elif c["major"]["related"]:
            s_major = 0.1
        else:
            s_major = 0.6 * size_rank.get(sid, 0) + 0.4 * depth_rank.get(sid, 0)
            if (major["key"] in ("business", "finance", "accounting", "marketing") and row.get("aacsb")) \
                    or earn_major.get(sid, 0) >= 2 / 3:
                s_major = min(1.0, s_major + 0.1)
        if c["fit"] is None:
            s_money = 1 - prices.get(sid, 0.5) if c["price"]["value"] is not None else 0.2
        else:
            s_money = {"fits": 1.0, "stretch": 0.5, "unknown": 0.2, "over": 0.1}[c["fit"]]
        if _merit(profile, row, placed):
            s_money = min(1.0, s_money + 0.1)
        g = pell_rank.get(sid) if low_income and sid in pell_rank else grad_rank.get(sid)
        parts = [v for v in (g, ret_rank.get(sid), earn_rank.get(sid)) if v is not None]
        s_out = sum(parts) / len(parts) if parts else 0.3
        s_pref = _pref_score(profile, row, c["distance"])
        c["parts"] = {"academic": s_acad, "major": s_major, "money": s_money, "outcomes": s_out, "prefs": s_pref}
        c["fit_score"] = round(_fit(profile, c, s_acad, s_major, s_money, s_out, s_pref), 2)
        c["ease"] = ease(placed, row)


# Fit weights (6.2), calibrated on the 30 benchmark profiles against the schools the two counselors chose
# (a weighted logistic fit of their picks on fit_features(), ridge 1.0; leave-one-profile-out overlap 53% vs 56%
# in sample, docs/counseling/BENCHMARK_RESULTS.md). The terms are the method's five scores plus what counselors
# weigh: graduation rate and retention, closeness to home, the home state and its publics, neighboring states,
# research universities and liberal arts colleges (Carnegie types), a tuition exchange, campus size. Admission
# rate and rankings are not terms: fit is never prestige.
FIT_WEIGHTS = {"academic": 1.399, "major": 1.684, "money": -0.82, "outcomes": 0.564, "prefs": 2.025,
               "grad_rate": 2.291, "log_size": 0.236, "log_awards": 0.111, "public": 0.05, "home_state": 2.81,
               "log_distance": -0.328, "home_public": 1.65, "neighbor": 0.937, "research": 1.118,
               "liberal_arts": 0.935, "retention": 0.765, "over": -0.475, "stretch": -0.325, "religious": -0.262,
               "exchange": 2.057}
LIBERAL_ARTS_TYPES = ("Baccalaureate Colleges: Arts & Sciences Focus",)


def _state_centers() -> dict:
    """{state: (latitude, longitude)}: the mean of the state's ZIP code points (Census ZCTA), for a rough distance
    from home when only the home state is known."""
    def load():
        try:
            rows = execute_sql("SELECT state, avg(latitude) AS lat, avg(longitude) AS lon FROM zip_codes "
                               "WHERE latitude IS NOT NULL GROUP BY state")
        except Exception:  # noqa: BLE001 - a database without ZIP codes still builds lists
            return {}
        return {r["state"]: (float(r["lat"]), float(r["lon"])) for r in rows if r["lat"] is not None}
    return _cached("state_centers", load)


def _rough_distance(profile: dict, c: dict) -> float | None:
    if c["distance"] is not None:
        return c["distance"]
    center = _state_centers().get(profile.get("_us_state")) if profile.get("_us_state") else None
    if not center:
        return None
    return miles(center[0], center[1], c["row"].get("latitude"), c["row"].get("longitude"))


def fit_features(profile: dict, c: dict) -> dict:
    """The terms of the fit score for one candidate (6.2). c must carry "parts" from _score."""
    row, parts = c["row"], c["parts"]
    major = c["major"] or {}
    home, state = profile.get("_us_state"), row.get("state")
    public = row.get("ownership") == 1
    distance = _rough_distance(profile, c)
    affiliation = (row.get("religious_affiliation") or "").lower()
    return {
        "academic": parts["academic"], "major": parts["major"], "money": parts["money"],
        "outcomes": parts["outcomes"], "prefs": parts["prefs"], "grad_rate": _grad(row) or 0.5,
        "log_size": math.log1p(_num(row.get("student_size")) or 0),
        "log_awards": math.log1p(major.get("awards") or 0) if major and not major.get("related") else 0.0,
        "public": float(public), "home_state": float(bool(home) and state == home),
        "home_public": float(public and bool(home) and state == home),
        "neighbor": float(bool(home) and state in STATE_NEIGHBORS.get(home, ())),
        "log_distance": math.log1p(distance) if distance is not None else 6.5,
        "research": float(row.get("carnegie_basic") in NATIONAL_PUBLIC_TYPES),
        "liberal_arts": float(row.get("carnegie_basic") in LIBERAL_ARTS_TYPES),
        "retention": _num(row.get("retention_rate")) or 0.7,
        "over": float(c["fit"] == "over"), "stretch": float(c["fit"] == "stretch"),
        "exchange": float(c["price"]["basis"] == "exchange"),
        "merit": float(c["price"]["basis"] == "merit_estimate"),
        "religious": float(bool(affiliation) and affiliation not in ("not applicable", "none", "no")),
    }


def _fit(profile: dict, c: dict, *_parts) -> float:
    features = fit_features(profile, c)
    return 10 * sum(w * features.get(k, 0.0) for k, w in FIT_WEIGHTS.items())


def _quality_ok(c: dict, floor: float, profile: dict | None = None) -> bool:
    """Quality floor (6.6): graduation rate (higher for likely schools) and first-year retention."""
    row = c["row"]
    if profile is not None and _is_home_public(profile, c):
        floor = min(floor, HOME_PUBLIC_FLOOR - 0.05)   # the likely bonus below brings it back to the home floor
    ret = _num(row.get("retention_rate"))
    if ret is not None and ret < 0.60:
        return False
    grad = _grad(row)
    if grad is None:
        return c["placed"]["category"] != SAFETY
    return grad >= floor + (0.05 if c["placed"]["category"] == SAFETY else 0)


def _name_root(name: str) -> str:
    return re.split(r"-| at ", name)[0].strip().lower()


def _financial_safety(c: dict, budget) -> bool:
    """A likely school whose price is certain and within the budget (5.3)."""
    price = c["price"]
    if price["value"] is None or c["placed"]["category"] != SAFETY:
        return False
    if price["basis"] in ("range", "out_of_state_range"):   # only the full cost of attendance is certain
        return price["high"] is not None and (budget is None or price["high"] <= budget)
    sure = price["certain"] or price["basis"] == "full_price_no_income"
    return sure and (budget is None or price["value"] <= budget)


# Diversity penalties in fit points (7.2).
PENALTIES = {"state": 8, "ownership": 5, "size": 4}
STATE_REPEAT_AFTER = 3


# 7.1b: the shape follows the student, as both counselors do ("balance follows the student, not a fixed 4/4/4"):
# from the default 3/5/4, each group gets at least its target minus FLEX_UNDER (1 reach, 3 match, 3 likely) and at
# most its target plus FLEX_OVER (4 reach, 7 match, 7 likely); the rest of the list goes to the best fits.
FLEX_OVER = {REACH: 1, MATCH: 2, SAFETY: 3}
FLEX_UNDER = {REACH: 2, MATCH: 2, SAFETY: 1}
FLEX_MIN = {REACH: 1, MATCH: 1, SAFETY: 1}


def flex_bounds(targets: dict) -> tuple[dict, dict]:
    """(minimum, maximum) schools per group for a list of this size; small (free) lists keep a fixed shape."""
    if sum(targets.values()) < sum(DEFAULT_TARGETS.values()):
        return dict(targets), dict(targets)
    low = {k: max(FLEX_MIN.get(k, 1), n - FLEX_UNDER.get(k, 1)) for k, n in targets.items()}
    return low, {k: n + FLEX_OVER[k] for k, n in targets.items()}


def _select(profile: dict, pool: dict, targets: dict, extra: int) -> tuple[dict, dict]:
    """Greedy, diverse picks per category (7.2), forced picks first. Returns (core picks, further picks)."""
    chosen: list[dict] = []
    picks = {k: [] for k in CATEGORIES}
    budget = profile.get("budget")
    total = sum(targets.values())

    def penalty(c, category):
        row = c["row"]
        pen = 0.0
        if not (profile["_states_only"] and len(profile["_states"]) == 1) \
                and row.get("state") != profile.get("_us_state") \
                and sum(1 for x in chosen if x["row"].get("state") == row.get("state")) >= STATE_REPEAT_AFTER:
            pen += PENALTIES["state"]
        if not profile["_ownership"] and len(chosen) >= 2:
            same = sum(1 for x in chosen if (x["row"].get("ownership") == 1) == (row.get("ownership") == 1))
            if same / len(chosen) >= 0.75:
                pen += PENALTIES["ownership"]
        if not profile["_sizes"] and picks[category]:
            cls = _size_class(_num(row.get("student_size")))
            if all(_size_class(_num(x["row"].get("student_size"))) == cls for x in picks[category]):
                pen += PENALTIES["size"]
        root = _name_root(row["name"])
        same_root = sum(1 for x in chosen if _name_root(x["row"]["name"]) == root)
        if same_root >= 2:
            pen += 20
        if same_root >= 1 and any(x["row"]["name"].split("-")[0] == row["name"].split("-")[0] for x in chosen):
            pen += 25
        return pen

    def allowed(c, forced=False):
        if any(x["row"]["id"] == c["row"]["id"] for x in chosen):
            return False
        if c["related_home"] and not forced:
            return False
        if c["fit"] == "over" and sum(1 for x in chosen if x["fit"] == "over") >= total // 2:
            return False   # over budget at full price (income missing): at most half the list (5.2)
        if c["price"]["value"] is None and any(x["price"]["value"] is None for x in chosen):
            return False   # unknown price: at most one
        return True

    def best(cands, category, forced=False):
        options = [c for c in cands if allowed(c, forced)]
        if not options:
            return None
        return max(options, key=lambda c: (round(c["fit_score"] - penalty(c, category), 1),
                                           c["major"] is not None and not c["major"]["related"],
                                           -(c["price"]["value"] or 9e9), _grad(c["row"]) or 0, c["row"]["name"]))

    def take(c, category, forced=None):
        c["forced"] = forced
        chosen.append(c)
        picks[category].append(c)

    safety = [c for c in pool[SAFETY] if _financial_safety(c, budget) and not c["related_home"]]
    if not safety:   # an in-state public through a related program beats having no financial safety
        safety = [c for c in pool[SAFETY] if _financial_safety(c, budget)]
        for c in safety:
            c["related_home"] = False
    if safety:
        if budget is None:
            take(min(safety, key=lambda x: (x["price"]["value"], -x["fit_score"])), SAFETY, "financial_safety")
        else:
            take(best(safety, SAFETY), SAFETY, "financial_safety")
    if profile.get("_us_state") and profile["_ownership"] in (None, "public") \
            and not any(_is_home_public(profile, x) for x in chosen):
        for category in (SAFETY, MATCH, REACH):
            home = [x for x in pool[category] if _is_home_public(profile, x)]
            c = best([x for x in home if not x["related_home"]], category) or best(home, category, forced=True)
            if c and len(picks[category]) < targets[category]:
                take(c, category, "home_state_public")
                break
    if any(x["placed"]["competitive_fired"] for group in pool.values() for x in group) \
            and not any(not x["placed"]["competitive_fired"] for x in picks[SAFETY]):
        c = best([x for x in pool[SAFETY] if not x["placed"]["competitive_fired"]], SAFETY)
        if c and len(picks[SAFETY]) < targets[SAFETY]:
            take(c, SAFETY, "major_safety")
    low, high = flex_bounds(targets)
    for category in (SAFETY, MATCH, REACH):
        while len(picks[category]) < low[category]:
            c = best(pool[category], category)
            if c is None:
                break
            take(c, category)
    while sum(len(v) for v in picks.values()) < total:
        options = [(best(pool[k], k), k) for k in CATEGORIES if len(picks[k]) < high[k]]
        options = [(c, k) for c, k in options if c is not None]
        if not options:
            break
        c, k = max(options, key=lambda o: o[0]["fit_score"] - penalty(o[0], o[1]))
        take(c, k)
    more = {k: [] for k in CATEGORIES}
    for category in (SAFETY, MATCH, REACH):
        while len(more[category]) < extra:
            c = best(pool[category], category)
            if c is None:
                break
            c["forced"] = None
            chosen.append(c)
            more[category].append(c)
    return picks, more


def _community_colleges(profile: dict, major: dict | None, limit: int) -> list[dict]:
    """Public two-year colleges near home (or in the home state) within the budget, as starting points (7.3)."""
    home = profile.get("_home")
    if not profile.get("_us_state") and not home:
        return []
    budget = profile.get("budget")
    cips = major["primary"] if major and not major["undecided"] else []
    assoc = _awards(cips, level=2) if cips else {}
    found = []
    for row in _all_rows("two_year"):
        if row.get("closed") or row.get("hcm2") or row.get("online_only"):
            continue
        distance = miles(home["latitude"], home["longitude"], row.get("latitude"), row.get("longitude")) \
            if home else None
        if home:
            if distance is None or distance > (profile.get("max_distance_miles") or 60):
                continue
        elif row.get("state") != profile.get("_us_state"):
            continue
        price = price_for(profile, row)
        fit = budget_fit(price, budget)
        if price["value"] is None or fit not in (None, "fits"):
            continue
        program = next((v[0].rstrip(".") for v in assoc.get(row["id"], {}).values() if v[2]), None)
        if cips and not program and any(assoc.values()) and len(found) >= limit:
            continue
        label = (f"Community college: associate degree in {program}, then transfer to a four-year school."
                 if program else "Community college: start here and transfer to a four-year school.")
        placed = {"category": SAFETY, "band": "E", "basis": "open admission", "position": None, "zone": None,
                  "adjustments": ["community_college"], "lines": [], "competitive_fired": False, "reason": None}
        found.append({"row": row, "distance": distance, "placed": placed, "price": price, "fit": fit,
                      "major": {"community_college": True, "label": label, "related": False, "awards": None,
                                "name": program or "General studies"},
                      "related_home": False, "fit_score": 0.0, "ease": 1.0,
                      "_sort": (distance if distance is not None else 0, price["value"])})
    found.sort(key=lambda c: c["_sort"])
    return found[:limit]


def _item(profile: dict, c: dict, deadlines: dict | None = None) -> dict:
    """One school card: the category, why, and the facts behind it (section 8)."""
    row, placed, price = c["row"], c["placed"], c["price"]
    sat, act = score_ranges(row)
    category = placed["category"]
    long_shot = category == LONG_SHOT
    reasons = [why_line(placed, row)]
    line = major_line(c.get("major"))
    if line:
        reasons.append(line)
    reasons.append(price_line(price, c.get("fit")))
    grad = _grad(row)
    outcomes = []
    if grad is not None:
        outcomes.append(f"{_pct(grad)} graduate")
    if row.get("earnings_median_10yr") is not None:
        outcomes.append(f"median earnings {_money(float(row['earnings_median_10yr']))} ten years after starting")
    if outcomes:
        reasons.append("Outcomes: " + ", ".join(outcomes) + ".")
    reasons += [x for x in placed["lines"] if not x.startswith("Open admission")]
    merit = _merit(profile, row, placed)
    if merit:
        reasons.append(merit)
    if profile.get("family_income") is not None and not profile["_full_pay"] \
            and row.get("pct_need_met_ftfy") is not None:
        year = f"{row['aid_year']} " if row.get("aid_year") else ""
        reasons.append(f"Meets on average {float(row['pct_need_met_ftfy']):.0f}% of need "
                       f"({year}Common Data Set).")
    if profile.get("ed_willing") and category == REACH and placed["band"] in ("B", "C") \
            and placed["zone"] in ("high", "above") and row.get("ed_applicants") and row.get("ed_admits") \
            and profile.get("family_income") is not None:
        ed = row["ed_admits"] / row["ed_applicants"]
        reasons.append(f"Early Decision rate {_pct(ed)} vs overall {_pct(admit_rate(row))} ({row.get('cds_year')} "
                       "CDS). ED is binding: apply ED only if this is your clear first choice and the price is "
                       "confirmed with the net price calculator.")
    if row.get("factor_rigor") in ("very_important", "Very Important", "very important"):
        reasons.append("This college rates course rigor as very important.")
    affiliation = row.get("religious_affiliation")
    if affiliation and affiliation.lower() not in ("not applicable", "none", "no"):
        reasons.append(f"Religious affiliation: {affiliation}.")
    if c.get("distance") is not None:
        d = float(c["distance"])
        reasons.append("Less than 1 mile from home." if d < 1 else f"{d:,.0f} miles from home.")
    if deadlines and deadlines.get(row["id"]):
        reasons.append(deadlines[row["id"]])
    info = c.get("major") or {}
    return {
        "id": row["id"], "name": row["name"], "city": row.get("city"), "state": row.get("state"),
        "ownership": OWNERSHIP_LABELS.get(row.get("ownership")),
        "category": REACH if long_shot else category, "label": "Long shot" if long_shot else LABELS.get(category),
        "long_shot": long_shot, "basis": placed["basis"] or placed["reason"],
        "adjustments": placed["adjustments"], "zone": placed["zone"], "band": placed["band"],
        "reasons": reasons,
        "admission_rate": admit_rate(row), "open_admission": bool(row.get("open_admission")),
        "sat_range": list(sat) if sat else None, "act_range": list(act) if act else None,
        "test_policy": row.get("test_score_policy"),
        "net_price": round(price["value"]) if price["value"] is not None else None,
        "net_price_low": round(price["low"]) if price.get("low") is not None else None,
        "net_price_high": round(price["high"]) if price.get("high") is not None else None,
        "net_price_is_estimate": bool(price["estimate"]),
        "net_price_basis": price["basis"] if price["value"] is not None else None,
        "cost_of_attendance": round(price["coa"]) if price.get("coa") is not None else None,
        "average_net_price": round(price["average_net"]) if price.get("average_net") is not None else None,
        "budget_fit": c.get("fit"),
        "financial_safety": c.get("forced") == "financial_safety",
        "forced": c.get("forced"),
        "distance_miles": round(float(c["distance"]), 1) if c.get("distance") is not None else None,
        "student_size": _int(row.get("student_size")),
        "completion_rate": grad,
        "earnings_median_10yr": _int(row.get("earnings_median_10yr")),
        "program": info.get("name"), "program_awards": info.get("awards"),
        "program_is_related": bool(info.get("related")),
        "community_college": bool(info.get("community_college")),
        "fit": c.get("fit_score"), "ease": c.get("ease"),
        "net_price_calculator_url": row.get("net_price_calculator_url"),
        "copilot_score": _num(row.get("copilot_score")),
        "cds_gpa": _num(row.get("gpa_average")),
        "cds_year": row.get("cds_year") if row.get("gpa_average") is not None else None,
    }


DEADLINE_NAMES = {"early_action": "Early Action", "early_decision": "Early Decision",
                  "early_decision_2": "Early Decision II", "regular": "Regular", "restrictive_early_action":
                  "Restrictive Early Action", "rolling": "Rolling", "priority": "Priority"}


def _deadlines(ids: list[int]) -> dict:
    if not ids or "deadline_date" not in _columns().get("school_deadlines", set()):
        return {}
    try:
        rows = execute_sql("SELECT unitid, deadline_type, deadline_date FROM school_deadlines WHERE unitid IN ("
                           + ", ".join(["%s"] * len(ids)) + ") ORDER BY deadline_date", tuple(ids))
    except Exception:  # noqa: BLE001 - the list is still useful without deadlines
        return {}
    found: dict = {}
    for r in rows:
        kind = DEADLINE_NAMES.get(r["deadline_type"], str(r["deadline_type"]).replace("_", " ").capitalize())
        found.setdefault(r["unitid"], []).append(f"{kind} {str(r['deadline_date'])[:10]}")
    return {k: "Deadlines (Fall 2027 cycle): " + ", ".join(v[:3]) + "." for k, v in found.items()}


def _state_aid(state: str | None) -> list[dict]:
    if not state or "program_name" not in _columns().get("state_aid_programs", set()):
        return []
    try:
        rows = execute_sql("SELECT program_name, award_amount, application_deadline, source_url "
                           "FROM state_aid_programs WHERE state = %s", (state,))
    except Exception:  # noqa: BLE001
        return []
    return [{"name": r["program_name"], "award": r.get("award_amount"), "deadline": r.get("application_deadline"),
             "url": r.get("source_url")} for r in rows]


def sort_group(items: list[dict], order: str = "ease") -> list[dict]:
    """ease: easiest to hardest to get into (estimate), fit breaks ties; fit: best fit; price: lowest price."""
    if order == "fit":
        return sorted(items, key=lambda s: (-(s.get("fit") or 0), s["name"]))
    if order == "price":
        return sorted(items, key=lambda s: (s["net_price"] if s.get("net_price") is not None else 9e9, s["name"]))
    return sorted(items, key=lambda s: (-(s.get("ease") or 0), -(s.get("fit") or 0), s["name"]))


def build_school_list(profile: dict, per_category: int, more: int = 0) -> dict:
    """{reach, match, safety: [school...], more: {group: [...]}, available, targets, notes, asks, rules, ...}.

    per_category sets the list size (5 = the default 3 reach / 5 match / 4 likely; 2 = the free 2/2/2).
    more: up to this many further picks per group for "Show more" (paid plans), from the same pool.
    """
    profile = normalize(profile)
    if profile.get("home_zip"):
        home = home_coordinates(profile["home_zip"])
        profile["_home"] = home
        if not profile.get("home_state"):
            profile["home_state"] = profile["_us_state"] = home["state"]
    elif profile.get("max_distance_miles"):
        raise ListError("Add your ZIP code to search by distance.")
    major = resolve_major(profile.get("intended_major"))
    data = _prepare(major)
    rows = _all_rows("four_year")
    cands, left = _candidates(profile, major, data, rows)
    _score(profile, major, cands, data, rows)

    targets = targets_for(per_category)
    floor = _floor(profile)
    used_floor = floor
    for f in [round(floor - 0.05 * i, 2) for i in range(int(round((floor - 0.40) / 0.05)) + 1)]:
        used_floor = f
        pool = {k: [] for k in CATEGORIES}
        missing_grad = 0
        for c in cands:
            if not _quality_ok(c, f, profile):
                continue
            if _grad(c["row"]) is None:
                if missing_grad >= 1:
                    continue
                missing_grad += 1
            pool[c["placed"]["category"]].append(c)
        if all(len(pool[k]) >= targets[k] for k in CATEGORIES):
            break
    left["quality"] = len(cands) - sum(len(v) for v in pool.values())

    picks, extra = _select(profile, pool, targets, more)
    budget = profile.get("budget")
    cc_used = []
    if budget is not None and not any(_financial_safety(c, budget) for c in picks[SAFETY]):
        cc_used = _community_colleges(profile, major, 2)
        for i, c in enumerate(cc_used):
            c["forced"] = "financial_safety" if i == 0 else "community_college"
        picks[SAFETY] = (cc_used + picks[SAFETY])[:max(targets[SAFETY], len(cc_used))]

    ids = [c["row"]["id"] for k in CATEGORIES for c in picks[k] + extra[k]]
    deadlines = _deadlines(ids)
    result = {k: sort_group([_item(profile, c, deadlines) for c in picks[k]]) for k in CATEGORIES}
    more_items = {k: sort_group([_item(profile, c, deadlines) for c in extra[k]]) for k in CATEGORIES}
    available = {k: len(pool[k]) for k in CATEGORIES}
    safety_possible = bool(cc_used) or any(_financial_safety(c, budget) for c in pool[SAFETY])
    available[SAFETY] += len(cc_used)
    notes, asks = list_notes(profile, major, targets, left, result, cc_used, floor, used_floor)
    return {**result, "more": more_items, "available": available, "targets": targets, "per_category": per_category,
            "notes": notes, "asks": asks, "rules": RULES, "home_state_used": profile.get("home_state"),
            "hidden": {k: 0 for k in CATEGORIES}, "full_list_size": sum(len(result[k]) for k in CATEGORIES),
            "major": _major_summary(major), "left_out": left, "financial_safety_available": safety_possible,
            "order": "Easiest to hardest to get into (estimate)",
            "state_aid": _state_aid(profile.get("_us_state"))}


def limit_list(result: dict, per_category: int) -> dict:
    """A built list cut to per_category schools a group (the free plan), keeping the best-fit ones.

    hidden says how many suggestions of the full balanced list each group holds back; more is emptied.
    """
    cut = dict(result)
    cut["hidden"] = {}
    for k in CATEGORIES:
        best = sorted(result[k], key=lambda s: -(s.get("fit") or 0))[:per_category]
        keep = {s["id"] for s in best}
        cut[k] = [s for s in result[k] if s["id"] in keep]
        cut["hidden"][k] = len(result[k]) - len(cut[k])
    cut["more"] = {k: [] for k in CATEGORIES}
    cut["full_list_size"] = sum(len(result[k]) for k in CATEGORIES)
    cut["per_category"] = per_category
    return cut


def _major_summary(major: dict | None) -> dict | None:
    if not major:
        return None
    if major["undecided"]:
        summary = "Undecided: schools with many majors rank higher."
    elif major["primary"]:
        summary = f"{major['label']}: we look for CIP {', '.join(c.replace('.*', '.xx') for c in major['primary'])}."
    else:
        summary = f"We couldn't match \"{major['text']}\" to a major, so all majors are shown."
    return {"text": major["text"], "label": major["label"], "cips": major["primary"], "related": major["related"],
            "undecided": major["undecided"], "note": major.get("note"), "summary": summary}


PLACEMENT_FIELDS = ("sat", "act", "gpa", "gpa_unweighted", "gpa_weighted", "family_income", "income_bracket",
                    "full_pay", "budget", "home_state", "test_optional", "test_optional_intent", "rigor",
                    "intended_major")


def schools_for_ids(ids: list[int], profile: dict) -> list[dict]:
    """The same school items as a built list, for given schools (saved schools, a shared report).

    Placement and price use the same rules as build_school_list; the list filters (distance, type, size, major
    offered, budget) are not applied to schools someone chose. A long shot comes back in reach with
    long_shot=True; a school that can't be placed gets category None.
    """
    return schools_for_many([("one", ids, profile)])["one"]


def schools_for_many(requests: list[tuple]) -> dict:
    """schools_for_ids for many (key, ids, profile) at once: {key: [school item, ...]}.

    One query for all the schools plus one program query per competitive major, so the Professional workspace
    dashboard places hundreds of students' lists quickly.
    """
    found: dict = {}
    wanted = []
    all_ids: set = set()
    for key, ids, profile in requests:
        ids = [int(i) for i in dict.fromkeys(ids)]
        found[key] = []
        if ids:
            prof = normalize({k: profile.get(k) for k in PLACEMENT_FIELDS if profile.get(k) is not None})
            wanted.append((key, ids, prof))
            all_ids.update(ids)
    if not wanted:
        return found
    rows = {r["id"]: r for r in _rows_for_ids(sorted(all_ids))}
    needs: dict = {}
    for _, ids, prof in wanted:
        major = resolve_major(prof.get("intended_major"))
        prof["_major"] = major if major and major["competitive"] else None
        if prof["_major"]:
            needs.setdefault(tuple(major["primary"]), set()).update(ids)
    awards = {cips: _awards(list(cips), ids=sorted(ids_)) for cips, ids_ in needs.items()}
    for key, ids, prof in wanted:
        major = prof["_major"]
        amap = awards.get(tuple(major["primary"]), {}) if major else {}
        for school_id in ids:
            row = rows.get(school_id)
            if row is None:
                continue
            sizes = [v[1] for v in amap.get(school_id, {}).values() if v[2]]
            n = sum(s or 0 for s in sizes) if sizes and not all(s is None for s in sizes) else None
            placed = place(prof, row, major, n)
            price = price_for(prof, row)
            c = {"row": row, "distance": None, "placed": placed, "price": price,
                 "fit": budget_fit(price, prof.get("budget")), "major": None}
            if placed["category"] is None:
                item = _item(prof, {**c, "placed": {**placed, "category": REACH}})
                item.update(category=None, label=None, long_shot=False, basis=placed["reason"])
                item["reasons"][0] = ("We can't place this school: it reports no acceptance rate."
                                      if placed["reason"] == "no acceptance rate" else "Requires SAT/ACT scores.")
            else:
                c["ease"] = ease(placed, row)
                item = _item(prof, c)
            found[key].append(item)
    return found


def list_notes(profile: dict, major: dict | None, targets: dict, left: dict, result: dict, cc_used: list,
               floor: float, used_floor: float) -> tuple[list[str], list[str]]:
    """Plain-language notes for the page and the inputs worth asking for (asks)."""
    notes, asks = [], []
    if not profile.get("home_state"):
        asks.append("home_state")
        notes.append("Add your home state: public universities are priced at out-of-state cost and in-state "
                     "admission rules aren't applied until you do.")
    if profile.get("family_income") is None and not profile["_full_pay"]:
        asks.append("family_income")
        notes.append("Prices are the full cost of attendance because no family income was given. Many families "
                     "pay less: add your income range (or choose full pay) to see your price.")
    if not (profile.get("sat") or profile.get("act") or profile.get("_gpa") is not None
            or profile.get("_test_optional")):
        asks.append("academics")
        notes.append("Without a GPA or test score this list is generic: schools are placed by acceptance rate only.")
    if profile.get("_gpa_note") == "weighted":
        notes.append("Your GPA looks weighted (above 4.0); we used an unweighted estimate.")
    if profile.get("_test_optional"):
        notes.append("You chose test-optional: scores aren't used, and schools that require SAT/ACT are left out. Test "
                     "policies change from year to year and our policy data is the latest federal (IPEDS) report: "
                     "confirm each college's current policy on its admissions site.")
    if major and major.get("note"):
        notes.append(major["note"])
    low, _ = flex_bounds(targets)
    for category in CATEGORIES:
        n = len(result[category])
        if n < low[category]:
            why = []
            if left["over_budget"]:
                why.append("budget")
            if profile.get("max_distance_miles"):
                why.append("distance")
            if left["no_program"]:
                why.append("major offered")
            label = LABELS[category].lower()
            notes.append(f"Only {n} {label} school{'' if n == 1 else 's'} fit{'s' if n == 1 else ''} "
                         f"(we aim for {targets[category]})" + (f": limited by {', '.join(why)}." if why else "."))
    if cc_used:
        notes.append("No four-year likely school is certain to fit your budget, so nearby community colleges are "
                     "included as affordable starting points with a transfer path.")
    elif profile.get("budget") is not None and not any(s.get("financial_safety") for s in result[SAFETY]):
        notes.append("No likely school is certain to fit your budget. Check in-state public options and community "
                     "college transfer pathways.")
    if used_floor < floor:
        notes.append(f"Few schools passed our graduation-rate floor ({_pct(floor)}), so it was lowered to "
                     f"{_pct(used_floor)} to fill the list.")
    if left["long_shot"]:
        notes.append(f"Left out {_schools(left['long_shot'])} where your scores are well below the middle 50% "
                     "(long shots).")
    if left["requires_scores"]:
        notes.append(f"Left out {_schools(left['requires_scores'])} that require SAT/ACT scores.")
    if left.get("out_of_state_public"):
        notes.append("Out-of-state public universities are suggested only when they are research universities, in a "
                     "neighboring state, or offer you a regional tuition deal (WUE, MSEP, Minnesota reciprocity): "
                     "elsewhere you'd pay full out-of-state price with little aid.")
    if left["over_budget"]:
        notes.append(f"Left out {_schools(left['over_budget'])} over your budget.")
    return notes, asks
