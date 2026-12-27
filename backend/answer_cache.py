"""
Answer cache for common questions: the same public question asked again the same day gets the checked answer
already given, without calling the AI again.

What is cached, and what never is:
- Only final "result" answers to a stand-alone question: no follow-ups (they depend on the chat before them).
- Never a question with personal context: first-person words ("my SAT", "can I", "our income"), family words
  ("my daughter"), or anything the personal-details scrubber would remove (emails, phone numbers, addresses).
  The /ask answer never uses a user's profile, so an answer to a public question is the same for everyone.
- The key is a SHA-256 hash of the normalized question, the data version (latest data year + the newest
  data_sources load time), today's Eastern date and the model. The question text itself is not stored.
- Entries live ANSWER_CACHE_TTL_SEC (default 24 hours) and never past the end of the day; a data refresh
  changes the data version, so old answers stop matching at once. /admin can also clear the cache.

Cached answers do not count against anyone's question limits (they cost no AI) and are logged as cached, so
/admin shows the hit rate. They still go through the per-IP request rate limit.
ANSWER_CACHE=off turns the cache off.
"""

import hashlib
import json
import logging
import os
import re
import threading
import time

from app_logs import scrub_personal
from claude_models import default_model
from database import execute_sql, get_db_connection, get_latest_year
from plans import usage_day

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS answer_cache (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS answer_cache_expires_idx ON answer_cache (expires_at);
"""

MAX_QUESTION_CHARS = 300
# "US"/"U.S." is the country, not "us"; it is removed before looking for first-person words.
_COUNTRY = re.compile(r"\bU\.?S\.?A?\b\.?")
_PERSONAL_CONTEXT = re.compile(
    r"\b(i|i'm|im|i've|i'd|i'll|me|my|mine|myself|we|we're|our|ours|us|son|daughter|kid|kids|child|children|"
    r"grandson|granddaughter|student's|stepson|stepdaughter|niece|nephew)\b", re.IGNORECASE)
_QUOTES = str.maketrans({"\N{RIGHT SINGLE QUOTATION MARK}": "'", "\N{LEFT DOUBLE QUOTATION MARK}": '"',
                         "\N{RIGHT DOUBLE QUOTATION MARK}": '"'})


def enabled() -> bool:
    return os.getenv("ANSWER_CACHE", "on").strip().lower() not in ("0", "off", "false", "no")


def ttl_seconds() -> int:
    value = os.getenv("ANSWER_CACHE_TTL_SEC", "").strip()
    return int(value) if value.isdigit() else 24 * 3600


def ensure_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def normalize(question: str) -> str:
    text = re.sub(r"\s+", " ", question.translate(_QUOTES).lower()).strip()
    return re.sub(r"[\s?.!]+$", "", text)


def cacheable(question: str, history: list | None = None) -> bool:
    """A stand-alone public question with no personal context (see the module docstring)."""
    if not enabled() or history or not question or len(question) > MAX_QUESTION_CHARS:
        return False
    if scrub_personal(question) != question:
        return False
    return not _PERSONAL_CONTEXT.search(_COUNTRY.sub(" ", question.translate(_QUOTES)))


_version: dict = {"value": None, "at": 0.0}
_version_lock = threading.Lock()
VERSION_CACHE_SEC = 300


def data_version() -> str:
    """Changes whenever the data is refreshed (newest data_sources load, latest Scorecard year)."""
    with _version_lock:
        if _version["value"] is not None and time.monotonic() - _version["at"] < VERSION_CACHE_SEC:
            return _version["value"]
    try:
        rows = execute_sql("SELECT MAX(loaded_at) AS loaded FROM data_sources")
        loaded = str(rows[0]["loaded"]) if rows else ""
    except Exception:
        loaded = ""
    try:
        latest = str(get_latest_year())
    except Exception:
        latest = ""
    value = f"{latest}|{loaded}|{os.getenv('ANSWER_CACHE_VERSION', '1')}"
    with _version_lock:
        _version.update(value=value, at=time.monotonic())
    return value


def cache_key(question: str) -> str:
    raw = f"v1|{data_version()}|{usage_day().isoformat()}|{default_model()}|{normalize(question)}"
    return hashlib.sha256(raw.encode()).hexdigest()


def get(question: str) -> dict | None:
    """The cached answer ({'response': AskResponse fields, 'memory': str}) or None. Never raises."""
    try:
        rows = _write("UPDATE answer_cache SET hits = hits + 1 WHERE key = %s AND expires_at > NOW() "
                      "RETURNING response", (cache_key(question),))
    except Exception as e:
        logger.warning("Answer cache read failed: %s", type(e).__name__)
        return None
    if not rows:
        return None
    try:
        return json.loads(rows[0][0])
    except ValueError:
        return None


# Fields that belong to one request, never to the cached answer.
PER_REQUEST_FIELDS = ("question", "log_id", "vote_token", "usage")


def put(question: str, response: dict, memory: str | None) -> None:
    """Store a result answer for TTL seconds (never past midnight Eastern, when the key changes). Never raises."""
    if response.get("kind") != "result":
        return
    body = {k: v for k, v in response.items() if k not in PER_REQUEST_FIELDS}
    try:
        _write(
            """
            INSERT INTO answer_cache (key, response, expires_at)
            VALUES (%s, %s, NOW() + make_interval(secs => %s))
            ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response, expires_at = EXCLUDED.expires_at,
                created_at = NOW()
            """,
            (cache_key(question), json.dumps({"response": body, "memory": memory}, default=str), ttl_seconds()),
        )
    except Exception as e:
        logger.warning("Answer cache write failed: %s", type(e).__name__)


def _write(sql: str, params: tuple = ()) -> list[tuple]:
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall() if cursor.description else [(cursor.rowcount,)]
    finally:
        conn.close()


def clear() -> int:
    """Delete every cached answer (admin button, or after a manual data fix)."""
    return _write("DELETE FROM answer_cache")[0][0]


def stats() -> dict:
    rows = execute_sql("SELECT COUNT(*) AS entries, COALESCE(SUM(hits), 0) AS hits FROM answer_cache "
                       "WHERE expires_at > NOW()")
    return {"entries": int(rows[0]["entries"]), "hits": int(rows[0]["hits"])} if rows else {"entries": 0, "hits": 0}
