"""
Federal financial-oversight facts for a school: Heightened Cash Monitoring, financial responsibility
(composite) scores and closures, all published by Federal Student Aid (U.S. Department of Education).

The three tables (heightened_cash_monitoring, financial_responsibility_scores, closed_schools) are loaded by
the federal data loaders (see docs/data/FEDERAL_ADDITIONS.md). Every function here works without them: a
missing table is skipped, so pages and list checks simply show no badge, and available() says which checks
ran. No AI is involved; every sentence is built from the row's own values, with the source, its date or year
and a link to the official page.

Wording is factual and calm on purpose: these are oversight statuses, not closures, not a loss of aid and not
a quality rating.
"""

import logging
from datetime import date, datetime

from database import execute_sql, get_data_sources, table_exists

logger = logging.getLogger(__name__)

HCM, FRS, CLOSED = "heightened_cash_monitoring", "financial_responsibility_scores", "closed_schools"
TABLES = (HCM, FRS, CLOSED)

SOURCES = {
    HCM: {"source": "Federal Student Aid, Heightened Cash Monitoring list",
          "url": "https://studentaid.gov/data-center/school/hcm"},
    FRS: {"source": "Federal Student Aid, Financial Responsibility Composite Scores",
          "url": "https://studentaid.gov/data-center/school/composite-scores"},
    CLOSED: {"source": "Federal Student Aid, Weekly Closed School Search File",
             "url": "https://fsapartners.ed.gov/additional-resources/reports/weekly-closed-school-search-file"},
}

HCM_LEVELS = {
    "HCM1": "the first level",
    "HCM2": "the stricter second level",
    "Reimbursement": "the reimbursement level (the strictest)",
}


