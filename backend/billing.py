"""
Stripe billing for CollegeCopilot Pro ($9/month).

- Checkout Sessions (mode=subscription) for signing up, the Customer Portal for managing billing.
- Each user gets a Stripe Customer before checkout; its id is stored in user_plans, so every
  subscription event maps back to our user through the customer (metadata is only a fallback).
- Webhooks are verified with STRIPE_WEBHOOK_SECRET and processed once per event id. An event id is
  only kept once it was processed, so if processing fails, Stripe's retry is processed again.
- Events are only a signal: sync_customer() reads the customer's subscriptions straight from Stripe
  and stores the best one, so late or out-of-order events can't overwrite newer state.
- Disputes, early fraud warnings and full refunds cancel the subscription right away.
- sync_from_stripe() refreshes a user's plan from Stripe (used after checkout, so the success page
  is right even before the webhook arrives).

Environment: STRIPE_SECRET_KEY (a restricted rk_ key is recommended), STRIPE_WEBHOOK_SECRET,
STRIPE_PRICE_ID (required in production; locally the price is found or created by lookup key).
"""

import logging
import os
import time
from datetime import datetime, timezone

import stripe

import plans

logger = logging.getLogger(__name__)

PRICE_LOOKUP_KEY = "collegecopilot_pro_monthly"
PRICE_CENTS = 900
INTEGRATION_ID = "collegecopilot_pro_checkout_qmxvtrkd"
CHECKOUT_WINDOW = 600  # seconds; one idempotency key per user per 10 minutes
CHECKOUT_EXPIRES = 30 * 60  # Stripe's minimum lifetime for a Checkout Session
ENDED_STATUSES = {"canceled", "incomplete_expired"}

_client = None
_price_id = None
_price_info: dict = {}  # amount, currency and interval of the Stripe price checkout charges (see display_price)
_price_retry_at = 0.0
PRICE_RETRY_SEC = 300


class BillingError(Exception):
    pass


class WebhookFailed(Exception):
    """Processing a verified event failed; the endpoint answers 500 so Stripe retries it."""


def _plain(obj) -> dict:
    """Stripe objects aren't dicts in stripe-python 16; read fields from a plain copy."""
    return obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)


def configured() -> bool:
    return bool(os.getenv("STRIPE_SECRET_KEY"))


def live_key() -> bool:
    """True for live-mode keys (sk_live_ / rk_live_)."""
    return os.getenv("STRIPE_SECRET_KEY", "").startswith(("sk_live_", "rk_live_"))


def production() -> bool:
    """Public deployment: an https APP_URL, a live key, or running on Render."""
    return os.getenv("APP_URL", "").startswith("https://") or live_key() or bool(os.getenv("RENDER"))


def client() -> stripe.StripeClient:
    global _client
    if _client is None:
        if not configured():
            raise BillingError("Payments aren't set up on this server yet.")
        _client = stripe.StripeClient(os.environ["STRIPE_SECRET_KEY"])
    return _client


def _check_ready() -> None:
    """Refuse to start payments on a half-configured production server."""
    if production() and not os.getenv("APP_URL"):
        logger.error("Set APP_URL before taking payments in production")
        raise BillingError("Payments aren't set up on this server yet.")


def _check_mode(price) -> None:
    livemode = bool(getattr(price, "livemode", False))
    if livemode != live_key():
        logger.error("Stripe price %s is in %s mode but the key is not", price.id, "live" if livemode else "test")
        raise BillingError("Payments aren't set up on this server yet.")


def _remember_price(price) -> None:
    """Keep the amount of the price checkout uses, so the pages show what Stripe will actually charge."""
    global _price_info
    amount = getattr(price, "unit_amount", None)
    recurring = getattr(price, "recurring", None)
    interval = getattr(recurring, "interval", None) if recurring is not None else None
    if isinstance(recurring, dict):
        interval = recurring.get("interval")
    if isinstance(amount, int):
        _price_info = {"id": price.id, "amount_cents": amount, "currency": getattr(price, "currency", None) or "usd",
                       "interval": interval or "month"}


