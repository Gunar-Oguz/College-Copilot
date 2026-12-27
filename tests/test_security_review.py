"""
Pre-launch security review (2026-12-27, docs/SECURITY.md "Pre-launch security review"): one test per fix.
"""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import accounts
import database
import main
import monitoring
import plans
import user_data
from pages import page_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ADULT = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "18_plus"}
TEEN = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}


def _db_ready() -> bool:
    try:
        accounts.ensure_account_tables()
        database.execute_sql("SELECT minor_seen FROM user_activity LIMIT 1")
        return True
    except Exception:  # noqa: BLE001 - no PostgreSQL here (CI)
        return False


needs_db = pytest.mark.skipif(not _db_ready(), reason="Postgres with app tables not available")


# ---------- Planner SQL: every app table is refused by validate_select, not only by the planner role ----------

@pytest.mark.parametrize("table", sorted(database.APP_TABLES))
def test_validate_select_refuses_every_app_table(table):
    with pytest.raises(database.UnsafeQueryError):
        database.validate_select(f"SELECT * FROM {table}")
    with pytest.raises(database.UnsafeQueryError):
        database.validate_select(f'SELECT s.name FROM schools s JOIN public."{table.upper()}" t ON true')


def test_the_three_limit_tables_were_the_gap_and_are_closed():
    for table in ("usage_monthly", "ai_usage_daily", "answer_cache"):
        with pytest.raises(database.UnsafeQueryError):
            database.validate_select(f"WITH x AS (SELECT * FROM {table}) SELECT * FROM x")


def test_validate_select_still_allows_college_questions():
    sql = "SELECT name, admission_rate FROM schools WHERE state = 'CA' ORDER BY admission_rate LIMIT 5"
    assert database.validate_select(sql) == sql


# ---------- Minors: a teen can't become an adult by editing their own Supabase metadata ----------

def _as_user(monkeypatch, user_id, meta):
    monkeypatch.setattr(user_data, "get_user", lambda token: {"id": user_id, "user_metadata": dict(meta)})


def test_is_adult_needs_the_answer_and_no_earlier_teen_answer(monkeypatch):
    _as_user(monkeypatch, "pytest-sec-adult", ADULT)
    monkeypatch.setattr(accounts, "was_minor", lambda uid: False)
    assert main._is_adult("Bearer t") is True
    monkeypatch.setattr(accounts, "was_minor", lambda uid: True)
    assert main._is_adult("Bearer t") is False
    _as_user(monkeypatch, "pytest-sec-adult", TEEN)
    monkeypatch.setattr(accounts, "was_minor", lambda uid: False)
    assert main._is_adult("Bearer t") is False


@needs_db
def test_teen_who_switches_to_18_plus_still_cannot_buy_or_open_the_workspace(monkeypatch):
    from fastapi.testclient import TestClient

    uid = "pytest-sec-teen"
    plans.execute_write("DELETE FROM user_activity WHERE user_id = %s", (uid,))
    accounts._minors_noted.discard(uid)
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    try:
        _as_user(monkeypatch, uid, TEEN)
        main._user_id("Bearer t")  # any signed-in request records the teen answer on the server
        assert accounts.was_minor(uid)
        accounts._minors_noted.discard(uid)  # a fresh process reads it back from the database
        assert accounts.was_minor(uid)

        _as_user(monkeypatch, uid, ADULT)  # supabase.auth.updateUser({data: {age_group: "18_plus"}})
        assert main._is_adult("Bearer t") is False
        client = TestClient(main.app)
        checkout = client.post("/api/create-checkout-session", json={"plan": "professional"},
                               headers={"Authorization": "Bearer t"})
        assert checkout.status_code == 403 and checkout.json()["detail"]["minor"] is True
        trial = client.post("/me/workspace/trial", headers={"Authorization": "Bearer t"})
        assert trial.status_code == 403
    finally:
        plans.execute_write("DELETE FROM user_activity WHERE user_id = %s", (uid,))
        accounts._minors_noted.discard(uid)


@needs_db
def test_nothing_is_recorded_for_under_13_or_adults(monkeypatch):
    for uid, meta in (("pytest-sec-u13", {"age_confirmed_at": "x", "age_group": "under_13"}),
                      ("pytest-sec-18", ADULT)):
        plans.execute_write("DELETE FROM user_activity WHERE user_id = %s", (uid,))
        accounts.note_age_group(uid, meta)
        assert not database.execute_sql("SELECT 1 FROM user_activity WHERE user_id = %s", (uid,))


# ---------- Client IP: the visitor-controlled left end of X-Forwarded-For is never used ----------

def _req(headers, host="10.0.0.1"):
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=host))


def test_client_ip_ignores_a_spoofed_x_forwarded_for(monkeypatch):
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    # The visitor sent "X-Forwarded-For: 1.2.3.4"; our proxy appended the address it really saw.
    assert main._client_ip(_req({"x-forwarded-for": "1.2.3.4, 203.0.113.7"})) == "203.0.113.7"
    assert main._client_ip(_req({"x-forwarded-for": "203.0.113.7"})) == "203.0.113.7"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")  # two proxies (e.g. CDN then load balancer)
    assert main._client_ip(_req({"x-forwarded-for": "1.2.3.4, 203.0.113.7, 10.9.9.9"})) == "203.0.113.7"
    assert main._client_ip(_req({})) == "10.0.0.1"


def test_rotating_spoofed_headers_does_not_give_new_visitor_keys(monkeypatch):
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)
    keys = {plans.visitor_id(main._client_ip(_req({"x-forwarded-for": f"7.7.7.{i}, 198.51.100.4"})))
            for i in range(20)}
    assert len(keys) == 1


