"""
Payments (Stripe Billing) for the launch plans (owner prices 2026-12-27): Pro $14.99 monthly or the $79 season pass,
Professional $49 monthly with a 14-day trial and a founding coupon, an optional Professional yearly price. Stripe is a
fake (no network); the database is real. Builds on the fixtures in
tests/test_billing.py.

Covers: price ids per plan and interval (and the old env names), adults-only checkout, the trial rules (no double
trials with the in-app workspace trial), every webhook path we handle, signature failures on both webhook URLs,
idempotency, status -> plan mapping, limits switching on upgrade/downgrade, workspace access on trial/active/canceled,
the portal switch flow, Stripe Tax on/off and the prices the pages show.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import accounts
import billing
import plans
import test_billing
import user_data
import workspace
from database import execute_sql
from test_billing import FakeStripe, _db_ready, _event, _send, _signed, auth

client, stripe_env = test_billing.client, test_billing.stripe_env

pytestmark = pytest.mark.skipif(not _db_ready(), reason="Postgres with app tables not available")
USER = "test-bill-free"
TEEN = "test-bill-teen"
CUSTOMER = "cus_test-bill-free"
PRICE_IDS = {"STRIPE_PRO_MONTHLY_PRICE_ID": ("price_pro_m", "month", 1499),
             "STRIPE_PRO_SEASON_PRICE_ID": ("price_pro_s", None, 7900),  # one-time: the season pass
             "STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID": ("price_prof_m", "month", 4900)}


class PayStripe(FakeStripe):
    """FakeStripe plus priced prices, subscription retrieve and portal sessions."""

    def __init__(self):
        super().__init__()
        self.prices = {pid: (interval, amount) for pid, interval, amount in PRICE_IDS.values()}
        self.prices["price_prof_y"] = ("year", 49000)
        self.prices["price_pro_y"] = ("year", 19900)  # an old Pro yearly price: existing subscribers keep it
        # The founding coupon scripts/stripe_setup.py creates: $10 off for 12 months, 50 redemptions.
        self.coupon = {"id": "collegecopilot_founding", "object": "coupon", "amount_off": 1000, "currency": "usd",
                       "duration": "repeating", "duration_in_months": 12, "max_redemptions": 50, "valid": True,
                       "livemode": False}
        ns = SimpleNamespace
        self.v1.prices = ns(retrieve=self._price, list=lambda params: ns(data=[]))
        self.v1.coupons = ns(retrieve=self._coupon)
        self.v1.subscriptions.retrieve = self._retrieve
        self.v1.billing_portal = ns(sessions=ns(create=self._portal))

    def _price(self, price_id):
        self.calls.append(("prices.retrieve", price_id))
        interval, amount = self.prices[price_id]
        return SimpleNamespace(id=price_id, livemode=False, unit_amount=amount, currency="usd",
                               recurring=SimpleNamespace(interval=interval) if interval else None)

    def _coupon(self, coupon_id):
        self.calls.append(("coupons.retrieve", coupon_id))
        if not self.coupon or coupon_id != self.coupon["id"]:
            raise KeyError(coupon_id)
        return dict(self.coupon)

    def _retrieve(self, sub_id):
        for subs in self.subs.values():
            for s in subs:
                if s["id"] == sub_id:
                    return dict(s)
        raise KeyError(sub_id)

    def _portal(self, params):
        self.calls.append(("portal", params))
        return SimpleNamespace(url="https://billing.stripe.com/p/session/test")


@pytest.fixture
def pay(stripe_env, monkeypatch):
    for name, (pid, _, _) in PRICE_IDS.items():
        monkeypatch.setenv(name, pid)
    fake = PayStripe()
    monkeypatch.setattr(billing, "client", lambda: fake)
    workspace.ensure_tables()
    _forget_trials()
    yield fake
    _forget_trials()


def _forget_trials():
    for uid in (USER, "test-bill-pro"):
        workspace._run(uid, "DELETE FROM user_workspace WHERE user_id = %s", (uid,))
    accounts.ensure_account_tables()
    plans.execute_write("DELETE FROM user_activity WHERE user_id = ANY(%s)", ([USER, TEEN],))
    accounts._minors_noted.difference_update({USER, TEEN})


def _sub(sub_id, status, price="price_pro_m", interval="month", created=1, cancel=False, trial=None,
         period_start=None, period_end=1893456000, lookup_key=None):
    item = {"id": "si_" + sub_id, "object": "subscription_item", "current_period_end": period_end,
            "price": {"id": price, "lookup_key": lookup_key, "recurring": {"interval": interval}}}
    if period_start:
        item["current_period_start"] = period_start
    sub = {"id": sub_id, "object": "subscription", "customer": CUSTOMER, "status": status, "created": created,
           "cancel_at_period_end": cancel, "metadata": {}, "items": {"object": "list", "data": [item]}}
    if trial:
        sub["trial_start"], sub["trial_end"] = trial
    return sub


def _ts(days: float) -> int:
    return int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp())


def _checkout(client, body=None, token="tok-free"):
    return client.post("/api/create-checkout-session", json=body, headers=auth(token))


def _last_checkout(fake):
    return fake.called("checkout")[-1][1]


# ---------- Checkout ----------

def test_checkout_uses_the_price_for_each_plan_and_interval(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    plans.execute_write("DELETE FROM founding_subscribers WHERE user_id = %s", (USER,))
    for body, price in (({"plan": "pro", "interval": "month"}, "price_pro_m"),
                        ({"plan": "professional", "interval": "month"}, "price_prof_m"),
                        (None, "price_pro_m")):  # old clients send no body: Pro monthly
        assert _checkout(client, body).status_code == 200, body
        params = _last_checkout(pay)
        assert params["line_items"] == [{"price": price, "quantity": 1}]
        assert params["mode"] == "subscription" and params["payment_method_collection"] == "always"
        assert params["subscription_data"]["metadata"]["user_id"] == USER
        assert "automatic_tax" not in params  # Stripe Tax is off by default
    assert _checkout(client, {"plan": "pro", "interval": "season"}).status_code == 200
    params = _last_checkout(pay)
    assert params["mode"] == "payment" and params["line_items"] == [{"price": "price_pro_s", "quantity": 1}]
    assert params["metadata"] == {"user_id": USER, "plan": "pro", "interval": "season", "kind": "season_pass"}
    assert "subscription_data" not in params and "payment_method_collection" not in params
    keys = {c[2]["idempotency_key"].rsplit("-", 1)[0] for c in pay.called("checkout")}
    assert keys == {f"checkout-{USER}-pro-month", f"checkout-{USER}-professional-month-founding",
                    f"checkout-{USER}-pro-season"}


def test_only_pro_gets_no_trial_and_professional_gets_fourteen_days(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    _checkout(client, {"plan": "pro", "interval": "month"})
    assert "trial_period_days" not in _last_checkout(pay)["subscription_data"]
    _checkout(client, {"plan": "professional", "interval": "month"})
    data = _last_checkout(pay)["subscription_data"]
    assert data["trial_period_days"] == 14
    assert data["trial_settings"] == {"end_behavior": {"missing_payment_method": "cancel"}}


def test_a_used_in_app_trial_means_no_stripe_trial(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=20)
    workspace.start_trial(USER, now=past)  # ended 6 days ago
    _checkout(client, {"plan": "professional"})
    data = _last_checkout(pay)["subscription_data"]
    assert "trial_period_days" not in data and "trial_end" not in data


def test_a_running_in_app_trial_carries_over_to_its_end_date(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    started = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) - timedelta(days=4)
    workspace.start_trial(USER, now=started)  # 10 days left
    _checkout(client, {"plan": "professional"})
    data = _last_checkout(pay)["subscription_data"]
    ends = int((started + timedelta(days=14)).replace(tzinfo=timezone.utc).timestamp())
    assert data["trial_end"] == ends and "trial_period_days" not in data
    preview = client.get("/api/subscription", headers=auth("tok-free")).json()["professional_trial"]
    assert preview["days"] == 10 and preview["ends_at"]


def test_an_in_app_trial_with_under_two_days_left_bills_now(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    workspace.start_trial(USER, now=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=13))
    _checkout(client, {"plan": "professional"})
    data = _last_checkout(pay)["subscription_data"]
    assert "trial_end" not in data and "trial_period_days" not in data


def test_an_earlier_stripe_trial_means_no_second_trial(client, pay):
    pay.subs[CUSTOMER] = [_sub("sub_old", "canceled", "price_prof_m", trial=(_ts(-60), _ts(-46)))]
    _checkout(client, {"plan": "professional"})
    data = _last_checkout(pay)["subscription_data"]
    assert "trial_period_days" not in data and "trial_end" not in data


def test_minors_cannot_buy_and_see_ask_a_parent(client, pay, monkeypatch):
    def teen(token):
        return {"id": TEEN, "email": "teen@example.com",
                "user_metadata": {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}}

    monkeypatch.setattr(user_data, "get_user", teen)
    response = _checkout(client, {"plan": "pro"})
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["minor"] is True and "parent or guardian" in detail["message"]
    assert not pay.called("checkout") and not pay.called("customers.create")
    assert client.get("/api/subscription", headers=auth("tok-free")).json()["can_purchase"] is False


def test_adults_can_purchase_and_visitors_are_asked_to_sign_in(client, pay):
    assert client.get("/api/subscription", headers=auth("tok-free")).json()["can_purchase"] is True
    assert client.get("/api/subscription").json()["can_purchase"] is None
    assert client.post("/api/create-checkout-session", json={"plan": "pro"}).status_code == 401


def test_bad_plan_names_are_refused(client, pay):
    assert _checkout(client, {"plan": "enterprise"}).status_code == 422
    assert _checkout(client, {"plan": "pro", "interval": "week"}).status_code == 422


def test_professional_yearly_is_off_until_its_price_id_is_set(client, pay, monkeypatch):
    monkeypatch.setenv("APP_URL", "https://collegecopilot.example")  # production: no lookup-key fallback
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    response = _checkout(client, {"plan": "professional", "interval": "year"})
    assert response.status_code == 400 and not pay.called("checkout")
    assert client.get("/api/subscription").json()["prices"]["professional"]["year"] is None
    monkeypatch.setenv("STRIPE_PROFESSIONAL_YEARLY_PRICE_ID", "price_prof_y")
    billing.reset_cache()
    assert _checkout(client, {"plan": "professional", "interval": "year"}).status_code == 200
    assert _last_checkout(pay)["line_items"][0]["price"] == "price_prof_y"
    shown = client.get("/api/subscription").json()["prices"]["professional"]["year"]
    assert shown == {"amount_cents": 49000, "currency": "usd", "interval": "year", "trial_days": 14}


def test_production_needs_every_required_price_id(client, pay, monkeypatch):
    monkeypatch.setenv("APP_URL", "https://collegecopilot.example")
    monkeypatch.delenv("STRIPE_PRO_SEASON_PRICE_ID")
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    assert _checkout(client, {"plan": "pro", "interval": "season"}).status_code == 400
    assert _checkout(client, {"plan": "pro", "interval": "year"}).status_code == 400  # no Pro yearly any more
    assert _checkout(client, {"plan": "pro", "interval": "month"}).status_code == 200


def test_old_stripe_price_id_still_works_for_pro_monthly(client, pay, monkeypatch):
    monkeypatch.delenv("STRIPE_PRO_MONTHLY_PRICE_ID")
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_pro_m")
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    assert _checkout(client, {"plan": "pro"}).status_code == 200
    assert _last_checkout(pay)["line_items"][0]["price"] == "price_pro_m"


def test_a_yearly_price_in_the_monthly_setting_is_refused(client, pay, monkeypatch):
    monkeypatch.setenv("STRIPE_PRO_MONTHLY_PRICE_ID", "price_pro_y")
    with pytest.raises(billing.BillingError):
        billing.price_id("pro", "month")


def test_stripe_tax_when_turned_on(client, pay, monkeypatch):
    monkeypatch.setenv("STRIPE_AUTOMATIC_TAX", "on")
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    _checkout(client, {"plan": "pro"})
    params = _last_checkout(pay)
    assert params["automatic_tax"] == {"enabled": True}
    assert params["customer_update"] == {"address": "auto", "name": "auto"}


def test_paid_users_are_sent_to_manage_billing_instead_of_a_second_checkout(client, pay):
    response = _checkout(client, {"plan": "professional"}, token="tok-pro")
    assert response.status_code == 400 and "Manage billing" in response.json()["detail"]
    assert not pay.called("checkout")


# ---------- Prices the pages show ----------

def test_launch_prices_are_shown_without_stripe(client, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    billing.reset_cache()
    prices = client.get("/api/subscription").json()["prices"]
    assert prices["pro"]["month"]["amount_cents"] == 1499 and "year" not in prices["pro"]
    assert prices["pro"]["season"] == {"amount_cents": 7900, "currency": "usd", "interval": "season", "months": 12}
    assert prices["professional"]["month"] == {"amount_cents": 4900, "currency": "usd", "interval": "month",
                                               "trial_days": 14}
    assert prices["professional"]["year"] is None
    assert client.get("/api/subscription").json()["payments_enabled"] is False


def test_stripe_prices_are_shown_when_payments_are_on(client, pay):
    pay.prices["price_pro_m"] = ("month", 3499)
    prices = client.get("/api/subscription").json()["prices"]
    assert prices["pro"]["month"]["amount_cents"] == 3499
    client.get("/api/subscription")
    assert len(pay.called("prices.retrieve")) == 3  # each price is asked once per process


# ---------- Webhooks ----------

def test_signature_failures_on_both_webhook_urls(client, pay):
    payload, _ = _signed(_event("evt_test_pay_sig", "customer.subscription.created", _sub("sub_a", "active")))
    for path in ("/api/webhook", "/stripe/webhook"):
        assert client.post(path, content=payload, headers={"stripe-signature": "t=1,v1=bad"}).status_code == 400
        assert client.post(path, content=payload).status_code == 400  # no signature at all
    assert plans.get_plan(USER)["plan"] == "free"


def test_alias_url_processes_events_once(client, pay):
    pay.subs[CUSTOMER] = [_sub("sub_a", "active", "price_pro_y", "year")]
    payload, sig = _signed(_event("evt_test_pay_alias", "customer.subscription.created", _sub("sub_a", "active")))
    for _ in range(3):
        assert client.post("/stripe/webhook", content=payload, headers={"stripe-signature": sig}).status_code == 200
    assert len(pay.called("subscriptions.list")) == 1
    plan = plans.get_plan(USER)
    assert plan["plan"] == "pro" and plan["interval"] == "year"


def test_professional_trial_through_to_cancel(client, pay):
    trial = (_ts(0), _ts(14))
    subs = pay.subs[CUSTOMER] = [_sub("sub_p", "trialing", "price_prof_m", trial=trial)]
    session = {"id": "cs_p", "object": "checkout.session", "mode": "subscription", "customer": CUSTOMER,
               "client_reference_id": USER}
    assert _send(client, _event("evt_test_pay_t1", "checkout.session.completed", session)).status_code == 200
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["status"]) == ("professional", "trialing") and plan["trial_end"]
    found = workspace.access(USER, touch=False)
    assert found["allowed"] and found["reason"] == "professional"
    assert plans.limits_for(USER)["daily_questions"] == 200
    # The Stripe trial used up the account's one trial: no in-app trial later.
    assert workspace.trial_state(USER)["used"]
    with pytest.raises(workspace.WorkspaceError):
        plans.execute_write("UPDATE user_plans SET plan = 'free', status = 'canceled' WHERE user_id = %s", (USER,))
        workspace.start_trial(USER)
    # Trial ending soon: just synced and logged (Stripe emails the reminder).
    assert _send(client, _event("evt_test_pay_t2", "customer.subscription.trial_will_end", subs[0])).status_code == 200
    assert plans.get_plan(USER)["plan"] == "professional"
    # Trial converts: invoice paid, active.
    subs[0]["status"] = "active"
    invoice = {"id": "in_p", "object": "invoice", "customer": CUSTOMER}
    assert _send(client, _event("evt_test_pay_t3", "invoice.paid", invoice)).status_code == 200
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["status"], plan["trial_end"]) == ("professional", "active", None)
    # Cancel at period end: still Professional until the end.
    subs[0]["cancel_at_period_end"] = True
    _send(client, _event("evt_test_pay_t4", "customer.subscription.updated", subs[0]))
    plan = plans.get_plan(USER)
    assert plan["plan"] == "professional" and plan["cancel_at_period_end"] is True
    assert workspace.access(USER, touch=False)["allowed"]
    # Period over: deleted. Workspace closes, limits fall back to Free.
    subs[0]["status"] = "canceled"
    _send(client, _event("evt_test_pay_t5", "customer.subscription.deleted", subs[0]))
    assert plans.get_plan(USER)["plan"] == "free"
    found = workspace.access(USER, touch=False)
    assert not found["allowed"] and found["reason"] == "trial_ended" and not found["trial_available"]
    assert plans.limits_for(USER)["daily_questions"] == plans.FREE_DAILY_QUESTIONS


def test_failed_renewal_grace_then_unpaid(client, pay):
    subs = pay.subs[CUSTOMER] = [_sub("sub_r", "active", "price_pro_m")]
    billing.sync_from_stripe(USER)
    assert plans.limits_for(USER)["daily_questions"] == 60
    subs[0]["status"] = "past_due"
    subs[0]["items"]["data"][0]["current_period_start"] = _ts(-2)
    invoice = {"id": "in_r", "object": "invoice", "customer": CUSTOMER}
    assert _send(client, _event("evt_test_pay_r1", "invoice.payment_failed", invoice)).status_code == 200
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["status"]) == ("pro", "past_due")  # 7-day grace
    subs[0]["items"]["data"][0]["current_period_start"] = _ts(-8)
    _send(client, _event("evt_test_pay_r2", "invoice.payment_action_required", invoice))
    assert plans.get_plan(USER)["plan"] == "free"  # grace over
    assert plans.get_plan(USER)["subscribed_plan"] == "pro"  # the menu can still say "your Pro payment failed"
    subs[0]["status"] = "unpaid"
    _send(client, _event("evt_test_pay_r3", "customer.subscription.updated", subs[0]))
    plan = plans.get_plan(USER)
    assert plan["plan"] == "free" and plan["status"] == "unpaid"


@pytest.mark.parametrize("status,paid", [("active", True), ("trialing", True), ("past_due", True),
                                         ("unpaid", False), ("canceled", False), ("incomplete", False),
                                         ("incomplete_expired", False), ("paused", False)])
def test_status_to_plan_mapping(client, pay, status, paid):
    pay.subs[CUSTOMER] = [_sub("sub_m", status, "price_prof_m", period_start=_ts(-1))]
    billing.sync_from_stripe(USER)
    assert plans.get_plan(USER)["plan"] == ("professional" if paid else "free")
    assert workspace.access(USER, touch=False)["allowed"] is paid


def test_plan_comes_from_the_price(pay, monkeypatch):
    assert billing.paid_plan_for(_sub("s", "active", "price_prof_m")) == "professional"
    assert billing.paid_plan_for(_sub("s", "active", "price_pro_y", "year")) == "pro"
    monkeypatch.setenv("STRIPE_PROFESSIONAL_YEARLY_PRICE_ID", "price_prof_y")
    assert billing.paid_plan_for(_sub("s", "active", "price_prof_y", "year")) == "professional"
    monkeypatch.setenv("STRIPE_PROFESSIONAL_PRICE_IDS", "price_legacy_prof")
    assert billing.paid_plan_for(_sub("s", "active", "price_legacy_prof")) == "professional"
    assert billing.paid_plan_for(_sub("s", "active", "price_x", lookup_key="collegecopilot_professional_x")) \
        == "professional"
    assert billing.interval_for(_sub("s", "active", "price_pro_y", "year")) == "year"


def test_upgrade_and_downgrade_switch_limits(client, pay):
    subs = pay.subs[CUSTOMER] = [_sub("sub_u", "active", "price_pro_m")]
    _send(client, _event("evt_test_pay_u1", "customer.subscription.created", subs[0]))
    assert plans.limits_for(USER)["daily_questions"] == 60 and plans.limits_for(USER)["monthly_questions"] == 800
    assert not workspace.access(USER, touch=False)["allowed"]  # Pro has no workspace
    subs[0]["items"]["data"][0]["price"] = {"id": "price_prof_m", "recurring": {"interval": "month"}}
    _send(client, _event("evt_test_pay_u2", "customer.subscription.updated", subs[0]))
    limits = plans.limits_for(USER)
    assert (limits["plan"], limits["daily_questions"], limits["monthly_questions"]) == ("professional", 200, 2000)
    assert workspace.access(USER, touch=False)["allowed"]
    subs[0]["items"]["data"][0]["price"] = {"id": "price_pro_y", "recurring": {"interval": "year"}}
    _send(client, _event("evt_test_pay_u3", "customer.subscription.updated", subs[0]))
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["interval"]) == ("pro", "year")
    assert plans.limits_for(USER)["daily_questions"] == 60
    data = client.get("/api/subscription", headers=auth("tok-free")).json()
    assert data["plan"] == "pro" and data["interval"] == "year" and data["limits"]["daily_questions"] == 60


def test_unknown_events_are_acknowledged(client, pay):
    assert _send(client, _event("evt_test_pay_x", "product.updated", {"id": "prod_1"})).status_code == 200
    assert execute_sql("SELECT 1 FROM stripe_events WHERE id = 'evt_test_pay_x'")


# ---------- Portal ----------

def test_portal_and_switch_flow(client, pay, monkeypatch):
    pay.subs[CUSTOMER] = [_sub("sub_s", "active", "price_pro_m")]
    billing.sync_from_stripe(USER)
    response = client.post("/api/billing-portal", headers={**auth("tok-free"), "Origin": "https://app.example"})
    assert response.json() == {"url": "https://billing.stripe.com/p/session/test"}
    params = pay.called("portal")[-1][1]
    assert params == {"customer": CUSTOMER, "return_url": "https://app.example/pricing"}
    monkeypatch.setenv("STRIPE_PORTAL_CONFIGURATION_ID", "bpc_123")
    client.post("/api/billing-portal", json={"plan": "professional", "interval": "month"}, headers=auth("tok-free"))
    params = pay.called("portal")[-1][1]
    assert params["configuration"] == "bpc_123"
    flow = params["flow_data"]
    assert flow["type"] == "subscription_update_confirm"
    assert flow["subscription_update_confirm"] == {
        "subscription": "sub_s", "items": [{"id": "si_sub_s", "price": "price_prof_m", "quantity": 1}]}
    same = client.post("/api/billing-portal", json={"plan": "pro", "interval": "month"}, headers=auth("tok-free"))
    assert same.status_code == 400 and "already on that plan" in same.json()["detail"]


def test_portal_needs_a_billing_account(client, pay):
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    assert client.post("/api/billing-portal", headers=auth("tok-free")).status_code == 400
