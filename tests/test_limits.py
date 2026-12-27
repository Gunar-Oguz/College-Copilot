"""
Plan limits, burst limits, the AI spend hard stop, the answer cache, cost tracking, bot protection, Sentry
scrubbing, /health/deep, plain-English summaries and the reply to personal details (branch reliability-limits).

Most tests mock the database calls; the ones marked needs_db use local PostgreSQL and clean up after themselves.
"""

from datetime import date, datetime, timezone
from types import SimpleNamespace

import psycopg2
import pytest
from fastapi.testclient import TestClient

import ai_costs
import answer_cache
import answering
import billing
import bot_check
import counters
import main
import monitoring
import personal_details
import plans
from database import execute_sql


def _db_ready() -> bool:
    try:
        execute_sql("SELECT 1 AS ok")
        return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_ready(), reason="PostgreSQL not available")


# ---------- Plans, days and messages ----------

def test_plan_limits_match_the_owner_decision():
    assert plans.question_limits("visitor") == {"daily": 3, "monthly": None}
    assert plans.question_limits("free") == {"daily": 10, "monthly": 150}
    assert plans.question_limits("pro") == {"daily": 60, "monthly": 800}
    assert plans.question_limits("professional") == {"daily": 200, "monthly": 2000}
    assert plans.question_limits("unknown") == plans.question_limits("free")
    assert plans.LAUNCH_FREE_QUESTIONS_DAILY_CAP == 150 and plans.LAUNCH_ANON_QUESTIONS_DAILY_CAP == 40


def test_days_reset_at_midnight_eastern():
    # 03:30 UTC on Dec 27 is still Dec 26 in New York (UTC-5); 05:30 UTC is Dec 27.
    assert plans.usage_day(datetime(2026, 12, 27, 3, 30, tzinfo=timezone.utc)) == date(2026, 12, 26)
    assert plans.usage_day(datetime(2026, 12, 27, 5, 30, tzinfo=timezone.utc)) == date(2026, 12, 27)
    winter = plans.next_daily_reset(datetime(2026, 12, 27, 3, 30, tzinfo=timezone.utc))
    assert winter.astimezone(timezone.utc) == datetime(2026, 12, 27, 5, 0, tzinfo=timezone.utc)
    summer = plans.next_daily_reset(datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc))
    assert summer.astimezone(timezone.utc) == datetime(2026, 7, 2, 4, 0, tzinfo=timezone.utc)  # EDT, UTC-4
    assert plans.month_start(date(2026, 12, 26)) == date(2026, 12, 1)
    assert plans.next_month_start(date(2026, 12, 26)) == date(2027, 1, 1)


@pytest.mark.parametrize("reason,plan,expect", [
    ("daily", "visitor", "Create a free account"),
    ("daily", "free", "today's 10 free questions"),
    ("monthly", "free", "this month's 150 free questions"),
    ("daily", "pro", "fair-use limit of 60 questions"),
    ("monthly", "professional", "fair-use limit of 2,000 questions"),
    ("anon_pool", "visitor", "Sign in (free)"),
    ("free_pool", "free", "short break until midnight Eastern"),
    ("burst", "pro", "wait a minute"),
    ("paused", "professional", "paused"),
])
def test_limit_messages_are_kind_and_plan_specific(reason, plan, expect):
    text = plans.limit_message(reason, plan, support_email="help@example.org")
    assert expect in text
    assert "Deep" not in text and "UTC" not in text and "unlimited" not in text.lower()


def test_paid_limit_messages_offer_help():
    assert "help@example.org" in plans.limit_message("daily", "pro", support_email="help@example.org")
    assert "bigger caseload" in plans.limit_message("daily", "professional")


