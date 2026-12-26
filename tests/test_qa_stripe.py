"""
QA (step 6): Stripe end to end with signed test payloads, no real keys. Builds on the fakes in
tests/test_billing.py: duplicate and concurrent deliveries, events in the wrong order, a failed payment going
through the 7-day grace period, the billing portal, and expired or unsigned webhooks.

Real Stripe test-mode keys must still be used once before launch (see docs/QA_REPORT.md).
"""

import hashlib
import hmac
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import billing
import plans
from database import execute_sql
import test_billing
from test_billing import WEBHOOK_SECRET, _db_ready, _event, _send, _signed, _sub, auth

# The fixtures from tests/test_billing.py (real database, fake Stripe and Supabase).
client, stripe_env, fake_stripe = test_billing.client, test_billing.stripe_env, test_billing.fake_stripe

pytestmark = pytest.mark.skipif(not _db_ready(), reason="Postgres with app tables not available")
CUSTOMER = "cus_test-bill-free"


def _ts(days_ago: float) -> int:
    return int((datetime.now(timezone.utc) - timedelta(days=days_ago)).timestamp())


def test_duplicate_deliveries_in_parallel_are_processed_once(client, fake_stripe):
    fake_stripe.subs[CUSTOMER] = [_sub("sub_free_user", "active")]
    event = _event("evt_test_dup_parallel", "customer.subscription.created", _sub("sub_free_user", "active"))
    payload, sig = _signed(event)
    codes = []

    def deliver():
        codes.append(client.post("/api/webhook", content=payload, headers={"stripe-signature": sig}).status_code)

    threads = [threading.Thread(target=deliver) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes == [200] * 8  # duplicates are acknowledged, so Stripe stops retrying
    assert len(fake_stripe.called("subscriptions.list")) == 1  # but acted on once
    assert plans.get_plan("test-bill-free")["plan"] == "pro"
    assert execute_sql("SELECT count(*) AS n FROM stripe_events WHERE id = 'evt_test_dup_parallel'")[0]["n"] == 1


def test_events_out_of_order_end_in_stripes_current_state(client, fake_stripe):
    # Stripe's truth: the subscription was created, then cancelled. Events arrive deleted -> updated -> created.
    fake_stripe.subs[CUSTOMER] = [_sub("sub_free_user", "canceled")]
    for event_id, kind, status in (("evt_test_ooo_3", "customer.subscription.deleted", "canceled"),
                                   ("evt_test_ooo_2", "customer.subscription.updated", "active"),
                                   ("evt_test_ooo_1", "customer.subscription.created", "active")):
        assert _send(client, _event(event_id, kind, _sub("sub_free_user", status))).status_code == 200
    plan = plans.get_plan("test-bill-free")
    assert plan["plan"] == "free" and plan["status"] == "canceled"
    # A late checkout.session.completed for the old subscription can't bring Pro back either.
    session = {"id": "cs_late", "object": "checkout.session", "mode": "subscription", "customer": CUSTOMER,
               "client_reference_id": "test-bill-free"}
    _send(client, _event("evt_test_ooo_cs", "checkout.session.completed", session))
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_resubscribe_after_cancel_wins_over_old_subscription(client, fake_stripe):
    fake_stripe.subs[CUSTOMER] = [_sub("sub_old", "canceled", created=1), _sub("sub_new", "active", created=2)]
    # The old subscription's deletion event arrives after the new one was created.
    _send(client, _event("evt_test_resub_new", "customer.subscription.created", _sub("sub_new", "active", created=2)))
    _send(client, _event("evt_test_resub_old", "customer.subscription.deleted", _sub("sub_old", "canceled")))
    plan = plans.get_plan("test-bill-free")
    assert plan["plan"] == "pro"
    assert execute_sql("SELECT stripe_subscription_id FROM user_plans WHERE user_id = 'test-bill-free'")[0][
        "stripe_subscription_id"] == "sub_new"


def test_failed_payment_keeps_pro_for_the_grace_period_then_ends(client, fake_stripe):
    sub = _sub("sub_free_user", "past_due", period_start=_ts(2), period_end=_ts(-28))
    fake_stripe.subs[CUSTOMER] = [sub]
    invoice = {"id": "in_failed", "object": "invoice", "customer": CUSTOMER}
    assert _send(client, _event("evt_test_grace_1", "invoice.payment_failed", invoice)).status_code == 200
    assert plans.get_plan("test-bill-free")["plan"] == "pro"  # day 2 of 7: still Pro while Stripe retries
    # Day 8: Stripe still retrying (past_due), no new event needed: Pro has ended.
    sub["items"]["data"][0]["current_period_start"] = _ts(8)
    billing.sync_from_stripe("test-bill-free")
    assert plans.get_plan("test-bill-free")["plan"] == "free"
    # The retry succeeds: invoice.paid brings Pro back.
    sub["status"] = "active"
    assert _send(client, _event("evt_test_grace_2", "invoice.paid", invoice)).status_code == 200
    assert plans.get_plan("test-bill-free")["plan"] == "pro"
    # All retries fail: Stripe cancels (LAUNCH.md setting), the deletion event ends Pro.
    sub["status"] = "canceled"
    _send(client, _event("evt_test_grace_3", "customer.subscription.deleted", sub))
    assert plans.get_plan("test-bill-free")["plan"] == "free"


def test_billing_portal_session(client, fake_stripe, monkeypatch):
    calls = []
    fake_stripe.v1.billing_portal = SimpleNamespace(sessions=SimpleNamespace(
        create=lambda params, options=None: calls.append(params) or SimpleNamespace(url="https://billing.stripe.com/p/t")))
    monkeypatch.setenv("APP_URL", "https://app.example")
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_x")
    response = client.post("/api/billing-portal", headers=auth("tok-free"))
    assert response.status_code == 200 and response.json() == {"url": "https://billing.stripe.com/p/t"}
    assert calls[0]["customer"] == CUSTOMER and calls[0]["return_url"].startswith("https://app.example/")
    assert client.post("/api/billing-portal").status_code == 401


def test_portal_without_a_stripe_customer_is_refused(client, fake_stripe):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = 'test-bill-free'", ())
    assert client.post("/api/billing-portal", headers=auth("tok-free")).status_code == 400


def test_expired_or_unsigned_webhooks_are_rejected(client, stripe_env):
    event = _event("evt_test_old_sig", "customer.subscription.created", _sub("sub_free_user", "active"))
    payload = json.dumps(event).encode()
    old = int(time.time()) - 3600  # older than Stripe's 5-minute tolerance: a replayed capture
    sig = hmac.new(WEBHOOK_SECRET.encode(), f"{old}.{payload.decode()}".encode(), hashlib.sha256).hexdigest()
    replayed = client.post("/api/webhook", content=payload, headers={"stripe-signature": f"t={old},v1={sig}"})
    assert replayed.status_code == 400
    assert client.post("/api/webhook", content=payload).status_code == 400
    response = client.post("/api/webhook", content=b"not json", headers={"stripe-signature": "t=1,v1=x"})
    assert response.status_code == 400 and "Traceback" not in response.text
    assert not execute_sql("SELECT 1 FROM stripe_events WHERE id = 'evt_test_old_sig'")


def test_checkout_success_page_sync_shows_pro_before_the_webhook(client, fake_stripe):
    fake_stripe.subs[CUSTOMER] = [_sub("sub_free_user", "active")]
    assert client.get("/api/subscription", headers=auth("tok-free")).json()["plan"] == "free"
    data = client.get("/api/subscription?sync=true", headers=auth("tok-free")).json()
    assert data["plan"] == "pro" and data["status"] == "active"
