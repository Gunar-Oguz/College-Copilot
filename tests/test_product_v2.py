"""
Product v2: feedback (button + "did this help you decide?"), privacy-friendly usage counts, the list health
check, federal oversight badges (with and without the federal tables) and shareable family reports.

Most tests run without PostgreSQL (DuckDB or mocks); the ones marked needs_db use the local database
(CI has none, so they skip there).
"""

import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import accounts
import admin_page
import analytics
import app_logs
import database
import family_report
import federal_oversight
import list_health
import main
import plans
import school_list
import site_feedback
import user_data
from conftest import UCLA, UW_MADISON, UW_SEATTLE, build_tiny_db
from database import get_db_connection
from clock import eastern_today  # noqa: E402
from pages import page_source  # noqa: E402

CONFIRMED = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")


def sql(statement: str, params: tuple = ()) -> list[tuple]:
    """Run one statement on a fresh connection (committed) and return its rows."""
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall() if cursor.description else []
    finally:
        conn.close()


# ---------- Feedback endpoint (no database: save is mocked) ----------

@pytest.fixture
def fb_client(monkeypatch):
    saved = []

    def fake_get_user(token):
        if token != "tok-teen":
            raise user_data.AuthError("Please sign in")
        return {"id": "user-teen", "email": "teen@example.com", "user_metadata": CONFIRMED}

    monkeypatch.setattr(user_data, "get_user", fake_get_user)
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    monkeypatch.setattr(site_feedback, "save", lambda kind, page, **kw: saved.append({"kind": kind, "page": page, **kw}) or 1)  # noqa: E501
    monkeypatch.setattr(plans, "consume_question", lambda key, limit: (True, 1))
    main.rate_limiter.clear()
    client = TestClient(main.app)
    client.saved = saved
    yield client
    main.rate_limiter.clear()


def post(client, body, **headers):
    return client.post("/api/feedback", json=body, headers=headers)


def test_visitors_must_give_an_age_group(fb_client):
    res = post(fb_client, {"trying": "find costs", "page": "/lists"})
    assert res.status_code == 400 and "age" in res.json()["detail"]
    assert fb_client.saved == []


def test_nothing_is_stored_from_under_13_visitors(fb_client):
    res = post(fb_client, {"trying": "homework", "happened": "my name is Sam", "email": "kid@example.com",
                           "age_group": "under_13", "page": "/chat"})
    assert res.status_code == 200 and res.json()["saved"] is False and "under 13" in res.json()["message"]
    assert fb_client.saved == []


def test_teen_visitors_cannot_leave_an_email_but_adults_can(fb_client):
    post(fb_client, {"trying": "a", "email": "teen@example.com", "age_group": "13_17", "page": "/"})
    post(fb_client, {"trying": "b", "email": "parent@example.com", "age_group": "18_plus", "page": "/"})
    assert [s["email"] for s in fb_client.saved] == [None, "parent@example.com"]
    assert all(s["signed_in"] is False for s in fb_client.saved)


def test_signed_in_users_can_leave_their_email_without_an_age_question(fb_client):
    res = post(fb_client, {"happened": "worked", "rating": 5, "email": "teen@example.com", "page": "/compare"},
               Authorization="Bearer tok-teen")
    assert res.status_code == 200
    assert fb_client.saved[0]["email"] == "teen@example.com" and fb_client.saved[0]["signed_in"] is True
    assert fb_client.saved[0]["rating"] == 5


def test_feedback_is_checked(fb_client):
    assert post(fb_client, {"age_group": "18_plus", "page": "/"}).status_code == 400  # empty
    assert post(fb_client, {"trying": "x", "age_group": "18_plus", "email": "nope"}).status_code == 400
    assert post(fb_client, {"trying": "x", "age_group": "18_plus", "rating": 9}).status_code == 422
    assert post(fb_client, {"trying": "x" * 2001, "age_group": "18_plus"}).status_code == 422
    assert fb_client.saved == []


def test_honeypot_and_other_sites_are_ignored(fb_client):
    assert post(fb_client, {"trying": "buy pills", "age_group": "18_plus", "website": "spam.example"}).json() == {"saved": True}  # noqa: E501
    assert fb_client.saved == []
    res = post(fb_client, {"trying": "x", "age_group": "18_plus"}, Origin="https://evil.example")
    assert res.status_code == 403 and fb_client.saved == []


