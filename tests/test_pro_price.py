"""
The Pro price the pages show (GET /api/subscription -> pro_price) must be the price checkout charges: the
Stripe price (STRIPE_PRICE_ID) when payments are on, PRICE_CENTS otherwise. Found in QA: it was always
PRICE_CENTS, so a $12 Stripe price would have been charged while every page said $9. No database needed.
"""

from types import SimpleNamespace

import pytest
import stripe

import billing


@pytest.fixture
def stripe_price(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_pro")
    for name in ("APP_URL", "RENDER"):
        monkeypatch.delenv(name, raising=False)
    for name in ("STRIPE_PRO_MONTHLY_PRICE_ID", "STRIPE_PRO_YEARLY_PRICE_ID", "STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID",
                 "STRIPE_PROFESSIONAL_YEARLY_PRICE_ID"):
        monkeypatch.delenv(name, raising=False)
    billing.reset_cache()
    calls = []

    def retrieve(price_id):
        calls.append(price_id)
        if fake.fail:
            raise stripe.APIConnectionError("down")
        return SimpleNamespace(id=price_id, livemode=False, unit_amount=fake.amount, currency="usd",
                               recurring=SimpleNamespace(interval="month"))

    fake = SimpleNamespace(amount=1200, fail=False, calls=calls,
                           v1=SimpleNamespace(prices=SimpleNamespace(retrieve=retrieve)))
    monkeypatch.setattr(billing, "client", lambda: fake)
    return fake


def test_price_shown_is_the_stripe_price_checkout_uses(stripe_price):
    assert billing.display_price() == {"amount_cents": 1200, "currency": "usd", "interval": "month"}
    assert billing.pro_price_id() == "price_pro"
    billing.display_price()
    assert stripe_price.calls == ["price_pro"]  # asked once, then cached


def test_without_stripe_the_code_price_is_shown(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    assert billing.display_price() == {"amount_cents": billing.PRICE_CENTS, "currency": "usd", "interval": "month"}


def test_stripe_outage_falls_back_and_is_not_retried_every_request(stripe_price):
    stripe_price.fail = True
    assert billing.display_price()["amount_cents"] == billing.PRICE_CENTS
    billing.display_price()
    assert len(stripe_price.calls) == 1  # waits PRICE_RETRY_SEC before asking Stripe again


def test_subscription_endpoint_reports_the_stripe_price(stripe_price, monkeypatch):
    from fastapi.testclient import TestClient

    import main
    import plans

    monkeypatch.setattr(plans, "get_plan", lambda user_id: {"plan": "free", "status": None})
    monkeypatch.setattr(plans, "limits_for", lambda user_id: {})
    monkeypatch.setattr(plans, "questions_today", lambda key: 0)
    data = TestClient(main.app).get("/api/subscription").json()
    assert data["pro_price"]["amount_cents"] == 1200
