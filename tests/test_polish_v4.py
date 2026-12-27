"""
Polish v4 (answer quality and frontend hardening): one group of tests per fix. No database needed: every DB call is
stubbed, so these also pass in CI.
"""

import re
from contextlib import nullcontext
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import answering
import clock
import guardrails
import list_health
import load_program_awards
import main
import planner
import plans
import presentation
import pro_features
import school_lookup
from pages import page_source

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
MA_CS = "Which universities in Massachusetts have the most computer science graduates?"


# ---------- 1. "Most graduates in <major> in <state>" ----------

def test_graduates_questions_get_the_degrees_awarded_hint():
    for question in (MA_CS, "Which colleges in Texas award the most nursing degrees?",
                     "Largest business program in Ohio", "How many computer science graduates does MIT have?"):
        assert guardrails.GRADUATES_HINT in guardrails.question_hints(question), question
    for question in ("What do nursing graduates from Ohio State earn?", "Graduation rate at UCLA",
                     "Which schools have the most students?"):
        assert guardrails.GRADUATES_HINT not in guardrails.question_hints(question), question


def test_planner_knows_programs_has_no_counts_and_where_they_are():
    prompt = planner.build_prompt("schema", "2024-25")
    assert "programs has no graduate counts" in prompt and "program_awards" in prompt
    assert "SUM(program_awards.awards_latest) AS degrees_awarded" in prompt
    assert "'11.01'" not in prompt  # programs questions keep '11.07' only (evals); degree counts get it as a hint
    assert "('11.01', '11.07')" in guardrails.question_hints(MA_CS)
    assert "Use it ONLY for how many students earn degrees" in prompt  # program questions keep using programs


def test_award_rows_come_straight_from_the_scorecard_counts():
    program = {"code": "1107", "title": "Computer Science.", "credential": {"level": 3},
               "counts": {"ipeds_awards1": 389, "ipeds_awards2": 366}}
    assert load_program_awards.award_row(166683, program) == (
        166683, "11.07", "Computer Science", 3, "Bachelor's", 366, 389, "2023-24", "2022-23")
    assert load_program_awards.award_row(1, {**program, "counts": {}}) is None  # no counts: nothing invented
    assert load_program_awards.award_row(1, {**program, "code": "11"}) is None
    assert load_program_awards.award_row(1, {**program, "counts": {"ipeds_awards2": -1, "ipeds_awards1": 5}})[5] is None


def test_degrees_awarded_is_labelled_as_a_count():
    assert presentation.column_meta("degrees_awarded") == ("Degrees awarded", "int", "higher")
    assert presentation.format_value(633, "int") == "633"


# ---------- 2. No bare "Found 6 results." ----------

PSEO_ROWS = [
    {"id": 204796, "name": "Ohio State University-Main Campus", "field_name": "Registered Nursing",
     "degree_level": "Bachelor's", "y1_earnings_median": 68000, "y5_earnings_median": 79000},
    {"id": 204796, "name": "Ohio State University-Main Campus", "field_name": "Nursing (all)",
     "degree_level": "Master's", "y1_earnings_median": 98000, "y5_earnings_median": None},
]
LIST_ROWS = [
    {"id": 1, "name": "Northeastern University", "state": "MA", "degrees_awarded": 633, "award_year": "2023-24"},
    {"id": 2, "name": "University of Massachusetts-Amherst", "state": "MA", "degrees_awarded": 504,
     "award_year": "2023-24"},
    {"id": 3, "name": "Massachusetts Institute of Technology", "state": "MA", "degrees_awarded": 403,
     "award_year": "2023-24"},
    {"id": 4, "name": "Boston University", "state": "MA", "degrees_awarded": 384, "award_year": "2023-24"},
]


def test_code_summary_names_schools_and_numbers_from_the_rows():
    text = answering.fallback_summary(LIST_ROWS, order="degrees awarded")
    assert text == ("In order of degrees awarded: Northeastern University (633), University of Massachusetts-Amherst "
                    "(504) and Massachusetts Institute of Technology (403). 1 more is below.")
    assert not re.match(r"Found \d+ results", text)
    assert presentation.unsupported_numbers(text, LIST_ROWS, "") == []


def test_code_summary_for_one_school_with_several_rows():
    text = answering.fallback_summary(PSEO_ROWS)
    assert text.startswith("For Ohio State University-Main Campus, Registered Nursing:")
    assert "$68,000" in text and "$98,000" in text
    assert presentation.unsupported_numbers(text, PSEO_ROWS, "") == []


def test_code_summary_for_one_row_gives_its_numbers():
    row = {"id": 170976, "name": "University of Michigan-Ann Arbor", "sat_math_25th": 700, "sat_math_75th": 790,
           "test_score_policy": "Considered but not required"}
    text = answering.fallback_summary([row])
    assert text.startswith("University of Michigan-Ann Arbor:") and "700" in text and "790" in text
    assert presentation.unsupported_numbers(text, [row], "") == []
    capped = answering.fallback_summary(LIST_ROWS, capped=4)
    assert "These are examples, not every match." in capped


