"""
Stripe billing for CollegeCopilot (owner prices, 2026-12-27): Pro for families at $14.99/month or a $79 season pass
(one payment, Pro for 12 months, no renewal), and Professional at $49/month with a 14-day free trial and a founding
price of $39/month for the first 50 consultants (a Stripe coupon, $10 off for 12 months). A yearly Professional price
is supported but off until STRIPE_PROFESSIONAL_YEARLY_PRICE_ID is set.

- Season pass: a Checkout Session in payment mode with a one-time price. checkout.session.completed (paid) or
  checkout.session.async_payment_succeeded stores plans.grant_season_pass (12 months from the purchase); the plan ends
  by itself when the period is over (plans.get_plan compares the date), or at once on a full refund, dispute or
  early fraud warning (plans.end_season_pass).
- Founding price: STRIPE_FOUNDING_COUPON_ID (locally the coupon id collegecopilot_founding that
  scripts/stripe_setup.py creates, with max_redemptions 50 so Stripe itself never gives more). Checkout adds it to a
  Professional monthly subscription while plans.founding_remaining() > 0; the webhook records the subscriber in
  founding_subscribers, the server-side counter the pages read.

- Checkout Sessions (mode=subscription) for signing up, the Customer Portal for managing billing (card, invoices,
  switching monthly/yearly or Pro/Professional, cancelling at the end of the period).
- Each user gets a Stripe Customer before checkout; its id is stored in user_plans, so every subscription event maps
  back to our user through the customer (metadata is only a fallback).
- Webhooks are verified with STRIPE_WEBHOOK_SECRET and processed once per event id (stripe_events). An event id is
  only kept once it was processed, so if processing fails, Stripe's retry is processed again.
- Events are only a signal: sync_customer() reads the customer's subscriptions straight from Stripe and stores the
  best one, so late or out-of-order events can't overwrite newer state.
- Which plan a subscription gives comes from its price (paid_plan_for); its status decides whether it is live
  (plans.status_is_pro): active and trialing are paid, past_due keeps the plan for a 7-day grace period, and
  canceled, unpaid, incomplete, incomplete_expired and paused are Free. cancel_at_period_end keeps the plan until the
  period ends, when Stripe sends customer.subscription.deleted.
- One free trial per account: a Professional checkout gets a 14-day Stripe trial only if the account never had a
  trial (in-app workspace trial or an earlier Stripe trial). An in-app trial that is still running for at least
  two more days carries over (the Stripe trial ends when it would have); otherwise billing starts at checkout.
- Disputes, early fraud warnings and full refunds cancel the subscription right away.

Environment (docs/PAYMENTS.md): STRIPE_SECRET_KEY (a restricted rk_ key is recommended), STRIPE_WEBHOOK_SECRET,
STRIPE_PRO_MONTHLY_PRICE_ID, STRIPE_PRO_SEASON_PRICE_ID (one-time), STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID (all
required in production), STRIPE_FOUNDING_COUPON_ID, optional STRIPE_PROFESSIONAL_YEARLY_PRICE_ID,
STRIPE_PORTAL_CONFIGURATION_ID, STRIPE_AUTOMATIC_TAX ("on" turns on Stripe Tax in Checkout; off by default).
Old names still work: STRIPE_PRICE_ID (Pro monthly) and
STRIPE_PROFESSIONAL_PRICE_IDS (extra comma-separated Professional price ids). Locally, without price ids, prices
are found by lookup key (scripts/stripe_setup.py creates them in test mode); the app never creates prices itself.
"""

import logging
import os
import time
from datetime import datetime, timedelta, timezone

import stripe

import plans
import workspace

logger = logging.getLogger(__name__)

INTERVALS = ("month", "year")
TRIAL_DAYS = 14
MIN_TRIAL_LEFT = timedelta(hours=49)  # Stripe Checkout needs a trial_end at least 48 hours away
INTEGRATION_ID = "collegecopilot_pro_checkout_qmxvtrkd"
CHECKOUT_WINDOW = 600  # seconds; one idempotency key per user and price per 10 minutes
CHECKOUT_EXPIRES = 30 * 60  # Stripe's minimum lifetime for a Checkout Session
ENDED_STATUSES = {"canceled", "incomplete_expired"}
PRICE_RETRY_SEC = 300

