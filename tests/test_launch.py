"""
Tests for the launch hardening: request limits, client IP, the site-wide free budget, the admin lock,
SEO pages, the 404 page, security headers and the connection pool. Claude is replaced by a fixed answer.

Run from the repo root:
    python -m pytest tests/test_launch.py -v
"""

import sys
from pathlib import Path

import psycopg2
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402
import main  # noqa: E402
import plans  # noqa: E402
from database import execute_sql, get_db_connection, run_readonly_query  # noqa: E402

MARKER = "[pytest] "
UCLA = 110662


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except psycopg2.Error:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")


def _cleanup():
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute("DELETE FROM query_logs WHERE question LIKE %s", (MARKER + "%",))
        cursor.execute("DELETE FROM usage_tracking WHERE user_id LIKE 'pytest:%'")


@pytest.fixture
def client(monkeypatch):
    def fake_answer(question, history=None, summary_stats=None):
        return main.AskResponse(question=question, kind="result", response="An answer."), [], "SELECT 1"
    monkeypatch.setattr(main, "answer_question", fake_answer)
    monkeypatch.setattr(plans, "visitor_id", lambda ip: "pytest:visitor")
    monkeypatch.setattr(plans, "GLOBAL_FREE_KEY", "pytest:global")
    plans.ensure_plan_tables()
    _cleanup()
    yield TestClient(main.app)
    _cleanup()


def test_question_length_is_capped(client):
    assert client.post("/ask", json={"question": "x" * 501}).status_code == 422


def test_site_wide_free_budget_stops_free_questions_and_refunds(client, monkeypatch):
    monkeypatch.setattr(plans, "FREE_QUESTIONS_DAILY_CAP", 2)
    kinds = [client.post("/ask", json={"question": MARKER + f"Question {i}"}).json() for i in range(3)]
    assert [k["kind"] for k in kinds] == ["result", "result", "limit"]
    assert "taking a short break until midnight Eastern" in kinds[2]["response"]
    assert kinds[2]["usage"]["reason"] == "busy"
    # The refused question doesn't use up the visitor's own daily allowance.
    assert plans.questions_today("pytest:visitor") == 2


def test_no_cap_by_default(client, monkeypatch):
    monkeypatch.setattr(plans, "FREE_QUESTIONS_DAILY_CAP", 0)
    assert plans.consume_free_budget() is True
    assert plans.questions_today("pytest:global") == 0


def test_client_ip_prefers_the_trusted_header(monkeypatch):
    class Req:
        def __init__(self, headers):
            self.headers = headers
            self.client = type("C", (), {"host": "10.0.0.1"})()
    spoofed = {"x-forwarded-for": "1.2.3.4, 9.9.9.9", "cf-connecting-ip": "9.9.9.9"}
    monkeypatch.setenv("CLIENT_IP_HEADER", "cf-connecting-ip")
    assert main._client_ip(Req(spoofed)) == "9.9.9.9"
    monkeypatch.delenv("CLIENT_IP_HEADER")
    assert main._client_ip(Req({})) == "10.0.0.1"


