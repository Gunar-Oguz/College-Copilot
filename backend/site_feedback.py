"""
Product feedback from the "Feedback" button on every page and the "Did this answer help you decide?"
question after answers. Shown on /admin with filters and a CSV export.

Privacy (docs/SECURITY.md):
  - No account id, IP address or browser details are stored. A row says only which page group it came from
    (e.g. "/school", plus the school id on school pages), what the person wrote, an optional rating and,
    only if they chose to give it, an email address to reply to.
  - Email is accepted only from signed-in users (who are 13 or older: the age check runs at sign-up) or from
    visitors who say they are 18 or older. Visitors who say they are under 13 are thanked, and nothing they
    sent is stored.
  - Rows are deleted after 90 days (RETENTION_SQL, run by accounts.run_cleanup()).
  - The planner's SQL can't read this table (database.APP_TABLES and validate_select).
"""

import csv
import io
import re
from datetime import date, datetime, timedelta

from psycopg2.extras import RealDictCursor

from app_logs import scrub_personal

from database import execute_sql, get_db_connection

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS site_feedback (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    kind TEXT NOT NULL CHECK (kind IN ('general', 'decide')),
    page TEXT NOT NULL DEFAULT '/other',
    school_id INTEGER,
    trying TEXT,
    happened TEXT,
    rating SMALLINT CHECK (rating BETWEEN 1 AND 5),
    helped BOOLEAN,
    email TEXT,
    signed_in BOOLEAN NOT NULL DEFAULT FALSE,
    query_log_id INTEGER
);
CREATE INDEX IF NOT EXISTS site_feedback_created_idx ON site_feedback (created_at);
CREATE INDEX IF NOT EXISTS site_feedback_page_idx ON site_feedback (page, created_at);
"""

RETENTION_SQL = "DELETE FROM site_feedback WHERE created_at < NOW() - INTERVAL '90 days'"

TEXT_MAX = 2000
EMAIL_RE = re.compile(r"^[^\s@<>\"']{1,64}@[^\s@<>\"']{1,190}\.[A-Za-z]{2,24}$")
CSV_COLUMNS = ["created_at", "kind", "page", "school_id", "rating", "helped", "trying", "happened", "email",
               "signed_in"]


def ensure_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def clean_text(value: str | None) -> str | None:
    """Trimmed text without control characters, at most TEXT_MAX characters; None when empty."""
    if value is None:
        return None
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value)).strip()
    text = scrub_personal(text) or ""  # no SSNs, phone numbers or street addresses in stored feedback text
    return text[:TEXT_MAX] or None


def valid_email(value: str | None) -> bool:
    return bool(value) and len(value) <= 254 and bool(EMAIL_RE.match(value))


def save(kind: str, page: str, *, school_id: int | None = None, trying: str | None = None,
         happened: str | None = None, rating: int | None = None, helped: bool | None = None,
         email: str | None = None, signed_in: bool = False, query_log_id: int | None = None) -> int:
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                "INSERT INTO site_feedback (kind, page, school_id, trying, happened, rating, helped, email, "
                "signed_in, query_log_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (kind, page, school_id, clean_text(trying), clean_text(happened), rating, helped,
                 email or None, signed_in, query_log_id))
            return cursor.fetchone()["id"]
    finally:
        conn.close()


def _parse_day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def filters_from(params: dict) -> dict:
    """Admin filters from query parameters: page group, kind and a date range (YYYY-MM-DD, inclusive)."""
    page = (params.get("fb_page") or "").strip()
    kind = (params.get("fb_kind") or "").strip()
    return {
        "page": page if re.fullmatch(r"/[a-z]*", page or "-") else "",
        "kind": kind if kind in ("general", "decide") else "",
        "from": _parse_day(params.get("fb_from")),
        "to": _parse_day(params.get("fb_to")),
    }


def _where(filters: dict) -> tuple[str, list]:
    where, params = [], []
    if filters.get("page"):
        where.append("page = %s")
        params.append(filters["page"])
    if filters.get("kind"):
        where.append("kind = %s")
        params.append(filters["kind"])
    if filters.get("from"):
        where.append("created_at >= %s")
        params.append(datetime.combine(filters["from"], datetime.min.time()))
    if filters.get("to"):
        where.append("created_at < %s")
        params.append(datetime.combine(filters["to"] + timedelta(days=1), datetime.min.time()))
    return (" WHERE " + " AND ".join(where)) if where else "", params


def rows(filters: dict | None = None, limit: int = 200) -> list[dict]:
    clause, params = _where(filters or {})
    return execute_sql(
        f"SELECT id, created_at, kind, page, school_id, trying, happened, rating, helped, email, signed_in "
        f"FROM site_feedback{clause} ORDER BY created_at DESC LIMIT %s", (*params, limit))


def stats(filters: dict | None = None) -> dict:
    clause, params = _where(filters or {})
    found = execute_sql(
        "SELECT count(*) FILTER (WHERE kind = 'general') AS general, "
        "count(*) FILTER (WHERE kind = 'decide' AND helped) AS decided_yes, "
        "count(*) FILTER (WHERE kind = 'decide' AND NOT helped) AS decided_no, "
        f"round(avg(rating), 1) AS avg_rating FROM site_feedback{clause}", tuple(params))
    return found[0] if found else {"general": 0, "decided_yes": 0, "decided_no": 0, "avg_rating": None}


def pages() -> list[str]:
    return [r["page"] for r in execute_sql("SELECT DISTINCT page FROM site_feedback ORDER BY page")]


def _csv_cell(value) -> str:
    """Spreadsheet-safe: text starting with = + - @ (or a tab/return) is prefixed so it isn't run as a formula."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(found: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for row in found:
        writer.writerow([_csv_cell(row.get(c)) for c in CSV_COLUMNS])
    return out.getvalue()