def _date_text(value) -> str | None:
    """'Sep 1, 2026' for a date, datetime or ISO string; None when missing or unreadable."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(value, datetime):
        value = value.date()
    return f"{value:%b} {value.day}, {value.year}"


def _safe_exists(table: str) -> bool:
    try:
        return table_exists(table)
    except Exception as e:  # noqa: BLE001 - an unreachable database just means no oversight facts
        logger.warning("Could not check for %s: %s", table, type(e).__name__)
        return False


def available() -> dict[str, bool]:
    """Which federal oversight tables are loaded in this database."""
    return {table: _safe_exists(table) for table in TABLES}


def _years() -> dict[str, str]:
    try:
        return {s["table_name"]: s["data_year"] for s in get_data_sources() if s.get("data_year")}
    except Exception:  # noqa: BLE001
        return {}


def _rows(sql: str, ids: list[int]) -> list[dict]:
    try:
        return execute_sql(sql, (ids,))
    except Exception as e:  # noqa: BLE001 - an older table layout hides that check instead of breaking a page
        logger.warning("Federal oversight query failed: %s", type(e).__name__)
        return []


def _badge(table: str, code: str, level: str, label: str, text: str, year: str | None) -> dict:
    return {"code": code, "level": level, "label": label, "text": text, "year": year, **SOURCES[table]}


def hcm_badge(row: dict) -> dict:
    level = row.get("monitoring_level") or "HCM"
    as_of = _date_text(row.get("as_of_date"))
    where = HCM_LEVELS.get(level, "a monitoring level")
    text = (f"Federal Student Aid lists this school under Heightened Cash Monitoring ({level}, {where})"
            + (f" as of {as_of}" if as_of else "") + ".")
    if row.get("reason"):
        text += f" Reason given: {str(row['reason']).rstrip('.')}."
    if row.get("shared_with_main_campus"):
        text += " The listing covers the whole institution, including this campus."
    text += (" This means extra federal checks on how the school handles student aid money. "
             "It is not a closure and students keep their aid.")
    return _badge(HCM, "hcm", "warning", f"Federal cash monitoring ({level})", text,
                  f"as of {as_of}" if as_of else None)


def frs_badge(row: dict, year: str | None) -> dict | None:
    """A badge for a failing or 'zone' composite score; None when the school passes or has no current score."""
    score = row.get("composite_score")
    if score is None:
        return None
    score = float(score)
    year_text = year or "latest year"
    fiscal = _date_text(row.get("fiscal_year_end"))
    basis = f" (fiscal year ending {fiscal})" if fiscal else ""
    if score < 1.0:
        text = (f"Federal financial responsibility score {score:.1f} on a scale from -1.0 to 3.0 for {year_text}{basis}. "  # noqa: E501
                "Federal Student Aid counts scores under 1.0 as not financially responsible, so the school must meet "
                "extra conditions, such as a letter of credit, to keep offering federal aid.")
        return _badge(FRS, "frs_fail", "warning", "Low federal financial score", text, year)
    if score < 1.5:
        text = (f"Federal financial responsibility score {score:.1f} on a scale from -1.0 to 3.0 for {year_text}{basis}. "  # noqa: E501
                "Scores from 1.0 to 1.4 are in the federal \"zone\", where the school gets extra monitoring. "
                "1.5 or higher counts as financially responsible.")
        return _badge(FRS, "frs_zone", "info", "Federal financial score in the zone", text, year)
    return None


def closed_badge(row: dict, year: str | None) -> dict:
    when = _date_text(row.get("closed_date"))
    if row.get("is_main_campus") is False:
        text = "Federal Student Aid lists this campus location as closed" + (f" on {when}" if when else "") + "."
    else:
        text = "Federal Student Aid lists this school as closed" + (f" on {when}" if when else "") + "."
    text += " Our other numbers for it are from before the closure."
    return _badge(CLOSED, "closed", "warning", "Listed as closed", text, year or (f"closed {when}" if when else None))


def oversight(ids: list[int]) -> dict[int, list[dict]]:
    """{school id: [badge, ...]} for the given schools; schools with nothing to report are left out.

    Each badge: code (hcm, frs_fail, frs_zone, closed), level (warning or info), label (short, for a badge),
    text (one or two plain sentences), source, url (official page) and year (as-of date or data year).
    """
    ids = [int(i) for i in dict.fromkeys(ids)]
    found: dict[int, list[dict]] = {}
    if not ids:
        return found
    have = available()
    years = _years() if any(have.values()) else {}
    if have[CLOSED]:
        rows = _rows(f"SELECT school_id, closed_date, is_main_campus FROM {CLOSED} "
                     "WHERE school_id = ANY(%s) ORDER BY closed_date DESC", ids)
        seen: set[int] = set()
        for row in rows:
            if row["school_id"] in seen:
                continue  # the most recent closure only
            seen.add(row["school_id"])
            found.setdefault(row["school_id"], []).append(closed_badge(row, years.get(CLOSED)))
    if have[HCM]:
        for row in _rows(f"SELECT school_id, monitoring_level, reason, as_of_date, shared_with_main_campus FROM {HCM} "
                         "WHERE school_id = ANY(%s)", ids):
            found.setdefault(row["school_id"], []).append(hcm_badge(row))
    if have[FRS]:
        for row in _rows(f"SELECT school_id, composite_score, fiscal_year_end FROM {FRS} WHERE school_id = ANY(%s)",
                         ids):
            badge = frs_badge(row, years.get(FRS))
            if badge:
                found.setdefault(row["school_id"], []).append(badge)
    return found


def closed_schools(ids: list[int] | None = None) -> dict[int, dict]:
    """{school id: {closed_date, is_main_campus}} for schools Federal Student Aid lists as closed (most recent
    closure), all of them when ids is None. Empty when the closed_schools table is not loaded."""
    if not _safe_exists(CLOSED):
        return {}
    where, params = ("school_id = ANY(%s)", (list(ids),)) if ids is not None else ("school_id IS NOT NULL", None)
    try:
        rows = execute_sql(f"SELECT school_id, closed_date, is_main_campus FROM {CLOSED} WHERE {where} "
                           "ORDER BY closed_date DESC NULLS LAST", params)
    except Exception as e:  # noqa: BLE001 - an older layout means no closed flags, not a broken page
        logger.warning("Closed-school query failed: %s", type(e).__name__)
        return {}
    found: dict[int, dict] = {}
    for row in rows:
        found.setdefault(row["school_id"], {"closed_date": row["closed_date"], "is_main_campus": row["is_main_campus"]})
    return found


def closed_ids() -> set[int]:
    """Every school id Federal Student Aid lists as closed (left out of lists, rankings and similar schools)."""
    return set(closed_schools())


def closed_banner(row: dict, name: str | None = None) -> dict:
    """The banner for a closed school's profile: plain words, the date, the source and its link."""
    when = _date_text(row.get("closed_date"))
    who = name or "This school"
    what = "this campus location" if row.get("is_main_campus") is False else who
    text = (f"Federal Student Aid lists {what} as closed" + (f" on {when}" if when else "") + ". "
            "It is left out of school lists, rankings and similar-school results. The numbers below are from "
            "before the closure. Former students may qualify for a closed school loan discharge.")
    return {"closed_date": row.get("closed_date"), "date_text": when, "text": text,
            "discharge_url": "https://studentaid.gov/manage-loans/forgiveness-cancellation/closed-school",
            **SOURCES[CLOSED]}


def checked_sources() -> list[dict]:
    """The oversight lists that exist here, with their data years, for 'what we checked' notes."""
    have, years = available(), _years()
    return [{**SOURCES[t], "table": t, "year": years.get(t)} for t in TABLES if have[t]]
