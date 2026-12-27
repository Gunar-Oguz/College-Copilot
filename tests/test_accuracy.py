"""
Tests for the accuracy fixes before launch: past deadlines, the tightened summary check, data years,
clearer labels (earnings, net price), "Not available for this year" and the planner's ranking rules.
No API calls; the last tests read the local PostgreSQL database and skip without it.

Run from the repo root:
    python -m pytest tests/test_accuracy.py -v
"""

from datetime import date, timedelta
from types import SimpleNamespace

import psycopg2
import pytest

import answering
import guardrails
import presentation
import pro_features
import school_profile
from planner import Answer, build_prompt
from presentation import build_blocks, column_meta, format_value, mark_deadlines, unsupported_numbers
from pages import page_source  # noqa: E402

TODAY = date(2026, 12, 25)
UCLA = {"id": 110662, "name": "University of California-Los Angeles", "admission_rate": 0.0897,
        "completion_rate": 0.9264, "retention_rate": 0.97}
SOURCE = "U.S. Department of Education College Scorecard, 2024-25 data"


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(presentation, "today", lambda: TODAY)


def deadline(kind, when, unitid=166027, name="Harvard University"):
    return {"unitid": unitid, "name": name, "deadline_type": kind, "deadline_date": when, "notes": None,
            "source_url": "https://college.harvard.edu", "cycle": "Fall 2027"}


# ---------- 1. Past deadlines ----------

def test_deadlines_are_marked_passed_and_upcoming_come_first(fixed_today):
    rows = mark_deadlines([deadline("restrictive_early_action", date(2026, 11, 1)),
                           deadline("regular", date(2027, 1, 1)), deadline("rolling", None)])
    assert [(r["deadline_type"], r["passed"]) for r in rows] == [
        ("regular", False), ("rolling", False), ("restrictive_early_action", True)]


def test_passed_uses_the_real_current_date():
    yesterday, tomorrow = date.today() - timedelta(days=1), date.today() + timedelta(days=1)
    assert presentation.deadline_passed(yesterday) and not presentation.deadline_passed(tomorrow)
    assert not presentation.deadline_passed(None)


def test_chat_deadline_block_has_passed_cycle_and_confirm_line(fixed_today):
    [block] = build_blocks([deadline("restrictive_early_action", date(2026, 11, 1)),
                            deadline("regular", date(2027, 1, 1))])
    assert block["rows"] == [{"type": "Regular Decision", "date": "January 1, 2027", "passed": False},
                             {"type": "Restrictive Early Action", "date": "November 1, 2026", "passed": True}]
    assert block["cycle"] == "Fall 2027" and block["note"] == "Confirm on the school's admissions site"


def test_many_schools_table_labels_passed_dates(fixed_today):
    rows = [deadline("regular", date(2026, 12, 1) if i == 1 else date(2027, 1, 5), i, f"School {i}")
            for i in range(1, 6)]
    [block] = build_blocks(rows)
    assert block["rows"][-1]["passed"] and block["rows"][-1]["cells"][2] == "December 1, 2026 (Passed)"
    assert not block["rows"][0]["passed"] and block["cycle"] == "Fall 2027"


def test_checklist_and_calendar_skip_past_dates(monkeypatch, fixed_today):
    rows = mark_deadlines([deadline("restrictive_early_action", date(2026, 11, 1)),
                           deadline("regular", date(2027, 1, 1))])
    monkeypatch.setattr(pro_features, "_deadlines", lambda ids: rows)
    monkeypatch.setattr(pro_features, "execute_sql", lambda *a, **k: [])
    texts = [text for text, _ in pro_features.default_checklist(166027)]
    assert any("Regular Decision" in t for t in texts)
    assert not any("Restrictive Early Action" in t for t in texts)
    ics = pro_features.deadlines_ics([166027])
    assert "DTSTART;VALUE=DATE:20270101" in ics and "20261101" not in ics


def test_checklist_says_when_every_deadline_has_passed(monkeypatch, fixed_today):
    rows = mark_deadlines([deadline("regular", date(2026, 12, 1))])
    monkeypatch.setattr(pro_features, "_deadlines", lambda ids: rows)
    monkeypatch.setattr(pro_features, "execute_sql", lambda *a, **k: [])
    texts = [text for text, _ in pro_features.default_checklist(166027)]
    assert texts[0].startswith("Deadlines for Fall 2027 have passed")


def test_profile_deadlines_are_marked(monkeypatch, fixed_today):
    monkeypatch.setattr(school_profile, "school_basics", lambda ids: [{"id": 166027, "name": "Harvard University"}])
    monkeypatch.setattr(school_profile, "_table_exists", lambda name: name == "school_deadlines")
    monkeypatch.setattr(school_profile, "review_summary", lambda *a, **k: {})
    monkeypatch.setattr(school_profile, "get_photo", lambda unitid: None)
    monkeypatch.setattr(school_profile, "data_years", lambda deadlines=False: [])
    monkeypatch.setattr(school_profile, "profile_data_years", lambda: [])

    def fake_sql(sql, params=()):
        if "school_deadlines" in sql:
            return [deadline("restrictive_early_action", date(2026, 11, 1)), deadline("regular", date(2027, 1, 1))]
        return []
    monkeypatch.setattr(school_profile, "execute_sql", fake_sql)
    profile = school_profile.school_profile(166027)
    assert [(d["deadline_type"], d["passed"]) for d in profile["deadlines"]] == [
        ("regular", False), ("restrictive_early_action", True)]


