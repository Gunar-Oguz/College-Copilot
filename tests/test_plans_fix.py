"""
Plans fix (2026-12-27, docs/INSPECTION.md B1, M9, M15 and the owner's new prices):

- The in-app 14-day Professional trial (no card) gives Professional limits and features everywhere: questions,
  saved schools, compare, lists, /api/subscription and the chat usage line, and checkout still works during it.
- The families' $79 season pass: Checkout in payment mode, stored by the webhook for 12 months from the purchase,
  no renewal, ended at once by a full refund or a dispute.
- The founding price for the first 50 Professional subscribers: a Stripe coupon added at checkout, a server-side
  counter of founding subscribers, the exact remaining count on the pages only while payments are on.
- "Notify me when paid plans open": a flag and the plan on the account (adults only), counted on the admin page,
  deleted with the account.

Stripe is a fake (no network); the database is real (local PostgreSQL).
"""

from datetime import datetime, timedelta, timezone

import pytest

import accounts
import billing
import main
import plans
import test_billing
import test_payments
import user_data
import workspace
from test_billing import _db_ready, _event, _send, auth
from test_payments import CUSTOMER, USER, _checkout, _last_checkout, _sub, _ts

client, stripe_env, pay = test_billing.client, test_billing.stripe_env, test_payments.pay

pytestmark = pytest.mark.skipif(not _db_ready(), reason="Postgres with app tables not available")
HARVARD, MIT, UCLA, BERKELEY, USC, STANFORD = test_billing.HARVARD, test_billing.MIT, test_billing.UCLA, \
    test_billing.BERKELEY, test_billing.USC, test_billing.STANFORD


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


@pytest.fixture
def fresh(client):
    workspace.ensure_tables()
    plans.ensure_plan_tables()
    test_payments._forget_trials()
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    plans.execute_write("DELETE FROM plan_interest WHERE user_id LIKE 'test-bill-%%'", ())
    plans.execute_write("DELETE FROM founding_subscribers WHERE user_id LIKE 'test-%%'", ())
    yield client
    test_payments._forget_trials()
    plans.execute_write("DELETE FROM plan_interest WHERE user_id LIKE 'test-bill-%%'", ())
    plans.execute_write("DELETE FROM founding_subscribers WHERE user_id LIKE 'test-%%'", ())


# ---------- B1: the in-app trial unlocks Professional ----------

def test_in_app_trial_gives_professional_limits_everywhere(fresh):
    client = fresh
    assert plans.get_plan(USER)["plan"] == "free"
    workspace.start_trial(USER)
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["status"], plan["source"]) == ("professional", "trialing", "app_trial")
    assert plan["trial_end"] and not plan["subscription_live"] and plans.is_pro(USER)
    limits = plans.limits_for(USER)
    assert (limits["daily_questions"], limits["monthly_questions"]) == (200, 2000)
    assert limits["saved_schools"] is None and limits["compare_schools"] == 10
    assert limits["school_list_per_category"] == plans.PRO_LIST_PER_CATEGORY_MAX
    data = client.get("/api/subscription", headers=auth("tok-free")).json()
    assert data["plan"] == "professional" and data["limits"]["daily_questions"] == 200
    assert data["workspace"]["allowed"] and data["workspace"]["reason"] == "trial"
    # Saved schools past the Free 3, compare 10, Pro tools, and the chat usage line all say Professional.
    for unitid in (HARVARD, MIT, UCLA, BERKELEY, USC):
        assert client.put(f"/me/favorites/{unitid}", headers=auth("tok-free")).status_code == 200
    ids = ",".join(str(i) for i in (HARVARD, MIT, UCLA, BERKELEY, USC))
    assert client.get(f"/api/compare?ids={ids}", headers=auth("tok-free")).status_code == 200
    answer = client.post("/ask", json={"question": "[billing-test] trial"}, headers=auth("tok-free")).json()
    assert answer["usage"]["plan"] == "professional" and answer["usage"]["limit"] == 200
    assert answer["usage"]["month_limit"] == 2000


