"""
SEO: server-rendered school pages, canonical URLs, structured data, sitemaps, robots.txt, noindex on private pages,
long-lived static caching and the optional canonical-host redirect (docs/launch/SEO.md, change 13).

Most tests replace the database with fixed facts, so they pass without PostgreSQL; the last ones read the real local
database and are skipped when it is not reachable.

    python -m pytest tests/test_seo.py -v
"""

import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

import psycopg2
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
import school_seo  # noqa: E402
from database import get_db_connection  # noqa: E402

UCLA = 110662
FACTS = {
    "id": 123456, "name": "Saint Mary's College & Seminary", "city": "Notre Dame", "state": "IN",
    "type": "Private nonprofit", "website": "https://www.saintmarys.edu", "url": "/school/123456/x",
    "locale": "Suburb: Large", "carnegie": "Baccalaureate Colleges", "religious_affiliation": "Roman Catholic",
    "hbcu": False, "score": {"score": 71.25, "rank": 410, "out_of": 3060, "components": []},
    "stats": {"graduation_rate": 0.7712, "acceptance_rate": 0.81, "retention_rate": 0.8, "median_earnings": 52011,
              "net_price": 24500.4, "tuition_in_state": 49000, "tuition_out_of_state": 49000, "room_board": None,
              "students": 1600, "undergraduates": 1500, "student_faculty_ratio": 10.0, "sat_average": None},
    "net_price_by_income": [{"label": "$0–30k", "value": -150}, {"label": "$30k–48k", "value": 15000},
                            {"label": "$48k–75k", "value": 19876}, {"label": "$75k–110k", "value": None},
                            {"label": "Over $110k", "value": 30000}],
    "aid": {"pell_grant_rate": 0.25, "federal_loan_rate": None, "median_debt": 21000},
    "outcomes": {"earnings_6yr": 40000, "earnings_8yr": None, "transfer_rate": None},
    "students": {"first_gen_rate": None, "part_time_rate": 0.02, "female_share": 1.0},
    "admissions": {"applicants_total": 2000, "admitted_total": 1620, "yield_rate": 0.3, "sat_range": [1050, 1250],
                   "sat_reading_range": None, "sat_math_range": [520, 620], "act_range": None,
                   "test_score_policy": "Considered but not required", "hs_gpa_policy": "Required",
                   "essay_policy": None, "recommendations_policy": None},
    "deadlines": [], "photo": None, "oversight": [], "closed": None,
    "cds": {"year": "2024-25", "source_url": "https://www.saintmarys.edu/cds.pdf"},
    "data_years": [{"source": "College Scorecard", "year": "2024-25", "covers": "graduation, net price"},
                   {"source": "IPEDS", "year": "2023-24", "covers": "tuition"}],
    "scorecard_year": "2024-25",
}
SLUG = "saint-mary-s-college-and-seminary"


@pytest.fixture
def facts():
    return json.loads(json.dumps(FACTS))


@pytest.fixture
def client(monkeypatch, facts):
    """The app with school facts from FACTS (no database) and empty caches."""
    school_seo.facts_cache.clear()
    main.school_page_cache.clear()
    monkeypatch.setattr(school_seo, "build_facts", lambda unitid: facts if unitid == FACTS["id"] else None)
    monkeypatch.setattr(main, "_app_url", "https://collegecopilot.example")
    monkeypatch.delenv("CANONICAL_HOST_REDIRECT", raising=False)
    yield TestClient(main.app)
    school_seo.facts_cache.clear()
    main.school_page_cache.clear()


def _canonical(text: str) -> str | None:
    found = re.search(r'<link rel="canonical" href="([^"]+)"', text)
    return found.group(1) if found else None


def _json_ld(text: str) -> list[dict]:
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)]


# ---------- URLs ----------

def test_slugs_are_short_ascii_and_stable():
    assert school_seo.slugify("University of California-Los Angeles") == "university-of-california-los-angeles"
    assert school_seo.slugify("Universidad del Turabo–Gurabo & Más") == "universidad-del-turabo-gurabo-and-mas"
    assert school_seo.slugify("") == "college" and len(school_seo.slugify("a b " * 80)) <= 80
    assert school_seo.school_path(5, "St. John's") == "/school/5/st-john-s"


