"""
Self-serve account deletion and data retention.

delete_account() removes everything CollegeCopilot keeps about a user: saved schools, notes, reviews,
reports, checklists, profile, plan row and question counts, then the Supabase sign-in account itself
through the admin API (SUPABASE_SERVICE_ROLE_KEY, server only). Without that key the user id goes to
account_deletion_requests and the /admin page lists it for deleting by hand in Supabase.

run_cleanup() applies the retention periods in the privacy policy; start_cleanup_thread() runs it at
startup and then every 24 hours.
"""

import logging
import os
import threading

import requests

import plans
import pro_features
import user_data
from database import execute_sql, get_db_connection

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS account_deletion_requests (
    user_id TEXT PRIMARY KEY,
    requested_at TIMESTAMP DEFAULT NOW()
);
"""

# Retention, matching frontend/privacy.html.
RETENTION_SQL = [
    "DELETE FROM usage_tracking WHERE date < CURRENT_DATE - 2",
    "DELETE FROM feedback WHERE created_at < NOW() - INTERVAL '90 days'",
    "DELETE FROM query_logs WHERE created_at < NOW() - INTERVAL '90 days'",
    "DELETE FROM review_reports WHERE created_at < NOW() - INTERVAL '1 year'",
]
CLEANUP_EVERY_SEC = 24 * 60 * 60


def ensure_account_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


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
    pro_features._run(user_id, "DELETE FROM user_checklist_items WHERE user_id = %s", (user_id,))
    pro_features._run(user_id, "DELETE FROM user_profiles WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (user_id,))
    plans.execute_write("DELETE FROM usage_tracking WHERE user_id = ANY(%s)", ([user_id, review_usage_key(user_id)],))


def review_usage_key(user_id: str) -> str:
    """usage_tracking key for the daily review limit."""
    return f"reviews:{user_id}"


def delete_auth_user(user_id: str) -> bool:
    """Delete the Supabase sign-in account. False (and a request for the admin page) if that can't be done."""
    url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_ROLE_KEY")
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
