"""
Personalized school list: reach / match / safety schools for one student, from public data only.

Every number comes from the database (College Scorecard `schools`, IPEDS `ipeds_admissions`,
`ipeds_costs`, `ipeds_profile`, `programs`, `zip_codes`); the code below only filters, compares
and formats them. No AI is involved, so a list costs nothing to build and never counts against the
daily question limit.

Which schools are considered (all in one SQL query):
  - bachelor's-granting schools (schools.highest_degree >= 3) in the latest Scorecard year;
  - the student's filters: distance from their ZIP code (miles_between), public / private, size,
    budget, test-optional only, intended major (a bachelor's program in the latest programs year).

How each school is classified (classify() below; the same text is returned as RULES):
  1. Open admission (IPEDS says the school admits every qualified applicant) -> safety.
  2. No acceptance rate reported (and not open admission) -> left out: we can't place it honestly.
  3. Acceptance rate under 15% -> reach for everyone, whatever the scores.
  4. When the student gave a score the school reports a range for (SAT: reading + math 25th and
     75th percentiles added together; ACT: composite 25th and 75th percentiles), and the school
     considers test scores (IPEDS test policy is not "Not considered"):
       - score below the 25th percentile -> reach
       - score above the 75th percentile -> safety if the acceptance rate is 50% or more, else match
       - score inside the middle 50% -> reach if the acceptance rate is under 30%; safety if the
         score is at or above the middle of the range and the acceptance rate is 75% or more;
         otherwise match
  5. Otherwise (no score given, no range reported, or a test-blind school) the acceptance rate alone
     decides, and the school is marked basis="acceptance rate only":
       under 30% -> reach, 30% to under 75% -> match, 75% or more -> safety.
  GPA is never used to place schools: federal data doesn't report admitted students' GPAs. Where a
  college's own Common Data Set reports its average high school GPA (cds_admissions), the school item
  carries it (cds_gpa, cds_year) so the page can show it next to that school. The answer says so.

Net price: the family-income bracket's net price when an income is given, else the average net price
(both are what students receiving federal aid paid after grants). When a school doesn't report the
student's bracket, its average net price is used and marked net_price_basis="average_fallback".
A negative net price is shown as $0.
At a public school in another state than the student's home state, the Scorecard figure is for
in-state students, so the price is estimated as net price + (out-of-state tuition - in-state tuition)
from IPEDS, and marked net_price_is_estimate. Schools with no net price are left out when a budget
is given.

Within each group, schools are ordered by CollegeCopilot Score, then graduation rate.
"""

import re

from database import execute_sql, table_exists
from planner import INCOME_BRACKETS

REACH, MATCH, SAFETY = "reach", "match", "safety"
CATEGORIES = (REACH, MATCH, SAFETY)

# Thresholds used by classify(). Change them here and the RULES text below together.
VERY_SELECTIVE = 0.15     # under this acceptance rate: reach for every applicant
SELECTIVE = 0.30          # under this: reach when scores are only inside the middle 50% (or unknown)
SAFETY_WITH_HIGH_SCORE = 0.50  # score above the 75th percentile and at least this rate: safety
SAFETY_RATE = 0.75        # at least this rate: safety (score in the upper half of the range, or no scores)

RULES = [
    "Open admission schools are safeties.",
    "Schools that report no acceptance rate are left out.",
    "Acceptance rate under 15%: reach for everyone.",
    "With your SAT/ACT and the school's middle-50% range: below the range is a reach; above it is a safety "
    "if at least 50% are admitted, else a match; inside it is a reach under 30% admitted, a safety in the "
    "upper half of the range with 75%+ admitted, otherwise a match.",
    "Without a score comparison (no score given, no range reported, or the school doesn't consider "
    "scores): under 30% admitted is a reach, 30-74% a match, 75%+ a safety.",
    "GPA isn't used to place schools: federal data doesn't report admitted students' GPAs. Where a college's "
    "own Common Data Set reports its average GPA, it's shown with that school.",
]

SIZES = {"small": (0, 5000), "medium": (5000, 15000), "large": (15000, 10**7)}
OWNERSHIP = {"public": (1,), "private": (2, 3), "private_nonprofit": (2,)}
OWNERSHIP_LABELS = {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}
TEST_OPTIONAL_POLICIES = ("Considered but not required", "Not considered")
STOP_WORDS = {"and", "the", "studies", "general", "major", "degree", "bachelor", "bachelors"}


