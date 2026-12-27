"""
Create CollegeCopilot's Stripe products, prices and Customer Portal settings, safely and repeatably.

Run it in TEST mode first (docs/PAYMENTS.md, step 3):

    python scripts/stripe_setup.py               # uses STRIPE_SECRET_KEY from the environment or .env
    python scripts/stripe_setup.py --dry-run     # only shows what it would create
    python scripts/stripe_setup.py --portal      # also sets up the Customer Portal (switch plans, cancel, cards)

- Refuses live keys (sk_live_ / rk_live_) unless --live is given. Never prints the key.
- Idempotent: products have fixed ids, prices are found by lookup key. Running it twice creates nothing new.
  If a price amount changed, a new price takes over the lookup key (the old one stays for existing subscribers).
- Prints the price and coupon ids to paste into Render (they are not secrets).

Prices (owner, 2026-12-27): Pro 14.99 USD/month, or the Pro season pass 79 USD one-time (12 months of Pro, no
renewal; the app sets the period); Professional 49 USD/month (the 14-day trial is set by the app at checkout). Founding
coupon collegecopilot_founding: 10 USD off Professional for 12 months (39 USD/month), at most 50 redemptions, so Stripe
itself never gives more than 50 founding places. Professional yearly is only created with --professional-yearly-cents
(suggested 49000). Old prices (29.99/199/99) are not deleted: a new price takes over each lookup key and existing
subscribers, if any, keep theirs.
"""

import argparse
import os
import sys
from pathlib import Path

PRODUCTS = {
    "collegecopilot_pro": {
        "name": "CollegeCopilot Pro",
        "description": "For families: up to 60 AI questions a day (800 a month), unlimited saved schools, 10-school "
                       "compare, deadline calendar, CSV export, checklists and fit analysis. Monthly, or a 12-month "
                       "season pass paid once.",
        "tax_code": "txcd_10103000",  # SaaS, personal use (confirm in the Stripe Dashboard tax code picker)
    },
    "collegecopilot_professional": {
        "name": "CollegeCopilot Professional",
        "description": "Everything in Pro plus the student workspace for independent college consultants: "
                       "200 AI questions a day (2,000 a month), student folders, caseload dashboard, family reports.",
        "tax_code": "txcd_10103001",  # SaaS, business use (confirm in the Stripe Dashboard tax code picker)
    },
}
# (product, interval, cents, lookup key, Render env var); interval None = a one-time price (the season pass)
PRICES = [
    ("collegecopilot_pro", "month", 1499, "collegecopilot_pro_monthly", "STRIPE_PRO_MONTHLY_PRICE_ID"),
    ("collegecopilot_pro", None, 7900, "collegecopilot_pro_season", "STRIPE_PRO_SEASON_PRICE_ID"),
    ("collegecopilot_professional", "month", 4900, "collegecopilot_professional_monthly",
     "STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID"),
]
# The founding price: 10 USD off Professional monthly for 12 months, for the first 50 subscribers.
FOUNDING_COUPON = {"id": "collegecopilot_founding", "name": "Founding consultant price", "amount_off": 1000,
                   "currency": "usd", "duration": "repeating", "duration_in_months": 12, "max_redemptions": 50,
                   "applies_to": {"products": ["collegecopilot_professional"]}}
FOUNDING_ENV = "STRIPE_FOUNDING_COUPON_ID"
PROFESSIONAL_YEARLY = ("collegecopilot_professional", "year", None, "collegecopilot_professional_yearly",
                       "STRIPE_PROFESSIONAL_YEARLY_PRICE_ID")
PORTAL_MARKER = {"app": "collegecopilot"}
ROOT = Path(__file__).resolve().parents[1]


class SetupError(Exception):
    pass


def money(cents: int, interval: str | None) -> str:
    return "$" + f"{cents / 100:,.2f}" + (f"/{interval}" if interval else " one-time")


def read_env_file(path: Path) -> dict:
    """KEY=value lines from .env (no shell expansion); missing file -> {}."""
    values = {}
    if not path.exists():
        return values
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip().removeprefix("export ").strip()] = value.strip().strip("'\"")
    return values


