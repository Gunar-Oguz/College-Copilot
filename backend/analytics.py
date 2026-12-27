"""
Privacy-friendly product analytics: counts per day, with no personal data, no IP addresses, no user ids,
no cookies and no third-party trackers.

What is counted (EVENTS): page views per page group, and key actions (question asked, list built, compare
used, school saved, report shared, feedback sent). Each is one row per (day, event, page) in daily_metrics
with a number, so the table can't say who did what. Page groups are fixed labels ("/school", "/report"), so
school ids, report links and query strings are never stored.

Counts are kept in memory and added to the database at most once a minute per server process (and at
shutdown), so counting never slows a request down and a database problem never breaks one.
"""

import logging
import threading
import time
from collections import Counter
from datetime import date, timedelta

from clock import eastern_today
from database import execute_sql, get_db_connection

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS daily_metrics (
    day DATE NOT NULL,
    event TEXT NOT NULL,
    page TEXT NOT NULL DEFAULT '',
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, event, page)
);
"""

EVENTS = {
    "page_view": "Page views",
    "question_asked": "Questions asked",
    "list_built": "Lists built",
    "compare_used": "Comparisons",
    "school_saved": "Schools saved",
    "report_shared": "Reports shared",
    "report_viewed": "Shared reports opened",
    "health_checked": "List health checks",
    "feedback_sent": "Feedback sent",
}
ACTIONS = [e for e in EVENTS if e != "page_view"]

PAGE_GROUPS = ["/", "/chat", "/saved", "/lists", "/compare", "/school", "/pricing", "/privacy", "/terms", "/report",
               "/other"]
FLUSH_EVERY_SEC = 60
KEEP_DAYS = 730  # aggregate counts only; kept two years for trends

_pending: Counter = Counter()
_lock = threading.Lock()
_last_flush = {"at": time.monotonic()}


def ensure_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def page_group(path: str | None) -> str:
    """A fixed label for a page path: never ids, tokens or query strings."""
    raw = (path or "").strip().lower()
    path = raw.split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/"):
        return "/other"
    if path in ("/", ""):
        return "/"
    first = "/" + path.strip("/").split("/", 1)[0]
    if first == "/chat" and raw.endswith("#saved"):
        return "/saved"
    return first if first in PAGE_GROUPS else "/other"


def count(event: str, page: str = "") -> None:
    """Count one event (unknown events are ignored). Never raises."""
    if event not in EVENTS:
        return
    page = page if page in PAGE_GROUPS else ""
    with _lock:
        _pending[(eastern_today(), event, page)] += 1
        due = time.monotonic() - _last_flush["at"] >= FLUSH_EVERY_SEC
    if due:
        threading.Thread(target=flush, daemon=True, name="analytics-flush").start()


def pending() -> dict:
    with _lock:
        return dict(_pending)


def flush() -> int:
    """Add the counts kept in memory to daily_metrics. Returns rows written (0 on a database problem)."""
    with _lock:
        items = list(_pending.items())
        _pending.clear()
        _last_flush["at"] = time.monotonic()
    if not items:
        return 0
    try:
        conn = get_db_connection()
        try:
            with conn, conn.cursor() as cursor:
                for (day, event, page), n in items:
                    cursor.execute(
                        "INSERT INTO daily_metrics (day, event, page, count) VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT (day, event, page) DO UPDATE SET count = daily_metrics.count + EXCLUDED.count",
                        (day, event, page, n))
        finally:
            conn.close()
        return len(items)
    except Exception as e:  # noqa: BLE001 - put the counts back and try again later
        logger.warning("Could not save usage counts: %s", type(e).__name__)
        with _lock:
            for key, n in items:
                _pending[key] += n
        return 0


def summary(days: int = 14) -> dict:
    """Counts for the admin page: per day x event, and page views per page, for the last `days` days.

    Includes counts this process hasn't saved yet, so the numbers are current.
    """
    since = eastern_today() - timedelta(days=days - 1)
    try:
        rows = execute_sql("SELECT day, event, page, count FROM daily_metrics WHERE day >= %s", (since,))
    except Exception as e:  # noqa: BLE001
        logger.warning("Usage counts unavailable: %s", type(e).__name__)
        rows = []
    totals: Counter = Counter()
    for r in rows:
        day = r["day"] if isinstance(r["day"], date) else date.fromisoformat(str(r["day"])[:10])
        totals[(day, r["event"], r["page"] or "")] += int(r["count"])
    for (day, event, page), n in pending().items():
        if day >= since:
            totals[(day, event, page)] += n
    day_list = [since + timedelta(days=i) for i in range(days)][::-1]
    by_day = {d: Counter() for d in day_list}
    pages: Counter = Counter()
    for (day, event, page), n in totals.items():
        if day in by_day:
            by_day[day][event] += n
        if event == "page_view":
            pages[page or "/other"] += n
    return {
        "days": [{"day": d, **{e: by_day[d][e] for e in EVENTS}} for d in day_list],
        "totals": {e: sum(by_day[d][e] for d in day_list) for e in EVENTS},
        "pages": sorted(pages.items(), key=lambda kv: -kv[1]),
        "labels": EVENTS,
    }


RETENTION_SQL = f"DELETE FROM daily_metrics WHERE day < CURRENT_DATE - {KEEP_DAYS}"