class ListError(ValueError):
    """The request can't be answered as given (e.g. an unknown ZIP code); the message is for the user."""


# ---------- Inputs ----------

def income_column(family_income: int | None) -> tuple[str, str | None]:
    """(net price column, bracket label) for a family income; the average when no income is given."""
    if family_income is None:
        return "cost_avg_net_price", None
    for upper, column, label in INCOME_BRACKETS:
        if family_income <= upper:
            return column, label
    raise AssertionError("unreachable")


def major_words(major: str | None) -> list[str]:
    words = re.findall(r"[a-zA-Z]{3,}", major or "")
    return [w.lower() for w in words if w.lower() not in STOP_WORDS][:4]


def home_coordinates(zip_code: str) -> dict:
    rows = execute_sql("SELECT zip, city, state, latitude, longitude FROM zip_codes WHERE zip = %s", (zip_code,))
    if not rows or rows[0]["latitude"] is None:
        raise ListError(f"ZIP code {zip_code} wasn't found. Check it and try again.")
    return rows[0]


# ---------- SQL ----------

def _has_closed_table() -> bool:
    try:
        return table_exists("closed_schools")
    except Exception:  # noqa: BLE001 - no table, no filter
        return False


def _has_cds_table() -> bool:
    try:
        return table_exists("cds_admissions")
    except Exception:  # noqa: BLE001 - no table, no GPA
        return False


def build_query(profile: dict) -> tuple[str, list]:
    """One SELECT returning every candidate school with the columns classify() and reasons need."""
    price_column, _ = income_column(profile.get("family_income"))
    params: list = []
    select = [
        "s.id", "s.name", "s.city", "s.state", "s.ownership", "s.student_size", "s.admission_rate",
        "s.completion_rate", "s.earnings_median_10yr", "s.copilot_score",
        f"s.{price_column} AS net_price", "s.cost_avg_net_price AS avg_net_price",
        "a.sat_reading_25th", "a.sat_reading_75th", "a.sat_math_25th", "a.sat_math_75th",
        "a.act_composite_25th", "a.act_composite_75th", "a.test_score_policy",
        "c.tuition_fees_in_state", "c.tuition_fees_out_of_state",
        "p.open_admission",
    ]
    where = ["s.year = (SELECT max(year) FROM schools)"]
    cds = _has_cds_table()
    if cds:
        select += ["cds.gpa_average AS cds_gpa", "cds.cds_year"]

    words = major_words(profile.get("intended_major"))
    if words:
        match = " AND ".join(["pr.program_name ILIKE %s"] * len(words))
        select.append(
            "(SELECT min(pr.program_name) FROM programs pr WHERE pr.school_id = s.id "
            "AND pr.year = (SELECT max(year) FROM programs) AND pr.credential_level = 3 "
            f"AND {match}) AS program_name")
        params += [f"%{w}%" for w in words]

    home = profile.get("_home")
    if home:
        select.append("miles_between(s.latitude, s.longitude, %s, %s) AS distance_miles")
        params += [home["latitude"], home["longitude"]]

    ids = [int(i) for i in profile.get("_ids") or []]
    if ids:  # given schools (saved schools, a shared report): any degree level, no other filter
        where.append(f"s.id IN ({', '.join(['%s'] * len(ids))})")
        params += ids
    else:
        where.append("s.highest_degree >= 3")
        if _has_closed_table():  # schools FSA lists as closed are never suggested (they stay findable elsewhere)
            where.append("NOT EXISTS (SELECT 1 FROM closed_schools cl WHERE cl.school_id = s.id)")
    if profile.get("ownership") in OWNERSHIP:
        codes = OWNERSHIP[profile["ownership"]]
        where.append(f"s.ownership IN ({', '.join(['%s'] * len(codes))})")
        params += list(codes)
    if profile.get("size") in SIZES:
        lo, hi = SIZES[profile["size"]]
        where.append("s.student_size >= %s AND s.student_size < %s")
        params += [lo, hi]
    if profile.get("test_optional"):
        where.append(f"a.test_score_policy IN ({', '.join(['%s'] * len(TEST_OPTIONAL_POLICIES))})")
        params += list(TEST_OPTIONAL_POLICIES)
    if profile.get("states"):
        states = profile["states"]
        where.append(f"s.state IN ({', '.join(['%s'] * len(states))})")
        params += list(states)
    if home and profile.get("max_distance_miles"):
        where.append("s.latitude IS NOT NULL AND miles_between(s.latitude, s.longitude, %s, %s) <= %s")
        params += [home["latitude"], home["longitude"], profile["max_distance_miles"]]

    sql = (
        f"SELECT {', '.join(select)} FROM schools s "
        "LEFT JOIN ipeds_admissions a ON a.school_id = s.id "
        "LEFT JOIN ipeds_costs c ON c.school_id = s.id "
        "LEFT JOIN ipeds_profile p ON p.school_id = s.id "
        + ("LEFT JOIN cds_admissions cds ON cds.school_id = s.id " if cds else "")
        + f"WHERE {' AND '.join(where)}"
    )
    return sql, params