def test_admin_needs_a_token_when_reached_through_a_proxy(client, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    assert client.get("/admin", headers={"x-forwarded-for": "8.8.8.8"}).status_code == 401
    monkeypatch.setenv("ADMIN_TOKEN", "secret")
    assert client.get("/admin", headers={"Authorization": "Bearer wrong"}).status_code == 401
    proxied = {"x-forwarded-for": "8.8.8.8", "Authorization": "Bearer secret"}
    assert client.get("/admin", headers=proxied).status_code == 200


def test_school_page_has_school_title_and_description(client):
    page = client.get(f"/school/{UCLA}")
    assert page.status_code == 200 and page.url.path == f"/school/{UCLA}/university-of-california-los-angeles"
    assert "<title>University of California-Los Angeles (CA) · CollegeCopilot</title>" in page.text
    assert page.text.count('name="description"') == 1
    assert "University of California-Los Angeles" in page.text.split('id="school-name"')[1][:80]  # drawn on the server


def test_unknown_school_and_broken_links_get_the_404_page(client):
    page = client.get("/school/999999999", headers={"accept": "text/html"})
    assert page.status_code == 404 and "couldn't find that page" in page.text
    assert client.get("/no-such-page", headers={"accept": "text/html"}).status_code == 404
    api = client.get("/api/school/999999999", headers={"accept": "application/json"})
    assert api.status_code == 404 and api.json()["detail"]


def test_sitemap_and_robots(client):
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200 and sitemap.headers["content-type"].startswith("application/xml")
    assert "/sitemaps/pages.xml</loc>" in sitemap.text and "/sitemaps/schools-1.xml</loc>" in sitemap.text
    assert "/pricing</loc>" in client.get("/sitemaps/pages.xml").text
    assert f"/school/{UCLA}/university-of-california-los-angeles</loc>" in client.get("/sitemaps/schools-1.xml").text
    robots = client.get("/robots.txt").text
    assert "Disallow: /admin" in robots and "Sitemap: " in robots


def test_support_email_and_share_image_come_from_settings(client, monkeypatch):
    monkeypatch.setenv("SUPPORT_EMAIL", "help@example.org")
    monkeypatch.setattr(main, "_app_url", "https://cc.example.org")
    page = client.get("/privacy").text
    assert "help@example.org" in page and "support@collegecopilot.com" not in page
    assert 'content="https://cc.example.org/static/og-image.png"' in page


def test_landing_offers_a_support_email_only_when_one_is_set(client, monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    page = client.get("/").text
    assert "support@collegecopilot.com" not in page.split('id="faq"')[1].split("</section>")[0]
    assert "support-email" not in page
    monkeypatch.setenv("SUPPORT_EMAIL", "help@example.org")
    assert 'href="mailto:help@example.org"' in client.get("/").text


def test_shared_footer_offers_a_support_email_only_when_one_is_set(client, monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    for path in ("/", "/lists", "/compare", "/pricing", "/privacy"):
        footer = client.get(path).text.split('class="site-footer"')[1].split("</footer>")[0]
        assert "mailto:" not in footer and "support-email" not in footer, path
    monkeypatch.setenv("SUPPORT_EMAIL", "help@example.org")
    footer = client.get("/compare").text.split('class="site-footer"')[1].split("</footer>")[0]
    assert 'href="mailto:help@example.org"' in footer and "support@collegecopilot.com" not in footer
    monkeypatch.delenv("SUPPORT_EMAIL")
    assert '<meta name="support-email" content="">' in client.get("/pricing").text


def test_health_and_home_answer_head_requests(client, monkeypatch):
    assert client.head("/").status_code == 200
    assert client.head("/health").status_code == 200

    def broken(*args, **kwargs):
        raise psycopg2.OperationalError("down")
    monkeypatch.setattr(main, "execute_sql", broken)
    assert client.get("/health").status_code == 503


def test_security_headers_and_favicon(client):
    response = client.get("/terms")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/og-image.png").status_code == 200


def test_pooled_connections_are_reset_between_uses():
    run_readonly_query("SELECT 1")  # leaves a read-only connection behind before the reset
    conn = get_db_connection()
    try:
        assert conn.readonly is None
        with conn.cursor() as cursor:
            cursor.execute("SELECT set_config('app.user_id', 'someone', false)")  # session-level on purpose
    finally:
        conn.close()
    assert execute_sql("SELECT coalesce(current_setting('app.user_id', true), '') AS u")[0]["u"] == ""


def test_released_connection_cannot_be_used():
    conn = get_db_connection()
    conn.close()
    conn.close()  # closing twice is fine
    with pytest.raises(psycopg2.InterfaceError):
        conn.cursor()


def test_pool_replaces_a_dead_connection():
    conn = get_db_connection()
    raw = conn._conn
    conn.close()
    raw.close()  # e.g. the server dropped it while idle
    assert execute_sql("SELECT 1 AS one") == [{"one": 1}]
    database._pool.clear()
