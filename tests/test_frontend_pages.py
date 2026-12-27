"""
Checks for the static pages that need no database: the school list builder, first-visit onboarding,
the upgrade screens and the shared accessibility basics.

Run from the repo root:
    python -m pytest tests/test_frontend_pages.py -v
"""

import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import main  # noqa: E402
from pages import page_source  # noqa: E402

FRONTEND = ROOT / "frontend"
PAGES = sorted(p.name for p in FRONTEND.glob("*.html"))


def read(name: str) -> str:
    return page_source(name)


def test_list_builder_page_is_served_with_security_headers():
    client = TestClient(main.app)
    res = client.get("/lists")
    assert res.status_code == 200
    assert "Build a school list" in res.text
    assert "content-security-policy" in res.headers


def test_list_builder_uses_the_school_list_api_and_shows_what_matters():
    page = read("lists.html")
    assert 'fetch("/me/school-list"' in page
    for field in ("sat", "act", "gpa", "rigor", "intended_major", "home_zip", "max_distance_miles", "states",
                  "income_bracket", "budget", "ownership", "size", "setting", "home_state", "test_optional",
                  "ed_willing", "per_category"):
        assert f'id="{field}"' in page, field
    assert 'value="full_pay"' in page and 'value="INTL"' in page and 'name="state_mode"' in page
    # Groups (Likely is the "safety" key), the basis, price basis and budget fit, notes, asks and the upgrade prompt.
    for text in ('"reach"', '"match"', '"safety"', '"Likely"', "acceptance rate only", "Placed by acceptance rate only",
                 "net_price_is_estimate", "budget_fit", "data.notes", "data.asks", "data.upgrade", "data.hidden",
                 "data.more"):
        assert text in page, text
    # Ordering inside a group: easiest first by default, never rankings, never percentages of chance.
    for text in ("Easiest to hardest to get into (estimate)", "Best fit", "Lowest price", "Easiest first",
                 "show-more", "See all", "suggestions with Pro"):
        assert text in page, text
    # Errors: sign-in, bad values (422), unknown ZIP / distance without ZIP (400).
    for status in ("401", "422", "400"):
        assert f"res.status === {status}" in page
    assert "saveButton(s.id" in page and "toggleSave(" in page  # saving uses the existing saved-schools feature
    # Labels for every input and select
    ids = re.findall(r'<(?:input|select)[^>]*\bid="([^"]+)"', page)
    for field_id in ids:
        wrapped = field_id in ("test_optional", "ed_willing")  # checkboxes inside their own <label>
        assert f'for="{field_id}"' in page or wrapped, field_id


def test_lists_page_is_in_the_main_navigation():
    auth = read("static/auth.js")
    assert '{ key: "lists", label: "Lists", href: "/lists" }' in auth
    assert '"/lists"' in auth.split("function renderAppNav")[1].split("}")[0]


def test_first_visit_onboarding_is_skippable_and_tailors_suggestions():
    chat = read("chat.html")
    for role in ("student", "parent", "counselor"):
        assert f'data-role="{role}"' in chat
    assert 'data-role="skip"' in chat and "Skip for now" in chat
    assert 'localStorage.setItem(ROLE_KEY' in chat
    assert 'href="/lists"' in chat


def test_upgrade_screens_read_limits_and_price_from_the_api():
    chat = read("chat.html")
    auth = read("static/auth.js")
    assert "$9" not in chat
    assert "$9" not in auth.replace('"$9/month", from the price', "")
    assert "plan.plans" in chat and "proPriceText()" in chat
    assert "plan.pro_price" in auth and "data-plan-value" in auth
    assert "plan.prices" in auth and "data-price" in auth
    for page, price_attr in (("pricing.html", "data-plan-amount"), ("landing.html", "data-pro-price")):
        text = read(page)
        assert 'data-plan-value="free.daily_questions"' in text and price_attr in text
    pricing = read("pricing.html")
    assert "$9<" not in pricing and "/api/create-checkout-session" in pricing and "/api/billing-portal" in pricing
    assert 'data-interval="year"' in pricing and 'data-plan-cta="professional"' in pricing


def test_every_page_has_a_skip_link_and_a_language():
    for name in PAGES:
        page = read(name)
        assert '<html lang="en">' in page, name
        assert 'class="skip-link"' in page, name
        target = re.search(r'class="skip-link" href="#([\w-]+)"', page).group(1)
        assert f'id="{target}"' in page, name


def test_shared_styles_cover_focus_hidden_and_reduced_motion():
    css = read("static/common.css")
    assert ":focus-visible" in css
    assert "[hidden] { display: none !important; }" in css
    assert "prefers-reduced-motion: reduce" in css


def test_pages_share_the_site_footer():
    client = TestClient(main.app)
    for path in ("/", "/lists", "/compare", "/pricing", "/privacy", "/terms"):
        page = client.get(path).text
        assert "#include" not in page, path
        assert 'class="site-footer"' in page and 'href="/privacy"' in page and 'href="/terms"' in page, path


def test_shared_header_has_the_mobile_menu_and_tokens():
    auth = read("static/auth.js")
    css = read("static/common.css")
    assert "function renderNavToggle" in auth and 'aria-expanded="false"' in auth
    for token in ("--bg-page", "--text-strong", "--primary", "--focus-ring", "--viz-1", "--sp-4", "--r-md"):
        assert token in css, token
    assert "prefers-color-scheme: dark" in css
