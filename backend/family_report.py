"""
Shareable family report: one click on a built list or My Schools makes a clean, printable page with each
school's key numbers, the cost at the family's income, earnings, deadlines, the list health check and the
source and year of every number.

Sharing and privacy:
  - The link is /report/<token>, a random 32-character token (192 bits). Only its SHA-256 hash is stored, so a
    database leak doesn't reveal working links. No personal data is in the URL.
  - Links expire after REPORT_DAYS (30) and the owner can turn a link off at any time (the row is deleted).
    Expired rows are deleted by the daily cleanup; deleting the account deletes every report.
  - What a report stores: the school ids, their reach/match/safety groups and the family's income, budget and
    home state used for prices (encrypted with field_crypto when PROFILE_ENCRYPTION_KEY is set). No names,
    emails, phone numbers or free text, so a report never carries a student's contact details.
  - The page shows the income bracket ("$48,001-$75,000"), never the exact income, and is never cached or
    indexed (no-store, noindex, no referrer).
  - Numbers are computed when the page is opened, so they always match the current data and its year.
"""

import hashlib
import html
import json
import logging
import secrets
from datetime import UTC, date, datetime, timedelta

import psycopg2
from psycopg2.extras import RealDictCursor

import federal_oversight
from clock import eastern_today
import field_crypto
import list_health
import school_list
from database import execute_sql, get_data_sources, get_db_connection, get_latest_year, table_exists
from presentation import _deadline_type, mark_deadlines

logger = logging.getLogger(__name__)