def test_non_canonical_school_urls_redirect_once_to_the_slug_url(client):
    for path in (f"/school/{FACTS['id']}", f"/school/{FACTS['id']}/old-name", f"/school/{FACTS['id']}/{SLUG}x"):
        res = client.get(path + "?tab=cost", follow_redirects=False)
        assert res.status_code == 301 and res.headers["location"] == f"/school/{FACTS['id']}/{SLUG}?tab=cost"
    assert client.get(f"/school/{FACTS['id']}/{SLUG}", follow_redirects=False).status_code == 200
    assert client.get("/school/999/anything", headers={"accept": "text/html"}).status_code == 404


# ---------- Server-rendered facts ----------

def test_school_page_html_has_the_key_facts_without_javascript(client):
    res = client.get(f"/school/{FACTS['id']}/{SLUG}")
    text = res.text
    assert res.status_code == 200 and res.headers["cache-control"] == f"public, max-age={school_seo.CACHE_SECONDS}"
    assert 'data-ssr="1"' in text and "skeleton-block" not in text
    main_html = text.split('<main class="profile-page"')[1].split("</main>")[0]
    for expected in ("Saint Mary&#x27;s College &amp; Seminary", "Notre Dame, IN", "Private nonprofit",
                     "81.0%", "77.1%", "$24,500", "$52,011", "$19,876", "$0", "1,620", "1050–1250",
                     "Middle 50% of admitted students", "Not reported", "College Scorecard 2024-25",
                     "IPEDS 2023-24", "Common Data Set 2024-25", "https://www.saintmarys.edu/cds.pdf",
                     "In 2024-25 data, families earning $48,000 to $75,000 paid an average of"):
        assert expected in main_html, expected
    assert main_html.count("<h1") == 1
    for section in ("sec-overview", "sec-cost", "sec-admissions", "sec-outcomes", "sec-deadlines", "sec-sources"):
        assert f'id="{section}"' in main_html


def test_school_page_has_title_description_canonical_open_graph_and_json_ld(client):
    text = client.get(f"/school/{FACTS['id']}/{SLUG}").text
    url = f"https://collegecopilot.example/school/{FACTS['id']}/{SLUG}"
    assert _canonical(text) == url and f'<meta property="og:url" content="{url}">' in text
    assert text.count("<title>") == 1 and text.count('name="description"') == 1
    assert "(U.S. Dept. of Education, 2024-25)" in text
    assert 'content="https://collegecopilot.example/static/og-image.png"' in text
    assert 'name="twitter:card" content="summary_large_image"' in text
    [ld] = _json_ld(text)
    types = {item["@type"] for item in ld["@graph"]}
    assert types == {"CollegeOrUniversity", "WebPage", "BreadcrumbList"}
    college = next(i for i in ld["@graph"] if i["@type"] == "CollegeOrUniversity")
    assert college["url"] == "https://www.saintmarys.edu" and college["address"]["addressRegion"] == "IN"
    assert not re.search(r"Rating|Review", json.dumps(ld))  # no review or rating markup


def test_school_page_escapes_every_value(client, facts):
    facts["name"] = '</script><script>alert("x")</script> & <b>College</b>'
    facts["city"] = '<img src=x onerror=alert(1)>'
    facts["website"] = 'https://evil.example/"><script>alert(1)</script>'
    text = client.get(f"/school/{FACTS['id']}").text  # follows the redirect to the new slug
    assert "<script>alert" not in text and "<img src=x" not in text and "<b>College</b>" not in text
    ld_block = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S).group(1)
    assert "<" not in ld_block and ">" not in ld_block
    assert json.loads(ld_block)["@graph"][0]["name"] == facts["name"]  # still the exact name once parsed


def test_school_page_holds_no_personal_data_and_is_indexable(client):
    res = client.get(f"/school/{FACTS['id']}/{SLUG}")
    assert "noindex" not in res.text and "x-robots-tag" not in res.headers
    assert "review" not in res.text.split('<main class="profile-page"')[1].split("</main>")[0].lower()
    assert "set-cookie" not in res.headers