def test_summary_dates_are_written_in_words():
    assert answering.readable_dates("Closed on 2026-08-31.") == "Closed on August 31, 2026."
    assert answering.readable_dates("Year 2024-25 stays") == "Year 2024-25 stays"
    assert "never as 2026-08-31" in answering.SUMMARY_SYSTEM_PROMPT


# ---------- 8. Good summaries are no longer dropped (real-question run) ----------

def test_full_name_credits_the_right_school_next_to_a_longer_name():
    rows = [{"id": 1, "name": "St. John Vianney College Seminary", "completion_rate": 1.0},
            {"id": 2, "name": "University of Florida", "completion_rate": 0.9131},
            {"id": 3, "name": "Florida State University", "completion_rate": 0.8428},
            {"id": 4, "name": "University of Florida-Online", "completion_rate": 0.8117}]
    good = ("St. John Vianney College Seminary has the top graduation rate at 100.0%, followed by University of "
            "Florida at 91.3% and Florida State University at 84.3%.")
    assert presentation.attribution_problems(good, rows) == []
    wrong = "University of Florida-Online is at 91.3%."
    assert presentation.attribution_problems(wrong, rows)


def test_number_words_with_matching_digits_are_allowed():
    rows = [{"id": 1, "name": "UCLA", "bachelor_grad_rate_4yr": 0.86, "bachelor_grad_rate_6yr": 0.93}]
    ok = "UCLA's six-year rate is 93.0% and its four-year rate is 86.0%."
    assert presentation.unsupported_numbers(ok, rows, "graduation rates 4 year 6 year") == []
    assert presentation.unsupported_numbers("UCLA's eight-year rate is 93.0%.", rows, "") == ["eight"]
    two = [{"program_name": "TAP"}, {"program_name": "Excelsior"}]
    assert presentation.unsupported_numbers("Two state grants are listed.", two, "") == []


def test_middle_50_and_ratio_wording_are_allowed():
    sat = [{"id": 1, "name": "Michigan", "sat_math_25th": 680, "sat_math_75th": 780}]
    assert presentation.unsupported_numbers("Michigan's middle 50% scored 680 to 780 in math.", sat, "") == []
    ratio = [{"id": 1, "name": "Williams College", "student_faculty_ratio": 6},
             {"id": 2, "name": "Amherst College", "student_faculty_ratio": 7}]
    assert presentation.unsupported_numbers("Williams College has 6 to 1.", ratio, "") == []
    assert '"6 to 1"' in answering.SUMMARY_SYSTEM_PROMPT


def test_code_summary_writes_school_years_readably():
    row = {"tuition_fees_2020_21": 18450, "tuition_fees_2022_23": 19835}
    text = answering.fallback_summary([row])
    assert text.startswith("The tuition and fees, 2020-21 is $18,450.") and "2022-23 $19,835" in text


# ---------- 3. Dates compared in U.S. Eastern time ----------

def test_eastern_day_is_used_after_7pm_eastern():
    late_evening = datetime(2026, 11, 2, 2, 30, tzinfo=UTC)  # 9:30 pm Nov 1 in New York, already Nov 2 in UTC
    assert clock.eastern_today(late_evening) == date(2026, 11, 1)
    assert plans.usage_day(late_evening) == date(2026, 11, 1)  # same day as the question limits


def test_deadline_today_is_not_passed_in_the_evening(monkeypatch):
    evening = datetime(2026, 11, 2, 2, 30, tzinfo=UTC)
    monkeypatch.setattr(clock, "datetime", SimpleNamespace(now=lambda tz=None: evening))
    assert presentation.today() == date(2026, 11, 1)
    assert not presentation.deadline_passed(date(2026, 11, 1))  # Nov 1 deadline still open at 9:30 pm Eastern
    assert presentation.deadline_passed(date(2026, 10, 31))


def test_no_server_local_dates_left_where_dates_are_compared():
    for name in ("presentation.py", "list_health.py", "family_report.py", "workspace.py", "accounts.py",
                 "analytics.py"):
        assert "date.today()" not in (ROOT / "backend" / name).read_text(), name
    assert list_health.eastern_today is clock.eastern_today


# ---------- 4. /me/fit: a kind note when the AI fails ----------

def test_fit_returns_checks_and_a_kind_note_when_the_ai_breaks(monkeypatch):
    facts = {"school": {"id": 1, "name": "Test College"}, "chance": "Target", "checks": []}
    monkeypatch.setattr(main, "_require_pro", lambda authorization: "user-1")
    monkeypatch.setattr(pro_features, "get_profile", lambda user_id: {"sat": 1300})
    monkeypatch.setattr(pro_features, "fit_facts", lambda unitid, profile: dict(facts))
    monkeypatch.setattr(plans, "ai_gate", SimpleNamespace(turn=lambda ai: nullcontext()))
    monkeypatch.setattr(plans, "plan_name", lambda user_id: "pro")
    monkeypatch.setattr(main.ai_costs, "spending_paused", lambda: False)
    recorded = []
    monkeypatch.setattr(main.ai_costs, "record", lambda *a, **k: recorded.append(a))
    monkeypatch.setattr(main, "_get_client", lambda: None)

    def broken(*args, **kwargs):
        raise RuntimeError("no API key")
    monkeypatch.setattr(pro_features, "fit_summary", broken)
    result = main.my_fit(1, authorization="Bearer x")
    assert result["summary"] == pro_features.FIT_SUMMARY_FALLBACK and result["summary_fallback"] is True
    assert result["chance"] == "Target" and result["profile_complete"] is True and recorded