def test_professional_price_maps_to_the_professional_plan(monkeypatch):
    def sub(price_id, lookup=None):
        return {"items": {"data": [{"price": {"id": price_id, "lookup_key": lookup}}]}}
    monkeypatch.setenv("STRIPE_PROFESSIONAL_PRICE_IDS", "price_prof_m, price_prof_y")
    assert billing.paid_plan_for(sub("price_prof_y")) == "professional"
    assert billing.paid_plan_for(sub("price_x", "collegecopilot_professional_monthly")) == "professional"
    assert billing.paid_plan_for(sub("price_pro")) == "pro"
    assert billing.paid_plan_for({}) == "pro"


def test_catalog_lists_every_plan_with_monthly_limits():
    catalog = plans.plan_catalog()
    assert set(catalog) == {"visitor", "free", "pro", "professional"}
    assert catalog["free"]["monthly_questions"] == 150 and catalog["pro"]["daily_questions"] == 60
    assert catalog["professional"]["compare_schools"] == plans.PRO_COMPARE_SCHOOLS


@needs_db
def test_quota_counts_daily_and_monthly_and_refunds(monkeypatch):
    plans.ensure_plan_tables()
    key = "pytest-quota-user"

    def clean():
        plans.execute_write("DELETE FROM usage_tracking WHERE user_id = %s", (key,))
        plans.execute_write("DELETE FROM usage_monthly WHERE user_id = %s", (key,))
    clean()
    try:
        monkeypatch.setitem(plans.QUESTION_LIMITS, "free", {"daily": 5, "monthly": 2})
        first, second = plans.consume_quota(key, "free"), plans.consume_quota(key, "free")
        assert first.allowed and second.allowed and second.used_month == 2
        third = plans.consume_quota(key, "free")
        assert not third.allowed and third.reason == "monthly"
        assert plans.questions_today(key) == 2  # the refused question's daily count was given back
        plans.refund_quota(key, "free")
        assert plans.questions_today(key) == 1 and plans.questions_this_month(key) == 1
        monkeypatch.setitem(plans.QUESTION_LIMITS, "free", {"daily": 1, "monthly": 100})
        assert plans.consume_quota(key, "free").reason == "daily"
    finally:
        clean()


@needs_db
def test_professional_subscription_is_a_paid_plan():
    plans.ensure_plan_tables()
    uid = "pytest-professional-user"
    try:
        plans.save_subscription(uid, None, "sub_pytest_prof", "active", None, False, paid_plan="professional")
        assert plans.get_plan(uid)["plan"] == "professional" and plans.is_pro(uid)
        assert plans.plan_name(uid) == "professional" and plans.limits_for(uid)["daily_questions"] == 200
        plans.save_subscription(uid, None, "sub_pytest_prof", "canceled", None, False, paid_plan="professional")
        assert plans.plan_name(uid) == "free"
    finally:
        plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (uid,))


# ---------- /ask with the database mocked ----------

class FakeQuota:
    def __init__(self):
        self.consumed, self.refunded = [], []

    def consume(self, key, plan):
        self.consumed.append((key, plan))
        return plans.Quota(True, None, len(self.consumed), len(self.consumed))

    def refund(self, key, plan):
        self.refunded.append((key, plan))


@pytest.fixture
def ask(monkeypatch):
    quota, logged, recorded, calls = FakeQuota(), [], [], []

    def fake_answer(question, history=None, summary_stats=None):
        calls.append(question)
        if summary_stats is not None:
            summary_stats.update(model="claude-haiku-5-5", plan_usage={"input_tokens": 1000, "output_tokens": 200},
                                 usage={"input_tokens": 500, "output_tokens": 100})
        return main.AskResponse(question=question, kind="result", response="UCLA's graduation rate is 93.0%."), \
            [{"id": 110662, "name": "UCLA"}], "SELECT 1"

    monkeypatch.setattr(main, "answer_question", fake_answer)
    monkeypatch.setattr(plans, "consume_quota", quota.consume)
    monkeypatch.setattr(plans, "refund_quota", quota.refund)
    monkeypatch.setattr(plans, "refund_question", lambda key: None)
    monkeypatch.setattr(plans, "questions_today", lambda key: 0)
    monkeypatch.setattr(plans, "consume_anon_budget", lambda: True)
    monkeypatch.setattr(plans, "consume_free_budget", lambda: True)
    monkeypatch.setattr(plans, "visitor_id", lambda ip: "anon:pytest")
    monkeypatch.setattr(ai_costs, "record", lambda *a, **k: recorded.append((a, k)))
    monkeypatch.setattr(main, "_log", lambda q, sql, answer, started, kind, ai=None: logged.append(
        {"question": q, "kind": kind, "ai": ai}) or 1)
    store = counters.MemoryStore()
    monkeypatch.setattr(main.rate_limiter, "_store", store)
    client = TestClient(main.app)
    client.quota, client.logged, client.recorded, client.calls = quota, logged, recorded, calls
    return client


