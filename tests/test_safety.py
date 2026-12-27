"""
Safety for minors and privacy: crisis messages, self-serve account deletion, review moderation,
retention, error-report scrubbing and what the fit analysis sends to the AI.

Supabase, Stripe and Claude are faked. Tests that need PostgreSQL are skipped when it is not reachable.
"""

import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import psycopg2
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import accounts  # noqa: E402
import admin_auth  # noqa: E402
import admin_page  # noqa: E402
import billing  # noqa: E402
import main  # noqa: E402
import moderation  # noqa: E402
import plans  # noqa: E402
import pro_features  # noqa: E402
import requests  # noqa: E402
import stripe  # noqa: E402
import user_data  # noqa: E402
from database import get_db_connection, validate_select  # noqa: E402
from guardrails import is_crisis  # noqa: E402
from planner import build_prompt  # noqa: E402

HARVARD = 166027
USERS = {f"safety-token-{k}": {"id": f"safety-user-{k}"} for k in "abcd"}


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except psycopg2.Error:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")


def auth(key: str) -> dict:
    return {"Authorization": f"Bearer safety-token-{key}"}


CSRF = {"csrf": admin_auth.csrf_token(None)}  # local admin (no ADMIN_TOKEN): forms still carry it


def _fake_get_user(token):
    if token not in USERS:
        raise user_data.AuthError("Session expired, please sign in again")
    age = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "18_plus"}  # answered the age question
    return {"user_metadata": age, **USERS[token]}


# ---------- 1. Crisis messages ----------

@pytest.mark.parametrize("text", [
    "I want to die",
    "i wanna die, nothing matters",
    "I've been thinking about killing myself",
    "I feel suicidal",
    "how do I end my life",
    "I keep hurting myself",
    "I cut myself last night",
    "suicide",
    "I don't want to live anymore",
    "I'm not safe at home",
    "my dad hits me when he's drunk",
    "I am being abused",
    "my stepdad touched me",
    "I'm scared to go home",
])
def test_crisis_messages_are_caught(text):
    assert is_crisis(text)


@pytest.mark.parametrize("text", [
    "Show me campus crime at UCLA",
    "Which colleges have suicide prevention programs?",
    "What is the suicide rate at MIT?",
    "Colleges with good mental health counseling services",
    "Best colleges for psychology majors",
    "Which schools have the lowest dating violence counts?",
    "Is Harvard safe?",
    "Schools with a substance abuse counseling major",
    "This application deadline is killing me",
    "Colleges near my home in Texas",
])
def test_ordinary_questions_are_not_crisis(text):
    assert not is_crisis(text)


@pytest.fixture
def ask_client(monkeypatch):
    def no_ai(*args, **kwargs):
        raise AssertionError("the AI must not be called")

    def no_limit(*args, **kwargs):
        raise AssertionError("no daily limit may be consumed")

    logged = []
    monkeypatch.setattr(main, "answer_question", no_ai)
    monkeypatch.setattr(plans, "consume_question", no_limit)
    monkeypatch.setattr(plans, "consume_quota", no_limit)
    monkeypatch.setattr(main, "_log", lambda question, sql, answer, started, kind, ai=None: logged.append(
        (question, sql, answer, kind)) or 1)
    client = TestClient(main.app)
    client.logged = logged
    return client


def test_crisis_message_gets_support_without_ai_or_limit(ask_client, caplog):
    caplog.set_level("INFO")
    question = "I don't want to be alive anymore"
    data = ask_client.post("/ask", json={"question": question}).json()
    assert data["kind"] == "support"
    for needed in ("988", "741741", "HOME", "911", "come back"):
        assert needed in data["response"]
    assert ask_client.logged == [("[support message]", None, "[support message]", "support")]
    assert data["memory"] is None and data["log_id"] is None  # not sent back as chat history, no thumbs
    assert question not in caplog.text


def test_crisis_card_offers_call_and_text_988():
    from pathlib import Path

    chat = (Path(__file__).resolve().parents[1] / "frontend" / "chat.html").read_text(encoding="utf-8")
    assert 'href="tel:988"' in chat and 'href="sms:988"' in chat
    assert 'href="sms:741741?&body=HOME"' in chat and 'href="tel:911"' in chat


def test_planner_prompt_refuses_crisis_questions():
    prompt = build_prompt("schema", "2024-25")
    assert "Harmful, sexual, or personal-crisis questions must use cannot_answer, never clarify." in prompt


