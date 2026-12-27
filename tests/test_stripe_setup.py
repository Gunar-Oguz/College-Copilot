"""scripts/stripe_setup.py with a fake Stripe client: refuses live keys, idempotent, prints the price ids."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import stripe

SPEC = importlib.util.spec_from_file_location("stripe_setup", Path(__file__).resolve().parents[1] / "scripts" /
                                              "stripe_setup.py")
stripe_setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stripe_setup)


class FakeClient:
    def __init__(self):
        self.products, self.prices, self.portals, self.creates, self.coupons = {}, [], [], [], {}
        ns = SimpleNamespace
        self.v1 = ns(
            products=ns(retrieve=self._product, create=self._create_product),
            prices=ns(list=self._list_prices, create=self._create_price),
            coupons=ns(retrieve=self._coupon, create=self._create_coupon),
            billing_portal=ns(configurations=ns(list=lambda params: ns(data=list(self.portals)),
                                                create=self._create_portal, update=self._update_portal)),
        )

    def _product(self, product_id):
        if product_id not in self.products:
            raise stripe.InvalidRequestError("No such product", "id", code="resource_missing")
        return self.products[product_id]

    def _create_product(self, params, options=None):
        self.creates.append(("product", params["id"]))
        self.products[params["id"]] = params

    def _coupon(self, coupon_id):
        if coupon_id not in self.coupons:
            raise stripe.InvalidRequestError("No such coupon", "id", code="resource_missing")
        return self.coupons[coupon_id]

    def _create_coupon(self, params, options=None):
        self.creates.append(("coupon", params["id"]))
        self.coupons[params["id"]] = params

    def _list_prices(self, params):
        key = params["lookup_keys"][0]
        return SimpleNamespace(data=[p for p in self.prices if p["lookup_key"] == key and p["active"]][:1])

    def _create_price(self, params, options=None):
        self.creates.append(("price", params["lookup_key"], params["unit_amount"]))
        if params.get("transfer_lookup_key"):
            for p in self.prices:
                if p["lookup_key"] == params["lookup_key"]:
                    p["lookup_key"] = None
        price = {"id": f"price_{len(self.prices) + 1}", "active": True, "currency": params["currency"],
                 "unit_amount": params["unit_amount"], "recurring": params.get("recurring"),
                 "lookup_key": params["lookup_key"], "tax_behavior": params["tax_behavior"]}
        self.prices.append(price)
        return price

    def _create_portal(self, params):
        self.creates.append(("portal",))
        config = {"id": "bpc_1", **params}
        self.portals.append(config)
        return config

    def _update_portal(self, config_id, params):
        self.creates.append(("portal-update",))
        return {"id": config_id, **params}


def run(args, key="sk_test_123", fake=None):
    fake = fake or FakeClient()
    out = []
    code = stripe_setup.main(args, client_factory=lambda k: fake, env={"STRIPE_SECRET_KEY": key}, log=out.append)
    return code, fake, "\n".join(out)


def test_refuses_live_keys_without_the_flag():
    for key in ("sk_live_abc", "rk_live_abc"):
        code, fake, out = run([], key=key)
        assert code == 2 and "LIVE key" in out and not fake.creates
        assert key not in out  # the key is never printed
    code, _, out = run(["--live"], key="sk_test_abc")
    assert code == 2 and "test key" in out
    code, _, out = run([], key="")
    assert code == 2 and "not set" in out
    assert run([], key="pk_test_abc")[0] == 2


def test_creates_products_and_prices_once():
    code, fake, out = run(["--portal"])
    assert code == 0
    prices = {(p["lookup_key"], p["unit_amount"], (p["recurring"] or {}).get("interval")) for p in fake.prices}
    assert prices == {("collegecopilot_pro_monthly", 1499, "month"), ("collegecopilot_pro_season", 7900, None),
                      ("collegecopilot_professional_monthly", 4900, "month")}
    coupon = fake.coupons["collegecopilot_founding"]
    assert (coupon["amount_off"], coupon["duration"], coupon["duration_in_months"], coupon["max_redemptions"]) == \
        (1000, "repeating", 12, 50)
    assert "STRIPE_FOUNDING_COUPON_ID=collegecopilot_founding" in out and "STRIPE_PRO_SEASON_PRICE_ID=" in out
    assert all(p["tax_behavior"] == "exclusive" for p in fake.prices)
    assert set(fake.products) == {"collegecopilot_pro", "collegecopilot_professional"}
    assert "STRIPE_PRO_MONTHLY_PRICE_ID=price_1" in out and "STRIPE_PORTAL_CONFIGURATION_ID=bpc_1" in out
    portal = fake.portals[0]["features"]
    switchable = [pid for p in portal["subscription_update"]["products"] for pid in p["prices"]]
    season = next(p["id"] for p in fake.prices if p["lookup_key"] == "collegecopilot_pro_season")
    assert season not in switchable  # the one-time pass isn't a subscription price
    assert portal["subscription_cancel"]["mode"] == "at_period_end"
    assert portal["subscription_update"]["proration_behavior"] == "create_prorations"
    created = len(fake.creates)
    code, fake, out = run(["--portal"], fake=fake)
    assert code == 0 and len(fake.creates) == created + 1 and fake.creates[-1] == ("portal-update",)
    assert "already there" in out


def test_changed_amount_replaces_the_price_and_yearly_professional_is_optional():
    code, fake, _ = run([])
    assert not any(p["lookup_key"] == "collegecopilot_professional_yearly" for p in fake.prices)
    fake.prices[0]["unit_amount"] = 900  # an old 9 USD price under the same lookup key
    code, fake, out = run(["--professional-yearly-cents", "49000"], fake=fake)
    assert code == 0 and "replaced" in out
    current = {p["lookup_key"]: p["unit_amount"] for p in fake.prices if p["lookup_key"]}
    assert current["collegecopilot_pro_monthly"] == 1499 and current["collegecopilot_professional_yearly"] == 49000
    assert "STRIPE_PROFESSIONAL_YEARLY_PRICE_ID=" in out


def test_dry_run_changes_nothing():
    code, fake, out = run(["--dry-run", "--portal"])
    assert code == 0 and not fake.creates and "would create" in out