def test_trusted_header_wins_and_takes_its_first_value(monkeypatch):
    monkeypatch.setenv("CLIENT_IP_HEADER", "cf-connecting-ip")
    req = _req({"cf-connecting-ip": "198.51.100.4", "x-forwarded-for": "1.2.3.4, 9.9.9.9"})
    assert main._client_ip(req) == "198.51.100.4"


# ---------- Stripe: ?sync=true is rate limited before Stripe is called ----------

def test_subscription_sync_is_rate_limited_before_calling_stripe(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "_optional_user_id", lambda authorization: "pytest-sec-sync")
    monkeypatch.setattr(main.billing, "sync_from_stripe", lambda uid: calls.append(uid) or {})

    def limited(http, group, scale=1):
        raise HTTPException(status_code=429, detail=main.RATE_LIMIT_MESSAGE)

    monkeypatch.setattr(main, "_rate_limit", limited)
    with pytest.raises(HTTPException) as caught:
        main.subscription(_req({}), sync=True, authorization="Bearer t")
    assert caught.value.status_code == 429 and calls == []


# ---------- Production copy: app tables can't be dropped by the data copy ----------

def test_copy_script_excludes_every_app_table_and_future_user_tables():
    script = (ROOT / "scripts" / "copy_to_production.sh").read_text()
    listed = set(re.search(r"APP_TABLES=\(([^)]*)\)", script).group(1).split())
    # school_photos is a cache of public Wikimedia photo links (no personal data), copied with the data on purpose.
    assert database.APP_TABLES - {"school_photos"} <= listed
    created = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)",
                             "".join(p.read_text() for p in (ROOT / "backend").glob("*.py"))))
    app_created = {t for t in created if database.is_app_table(t)} - {"school_photos"}
    assert app_created <= listed, app_created - listed
    assert '"user_*"' in script and '"*report*"' in script
    assert 'APP_TABLE_PATTERNS[@]' in script


# ---------- Sentry: family report links never reach error reports ----------

def test_sentry_drops_report_tokens():
    token = "AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    event = {"request": {"url": f"https://collegecopilot.onrender.com/report/{token}?x=1", "headers": {}},
             "transaction": f"/report/{token}", "message": f"failed on /report/{token}",
             "exception": {"values": [{"value": f"GET /report/{token} broke"}]}}
    cleaned = monitoring.scrub_event(event)
    assert token not in str(cleaned)
    assert cleaned["request"]["url"].endswith("/report/[token]")


# ---------- Sign-in tokens: refused locally when Supabase would refuse them anyway ----------

def test_oversized_tokens_are_refused_without_a_network_call(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon")
    monkeypatch.setattr(user_data.requests, "get", lambda *a, **k: pytest.fail("no network call expected"))
    with pytest.raises(user_data.AuthError):
        user_data.get_user("x" * (user_data.MAX_TOKEN_CHARS + 1))


# ---------- Account deletion: the feedback counter goes too ----------

@needs_db
def test_account_deletion_removes_the_feedback_counter():
    uid = "pytest-sec-delete"
    plans.consume_question(f"feedback:{uid}", 30)
    accounts.delete_app_data(uid)
    assert not database.execute_sql("SELECT 1 FROM usage_tracking WHERE user_id = %s", (f"feedback:{uid}",))


# ---------- Dependencies: no pinned version with a known vulnerability (pip-audit 2026-12-27) ----------

def test_vulnerable_versions_are_not_pinned():
    pins = dict(line.split("==") for line in (ROOT / "backend" / "requirements.txt").read_text().splitlines()
                if "==" in line and not line.startswith("#"))
    def version(name):
        return tuple(int(p) for p in pins[name].split("."))
    assert version("starlette") >= (1, 3, 1)
    assert version("anyio") >= (4, 14, 2)
    assert version("certifi") >= (2026, 10, 18)
    assert version("requests") >= (2, 33, 0)


# ---------- Browser: escaping and link checks ----------

def test_html_escapers_also_escape_single_quotes():
    assert "&#39;" in (ROOT / "frontend" / "static" / "auth.js").read_text()
    assert "&#39;" in (ROOT / "frontend" / "static" / "product.js").read_text()


def test_links_from_data_are_checked():
    chat = page_source("chat.html")
    assert 'data.link?.url?.startsWith("/")' not in chat  # "//evil.example" also starts with "/"
    assert "/^\\/(?!\\/)/.test(data.link?.url" in chat
    school = page_source("school.html")
    assert "/^https?:\\/\\//i.test(d.source_url" in school


def test_every_table_the_app_creates_is_an_app_table():
    """A table created at runtime by an app module holds app state (user rows, counters, logs): the planner must not
    read it and copy_to_production.sh must never drop and replace it with the local copy. plan_interest and
    founding_subscribers (release v5) were missing from both lists. Data tables built by loaders are exempt."""
    backend = Path(__file__).resolve().parents[1] / "backend"
    data_tables = {"zip_codes", "data_sources", "federal_oversight", "school_photos"}
    script = (backend.parent / "scripts" / "copy_to_production.sh").read_text()
    listed = set(re.search(r"APP_TABLES=\(([^)]*)\)", script).group(1).split())
    for path in backend.glob("*.py"):
        if path.name.startswith("load_") or path.name in ("federal_schema.py", "source_data.py"):
            continue
        for table in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", path.read_text()):
            if table in data_tables:
                continue
            assert database.is_app_table(table), f"{path.name}: {table} is not in database.APP_TABLES"
            assert table in listed or table.startswith("user_") or "report" in table, \
                f"{path.name}: {table} missing from APP_TABLES in copy_to_production.sh"