def test_feedback_is_rate_limited(fb_client):
    codes = [post(fb_client, {"trying": f"t{i}", "age_group": "18_plus"}).status_code for i in range(7)]
    assert codes[:main.SITE_FEEDBACK_PER_MINUTE] == [200] * main.SITE_FEEDBACK_PER_MINUTE and codes[-1] == 429


def test_daily_cap_per_visitor(fb_client, monkeypatch):
    monkeypatch.setattr(plans, "consume_question", lambda key, limit: (False, limit))
    assert post(fb_client, {"trying": "x", "age_group": "18_plus"}).status_code == 429


def test_pages_are_stored_as_groups_never_ids_or_report_links(fb_client):
    post(fb_client, {"trying": "a", "age_group": "18_plus", "page": "/school/110662?tab=cost"})
    post(fb_client, {"trying": "b", "age_group": "18_plus", "page": "/report/AbCdEfGhIjKlMnOpQrStUvWxYz012345"})
    post(fb_client, {"trying": "c", "age_group": "18_plus", "page": "https://evil.example/x"})
    assert [(s["page"], s["school_id"]) for s in fb_client.saved] == [("/school", 110662), ("/report", None),
                                                                      ("/other", None)]


def test_decide_answers_need_a_real_answer_token(fb_client):
    bad = post(fb_client, {"kind": "decide", "helped": True, "log_id": 7, "vote_token": "forged"})
    assert bad.status_code == 403
    ok = post(fb_client, {"kind": "decide", "helped": False, "log_id": 7, "vote_token": main.vote_token(7),
                          "page": "/chat", "trying": "ignored", "email": "x@example.com", "age_group": "18_plus"})
    assert ok.status_code == 200
    row = fb_client.saved[-1]
    assert row["kind"] == "decide" and row["helped"] is False and row["query_log_id"] == 7
    assert row["trying"] is None and row["email"] is None  # a yes/no answer keeps nothing else
    assert post(fb_client, {"kind": "decide"}).status_code == 400


def test_feedback_text_is_cleaned_and_csv_is_spreadsheet_safe():
    assert site_feedback.clean_text("  hi\x00 there\x07 ") == "hi there"
    assert site_feedback.clean_text("   ") is None
    text = site_feedback.to_csv([{"created_at": None, "kind": "general", "page": "/", "trying": "=HYPERLINK(1)",
                                  "happened": "+1", "email": "@x", "signed_in": False}])
    assert "'=HYPERLINK(1)" in text and "'+1" in text and "'@x" in text


def test_admin_feedback_filters_are_whitelisted():
    f = site_feedback.filters_from({"fb_page": "/school", "fb_kind": "decide", "fb_from": "2026-12-01", "fb_to": "bad"})
    assert f == {"page": "/school", "kind": "decide", "from": date(2026, 12, 1), "to": None}
    assert site_feedback.filters_from({"fb_page": "'; drop table", "fb_kind": "x"})["page"] == ""


# ---------- Usage counts ----------

def test_page_groups_never_keep_ids_tokens_or_queries():
    assert analytics.page_group("/school/110662") == "/school"
    assert analytics.page_group("/report/secret-token-value") == "/report"
    assert analytics.page_group("/chat#saved") == "/saved"
    assert analytics.page_group("/lists?sat=1400") == "/lists"
    assert analytics.page_group("/") == "/"
    assert analytics.page_group("/wp-admin") == "/other"
    assert analytics.page_group("javascript:alert(1)") == "/other"


def test_counts_are_aggregates_kept_in_memory_until_flushed(monkeypatch):
    monkeypatch.setattr(analytics, "_pending", analytics.Counter())
    monkeypatch.setattr(analytics, "execute_sql", lambda sql, params=(): [])
    analytics.count("page_view", "/lists")
    analytics.count("page_view", "/lists")
    analytics.count("list_built", "/lists")
    analytics.count("made_up_event", "/lists")  # ignored
    analytics.count("page_view", "/school/123")  # not a group: stored without a page
    today = eastern_today()  # the same Eastern day the limits use
    assert analytics.pending() == {(today, "page_view", "/lists"): 2, (today, "list_built", "/lists"): 1,
                                   (today, "page_view", ""): 1}
    summary = analytics.summary(days=3)
    assert summary["totals"]["page_view"] == 3 and summary["totals"]["list_built"] == 1
    assert dict(summary["pages"])["/lists"] == 2 and len(summary["days"]) == 3