# Every plan and interval we sell. amount_cents is what the pages show while Stripe is off (the owner's prices,
# 2026-12-27); with Stripe on, the pages show the amount of the Stripe price checkout charges. "season" is the
# families' one-time season pass (Checkout payment mode). Professional yearly has no default: it is only offered once
# its price id is set (suggested $490/year, docs/strategy/VERDICT.md).
PRICES = {
    ("pro", "month"): {"env": "STRIPE_PRO_MONTHLY_PRICE_ID", "legacy_env": "STRIPE_PRICE_ID",
                       "lookup_key": "collegecopilot_pro_monthly", "amount_cents": 1499, "required": True},
    ("pro", "season"): {"env": "STRIPE_PRO_SEASON_PRICE_ID", "lookup_key": "collegecopilot_pro_season",
                        "amount_cents": 7900, "required": True, "one_time": True},
    ("professional", "month"): {"env": "STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID",
                                "lookup_key": "collegecopilot_professional_monthly", "amount_cents": 4900,
                                "required": True},
    ("professional", "year"): {"env": "STRIPE_PROFESSIONAL_YEARLY_PRICE_ID",
                               "lookup_key": "collegecopilot_professional_yearly", "amount_cents": None,
                               "required": False},
}
CHECKOUT_INTERVALS = ("month", "year", "season")
SEASON = "season"
FOUNDING_COUPON_ID = "collegecopilot_founding"  # the coupon scripts/stripe_setup.py creates (test mode)
FOUNDING_DEFAULT = {"amount_off": 1000, "months": 12}  # $49 - $10 = $39 a month for 12 months
PRICE_CENTS = PRICES[("pro", "month")]["amount_cents"]  # old name: the Pro monthly price shown without Stripe
UNAVAILABLE = ("Paid plans aren't open yet, so nobody can be charged. Use \"Notify me\" and we'll tell you when they "
               "open.")

_client = None
_price_ids: dict = {}     # (plan, interval) -> price id checkout uses
_price_infos: dict = {}   # price id -> {"amount_cents", "currency", "interval"}
_retry_at: dict = {}      # (plan, interval) -> time.monotonic() before which a failed lookup isn't repeated
_coupon: dict = {}        # the founding coupon as read from Stripe: {"id", "amount_off", "percent_off", "months"}


class BillingError(Exception):
    pass


class WebhookFailed(Exception):
    """Processing a verified event failed; the endpoint answers 500 so Stripe retries it."""


def _plain(obj) -> dict:
    """Stripe objects aren't dicts in stripe-python 16; read fields from a plain copy."""
    return obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def reset_cache() -> None:
    """Forget the price lookups (tests, or after changing price ids without a restart)."""
    _price_ids.clear()
    _price_infos.clear()
    _retry_at.clear()
    _coupon.clear()


def configured() -> bool:
    return bool(os.getenv("STRIPE_SECRET_KEY"))


def live_key() -> bool:
    """True for live-mode keys (sk_live_ / rk_live_)."""
    return os.getenv("STRIPE_SECRET_KEY", "").startswith(("sk_live_", "rk_live_"))


def production() -> bool:
    """Public deployment: an https APP_URL, a live key, or running on Render."""
    return os.getenv("APP_URL", "").startswith("https://") or live_key() or bool(os.getenv("RENDER"))


def automatic_tax() -> bool:
    """Stripe Tax in Checkout (STRIPE_AUTOMATIC_TAX=on). Off by default: turn on after Stripe Tax is set up."""
    return os.getenv("STRIPE_AUTOMATIC_TAX", "").strip().lower() in ("on", "true", "1", "yes")


def client() -> stripe.StripeClient:
    global _client
    if _client is None:
        if not configured():
            raise BillingError(UNAVAILABLE)
        _client = stripe.StripeClient(os.environ["STRIPE_SECRET_KEY"])
    return _client


def _check_ready() -> None:
    """Refuse to start payments on a half-configured production server."""
    if production() and not os.getenv("APP_URL"):
        logger.error("Set APP_URL before taking payments in production")
        raise BillingError(UNAVAILABLE)


def _check_mode(price) -> None:
    livemode = bool(_get(price, "livemode", False))
    if livemode != live_key():
        logger.error("Stripe price %s is in %s mode but the key is not", _get(price, "id"),
                     "live" if livemode else "test")
        raise BillingError(UNAVAILABLE)