def post(client, question, **headers):
    return client.post("/ask", json={"question": question}, headers=headers)


def test_each_answer_records_tokens_and_cost(ask):
    data = post(ask, "What is the graduation rate at UCLA?").json()
    assert data["kind"] == "result" and data["usage"]["plan"] == "visitor"
    ai = ask.logged[-1]["ai"]
    assert ai["usage"] == {"input_tokens": 1500, "output_tokens": 300} and ai["model"] == "claude-haiku-5-5"
    assert ai["cost_usd"] == pytest.approx((0.10 * 1500 + 0.50 * 300) / 1e6)
    (key, plan, cost), _ = ask.recorded[-1]
    assert key == "anon:pytest" and plan == "visitor" and cost == ai["cost_usd"]


def test_burst_limit_per_ip(ask, monkeypatch):
    monkeypatch.setenv("AI_BURST_PER_MINUTE", "2")
    kinds = [post(ask, f"Graduation rate at UCLA {i}?").json() for i in range(3)]
    assert [k["kind"] for k in kinds] == ["result", "result", "limit"]
    assert kinds[2]["usage"]["reason"] == "burst" and len(ask.quota.consumed) == 2  # not counted


def test_spend_hard_stop_pauses_ai_for_everyone(ask, monkeypatch):
    monkeypatch.setattr(ai_costs, "spending_paused", lambda: True)
    data = post(ask, "Graduation rate at UCLA?").json()
    assert data["kind"] == "limit" and data["usage"]["reason"] == "paused" and not ask.calls
    assert not ask.quota.consumed


def test_ai_failure_gives_the_question_back(ask, monkeypatch):
    import anthropic

    def broken(question, history=None, summary_stats=None):
        raise anthropic.APIConnectionError(request=SimpleNamespace(method="POST", url="https://x"))
    monkeypatch.setattr(main, "answer_question", broken)
    assert post(ask, "Graduation rate at UCLA?").status_code == 502
    assert ask.quota.refunded == [("anon:pytest", "visitor")]


def test_cached_answers_are_free_and_do_not_count(ask, monkeypatch):
    stored = {}
    monkeypatch.setenv("ANSWER_CACHE", "on")
    monkeypatch.setattr(answer_cache, "get", lambda q: stored.get(answer_cache.normalize(q)))
    monkeypatch.setattr(answer_cache, "put", lambda q, response, memory: stored.update(
        {answer_cache.normalize(q): {"response": {k: v for k, v in response.items()
                                                  if k not in answer_cache.PER_REQUEST_FIELDS}, "memory": memory}}))
    first = post(ask, "What is the graduation rate at UCLA?").json()
    second = post(ask, "what is the graduation rate at UCLA").json()
    assert first["response"] == second["response"] and len(ask.calls) == 1
    assert len(ask.quota.consumed) == 1 and ask.logged[-1]["ai"]["cached"] is True
    assert second["log_id"] == 1 and second["memory"] and second["question"] == "what is the graduation rate at UCLA"
    # Personal context is never cached.
    post(ask, "What is my chance at UCLA with a 1400 SAT and our income?")
    post(ask, "What is the graduation rate at UCLA for my son?")
    post(ask, "What is the graduation rate at UCLA for my son?")
    assert len(stored) == 1