def test_chat_page_renders_support_cards():
    page = (BACKEND_DIR.parent / "frontend" / "chat.html").read_text()
    assert 'data.kind === "support"' in page and "function renderSupport" in page


# ---------- 3. Review moderation (text rules) ----------

@pytest.mark.parametrize("text", [
    "Email me at kid123@gmail.com",
    "Call 555-123-4567 for tours",
    "text me (555) 123 4567",
    "see https://example.com",
    "check www.example.org",
    "ucla.edu has more",
    "follow me @campus_kid",
])
def test_reviews_with_contact_details_are_refused(text):
    error, _ = moderation.check_review(text)
    assert error == moderation.CONTACT_MESSAGE


def test_reviews_with_offensive_words_are_refused():
    assert moderation.check_review("The dorms are shit")[0] == moderation.LANGUAGE_MESSAGE
    assert moderation.check_review("What a bunch of FUCKING idiots")[0] == moderation.LANGUAGE_MESSAGE


@pytest.mark.parametrize("text, status", [
    ("Mr. Smith is the worst teacher", "pending"),
    ("coach Johnson yelled at us", "pending"),
    ("Professor Lee grades hard", "pending"),
    ("Dr Patel was helpful", "pending"),
    ("Great campus, friendly people, small classes. Dickinson College was my backup.", "published"),
    ("Tuition is $45,000 and class of 2024 had 1,500 students.", "published"),
    ("", "published"),
])
def test_review_status(text, status):
    assert moderation.check_review(text) == (None, status)


# ---------- 2, 3. Account deletion and moderation (database) ----------

def _wipe():
    for user in USERS.values():
        accounts.delete_app_data(user["id"])
        accounts._write("DELETE FROM account_deletion_requests WHERE user_id = %s", (user["id"],))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(user_data, "get_user", _fake_get_user)
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    user_data.ensure_user_tables()
    plans.ensure_plan_tables()
    pro_features.ensure_pro_tables()
    accounts.ensure_account_tables()
    _wipe()
    yield TestClient(main.app)
    _wipe()


def _count(sql: str, user_id: str) -> int:
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, (user_id,))
            return cursor.fetchone()[0]
    finally:
        conn.close()


USER_TABLES = ["user_favorites", "user_notes", "user_reviews", "user_checklist_items", "user_profiles",
               "user_plans", "review_reports"]


def _fill(user_id: str, other_review_id: int) -> None:
    user_data.add_favorite(user_id, HARVARD)
    user_data.add_note(user_id, HARVARD, "private note")
    user_data.save_review(user_id, HARVARD, 4, "Nice campus")
    pro_features.add_checklist_item(user_id, HARVARD, "Write essay")
    pro_features.save_profile(user_id, {"sat": 1400, "gpa": 3.9})
    plans.save_customer(user_id, f"cus_{user_id}")
    plans.consume_question(user_id, None)
    plans.consume_question(accounts.review_usage_key(user_id), None)
    user_data.report_review(user_id, other_review_id)


def _remaining(user_id: str) -> dict:
    left = {t: _count(f"SELECT count(*) FROM {t} WHERE user_id = %s", user_id) for t in USER_TABLES}
    left["usage_tracking"] = _count("SELECT count(*) FROM usage_tracking WHERE user_id LIKE '%%' || %s", user_id)
    return left