def test_page_view_endpoint(monkeypatch):
    counted = []
    monkeypatch.setattr(analytics, "count", lambda event, page="": counted.append((event, page)))
    main.rate_limiter.clear()
    res = TestClient(main.app).post("/api/pv", json={"page": "/school/110662"})
    assert res.status_code == 204 and counted == [("page_view", "/school")]


@needs_db
def test_flush_adds_to_the_daily_table(monkeypatch):
    analytics.ensure_tables()
    monkeypatch.setattr(analytics, "_pending", analytics.Counter())
    sql("DELETE FROM daily_metrics WHERE event = 'feedback_sent' AND page = '/terms'")
    analytics.count("feedback_sent", "/terms")
    analytics.count("feedback_sent", "/terms")
    assert analytics.flush() == 1
    analytics.count("feedback_sent", "/terms")
    analytics.flush()
    assert sql("SELECT count FROM daily_metrics WHERE event = 'feedback_sent' AND page = '/terms' "
               f"AND day = '{eastern_today().isoformat()}'") == [(3,)]  # the Eastern day, not the server's
    columns = {r[0] for r in sql("SELECT column_name FROM information_schema.columns WHERE table_name = 'daily_metrics'")}  # noqa: E501
    assert columns == {"day", "event", "page", "count"}  # nothing personal
    sql("DELETE FROM daily_metrics WHERE event = 'feedback_sent' AND page = '/terms'")


@needs_db
def test_feedback_rows_filters_and_retention():
    site_feedback.ensure_tables()
    sql("DELETE FROM site_feedback WHERE trying LIKE 'pytest-v2%%'")
    new_id = site_feedback.save("general", "/compare", trying="pytest-v2 new", rating=4)
    site_feedback.save("decide", "/chat", helped=True, trying="pytest-v2 decide")
    sql("INSERT INTO site_feedback (kind, page, trying, created_at) VALUES "
        "('general', '/compare', 'pytest-v2 old', NOW() - INTERVAL '91 days')")
    found = site_feedback.rows({"page": "/compare", "kind": "general", "from": date.today(), "to": date.today()})
    assert [r["id"] for r in found if (r["trying"] or "").startswith("pytest-v2")] == [new_id]
    assert "/compare" in site_feedback.pages()
    assert site_feedback.stats({"page": "/compare"})["general"] >= 2
    sql(site_feedback.RETENTION_SQL)
    left = [r[0] for r in sql("SELECT trying FROM site_feedback WHERE trying LIKE 'pytest-v2%%' ORDER BY trying")]
    assert left == ["pytest-v2 decide", "pytest-v2 new"]
    columns = {r[0] for r in sql("SELECT column_name FROM information_schema.columns WHERE table_name = 'site_feedback'")}  # noqa: E501
    assert not columns & {"user_id", "ip", "ip_hash", "user_agent"}
    sql("DELETE FROM site_feedback WHERE trying LIKE 'pytest-v2%%'")


def test_new_app_tables_are_hidden_from_the_planner():
    for table in ("site_feedback", "daily_metrics", "shared_reports"):
        assert database.is_app_table(table)
        with pytest.raises(ValueError):
            database.validate_select(f"SELECT * FROM {table}")


# ---------- Admin ----------

BASE_STATS = {"totals": {"today": 0, "all_time": 0, "avg_ms": None, "avg_ms_today": None, "unanswered": 0, "errors": 0},
              "votes": {"up": 0, "down": 0}, "thumbs_down": [], "common": [], "recent": []}


def test_admin_page_shows_feedback_usage_and_csv_link():
    from datetime import datetime
    usage = {"days": [{"day": date(2026, 12, 26), **{e: 2 for e in analytics.EVENTS}}],
             "totals": {e: 2 for e in analytics.EVENTS}, "pages": [("/lists", 2)], "labels": analytics.EVENTS}
    stats = {**BASE_STATS, "usage": usage, "feedback_pages": ["/lists"],
             "feedback_filters": {"page": "/lists", "kind": "", "from": date(2026, 12, 1), "to": None},
             "site_feedback_stats": {"general": 1, "decided_yes": 3, "decided_no": 1, "avg_rating": 4.0},
             "site_feedback": [{"created_at": datetime(2026, 12, 26, 9, 0), "kind": "general", "page": "/lists",
                                "school_id": None, "trying": "<script>x</script>", "happened": "slow", "rating": 2,
                                "helped": None, "email": "p@example.com", "signed_in": False}]}
    page = admin_page.render(stats, "csrf", True)
    assert 'id="feedback"' in page and 'id="usage"' in page and "Download CSV" in page
    assert "/admin/feedback.csv?fb_page=/lists&amp;fb_from=2026-12-01" in page
    assert "&lt;script&gt;x&lt;/script&gt;" in page and "<script>x" not in page
    assert "75% yes" in page and "Lists built" in page and "Poor" in page
    assert admin_page.render(dict(BASE_STATS))  # older stats without the new keys still render