def test_fit_page_shows_a_kind_message_on_server_errors():
    school = page_source("school.html")
    assert "We couldn't load your fit check just now" in school and "err.status < 500" in school
    assert "err.status = res.status" in (FRONTEND / "static" / "auth.js").read_text()


# ---------- 5. Teens see "Ask a parent or guardian", never an Upgrade button ----------

def test_teens_get_guardian_text_instead_of_upgrade_buttons():
    auth = (FRONTEND / "static" / "auth.js").read_text()
    assert 'const GUARDIAN_TEXT = "Ask a parent or guardian";' in auth
    assert "plan.can_purchase === false && !isPro()" in auth  # the server's teen flag decides
    assert "upgrade.hidden = !session || isPro() || isMinorAccount();" in auth
    assert "if (cta) cta.hidden = minor;" in auth  # payments off: the dialog offers "Notify me" instead
    assert "new MutationObserver" in auth  # answers and limit messages drawn later are covered too
    for selector in ("#upgrade-btn", ".upgrade-cta:not([data-auth])", '.locked-feature a[href="/pricing"]',
                     'button[data-action="upgrade"]'):
        assert selector in auth
    # Same words as the pricing page and checkout.
    assert "Ask a parent or guardian" in page_source("pricing.html")
    assert "Ask a parent or guardian" in main.MINOR_PURCHASE_MESSAGE


# ---------- 6. CSP without 'unsafe-inline' scripts; supabase-js pinned with SRI ----------

SUPABASE_TAG = ('<script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/dist/umd/supabase.js" '
                'integrity="sha384-rwykjmWNwVxboyFmvK9OXN0wj9hnMHA2aAHtits54DuACyCq0M2PrSNxhRb+hvXT" '
                'crossorigin="anonymous"></script>')


def test_no_inline_scripts_or_handlers_on_any_page():
    pages = sorted(FRONTEND.glob("*.html")) + sorted((FRONTEND / "partials").glob("*.html"))
    for page in pages:
        html = page.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), page.name
        assert not re.search(r"\son[a-z]+\s*=", html), page.name
        for src in re.findall(r'<script src="(/static/[^"]+)"', html):
            assert (FRONTEND / src.removeprefix("/")).exists(), src
    for script in (FRONTEND / "static").rglob("*.js"):
        assert not re.search(r"\son(?:click|load|error|submit|change|input)=", script.read_text()), script.name


def test_supabase_js_has_integrity_on_every_page():
    for page in FRONTEND.glob("*.html"):
        html = page.read_text()
        if "supabase-js" in html:
            assert SUPABASE_TAG in html, page.name
            assert "supabase.min.js" not in html  # jsDelivr's generated minified file must not be used with SRI


def test_csp_allows_no_inline_scripts():
    for turnstile in (False, True):
        csp = main.content_security_policy(turnstile)
        script_src = csp.split("script-src")[1].split(";")[0]
        assert "unsafe-inline" not in script_src and "unsafe-eval" not in script_src
        assert "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/" in script_src
    assert "unsafe-inline" not in main.SECURITY_HEADERS["Content-Security-Policy"].split("style-src")[0]


def test_pricing_reads_the_support_email_from_the_page():
    pricing = (FRONTEND / "pricing.html").read_text()
    assert '<meta name="support-email" content="<!--support-email-->support@collegecopilot.com<!--/support-email-->">' \
        in pricing
    assert "meta[name=\"support-email\"]" in (FRONTEND / "static" / "pages" / "pricing.js").read_text()


# ---------- 7. School name search uses a trigram index ----------

def test_search_index_matches_the_query_expression():
    expression = "regexp_replace(lower(name), '[^a-z0-9]+', ' ', 'g')"
    assert expression in school_lookup.SEARCH_INDEX_SQL and "gin_trgm_ops" in school_lookup.SEARCH_INDEX_SQL
    assert "regexp_replace(lower(s.name), '[^a-z0-9]+', ' ', 'g') AS norm" in school_lookup.RESOLVE_SQL
    assert "WHERE norm %% %(q)s" in school_lookup.RESOLVE_SQL
    assert "trim(norm) = %(q)s OR" not in school_lookup.RESOLVE_SQL


def test_search_index_failure_never_stops_startup(monkeypatch):
    monkeypatch.setattr(school_lookup, "backend", lambda: "postgres")

    def no_db():
        raise school_lookup.DB_ERRORS[0]("down")
    monkeypatch.setattr(school_lookup, "get_db_connection", no_db)
    assert school_lookup.ensure_search_index() is False
    monkeypatch.setattr(school_lookup, "backend", lambda: "duckdb")
    assert school_lookup.ensure_search_index() is False
