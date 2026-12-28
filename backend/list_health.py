"""
List health check: plain rules (no AI) that look at a set of schools as a whole and flag problems a family
should know about before applying. Used on the lists page (POST /me/school-list), for saved schools
(GET /me/list-health) and in shared family reports.

Flags (each says why, with the source and year of the data behind it):
  - none_affordable: a budget was given and no school's net price for the family is at or under it.
  - over_budget: some (not all) schools are over the budget.
  - all_reach / no_safety / no_match: the balance of reach, match and safety schools (from one placed school up:
    a single reach is never "no problems").
  - short_list: fewer than SHORT_LIST schools (counselors suggest 8-12), so the check can't say the list is complete.
  - deadlines_bunched: three or more upcoming deadlines (at different schools) fall within the same 7 days.
  - federal oversight (from federal_oversight.py): Heightened Cash Monitoring, a failing or "zone" financial
    responsibility score, or a school listed as closed. Those tables may be missing (they are loaded by the
    federal loaders); the check is then skipped and listed under "skipped".

Levels: "warning" (worth acting on), "caution" (worth a look) and "info".
"""

from datetime import date

from clock import eastern_today

import federal_oversight
from database import execute_sql, get_data_sources, get_latest_year, table_exists

BUNCH_DAYS = 7          # deadlines this close together count as one busy week
BUNCH_MIN_SCHOOLS = 3   # at least this many schools' deadlines in that week
SHORT_LIST = 6          # fewer schools than this: a "list is short" caution

SCORECARD = {"source": "U.S. Department of Education, College Scorecard",
             "url": "https://collegescorecard.ed.gov/data/"}
IPEDS_ADMISSIONS = {"source": "U.S. Department of Education, IPEDS admissions",
                    "url": "https://nces.ed.gov/ipeds/"}
DEADLINES = {"source": "Colleges' own admissions pages (checked by CollegeCopilot)", "url": None}
LIST_RULES = {"source": "CollegeCopilot list rules (common counselor guidance)", "url": None}


def _years() -> dict[str, str]:
    try:
        return {s["table_name"]: s["data_year"] for s in get_data_sources() if s.get("data_year")}
    except Exception:  # noqa: BLE001
        return {}


def _money(value) -> str:
    return f"${round(float(value)):,}"


def _names(schools: list[dict]) -> list[dict]:
    return [{"id": s["id"], "name": s["name"]} for s in schools]


