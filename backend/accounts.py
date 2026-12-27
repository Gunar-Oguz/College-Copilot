"""
Self-serve account deletion and data retention.

delete_account() removes everything CollegeCopilot keeps about a user: saved schools, notes, reviews,
reports, checklists, profile, plan row and question counts, then the Supabase sign-in account itself
through the admin API (SUPABASE_SERVICE_ROLE_KEY, server only). Without that key the user id goes to
account_deletion_requests and the /admin page lists it for deleting by hand in Supabase.

run_cleanup() applies the retention periods in the privacy policy; start_cleanup_thread() runs it at
startup and then every 24 hours. Besides old logs and counts, it deletes:
  - the student profile (GPA, scores, income, budget, major...) of anyone who hasn't signed in for
    PROFILE_RETENTION_DAYS (default 365);
  - all saved data (schools, notes, checklists, reviews, profile, counts, student folders) of anyone who
    hasn't signed in for INACTIVE_ACCOUNT_DAYS (default 730), unless they have a live Pro or Professional
    subscription;
  - the Professional workspace's student folders of accounts that lost workspace access (trial over,
    subscription ended) WORKSPACE_GRACE_DAYS (default 90) ago, and workspace activity rows after a year.
    The Supabase sign-in (email) itself is not removed automatically; see docs/SECURITY.md.
"Signed in" is user_activity.last_seen, written at most once a day per user by record_activity().
"""

import logging
import os
import threading

import psycopg2
import requests

