"""
Signed-in users' saved schools and notes.

Users sign in with Supabase Auth in the browser and send their access token. The server
asks Supabase who the token belongs to (cached briefly) and only trusts that user id.

Every query filters on the user's id. As a second layer, user_favorites and user_notes use
row-level security keyed on app.user_id, which these queries set and the planner's read-only
SQL never does (validate_select also blocks these tables outright). Superusers bypass
row-level security, so the explicit filters are what count on a local database.
"""

import base64
import hashlib
import json
import logging
import os
import time

import requests
from psycopg2.extras import RealDictCursor

from database import execute_sql, get_db_connection

logger = logging.getLogger(__name__)

TOKEN_CACHE_SEC = 300
MAX_TOKEN_CHARS = 8192  # Supabase access tokens are about 1 KB
_token_cache: dict[str, tuple[float, dict]] = {}  # sha256(token) -> (expires at, user); never the raw token

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_favorites (
    user_id TEXT,
    unitid INTEGER,
    created_at TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (user_id, unitid)
);
CREATE TABLE IF NOT EXISTS user_notes (
    id SERIAL PRIMARY KEY,
    user_id TEXT,
    unitid INTEGER,
    note_text TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS user_notes_user_school_idx ON user_notes (user_id, unitid);

CREATE TABLE IF NOT EXISTS user_reviews (
    id SERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    unitid INTEGER NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS user_reviews_one_per_school ON user_reviews (user_id, unitid);
CREATE INDEX IF NOT EXISTS user_reviews_school_idx ON user_reviews (unitid, created_at);
-- Moderation: only published reviews are shown; reported or flagged ones wait for the admin page.
ALTER TABLE user_reviews ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'published';
ALTER TABLE user_reviews ADD COLUMN IF NOT EXISTS report_count INTEGER NOT NULL DEFAULT 0;

-- One report per user per review (kept a year).
CREATE TABLE IF NOT EXISTS review_reports (
    user_id TEXT NOT NULL,
    review_id INTEGER NOT NULL REFERENCES user_reviews (id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY (user_id, review_id)
);

ALTER TABLE user_favorites ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_favorites FORCE ROW LEVEL SECURITY;
ALTER TABLE user_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_notes FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS own_rows ON user_favorites;
CREATE POLICY own_rows ON user_favorites
    USING (user_id = current_setting('app.user_id', true))
    WITH CHECK (user_id = current_setting('app.user_id', true));
DROP POLICY IF EXISTS own_rows ON user_notes;
CREATE POLICY own_rows ON user_notes
    USING (user_id = current_setting('app.user_id', true))
    WITH CHECK (user_id = current_setting('app.user_id', true));

-- Reviews are public to read; only their author can add, change or delete them.
ALTER TABLE user_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_reviews FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS read_all ON user_reviews;
CREATE POLICY read_all ON user_reviews FOR SELECT USING (true);
DROP POLICY IF EXISTS own_insert ON user_reviews;
CREATE POLICY own_insert ON user_reviews FOR INSERT
    WITH CHECK (user_id = current_setting('app.user_id', true));
DROP POLICY IF EXISTS own_update ON user_reviews;
CREATE POLICY own_update ON user_reviews FOR UPDATE
    USING (user_id = current_setting('app.user_id', true))
    WITH CHECK (user_id = current_setting('app.user_id', true));
DROP POLICY IF EXISTS own_delete ON user_reviews;
CREATE POLICY own_delete ON user_reviews FOR DELETE
    USING (user_id = current_setting('app.user_id', true));
"""

REVIEW_TEXT_MAX = 2000
REVIEW_STATUSES = ("published", "pending", "hidden")
REPORTS_TO_HIDE = 3

FAVORITES_SQL = """
SELECT f.unitid AS school_id, s.name, s.city, s.state, s.ownership, s.admission_rate,
       s.cost_avg_net_price, s.completion_rate, s.earnings_median_10yr, s.student_size,
       f.created_at
FROM user_favorites f
LEFT JOIN schools s ON s.id = f.unitid AND s.year = (SELECT max(year) FROM schools)
WHERE f.user_id = %s
ORDER BY f.created_at DESC
"""


class AuthError(Exception):
    pass


def ensure_user_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def is_secret_key(key: str | None) -> bool:
    """True for a Supabase key that must never reach a browser: a service_role JWT or an sb_secret_ key."""
    if not key:
        return False
    if key.startswith("sb_secret_"):
        return True
    try:
        payload = key.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return claims.get("role") == "service_role"
    except (IndexError, ValueError, AttributeError):
        return False


def supabase_config() -> dict:
    """Public settings for the browser and for checking tokens: the URL and the anon (publishable) key only.

    If SUPABASE_ANON_KEY is set to the service-role key by mistake it is not used, so it can't be sent to
    browsers by /config; sign-in then reports "not configured" until the env var is fixed."""
    anon = os.getenv("SUPABASE_ANON_KEY")
    if is_secret_key(anon):
        logger.error("SUPABASE_ANON_KEY holds a secret (service-role) key; it is not used. Set the anon key.")
        anon = None
    return {"url": os.getenv("SUPABASE_URL"), "anon_key": anon}


def get_user(token: str | None) -> dict:
    """The Supabase user for an access token, or AuthError."""
    if not token:
        raise AuthError("Sign in required")
    # Cheap local checks before asking Supabase (security review 2026-12-27): no network call for oversized
    # strings or for a JWT whose own exp claim says it has expired (Supabase would refuse it anyway).
    if len(token) > MAX_TOKEN_CHARS:
        raise AuthError("Session expired, please sign in again")
    expiry = token_expiry(token)
    if expiry is not None and expiry < time.time():
        raise AuthError("Session expired, please sign in again")
    key = hashlib.sha256(token.encode()).hexdigest()
    cached = _token_cache.get(key)
    if cached and cached[0] > time.time():
        return _not_deleted(cached[1])
    config = supabase_config()
    if not config["url"] or not config["anon_key"]:
        raise AuthError("Sign-in is not configured on this server")
    try:
        response = requests.get(
            f"{config['url']}/auth/v1/user",
            headers={"apikey": config["anon_key"], "Authorization": f"Bearer {token}"},
            timeout=10,
        )
    except requests.RequestException as exc:
        raise AuthError("Could not verify sign-in") from exc
    if response.status_code != 200:
        raise AuthError("Session expired, please sign in again")
    user = response.json()
    if not user.get("id"):
        raise AuthError("Session expired, please sign in again")
    _not_deleted(user)
    if len(_token_cache) > 1000:
        _token_cache.clear()
    expires = min(time.time() + TOKEN_CACHE_SEC, token_expiry(token) or float("inf"))
    meta = user.get("user_metadata") or {}
    # Don't cache an account that hasn't answered the age question yet: it answers with the same token, and a
    # cached copy from before the answer made the server keep asking (the age dialog popped up again and again).
    if expires > time.time() and meta.get("age_confirmed_at"):
        _token_cache[key] = (expires, user)
    return user


def token_expiry(token: str) -> float | None:
    """The exp claim of a JWT, read without checking the signature (Supabase already checked the token)."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"])
    except (IndexError, ValueError, KeyError, TypeError):
        return None


# Accounts deleted by this process: their still-unexpired tokens are refused at once, even if the Supabase sign-in
# could not be deleted yet (no service key; it then waits on the admin page). Supabase access tokens live at most an
# hour, so two hours covers every token issued before the deletion. (Per process; docs/INSPECTION.md m15.)
DELETED_TOKEN_SEC = 2 * 3600
_deleted_users: dict[str, float] = {}


def _not_deleted(user: dict) -> dict:
    until = _deleted_users.get(user.get("id"))
    if until and until > time.time():
        raise AuthError("This account was deleted. Create a new account to keep using CollegeCopilot.")
    return user


def forget_user(user_id: str) -> None:
    """Drop a user's cached tokens and refuse their remaining tokens (after their account is deleted)."""
    now = time.time()
    for uid, until in list(_deleted_users.items()):
        if until <= now:
            _deleted_users.pop(uid, None)
    _deleted_users[user_id] = now + DELETED_TOKEN_SEC
    for token, (_, user) in list(_token_cache.items()):
        if user.get("id") == user_id:
            _token_cache.pop(token, None)


def _run(user_id: str, sql: str, params: tuple = ()) -> list[dict]:
    """Run SQL as the given user (row-level security sees only their rows)."""
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
            cursor.execute(sql, params)
            return [dict(r) for r in cursor.fetchall()] if cursor.description else []
    finally:
        conn.close()


def list_favorite_ids(user_id: str) -> list[int]:
    rows = _run(user_id, "SELECT unitid FROM user_favorites WHERE user_id = %s ORDER BY created_at", (user_id,))
    return [r["unitid"] for r in rows]


def list_favorites(user_id: str) -> list[dict]:
    favorites = _run(user_id, FAVORITES_SQL, (user_id,))
    notes = _run(user_id, "SELECT id, unitid, note_text, created_at FROM user_notes WHERE user_id = %s "
                          "ORDER BY created_at", (user_id,))
    for favorite in favorites:
        favorite["notes"] = [n for n in notes if n["unitid"] == favorite["school_id"]]
    return favorites


def add_favorite(user_id: str, unitid: int) -> None:
    _run(user_id, "INSERT INTO user_favorites (user_id, unitid) VALUES (%s, %s) ON CONFLICT DO NOTHING",
         (user_id, unitid))


def remove_favorite(user_id: str, unitid: int) -> None:
    _run(user_id, "DELETE FROM user_favorites WHERE user_id = %s AND unitid = %s", (user_id, unitid))


def add_note(user_id: str, unitid: int, text: str) -> dict:
    rows = _run(user_id, "INSERT INTO user_notes (user_id, unitid, note_text) VALUES (%s, %s, %s) "
                         "RETURNING id, unitid, note_text, created_at", (user_id, unitid, text))
    return rows[0]


def update_note(user_id: str, note_id: int, text: str) -> dict | None:
    rows = _run(user_id, "UPDATE user_notes SET note_text = %s WHERE id = %s AND user_id = %s "
                         "RETURNING id, unitid, note_text, created_at", (text, note_id, user_id))
    return rows[0] if rows else None


def delete_note(user_id: str, note_id: int) -> bool:
    return bool(_run(user_id, "DELETE FROM user_notes WHERE id = %s AND user_id = %s RETURNING id",
                     (note_id, user_id)))


def review_summary(unitid: int, limit: int = 10) -> dict:
    """Average rating, count and recent reviews for a school (public; no user ids)."""
    totals = execute_sql(
        "SELECT round(avg(rating), 1) AS average, count(*) AS count FROM user_reviews "
        "WHERE unitid = %s AND status = 'published'",
        (unitid,),
    )[0]
    recent = execute_sql(
        "SELECT id, rating, review_text, created_at FROM user_reviews WHERE unitid = %s AND status = 'published' "
        "ORDER BY created_at DESC LIMIT %s",
        (unitid, limit),
    )
    return {"average": totals["average"], "count": totals["count"], "recent": recent}


def my_review(user_id: str, unitid: int) -> dict | None:
    rows = _run(user_id, "SELECT rating, review_text, created_at, status FROM user_reviews "
                         "WHERE user_id = %s AND unitid = %s", (user_id, unitid))
    return rows[0] if rows else None


def save_review(user_id: str, unitid: int, rating: int, text: str, status: str = "published") -> dict:
    """Add or replace the user's review of a school. A hidden review stays hidden when edited."""
    rows = _run(
        user_id,
        """
        INSERT INTO user_reviews (user_id, unitid, rating, review_text, status) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (user_id, unitid) DO UPDATE
            SET rating = EXCLUDED.rating, review_text = EXCLUDED.review_text, created_at = NOW(),
                status = CASE WHEN user_reviews.status = 'hidden' THEN 'hidden' ELSE EXCLUDED.status END
        RETURNING rating, review_text, created_at, status
        """,
        (user_id, unitid, rating, text or None, status),
    )
    return rows[0]


def _review_owner(review_id: int) -> str | None:
    rows = execute_sql("SELECT user_id FROM user_reviews WHERE id = %s", (review_id,))
    return rows[0]["user_id"] if rows else None


def report_review(user_id: str, review_id: int) -> bool:
    """Report a published review (once per user); hidden after REPORTS_TO_HIDE reports. False if not found."""
    rows = execute_sql("SELECT user_id FROM user_reviews WHERE id = %s AND status = 'published'", (review_id,))
    if not rows:
        return False
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO review_reports (user_id, review_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                           (user_id, review_id))
            if cursor.rowcount == 0:  # already reported by this user
                return True
            cursor.execute("SELECT count(*) FROM review_reports WHERE review_id = %s", (review_id,))
            count = cursor.fetchone()[0]
    finally:
        conn.close()
    # Updates run as the review's author: row-level security only lets authors change reviews.
    _run(rows[0]["user_id"], "UPDATE user_reviews SET report_count = %s, "
                             "status = CASE WHEN %s >= %s THEN 'hidden' ELSE status END WHERE id = %s",
         (count, count, REPORTS_TO_HIDE, review_id))
    return True


def set_review_status(review_id: int, status: str) -> bool:
    """Admin moderation: publish or hide a review."""
    if status not in REVIEW_STATUSES:
        raise ValueError(f"status must be one of {', '.join(REVIEW_STATUSES)}")
    owner = _review_owner(review_id)
    if not owner:
        return False
    return bool(_run(owner, "UPDATE user_reviews SET status = %s WHERE id = %s RETURNING id", (status, review_id)))


def reviews_for_moderation(limit: int = 50) -> list[dict]:
    """Pending and hidden reviews for the admin page (no user ids)."""
    return execute_sql(
        "SELECT r.id, r.unitid, s.name AS school, r.rating, r.review_text, r.status, r.report_count, r.created_at "
        "FROM user_reviews r LEFT JOIN schools s ON s.id = r.unitid AND s.year = (SELECT max(year) FROM schools) "
        "WHERE r.status IN ('pending', 'hidden') ORDER BY r.status, r.created_at DESC LIMIT %s",
        (limit,),
    )


def delete_user_data(user_id: str) -> None:
    """Delete a user's saved schools, notes, reviews and the reports they made."""
    _run(user_id, "DELETE FROM user_notes WHERE user_id = %s", (user_id,))
    _run(user_id, "DELETE FROM user_favorites WHERE user_id = %s", (user_id,))
    _run(user_id, "DELETE FROM user_reviews WHERE user_id = %s", (user_id,))
    execute_write_sql("DELETE FROM review_reports WHERE user_id = %s", (user_id,))


def execute_write_sql(sql: str, params: tuple = ()) -> None:
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(sql, params)
    finally:
        conn.close()


def delete_review(user_id: str, unitid: int) -> bool:
    return bool(_run(user_id, "DELETE FROM user_reviews WHERE user_id = %s AND unitid = %s RETURNING id",
                     (user_id, unitid)))