@pytest.fixture
def admin_client(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "pytest-admin-secret")
    monkeypatch.setattr(app_logs, "admin_stats", lambda: dict(BASE_STATS))
    monkeypatch.setattr(user_data, "reviews_for_moderation", lambda: [])
    monkeypatch.setattr(accounts, "pending_deletion_requests", lambda: [])
    monkeypatch.setattr(site_feedback, "rows", lambda filters=None, limit=200: [
        {"created_at": None, "kind": "general", "page": filters.get("page") or "/", "school_id": None,
         "trying": "t", "happened": "h", "rating": 3, "helped": None, "email": None, "signed_in": True}])
    monkeypatch.setattr(site_feedback, "stats", lambda filters=None: {"general": 1, "decided_yes": 0, "decided_no": 0,
                                                                      "avg_rating": 3})
    monkeypatch.setattr(site_feedback, "pages", lambda: ["/"])
    monkeypatch.setattr(analytics, "summary", lambda days=14: None)
    main.rate_limiter.clear()
    return TestClient(main.app, base_url="https://testserver")


def test_feedback_csv_needs_admin_and_follows_filters(admin_client):
    assert admin_client.get("/admin/feedback.csv").status_code == 401
    res = admin_client.get("/admin/feedback.csv?fb_page=/school", headers={"Authorization": "Bearer pytest-admin-secret"})  # noqa: E501
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    assert res.headers["cache-control"] == "no-store"
    assert res.text.splitlines()[0].startswith("created_at,kind,page") and ",/school," in res.text
    page = admin_client.get("/admin?fb_page=/school", headers={"Authorization": "Bearer pytest-admin-secret"})
    assert "Product feedback" in page.text and 'value="/school" selected' in page.text


# ---------- Federal oversight: absent and present ----------

def _with_list_tables(path):
    """The tiny test database plus the admissions columns the list builder reads."""
    import duckdb

    build_tiny_db(path)
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE ipeds_admissions (school_id INTEGER, sat_reading_25th INTEGER, sat_reading_75th INTEGER, "  # noqa: E501
                 "sat_math_25th INTEGER, sat_math_75th INTEGER, act_composite_25th INTEGER, act_composite_75th INTEGER, "  # noqa: E501
                 "test_score_policy VARCHAR)")
    conn.execute("INSERT INTO ipeds_admissions VALUES (?, 650, 760, 650, 790, 29, 35, 'Considered but not required')",
                 (UCLA,))
    conn.execute("ALTER TABLE ipeds_profile ADD COLUMN open_admission BOOLEAN")
    conn.close()
    return path


def _use(monkeypatch, path):
    monkeypatch.setenv("DB_BACKEND", "duckdb")
    monkeypatch.setenv("DUCKDB_PATH", str(path))
    database.use_duckdb(None, None)


@pytest.fixture(scope="module")
def plain_db_file(tmp_path_factory):
    return _with_list_tables(tmp_path_factory.mktemp("plain") / "plain.duckdb")


@pytest.fixture
def no_federal_db(plain_db_file, monkeypatch):
    _use(monkeypatch, plain_db_file)
    yield plain_db_file
    database.use_duckdb(None, None)