REPORT_DAYS = 30
MAX_SCHOOLS = 30
MAX_ACTIVE_REPORTS = 20
PAYLOAD_FIELD = "shared_reports.payload"
TOKEN_PATTERN = r"^[A-Za-z0-9_-]{32,64}$"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS shared_reports (
    id SERIAL PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    source TEXT NOT NULL DEFAULT 'list',
    school_count INTEGER NOT NULL DEFAULT 0,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS shared_reports_user_idx ON shared_reports (user_id);
CREATE INDEX IF NOT EXISTS shared_reports_expires_idx ON shared_reports (expires_at);
"""

RETENTION_SQL = "DELETE FROM shared_reports WHERE expires_at < NOW()"
CATEGORIES = ("reach", "match", "safety")


def ensure_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _run(sql: str, params: tuple = ()) -> list[dict]:
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, params)
            return [dict(r) for r in cursor.fetchall()] if cursor.description else []
    finally:
        conn.close()


def clean_payload(payload: dict) -> dict:
    """Only the fields a report needs, checked and typed. Raises ValueError for an empty list."""
    ids = []
    for value in payload.get("school_ids") or []:
        school_id = int(value)
        if school_id not in ids:
            ids.append(school_id)
    ids = ids[:MAX_SCHOOLS]
    if not ids:
        raise ValueError("Add at least one school first.")
    raw_categories = payload.get("categories") or {}
    categories = {str(int(k)): v for k, v in raw_categories.items() if v in CATEGORIES and int(k) in ids}

    def number(key, high):
        value = payload.get(key)
        return int(value) if value is not None and 0 <= int(value) <= high else None

    home_state = (payload.get("home_state") or "").strip().upper()
    return {
        "school_ids": ids, "categories": categories,
        "family_income": number("family_income", 10_000_000), "budget": number("budget", 1_000_000),
        "home_state": home_state if len(home_state) == 2 and home_state.isalpha() else None,
        "sat": number("sat", 1600), "act": number("act", 36),
        "source": payload["source"] if payload.get("source") in ("saved", "student") else "list",
    }


def _seal(payload: dict, user_id: str) -> str:
    if field_crypto.enabled():
        return field_crypto.encrypt_json(payload, user_id, PAYLOAD_FIELD)
    return json.dumps(payload, separators=(",", ":"))


def _open(value: str, user_id: str) -> dict | None:
    try:
        if field_crypto.is_encrypted(value):
            return field_crypto.decrypt_json(value, user_id, PAYLOAD_FIELD)
        return json.loads(value)
    except (field_crypto.DecryptError, ValueError) as e:
        logger.error("Shared report can't be opened: %s", type(e).__name__)
        return None


def active_count(user_id: str) -> int:
    rows = _run("SELECT count(*) AS n FROM shared_reports WHERE user_id = %s AND expires_at > NOW()", (user_id,))
    return int(rows[0]["n"]) if rows else 0


def create(user_id: str, payload: dict, days: int = REPORT_DAYS) -> dict:
    """Store a report and return {id, token, expires_at, school_count}. The token is shown once, never stored."""
    payload = clean_payload(payload)
    token = secrets.token_urlsafe(24)
    expires = datetime.now(UTC).replace(microsecond=0, tzinfo=None) + timedelta(days=days)
    row = _run(
        "INSERT INTO shared_reports (token_hash, user_id, expires_at, source, school_count, payload) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, expires_at",
        (token_hash(token), user_id, expires, payload["source"], len(payload["school_ids"]), _seal(payload, user_id)))[0]  # noqa: E501
    return {"id": row["id"], "token": token, "expires_at": row["expires_at"], "school_count": len(payload["school_ids"])}  # noqa: E501


def list_for_user(user_id: str) -> list[dict]:
    return _run("SELECT id, created_at, expires_at, source, school_count FROM shared_reports "
                "WHERE user_id = %s AND expires_at > NOW() ORDER BY created_at DESC", (user_id,))


def revoke(user_id: str, report_id: int) -> bool:
    return bool(_run("DELETE FROM shared_reports WHERE id = %s AND user_id = %s RETURNING id", (report_id, user_id)))


def delete_for_user(user_id: str) -> None:
    try:
        _run("DELETE FROM shared_reports WHERE user_id = %s", (user_id,))
    except psycopg2.errors.UndefinedTable:  # never created on this database: nothing to delete
        pass


def find(token: str) -> dict | None:
    """The stored report for a link, or None when unknown, expired or turned off."""
    rows = _run("SELECT id, user_id, created_at, expires_at, payload FROM shared_reports "
                "WHERE token_hash = %s AND expires_at > NOW()", (token_hash(token),))
    if not rows:
        return None
    row = rows[0]
    payload = _open(row["payload"], row["user_id"])
    if payload is None:
        return None
    return {"created_at": row["created_at"], "expires_at": row["expires_at"], "payload": payload}


# ---------- Report content ----------

def _years() -> dict[str, str]:
    try:
        return {s["table_name"]: s["data_year"] for s in get_data_sources() if s.get("data_year")}
    except Exception:  # noqa: BLE001
        return {}


def _deadlines(ids: list[int]) -> dict[int, list[dict]]:
    try:
        if not table_exists("school_deadlines"):
            return {}
        rows = execute_sql("SELECT unitid, deadline_type, deadline_date, notes, source_url, cycle FROM school_deadlines "  # noqa: E501
                           "WHERE unitid = ANY(%s) ORDER BY deadline_date NULLS LAST", (ids,))
    except Exception:  # noqa: BLE001
        return {}
    found: dict[int, list[dict]] = {}
    for row in mark_deadlines(rows):
        found.setdefault(row["unitid"], []).append(row)
    return found


def build(payload: dict, today: date | None = None) -> dict:
    """Everything the report page shows, from data only (no AI)."""
    today = today or eastern_today()
    ids = payload["school_ids"]
    profile = {k: payload.get(k) for k in ("family_income", "budget", "home_state", "sat", "act")}
    schools = school_list.schools_for_ids(ids, profile)
    chosen = payload.get("categories") or {}
    for school in schools:
        if chosen.get(str(school["id"])):
            school["category"] = chosen[str(school["id"])]
    badges = federal_oversight.oversight(ids)
    deadlines = _deadlines(ids)
    for school in schools:
        school["oversight"] = badges.get(school["id"], [])
        school["deadlines"] = deadlines.get(school["id"], [])
    health = list_health.check(schools, profile, today=today, badges=badges)
    years = _years()
    _, bracket = school_list.income_column(profile.get("family_income"))
    scorecard_year = None
    try:
        scorecard_year = get_latest_year()
    except Exception:  # noqa: BLE001
        pass
    sources = [{"source": "U.S. Department of Education, College Scorecard", "year": scorecard_year,
                "covers": "net price, acceptance rate, graduation rate, earnings",
                "url": "https://collegescorecard.ed.gov/data/"}]
    if years.get("ipeds_admissions"):
        sources.append({"source": "U.S. Department of Education, IPEDS", "year": years["ipeds_admissions"],
                        "covers": "SAT/ACT ranges, test policy, open admission (reach, match and safety groups)",
                        "url": "https://nces.ed.gov/ipeds/"})
    if years.get("ipeds_costs"):
        sources.append({"source": "U.S. Department of Education, IPEDS", "year": years["ipeds_costs"],
                        "covers": "in-state and out-of-state tuition (out-of-state price estimates)",
                        "url": "https://nces.ed.gov/ipeds/"})
    if any(deadlines.values()):
        sources.append({"source": "Colleges' own admissions pages, checked by CollegeCopilot",
                        "year": years.get("school_deadlines"), "covers": "application deadlines", "url": None})
    for item in federal_oversight.checked_sources():
        sources.append({"source": item["source"], "year": item["year"], "covers": "federal oversight status",
                        "url": item["url"]})
    return {"schools": schools, "health": health, "bracket": bracket, "budget": profile.get("budget"),
            "scorecard_year": scorecard_year, "sources": sources, "built_on": today}


# ---------- HTML ----------

E = html.escape
CATEGORY_LABELS = {"reach": "Reach", "match": "Match", "safety": "Safety"}


def _money(value) -> str:
    return f"${max(0, round(float(value))):,}"


def _pct(value) -> str:
    return f"{float(value) * 100:.1f}%"


def _date(value) -> str:
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    if isinstance(value, datetime):
        value = value.date()
    return f"{value:%b} {value.day}, {value.year}"


def _tile(label: str, value: str | None, source: str, extra: str = "") -> str:
    shown = E(value) if value is not None else "Not reported"
    missing = "" if value is not None else " missing"
    return (f'<div class="stat-tile"><dt class="stat-label">{E(label)}</dt>'
            f'<dd class="stat-value num{missing}">{shown}{extra}</dd><dd class="stat-context">{E(source)}</dd></div>')


def _school_html(s: dict, data: dict) -> str:
    sc = f"College Scorecard {data['scorecard_year']}" if data.get("scorecard_year") else "College Scorecard"
    price_label = (f"Net price for income {data['bracket']}" if data.get("bracket") and s.get("net_price_basis") == "income"  # noqa: E501
                   else "Average net price")
    estimate = ' <span class="badge accent">Estimate</span>' if s.get("net_price_is_estimate") else ""
    price_source = sc + (", out-of-state estimate with IPEDS tuition" if s.get("net_price_is_estimate") else "")
    if s.get("net_price_basis") == "average_fallback":
        price_source += ", average (income range not reported)"
    admission = "Open admission" if s.get("open_admission") else (_pct(s["admission_rate"]) if s.get("admission_rate") else None)  # noqa: E501
    tiles = "".join([
        _tile(price_label, _money(s["net_price"]) if s.get("net_price") is not None else None,
              price_source + ", per year after grants", estimate),
        _tile("Acceptance rate", admission, sc),
        _tile("Graduation rate", _pct(s["completion_rate"]) if s.get("completion_rate") is not None else None,
              sc + ", within 6 years"),
        _tile("Median earnings", _money(s["earnings_median_10yr"]) if s.get("earnings_median_10yr") else None,
              sc + ", 10 years after starting"),
    ])
    place = " · ".join(p for p in [", ".join(x for x in (s.get("city"), s.get("state")) if x), s.get("ownership")] if p)
    category = (f'<span class="badge outline cat cat-{E(s["category"])}"><span class="cat-dot" aria-hidden="true"></span>'  # noqa: E501
                f'{CATEGORY_LABELS[s["category"]]}</span>') if s.get("category") in CATEGORY_LABELS else ""
    if s.get("deadlines"):
        items = "".join(
            f'<li class="{"passed" if d.get("passed") else ""}"><span>{E(_deadline_type(d))}</span>'
            f'<span class="num">{E(_date(d["deadline_date"])) if d.get("deadline_date") else "Rolling"}'
            f'{" (passed)" if d.get("passed") else ""}</span></li>' for d in s["deadlines"])
        cycle = next((d.get("cycle") for d in s["deadlines"] if d.get("cycle")), None)
        deadlines = (f'<div class="report-deadlines"><h4>Deadlines{" for " + E(cycle) if cycle else ""}</h4>'
                     f'<ul>{items}</ul><p class="source-note">Source: the school\'s admissions site, checked by '
                     'CollegeCopilot. Confirm before applying.</p></div>')
    else:
        deadlines = '<p class="report-muted">Deadlines: not in our data yet. Check the school\'s admissions site.</p>'
    oversight = "".join(
        f'<p class="oversight-note level-{E(b["level"])}"><b>{E(b["label"])}.</b> {E(b["text"])} '
        f'<span class="report-source">Source: {E(b["source"])}{", " + E(b["year"]) if b.get("year") else ""}. '
        f'<a href="{E(b["url"])}" rel="noopener">Official page</a></span></p>'
        for b in s.get("oversight", []))
    reasons = "".join(f"<li>{E(r)}</li>" for r in (s.get("reasons") or [])[:3])
    return (f'<section class="report-school" aria-labelledby="school-{s["id"]}">'
            f'<div class="report-school-head"><div><h3 id="school-{s["id"]}">{E(s["name"])}</h3>'
            f'<p class="report-muted">{E(place)}</p></div>{category}</div>'
            f'<dl class="stat-grid">{tiles}</dl>{oversight}'
            f'{"<ul class=report-reasons>" + reasons + "</ul>" if reasons else ""}{deadlines}</section>')


def _health_html(health: dict) -> str:
    if not health["flags"]:
        body = f'<p class="health-ok">{E(health["summary"])}</p>'
    else:
        body = "<ul class=\"health-flags\">" + "".join(
            f'<li class="health-flag level-{E(f["level"])}"><p class="health-title"><span class="badge '
            f'{LEVEL_BADGES.get(f["level"], "outline")}">{LEVEL_WORDS.get(f["level"], "Note")}</span> '
            f'{E(f["title"])}</p><p>{E(f["detail"])}</p><p class="report-source">Source: {E(f["source"])}'
            f'{", " + E(str(f["year"])) if f.get("year") else ""}</p></li>' for f in health["flags"]) + "</ul>"
    checked = ", ".join(health["checked"])
    skipped = " ".join(health["skipped"])
    return (f'<section class="report-health" aria-labelledby="health-title"><h2 id="health-title">List health check</h2>'  # noqa: E501
            f'<p class="report-muted">{E(health["summary"])} We checked: {E(checked)}.'
            f'{" Not checked: " + E(skipped) if skipped else ""}</p>{body}</section>')


def _link(url: str | None) -> str:
    return f' (<a href="{E(url)}" rel="noopener">website</a>)' if url else ""


LEVEL_WORDS = {"warning": "Important", "caution": "Check", "info": "Note"}
LEVEL_BADGES = {"warning": "negative", "caution": "accent", "info": "outline"}


def render(data: dict, created_at, expires_at) -> str:
    """The report body (inserted into frontend/report.html)."""
    schools = data["schools"]
    order = {"reach": 0, "match": 1, "safety": 2}
    schools = sorted(schools, key=lambda s: order.get(s.get("category"), 3))
    cost_basis = (f"Costs are for a family income of {E(data['bracket'])}" if data.get("bracket")
                  else "Costs are averages for students who get federal aid")
    if data.get("budget") is not None:
        cost_basis += f", compared with a budget of {_money(data['budget'])} a year"
    sources = "".join(
        f'<li><b>{E(s["source"])}</b>{" " + E(str(s["year"])) if s.get("year") else ""}: {E(s["covers"])}'
        f'{_link(s.get("url"))}</li>' for s in data["sources"])
    counts = {c: sum(1 for s in schools if s.get("category") == c) for c in order}
    balance = " · ".join(f"{n} {c}" for c, n in counts.items() if n)
    return (
        f'<div class="report-head"><p class="eyebrow">Family college report</p>'
        f'<h1 class="title-1">{len(schools)} school{"" if len(schools) == 1 else "s"} side by side</h1>'
        f'<p class="lead">{cost_basis}. Every number shows its source and year.</p>'
        f'<p class="report-muted">Made {E(_date(created_at))} · link works until {E(_date(expires_at))}'
        f'{" · " + E(balance) if balance else ""}</p>'
        f'<div class="report-actions no-print"><button type="button" class="btn btn-primary" id="print-report">'
        f'Print or save as PDF</button></div></div>'
        f'{_health_html(data["health"])}'
        f'<section aria-labelledby="schools-title"><h2 id="schools-title" class="sr-only">Schools</h2>'
        f'{"".join(_school_html(s, data) for s in schools)}</section>'
        f'<section class="report-sources" aria-labelledby="sources-title"><h2 id="sources-title">Sources</h2>'
        f'<ul>{sources}</ul><p class="report-muted">Net price is what students who receive federal aid paid after '
        'grants; your own price can differ, so use each school\'s net price calculator. Reach, match and safety are '
        'placed with fixed rules from public data, not predictions. CollegeCopilot is independent and not affiliated '
        'with any college or government agency.</p></section>')