def _list_names(schools: list[dict], limit: int = 4) -> str:
    names = [s["name"] for s in schools]
    if len(names) > limit:
        names = names[:limit] + [f"{len(schools) - limit} more"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def flag(code: str, level: str, title: str, detail: str, schools: list[dict], source: dict, year) -> dict:
    return {"code": code, "level": level, "title": title, "detail": detail, "schools": _names(schools),
            "source": source["source"], "url": source.get("url"), "year": year}


def scorecard_year() -> str | None:
    try:
        return get_latest_year()
    except Exception:  # noqa: BLE001
        return None


# ---------- Cost ----------

def cost_flags(schools: list[dict], profile: dict, year: str | None = None) -> list[dict]:
    budget = profile.get("budget")
    if budget is None or not schools:
        return []
    priced = [s for s in schools if s.get("net_price") is not None]
    over = [s for s in priced if s["net_price"] > budget]
    year = year or scorecard_year()
    income = "for your family's income" if profile.get("family_income") is not None else "on average"
    if priced and len(over) == len(priced):
        cheapest = min(priced, key=lambda s: s["net_price"])
        return [flag("none_affordable", "warning", "No school on this list fits your budget",
                     f"Your budget is {_money(budget)} a year. The lowest net price {income} here is "
                     f"{_money(cheapest['net_price'])} at {cheapest['name']}. Net price is what families paid after "
                     "grants. Add schools with a lower net price, or check each school's own net price calculator.",
                     over, SCORECARD, year)]
    if over:
        # A school that doesn't report the family's income range is priced by its average, so don't call that
        # number "for your family's income".
        fallback = [s for s in over if s.get("net_price_basis") == "average_fallback"]
        if income != "on average" and fallback:
            income = ("on average" if len(fallback) == len(over)
                      else "for your family's income (the average where a school doesn't report your income range)")
        return [flag("over_budget", "caution",
                     f"{len(over)} of {len(priced)} schools cost more than your budget",
                     f"Net price {income} is over {_money(budget)} a year at {_list_names(over)}. Merit aid isn't "
                     "included, so check each school's net price calculator.", over, SCORECARD, year)]
    return []


# ---------- Balance ----------

def balance_flags(schools: list[dict], years: dict | None = None, sc_year: str | None = None) -> list[dict]:
    placed = [s for s in schools if s.get("category")]
    if not placed:
        return []
    by = {c: [s for s in placed if s["category"] == c] for c in ("reach", "match", "safety")}
    year = (_years() if years is None else years).get("ipeds_admissions") or sc_year or scorecard_year()
    rules = "Placed with the same rules as our list builder: acceptance rates and, when you gave one, your test score."
    if len(by["reach"]) == len(placed):
        return [flag("all_reach", "warning", "Every school on this list is a reach",
                     "A reach is a school that admits few applicants or where your scores are below most admitted "
                     f"students. Add a few match and safety schools so you have good options. {rules}",
                     by["reach"], IPEDS_ADMISSIONS, year)]
    found = []
    if not by["safety"]:
        found.append(flag("no_safety", "warning", "No safety school",
                          "A safety school is very likely to admit you. Every list needs at least one you'd be happy "
                          f"to attend. {rules}", [], IPEDS_ADMISSIONS, year))
    if not by["match"]:
        found.append(flag("no_match", "caution", "No match school",
                          f"Match schools admit students with scores like yours. {rules}", [], IPEDS_ADMISSIONS, year))
    return found


def short_list_flags(schools: list[dict]) -> list[dict]:
    """A list under SHORT_LIST schools gets a caution, so a short list never looks finished."""
    if not schools or len(schools) >= SHORT_LIST:
        return []
    count = len(schools)
    return [flag("short_list", "caution", f"The list is short ({count} school{'' if count == 1 else 's'})",
                 "Most counselors suggest 8 to 12 schools: a few reaches, several matches and at least two safeties "
                 "you'd be happy to attend. Add more schools to get a full check.", [], LIST_RULES, None)]


# ---------- Deadlines ----------

def upcoming_deadlines(ids: list[int], today: date) -> list[dict]:
    try:
        if not ids or not table_exists("school_deadlines"):
            return []
        return execute_sql(
            "SELECT unitid, deadline_type, deadline_date, cycle FROM school_deadlines "
            "WHERE unitid = ANY(%s) AND deadline_date >= %s ORDER BY deadline_date", (ids, today))
    except Exception:  # noqa: BLE001 - no deadlines table: the check is skipped
        return []


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def deadline_flags(schools: list[dict], today: date, rows: list[dict] | None = None,
                   years: dict | None = None) -> list[dict]:
    """rows: deadline rows already fetched for these (or more) schools, e.g. by shared_context()."""
    names = {s["id"]: s for s in schools}
    if rows is None:
        rows = upcoming_deadlines(list(names), today)
    rows = [r for r in rows
            if r.get("deadline_date") and r["unitid"] in names and _as_date(r["deadline_date"]) >= today]
    best = None
    for start in rows:
        first = _as_date(start["deadline_date"])
        window = [r for r in rows if 0 <= (_as_date(r["deadline_date"]) - first).days < BUNCH_DAYS]
        schools_in = {r["unitid"] for r in window}
        if len(schools_in) >= BUNCH_MIN_SCHOOLS and (best is None or len(schools_in) > len(best[1])):
            best = (first, schools_in, window)
    if not best:
        return []
    first, ids, window = best
    last = max(_as_date(r["deadline_date"]) for r in window)
    # "between Jan 1 and Jan 4", or "on Jan 1" when every deadline is the same day
    span = (f"between {first:%b} {first.day} and {last:%b} {last.day}" if last != first
            else f"on {first:%b} {first.day}")
    listed = [names[i] for i in names if i in ids]
    years = _years() if years is None else years
    year = years.get("school_deadlines") or (window[0].get("cycle") if window else None)
    return [flag("deadlines_bunched", "caution", f"{len(ids)} deadlines fall in the same week",
                 f"{_list_names(listed)} have deadlines {span}. Start those applications early so they "
                 "don't all land at once. Confirm dates on each school's admissions site.",
                 listed, DEADLINES, year)]


# ---------- Federal oversight ----------

def oversight_flags(schools: list[dict], badges: dict[int, list[dict]] | None = None) -> list[dict]:
    badges = federal_oversight.oversight([s["id"] for s in schools]) if badges is None else badges
    found = []
    for school in schools:
        for badge in badges.get(school["id"], []):
            level = "warning" if badge["level"] == "warning" else "info"
            found.append({"code": badge["code"], "level": level, "title": f"{school['name']}: {badge['label']}",
                          "detail": badge["text"], "schools": _names([school]), "source": badge["source"],
                          "url": badge["url"], "year": badge["year"]})
    return found


# ---------- All checks ----------

LEVEL_ORDER = {"warning": 0, "caution": 1, "info": 2}


def shared_context(ids: list[int], today: date | None = None) -> dict:
    """Everything check() looks up besides the schools themselves, fetched once for many lists.

    The Professional workspace checks up to hundreds of students' lists at once: with this, that is a handful
    of queries instead of several per student. Pass the result to check(..., context=...) for each list.
    """
    today = today or eastern_today()
    try:
        deadlines_ok = table_exists("school_deadlines")
    except Exception:  # noqa: BLE001
        deadlines_ok = False
    return {"available": federal_oversight.available(), "deadlines_ok": deadlines_ok,
            "deadline_rows": upcoming_deadlines(list(dict.fromkeys(ids)), today) if deadlines_ok else [],
            "years": _years(), "scorecard_year": scorecard_year(), "today": today}


def check(schools: list[dict], profile: dict | None = None, today: date | None = None,
          badges: dict[int, list[dict]] | None = None, context: dict | None = None) -> dict:
    """{flags, checked, skipped, summary} for a set of schools.

    schools: dicts with id, name, and optionally category (reach / match / safety / None) and net_price (the
    family's yearly net price). profile: budget and family_income are used when given. context: from
    shared_context() (covering at least these schools), to skip the per-call lookups.
    """
    profile = profile or {}
    ctx = context or {}
    today = today or ctx.get("today") or eastern_today()
    schools = [s for s in schools if s.get("id") is not None]
    have = ctx["available"] if "available" in ctx else federal_oversight.available()
    checked = ["balance of reach, match and safety"]
    skipped = []
    if profile.get("budget") is not None:
        checked.append("cost against your budget")
    else:
        skipped.append("Cost against your budget: add a budget to check it.")
    if "deadlines_ok" in ctx:
        deadlines_ok = ctx["deadlines_ok"]
    else:
        try:
            deadlines_ok = table_exists("school_deadlines")
        except Exception:  # noqa: BLE001
            deadlines_ok = False
    (checked if deadlines_ok else skipped).append(
        "deadlines in the same week" if deadlines_ok else "Deadlines: no deadline data is loaded here.")
    for table, label in ((federal_oversight.HCM, "federal cash monitoring"),
                         (federal_oversight.FRS, "federal financial responsibility scores"),
                         (federal_oversight.CLOSED, "federal closed-school list")):
        if have[table]:
            checked.append(label)
        else:
            skipped.append(f"{label[0].upper()}{label[1:]}: this list isn't loaded yet.")
    years, sc_year = ctx.get("years"), ctx.get("scorecard_year")
    flags = (cost_flags(schools, profile, sc_year) + balance_flags(schools, years, sc_year) + short_list_flags(schools)
             + deadline_flags(schools, today, ctx.get("deadline_rows") if "deadline_rows" in ctx else None, years)
             + oversight_flags(schools, badges))
    flags.sort(key=lambda f: LEVEL_ORDER.get(f["level"], 3))
    warnings = sum(1 for f in flags if f["level"] == "warning")
    if not schools:
        summary = "No schools to check yet."
    elif not flags:
        summary = f"No problems found in {len(schools)} school{'' if len(schools) == 1 else 's'}."
    else:
        summary = (f"{len(flags)} thing{'' if len(flags) == 1 else 's'} to look at"
                   + (f", {warnings} important" if warnings else "") + ".")
    return {"flags": flags, "checked": checked, "skipped": skipped, "summary": summary,
            "school_count": len(schools), "checked_on": today.isoformat()}