import ai_costs
from clock import eastern_today
import analytics
import answer_cache
import family_report
import plans
import pro_features
import site_feedback
import user_data
import workspace
from database import execute_sql, get_db_connection

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS account_deletion_requests (
    user_id TEXT PRIMARY KEY,
    requested_at TIMESTAMP DEFAULT NOW()
);
-- The last day each signed-in user used the app (no times, pages or IP addresses), for retention.
CREATE TABLE IF NOT EXISTS user_activity (
    user_id TEXT PRIMARY KEY,
    last_seen DATE NOT NULL DEFAULT CURRENT_DATE
);
-- The account once answered the age question "13-17" (security review 2026-12-27). The answer itself lives in
-- Supabase user metadata, which the user can edit; this flag can't be changed from the browser, so an account
-- that said it was a teen can't later buy a plan or open the student workspace by switching to "18 or older".
ALTER TABLE user_activity ADD COLUMN IF NOT EXISTS minor_seen BOOLEAN NOT NULL DEFAULT FALSE;
"""

PROFILE_RETENTION_DAYS = int(os.getenv("PROFILE_RETENTION_DAYS", "365"))
INACTIVE_ACCOUNT_DAYS = int(os.getenv("INACTIVE_ACCOUNT_DAYS", "730"))

# Retention, matching frontend/privacy.html.
RETENTION_SQL = [
    "DELETE FROM usage_tracking WHERE date < CURRENT_DATE - 2",
    "DELETE FROM usage_monthly WHERE month < CURRENT_DATE - 70",   # this month's and last month's counts
    "DELETE FROM ai_usage_daily WHERE day < CURRENT_DATE - 90",    # AI cost per day per account (admin costs)
    "DELETE FROM answer_cache WHERE expires_at < NOW()",           # cached public answers (no personal data)
    "DELETE FROM feedback WHERE created_at < NOW() - INTERVAL '90 days'",
    "DELETE FROM query_logs WHERE created_at < NOW() - INTERVAL '90 days'",
    "DELETE FROM review_reports WHERE created_at < NOW() - INTERVAL '1 year'",
    site_feedback.RETENTION_SQL,   # product feedback (and any email left with it): 90 days
    family_report.RETENTION_SQL,   # shared report links: deleted when they expire (30 days)
    analytics.RETENTION_SQL,       # daily counts (no personal data): 2 years
]
CLEANUP_EVERY_SEC = 24 * 60 * 60


def ensure_account_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)
    # Tables the retention cleanup and account deletion also cover.
    plans.ensure_plan_tables()
    ai_costs.ensure_tables()
    answer_cache.ensure_tables()
    site_feedback.ensure_tables()
    family_report.ensure_tables()
    analytics.ensure_tables()
    workspace.ensure_tables()


def _write(sql: str, params: tuple = ()) -> int:
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.rowcount
    finally:
        conn.close()


def delete_app_data(user_id: str) -> None:
    """Delete every row CollegeCopilot keeps for a user (row-level security tables run as that user)."""
    user_data.delete_user_data(user_id)
    family_report.delete_for_user(user_id)
    workspace.delete_account_data(user_id)  # student folders, lists, notes, trial record, activity log
    pro_features._run(user_id, "DELETE FROM user_checklist_items WHERE user_id = %s", (user_id,))
    pro_features._run(user_id, "DELETE FROM user_profiles WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM plan_interest WHERE user_id = %s", (user_id,))
    # A founding place stays taken (the counter of the first 50), but no longer points at the account.
    plans.execute_write("UPDATE founding_subscribers SET user_id = 'deleted-' || md5(random()::text), "
                        "subscription_id = NULL WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM usage_tracking WHERE user_id = ANY(%s)",
                        ([user_id, review_usage_key(user_id), f"feedback:{user_id}"],))
    plans.execute_write("DELETE FROM usage_monthly WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM ai_usage_daily WHERE user_key = %s", (user_id,))
    _write("DELETE FROM user_activity WHERE user_id = %s", (user_id,))
    _seen.discard(user_id)
    _minors_noted.discard(user_id)


_seen: set[str] = set()  # users whose activity was recorded today by this process
_seen_day: dict = {"day": None}
_seen_lock = threading.Lock()


def record_activity(user_id: str) -> None:
    """Remember that this user used the app today (one small write per user per day per process)."""
    today = eastern_today()
    with _seen_lock:
        if _seen_day["day"] != today:
            _seen.clear()
            _seen_day["day"] = today
        if user_id in _seen:
            return
        _seen.add(user_id)
    try:
        _write("INSERT INTO user_activity (user_id, last_seen) VALUES (%s, CURRENT_DATE) "
               "ON CONFLICT (user_id) DO UPDATE SET last_seen = CURRENT_DATE "
               "WHERE user_activity.last_seen < CURRENT_DATE", (user_id,))
    except Exception as e:  # never block a request over this
        with _seen_lock:
            _seen.discard(user_id)
        logger.error("Could not record activity: %s", type(e).__name__)


_minors_noted: set[str] = set()  # accounts this process already flagged as minors


def note_age_group(user_id: str, metadata: dict | None) -> None:
    """Remember on the server that this account answered "13-17" (once per process; never for under 13s, whose
    accounts are deleted, so nothing is stored about them)."""
    if (metadata or {}).get("age_group") != "13_17" or user_id in _minors_noted:
        return
    try:
        _write("INSERT INTO user_activity (user_id, last_seen, minor_seen) VALUES (%s, CURRENT_DATE, TRUE) "
               "ON CONFLICT (user_id) DO UPDATE SET minor_seen = TRUE WHERE user_activity.minor_seen = FALSE",
               (user_id,))
        _minors_noted.add(user_id)
    except Exception as e:  # never block a request over this; tried again on the next request
        logger.error("Could not record the age answer: %s", type(e).__name__)


def was_minor(user_id: str) -> bool:
    """True when the server ever saw this account answer the age question with "13-17"."""
    if user_id in _minors_noted:
        return True
    try:
        rows = execute_sql("SELECT minor_seen FROM user_activity WHERE user_id = %s", (user_id,))
    except (psycopg2.errors.UndefinedColumn, psycopg2.errors.UndefinedTable):
        return False  # startup (ensure_account_tables) hasn't added the column on this database yet
    return bool(rows and rows[0]["minor_seen"])


def delete_stale_profiles(days: int | None = None) -> int:
    """Delete student profiles of users not seen for `days` (users never seen: by the profile's last update)."""
    days = PROFILE_RETENTION_DAYS if days is None else days
    if days <= 0:
        return 0
    rows = pro_features._maintenance(
        "DELETE FROM user_profiles p WHERE COALESCE("
        "(SELECT a.last_seen FROM user_activity a WHERE a.user_id = p.user_id), p.updated_at::date"
        ") < CURRENT_DATE - %s RETURNING p.user_id", (days,))
    return len(rows)


def delete_inactive_accounts(days: int | None = None) -> int:
    """Delete all app data of users not seen for `days`, except live Pro subscribers. Returns users removed."""
    days = INACTIVE_ACCOUNT_DAYS if days is None else days
    if days <= 0:
        return 0
    rows = execute_sql(
        "SELECT a.user_id FROM user_activity a LEFT JOIN user_plans p ON p.user_id = a.user_id "
        "WHERE a.last_seen < CURRENT_DATE - %s AND (p.status IS NULL OR p.status <> ALL(%s))",
        (days, list(plans.PRO_STATUSES)))
    for row in rows:
        delete_app_data(row["user_id"])
    return len(rows)


def review_usage_key(user_id: str) -> str:
    """usage_tracking key for the daily review limit."""
    return f"reviews:{user_id}"


def _service_role_key() -> str | None:
    """SUPABASE_SERVICE_ROLE_KEY: read here and nowhere else (tests/test_security_privacy.py checks that).

    It bypasses every Supabase protection, so its only use is DELETE /auth/v1/admin/users/<id> for the
    signed-in user's own account. It is never sent to the browser, logged or used for database queries."""
    return os.getenv("SUPABASE_SERVICE_ROLE_KEY") or None


def delete_auth_user(user_id: str) -> bool:
    """Delete the Supabase sign-in account. False (and a request for the admin page) if that can't be done."""
    url, key = os.getenv("SUPABASE_URL"), _service_role_key()
    if url and key:
        try:
            response = requests.delete(f"{url.rstrip('/')}/auth/v1/admin/users/{user_id}",
                                       headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=10)
            if response.status_code in (200, 204, 404):  # 404: already gone
                _write("DELETE FROM account_deletion_requests WHERE user_id = %s", (user_id,))
                return True
            logger.error("Supabase user delete failed: HTTP %s", response.status_code)
        except requests.RequestException as e:
            logger.error("Supabase user delete failed: %s", e)
    _write("INSERT INTO account_deletion_requests (user_id) VALUES (%s) ON CONFLICT DO NOTHING", (user_id,))
    return False


def pending_deletion_requests() -> list[dict]:
    return execute_sql("SELECT user_id, requested_at FROM account_deletion_requests ORDER BY requested_at")


def resolve_deletion_request(user_id: str) -> bool:
    """The admin deleted the sign-in account in Supabase by hand."""
    return _write("DELETE FROM account_deletion_requests WHERE user_id = %s", (user_id,)) > 0


def run_cleanup() -> dict:
    """Delete rows older than the retention periods. Returns rows deleted per statement."""
    deleted = {}
    for sql in RETENTION_SQL:
        deleted[sql.split()[2]] = _write(sql)
    deleted["stale_profiles"] = delete_stale_profiles()
    deleted["inactive_accounts"] = delete_inactive_accounts()
    deleted["lapsed_workspaces"] = workspace.delete_lapsed()
    deleted["workspace_activity"] = workspace.delete_old_activity()
    logger.info("Retention cleanup: %s", deleted)
    return deleted


def cleanup_enabled() -> bool:
    """On in production (APP_URL set) unless RETENTION_CLEANUP=off; RETENTION_CLEANUP=on forces it."""
    default = "on" if os.getenv("APP_URL") else "off"
    return os.getenv("RETENTION_CLEANUP", default).lower() in ("1", "on", "true", "yes")


def _cleanup_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            run_cleanup()
        except Exception as e:  # never kill the thread; try again tomorrow
            logger.error("Retention cleanup failed: %s", e)
        stop.wait(CLEANUP_EVERY_SEC)


def start_cleanup_thread() -> threading.Event | None:
    if not cleanup_enabled():
        return None
    stop = threading.Event()
    threading.Thread(target=_cleanup_loop, args=(stop,), daemon=True, name="retention-cleanup").start()
    return stop