def test_closed_school_shows_the_banner(client, facts):
    facts["closed"] = {"text": "Federal Student Aid lists it as closed.", "source": "FSA closed school list",
                       "url": "https://studentaid.gov/closed", "date_text": "May 1, 2024"}
    assert "This school is closed." in client.get(f"/school/{FACTS['id']}/{SLUG}").text


def test_one_profile_build_per_school_per_cache_period(client, monkeypatch):
    builds = []
    monkeypatch.setattr(school_seo, "build_facts",
                        lambda unitid: builds.append(unitid) or json.loads(json.dumps(FACTS)))
    for _ in range(5):
        client.get(f"/school/{FACTS['id']}")
        client.get(f"/school/{FACTS['id']}/{SLUG}")
    assert builds == [FACTS["id"]]


def test_ttl_cache_expires_and_drops_least_recently_used():
    cache = school_seo.TTLCache(max_items=2, ttl=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")
    cache.set("c", 3)
    assert cache.get("b") is None and cache.get("a") == 1 and cache.get("c") == 3
    cache.set("d", 4, ttl=-1)
    assert cache.get("d", "gone") == "gone"


def test_summary_is_written_by_code_from_the_data(facts):
    text = school_seo.summary(facts)
    assert text.startswith("Saint Mary's College & Seminary is a private nonprofit college in Notre Dame, IN.")
    assert "$19,876" in text and "admits 81.0% of applicants" in text
    assert "77.1% of first-time, full-time students" in text
    facts["net_price_by_income"], facts["stats"] = [], {}
    assert school_seo.summary(facts) == ("Saint Mary's College & Seminary is a private nonprofit college in "
                                         "Notre Dame, IN.")


def test_school_script_reads_the_id_from_both_url_shapes_and_keeps_server_facts():
    js = (Path(__file__).resolve().parents[1] / "frontend" / "static" / "pages" / "school.js").read_text()
    assert r"location.pathname.match(/^\/school\/(\d+)/)" in js
    assert "root.dataset.ssr" in js and "p.summary" in js


# ---------- Other pages ----------

@pytest.mark.parametrize("path", ["/", "/chat", "/compare", "/lists", "/pricing", "/privacy", "/terms"])
def test_indexable_pages_have_canonical_and_social_tags(client, path):
    text = client.get(path).text
    assert _canonical(text) == f"https://collegecopilot.example{path}"
    assert f'<meta property="og:url" content="https://collegecopilot.example{path}">' in text
    assert text.count('property="og:title"') == 1 and text.count('property="og:description"') == 1
    assert 'name="robots" content="noindex"' not in text
    title = re.search(r"<title>(.*?)</title>", text).group(1)
    description = re.search(r'<meta name="description" content="([^"]*)"', text).group(1)
    assert len(title) <= 80 and len(description) <= 160


def test_landing_page_has_organization_and_website_json_ld(client):
    text = client.get("/").text
    [ld] = _json_ld(text)
    assert {i["@type"] for i in ld["@graph"]} == {"Organization", "WebSite"}
    assert len(re.search(r'<meta name="description" content="([^"]*)"', text).group(1)) <= 155


def test_private_pages_are_noindex(client):
    assert 'name="robots" content="noindex"' in client.get("/workspace").text
    assert "noindex" in client.get("/workspace").headers["x-robots-tag"]
    for path in ("/me/profile", "/admin/login", "/report/x", "/api/schools/search?q=a", "/config"):
        assert "noindex" in client.get(path).headers.get("x-robots-tag", ""), path


def test_static_files_get_long_cache_with_versioned_urls(client):
    text = client.get("/pricing").text
    versioned = re.search(r'href="(/static/common\.css\?v=[0-9a-f]{10})"', text).group(1)
    assert client.get(versioned).headers["cache-control"] == main.STATIC_CACHE_VERSIONED
    assert client.get("/static/common.css").headers["cache-control"] == main.STATIC_CACHE_BARE
    assert 'integrity="sha384-' in text  # the CDN script keeps its SRI hash and exact URL


# ---------- robots.txt and sitemaps ----------

def test_robots_allows_school_pages_and_blocks_private_areas(client):
    robots = client.get("/robots.txt").text
    lines = robots.splitlines()
    assert lines.index("Allow: /api/school/") < lines.index("Disallow: /api/")
    for rule in ("Disallow: /admin", "Disallow: /me/", "Disallow: /workspace", "Disallow: /report/"):
        assert rule in lines
    assert not any(line.startswith("Disallow: /school") for line in lines)
    assert "Sitemap: https://collegecopilot.example/sitemap.xml" in lines


def test_sitemap_index_pages_and_schools_are_valid_xml(client, monkeypatch):
    monkeypatch.setattr(main, "_scored_school_count", lambda: 3060)
    ns = {"s": main.SITEMAP_NS}
    index = ElementTree.fromstring(client.get("/sitemap.xml").content)
    locs = [e.text for e in index.findall("s:sitemap/s:loc", ns)]
    assert locs == ["https://collegecopilot.example/sitemaps/pages.xml",
                    "https://collegecopilot.example/sitemaps/schools-1.xml"]
    pages = ElementTree.fromstring(client.get("/sitemaps/pages.xml").content)
    page_locs = [e.text for e in pages.findall("s:url/s:loc", ns)]
    assert "https://collegecopilot.example/lists" in page_locs and not any("workspace" in u for u in page_locs)

    def fake_sql(sql, params=None):
        if "data_sources" in sql:
            from datetime import datetime, timezone
            return [{"loaded": datetime(2026, 12, 20, 5, tzinfo=timezone.utc)}]
        return [{"school_id": FACTS["id"], "name": FACTS["name"]}]

    monkeypatch.setattr(main, "execute_sql", fake_sql)
    schools = ElementTree.fromstring(client.get("/sitemaps/schools-1.xml").content)
    [url] = schools.findall("s:url", ns)
    assert url.find("s:loc", ns).text == f"https://collegecopilot.example/school/{FACTS['id']}/{SLUG}"
    assert url.find("s:lastmod", ns).text == "2026-12-20"
    monkeypatch.setattr(main, "execute_sql", lambda sql, params=None: [])
    assert client.get("/sitemaps/schools-2.xml").status_code == 404


# ---------- Canonical host redirect ----------

def test_canonical_host_redirect_is_off_by_default(client):
    assert client.get("/pricing", headers={"host": "collegecopilot.onrender.com"}).status_code == 200


def test_canonical_host_redirect_skips_health_and_webhooks(client, monkeypatch):
    monkeypatch.setenv("CANONICAL_HOST_REDIRECT", "1")
    other = {"host": "collegecopilot.onrender.com"}
    res = client.get("/pricing?x=1", headers=other, follow_redirects=False)
    assert res.status_code == 301 and res.headers["location"] == "https://collegecopilot.example/pricing?x=1"
    assert client.get("/pricing", headers={"host": "collegecopilot.example"}).status_code == 200
    assert client.get("/health", headers=other, follow_redirects=False).status_code != 301
    assert client.post("/api/webhook", headers=other, content=b"{}", follow_redirects=False).status_code != 301
    assert client.post("/stripe/webhook", headers=other, content=b"{}", follow_redirects=False).status_code != 301


# ---------- Real local database ----------

def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except psycopg2.Error:
        return False


@pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")
def test_real_school_page_renders_from_the_database():
    school_seo.facts_cache.clear()
    main.school_page_cache.clear()
    res = TestClient(main.app).get(f"/school/{UCLA}")
    assert res.status_code == 200 and res.url.path == f"/school/{UCLA}/university-of-california-los-angeles"
    main_html = res.text.split('<main class="profile-page"')[1].split("</main>")[0]
    assert "University of California-Los Angeles" in main_html and "Los Angeles, CA" in main_html
    assert re.search(r"\d+\.\d%", main_html) and "Net price by family income" in main_html
    assert "College Scorecard 20" in main_html
    api = TestClient(main.app).get(f"/api/school/{UCLA}").json()
    assert api["url"] == f"/school/{UCLA}/university-of-california-los-angeles" and api["summary"]