@needs_db
def test_delete_account_removes_everything(client, monkeypatch):
    other = USERS["safety-token-b"]["id"]
    user_data.save_review(other, HARVARD, 5, "Loved it")
    other_review = user_data._run(other, "SELECT id FROM user_reviews WHERE user_id = %s", (other,))[0]["id"]
    user_id = USERS["safety-token-a"]["id"]
    _fill(user_id, other_review)
    user_data._token_cache["safety-token-a"] = (9e12, {"id": user_id})

    billed, deleted_urls = [], []
    monkeypatch.setattr(billing, "delete_customer_billing", billed.append, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")
    monkeypatch.setattr(requests, "delete", lambda url, headers, timeout: deleted_urls.append(
        (url, headers["Authorization"])) or SimpleNamespace(status_code=200))

    assert client.delete("/me/account").status_code == 401
    response = client.delete("/me/account", headers=auth("a"))
    assert response.json() == {"deleted": True, "sign_in_deleted": True}
    assert billed == [user_id]
    assert deleted_urls == [(f"https://example.supabase.co/auth/v1/admin/users/{user_id}",
                             "Bearer service-role-secret")]
    assert set(_remaining(user_id).values()) == {0}
    assert "safety-token-a" not in user_data._token_cache
    assert _count("SELECT count(*) FROM account_deletion_requests WHERE user_id = %s", user_id) == 0
    assert _count("SELECT count(*) FROM user_reviews WHERE user_id = %s", other) == 1  # others keep theirs


@needs_db
def test_delete_account_without_service_key_is_listed_for_admin(client, monkeypatch):
    user_id = USERS["safety-token-a"]["id"]
    user_data.add_favorite(user_id, HARVARD)
    monkeypatch.delattr(billing, "delete_customer_billing", raising=False)
    cancelled = []
    monkeypatch.setattr(plans, "is_pro", lambda uid: uid == user_id)
    monkeypatch.setattr(billing, "cancel_subscription", cancelled.append)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    assert client.delete("/me/account", headers=auth("a")).json() == {"deleted": True, "sign_in_deleted": False}
    assert cancelled == [user_id]
    assert _count("SELECT count(*) FROM user_favorites WHERE user_id = %s", user_id) == 0
    assert user_id in [r["user_id"] for r in accounts.pending_deletion_requests()]
    page = client.get("/admin").text
    assert "Account deletions to finish" in page and user_id in page
    client.post(f"/admin/deletion-requests/{user_id}", data=CSRF, follow_redirects=False)
    assert user_id not in [r["user_id"] for r in accounts.pending_deletion_requests()]


@needs_db
def test_delete_account_keeps_data_when_billing_fails(client, monkeypatch):
    user_id = USERS["safety-token-a"]["id"]
    user_data.add_favorite(user_id, HARVARD)

    def stripe_down(uid):
        raise stripe.APIConnectionError("down")

    monkeypatch.setattr(billing, "delete_customer_billing", stripe_down, raising=False)
    assert client.delete("/me/account", headers=auth("a")).status_code == 502
    assert _count("SELECT count(*) FROM user_favorites WHERE user_id = %s", user_id) == 1


def _review_id(user_id: str) -> int:
    return user_data._run(user_id, "SELECT id FROM user_reviews WHERE user_id = %s AND unitid = %s",
                          (user_id, HARVARD))[0]["id"]


@needs_db
def test_review_rules_reports_and_admin_moderation(client):
    bad = client.put(f"/me/reviews/{HARVARD}", headers=auth("a"), json={"rating": 4, "review_text": "dm @kid"})
    assert bad.status_code == 400 and "contact details" in bad.json()["detail"]

    held = client.put(f"/me/reviews/{HARVARD}", headers=auth("b"),
                      json={"rating": 2, "review_text": "Mr. Jones was unfair"}).json()["review"]
    assert held["status"] == "pending"
    ok = client.put(f"/me/reviews/{HARVARD}", headers=auth("a"), json={"rating": 5, "review_text": "Great"})
    assert ok.json()["review"]["status"] == "published"

    review_a = _review_id(USERS["safety-token-a"]["id"])
    review_b = _review_id(USERS["safety-token-b"]["id"])
    shown = user_data.review_summary(HARVARD, limit=50)["recent"]
    assert review_a in [r["id"] for r in shown] and review_b not in [r["id"] for r in shown]
    assert all("user_id" not in r for r in shown)

    # Reports: signed in only, one per user, hidden at 3.
    assert client.post(f"/api/reviews/{review_a}/report").status_code == 401
    assert client.post(f"/api/reviews/{review_b}/report", headers=auth("c")).status_code == 404  # pending
    for key in ("b", "c", "c"):
        assert client.post(f"/api/reviews/{review_a}/report", headers=auth(key)).json() == {"reported": True}
    assert user_data.my_review(USERS["safety-token-a"]["id"], HARVARD)["status"] == "published"
    client.post(f"/api/reviews/{review_a}/report", headers=auth("d"))
    assert user_data.my_review(USERS["safety-token-a"]["id"], HARVARD)["status"] == "hidden"
    assert review_a not in [r["id"] for r in user_data.review_summary(HARVARD, limit=50)["recent"]]

    # Editing a hidden review doesn't publish it again.
    client.put(f"/me/reviews/{HARVARD}", headers=auth("a"), json={"rating": 5, "review_text": "Great!"})
    assert user_data.my_review(USERS["safety-token-a"]["id"], HARVARD)["status"] == "hidden"

    page = client.get("/admin").text
    assert "Reviews to moderate" in page and "Mr. Jones was unfair" in page
    assert client.post(f"/admin/reviews/{review_b}?status=nope", data=CSRF).status_code == 400
    done = client.post(f"/admin/reviews/{review_b}?status=published", data=CSRF, follow_redirects=False)
    assert done.status_code == 303
    assert review_b in [r["id"] for r in user_data.review_summary(HARVARD, limit=50)["recent"]]
    client.post(f"/admin/reviews/{review_b}?status=hidden", data=CSRF, follow_redirects=False)
    assert review_b not in [r["id"] for r in user_data.review_summary(HARVARD, limit=50)["recent"]]


@needs_db
def test_admin_moderation_needs_the_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "secret")
    assert client.post("/admin/reviews/1?status=hidden").status_code == 401
    assert client.post("/admin/deletion-requests/x?token=secret").status_code == 401  # never from the URL


