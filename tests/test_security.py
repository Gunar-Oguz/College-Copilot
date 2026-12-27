"""
Security checks: planner SQL can only read the public college data (regex layer and the planner_ro
database role), security headers, vote tokens, rate limits, the signed-out question pool and the
token cache.
"""

import base64
import hashlib
import json
import time

import pytest
from fastapi.testclient import TestClient

import database
import main
import plans
import user_data
from database import UnsafeQueryError, get_db_connection, run_readonly_query, validate_select


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")  # CI has no Postgres

MARKER = "pytest-security: "

# ---------- Planner SQL ----------

BLOCKED = [
    "SELECT query_to_xml('select question from que'||'ry_logs', true, false, '')",
    "SELECT table_to_xml('schools', true, false, '')",
    "SELECT cursor_to_xmlschema('c', true, false, '')",
    "SELECT xpath('/a', '<a/>'::xml)",
    "SELECT * FROM pg_stat_activity",
    "SELECT name, setting FROM pg_settings",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT email FROM auth.users",
    'SELECT email FROM "auth".users',
    "SELECT name FROM storage.objects",
    "SELECT decrypted_secret FROM vault.decrypted_secrets",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM realtime.messages",
    "SELECT current_setting('app.user_id')",
    "SELECT set_config('role', 'postgres', true)",
    "SELECT lo_get(1234)",
    "SELECT * FROM dblink('host=x', 'select 1') AS t(a int)",
    "SELECT * FROM school_photos",
    "SELECT * FROM user_reviews",
    "SELECT * FROM query_logs",
]


@pytest.mark.parametrize("sql", BLOCKED)
def test_validate_select_blocks_other_schemas_and_sql_in_strings(sql):
    with pytest.raises(UnsafeQueryError):
        validate_select(sql)


@pytest.mark.parametrize("sql", [
    "SELECT name, completion_rate FROM schools WHERE state = 'CA' ORDER BY completion_rate DESC LIMIT 5",
    "WITH p AS (SELECT school_id FROM programs WHERE cip_code = '11.07') SELECT count(*) FROM p",
    "SELECT s.name, miles_between(s.latitude, s.longitude, 30.3, -97.7) AS distance_miles FROM schools s",
])
def test_validate_select_allows_normal_planner_queries(sql):
    assert validate_select(sql)


@needs_db
def test_planner_role_exists_and_reads_college_data():
    assert database.ensure_planner_role() is True
    assert database.planner_role_ready()
    rows = run_readonly_query("SELECT id, miles_between(latitude, longitude, 30.3, -97.7) AS m FROM schools "
                              "WHERE latitude IS NOT NULL LIMIT 3")
    assert len(rows) == 3 and rows[0]["m"] is not None


def _as_planner(sql: str):
    conn = get_db_connection()
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            cursor.execute(f"SET LOCAL ROLE {database.PLANNER_ROLE}")
            cursor.execute(sql)
            return cursor.fetchall()
    finally:
        conn.rollback()
        conn.close()


@needs_db
@pytest.mark.parametrize("table", ["query_logs", "feedback", "usage_tracking", "stripe_events", "user_plans",
                                   "user_notes", "user_reviews", "school_photos"])
def test_planner_role_cannot_read_app_tables(table):
    """Even a query that got past validate_select can't read logs, billing or user data."""
    database.ensure_planner_role()
    if not database.table_exists(table):
        pytest.skip(f"{table} not created yet")
    with pytest.raises(database.psycopg2.errors.InsufficientPrivilege):
        _as_planner(f"SELECT * FROM {table} LIMIT 1")


@needs_db
def test_planner_role_cannot_use_query_to_xml_to_read_logs():
    database.ensure_planner_role()
    with pytest.raises(database.psycopg2.errors.InsufficientPrivilege):
        _as_planner("SELECT query_to_xml('select question from query_logs', true, false, '')")


@needs_db
def test_planner_role_reads_data_tables():
    database.ensure_planner_role()
    assert _as_planner("SELECT count(*) FROM schools")[0][0] > 0
    assert _as_planner("SELECT count(*) FROM programs")[0][0] > 0