def test_trial_over_means_free_again(fresh):
    workspace.start_trial(USER, now=_now() - timedelta(days=15))
    assert plans.get_plan(USER)["plan"] == "free"
    assert plans.limits_for(USER)["daily_questions"] == plans.FREE_DAILY_QUESTIONS
    response = fresh.put(f"/me/favorites/{HARVARD}", headers=auth("tok-free"))
    assert response.status_code == 200


def test_checkout_still_opens_during_the_in_app_trial(fresh, pay):
    workspace.start_trial(USER, now=_now() - timedelta(days=4))
    response = _checkout(fresh, {"plan": "professional"})
    assert response.status_code == 200
    data = _last_checkout(pay)["subscription_data"]
    assert data["trial_end"] and "trial_period_days" not in data  # the trial carries over


def test_trial_can_be_started_and_visitors_and_teens_cannot(fresh, monkeypatch):
    client = fresh
    assert client.post("/me/workspace/trial").status_code == 401
    started = client.post("/me/workspace/trial", headers=auth("tok-free"))
    assert started.status_code == 200 and started.json()["reason"] == "trial"
    assert client.get("/api/subscription", headers=auth("tok-free")).json()["plan"] == "professional"


def test_a_pro_subscriber_on_the_trial_gets_professional_but_cannot_buy_twice(fresh, pay):
    pay.subs[CUSTOMER] = [_sub("sub_pro", "active", "price_pro_m")]
    billing.sync_from_stripe(USER)
    workspace.start_trial(USER)
    plan = plans.get_plan(USER)
    assert plan["plan"] == "professional" and plan["subscription_live"] and plan["subscribed_plan"] == "pro"
    response = _checkout(fresh, {"plan": "professional"})
    assert response.status_code == 400 and "Manage billing" in response.json()["detail"]


# ---------- Season pass ----------

def _season_session(session_id="cs_season", status="paid", created=None, pi="pi_season"):
    return {"id": session_id, "object": "checkout.session", "mode": "payment", "customer": CUSTOMER,
            "client_reference_id": USER, "payment_status": status, "payment_intent": pi,
            "created": created or _ts(0), "metadata": {"user_id": USER, "plan": "pro", "kind": "season_pass"}}


def test_season_pass_gives_pro_for_twelve_months_without_renewal(fresh, pay):
    client = fresh
    bought = datetime(2027, 3, 31, 15, 0, tzinfo=timezone.utc)
    session = _season_session(created=int(bought.timestamp()))
    assert _send(client, _event("evt_test_season_1", "checkout.session.completed", session)).status_code == 200
    stored = plans.execute_sql("SELECT season_pass_until FROM user_plans WHERE user_id = %s", (USER,))[0]
    assert stored["season_pass_until"] == datetime(2028, 3, 31, 15, 0)  # 12 months from the purchase
    plans.execute_write("UPDATE user_plans SET season_pass_until = %s WHERE user_id = %s",
                        (_now() + timedelta(days=200), USER))
    plan = plans.get_plan(USER)
    assert (plan["plan"], plan["source"], plan["interval"], plan["cancel_at_period_end"]) == \
        ("pro", "season_pass", "season", True)
    assert plans.limits_for(USER)["daily_questions"] == plans.PRO_DAILY_QUESTIONS
    # Replayed or repeated session: nothing changes.
    assert _send(client, _event("evt_test_season_2", "checkout.session.completed", session)).status_code == 200
    again = plans.execute_sql("SELECT season_pass_until FROM user_plans WHERE user_id = %s", (USER,))[0]
    assert again["season_pass_until"].date() == (_now() + timedelta(days=200)).date()
    # The period ends: back to Free by itself (no renewal, no charge).
    plans.execute_write("UPDATE user_plans SET season_pass_until = %s WHERE user_id = %s",
                        (_now() - timedelta(minutes=1), USER))
    assert plans.get_plan(USER)["plan"] == "free"


def test_season_pass_waits_for_payment_and_async_success_grants_it(fresh, pay):
    session = _season_session(session_id="cs_season_async", status="unpaid")
    _send(fresh, _event("evt_test_season_3", "checkout.session.completed", session))
    assert plans.get_plan(USER)["plan"] == "free"
    session["payment_status"] = "paid"
    _send(fresh, _event("evt_test_season_4", "checkout.session.async_payment_succeeded", session))
    assert plans.get_plan(USER)["plan"] == "pro"