def _price_interval(price) -> str | None:
    recurring = _get(price, "recurring")
    return _get(recurring, "interval") if recurring is not None else None


def _check_interval(price, interval: str, env_name: str) -> None:
    """A yearly price id in the monthly setting (or the other way round), or a subscription price as the one-time
    season pass, would charge the wrong amount or the wrong way."""
    found = _price_interval(price)
    if interval == SEASON:
        if found:
            logger.error("%s is a %sly subscription price; the season pass needs a one-time price", env_name, found)
            raise BillingError(UNAVAILABLE)
        return
    if found and found != interval:
        logger.error("%s is a %sly price, expected %sly", env_name, found, interval)
        raise BillingError(UNAVAILABLE)


def _remember(price) -> None:
    amount = _get(price, "unit_amount")
    if isinstance(amount, int):
        _price_infos[_get(price, "id")] = {"amount_cents": amount, "currency": _get(price, "currency") or "usd",
                                           "interval": _price_interval(price) or SEASON}


def env_price_id(plan: str, interval: str) -> str | None:
    spec = PRICES.get((plan, interval)) or {}
    value = os.getenv(spec.get("env", ""), "").strip()
    if not value and spec.get("legacy_env"):
        value = os.getenv(spec["legacy_env"], "").strip()
        if value:
            logger.info("Using %s for %s %sly; rename it to %s", spec["legacy_env"], plan, interval, spec["env"])
    return value or None


def price_id(plan: str, interval: str = "month") -> str:
    """The Stripe price checkout uses for a plan and interval. BillingError if it isn't set up."""
    key = (plan, interval)
    spec = PRICES.get(key)
    if not spec:
        raise BillingError("That plan isn't available.")
    if key in _price_ids:
        return _price_ids[key]
    configured_id = env_price_id(plan, interval)
    if configured_id:
        price = client().v1.prices.retrieve(configured_id)
        _check_mode(price)
        _check_interval(price, interval, spec["env"])
    elif production():
        if spec["required"]:
            logger.error("Set %s in production (the app never creates prices)", spec["env"])
            raise BillingError(UNAVAILABLE)
        raise BillingError("That plan isn't available yet.")
    else:
        found = client().v1.prices.list(params={"lookup_keys": [spec["lookup_key"]], "active": True, "limit": 1})
        if not found.data:
            logger.error("No Stripe price with lookup key %s: run scripts/stripe_setup.py with a test key",
                         spec["lookup_key"])
            raise BillingError(UNAVAILABLE if spec["required"] else "That plan isn't available yet.")
        price = found.data[0]
        _check_mode(price)
        _check_interval(price, interval, spec["lookup_key"])
    _remember(price)
    _price_ids[key] = _get(price, "id")
    return _price_ids[key]


def pro_price_id() -> str:
    """Old name: the Pro monthly price."""
    return price_id("pro", "month")


def offered(plan: str, interval: str) -> bool:
    """Whether a plan and interval can be bought (shown on the pricing page)."""
    spec = PRICES.get((plan, interval))
    if not spec:
        return False
    if spec["required"]:
        return True
    return bool(env_price_id(plan, interval)) or (configured() and not production())


def _display(plan: str, interval: str) -> dict | None:
    spec = PRICES[(plan, interval)]
    default = ({"amount_cents": spec["amount_cents"], "currency": "usd", "interval": interval}
               if spec["amount_cents"] else None)
    if not configured():
        return default
    key = (plan, interval)
    if key not in _price_ids and time.monotonic() >= _retry_at.get(key, 0.0):
        try:
            price_id(plan, interval)
        except Exception as e:  # never break the pages over a price lookup
            _retry_at[key] = time.monotonic() + PRICE_RETRY_SEC
            if spec["required"]:
                logger.warning("Could not read the %s %sly price from Stripe: %s", plan, interval, type(e).__name__)
    info = _price_infos.get(_price_ids.get(key))
    if info:
        return dict(info)
    return default if spec["required"] else None


def display_prices() -> dict:
    """What the pages show, per plan and interval: the Stripe price checkout charges when payments are on (asked
    once per process, again after PRICE_RETRY_SEC on failure), else the launch prices. None = not offered."""
    out: dict = {}
    for (plan, interval) in PRICES:
        out.setdefault(plan, {})[interval] = _display(plan, interval) if offered(plan, interval) else None
    for info in out["professional"].values():
        if info:
            info["trial_days"] = TRIAL_DAYS
    if out["pro"].get(SEASON):
        out["pro"][SEASON]["months"] = plans.SEASON_PASS_MONTHS
    return out