# ---------- Classification ----------

def _num(value) -> float | None:
    return float(value) if value is not None else None


def _int(value) -> int | None:
    return round(float(value)) if value is not None else None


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


def score_position(profile: dict, row: dict) -> dict | None:
    """Where the student's score sits in the school's middle-50% range, or None when they can't be compared."""
    if row.get("test_score_policy") == "Not considered":
        return None
    sat, act = score_ranges(row)
    for test, score, rng in (("SAT", profile.get("sat"), sat), ("ACT", profile.get("act"), act)):
        if score is None or rng is None:
            continue
        lo, hi = rng
        if score < lo:
            where = "below"
        elif score > hi:
            where = "above"
        else:
            where = "upper" if score >= (lo + hi) / 2 else "lower"
        return {"test": test, "score": score, "range": rng, "where": where}
    return None


def classify(profile: dict, row: dict) -> tuple[str | None, str, dict | None]:
    """(category or None to leave out, basis, score position). See the module docstring for the rules."""
    if row.get("open_admission"):
        return SAFETY, "open admission", None
    rate = _num(row.get("admission_rate"))
    if rate is None or rate <= 0:  # 0 is a reporting error in the Scorecard
        return None, "no acceptance rate", None
    position = score_position(profile, row)
    if rate < VERY_SELECTIVE:
        return REACH, "acceptance rate", position
    if position:
        where = position["where"]
        if where == "below":
            return REACH, "scores and acceptance rate", position
        if where == "above":
            return (SAFETY if rate >= SAFETY_WITH_HIGH_SCORE else MATCH), "scores and acceptance rate", position
        if rate < SELECTIVE:
            return REACH, "scores and acceptance rate", position
        if where == "upper" and rate >= SAFETY_RATE:
            return SAFETY, "scores and acceptance rate", position
        return MATCH, "scores and acceptance rate", position
    if rate < SELECTIVE:
        return REACH, "acceptance rate only", None
    return (SAFETY if rate >= SAFETY_RATE else MATCH), "acceptance rate only", None


# ---------- Price ----------

def price_for(profile: dict, row: dict) -> tuple[float | None, bool, str]:
    """(yearly net price for this student, is_estimate, basis). See the module docstring.

    basis is "income" (the family-income bracket), "average" (no income given) or "average_fallback"
    (an income was given but the school doesn't report that bracket, so its average is used).
    """
    price, basis = _num(row.get("net_price")), "income" if profile.get("family_income") is not None else "average"
    if price is None and basis == "income":
        price, basis = _num(row.get("avg_net_price")), "average_fallback"
    if price is None:
        return None, False, basis
    price = max(price, 0.0)
    home_state = profile.get("home_state")
    out_of_state = row.get("ownership") == 1 and home_state and row.get("state") and home_state != row["state"]
    oos, ins = _num(row.get("tuition_fees_out_of_state")), _num(row.get("tuition_fees_in_state"))
    if out_of_state and oos is not None and ins is not None:
        return price + max(oos - ins, 0.0), True, basis
    return price, False, basis


# ---------- Reasons ----------

def _money(value: float) -> str:
    return f"${round(value):,}"


def _pct(rate: float) -> str:
    """One decimal, like every rate on the page ("4.5%"), so a card never shows 4.5% beside "5%"."""
    return f"{rate * 100:.1f}%"


def _schools(n: int) -> str:
    return f"{n:,} school{'' if n == 1 else 's'}"