# ---------- 2. Summary number check ----------

def test_retention_value_stated_as_graduation_rate_is_rejected():
    bad = unsupported_numbers("UCLA's graduation rate is 97.0%.", [UCLA], "What is UCLA's graduation rate?")
    assert bad and "retention" in bad[0]


@pytest.mark.parametrize("summary", [
    "UCLA's graduation rate is 92.6% and its retention rate is 97.0%.",
    "UCLA has a 97.0% retention rate and a 92.6% graduation rate.",
    "UCLA admits 9.0% of applicants, and 92.6% of its students graduate.",
    "UCLA's acceptance rate is 9.0%.",
])
def test_correct_single_school_statements_pass(summary):
    assert unsupported_numbers(summary, [UCLA], f"Tell me about UCLA {SOURCE}") == []


def test_acceptance_rate_with_graduation_value_is_rejected():
    assert unsupported_numbers("UCLA's acceptance rate is 92.6%.", [UCLA], "") != []


def test_percent_from_the_question_is_still_allowed():
    assert unsupported_numbers("UCLA's graduation rate of 92.6% is above 90%.", [UCLA],
                               "Is UCLA's graduation rate above 90%?") == []


@pytest.mark.parametrize("summary", [
    "UCLA is the #1 public university.",
    "UCLA is ranked highly, with a 92.6% graduation rate.",
    "UCLA is the number one choice.",
    "UCLA students earn a lot after graduation.",
    "UCLA's starting salary is high.",
    "Ninety-three percent of UCLA students graduate.",
    "About a third of UCLA applicants get in.",
])
def test_unsupported_claims_and_spelled_out_numbers_are_rejected(summary):
    assert unsupported_numbers(summary, [UCLA], SOURCE) != []


@pytest.mark.parametrize("summary", [
    "UCLA is one of the most selective public universities, admitting 9.0% of applicants.",
    "No one gets into UCLA easily: it admits 9.0% of applicants.",
])
def test_plain_english_one_is_not_a_number(summary):
    assert unsupported_numbers(summary, [UCLA], SOURCE) == []


def test_spelled_out_number_from_the_question_is_allowed():
    rows = [dict(UCLA, id=i, name=f"School {i}") for i in range(10)]
    assert unsupported_numbers("Here are the top ten schools.", rows, "Top ten schools by graduation rate") == []


def test_sql_limit_no_longer_supports_a_number():
    assert unsupported_numbers("UCLA is in the top 10.", [UCLA], f"What is UCLA's graduation rate? {SOURCE}") == ["10"]


class FakeClient:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(content=[SimpleNamespace(text=self.reply)])


def ask(monkeypatch, summary):
    sql = "SELECT id, name, admission_rate, completion_rate, retention_rate FROM schools WHERE id = 110662 LIMIT 10"
    monkeypatch.setattr(answering, "plan_answer", lambda q, h=None: Answer("result", rows=[dict(UCLA)], source=sql))
    monkeypatch.setattr(answering, "describe_sources", lambda query: SOURCE)
    client = FakeClient(summary)
    monkeypatch.setattr(answering, "_get_client", lambda: client)
    response, _, _ = answering.answer_question("What is UCLA's graduation rate?")
    return response, client


def test_answer_does_not_take_numbers_from_the_sql(monkeypatch):
    response, client = ask(monkeypatch, "UCLA is in the top 10, with a 92.6% graduation rate.")
    assert client.calls == 2  # rejected, retried, then the plain fallback
    # The plain fallback gives the school's own numbers from the data (never the SQL's "top 10").
    assert response.response.startswith("At University of California-Los Angeles, the graduation rate is 92.6%.")
    assert "10" not in response.response


def test_answer_keeps_a_correct_summary(monkeypatch):
    response, client = ask(monkeypatch, "UCLA's graduation rate is 92.6%.")
    assert client.calls == 1 and response.response == "UCLA's graduation rate is 92.6%."


# ---------- 3. Data years ----------

def test_data_years_name_each_source_and_year(monkeypatch):
    monkeypatch.setattr(school_profile, "get_latest_year", lambda: "2024-25")
    monkeypatch.setattr(school_profile, "get_data_sources", lambda: [
        {"table_name": "ipeds_costs", "source": "IPEDS", "data_year": "2023-24"},
        {"table_name": "campus_crime", "source": "Clery", "data_year": "Calendar year 2024"},
        {"table_name": "school_deadlines", "source": "Common App", "data_year": "Fall 2027 entry"},
    ])
    texts = [d["text"] for d in school_profile.data_years(deadlines=True)]
    assert texts[0] == ("College Scorecard 2024-25 (acceptance, retention, net price; graduation and earnings follow "
                        "students who started earlier)")
    assert "IPEDS 2023-24 (tuition, room and board, students, student-faculty ratio)" in texts
    assert "Clery Act 2024 (campus safety)" in texts
    assert any(t.startswith("Application deadlines Fall 2027 entry") for t in texts)
    assert not any("deadlines" in t for t in (d["text"] for d in school_profile.data_years()))