def display_price() -> dict:
    """The Pro price the pages show (GET /api/subscription): the Stripe price checkout charges when payments
    are on, else PRICE_CENTS. Without this, a STRIPE_PRICE_ID with another amount would be charged while the
    pages still said PRICE_CENTS. Stripe is asked once per process (again after PRICE_RETRY_SEC on failure)."""
    global _price_retry_at
    stale = not _price_id or _price_info.get("id") != _price_id
    if configured() and stale and time.monotonic() >= _price_retry_at:
        try:
            pro_price_id()
        except (BillingError, stripe.StripeError) as e:
            _price_retry_at = time.monotonic() + PRICE_RETRY_SEC
            logger.warning("Could not read the Pro price from Stripe: %s", type(e).__name__)
    if configured() and _price_id and _price_info.get("id") == _price_id:
        return {k: _price_info[k] for k in ("amount_cents", "currency", "interval")}
    return {"amount_cents": PRICE_CENTS, "currency": "usd", "interval": "month"}


def pro_price_id() -> str:
    """The $9/month Pro price: STRIPE_PRICE_ID, or (locally) found / created by lookup key."""
    global _price_id
    if _price_id:
        return _price_id
    if os.getenv("STRIPE_PRICE_ID"):
        price = client().v1.prices.retrieve(os.environ["STRIPE_PRICE_ID"])
        _check_mode(price)
        _remember_price(price)
        _price_id = price.id
        return _price_id
    if production():
        logger.error("Set STRIPE_PRICE_ID in production (prices are only auto-created locally)")
        raise BillingError("Payments aren't set up on this server yet.")
    found = client().v1.prices.list(params={"lookup_keys": [PRICE_LOOKUP_KEY], "active": True, "limit": 1})
    if found.data:
        _check_mode(found.data[0])
        _remember_price(found.data[0])
        _price_id = found.data[0].id
        return _price_id
    product = client().v1.products.create(params={
        "name": "CollegeCopilot Pro",
        "description": "Unlimited AI questions, unlimited saved schools, 10-school compare, deadline "
                       "calendar, CSV export, all reviews, fit analysis and application checklists.",
    })
    price = client().v1.prices.create(params={
        "product": product.id,
        "currency": "usd",
        "unit_amount": PRICE_CENTS,
        "recurring": {"interval": "month"},
        "lookup_key": PRICE_LOOKUP_KEY,
        "nickname": "Pro monthly",
    })
    _check_mode(price)
    _remember_price(price)
    _price_id = price.id
    return _price_id