def test_limit_reasons_reach_the_page(ask, monkeypatch):
    monkeypatch.setattr(plans, "consume_quota", lambda key, plan: plans.Quota(False, "daily", 3, 0))
    data = post(ask, "Graduation rate at UCLA?").json()
    assert data["kind"] == "limit" and data["usage"]["reason"] == "daily" and data["usage"]["upgrade"] == "signup"
    monkeypatch.setattr(plans, "consume_quota", lambda key, plan: plans.Quota(True, None, 1, 0))
    monkeypatch.setattr(plans, "consume_anon_budget", lambda: False)
    data = post(ask, "Graduation rate at UCLA?").json()
    assert data["usage"]["reason"] == "busy" and "Sign in (free)" in data["response"]


# ---------- Personal details ----------

def test_identifiers_are_removed_before_the_ai():
    cleaned, removed = personal_details.remove_identifiers(
        "My name is Emma Stone, born 03/04/2010, email emma@example.com. What is the acceptance rate at UCLA?")
    assert removed and "Emma" not in cleaned and "2010" not in cleaned and "example.com" not in cleaned
    assert personal_details.without_placeholders(cleaned).endswith("What is the acceptance rate at UCLA?")
    assert personal_details.remove_identifiers("What is UCLA's acceptance rate?") == (
        "What is UCLA's acceptance rate?", False)


@pytest.mark.parametrize("question, kept, gone", [
    ("Hi I'm Emma Johnson, what is the acceptance rate at UCLA?", "acceptance rate at UCLA", "Emma"),
    ("I am Jake Smith from Ohio, which colleges are cheapest?", "from Ohio", "Jake"),
    ("My son Jacob Lee wants to study nursing in Texas", "wants to study nursing", "Jacob"),
    ("my daughter Maya likes Michigan", "likes Michigan", "Maya"),
])
def test_introduced_names_are_removed(question, kept, gone):
    cleaned, removed = personal_details.remove_identifiers(question)
    assert removed and kept in cleaned and gone not in cleaned


@pytest.mark.parametrize("question", [
    "I'm interested in Boston College", "I'm Looking For nursing schools", "I am Hispanic, which colleges are diverse?",
    "I'm First Gen, which schools help?", "My daughter Is applying to Ohio State", "Im Ohio State fan, cost?",
])
def test_ordinary_capitalized_words_are_not_names(question):
    assert personal_details.remove_identifiers(question) == (question, False)


def test_details_with_no_question_get_the_kind_reply_without_ai(ask):
    data = post(ask, "My name is Emma Johnson and I was born 04/12/2009").json()
    assert data["kind"] == "clarify" and personal_details.REMOVED_NOTE in data["response"]
    assert not ask.calls and not ask.quota.consumed


@pytest.mark.parametrize("question", [
    "What are my chances at Harvard with a 1450 SAT?",
    "Can I get into UCLA with a 3.8 GPA?",
    "Which colleges should my daughter apply to? She has a 1300 SAT.",
    "Can my son get into Michigan?",
    "Find reach match safety schools for me",
])
def test_personal_list_questions(question):
    assert personal_details.asks_for_personal_list(question)


@pytest.mark.parametrize("question", [
    "My family makes $85,000. Which 5 schools in California have the lowest net price for us?",
    "Which colleges are hardest to get into?",
    "What SAT scores do students admitted to Harvard have?",
])
def test_ordinary_questions_are_not_personal_list(question):
    assert not personal_details.asks_for_personal_list(question)


def test_chances_question_points_to_the_list_builder(ask, monkeypatch):
    monkeypatch.setattr(main, "schools_named_in", lambda q: [166027])
    monkeypatch.setattr(main, "school_basics", lambda ids: [{"name": "Harvard University"}])
    data = post(ask, "My name is Sam Lee, I'm 16. What are my chances at Harvard with a 1450 SAT?").json()
    assert data["kind"] == "clarify" and data["link"] == {"label": "Open the list builder", "url": "/lists"}
    assert "list builder" in data["response"] and personal_details.REMOVED_NOTE in data["response"]
    assert any("Harvard University" in r["question"] for r in data["quick_replies"])
    assert not ask.calls and not ask.quota.consumed and "Sam" not in ask.logged[-1]["question"]