@pytest.fixture(scope="module")
def federal_db_file(tmp_path_factory):
    import duckdb

    path = _with_list_tables(tmp_path_factory.mktemp("federal") / "federal.duckdb")
    conn = duckdb.connect(str(path))
    conn.execute("CREATE TABLE heightened_cash_monitoring (school_id INTEGER, opeid VARCHAR, fsa_institution_name VARCHAR, "  # noqa: E501
                 "shared_with_main_campus BOOLEAN, monitoring_level VARCHAR, reason VARCHAR, institution_type VARCHAR, "
                 "as_of_date DATE)")
    conn.execute("INSERT INTO heightened_cash_monitoring VALUES (?, '00100200', 'UW', false, 'HCM1', "
                 "'Compliance Audit Late or Missing', 'Public', '2026-09-01')", (UW_SEATTLE,))
    conn.execute("CREATE TABLE financial_responsibility_scores (school_id INTEGER, opeid VARCHAR, "
                 "fsa_institution_name VARCHAR, shared_with_main_campus BOOLEAN, institution_type VARCHAR, "
                 "composite_score DOUBLE, fiscal_year_end DATE, financial_responsibility VARCHAR, "
                 "composite_score_2021_22 DOUBLE, composite_score_2020_21 DOUBLE)")
    conn.executemany("INSERT INTO financial_responsibility_scores VALUES (?, 'x', 'x', false, 'Non Profit', ?, "
                     "'2023-06-30', 'x', NULL, NULL)", [(UW_MADISON, 0.4), (UCLA, 2.5)])
    conn.execute("CREATE TABLE closed_schools (school_id INTEGER, opeid VARCHAR, is_main_campus BOOLEAN, closed_date DATE, "  # noqa: E501
                 "school_name VARCHAR, still_listed_in_schools BOOLEAN)")
    conn.executemany("INSERT INTO closed_schools VALUES (?, 'x', true, ?, 'x', true)",
                     [(UW_MADISON, "2025-05-01"), (UW_MADISON, "2026-03-01")])
    conn.executemany("INSERT INTO data_sources VALUES (?, ?, 'https://example.org', ?, 1, 1)", [
        ("financial_responsibility_scores", "FSA", "2022-23"), ("closed_schools", "FSA", "report of 2026-12-20")])
    conn.execute("CREATE TABLE school_deadlines (unitid INTEGER, deadline_type VARCHAR, deadline_date DATE, notes VARCHAR, "  # noqa: E501
                 "source_url VARCHAR, cycle VARCHAR)")
    soon = date.today() + timedelta(days=20)
    conn.executemany("INSERT INTO school_deadlines VALUES (?, ?, ?, NULL, NULL, 'Fall 2027')", [
        (UCLA, "Regular Decision", soon), (UW_SEATTLE, "Regular Decision", soon + timedelta(days=2)),
        (UW_MADISON, "Early Action", soon + timedelta(days=5)), (UCLA, "Old", date.today() - timedelta(days=30))])
    conn.close()
    return path


@pytest.fixture
def federal_db(federal_db_file, monkeypatch):
    _use(monkeypatch, federal_db_file)
    yield
    database.use_duckdb(None, None)


def test_oversight_skips_gracefully_without_the_federal_tables(no_federal_db):
    assert federal_oversight.available() == {t: False for t in federal_oversight.TABLES}
    assert federal_oversight.oversight([UCLA, UW_MADISON]) == {}
    health = list_health.check([{"id": UCLA, "name": "UCLA"}], {})
    assert not any(f["code"] in ("hcm", "frs_fail", "closed") for f in health["flags"])
    assert any("cash monitoring" in s for s in health["skipped"])
    assert any("closed-school" in s for s in health["skipped"])


def test_oversight_badges_from_the_federal_tables(federal_db):
    badges = federal_oversight.oversight([UCLA, UW_SEATTLE, UW_MADISON])
    assert UCLA not in badges  # a passing score (2.5) is not a badge
    hcm = badges[UW_SEATTLE][0]
    assert hcm["code"] == "hcm" and "HCM1" in hcm["label"] and "Sep 1, 2026" in hcm["text"]
    assert "not a closure" in hcm["text"] and hcm["url"].startswith("https://studentaid.gov")
    codes = [b["code"] for b in badges[UW_MADISON]]
    assert codes == ["closed", "frs_fail"]
    closed = badges[UW_MADISON][0]
    assert "Mar 1, 2026" in closed["text"]  # the most recent closure only
    frs = badges[UW_MADISON][1]
    assert "0.4" in frs["text"] and "2022-23" in frs["text"] and frs["year"] == "2022-23"


def test_zone_scores_are_information_not_warnings():
    badge = federal_oversight.frs_badge({"composite_score": 1.2, "fiscal_year_end": "2023-06-30"}, "2022-23")
    assert badge["code"] == "frs_zone" and badge["level"] == "info"
    assert federal_oversight.frs_badge({"composite_score": 1.5}, "2022-23") is None
    assert federal_oversight.frs_badge({"composite_score": None}, "2022-23") is None
    branch = federal_oversight.closed_badge({"closed_date": "2026-01-05", "is_main_campus": False}, None)
    assert "campus location" in branch["text"]