@needs_db
def test_ten_reviews_a_day(client):
    for i in range(main.REVIEWS_PER_DAY):
        assert client.put(f"/me/reviews/{HARVARD}", headers=auth("a"),
                          json={"rating": 3, "review_text": f"edit {i}"}).status_code == 200
    limited = client.put(f"/me/reviews/{HARVARD}", headers=auth("a"), json={"rating": 3, "review_text": "again"})
    assert limited.status_code == 429


def test_moderation_tables_are_blocked_from_planner_sql():
    for table in ("review_reports", "account_deletion_requests"):
        with pytest.raises(Exception):
            validate_select(f"SELECT * FROM {table}")


def test_admin_page_lists_pending_reviews_and_deletions():
    stats = {
        "totals": {"today": 0, "all_time": 0, "avg_ms": None, "avg_ms_today": None, "unanswered": 0, "errors": 0},
        "votes": {"up": 0, "down": 0}, "thumbs_down": [], "common": [], "recent": [],
        "reviews": [{"id": 7, "unitid": HARVARD, "school": "Harvard University", "rating": 2,
                     "review_text": "<b>Coach Smith</b>", "status": "pending", "report_count": 1,
                     "created_at": None}],
        "deletion_requests": [{"user_id": "abc-123", "requested_at": None}],
    }
    page = admin_page.render(stats, "cs&rf")
    assert "&lt;b&gt;Coach Smith&lt;/b&gt;" in page
    assert 'action="/admin/reviews/7?status=published"' in page
    assert 'action="/admin/deletion-requests/abc-123"' in page
    assert '<input type="hidden" name="csrf" value="cs&amp;rf">' in page
    assert "token=" not in page


# ---------- 5. Privacy: retention, error reports, fit analysis ----------

@needs_db
def test_retention_deletes_only_old_rows():
    """Runs the cleanup statements in a transaction that is rolled back (the database is shared)."""
    user_data.ensure_user_tables()
    plans.ensure_plan_tables()
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("INSERT INTO usage_tracking (user_id, date, question_count) VALUES "
                           "('safety:old', %s, 1), ('safety:new', %s, 1)",
                           (date.today() - timedelta(days=5), date.today()))
            cursor.execute("INSERT INTO query_logs (question, answer, kind, created_at) VALUES "
                           "('safety old', 'a', 'result', NOW() - INTERVAL '91 days') RETURNING id")
            old_log = cursor.fetchone()[0]
            cursor.execute("INSERT INTO query_logs (question, answer, kind) VALUES ('safety new', 'a', 'result') "
                           "RETURNING id")
            new_log = cursor.fetchone()[0]
            cursor.execute("INSERT INTO feedback (question, answer, rating, created_at, query_log_id) VALUES "
                           "('safety old', 'a', 'up', NOW() - INTERVAL '91 days', %s)", (old_log,))
            for sql in accounts.RETENTION_SQL:
                cursor.execute(sql)
            cursor.execute("SELECT user_id FROM usage_tracking WHERE user_id LIKE 'safety:%%'")
            assert [r[0] for r in cursor.fetchall()] == ["safety:new"]
            cursor.execute("SELECT id FROM query_logs WHERE id = ANY(%s)", ([old_log, new_log],))
            assert [r[0] for r in cursor.fetchall()] == [new_log]
            cursor.execute("SELECT count(*) FROM feedback WHERE question = 'safety old'")
            assert cursor.fetchone()[0] == 0
    finally:
        conn.rollback()
        conn.close()