def test_app_tables_are_recognised():
    for name in ("user_favorites", "user_anything_new", "query_logs", "feedback", "usage_tracking",
                 "stripe_events", "school_photos", "review_reports", "account_deletion_requests"):
        assert database.is_app_table(name)
    for name in ("schools", "programs", "ipeds_costs", "school_deadlines", "zip_codes"):
        assert not database.is_app_table(name)


# ---------- Headers ----------

def test_content_security_policy_on_pages():
    client = TestClient(main.app)
    csp = client.get("/terms").headers["content-security-policy"]
    for part in ("default-src 'self'", "frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'",
                 "object-src 'none'", "https://upload.wikimedia.org", "https://cdn.jsdelivr.net"):
        assert part in csp
    assert "connect-src 'self' http" in csp


def test_supabase_origin_from_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://abcd.supabase.co/")
    assert main._supabase_origin() == "https://abcd.supabase.co"
    monkeypatch.delenv("SUPABASE_URL")
    assert main._supabase_origin() == "https://*.supabase.co"


# ---------- /ask, /feedback ----------

def _cleanup():
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute("DELETE FROM feedback WHERE question LIKE %s", (MARKER + "%",))
        cursor.execute("DELETE FROM query_logs WHERE question LIKE %s", (MARKER + "%",))
        cursor.execute("DELETE FROM usage_tracking WHERE user_id LIKE 'pytest-sec:%'")


@pytest.fixture
def client(monkeypatch):
    def fake_answer(question, history=None, summary_stats=None):
        return main.AskResponse(question=question, kind="result", response="UCLA's graduation rate is 93.0%."), \
            [{"id": 110662, "name": "UCLA"}], "SELECT completion_rate FROM schools"
    monkeypatch.setattr(main, "answer_question", fake_answer)
    monkeypatch.setattr(plans, "visitor_id", lambda ip: f"pytest-sec:visitor:{ip}")
    monkeypatch.setattr(plans, "GLOBAL_ANON_KEY", "pytest-sec:anon")
    monkeypatch.setattr(plans, "FREE_QUESTIONS_DAILY_CAP", 0)
    main.rate_limiter.clear()
    _cleanup()
    yield TestClient(main.app)
    main.rate_limiter.clear()
    _cleanup()


@needs_db
def test_feedback_requires_the_vote_token(client):
    data = client.post("/ask", json={"question": MARKER + "Q"}).json()
    assert data["vote_token"] == main.vote_token(data["log_id"])
    log_id = data["log_id"]
    assert client.post("/feedback", json={"log_id": log_id, "rating": "up"}).status_code == 403
    assert client.post("/feedback", json={"log_id": log_id, "rating": "up", "vote_token": "x" * 64}).status_code == 403
    other = main.vote_token(log_id + 1)
    assert client.post("/feedback", json={"log_id": log_id, "rating": "up", "vote_token": other}).status_code == 403
    ok = client.post("/feedback", json={"log_id": log_id, "rating": "up", "vote_token": data["vote_token"]})
    assert ok.json() == {"saved": True}


def test_vote_token_uses_feedback_secret(monkeypatch):
    monkeypatch.setenv("FEEDBACK_SECRET", "one")
    first = main.vote_token(5)
    monkeypatch.setenv("FEEDBACK_SECRET", "two")
    assert main.vote_token(5) != first


@needs_db
def test_signed_out_pool_asks_visitors_to_sign_in(client, monkeypatch):
    monkeypatch.setattr(plans, "ANON_QUESTIONS_DAILY_CAP", 2)
    for i in range(2):
        ip = f"10.0.0.{i}"
        data = client.post("/ask", json={"question": MARKER + "Q"}, headers={"x-forwarded-for": ip}).json()
        assert data["kind"] == "result"
    data = client.post("/ask", json={"question": MARKER + "Q"}, headers={"x-forwarded-for": "10.0.0.9"}).json()
    assert data["kind"] == "limit" and "Sign in (free)" in data["response"]
    assert data["usage"]["reason"] == "busy"  # the chat shows "Sign in to keep asking", not the Pro upsell
    assert plans.questions_today("pytest-sec:visitor:10.0.0.9") == 0  # refunded: it wasn't answered