def _customer_for(user_id: str, email: str | None) -> str:
    customer_id = plans.customer_id_for(user_id)
    if customer_id:
        return customer_id
    window = int(time.time() // CHECKOUT_WINDOW)
    customer = client().v1.customers.create(params={
        "email": email or None,
        "metadata": {"user_id": user_id},
    }, options={"idempotency_key": f"customer-{user_id}-{window}"})
    plans.save_customer(user_id, customer.id)
    return customer.id


def _subscriptions(customer_id: str) -> list[dict]:
    found = client().v1.subscriptions.list(params={"customer": customer_id, "status": "all", "limit": 100})
    return [_plain(s) for s in found.data]


def best_subscription(subscriptions: list[dict]) -> dict | None:
    """The newest live subscription (status in PRO_STATUSES), otherwise the newest one."""
    live = [s for s in subscriptions if s.get("status") in plans.PRO_STATUSES]
    pool = live or subscriptions
    return max(pool, key=lambda s: s.get("created") or 0) if pool else None


def create_checkout_session(user_id: str, email: str | None, origin: str) -> str:
    """URL of a Stripe Checkout page for the Pro subscription."""
    if plans.is_pro(user_id):
        raise BillingError("You are already on Pro.")
    _check_ready()
    customer_id = _customer_for(user_id, email)
    # Ask Stripe too: a subscription may exist that our database hasn't heard about yet.
    subscriptions = _subscriptions(customer_id)
    best = best_subscription(subscriptions)
    if best and best.get("status") in plans.PRO_STATUSES:
        _store_subscription(best, user_id)
        if best["status"] == "past_due":
            raise BillingError("Your last Pro payment didn't go through. Update your card under Manage billing.")
        raise BillingError("You are already on Pro.")
    # Same user within 10 minutes (double clicks, two tabs) gets the same session back.
    window = int(time.time() // CHECKOUT_WINDOW)
    session = client().v1.checkout.sessions.create(params={
        "mode": "subscription",
        "customer": customer_id,
        "client_reference_id": user_id,
        "line_items": [{"price": pro_price_id(), "quantity": 1}],
        "subscription_data": {"metadata": {"user_id": user_id}},
        "allow_promotion_codes": True,
        "success_url": f"{origin}/pricing?success=true&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{origin}/pricing?cancelled=true",
        "integration_identifier": INTEGRATION_ID,
        # Fixed per window so a retried request has the same parameters; always 30-40 minutes away.
        "expires_at": (window + 1) * CHECKOUT_WINDOW + CHECKOUT_EXPIRES,
    }, options={"idempotency_key": f"checkout-{user_id}-{window}"})
    return session.url


def create_portal_session(user_id: str, origin: str) -> str:
    customer_id = plans.customer_id_for(user_id)
    if not customer_id:
        raise BillingError("No billing account yet. Upgrade to Pro first.")
    _check_ready()
    portal = client().v1.billing_portal.sessions.create(params={
        "customer": customer_id, "return_url": f"{origin}/pricing",
    })
    return portal.url


def cancel_subscription(user_id: str) -> dict:
    """Cancel at the end of the current billing period (Pro stays on until then)."""
    rows = plans.execute_write("SELECT stripe_subscription_id FROM user_plans WHERE user_id = %s", (user_id,))
    subscription_id = rows[0]["stripe_subscription_id"] if rows else None
    if not subscription_id or not plans.is_pro(user_id):
        raise BillingError("You don't have an active Pro subscription.")
    subscription = client().v1.subscriptions.update(subscription_id, params={"cancel_at_period_end": True})
    _store_subscription(subscription, user_id)
    return plans.get_plan(user_id)


def delete_customer_billing(user_id: str) -> dict:
    """For account deletion: cancel any subscription right away and delete the Stripe customer."""
    customer_id = plans.customer_id_for(user_id)
    if not customer_id:
        return {"customer": None, "cancelled": []}
    cancelled = []
    for subscription in _subscriptions(customer_id):
        if subscription.get("status") not in ENDED_STATUSES:
            client().v1.subscriptions.cancel(subscription["id"])
            cancelled.append(subscription["id"])
            logger.info("Cancelled subscription %s (account deletion)", subscription["id"])
    try:
        client().v1.customers.delete(customer_id)
    except stripe.InvalidRequestError as e:
        if getattr(e, "code", None) != "resource_missing":
            raise
    logger.info("Deleted Stripe customer %s (account deletion)", customer_id)
    plans.forget_customer(customer_id)
    return {"customer": customer_id, "cancelled": cancelled}


def _period(subscription, field: str = "current_period_end") -> datetime | None:
    """current_period_start/_end live on subscription items in recent API versions."""
    value = subscription.get(field)
    if not value:
        items = (subscription.get("items") or {}).get("data") or []
        value = items[0].get(field) if items else None
    return datetime.fromtimestamp(value, tz=timezone.utc).replace(tzinfo=None) if value else None


def paid_plan_for(subscription: dict) -> str:
    """'professional' when the subscription's price is a Professional price, else 'pro'.

    A Professional price is one listed in STRIPE_PROFESSIONAL_PRICE_IDS (comma-separated price_... ids) or one whose
    lookup key starts with collegecopilot_professional (docs/finance/PRICING_AND_AI_ACCESS.md section 5.1)."""
    professional_ids = {p.strip() for p in os.getenv("STRIPE_PROFESSIONAL_PRICE_IDS", "").split(",") if p.strip()}
    for item in (subscription.get("items") or {}).get("data") or []:
        price = item.get("price") or {}
        if price.get("id") in professional_ids or str(price.get("lookup_key") or "").startswith(
                "collegecopilot_professional"):
            return "professional"
    return "pro"


def _store_subscription(subscription, user_id: str | None = None) -> None:
    subscription = _plain(subscription)
    customer_id = subscription.get("customer")
    user_id = plans.user_for_customer(customer_id) or user_id \
        or (subscription.get("metadata") or {}).get("user_id")
    if not user_id:
        logger.warning("Stripe subscription %s has no matching user", subscription.get("id"))
        return
    plans.save_subscription(
        user_id, customer_id, subscription["id"], subscription["status"],
        _period(subscription), bool(subscription.get("cancel_at_period_end")),
        _period(subscription, "current_period_start"), paid_plan_for(subscription),
    )


def sync_customer(customer_id: str | None, user_id: str | None = None) -> None:
    """Store the customer's best subscription, read from Stripe (not from the event)."""
    if not customer_id:
        return
    best = best_subscription(_subscriptions(customer_id))
    if best:
        _store_subscription(best, user_id)


def sync_from_stripe(user_id: str) -> dict:
    """Refresh a user's plan from their Stripe subscriptions."""
    customer_id = plans.customer_id_for(user_id)
    if customer_id and configured():
        sync_customer(customer_id, user_id)
    return plans.get_plan(user_id)


SUBSCRIPTION_EVENTS = {"customer.subscription.created", "customer.subscription.updated",
                       "customer.subscription.deleted", "customer.subscription.paused",
                       "customer.subscription.resumed"}
CHECKOUT_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
INVOICE_EVENTS = {"invoice.paid", "invoice.payment_failed"}


def handle_webhook(payload: bytes, signature: str | None) -> str:
    """Verify and apply a Stripe webhook. Returns a short status for logs."""
    secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    if not secret:
        raise BillingError("Webhook secret not configured")
    event = client().construct_event(payload, signature, secret)  # raises on a bad signature
    livemode = bool(getattr(event, "livemode", False))
    if livemode != live_key():
        logger.error("Rejected Stripe event %s: livemode=%s doesn't match the key", event.id, livemode)
        raise BillingError("Event mode doesn't match the API key")
    # Claim the event id (so parallel deliveries don't both act), and let it go if processing fails.
    if not plans.first_time_event(event.id, event.type):
        return "duplicate"
    try:
        _process(event.type, _plain(event.data.object))
    except Exception as e:
        plans.forget_event(event.id)
        logger.exception("Stripe event %s (%s) failed; Stripe will retry it", event.id, event.type)
        raise WebhookFailed(f"{event.type} failed") from e
    return event.type


def _process(event_type: str, obj: dict) -> None:
    if event_type in SUBSCRIPTION_EVENTS:
        sync_customer(obj.get("customer"))
    elif event_type in CHECKOUT_EVENTS:
        if obj.get("mode") == "subscription":
            sync_customer(obj.get("customer"), obj.get("client_reference_id"))
    elif event_type in INVOICE_EVENTS:
        sync_customer(obj.get("customer"))
        if event_type == "invoice.payment_failed":
            logger.warning("Payment failed for customer %s (invoice %s)", obj.get("customer"), obj.get("id"))
    elif event_type == "customer.deleted":
        plans.forget_customer(obj.get("id"))
        logger.info("Stripe customer %s was deleted; plan set to Free", obj.get("id"))
    elif event_type == "charge.dispute.created":
        charge = _plain(client().v1.charges.retrieve(obj["charge"]))
        logger.warning("Dispute %s on charge %s (customer %s)", obj.get("id"), charge.get("id"), charge.get("customer"))
        _revoke(charge.get("customer"), f"dispute {obj.get('id')}")
    elif event_type == "radar.early_fraud_warning.created":
        charge = _plain(client().v1.charges.retrieve(obj["charge"]))
        logger.warning("Early fraud warning %s on charge %s (customer %s)",
                       obj.get("id"), charge.get("id"), charge.get("customer"))
        if not charge.get("refunded"):
            client().v1.refunds.create(params={"charge": charge["id"], "reason": "fraudulent"},
                                       options={"idempotency_key": f"efw-refund-{charge['id']}"})
            logger.warning("Refunded charge %s (early fraud warning)", charge["id"])
        _revoke(charge.get("customer"), f"early fraud warning {obj.get('id')}")
    elif event_type == "charge.refunded":
        if obj.get("refunded"):  # fully refunded; partial refunds keep Pro
            logger.warning("Charge %s fully refunded (customer %s)", obj.get("id"), obj.get("customer"))
            _revoke(obj.get("customer"), f"full refund of {obj.get('id')}")
        else:
            logger.info("Charge %s partly refunded (customer %s)", obj.get("id"), obj.get("customer"))


def _revoke(customer_id: str | None, reason: str) -> None:
    """Cancel the customer's live subscriptions now; Pro ends through the normal sync path."""
    if not customer_id:
        logger.warning("No customer to cancel for %s", reason)
        return
    for subscription in _subscriptions(customer_id):
        if subscription.get("status") in plans.PRO_STATUSES:
            client().v1.subscriptions.cancel(subscription["id"])
            logger.warning("Cancelled subscription %s now (%s)", subscription["id"], reason)
    sync_customer(customer_id)