# ---------- Founding price ----------

def founding_coupon_id() -> str | None:
    """The founding coupon: STRIPE_FOUNDING_COUPON_ID, or (not in production) the one stripe_setup.py creates."""
    value = os.getenv("STRIPE_FOUNDING_COUPON_ID", "").strip()
    if value:
        return value
    return None if production() else FOUNDING_COUPON_ID


def _founding_coupon() -> dict | None:
    """The founding coupon read from Stripe (once per process; again after PRICE_RETRY_SEC on failure)."""
    coupon_id = founding_coupon_id()
    if not coupon_id or not configured():
        return None
    if _coupon.get("id") == coupon_id:
        return dict(_coupon)
    if time.monotonic() < _retry_at.get("founding", 0.0):
        return None
    try:
        coupon = _plain(client().v1.coupons.retrieve(coupon_id))
    except Exception as e:  # never break the pages over a coupon lookup
        _retry_at["founding"] = time.monotonic() + PRICE_RETRY_SEC
        logger.warning("Could not read the founding coupon from Stripe: %s", type(e).__name__)
        return None
    if not coupon.get("valid", True) or bool(coupon.get("livemode", False)) != live_key():
        _retry_at["founding"] = time.monotonic() + PRICE_RETRY_SEC
        return None
    months = coupon.get("duration_in_months") if coupon.get("duration") == "repeating" else None
    _coupon.clear()
    _coupon.update({"id": coupon_id, "amount_off": coupon.get("amount_off"), "percent_off": coupon.get("percent_off"),
                    "months": months, "forever": coupon.get("duration") == "forever"})
    return dict(_coupon)


def founding_offer() -> dict | None:
    """The founding price for Professional monthly, for the pages: {"amount_cents", "currency", "months",
    "limit", "remaining"}, or None when it isn't offered (no coupon, or every place is taken).

    remaining is the exact number of places left from the server-side counter of founding subscribers, and only
    while payments are on (with payments off it would be a number nobody can act on); None otherwise."""
    if plans.FOUNDING_LIMIT <= 0:
        return None
    month = _display("professional", "month")
    if not month:
        return None
    if configured():
        coupon = _founding_coupon()
        if not coupon:
            return None
        if coupon.get("amount_off"):
            amount = month["amount_cents"] - int(coupon["amount_off"])
        elif coupon.get("percent_off"):
            amount = round(month["amount_cents"] * (1 - float(coupon["percent_off"]) / 100))
        else:
            return None
        months = coupon.get("months")
    else:
        amount, months = month["amount_cents"] - FOUNDING_DEFAULT["amount_off"], FOUNDING_DEFAULT["months"]
    remaining = None
    try:
        remaining = plans.founding_remaining()
    except Exception as e:  # the counter can't be read: offer the price, but show no count
        logger.error("Founding counter unavailable: %s", type(e).__name__)
    if remaining == 0:
        return None
    return {"amount_cents": max(amount, 0), "currency": month.get("currency", "usd"), "months": months,
            "limit": plans.FOUNDING_LIMIT, "remaining": remaining if configured() else None}


def display_price() -> dict:
    """Old name: the Pro monthly price the upgrade screens show."""
    price = _display("pro", "month") or {"amount_cents": PRICE_CENTS, "currency": "usd", "interval": "month"}
    return {k: price[k] for k in ("amount_cents", "currency", "interval")}


# ---------- Trials ----------

def _stripe_trial_used(subscriptions: list[dict]) -> bool:
    return any(s.get("trial_start") or s.get("trial_end") for s in subscriptions)


def trial_offer(user_id: str | None, subscriptions: list[dict] | None = None,
                now: datetime | None = None) -> dict | None:
    """The free trial a Professional checkout would include for this account, or None (billing starts now).

    {"trial_period_days": 14} for an account that never had a trial; {"trial_end": unix} to carry over an in-app
    trial that still has at least MIN_TRIAL_LEFT; None if the trial was used (here or in Stripe)."""
    if not user_id:
        return {"trial_period_days": TRIAL_DAYS}
    if subscriptions and _stripe_trial_used(subscriptions):
        return None
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    state = workspace.trial_state(user_id, now)
    if not state["used"]:
        return {"trial_period_days": TRIAL_DAYS}
    if state["active"] and state["ends_at"] - now >= MIN_TRIAL_LEFT:
        return {"trial_end": int(state["ends_at"].replace(tzinfo=timezone.utc).timestamp())}
    return None