@needs_db
def test_signed_in_users_skip_the_signed_out_pool(client, monkeypatch):
    monkeypatch.setattr(plans, "ANON_QUESTIONS_DAILY_CAP", 1)
    monkeypatch.setattr(main, "_optional_user_id", lambda authorization: "pytest-sec:user")
    for _ in range(3):
        assert client.post("/ask", json={"question": MARKER + "Q"}).json()["kind"] == "result"


@needs_db
def test_rate_limit_answers_429(client, monkeypatch):
    monkeypatch.setattr(main.rate_limiter, "limit", 3)
    headers = {"x-forwarded-for": "10.1.1.1"}
    codes = [client.get("/api/schools/basic?ids=110662", headers=headers).status_code for _ in range(5)]
    assert codes == [200] * 5  # not rate limited
    codes = [client.get("/api/school/110662", headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    response = client.post("/ask", json={"question": MARKER + "Q"}, headers=headers)
    assert response.status_code == 200  # a separate bucket per endpoint group
    assert client.get("/api/school/110662", headers={"x-forwarded-for": "10.1.1.2"}).status_code == 200
    assert "wait a minute" in client.get("/api/school/110662", headers=headers).json()["detail"]


def test_rate_limiter_window():
    limiter = main.RateLimiter(2, window=0.2)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    assert limiter.allow("b")
    time.sleep(0.25)
    assert limiter.allow("a")
    assert main.RateLimiter(0).allow("a")  # 0 = off


@needs_db
def test_questions_are_not_written_to_server_logs(client, caplog):
    caplog.set_level("INFO")
    client.post("/ask", json={"question": MARKER + "my secret question"})
    assert "my secret question" not in caplog.text


# ---------- /admin ----------

@needs_db
def test_admin_accepts_bearer_token(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    client = TestClient(main.app)
    assert client.get("/admin").status_code == 401
    assert client.get("/admin", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/admin", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/admin?token=s3cret").status_code == 401  # never from the URL
    bearer = {"Authorization": "Bearer s3cret"}
    done = client.post("/admin/deletion-requests/pytest-none", headers=bearer, follow_redirects=False)
    assert done.status_code == 303
    page = client.get("/admin", headers=bearer).text
    assert "s3cret" not in page  # the admin token is never written into the page or its form URLs


# ---------- Token cache ----------

def _jwt(exp: float) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp, "sub": "u"}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class _FakeResponse:
    status_code = 200

    def json(self):
        # Age confirmed: only those accounts are cached (see tests/test_age_cache.py).
        return {"id": "pytest-user", "email": "a@example.com",
                "user_metadata": {"age_confirmed_at": "2026-12-25T00:00:00Z", "age_group": "18_plus"}}


def test_token_cache_is_keyed_by_hash_and_respects_exp(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon")
    calls = []
    monkeypatch.setattr(user_data.requests, "get", lambda *a, **k: calls.append(1) or _FakeResponse())
    monkeypatch.setattr(user_data, "_token_cache", {})
    token = _jwt(time.time() + 60)
    assert user_data.get_user(token)["id"] == "pytest-user"
    assert user_data.get_user(token)["id"] == "pytest-user"
    assert len(calls) == 1  # cached
    assert token not in user_data._token_cache
    [(expires, _)] = user_data._token_cache.values()
    assert expires <= time.time() + 61  # the token's exp, not the 5-minute TTL

    expired = _jwt(time.time() - 5)
    for _ in range(2):  # refused locally from its own exp claim: never cached, and no call to Supabase
        with pytest.raises(user_data.AuthError):
            user_data.get_user(expired)
    assert len(calls) == 1

    assert user_data.token_expiry("not-a-jwt") is None
    user_data.get_user("not-a-jwt")  # no exp to read: the usual TTL
    expires, _ = user_data._token_cache[hashlib.sha256(b"not-a-jwt").hexdigest()]
    assert time.time() + 60 < expires <= time.time() + user_data.TOKEN_CACHE_SEC + 1