def test_profile_and_compare_carry_oversight(federal_db):
    from school_profile import compare_schools
    result = compare_schools([UCLA, UW_MADISON])
    by_id = {s["id"]: s for s in result["schools"]}
    assert by_id[UCLA]["oversight"] == [] and [b["code"] for b in by_id[UW_MADISON]["oversight"]] == ["closed", "frs_fail"]  # noqa: E501
    assert {c["source"] for c in result["oversight_checked"]} == {s["source"] for s in federal_oversight.SOURCES.values()}  # noqa: E501


def test_compare_without_federal_tables_still_works(no_federal_db):
    from school_profile import compare_schools
    result = compare_schools([UCLA, UW_MADISON])
    assert all(s["oversight"] == [] for s in result["schools"]) and result["oversight_checked"] == []


# ---------- List health check rules ----------

def S(i, name, category=None, price=None):
    return {"id": i, "name": name, "category": category, "net_price": price}


def test_no_school_fits_the_budget(no_federal_db):
    flags = list_health.cost_flags([S(1, "A", price=30000), S(2, "B", price=25000)], {"budget": 20000,
                                                                                       "family_income": 60000})
    assert flags[0]["code"] == "none_affordable" and flags[0]["level"] == "warning"
    assert "$25,000 at B" in flags[0]["detail"] and "College Scorecard" in flags[0]["source"]
    assert flags[0]["year"] == "2024-25"


def test_some_schools_over_budget_and_no_budget():
    flags = list_health.cost_flags([S(1, "A", price=30000), S(2, "B", price=15000)], {"budget": 20000})
    assert flags[0]["code"] == "over_budget" and flags[0]["level"] == "caution" and "1 of 2" in flags[0]["title"]
    assert list_health.cost_flags([S(1, "A", price=30000)], {}) == []


def test_balance_flags():
    all_reach = list_health.balance_flags([S(1, "A", "reach"), S(2, "B", "reach")])
    assert [f["code"] for f in all_reach] == ["all_reach"]
    no_safety = list_health.balance_flags([S(1, "A", "reach"), S(2, "B", "match")])
    assert [f["code"] for f in no_safety] == ["no_safety"]
    no_match = list_health.balance_flags([S(1, "A", "reach"), S(2, "B", "safety")])
    assert [f["code"] for f in no_match] == ["no_match"]
    assert list_health.balance_flags([S(1, "A", "reach"), S(2, "B", "match"), S(3, "C", "safety")]) == []
    # One reach is not "no problems" (docs/INSPECTION.md M6): a one-school list is flagged too.
    assert [f["code"] for f in list_health.balance_flags([S(1, "A", "reach")])] == ["all_reach"]
    assert list_health.balance_flags([{"id": 1, "name": "A"}]) == []  # nothing placed: nothing to balance
    short = list_health.short_list_flags([S(1, "A", "reach")])
    assert short[0]["code"] == "short_list" and short[0]["level"] == "caution"
    assert list_health.short_list_flags([S(i, "A", "match") for i in range(6)]) == []


def test_bunched_deadlines_and_full_check(federal_db):
    schools = [S(UCLA, "UCLA", "reach", 9000), S(UW_SEATTLE, "UW", "match", 8000), S(UW_MADISON, "UW-Madison", "safety", 12000)]  # noqa: E501
    health = list_health.check(schools, {"budget": 10000})
    codes = [f["code"] for f in health["flags"]]
    assert "deadlines_bunched" in codes and "over_budget" in codes
    assert {"hcm", "frs_fail", "closed"} <= set(codes)
    assert [f["level"] for f in health["flags"]] == sorted((f["level"] for f in health["flags"]),
                                                          key=list_health.LEVEL_ORDER.get)
    bunched = next(f for f in health["flags"] if f["code"] == "deadlines_bunched")
    assert "3 deadlines" in bunched["title"] and bunched["year"] == "Fall 2027"
    # "between Jan 1 and Jan 4" (never "between ... to ..."), or "on Jan 1" for a single day
    assert re.search(r"deadlines (between \w{3} \d+ and \w{3} \d+|on \w{3} \d+)\.", bunched["detail"])
    assert " to " not in bunched["detail"].split(". ")[0]
    assert "federal cash monitoring" in health["checked"] and health["skipped"] == []
    assert all(f["source"] for f in health["flags"])


def test_deadlines_outside_one_week_are_fine(federal_db):
    later = date.today() + timedelta(days=400)  # every stored deadline is before this
    assert list_health.deadline_flags([S(UCLA, "UCLA"), S(UW_SEATTLE, "UW"), S(UW_MADISON, "M")], later) == []


# ---------- School list endpoint carries the health check ----------