def test_identifiers_in_a_normal_question_are_answered_without_them(ask):
    data = post(ask, "I live at 12 Oak Street, call 555-123-4567. What is the graduation rate at UCLA?").json()
    assert data["kind"] == "result" and data["notes"][0] == personal_details.REMOVED_NOTE
    assert ask.calls == ["I live at, call. What is the graduation rate at UCLA?"]
    assert "Oak" not in ask.logged[-1]["question"]


# ---------- Plain-English summaries ----------

def test_jargon_is_caught_and_replaced():
    assert answering.jargon_problems("These 5 rows show schools where completion_rate is null.")
    assert answering.jargon_problems("The CIP code 11.07 is computer science.")
    assert answering.jargon_problems("UCLA's rate is 92.6%, shown as a completion rate of 0.9264 in the data.")
    assert answering.jargon_problems("It is shown as a rate of 92.6 in the data.")
    assert not answering.jargon_problems("BU's average GPA is listed as 3.85 in its 2025-26 Common Data Set.")
    assert not answering.jargon_problems("UCLA's acceptance rate is 9.0% and its net price is $12,548.")
    assert not answering.jargon_problems("Michigan is the closest match, with a similarity of 0.841.")
    assert not answering.jargon_problems("UCLA's graduation rate is 93.0%, higher than Berkeley's 92.0%.")
    plain = answering.plain_english("Graduation rate is null for 2 rows.")
    assert plain == "Graduation rate is not reported for 2 results."
    assert "row" in answering.SUMMARY_SYSTEM_PROMPT and "plain English" in answering.SUMMARY_SYSTEM_PROMPT
    # A closed-school answer once said a college "is still listed in schools" (the table's name).
    assert answering.jargon_problems("Sterling College closed on 2026-08-31, and it is still listed in schools.")
    assert answering.plain_english("It is still listed in schools.") == "It is still listed in federal college data."


def test_summary_with_database_words_is_rewritten_then_made_plain(monkeypatch):
    replies = iter(["UCLA's graduation rate is 93.0% (1 row).", "UCLA's graduation rate is 93.0% in these rows."])

    class FakeMessages:
        def create(self, **kwargs):
            text = next(replies)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                                   usage=None)

    monkeypatch.setattr(answering, "_get_client", lambda: SimpleNamespace(messages=FakeMessages()))
    monkeypatch.setattr(answering, "school_aliases", lambda rows: {})
    stats = {}
    rows = [{"id": 110662, "name": "UCLA", "completion_rate": 0.93}]
    summary = answering.write_summary("UCLA graduation rate", rows, "Scorecard", stats=stats)
    assert summary == "UCLA's graduation rate is 93.0% in these results." and stats["outcome"] == "passed_plain"


def test_cds_year_labels_are_not_credited_to_one_school(monkeypatch):
    rows = [{"id": 1, "name": "Rice University", "ed_admit_rate_pct": 11.3, "cds_year": "2025-26"},
            {"id": 2, "name": "Spelman College", "ed_admit_rate_pct": 16.0, "cds_year": "2025-26"}]
    summary = ("Rice University has the lowest early decision acceptance rate at 11.3% in its 2025-26 Common Data "
               "Set. Spelman College's is 16.0% (2025-26 Common Data Set).")
    assert answering.summary_problems(summary, rows, "question", {}) == []
    assert answering.summary_problems("Rice University's rate is 16.0%. Spelman College's is 11.3%.", rows,
                                      "question", {})  # a swapped number is still caught


# ---------- Answer cache rules ----------