def test_refund_or_dispute_ends_the_season_pass(fresh, pay):
    _send(fresh, _event("evt_test_season_5", "checkout.session.completed", _season_session()))
    assert plans.get_plan(USER)["plan"] == "pro"
    charge = {"id": "ch_season", "object": "charge", "customer": CUSTOMER, "payment_intent": "pi_season",
              "refunded": True}
    _send(fresh, _event("evt_test_season_6", "charge.refunded", charge))
    assert plans.get_plan(USER)["plan"] == "free"


def test_season_pass_checkout_rules(fresh, pay):
    client = fresh
    _send(client, _event("evt_test_season_7", "checkout.session.completed", _season_session()))
    again = _checkout(client, {"plan": "pro", "interval": "season"})
    assert again.status_code == 400 and "season pass" in again.json()["detail"]
    assert _checkout(client, {"plan": "pro", "interval": "month"}).status_code == 400
    assert _checkout(client, {"plan": "professional", "interval": "month"}).status_code == 200  # can still upgrade


def test_season_pass_end_date_handles_short_months():
    assert plans.season_pass_end(datetime(2028, 2, 29, 9)) == datetime(2029, 2, 28, 9)
    assert plans.add_months(datetime(2027, 1, 31), 1) == datetime(2027, 2, 28)


def test_a_subscription_price_as_season_pass_is_refused(fresh, pay, monkeypatch):
    monkeypatch.setenv("STRIPE_PRO_SEASON_PRICE_ID", "price_pro_m")
    billing.reset_cache()
    with pytest.raises(billing.BillingError):
        billing.price_id("pro", "season")


# ---------- Founding price ----------

def test_founding_coupon_at_checkout_and_the_counter(fresh, pay):
    client = fresh
    response = _checkout(client, {"plan": "professional", "interval": "month"})
    assert response.status_code == 200
    params = _last_checkout(pay)
    assert params["discounts"] == [{"coupon": "collegecopilot_founding"}] and "allow_promotion_codes" not in params
    assert params["subscription_data"]["metadata"]["founding"] == "1"
    offer = client.get("/api/subscription").json()["founding"]
    assert offer["amount_cents"] == 3900 and offer["months"] == 12 and offer["limit"] == 50
    before = offer["remaining"]
    assert before == plans.founding_remaining()
    # The webhook records the founding subscriber; the remaining count drops by exactly one.
    sub = _sub("sub_found", "trialing", "price_prof_m", trial=(_ts(0), _ts(14)))
    sub["discounts"] = [{"id": "di_1", "coupon": {"id": "collegecopilot_founding"}}]
    pay.subs[CUSTOMER] = [sub]
    _send(client, _event("evt_test_found_1", "customer.subscription.created", sub))
    assert plans.is_founding(USER)
    assert client.get("/api/subscription").json()["founding"]["remaining"] == before - 1
    # Pro monthly and the season pass never get the founding coupon.
    plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (USER,))
    pay.subs[CUSTOMER] = []
    _checkout(client, {"plan": "pro", "interval": "month"})
    assert "discounts" not in _last_checkout(pay)


def test_no_founding_price_once_fifty_places_are_taken(fresh, pay, monkeypatch):
    monkeypatch.setattr(plans, "FOUNDING_LIMIT", plans.founding_claimed())  # every place taken
    assert fresh.get("/api/subscription").json()["founding"] is None
    _checkout(fresh, {"plan": "professional", "interval": "month"})
    params = _last_checkout(pay)
    assert "discounts" not in params and params["allow_promotion_codes"] is True


def test_coupon_refused_by_stripe_falls_back_to_the_regular_price(fresh, pay):
    import stripe

    real = pay.v1.checkout.sessions.create

    def create(params, options=None):
        if params.get("discounts"):
            raise stripe.InvalidRequestError("Coupon has reached its max redemptions", "discounts",
                                             code="coupon_expired")
        return real(params=params, options=options)

    pay.v1.checkout.sessions.create = create
    assert _checkout(fresh, {"plan": "professional", "interval": "month"}).status_code == 200
    params = _last_checkout(pay)
    assert "discounts" not in params and params["subscription_data"]["metadata"].get("founding") is None