@pytest.fixture
def list_client(no_federal_db, monkeypatch):
    def fake_get_user(token):
        if token != "tok":
            raise user_data.AuthError("Please sign in")
        return {"id": "user-1", "email": "x@example.com", "user_metadata": CONFIRMED}

    monkeypatch.setattr(user_data, "get_user", fake_get_user)
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    monkeypatch.setattr(plans, "is_pro", lambda user_id: False)
    return TestClient(main.app)


def test_school_list_response_includes_the_health_check(list_client):
    body = list_client.post("/me/school-list", json={"sat": 1300}, headers={"Authorization": "Bearer tok"}).json()
    assert set(body["health"]) >= {"flags", "checked", "skipped", "summary"}
    assert "home_state_used" in body


def test_saved_schools_health_uses_the_saved_profile(list_client, monkeypatch):
    import pro_features
    monkeypatch.setattr(user_data, "list_favorite_ids", lambda user_id: [UCLA, UW_SEATTLE])
    monkeypatch.setattr(pro_features, "get_profile", lambda user_id: {"budget": 5000, "family_income": 60000})
    body = list_client.get("/me/list-health", headers={"Authorization": "Bearer tok"}).json()
    assert [s["id"] for s in body["schools"]] == [UCLA, UW_SEATTLE]
    assert body["health"]["flags"][0]["code"] == "none_affordable"
    assert body["profile_used"] == {"budget": True, "family_income": True, "scores": False}
    assert list_client.get("/me/list-health").status_code == 401


def test_schools_for_ids_keeps_order_and_places_each_school(no_federal_db):
    items = school_list.schools_for_ids([UW_SEATTLE, UCLA, 999999], {"family_income": 60000, "home_state": "CA"})
    assert [s["id"] for s in items] == [UW_SEATTLE, UCLA]
    assert items[1]["category"] == "reach" and items[1]["net_price"] == 9000
    assert items[1]["net_price_basis"] == "income"
    # Without a home state a public is priced as out of state (LIST_METHOD.md 2.1): never the cheaper in-state figure.
    unknown_state = school_list.schools_for_ids([UCLA], {"family_income": 60000})[0]
    assert unknown_state["net_price"] > 9000 and unknown_state["net_price_is_estimate"]


# ---------- Family reports ----------

def test_report_payload_is_minimal_and_checked():
    p = family_report.clean_payload({"school_ids": [3, "3", 4], "categories": {"3": "reach", "4": "nope", "9": "match"},
                                     "family_income": 60000, "budget": -5, "home_state": "oh", "name": "Sam",
                                     "email": "kid@example.com"})
    assert p == {"school_ids": [3, 4], "categories": {"3": "reach"}, "family_income": 60000, "budget": None,
                 "home_state": "OH", "sat": None, "act": None, "source": "list"}
    with pytest.raises(ValueError):
        family_report.clean_payload({"school_ids": []})
    assert len(family_report.clean_payload({"school_ids": list(range(1, 100))})["school_ids"]) == family_report.MAX_SCHOOLS  # noqa: E501


def test_report_page_rejects_bad_tokens_without_a_lookup(monkeypatch):
    monkeypatch.setattr(family_report, "find", lambda token: pytest.fail("looked up a malformed token"))
    main.rate_limiter.clear()
    res = TestClient(main.app).get("/report/short", headers={"accept": "text/html"})
    assert res.status_code == 404 and "expired or was turned off" in res.text
    assert res.headers["cache-control"] == "no-store" and "noindex" in res.headers["x-robots-tag"]
    assert res.headers["referrer-policy"] == "no-referrer"


def test_report_renders_sources_years_and_bracket_not_income(federal_db):
    payload = family_report.clean_payload({"school_ids": [UCLA, UW_MADISON], "categories": {str(UCLA): "reach"},
                                           "family_income": 61234, "budget": 10000})
    data = family_report.build(payload)
    html_text = family_report.render(data, date(2026, 12, 26), date(2027, 1, 25))
    assert "$48,001-$75,000" in html_text and "61234" not in html_text and "61,234" not in html_text
    assert "College Scorecard 2024-25" in html_text and "List health check" in html_text
    assert "Listed as closed" in html_text and "studentaid.gov" in html_text
    assert "Fall 2027" in html_text and "Print or save as PDF" in html_text
    schools_part = html_text[html_text.index('id="schools-title"'):]
    assert schools_part.index("University of California-Los Angeles") < schools_part.index("University of Wisconsin-Madison")  # noqa: E501