def reasons_for(profile: dict, row: dict, category: str, basis: str, position: dict | None,
                price: float | None, estimate: bool, bracket: str | None, price_basis: str) -> list[str]:
    reasons = []
    rate = _num(row.get("admission_rate"))
    if basis == "open admission":
        reasons.append("Open admission: admits every qualified applicant.")
    elif rate is not None and rate < VERY_SELECTIVE:
        reasons.append(f"Admits {_pct(rate)} of applicants, so it's a reach for everyone.")
    elif position:
        lo, hi = position["range"]
        where = {"below": "below", "above": "above", "lower": "inside", "upper": "inside"}[position["where"]]
        reasons.append(f"Your {position['test']} {position['score']} is {where} the middle 50% of admitted "
                       f"students ({lo}-{hi}); {_pct(rate)} of applicants are admitted.")
    else:
        why = ("the school doesn't consider test scores" if row.get("test_score_policy") == "Not considered"
               else "add an SAT or ACT score to compare" if not (profile.get("sat") or profile.get("act"))
               else "the school reports no score range for your test")
        reasons.append(f"Admits {_pct(rate)} of applicants (based on acceptance rate only: {why}).")
    if price is not None:
        basis_text = {"income": f"for your income ({bracket})", "average": "on average",
                      "average_fallback": "on average (the school doesn't report your income bracket)"}[price_basis]
        text = f"Net price {basis_text}: {_money(price)} a year"
        if estimate:
            text += " (estimate with out-of-state tuition)"
        if profile.get("budget") is not None:
            text += ", within your budget" if price <= profile["budget"] else ", over your budget"
        reasons.append(text + ".")
    if row.get("program_name"):
        reasons.append(f"Offers a bachelor's in {row['program_name'].rstrip('.')}.")
    if row.get("distance_miles") is not None:
        miles = float(row["distance_miles"])
        reasons.append("Less than 1 mile from home." if miles < 1 else f"{miles:,.0f} miles from home.")
    if row.get("test_score_policy") == "Considered but not required" and profile.get("test_optional"):
        reasons.append("Test optional.")
    return reasons


def school_item(profile: dict, row: dict, category: str, basis: str, position: dict | None,
                price: float | None, estimate: bool, bracket: str | None, price_basis: str) -> dict:
    sat, act = score_ranges(row)
    return {
        "id": row["id"], "name": row["name"], "city": row["city"], "state": row["state"],
        "ownership": OWNERSHIP_LABELS.get(row.get("ownership")),
        "category": category, "basis": basis,
        "reasons": reasons_for(profile, row, category, basis, position, price, estimate, bracket, price_basis),
        "admission_rate": _num(row.get("admission_rate")),
        "open_admission": bool(row.get("open_admission")),
        "sat_range": list(sat) if sat else None, "act_range": list(act) if act else None,
        "test_policy": row.get("test_score_policy"),
        "net_price": round(price) if price is not None else None,
        "net_price_is_estimate": estimate,
        "net_price_basis": price_basis if price is not None else None,
        "distance_miles": round(float(row["distance_miles"]), 1) if row.get("distance_miles") is not None else None,
        "student_size": _int(row.get("student_size")),
        "completion_rate": _num(row.get("completion_rate")),
        "earnings_median_10yr": _int(row.get("earnings_median_10yr")),
        "program": row["program_name"].rstrip(".") if row.get("program_name") else None,
        "copilot_score": _num(row.get("copilot_score")),
        # The college's own Common Data Set average GPA of enrolled first-years (None when not reported).
        "cds_gpa": _num(row.get("cds_gpa")),
        "cds_year": row.get("cds_year") if row.get("cds_gpa") is not None else None,
    }


# ---------- The list ----------

def _sort_key(item: dict):
    return (-(item["copilot_score"] or -1), -(item["completion_rate"] or -1), item["name"])