def test_cache_rules(monkeypatch):
    monkeypatch.setenv("ANSWER_CACHE", "on")
    assert answer_cache.cacheable("Top 10 universities in California by graduation rate")
    assert answer_cache.cacheable("Which US colleges have the highest graduation rates?")
    assert not answer_cache.cacheable("Which colleges fit me?")
    assert not answer_cache.cacheable("Schools near 12 Oak Street")
    assert not answer_cache.cacheable("Top 10 by graduation rate", history=[{"question": "q", "answer": "a"}])
    monkeypatch.setenv("ANSWER_CACHE", "off")
    assert not answer_cache.cacheable("Top 10 universities in California by graduation rate")
    assert answer_cache.normalize("  What  is UCLA\N{RIGHT SINGLE QUOTATION MARK}s rate?? ") == "what is ucla's rate"


def test_cache_key_changes_with_data_refresh_and_day(monkeypatch):
    monkeypatch.setattr(answer_cache, "data_version", lambda: "2024-25|loaded-1|1")
    first = answer_cache.cache_key("Top colleges")
    assert first == answer_cache.cache_key("top colleges?")
    monkeypatch.setattr(answer_cache, "data_version", lambda: "2024-25|loaded-2|1")
    assert answer_cache.cache_key("Top colleges") != first
    monkeypatch.setattr(answer_cache, "usage_day", lambda: date(2030, 1, 1))
    assert answer_cache.cache_key("Top colleges") != first


@needs_db
def test_cache_round_trip_on_postgres(monkeypatch):
    answer_cache.ensure_tables()
    monkeypatch.setattr(answer_cache, "data_version", lambda: "pytest-version")
    question = "pytest cache question about graduation rates"
    response = {"question": question, "kind": "result", "response": "ok", "log_id": 5, "usage": {"used": 1}}
    try:
        answer_cache.put(question, response, "memory text")
        hit = answer_cache.get(question)
        assert hit == {"response": {"kind": "result", "response": "ok"}, "memory": "memory text"}
        answer_cache.put("pytest other", {"kind": "clarify", "response": "?"}, None)
        assert answer_cache.get("pytest other") is None
    finally:
        plans.execute_write("DELETE FROM answer_cache WHERE key = %s", (answer_cache.cache_key(question),))


def test_new_app_tables_are_never_copied_to_production():
    from pathlib import Path

    import database
    script = (Path(__file__).resolve().parents[1] / "scripts" / "copy_to_production.sh").read_text()
    listed = script[script.index("APP_TABLES=("):script.index(")", script.index("APP_TABLES=("))].split()
    for table in ("usage_monthly", "ai_usage_daily", "answer_cache"):
        assert table in database.APP_TABLES and table in listed and database.is_app_table(table)
    assert set(database.APP_TABLES) <= set(listed) | {"school_photos"}  # photos are a cache rebuilt on demand


# ---------- Costs ----------

def test_cost_per_model():
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000,
             "cache_read_input_tokens": 1_000_000}
    assert ai_costs.cost_usd(usage, "claude-haiku-5-5") == pytest.approx(0.10 + 0.50 + 0.20 + 0.01)
    assert ai_costs.cost_usd(usage, "claude-haiku-4-5-20251001") == pytest.approx(1 + 5 + 2 + 0.10)
    assert ai_costs.cost_usd(usage, "some-new-model") == pytest.approx(2 + 10 + 4 + 0.10)  # never free
    assert ai_costs.cost_usd(None, "claude-haiku-5-5") == 0


def test_hard_stop_follows_the_env_var(monkeypatch):
    monkeypatch.setattr(ai_costs, "spend_today", lambda fresh=False: 12.0)
    monkeypatch.setenv("AI_SPEND_DAILY_LIMIT_USD", "15")
    assert not ai_costs.spending_paused()
    monkeypatch.setenv("AI_SPEND_DAILY_LIMIT_USD", "10")
    assert ai_costs.spending_paused()
    monkeypatch.setenv("AI_SPEND_DAILY_LIMIT_USD", "0")
    assert not ai_costs.spending_paused()