@pytest.fixture
def report_db():
    family_report.ensure_tables()
    users = ("pytest-report-a", "pytest-report-b")
    for user in users:
        family_report.delete_for_user(user)
    yield users
    for user in users:
        family_report.delete_for_user(user)


@needs_db
def test_report_links_store_only_a_hash_expire_and_can_be_revoked(report_db, monkeypatch):
    user_a, user_b = report_db
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", "r" * 40)
    created = family_report.create(user_a, {"school_ids": [UCLA], "family_income": 50000})
    token = created["token"]
    assert len(token) >= 32
    raw = family_report._run("SELECT token_hash, payload FROM shared_reports WHERE id = %s", (created["id"],))[0]
    assert raw["token_hash"] != token and token not in raw["payload"] and "50000" not in raw["payload"]
    assert raw["payload"].startswith("enc:v1:")
    found = family_report.find(token)
    assert found["payload"]["school_ids"] == [UCLA] and found["payload"]["family_income"] == 50000
    assert family_report.find(token + "x") is None
    assert not family_report.revoke(user_b, created["id"])  # someone else can't turn it off
    assert [r["id"] for r in family_report.list_for_user(user_a)] == [created["id"]]
    assert family_report.revoke(user_a, created["id"]) and family_report.find(token) is None
    expired = family_report.create(user_a, {"school_ids": [UCLA]}, days=-1)
    assert family_report.find(expired["token"]) is None and family_report.list_for_user(user_a) == []
    sql(family_report.RETENTION_SQL)
    assert not family_report._run("SELECT 1 FROM shared_reports WHERE id = %s", (expired["id"],))


@needs_db
def test_report_endpoints_end_to_end(report_db, monkeypatch):
    user_a, _ = report_db
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    monkeypatch.setattr(user_data, "get_user", lambda token: {"id": user_a, "email": "a@example.com",
                                                              "user_metadata": CONFIRMED})
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    main.rate_limiter.clear()
    client = TestClient(main.app)
    auth = {"Authorization": "Bearer t"}
    ids = [r["id"] for r in database.execute_sql(
        "SELECT id FROM schools WHERE year = (SELECT max(year) FROM schools) AND admission_rate IS NOT NULL "
        "ORDER BY id LIMIT 2")]
    made = client.post("/me/reports", json={"school_ids": ids, "categories": {str(ids[0]): "match"},
                                            "family_income": 90000}, headers=auth).json()
    token = made["url"].rsplit("/report/", 1)[1]
    assert made["school_count"] == 2 and "90000" not in made["url"] and "a@example.com" not in made["url"]
    page = client.get(f"/report/{token}")
    assert page.status_code == 200 and "Family college report" in page.text and "$75,001-$110,000" in page.text
    assert page.headers["cache-control"] == "no-store" and "a@example.com" not in page.text
    assert [r["id"] for r in client.get("/me/reports", headers=auth).json()["reports"]] == [made["id"]]
    assert client.delete(f"/me/reports/{made['id']}", headers=auth).json() == {"revoked": True}
    assert client.get(f"/report/{token}").status_code == 404
    assert client.post("/me/reports", json={"school_ids": []}, headers=auth).status_code == 400


@needs_db
def test_deleting_the_account_deletes_its_reports(report_db):
    user_a, _ = report_db
    created = family_report.create(user_a, {"school_ids": [UCLA]})
    accounts.ensure_account_tables()
    accounts.delete_app_data(user_a)
    assert family_report.find(created["token"]) is None


# ---------- Pages ----------

def test_every_page_offers_feedback():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "frontend"
    footer = (root / "partials" / "site-footer.html").read_text()
    assert "data-feedback" in footer and "/static/product.js" in footer
    chat = page_source("chat.html")
    assert "data-feedback" in chat and "/static/product.js" in chat and "decidePrompt" in chat
    for page in ("landing.html", "lists.html", "compare.html", "pricing.html", "privacy.html", "terms.html",
                 "school.html", "404.html", "report.html"):
        assert "<!--#include site-footer-->" in (root / page).read_text(), page
    js = (root / "static" / "product.js").read_text()
    for hook in ("Did this answer help you decide?", "under_13", "/api/feedback", "/me/reports", "/api/pv"):
        assert hook in js


def test_product_files_use_tokens_only():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "frontend" / "static"
    for name in ("product.css", "report.css"):
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", (root / name).read_text()), name
    for name in ("product.js", "product.css", "report.css"):
        assert "//cdn" not in (root / name).read_text() and "googleapis" not in (root / name).read_text()