def build_school_list(profile: dict, per_category: int) -> dict:
    """{reach, match, safety: [school...], available: {category: count}, notes, rules}."""
    profile = dict(profile)
    if profile.get("home_zip"):
        home = home_coordinates(profile["home_zip"])
        profile["_home"] = home
        profile["home_state"] = profile.get("home_state") or home["state"]
    elif profile.get("max_distance_miles"):
        raise ListError("Add your ZIP code to search by distance.")
    _, bracket = income_column(profile.get("family_income"))
    sql, params = build_query(profile)
    rows = execute_sql(sql, tuple(params))

    words = major_words(profile.get("intended_major"))
    groups: dict[str, list[dict]] = {c: [] for c in CATEGORIES}
    left_out = {"no_admission_rate": 0, "no_price": 0, "over_budget": 0, "no_program": 0}
    for row in rows:
        if words and not row.get("program_name"):
            left_out["no_program"] += 1
            continue
        category, basis, position = classify(profile, row)
        if category is None:
            left_out["no_admission_rate"] += 1
            continue
        price, estimate, price_basis = price_for(profile, row)
        if profile.get("budget") is not None:
            if price is None:
                left_out["no_price"] += 1
                continue
            if price > profile["budget"]:
                left_out["over_budget"] += 1
                continue
        groups[category].append(
            school_item(profile, row, category, basis, position, price, estimate, bracket, price_basis))

    for items in groups.values():
        items.sort(key=_sort_key)
    available = {c: len(groups[c]) for c in CATEGORIES}
    result = {c: groups[c][:per_category] for c in CATEGORIES}
    notes = list_notes(profile, available, left_out, per_category)
    return {**result, "available": available, "per_category": per_category, "notes": notes, "rules": RULES,
            "home_state_used": profile.get("home_state")}


def schools_for_ids(ids: list[int], profile: dict) -> list[dict]:
    """The same school items as a built list, for given schools (saved schools, a shared report).

    Placement uses the same rules as build_school_list; a school that can't be placed (no acceptance rate)
    gets category None. Only the student profile fields are used (scores, income, home state); the list
    filters (distance, type, size, budget, major) are not applied to schools someone chose themselves.
    """
    return schools_for_many([("one", ids, profile)])["one"]


PLACEMENT_FIELDS = ("sat", "act", "family_income", "budget", "home_state")


def schools_for_many(requests: list[tuple]) -> dict:
    """schools_for_ids for many (key, ids, profile) at once: {key: [school item, ...]}.

    One query per family-income bracket (the only profile field that changes the SQL) instead of one per list,
    so the Professional workspace dashboard can place hundreds of students' lists quickly.
    """
    found: dict = {}
    groups: dict[str, list] = {}
    for key, ids, profile in requests:
        ids = [int(i) for i in dict.fromkeys(ids)]
        profile = {k: profile.get(k) for k in PLACEMENT_FIELDS if profile.get(k) is not None}
        found[key] = []
        if ids:
            groups.setdefault(income_column(profile.get("family_income"))[0], []).append((key, ids, profile))
    for members in groups.values():
        all_ids = sorted({i for _, ids, _ in members for i in ids})
        sql, params = build_query({"family_income": members[0][2].get("family_income"), "_ids": all_ids})
        rows = {row["id"]: row for row in execute_sql(sql, tuple(params))}
        for key, ids, profile in members:
            _, bracket = income_column(profile.get("family_income"))
            for school_id in ids:
                row = rows.get(school_id)
                if row is None:
                    continue
                category, basis, position = classify(profile, row)
                price, estimate, price_basis = price_for(profile, row)
                found[key].append(school_item(profile, row, category, basis, position, price, estimate, bracket,
                                              price_basis))
    return found


def list_notes(profile: dict, available: dict, left_out: dict, per_category: int) -> list[str]:
    notes = []
    if profile.get("gpa") is not None:
        notes.append("Your GPA isn't used to place schools: federal data doesn't report admitted students' "
                     "GPAs. Where a college's own Common Data Set reports its average GPA, it's shown with "
                     "that school; for the others, compare with the school's own admissions page.")
    if not (profile.get("sat") or profile.get("act")):
        notes.append("Without an SAT or ACT score, schools are placed by acceptance rate only. Add a score "
                     "for a more personal list.")
    for category in CATEGORIES:
        if available[category] < per_category:
            n = available[category]
            notes.append(f"Only {n} {category} school{'' if n == 1 else 's'} match{'es' if n == 1 else ''} "
                         "your filters. Widening the distance, budget or school type can add more.")
    if left_out["no_admission_rate"]:
        n = left_out["no_admission_rate"]
        notes.append(f"Left out {_schools(n)} that report{'s' if n == 1 else ''} no acceptance rate.")
    if left_out["no_price"]:
        n = left_out["no_price"]
        notes.append(f"Left out {_schools(n)} that report{'s' if n == 1 else ''} no net price, "
                     "since you gave a budget.")
    if profile.get("home_state"):
        notes.append("Net prices at public schools outside your home state are estimates: the federal figure "
                     "is for in-state students, so out-of-state tuition minus in-state tuition is added.")
    return notes