# ---------- 4. Labels and negative net prices ----------

def test_clearer_labels():
    assert column_meta("earnings_median_10yr")[0] == "Median earnings 10 yrs after starting college"
    assert column_meta("cost_avg_net_price")[0] == "Average net price (after grants)"
    labels = {key: label for key, label, _, _ in school_profile.COMPARE_METRICS}
    assert labels["median_earnings"] == "Median earnings 10 yrs after starting college"
    assert "not current salaries" in school_profile.METRIC_NOTES["median_earnings"]
    assert "in-state students only" in school_profile.METRIC_NOTES["net_price"]


def test_negative_net_price_shows_as_zero():
    assert format_value(-2533, column_meta("cost_avg_net_price")[1]) == "$0 (grants exceed cost)"
    assert format_value(12548, column_meta("cost_net_price_income_0_30k")[1]) == "$12,548"
    [block] = build_blocks([{"id": 1, "name": "A", "cost_avg_net_price": -2533}])
    assert block["items"][0]["display"] == "$0 (grants exceed cost)"


def test_out_of_state_questions_get_a_net_price_note():
    note = guardrails.aid_note("How much is UCLA for out-of-state students?", [{"cost_avg_net_price": 1}], "")
    assert note == guardrails.OUT_OF_STATE_NOTE
    assert guardrails.aid_note("How much is UCLA?", [{"cost_avg_net_price": 1}], "") is None


def test_planner_excludes_negative_net_prices_from_cheapest():
    prompt = build_prompt("schema", "2024-25")
    assert "WHERE schools.cost_avg_net_price > 0 ORDER BY" in prompt
    assert "require that column > 0" in prompt


# ---------- 6. Years with no loaded data ----------

def test_unloaded_year_says_not_available():
    rows = [{"id": 1, "name": "UCLA", "year": "2019-20", "completion_rate": None, "retention_rate": 0.96},
            {"id": 1, "name": "UCLA", "year": "2024-25", "completion_rate": None, "retention_rate": 0.97}]
    table = build_blocks(rows)[-1]
    cells = {next(c for c in r["cells"] if c in ("2019-20", "2024-25")): r["cells"] for r in table["rows"]}
    assert "Not available for this year" in cells["2019-20"]
    assert "Not reported" in cells["2024-25"] and "Not available for this year" not in cells["2024-25"]


def test_planner_knows_which_years_are_loaded():
    prompt = build_prompt("schema", "2024-25")
    assert "completion_rate is loaded only for year '2024-25'" in prompt
    assert "earnings_median_10yr only for '2020-21'" in prompt


# ---------- 7. Best value ----------

def test_best_value_requires_a_real_net_price():
    assert "schools.cost_avg_net_price >= 2000" in build_prompt("schema", "2024-25")
    sql = ("SELECT id, name, earnings_median_10yr / cost_avg_net_price AS value_ratio FROM schools "
           "WHERE cost_avg_net_price >= 2000 ORDER BY value_ratio DESC LIMIT 10")
    rows = [{"id": 1, "name": "A", "value_ratio": 9.0}, {"id": 2, "name": "B", "value_ratio": 8.0}]
    _, notes = guardrails.check_answer("What is the best value?", rows, sql)
    assert guardrails.VALUE_NOTE in notes
    _, notes = guardrails.check_answer("What is the best value?", rows, sql.replace(">= 2000", "> 0"))
    assert guardrails.VALUE_NOTE not in notes


# ---------- 5, 8. Page text ----------

def page(name):
    return page_source(name)


def test_score_explanation_and_landing_wording():
    assert "Our own formula, not an official ranking." in page("school.html")
    assert "Our own formula, not an official ranking." in school_profile.METRIC_NOTES["copilot_score"]
    assert "row.note" in page("compare.html")  # the compare page shows each measure's note
    assert "Fall 2027 entry" in page("landing.html")
    landing = page("landing.html")
    assert "Sources shown with answers" in landing and "Sources on every answer" not in landing


# ---------- With the local database ----------

def _db_ready() -> bool:
    try:
        return bool(school_profile.execute_sql("SELECT to_regclass('data_sources') IS NOT NULL AS ok")[0]["ok"])
    except (psycopg2.Error, RuntimeError):
        return False


@pytest.mark.skipif(not _db_ready(), reason="PostgreSQL with data_sources not available")
def test_school_and_compare_apis_return_data_years():
    profile = school_profile.school_profile(110662, review_limit=0)
    texts = [d["text"] for d in profile["data_years"]]
    assert texts[0].startswith("College Scorecard 20") and any(t.startswith("IPEDS 20") for t in texts)
    compared = school_profile.compare_schools([110662, 110635])
    assert compared["data_years"][0]["source"] == "College Scorecard"
    assert all("passed" in d for d in profile["deadlines"])