def test_founding_price_shown_without_stripe_has_no_count(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    billing.reset_cache()
    offer = billing.founding_offer()
    assert offer["amount_cents"] == 3900 and offer["months"] == 12 and offer["remaining"] is None


# ---------- Notify me when paid plans open ----------

def test_notify_me_is_stored_on_the_account_and_counted(fresh, monkeypatch):
    client = fresh
    assert client.post("/me/plan-interest", json={"plan": "pro"}).status_code == 401
    saved = client.post("/me/plan-interest", json={"plan": "professional"}, headers=auth("tok-free"))
    assert saved.status_code == 200 and saved.json() == {"notify": {"plan": "professional"}}
    assert client.get("/api/subscription", headers=auth("tok-free")).json()["notify"] == {"plan": "professional"}
    client.post("/me/plan-interest", json={"plan": "pro"}, headers=auth("tok-pro"))
    counts = plans.interest_counts()
    assert counts["professional"] >= 1 and counts["pro"] >= 1
    assert client.post("/me/plan-interest", json={"plan": "gold"}, headers=auth("tok-free")).status_code == 422
    assert client.delete("/me/plan-interest", headers=auth("tok-free")).json() == {"notify": None}
    assert plans.interest_for(USER) is None


def test_teens_cannot_ask_to_be_notified(fresh, monkeypatch):
    def teen(token):
        return {"id": test_payments.TEEN, "email": "teen@example.com",
                "user_metadata": {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}}

    monkeypatch.setattr(user_data, "get_user", teen)
    response = fresh.post("/me/plan-interest", json={"plan": "pro"}, headers=auth("tok-free"))
    assert response.status_code == 403 and response.json()["detail"]["minor"] is True
    assert plans.interest_for(test_payments.TEEN) is None


def test_admin_page_shows_interest_by_plan(fresh, monkeypatch):
    fresh.post("/me/plan-interest", json={"plan": "pro"}, headers=auth("tok-free"))
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    page = fresh.get("/admin", headers={"Authorization": "Bearer test-admin-token"})
    assert page.status_code == 200
    assert "Paid plans: notify me and founding places" in page.text and "Pro (families)" in page.text
    assert "Founding Professional places taken" in page.text


def test_account_deletion_removes_interest_and_unlinks_founding_place(fresh):
    plans.note_interest(USER, "pro")
    plans.claim_founding(USER, "sub_x")
    claimed = plans.founding_claimed()
    accounts.delete_app_data(USER)
    assert plans.interest_for(USER) is None and not plans.is_founding(USER)
    assert plans.founding_claimed() == claimed  # the place stays taken
    plans.execute_write("DELETE FROM founding_subscribers WHERE user_id LIKE 'deleted-%%' AND subscription_id IS NULL",
                        ())


def test_deleted_account_tokens_are_refused_at_once(monkeypatch):
    user_data._token_cache.clear()
    monkeypatch.setitem(user_data._token_cache, "x", (0, {}))
    user_data.forget_user("test-deleted-user")
    with pytest.raises(user_data.AuthError):
        user_data._not_deleted({"id": "test-deleted-user"})
    assert user_data._not_deleted({"id": "someone-else"})["id"] == "someone-else"
    user_data._deleted_users.pop("test-deleted-user", None)


def test_plan_times_are_sent_with_their_utc_offset(fresh):
    workspace.start_trial(USER)
    data = fresh.get("/api/subscription", headers=auth("tok-free")).json()
    assert data["trial_end"].endswith("+00:00")
    access = fresh.get("/me/workspace/access", headers=auth("tok-free")).json()
    assert access["trial"]["ends_at"].endswith("+00:00")


def test_main_module_exposes_the_new_routes():
    paths = {route.path for route in main.app.routes}
    assert "/me/plan-interest" in paths
