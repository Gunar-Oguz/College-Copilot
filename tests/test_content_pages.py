"""
Help page (/help), consultant page (/for-consultants), their numbers and links. Pass without a database: the data
years fall back to the ones written in backend/help_page.py.

    python -m pytest tests/test_content_pages.py -v
"""

import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import help_page  # noqa: E402
import main  # noqa: E402
import plans  # noqa: E402

FRONTEND = ROOT / "frontend"


def _no_database(*_args, **_kwargs):
    raise RuntimeError("no database")


@pytest.fixture
def client(monkeypatch):
    help_page._cache.clear()
    monkeypatch.setattr(main, "_app_url", "https://collegecopilot.example")
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    monkeypatch.setattr(help_page, "execute_sql", _no_database)
    yield TestClient(main.app)
    help_page._cache.clear()


@pytest.mark.parametrize("path", ["/help", "/for-consultants", "/for-families"])
def test_content_pages_are_indexable_with_canonical_and_short_meta(client, path):
    res = client.get(path)
    assert res.status_code == 200
    text = res.text
    assert f'<link rel="canonical" href="https://collegecopilot.example{path}">' in text
    assert text.count('property="og:title"') == 1 and 'name="robots" content="noindex"' not in text
    title = re.search(r"<title>(.*?)</title>", text).group(1)
    description = re.search(r'<meta name="description" content="([^"]*)"', text).group(1)
    assert len(title) <= 70 and len(description) <= 155
    assert "#include" not in text and 'href="/help"' in text and 'href="/for-consultants"' in text  # footer
    assert "content-security-policy" in res.headers


def test_sitemap_lists_the_content_pages(client):
    pages = client.get("/sitemaps/pages.xml").text
    for path in ("/help", "/for-consultants", "/for-families"):
        assert f"<loc>https://collegecopilot.example{path}</loc>" in pages


def test_help_plan_limits_come_from_plans_py(client, monkeypatch):
    monkeypatch.setitem(plans.QUESTION_LIMITS, "pro", {"daily": 77, "monthly": 1234})
    text = client.get("/help").text
    assert '<span data-plan-value="pro.daily_questions">77</span>' in text
    assert '<span data-plan-value="pro.monthly_questions">1,234</span>' in text
    assert f'<span data-plan-value="free.daily_questions">{plans.FREE_DAILY_QUESTIONS}</span>' in text
    assert '<span data-plan-value="pro.saved_schools">Unlimited</span>' in text
    assert "midnight Eastern" in text
    assert '<span data-fact="report-days">30</span>' in text


def test_help_sources_have_official_links_and_years_without_a_database(client):
    text = client.get("/help").text
    assert "<!--help-sources-->" not in text and "help-fallback" not in text
    assert 'href="https://collegescorecard.ed.gov/data/"' in text
    assert 'href="https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx"' in text
    assert re.search(r'IPEDS<span class="sr-only"> \(opens in a new tab\)</span></a>.*?2023-24', text, re.S)
    for name, _agency, url, _use, year, _tables in help_page.SOURCES:
        assert url.startswith("https://") and year
        assert f'href="{url}"' in text


def test_help_sources_use_the_years_registered_in_data_sources(monkeypatch):
    years = {"ipeds_admissions": "2024-25", "schools": "2025-26", "program_awards": "award year 2024-25"}
    table = help_page.sources_table(years)
    assert "2025-26; degrees by major: award year 2024-25" in table
    assert '<td class="source-year">2024-25</td>' in table


def test_help_hides_the_support_email_until_it_is_set(client, monkeypatch):
    assert "mailto:" not in client.get("/help").text
    monkeypatch.setenv("SUPPORT_EMAIL", "help@example.org")
    text = client.get("/help").text
    assert 'href="mailto:help@example.org"' in text and "support@collegecopilot.com" not in text


def test_help_covers_every_topic():
    text = (FRONTEND / "help.html").read_text()
    for anchor in ("sources", "ai", "not-reported", "limits", "cache", "teens", "reports", "delete", "cant-do",
                   "contact"):
        assert f'id="{anchor}"' in text and f'href="#{anchor}"' in text, anchor
    assert "data-feedback" in text and "<!--support-email-->" in text
    assert "chance" in text and "isn't admissions advice" in text


def test_consultant_page_is_honest():
    text = (FRONTEND / "for-consultants.html").read_text()
    lowered = text.lower()
    for claim in ("compliant", "compliance", "testimonial", "trusted by", "#1", "best "):
        assert claim not in lowered, claim
    assert "Review your own obligations (for example FERPA, COPPA" in text
    assert '<span data-price="professional.month">$49</span>' in text and 'href="/workspace"' in text
    assert '<span data-price="professional.founding">$39</span>' in text and "first 50 consultants" in text


def test_consultant_page_numbers_and_screenshots(client):
    text = client.get("/for-consultants").text
    assert '<span data-fact="trial-days">14</span>' in text and '<span data-fact="grace-days">90</span>' in text
    assert f'<span data-plan-value="professional.daily_questions">{plans.PROFESSIONAL_DAILY_QUESTIONS}</span>' in text
    images = re.findall(r'<img src="(/static/img/[^"?]+)(?:\?v=\w+)?" width="\d+" height="\d+" alt="[^"]{20,}"', text)
    sources = re.findall(r'srcset="(/static/img/[^"?]+)', text)
    assert len(images) == 2 and len(sources) == 6
    for path in images + sources:
        assert (FRONTEND / path.removeprefix("/")).exists(), path


def test_help_page_is_an_app_page_and_links_are_natural():
    assert '"/workspace", "/help"].includes(location.pathname)' in (FRONTEND / "static" / "auth.js").read_text()
    assert 'href="/for-consultants"' in (FRONTEND / "pricing.html").read_text()
    assert 'href="/for-consultants"' in (FRONTEND / "workspace.html").read_text()
    landing = (FRONTEND / "landing.html").read_text()
    assert 'href="/for-consultants"' in landing and 'href="/help"' in landing


def test_home_and_family_pages_are_honest_and_show_both_audiences(client):
    for path in ("/", "/for-families"):
        text = client.get(path).text
        lowered = text.lower()
        for claim in ("testimonial", "trusted by", "#1", "% chance of getting in", "compliant", "copilot score"):
            assert claim not in lowered, (path, claim)
        assert 'data-plan-value="free.daily_questions"' in text and "data-pro-price" in text
        assert f'<span data-plan-value="free.compare_schools">{plans.FREE_COMPARE_SCHOOLS}</span>' in text
        assert 'class="plan-tag beta"' in text  # the list builder keeps its Beta label
        assert "/static/pages/landing-2.js" in text and "<script>" not in text  # no inline scripts (CSP)
    home = client.get("/").text
    for anchor in ('id="families"', 'id="consultants"', 'href="/for-families"', 'href="/for-consultants"',
                   'href="/workspace"', 'data-stat="cds_colleges"', '<span data-fact="trial-days">14</span>'):
        assert anchor in home, anchor
    for image in re.findall(r'(?:src|srcset)="(/static/img/[^"?]+)', home):
        assert (FRONTEND / image.removeprefix("/")).exists(), image
    assert 'loading="lazy"' in home  # the only screenshot on the home page waits until it is near