@needs_db
def test_ledger_and_admin_summary(monkeypatch):
    ai_costs.ensure_tables()
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "0.000001")  # any spend is over budget
    keys = ("pytest-cost-a", "pytest-cost-b")
    try:
        ai_costs.record(keys[0], "pro", 0.25)
        ai_costs.record(keys[0], "pro", 0.0, cached=True)
        ai_costs.record(keys[1], "free", 0.05)
        summary = ai_costs.admin_summary()
        assert summary["today_usd"] >= 0.30 and summary["month_questions"] >= 2 and summary["budget_warning"]
        assert any(r["user_key"] == keys[0] for r in summary["top_users"])
        assert {"pro", "free"} <= {r["plan"] for r in summary["by_plan"]}
        assert summary["cache_hit_rate_today"] is not None
        assert ai_costs.spend_today(fresh=True) >= 0.30
    finally:
        plans.execute_write("DELETE FROM ai_usage_daily WHERE user_key = ANY(%s)", (list(keys),))


def test_admin_page_shows_costs_and_warnings():
    import admin_page
    from test_product_v2 import BASE_STATS
    costs = {"today_usd": 1.2, "month_usd": 130.0, "today_questions": 300, "month_questions": 9000,
             "cache_hit_rate_today": 0.25, "cache_hit_rate_month": 0.2, "cost_per_question_month": 0.0144,
             "projected_month_usd": 160.0, "by_plan": [{"plan": "free", "questions": 10, "cached": 2, "people": 3,
                                                       "cost_usd": 0.5}],
             "top_users": [{"user_key": "user-123", "plan": "pro", "questions": 50, "cost_usd": 0.3}],
             "days": [{"day": date(2026, 12, 26), "questions": 10, "cached": 2, "cost_usd": 0.5}],
             "monthly_budget_usd": 150.0, "daily_limit_usd": 15.0, "warn_fraction": 0.8, "budget_warning": True,
             "paused": False, "cache": {"entries": 4, "hits": 9}, "cache_enabled": True}
    page = admin_page.render({**BASE_STATS, "costs": costs}, "csrf", True)
    assert 'id="costs"' in page and "Near monthly budget" in page and "user-123" in page
    assert "25%" in page and "/admin/answer-cache/clear" in page and "$130.00" in page
    assert "AI paused" in admin_page.render({**BASE_STATS, "costs": {**costs, "paused": True}}, "csrf", True)
    assert "No AI cost data yet" in admin_page.render(dict(BASE_STATS))


# ---------- Bot protection ----------

def test_human_pass_is_signed_bound_and_expires(monkeypatch):
    monkeypatch.setenv("USAGE_SALT", "pytest-salt")
    value = bot_check.make_pass("anon:abc", now=1000)
    assert bot_check.pass_valid(value, "anon:abc", now=2000)
    assert not bot_check.pass_valid(value, "anon:other", now=2000)
    assert not bot_check.pass_valid(value, "anon:abc", now=1000 + 13 * 3600)
    assert not bot_check.pass_valid("garbage", "anon:abc") and not bot_check.pass_valid(None, "anon:abc")


def test_turnstile_is_off_without_keys_and_csp_only_adds_its_origin(monkeypatch):
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    assert not bot_check.enabled() and bot_check.public_config() == {"enabled": False}
    assert "challenges.cloudflare.com" not in main.content_security_policy(False)
    csp = main.content_security_policy(True)
    assert ("script-src 'self' https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/ "
            "https://challenges.cloudflare.com") in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]  # no inline scripts allowed
    assert "frame-src https://challenges.cloudflare.com" in csp and "frame-ancestors 'none'" in csp