def secret_key(env: dict, live: bool) -> str:
    key = env.get("STRIPE_SECRET_KEY", "").strip()
    if not key:
        raise SetupError("STRIPE_SECRET_KEY is not set. Put your TEST secret key (sk_test_...) in .env first.")
    is_live = key.startswith(("sk_live_", "rk_live_"))
    if is_live and not live:
        raise SetupError("This is a LIVE key. Run the setup in test mode first; add --live only when you are "
                         "ready to create the live prices.")
    if not is_live and not key.startswith(("sk_test_", "rk_test_")):
        raise SetupError("STRIPE_SECRET_KEY doesn't look like a Stripe secret key (sk_test_... or rk_test_...).")
    if live and not is_live:
        raise SetupError("--live was given but the key is a test key.")
    return key


def _get(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def ensure_product(client, product_id: str, spec: dict, dry_run: bool, log) -> None:
    import stripe

    try:
        client.v1.products.retrieve(product_id)
        log(f"Product {spec['name']}: already there")
        return
    except stripe.InvalidRequestError as e:
        if getattr(e, "code", None) != "resource_missing":
            raise
    if dry_run:
        log(f"Product {spec['name']}: would create")
        return
    client.v1.products.create(params={"id": product_id, **spec, "metadata": PORTAL_MARKER},
                              options={"idempotency_key": f"setup-product-{product_id}"})
    log(f"Product {spec['name']}: created")


def ensure_price(client, product_id: str, interval: str | None, cents: int, lookup_key: str, dry_run: bool,
                 log) -> str | None:
    found = client.v1.prices.list(params={"lookup_keys": [lookup_key], "active": True, "limit": 1}).data
    label = money(cents, interval)
    if found:
        price = found[0]
        recurring = _get(price, "recurring")
        found_interval = _get(recurring, "interval") if recurring else None
        if _get(price, "unit_amount") == cents and found_interval == interval and _get(price, "currency") == "usd":
            log(f"Price {lookup_key} ({label}): already there")
            return _get(price, "id")
    if dry_run:
        log(f"Price {lookup_key} ({label}): would {'replace' if found else 'create'}")
        return None
    params = {
        "product": product_id, "currency": "usd", "unit_amount": cents,
        "lookup_key": lookup_key, "transfer_lookup_key": True, "tax_behavior": "exclusive",
        "nickname": lookup_key.replace("collegecopilot_", "").replace("_", " ").title(),
    }
    if interval:
        params["recurring"] = {"interval": interval}
    key = f"setup-price-{lookup_key}-{cents}-{interval or 'once'}"
    price = client.v1.prices.create(params=params, options={"idempotency_key": key})
    log(f"Price {lookup_key} ({label}): {'replaced (old price kept for current subscribers)' if found else 'created'}")
    return _get(price, "id")


def ensure_coupon(client, dry_run: bool, log) -> str | None:
    """The founding coupon (fixed id). An existing coupon is kept as it is: Stripe coupons can't be edited, and its
    redemption count is the hard cap of 50 founding places."""
    import stripe

    coupon_id = FOUNDING_COUPON["id"]
    try:
        client.v1.coupons.retrieve(coupon_id)
        log(f"Coupon {coupon_id} ($10 off for 12 months, 50 places): already there")
        return coupon_id
    except stripe.InvalidRequestError as e:
        if getattr(e, "code", None) != "resource_missing":
            raise
    if dry_run:
        log(f"Coupon {coupon_id}: would create")
        return None
    client.v1.coupons.create(params={**FOUNDING_COUPON, "metadata": PORTAL_MARKER},
                             options={"idempotency_key": f"setup-coupon-{coupon_id}"})
    log(f"Coupon {coupon_id} ($10 off for 12 months, 50 places): created")
    return coupon_id


def ensure_portal(client, price_ids: dict, app_url: str, dry_run: bool, log) -> str | None:
    """Customer Portal: update card and email/address, see invoices, cancel at period end, switch between every
    price (monthly/yearly, Pro/Professional) with proration. No pausing."""
    products = {}
    for (product_id, interval), pid in price_ids.items():
        if pid and interval:  # subscriptions only: the one-time season pass can't be switched to in the portal
            products.setdefault(product_id, []).append(pid)
    params = {
        "business_profile": {"headline": "CollegeCopilot: manage your plan",
                             "privacy_policy_url": f"{app_url}/privacy", "terms_of_service_url": f"{app_url}/terms"},
        "features": {
            "customer_update": {"enabled": True, "allowed_updates": ["email", "address", "name"]},
            "invoice_history": {"enabled": True},
            "payment_method_update": {"enabled": True},
            "subscription_cancel": {"enabled": True, "mode": "at_period_end",
                                    "cancellation_reason": {"enabled": True, "options": [
                                        "too_expensive", "missing_features", "unused", "switched_service", "other"]}},
            "subscription_update": {"enabled": True, "default_allowed_updates": ["price"],
                                    "proration_behavior": "create_prorations",
                                    "products": [{"product": p, "prices": ids} for p, ids in products.items()]},
        },
        "metadata": PORTAL_MARKER,
    }
    existing = [c for c in client.v1.billing_portal.configurations.list(params={"limit": 100}).data
                if (_get(c, "metadata") or {}).get("app") == "collegecopilot"]
    if dry_run:
        log(f"Customer Portal: would {'update' if existing else 'create'}")
        return _get(existing[0], "id") if existing else None
    if existing:
        config = client.v1.billing_portal.configurations.update(_get(existing[0], "id"), params=params)
        log("Customer Portal: updated")
    else:
        config = client.v1.billing_portal.configurations.create(params=params)
        log("Customer Portal: created")
    return _get(config, "id")


def main(argv=None, client_factory=None, env=None, log=print) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="allow a live key (only after test mode passed)")
    parser.add_argument("--dry-run", action="store_true", help="show what would be created, change nothing")
    parser.add_argument("--portal", action="store_true", help="also create/update the Customer Portal settings")
    parser.add_argument("--professional-yearly-cents", type=int, default=None,
                        help="also create a yearly Professional price, e.g. 49000 for 490 USD/year")
    args = parser.parse_args(argv)
    env = dict(env if env is not None else {**read_env_file(ROOT / ".env"), **os.environ})
    try:
        key = secret_key(env, args.live)
    except SetupError as e:
        log(f"Stopped: {e}")
        return 2
    if client_factory is None:
        import stripe

        client = stripe.StripeClient(key)
    else:
        client = client_factory(key)
    log(f"Stripe {'LIVE' if args.live else 'TEST'} mode{' (dry run)' if args.dry_run else ''}")
    for product_id, spec in PRODUCTS.items():
        ensure_product(client, product_id, spec, args.dry_run, log)
    prices = list(PRICES)
    if args.professional_yearly_cents:
        if args.professional_yearly_cents < 100:
            log("Stopped: --professional-yearly-cents is in cents (49000 = 490 USD)")
            return 2
        prices.append((*PROFESSIONAL_YEARLY[:2], args.professional_yearly_cents, *PROFESSIONAL_YEARLY[3:]))
    ids, env_lines = {}, []
    for product_id, interval, cents, lookup_key, env_name in prices:
        pid = ensure_price(client, product_id, interval, cents, lookup_key, args.dry_run, log)
        ids[(product_id, interval)] = pid
        if pid:
            env_lines.append(f"{env_name}={pid}")
    coupon_id = ensure_coupon(client, args.dry_run, log)
    if coupon_id:
        env_lines.append(f"{FOUNDING_ENV}={coupon_id}")
    if args.portal:
        app_url = (env.get("APP_URL") or "https://collegecopilot.onrender.com").rstrip("/")
        config_id = ensure_portal(client, ids, app_url, args.dry_run, log)
        if config_id:
            env_lines.append(f"STRIPE_PORTAL_CONFIGURATION_ID={config_id}")
    if env_lines:
        log("\nSet these on Render (Environment tab) - they are ids, not secrets:")
        for line in env_lines:
            log("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
