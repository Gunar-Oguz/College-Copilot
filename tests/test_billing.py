"""
Tests for plans, limits, Stripe billing and Pro features. Stripe and Supabase are replaced by
fakes; the database is real. Test rows are removed afterwards.

Run from the repo root:
    python -m pytest tests/test_billing.py -v
"""

import hashlib
import hmac
import json
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import psycopg2
import pytest
import stripe
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import billing  # noqa: E402
import main  # noqa: E402
import plans  # noqa: E402
import pro_features  # noqa: E402
import user_data  # noqa: E402
from database import UnsafeQueryError, execute_sql, get_db_connection, run_readonly_query  # noqa: E402

USERS = {"tok-free": {"id": "test-bill-free", "email": "free@example.com"},
         "tok-pro": {"id": "test-bill-pro", "email": "pro@example.com"}}
HARVARD, MIT, UCLA, BERKELEY, USC, STANFORD = 166027, 166683, 110662, 110635, 123961, 243744
WEBHOOK_SECRET = "whsec_test_secret"


def _db_ready() -> bool:
    try:
        return execute_sql("SELECT to_regclass('copilot_scores') IS NOT NULL AS ok")[0]["ok"]
    except psycopg2.Error:
        return False


pytestmark = pytest.mark.skipif(not _db_ready(), reason="Postgres with app tables not available")


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def _cleanup():
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute("DELETE FROM user_plans WHERE user_id LIKE 'test-bill-%'")
        cursor.execute("DELETE FROM usage_tracking WHERE user_id LIKE 'test-bill-%' OR user_id LIKE 'pytest:%'")
        cursor.execute("DELETE FROM usage_monthly WHERE user_id LIKE 'test-bill-%' OR user_id LIKE 'pytest:%'")
        cursor.execute("DELETE FROM stripe_events WHERE id LIKE 'evt_test_%'")
        cursor.execute("DELETE FROM query_logs WHERE question LIKE '[billing-test]%'")
        for uid in ("test-bill-free", "test-bill-pro"):
            cursor.execute("SELECT set_config('app.user_id', %s, true)", (uid,))
            cursor.execute("DELETE FROM user_favorites WHERE user_id = %s", (uid,))
            cursor.execute("DELETE FROM user_checklist_items WHERE user_id = %s", (uid,))
            cursor.execute("DELETE FROM user_profiles WHERE user_id = %s", (uid,))


def make_pro(user_id="test-bill-pro", status="active"):
    plans.save_subscription(user_id, f"cus_{user_id}", f"sub_{user_id}", status, None, False)


@pytest.fixture
def client(monkeypatch):
    def fake_get_user(token):
        if token not in USERS:
            raise user_data.AuthError("Session expired, please sign in again")
        age = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "18_plus"}  # answered the age question
        return {"user_metadata": age, **USERS[token]}

    def fake_answer(question, history=None, summary_stats=None):
        return main.AskResponse(question=question, kind="result", response="ok"), [], "SELECT 1"

    monkeypatch.setattr(user_data, "get_user", fake_get_user)
    monkeypatch.setattr(main, "answer_question", fake_answer)
    monkeypatch.setattr(plans, "visitor_id", lambda ip: "pytest:visitor")
    monkeypatch.setattr("school_profile.get_photo", lambda unitid: None)
    for ensure in (user_data.ensure_user_tables, plans.ensure_plan_tables, pro_features.ensure_pro_tables):
        ensure()
    _cleanup()
    make_pro()
    yield TestClient(main.app)
    _cleanup()


# ---------- Limits ----------