def trial_preview(user_id: str | None) -> dict:
    """For the pricing page (no Stripe call): {"days": n or 0, "ends_at": iso or None}."""
    try:
        offer = trial_offer(user_id)
    except Exception as e:  # never break the plan call over this
        logger.error("Trial check failed: %s", type(e).__name__)
        offer = None
    if not offer:
        return {"days": 0, "ends_at": None}
    if "trial_end" in offer:
        ends = datetime.fromtimestamp(offer["trial_end"], tz=timezone.utc)
        days = max(1, -(-int((ends - datetime.now(timezone.utc)).total_seconds()) // 86400))
        return {"days": days, "ends_at": ends.isoformat()}
    return {"days": offer["trial_period_days"], "ends_at": None}


# ---------- Customers, checkout, portal ----------

def _customer_for(user_id: str, email: str | None) -> str:
    customer_id = plans.customer_id_for(user_id)
    if customer_id:
        return customer_id
    window = int(time.time() // CHECKOUT_WINDOW)
    customer = client().v1.customers.create(params={
        "email": email or None,  # Stripe sends receipts and invoices here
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


def _already_message(plan: str, status: str | None = None) -> str:
    label = plans.PLAN_LABELS.get(plan, "Pro")
    if status == "past_due":
        return f"Your last {label} payment didn't go through. Update your card under Manage billing."
    return f"You are already on {label}. To switch plans or billing period, use Manage billing."


def _founding_discount(user_id: str, plan: str, interval: str) -> str | None:
    """The founding coupon for this checkout, or None (not Professional monthly, no places left, already used)."""
    if plan != "professional" or interval != "month" or plans.FOUNDING_LIMIT <= 0:
        return None
    coupon_id = founding_coupon_id()
    if not coupon_id:
        return None
    try:
        if plans.founding_remaining() <= 0 or plans.is_founding(user_id):
            return None
    except Exception as e:  # can't count: no founding discount rather than more than 50
        logger.error("Founding counter unavailable: %s", type(e).__name__)
        return None
    return coupon_id


def create_checkout_session(user_id: str, email: str | None, origin: str, plan: str = "pro",
                            interval: str = "month") -> str:
    """URL of a Stripe Checkout page for a plan ('pro' or 'professional') and interval ('month', 'year', or
    'season' for the families' one-time season pass)."""
    if plan not in plans.PAID_PLANS or interval not in CHECKOUT_INTERVALS:
        raise BillingError("That plan isn't available.")
    current = plans.get_plan(user_id)
    if current.get("subscription_live"):
        raise BillingError(_already_message(current["subscribed_plan"] or current["plan"]))
    if current.get("season_pass_until") and plan == "pro":
        raise BillingError(f"Your season pass already includes Pro until {current['season_pass_until']:%B %-d, %Y}.")
    _check_ready()
    if not offered(plan, interval):
        raise BillingError("That plan isn't available yet.")
    price = price_id(plan, interval)
    customer_id = _customer_for(user_id, email)
    # Ask Stripe too: a subscription may exist that our database hasn't heard about yet.
    subscriptions = _subscriptions(customer_id)
    best = best_subscription(subscriptions)
    if best and best.get("status") in plans.PRO_STATUSES:
        _store_subscription(best, user_id)
        raise BillingError(_already_message(paid_plan_for(best), best["status"]))
    window = int(time.time() // CHECKOUT_WINDOW)
    metadata = {"user_id": user_id, "plan": plan, "interval": interval}
    params = {
        "customer": customer_id,
        "client_reference_id": user_id,
        "line_items": [{"price": price, "quantity": 1}],
        "allow_promotion_codes": True,
        "success_url": f"{origin}/pricing?success=true&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{origin}/pricing?cancelled=true",
        "integration_identifier": INTEGRATION_ID,
        # Fixed per window so a retried request has the same parameters; always 30-40 minutes away.
        "expires_at": (window + 1) * CHECKOUT_WINDOW + CHECKOUT_EXPIRES,
    }
    coupon = None
    if interval == SEASON:
        # One payment, no subscription: the webhook stores the pass for plans.SEASON_PASS_MONTHS months.
        params.update({"mode": "payment", "metadata": {**metadata, "kind": "season_pass"},
                       "payment_intent_data": {"metadata": {**metadata, "kind": "season_pass"}},
                       "invoice_creation": {"enabled": True}})
    else:
        subscription_data: dict = {"metadata": metadata}
        trial = trial_offer(user_id, subscriptions) if plan == "professional" else None
        if trial:
            subscription_data.update(trial)
            # Card required up front; if a trial somehow ends without one, the subscription cancels instead of
            # staying unpaid.
            subscription_data["trial_settings"] = {"end_behavior": {"missing_payment_method": "cancel"}}
        coupon = _founding_discount(user_id, plan, interval)
        if coupon:
            subscription_data["metadata"] = {**metadata, "founding": "1"}
            params["discounts"] = [{"coupon": coupon}]
            params.pop("allow_promotion_codes")  # Checkout takes either a discount or promotion codes
        params.update({"mode": "subscription", "subscription_data": subscription_data,
                       "payment_method_collection": "always"})
    if automatic_tax():
        params["automatic_tax"] = {"enabled": True}
        # Stripe Tax needs the customer's address; save what they type in Checkout on the customer.
        params["customer_update"] = {"address": "auto", "name": "auto"}
    # Same user and price within 10 minutes (double clicks, two tabs) gets the same session back.
    key = f"checkout-{user_id}-{plan}-{interval}{'-founding' if coupon else ''}-{window}"
    try:
        session = client().v1.checkout.sessions.create(params=params, options={"idempotency_key": key})
    except stripe.InvalidRequestError as e:
        if not coupon:
            raise
        # The coupon reached its 50 redemptions (or was turned off) in Stripe before our counter knew: full price.
        logger.warning("Founding coupon refused by Stripe (%s); checkout at the regular price", getattr(e, "code", ""))
        params.pop("discounts")
        params["allow_promotion_codes"] = True
        params["subscription_data"]["metadata"] = metadata
        session = client().v1.checkout.sessions.create(
            params=params, options={"idempotency_key": f"checkout-{user_id}-{plan}-{interval}-{window}"})
    return session.url


def _current_subscription_id(user_id: str) -> str | None:
    rows = plans.execute_write("SELECT stripe_subscription_id FROM user_plans WHERE user_id = %s", (user_id,))
    return rows[0]["stripe_subscription_id"] if rows else None


def create_portal_session(user_id: str, origin: str, plan: str | None = None, interval: str | None = None) -> str:
    """URL of the Stripe Customer Portal. With plan (and interval), it opens straight on confirming a switch of the
    current subscription to that price (Stripe prorates it)."""
    customer_id = plans.customer_id_for(user_id)
    if not customer_id:
        raise BillingError("No billing account yet. Choose a plan first.")
    _check_ready()
    params: dict = {"customer": customer_id, "return_url": f"{origin}/pricing"}
    if os.getenv("STRIPE_PORTAL_CONFIGURATION_ID"):
        params["configuration"] = os.environ["STRIPE_PORTAL_CONFIGURATION_ID"]
    if plan:
        interval = interval or "month"
        if plan not in plans.PAID_PLANS or interval not in INTERVALS or not offered(plan, interval):
            raise BillingError("That plan isn't available.")
        subscription_id = _current_subscription_id(user_id)
        if not subscription_id or not plans.is_pro(user_id):
            raise BillingError("You don't have an active subscription to switch.")
        target = price_id(plan, interval)
        subscription = _plain(client().v1.subscriptions.retrieve(subscription_id))
        items = (subscription.get("items") or {}).get("data") or []
        if not items:
            raise BillingError("You don't have an active subscription to switch.")
        if (items[0].get("price") or {}).get("id") == target:
            raise BillingError("You're already on that plan.")
        params["flow_data"] = {
            "type": "subscription_update_confirm",
            "subscription_update_confirm": {"subscription": subscription_id,
                                            "items": [{"id": items[0]["id"], "price": target, "quantity": 1}]},
            "after_completion": {"type": "redirect", "redirect": {"return_url": f"{origin}/pricing?switched=true"}},
        }
    portal = client().v1.billing_portal.sessions.create(params=params)
    return portal.url


def cancel_subscription(user_id: str) -> dict:
    """Cancel at the end of the current billing period (the plan stays on until then)."""
    subscription_id = _current_subscription_id(user_id)
    if not subscription_id or not plans.is_pro(user_id):
        raise BillingError("You don't have an active subscription.")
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


# ---------- Storing subscriptions ----------

def _ts(value) -> datetime | None:
    return datetime.fromtimestamp(value, tz=timezone.utc).replace(tzinfo=None) if value else None


def _period(subscription, field: str = "current_period_end") -> datetime | None:
    """current_period_start/_end live on subscription items in recent API versions."""
    value = subscription.get(field)
    if not value:
        items = (subscription.get("items") or {}).get("data") or []
        value = items[0].get(field) if items else None
    return _ts(value)


def _prices(subscription: dict) -> list[dict]:
    return [item.get("price") or {} for item in (subscription.get("items") or {}).get("data") or []]


def professional_price_ids() -> set[str]:
    ids = {p.strip() for p in os.getenv("STRIPE_PROFESSIONAL_PRICE_IDS", "").split(",") if p.strip()}
    for interval in INTERVALS:
        configured_id = env_price_id("professional", interval)
        if configured_id:
            ids.add(configured_id)
        if ("professional", interval) in _price_ids:
            ids.add(_price_ids[("professional", interval)])
    return ids


def paid_plan_for(subscription: dict) -> str:
    """'professional' when the subscription's price is a Professional price, else 'pro'.

    A Professional price is STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID / _YEARLY_PRICE_ID, one listed in the old
    STRIPE_PROFESSIONAL_PRICE_IDS, or one whose lookup key starts with collegecopilot_professional."""
    professional_ids = professional_price_ids()
    for price in _prices(subscription):
        if price.get("id") in professional_ids or str(price.get("lookup_key") or "").startswith(
                "collegecopilot_professional"):
            return "professional"
    return "pro"


def interval_for(subscription: dict) -> str | None:
    for price in _prices(subscription):
        interval = (price.get("recurring") or {}).get("interval")
        if interval in INTERVALS:
            return interval
    return None


def _has_founding_discount(subscription: dict) -> bool:
    """The subscription carries the founding coupon (discounts list in recent API versions, discount before)."""
    coupon_id = founding_coupon_id()
    if (subscription.get("metadata") or {}).get("founding") == "1":
        return True
    found = []
    for discount in subscription.get("discounts") or []:
        found.append(discount if isinstance(discount, str) else ((discount or {}).get("coupon") or {}).get("id"))
    legacy = subscription.get("discount") or {}
    found.append((legacy.get("coupon") or {}).get("id"))
    return bool(coupon_id) and coupon_id in found


def _store_subscription(subscription, user_id: str | None = None) -> None:
    subscription = _plain(subscription)
    customer_id = subscription.get("customer")
    user_id = plans.user_for_customer(customer_id) or user_id \
        or (subscription.get("metadata") or {}).get("user_id")
    if not user_id:
        logger.warning("Stripe subscription %s has no matching user", subscription.get("id"))
        return
    trial_start, trial_end = _ts(subscription.get("trial_start")), _ts(subscription.get("trial_end"))
    plans.save_subscription(
        user_id, customer_id, subscription["id"], subscription["status"],
        _period(subscription), bool(subscription.get("cancel_at_period_end")),
        _period(subscription, "current_period_start"), paid_plan_for(subscription),
        interval=interval_for(subscription),
        trial_end=trial_end if subscription["status"] == "trialing" else None,
    )
    if (subscription["status"] in plans.PRO_STATUSES and paid_plan_for(subscription) == "professional"
            and _has_founding_discount(subscription)):
        plans.claim_founding(user_id, subscription["id"])
    if trial_start:  # a Stripe trial uses up the account's one free trial
        # Recorded as already over: during the Stripe trial access comes from the plan, and a trial cancelled in
        # Stripe must not keep the workspace open through the in-app trial record.
        workspace.record_stripe_trial(user_id, trial_start, trial_start)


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


# ---------- Webhooks ----------

SUBSCRIPTION_EVENTS = {"customer.subscription.created", "customer.subscription.updated",
                       "customer.subscription.deleted", "customer.subscription.paused",
                       "customer.subscription.resumed", "customer.subscription.trial_will_end",
                       "customer.subscription.pending_update_applied", "customer.subscription.pending_update_expired"}
CHECKOUT_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
INVOICE_EVENTS = {"invoice.paid", "invoice.payment_failed", "invoice.payment_action_required"}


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
        if event_type == "customer.subscription.trial_will_end":
            # Stripe emails the reminder itself (Billing settings); nothing else to do here.
            logger.info("Trial of subscription %s ends soon (customer %s)", obj.get("id"), obj.get("customer"))
    elif event_type in CHECKOUT_EVENTS:
        if obj.get("mode") == "subscription":
            sync_customer(obj.get("customer"), obj.get("client_reference_id"))
        elif obj.get("mode") == "payment" and (obj.get("metadata") or {}).get("kind") == "season_pass":
            _store_season_pass(obj)
    elif event_type == "checkout.session.async_payment_failed":
        logger.warning("Checkout payment failed for customer %s (session %s)", obj.get("customer"), obj.get("id"))
    elif event_type in INVOICE_EVENTS:
        sync_customer(obj.get("customer"))
        if event_type != "invoice.paid":
            logger.warning("%s for customer %s (invoice %s)", event_type, obj.get("customer"), obj.get("id"))
    elif event_type == "customer.deleted":
        plans.forget_customer(obj.get("id"))
        logger.info("Stripe customer %s was deleted; plan set to Free", obj.get("id"))
    elif event_type == "charge.dispute.created":
        charge = _plain(client().v1.charges.retrieve(obj["charge"]))
        logger.warning("Dispute %s on charge %s (customer %s)", obj.get("id"), charge.get("id"), charge.get("customer"))
        _revoke(charge.get("customer"), f"dispute {obj.get('id')}", charge.get("payment_intent"))
    elif event_type == "radar.early_fraud_warning.created":
        charge = _plain(client().v1.charges.retrieve(obj["charge"]))
        logger.warning("Early fraud warning %s on charge %s (customer %s)",
                       obj.get("id"), charge.get("id"), charge.get("customer"))
        if not charge.get("refunded"):
            client().v1.refunds.create(params={"charge": charge["id"], "reason": "fraudulent"},
                                       options={"idempotency_key": f"efw-refund-{charge['id']}"})
            logger.warning("Refunded charge %s (early fraud warning)", charge["id"])
        _revoke(charge.get("customer"), f"early fraud warning {obj.get('id')}", charge.get("payment_intent"))
    elif event_type == "charge.refunded":
        if obj.get("refunded"):  # fully refunded; partial refunds keep the plan
            logger.warning("Charge %s fully refunded (customer %s)", obj.get("id"), obj.get("customer"))
            _revoke(obj.get("customer"), f"full refund of {obj.get('id')}", obj.get("payment_intent"))
        else:
            logger.info("Charge %s partly refunded (customer %s)", obj.get("id"), obj.get("customer"))


def _store_season_pass(session: dict) -> None:
    """A season pass checkout finished. Only a paid session counts (a delayed payment method sends
    checkout.session.async_payment_succeeded once the money arrives)."""
    if session.get("payment_status") != "paid":
        logger.info("Season pass session %s not paid yet (%s)", session.get("id"), session.get("payment_status"))
        return
    customer_id = session.get("customer")
    user_id = plans.user_for_customer(customer_id) if customer_id else None
    user_id = user_id or session.get("client_reference_id") or (session.get("metadata") or {}).get("user_id")
    if not user_id:
        logger.warning("Season pass session %s has no matching user", session.get("id"))
        return
    purchased = _ts(session.get("created")) or datetime.now(timezone.utc).replace(tzinfo=None)
    ends = plans.grant_season_pass(user_id, customer_id, session["id"], session.get("payment_intent"), purchased)
    logger.info("Season pass stored until %s (session %s)", ends.date(), session.get("id"))


def _revoke(customer_id: str | None, reason: str, payment_intent: str | None = None) -> None:
    """Cancel the customer's live subscriptions now (the plan ends through the normal sync path) and end a season
    pass paid with that payment (or the customer's pass)."""
    if plans.end_season_pass(customer_id, payment_intent):
        logger.warning("Ended season pass now (%s)", reason)
    if not customer_id:
        logger.warning("No customer to cancel for %s", reason)
        return
    for subscription in _subscriptions(customer_id):
        if subscription.get("status") in plans.PRO_STATUSES:
            client().v1.subscriptions.cancel(subscription["id"])
            logger.warning("Cancelled subscription %s now (%s)", subscription["id"], reason)
    sync_customer(customer_id)