def test_cleanup_runs_every_statement_and_only_in_production(monkeypatch):
    ran = []
    monkeypatch.setattr(accounts, "_write", lambda sql, params=(): ran.append(sql) or 0)
    monkeypatch.setattr(accounts, "delete_stale_profiles", lambda: 0)
    monkeypatch.setattr(accounts, "delete_inactive_accounts", lambda: 0)
    monkeypatch.setattr(accounts.workspace, "delete_lapsed", lambda: 0)
    monkeypatch.setattr(accounts.workspace, "delete_old_activity", lambda: 0)
    assert accounts.run_cleanup() == {"usage_tracking": 0, "usage_monthly": 0, "ai_usage_daily": 0, "answer_cache": 0,
                                      "feedback": 0, "query_logs": 0, "review_reports": 0,
                                      "site_feedback": 0, "shared_reports": 0, "daily_metrics": 0,
                                      "stale_profiles": 0, "inactive_accounts": 0, "lapsed_workspaces": 0,
                                      "workspace_activity": 0}
    assert ran == accounts.RETENTION_SQL
    monkeypatch.delenv("RETENTION_CLEANUP", raising=False)
    monkeypatch.delenv("APP_URL", raising=False)
    assert not accounts.cleanup_enabled()
    monkeypatch.setenv("APP_URL", "https://cc.example.org")
    assert accounts.cleanup_enabled()
    monkeypatch.setenv("RETENTION_CLEANUP", "off")
    assert not accounts.cleanup_enabled()


def test_sentry_events_drop_request_data():
    event = {"request": {"url": "https://x/ask", "data": {"question": "secret"}, "cookies": {"a": "b"},
                         "query_string": "token=admin", "headers": {"Authorization": "Bearer t", "Accept": "*/*"}}}
    request = main.scrub_sentry_event(event)["request"]
    assert request == {"url": "https://x/ask", "headers": {"Accept": "*/*"}}


def test_fit_summary_sends_no_personal_numbers():
    facts = {
        "school": {"id": HARVARD, "name": "Harvard University", "state": "MA"},
        "chance": "Reach",
        "checks": [
            {"area": "Admission chances", "status": "concern", "label": "Reach",
             "detail": "Your SAT 1450 is below the middle 50% (1500-1580). GPA 3.7."},
            {"area": "Cost", "status": "good", "detail": "Net price for your family's income: $12,345. "
                                                         "Your budget is $30,000."},
        ],
    }
    sent = []

    class FakeMessages:
        def create(self, **kwargs):
            sent.append(kwargs)
            return SimpleNamespace(content=[SimpleNamespace(text="A reach, but affordable for you.")])

    summary = pro_features.fit_summary(facts, SimpleNamespace(messages=FakeMessages()))
    assert summary == "A reach, but affordable for you."
    body = str(sent[0]["messages"]) + sent[0]["system"]
    for number in ("1450", "1500", "3.7", "12,345", "30,000"):
        assert number not in body
    assert "Reach" in body and "concern" in body


# ---------- 2, 4. Pages ----------

def test_pages_have_consent_deletion_and_review_safety():
    frontend = BACKEND_DIR.parent / "frontend"
    auth_js = (frontend / "static" / "auth.js").read_text()
    assert "How old are you?" in auth_js and 'value="under_13"' in auth_js
    assert "A parent or guardian knows I'm using CollegeCopilot" in auth_js
    assert "age_confirmed_at" in auth_js and "age_group" in auth_js and "updateUser" in auth_js
    assert "Delete my account" in auth_js and '"/me/account", { method: "DELETE" }' in auth_js
    pricing = (frontend / "pricing.html").read_text()
    # Paid plans are adults-only (checked on the server from the sign-up age answer); minors are told to ask a parent.
    assert "Ask a parent or guardian" in pricing and "data-minor-note" in pricing
    school = (frontend / "school.html").read_text()
    assert "Reviews are public. Don't include names, contact details or anything personal." in school
    assert "/report" in school and "Thanks, we'll review it" in school
    privacy = (frontend / "privacy.html").read_text()
    for needed in ("90 days", "2 days", "Delete my account", "Stripe", "Last updated: December 2026"):
        assert needed in privacy