def test_daily_limit_is_atomic():
    plans.ensure_plan_tables()
    key = "pytest:atomic"
    results = []
    threads = [threading.Thread(target=lambda: results.append(plans.consume_question(key, 10)[0])) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 10 and plans.questions_today(key) == 10
    execute_sql_write = plans.execute_write
    execute_sql_write("DELETE FROM usage_tracking WHERE user_id = %s", (key,))


def test_signed_out_visitors_hit_the_visitor_limit(client):
    for i in range(plans.VISITOR_DAILY_QUESTIONS):
        assert client.post("/ask", json={"question": f"[billing-test] q{i}"}).json()["kind"] == "result"
    blocked = client.post("/ask", json={"question": "[billing-test] one more"}).json()
    assert blocked["kind"] == "limit" and "Create a free account" in blocked["response"]
    usage = blocked["usage"]
    assert (usage["used"], usage["limit"], usage["plan"], usage["signed_in"]) == (3, 3, "visitor", False)
    assert usage["reason"] == "daily" and usage["upgrade"] == "signup" and usage["resets_at"]


def test_free_users_hit_the_daily_limit(client):
    for i in range(plans.FREE_DAILY_QUESTIONS):
        data = client.post("/ask", json={"question": f"[billing-test] f{i}"}, headers=auth("tok-free")).json()
        assert data["kind"] == "result"
    assert data["usage"]["month_used"] == plans.FREE_DAILY_QUESTIONS and data["usage"]["month_limit"] == 150
    blocked = client.post("/ask", json={"question": "[billing-test] f more"}, headers=auth("tok-free")).json()
    assert blocked["kind"] == "limit" and "today's 10 free questions" in blocked["response"]
    assert "midnight Eastern" in blocked["response"] and blocked["usage"]["upgrade"] == "pro"
    assert plans.questions_this_month("test-bill-free") == plans.FREE_DAILY_QUESTIONS  # the refused one isn't kept


def test_pro_counts_toward_its_own_fair_use_limit(client, monkeypatch):
    monkeypatch.setitem(plans.QUESTION_LIMITS, "pro", {"daily": 3, "monthly": 800})
    for i in range(3):
        data = client.post("/ask", json={"question": f"[billing-test] pro {i}"}, headers=auth("tok-pro")).json()
        assert data["kind"] == "result"
    assert data["usage"]["limit"] == 3 and data["usage"]["plan"] == "pro"
    blocked = client.post("/ask", json={"question": "[billing-test] pro more"}, headers=auth("tok-pro")).json()
    assert blocked["kind"] == "limit" and "fair-use limit of 3 questions" in blocked["response"]
    assert "upgrade" not in blocked["usage"]


def test_subscription_endpoint(client):
    free = client.get("/api/subscription", headers=auth("tok-free")).json()
    assert free["plan"] == "free" and free["limits"]["saved_schools"] == 3
    pro = client.get("/api/subscription", headers=auth("tok-pro")).json()
    assert pro["plan"] == "pro" and pro["limits"]["compare_schools"] == 10
    signed_out = client.get("/api/subscription").json()
    assert signed_out["signed_in"] is False
    # The upgrade screens read both plans and the price from here instead of hard-coding them.
    assert signed_out["plans"]["free"]["daily_questions"] == plans.FREE_DAILY_QUESTIONS
    pro_plan = signed_out["plans"]["pro"]
    assert pro_plan["daily_questions"] == 60 and pro_plan["monthly_questions"] == 800
    assert signed_out["plans"]["professional"]["daily_questions"] == 200
    assert signed_out["limits"]["daily_questions"] == 3  # visitors see the visitor allowance
    assert signed_out["plans"]["free"]["school_list_per_category"] == plans.FREE_LIST_PER_CATEGORY
    assert signed_out["pro_price"] == {"amount_cents": billing.PRICE_CENTS, "currency": "usd", "interval": "month"}


def test_free_users_save_up_to_three(client):
    for school in (HARVARD, MIT, UCLA):
        assert client.put(f"/me/favorites/{school}", headers=auth("tok-free")).status_code == 200
    blocked = client.put(f"/me/favorites/{STANFORD}", headers=auth("tok-free"))
    assert blocked.status_code == 402 and blocked.json()["detail"]["upgrade"] is True
    assert client.put(f"/me/favorites/{HARVARD}", headers=auth("tok-free")).status_code == 200  # re-saving is fine
    for school in (HARVARD, MIT, UCLA, STANFORD):
        assert client.put(f"/me/favorites/{school}", headers=auth("tok-pro")).status_code == 200


def test_compare_limits(client):
    four = f"{HARVARD},{MIT},{UCLA},{STANFORD}"
    assert client.get(f"/api/compare?ids={four}", headers=auth("tok-free")).status_code == 402
    assert len(client.get(f"/api/compare?ids={four}", headers=auth("tok-pro")).json()["schools"]) == 4


def test_pro_only_endpoints_ask_free_users_to_upgrade(client):
    for path in (f"/me/checklist/{HARVARD}", "/me/deadlines.ics", "/me/favorites.csv", f"/me/fit/{MIT}"):
        response = client.get(path, headers=auth("tok-free"))
        assert response.status_code == 402 and response.json()["detail"]["upgrade"], path
        assert client.get(path).status_code == 401


def test_planner_sql_cannot_read_billing_tables():
    for table in ("user_plans", "usage_tracking", "stripe_events", "user_profiles", "user_checklist_items"):
        with pytest.raises(UnsafeQueryError):
            run_readonly_query(f"SELECT * FROM {table}")


# ---------- Stripe ----------

def _signed(event: dict) -> tuple[bytes, str]:
    payload = json.dumps(event)
    ts = int(time.time())
    sig = hmac.new(WEBHOOK_SECRET.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    return payload.encode(), f"t={ts},v1={sig}"


def _event(event_id, event_type, obj, livemode=False):
    return {"id": event_id, "object": "event", "type": event_type, "livemode": livemode,
            "api_version": "2026-09-30.endive", "data": {"object": obj}}


def _sub(sub_id, status, customer="cus_test-bill-free", created=1, cancel=False, period_end=1893456000,
         period_start=None):
    item = {"id": "si_1", "object": "subscription_item", "current_period_end": period_end}
    if period_start:
        item["current_period_start"] = period_start
    return {"id": sub_id, "object": "subscription", "customer": customer, "status": status, "created": created,
            "cancel_at_period_end": cancel, "metadata": {}, "items": {"object": "list", "data": [item]}}


def _subscription_event(event_id, status, customer="cus_test-bill-free", cancel=False, event_type=None):
    return _event(event_id, event_type or "customer.subscription.updated",
                  _sub("sub_free_user", status, customer, cancel=cancel))


class FakeStripe:
    """In-memory stand-in for StripeClient: subscriptions per customer, charges, and a log of calls."""

    def __init__(self):
        self.subs = {}  # customer id -> list of subscription dicts
        self.charges = {}
        self.calls = []
        self.fail_list = 0  # make the next N subscriptions.list calls fail
        self.price_livemode = False
        self.construct_event = stripe.StripeClient("sk_test_dummy").construct_event
        ns = SimpleNamespace
        self.v1 = ns(
            subscriptions=ns(list=self._list, cancel=self._cancel),
            prices=ns(list=lambda params: ns(data=[ns(id="price_123", livemode=self.price_livemode)]),
                      retrieve=lambda price_id: ns(id=price_id, livemode=self.price_livemode)),
            customers=ns(create=self._create_customer, delete=lambda cid: self.calls.append(("customers.delete", cid))),
            checkout=ns(sessions=ns(create=self._checkout)),
            charges=ns(retrieve=lambda charge_id: self.charges[charge_id]),
            refunds=ns(create=lambda params, options=None: self.calls.append(("refunds.create", params, options))),
        )

    def _list(self, params):
        self.calls.append(("subscriptions.list", params["status"]))
        if self.fail_list:
            self.fail_list -= 1
            raise stripe.APIConnectionError("network down")
        return SimpleNamespace(data=[dict(s) for s in self.subs.get(params["customer"], [])])

    def _cancel(self, sub_id):
        self.calls.append(("subscriptions.cancel", sub_id))
        for subs in self.subs.values():
            for s in subs:
                if s["id"] == sub_id:
                    s["status"] = "canceled"

    def _create_customer(self, params, options=None):
        self.calls.append(("customers.create", params, options))
        return SimpleNamespace(id="cus_new")

    def _checkout(self, params, options=None):
        self.calls.append(("checkout", params, options))
        return SimpleNamespace(url="https://checkout.stripe.com/c/test")

    def called(self, name):
        return [c for c in self.calls if c[0] == name]


@pytest.fixture
def stripe_env(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", WEBHOOK_SECRET)
    for name in ("APP_URL", "RENDER", "STRIPE_PRICE_ID", "STRIPE_PRO_MONTHLY_PRICE_ID", "STRIPE_PRO_YEARLY_PRICE_ID",
                 "STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID", "STRIPE_PROFESSIONAL_YEARLY_PRICE_ID",
                 "STRIPE_PROFESSIONAL_PRICE_IDS", "STRIPE_AUTOMATIC_TAX", "STRIPE_PORTAL_CONFIGURATION_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(billing, "_client", None)
    billing.reset_cache()
    plans.save_customer("test-bill-free", "cus_test-bill-free")


@pytest.fixture
def fake_stripe(stripe_env, monkeypatch):
    fake = FakeStripe()
    monkeypatch.setattr(billing, "client", lambda: fake)
    return fake


def _send(client, event):
    payload, sig = _signed(event)
    return client.post("/api/webhook", content=payload, headers={"stripe-signature": sig})


def test_webhook_rejects_bad_signatures(client, stripe_env):
    payload, _ = _signed(_subscription_event("evt_test_bad", "active"))
    response = client.post("/api/webhook", content=payload, headers={"stripe-signature": "t=1,v1=nope"})
    assert response.status_code == 400
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_webhook_subscription_lifecycle(client, fake_stripe):
    subs = fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    assert _send(client, _subscription_event("evt_test_1", "active", event_type="customer.subscription.created")).status_code == 200  # noqa: E501
    plan = plans.get_plan("test-bill-free")
    assert plan["plan"] == "pro" and plan["current_period_end"].year == 2030
    subs[0]["cancel_at_period_end"] = True
    _send(client, _subscription_event("evt_test_3", "active", cancel=True))
    assert plans.get_plan("test-bill-free")["cancel_at_period_end"] is True
    subs[0]["status"] = "canceled"
    _send(client, _subscription_event("evt_test_4", "canceled", event_type="customer.subscription.deleted"))
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    # A replayed event is ignored (and wouldn't matter: state is read from Stripe).
    assert len(fake_stripe.called("subscriptions.list")) == 3
    _send(client, _subscription_event("evt_test_1", "active", event_type="customer.subscription.created"))
    assert len(fake_stripe.called("subscriptions.list")) == 3
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_failed_webhook_is_processed_again_on_retry(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    fake_stripe.fail_list = 1
    event = _subscription_event("evt_test_retry", "active", event_type="customer.subscription.created")
    assert _send(client, event).status_code == 500  # Stripe will retry
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    assert not execute_sql("SELECT 1 FROM stripe_events WHERE id = 'evt_test_retry'")
    assert _send(client, event).status_code == 200  # the retry is processed, not skipped as a duplicate
    assert plans.get_plan("test-bill-free")["plan"] == "pro"
    assert _send(client, event).status_code == 200
    assert len(fake_stripe.called("subscriptions.list")) == 2


def test_webhook_answers_500_on_database_errors(client, fake_stripe, monkeypatch):
    def broken(*args):
        raise psycopg2.OperationalError("database is down")

    monkeypatch.setattr(plans, "first_time_event", broken)
    assert _send(client, _subscription_event("evt_test_db", "active")).status_code == 500


def test_stale_event_cannot_revive_a_cancelled_subscription(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "canceled")]
    # An old "active" event arrives after the cancellation.
    _send(client, _subscription_event("evt_test_stale", "active"))
    plan = plans.get_plan("test-bill-free")
    assert plan["plan"] == "free" and plan["status"] == "canceled"


def test_newest_live_subscription_wins():
    old_live, new_live = _sub("sub_a", "active", created=10), _sub("sub_b", "trialing", created=20)
    newest_dead = _sub("sub_c", "canceled", created=30)
    assert billing.best_subscription([old_live, newest_dead, new_live])["id"] == "sub_b"
    assert billing.best_subscription([_sub("sub_d", "canceled", created=5), newest_dead])["id"] == "sub_c"
    assert billing.best_subscription([]) is None


def test_checkout_and_invoice_events_sync_from_stripe(client, fake_stripe):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = 'test-bill-free'", ())
    fake_stripe.subs["cus_checkout"] = [_sub("sub_old", "canceled", "cus_checkout", created=1),
                                        _sub("sub_new", "active", "cus_checkout", created=2)]
    session = {"id": "cs_1", "object": "checkout.session", "mode": "subscription", "customer": "cus_checkout",
               "client_reference_id": "test-bill-free", "subscription": "sub_new"}
    assert _send(client, _event("evt_test_cs", "checkout.session.completed", session)).status_code == 200
    rows = execute_sql("SELECT * FROM user_plans WHERE user_id = 'test-bill-free'")
    assert rows[0]["stripe_subscription_id"] == "sub_new" and rows[0]["stripe_customer_id"] == "cus_checkout"
    fake_stripe.subs["cus_checkout"][1]["status"] = "unpaid"
    invoice = {"id": "in_1", "object": "invoice", "customer": "cus_checkout"}
    _send(client, _event("evt_test_inv", "invoice.payment_failed", invoice))
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_checkout_session_parameters(client, fake_stripe):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = 'test-bill-free'", ())
    before = time.time()
    response = client.post("/api/create-checkout-session", headers={**auth("tok-free"), "Origin": "https://app.example"})
    assert response.json() == {"url": "https://checkout.stripe.com/c/test"}
    _, params, options = fake_stripe.called("checkout")[0]
    assert params["mode"] == "subscription" and params["line_items"] == [{"price": "price_123", "quantity": 1}]
    assert "payment_method_types" not in params
    assert params["success_url"].startswith("https://app.example/pricing?success=true")
    assert params["cancel_url"] == "https://app.example/pricing?cancelled=true"
    assert params["customer"] == "cus_new" and plans.customer_id_for("test-bill-free") == "cus_new"
    assert 30 * 60 <= params["expires_at"] - before <= 41 * 60
    window = int(before // billing.CHECKOUT_WINDOW)
    assert options["idempotency_key"] in (f"checkout-test-bill-free-pro-month-{window}",
                                          f"checkout-test-bill-free-pro-month-{window + 1}")
    # Pro users can't buy a second subscription.
    assert client.post("/api/create-checkout-session", headers=auth("tok-pro")).status_code == 400


def test_second_checkout_blocked_when_stripe_has_a_live_subscription(client, fake_stripe):
    # Our database still says Free (the webhook hasn't arrived), but Stripe already has the subscription.
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_paid", "active")]
    response = client.post("/api/create-checkout-session", headers=auth("tok-free"))
    assert response.status_code == 400 and response.json()["detail"].startswith("You are already on Pro.")
    assert not fake_stripe.called("checkout")
    assert plans.get_plan("test-bill-free")["plan"] == "pro"


def test_production_requires_price_id_and_app_url(client, fake_stripe, monkeypatch):
    monkeypatch.setenv("APP_URL", "https://collegecopilot.example")
    response = client.post("/api/create-checkout-session", headers=auth("tok-free"))
    assert response.status_code == 400 and not fake_stripe.called("checkout")  # no auto-created live price
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_set")
    assert client.post("/api/create-checkout-session", headers=auth("tok-free")).status_code == 200
    assert fake_stripe.called("checkout")[0][1]["line_items"][0]["price"] == "price_set"
    # Live key but APP_URL unset: no checkout or portal sessions.
    monkeypatch.delenv("APP_URL")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "rk_live_dummy")
    assert client.post("/api/create-checkout-session", headers=auth("tok-free")).status_code == 400
    assert client.post("/api/billing-portal", headers=auth("tok-free")).status_code == 400
    assert len(fake_stripe.called("checkout")) == 1


def test_price_mode_must_match_key(fake_stripe, monkeypatch):
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_live")
    fake_stripe.price_livemode = True  # live price, test key
    with pytest.raises(billing.BillingError):
        billing.pro_price_id()
    fake_stripe.price_livemode = False
    assert billing.pro_price_id() == "price_live"


def test_livemode_mismatch_is_rejected(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    event = _event("evt_test_live", "customer.subscription.created", _sub("sub_free_user", "active"), livemode=True)
    assert _send(client, event).status_code == 400
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    assert not execute_sql("SELECT 1 FROM stripe_events WHERE id = 'evt_test_live'")


def test_dispute_cancels_the_subscription(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    billing.sync_from_stripe("test-bill-free")
    assert plans.get_plan("test-bill-free")["plan"] == "pro"
    fake_stripe.charges["ch_1"] = {"id": "ch_1", "customer": "cus_test-bill-free", "refunded": False}
    dispute = {"id": "dp_1", "object": "dispute", "charge": "ch_1"}
    assert _send(client, _event("evt_test_dp", "charge.dispute.created", dispute)).status_code == 200
    assert fake_stripe.called("subscriptions.cancel") == [("subscriptions.cancel", "sub_free_user")]
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    assert not fake_stripe.called("refunds.create")  # disputes are answered in the Dashboard, not refunded


def test_early_fraud_warning_refunds_and_cancels(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    fake_stripe.charges["ch_2"] = {"id": "ch_2", "customer": "cus_test-bill-free", "refunded": False}
    warning = {"id": "issfr_1", "object": "radar.early_fraud_warning", "charge": "ch_2"}
    assert _send(client, _event("evt_test_efw", "radar.early_fraud_warning.created", warning)).status_code == 200
    refund = fake_stripe.called("refunds.create")
    assert refund and refund[0][1]["charge"] == "ch_2" and refund[0][2]["idempotency_key"] == "efw-refund-ch_2"
    assert fake_stripe.called("subscriptions.cancel") and plans.get_plan("test-bill-free")["plan"] == "free"
    # Already refunded: no second refund.
    fake_stripe.charges["ch_3"] = {"id": "ch_3", "customer": "cus_test-bill-free", "refunded": True}
    _send(client, _event("evt_test_efw2", "radar.early_fraud_warning.created", {**warning, "charge": "ch_3"}))
    assert len(fake_stripe.called("refunds.create")) == 1


def test_only_a_full_refund_cancels(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_free_user", "active")]
    charge = {"id": "ch_4", "object": "charge", "customer": "cus_test-bill-free", "refunded": False}
    _send(client, _event("evt_test_partial", "charge.refunded", charge))
    assert not fake_stripe.called("subscriptions.cancel")
    _send(client, _event("evt_test_full", "charge.refunded", {**charge, "refunded": True}))
    assert fake_stripe.called("subscriptions.cancel") and plans.get_plan("test-bill-free")["plan"] == "free"


def test_past_due_is_pro_only_during_the_grace_period(client):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert plans.status_is_pro("active", None) and plans.status_is_pro("trialing", None)
    assert plans.status_is_pro("past_due", now - timedelta(days=6))
    assert not plans.status_is_pro("past_due", now - timedelta(days=8))
    assert not plans.status_is_pro("past_due", None)
    # The unpaid period has already started: the clock runs from its start, not its end a month away.
    assert not plans.status_is_pro("past_due", now + timedelta(days=20), now - timedelta(days=10))
    assert plans.status_is_pro("past_due", now + timedelta(days=28), now - timedelta(days=2))
    plans.save_subscription("test-bill-free", None, "sub_x", "past_due", now + timedelta(days=20), False,
                            now - timedelta(days=10))
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    plans.save_subscription("test-bill-free", None, "sub_x", "past_due", now + timedelta(days=28), False,
                            now - timedelta(days=2))
    assert plans.get_plan("test-bill-free")["plan"] == "pro"


def test_delete_customer_billing(client, fake_stripe):
    fake_stripe.subs["cus_test-bill-free"] = [_sub("sub_live", "active", created=2), _sub("sub_old", "canceled")]
    billing.sync_from_stripe("test-bill-free")
    result = billing.delete_customer_billing("test-bill-free")
    assert result == {"customer": "cus_test-bill-free", "cancelled": ["sub_live"]}
    assert fake_stripe.called("customers.delete") == [("customers.delete", "cus_test-bill-free")]
    plan = plans.get_plan("test-bill-free")
    assert plan["plan"] == "free" and plan["has_billing"] is False
    # Nothing to do the second time (or for a user who never paid).
    assert billing.delete_customer_billing("test-bill-free") == {"customer": None, "cancelled": []}


def test_customer_deleted_event_sets_free(client, fake_stripe):
    plans.save_subscription("test-bill-free", "cus_test-bill-free", "sub_y", "active", None, False)
    assert plans.get_plan("test-bill-free")["plan"] == "pro"
    customer = {"id": "cus_test-bill-free", "object": "customer"}
    assert _send(client, _event("evt_test_custdel", "customer.deleted", customer)).status_code == 200
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_cancel_at_period_end(client, stripe_env, monkeypatch):
    updated = {}

    def update(subscription_id, params):
        updated.update(params, id=subscription_id)
        return {"id": subscription_id, "customer": "cus_test-bill-pro", "status": "active",
                "cancel_at_period_end": True, "items": {"data": [{"current_period_end": 1893456000}]}}

    monkeypatch.setattr(billing, "client", lambda: SimpleNamespace(v1=SimpleNamespace(
        subscriptions=SimpleNamespace(update=update))))
    plan = client.post("/api/cancel-subscription", headers=auth("tok-pro")).json()
    assert updated == {"cancel_at_period_end": True, "id": "sub_test-bill-pro"}
    assert plan["plan"] == "pro" and plan["cancel_at_period_end"] is True
    assert client.post("/api/cancel-subscription", headers=auth("tok-free")).status_code == 400


def test_priority_gate_admits_pro_first():
    gate = plans.PriorityGate(1)
    order = []
    with gate.turn(pro=False):
        def wait(name, pro):
            with gate.turn(pro):
                order.append(name)
        free = threading.Thread(target=wait, args=("free", False))
        free.start()
        time.sleep(0.05)
        pro = threading.Thread(target=wait, args=("pro", True))
        pro.start()
        time.sleep(0.05)
    free.join()
    pro.join()
    assert order == ["pro", "free"]


# ---------- Pro features ----------

def test_checklist_starts_from_school_requirements(client):
    items = client.get(f"/me/checklist/{MIT}", headers=auth("tok-pro")).json()["items"]
    texts = [i["item_text"] for i in items]
    assert any("SAT or ACT scores (required)" in t for t in texts)  # MIT requires test scores
    assert any("CSS Profile" in t for t in texts)  # private nonprofit
    item = client.post(f"/me/checklist/{MIT}", json={"item_text": "Visit campus"}, headers=auth("tok-pro")).json()
    done = client.put(f"/me/checklist/items/{item['id']}", json={"done": True}, headers=auth("tok-pro")).json()
    assert done["done"] is True and done["item_text"] == "Visit campus"
    assert client.delete(f"/me/checklist/items/{item['id']}", headers=auth("tok-pro")).json() == {"deleted": True}


def test_deadline_calendar(client, monkeypatch):
    import datetime

    import presentation
    monkeypatch.setattr(presentation, "today", lambda: datetime.date(2026, 10, 1))  # before every Harvard deadline
    client.put(f"/me/favorites/{HARVARD}", headers=auth("tok-pro"))
    response = client.get("/me/deadlines.ics", headers=auth("tok-pro"))
    body = response.text
    assert response.headers["content-type"].startswith("text/calendar")
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.rstrip().endswith("END:VCALENDAR")
    assert "DTSTART;VALUE=DATE:20261101" in body and "SUMMARY:Harvard University: Restrictive Early Action" in body
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))


def test_csv_export_and_injection_guard(client):
    client.put(f"/me/favorites/{HARVARD}", headers=auth("tok-pro"))
    client.post(f"/me/favorites/{HARVARD}/notes", json={"note_text": "=HYPERLINK(\"evil\")"}, headers=auth("tok-pro"))
    body = client.get("/me/favorites.csv", headers=auth("tok-pro")).text
    assert body.splitlines()[0].startswith("School,City,State")
    assert "Harvard University" in body and "'=HYPERLINK" in body


def test_fit_analysis(client, monkeypatch):
    monkeypatch.setattr(pro_features, "fit_summary", lambda facts, c, stats=None: "Summary.")
    client.put("/me/profile", json={"sat": 1500, "family_income": 60000, "budget": 20000,
                                    "intended_major": "Computer Science", "home_state": "ca"}, headers=auth("tok-pro"))
    fit = client.get(f"/me/fit/{MIT}", headers=auth("tok-pro")).json()
    assert fit["chance"] == "Reach"  # under 15% acceptance
    areas = {c["area"]: c for c in fit["checks"]}
    assert areas["Your major"]["status"] == "good" and "Computer" in areas["Your major"]["detail"]
    assert areas["Cost"]["status"] in ("good", "concern") and "budget" in areas["Cost"]["detail"]
    assert client.put("/me/profile", json={"sat": 2000}, headers=auth("tok-pro")).status_code == 400


def test_reviews_are_limited_on_free(client):
    data = client.get(f"/api/school/{UCLA}").json()
    assert "locked" in data["reviews"]