def test_turnstile_flow(ask, monkeypatch):
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "1x-site")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x-secret")
    monkeypatch.setenv("USAGE_SALT", "pytest-salt")
    assert ask.get("/config").json()["turnstile"] == {"enabled": True, "site_key": "1x-site", "signup": False}
    blocked = post(ask, "Graduation rate at UCLA?")
    assert blocked.status_code == 403 and blocked.json()["detail"] == "verify_human" and not ask.calls
    sent = {}

    def fake_post(url, data, timeout):
        sent.update(url=url, data=data)
        return SimpleNamespace(json=lambda: {"success": data["response"] == "good-token"})
    monkeypatch.setattr(bot_check.requests, "post", fake_post)
    assert ask.post("/api/verify-human", json={"token": "bad-token"}).status_code == 403
    granted = ask.post("/api/verify-human", json={"token": "good-token"}).json()
    assert sent["url"] == bot_check.SITEVERIFY_URL and sent["data"]["secret"] == "1x-secret"
    assert post(ask, "Graduation rate at UCLA?", **{"X-Human-Pass": granted["pass"]}).json()["kind"] == "result"


def test_turnstile_outage_lets_visitors_through(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "x")

    def down(*a, **k):
        raise bot_check.requests.ConnectionError("down")
    monkeypatch.setattr(bot_check.requests, "post", down)
    assert bot_check.verify_token("token") and not bot_check.verify_token("")


# ---------- Sentry ----------

def test_sentry_events_carry_no_personal_data():
    event = {
        "request": {"url": "https://x/ask?token=1", "data": {"q": "x"}, "headers": {"Cookie": "a", "Accept": "*/*",
                                                                                   "X-Human-Pass": "p"}},
        "user": {"id": "user-1", "ip_address": "1.2.3.4"}, "breadcrumbs": {"values": [{"message": "q"}]},
        "extra": {"question": "x"},
        "logentry": {"message": "Failed for jo@example.com", "params": ["x"]},
        "exception": {"values": [{"value": "call 555-123-4567", "stacktrace": {"frames": [{"vars": {"q": 1}}]}}]},
    }
    out = monitoring.scrub_event(event)
    assert out["request"] == {"url": "https://x/ask", "headers": {"Accept": "*/*"}}
    assert "user" not in out and "breadcrumbs" not in out and "extra" not in out
    assert "example.com" not in out["logentry"]["message"] and "params" not in out["logentry"]
    exc = out["exception"]["values"][0]
    assert "555" not in exc["value"] and "vars" not in exc["stacktrace"]["frames"][0]
    assert not monitoring.init_sentry()  # SENTRY_DSN unset: off


# ---------- /health/deep ----------

@needs_db
def test_deep_health_ok_without_redis(monkeypatch):
    monkeypatch.setattr(main.rate_limiter, "_store", counters.MemoryStore())
    counters.set_store(counters.MemoryStore())
    try:
        res = TestClient(main.app).get("/health/deep")
    finally:
        counters.set_store(None)
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    assert res.json() == {"status": "healthy", "checks": {"database": "ok", "planner_role": "ok", "redis": "off"}}


def test_deep_health_failure_leaks_nothing(monkeypatch):
    def broken(*a, **k):
        raise psycopg2.OperationalError("could not connect to server at db.secret-host.supabase.co")
    monkeypatch.setattr(main, "execute_sql", broken)
    monkeypatch.setattr(main.rate_limiter, "_store", counters.MemoryStore())

    class DownRedis(counters.MemoryStore):
        def ping(self):
            return False
    counters.set_store(DownRedis())
    try:
        res = TestClient(main.app).get("/health/deep")
    finally:
        counters.set_store(None)
    assert res.status_code == 503
    assert res.json() == {"status": "unhealthy",
                          "checks": {"database": "failed", "planner_role": "failed", "redis": "failed"}}
    assert "secret-host" not in res.text


def test_redis_store_answers_ping():
    class FakeRedis:
        def ping(self):
            return True
    assert counters.RedisStore(FakeRedis()).ping()

    class Broken:
        def ping(self):
            raise ConnectionError("x")
    assert not counters.RedisStore(Broken()).ping()
