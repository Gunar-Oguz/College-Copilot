"""
Planner routing rules decided in code: SAT/ACT ranges and test policy go to ipeds_admissions, programs years
with no data (2023-24) are refused or explained, and "N schools like X" returns N schools.
"""

import json

import pytest

import guardrails
import planner
from guardrails import (TEST_SCORES_HINT, missing_programs_year_error, missing_programs_years, programs_gap_note,
                        question_hints)
from planner import _Session, build_prompt

YEARS = ["2020-21", "2021-22", "2022-23", "2024-25"]  # what production keeps


@pytest.fixture
def program_years(monkeypatch):
    monkeypatch.setattr(guardrails, "programs_years", lambda: YEARS)


@pytest.mark.parametrize("question", [
    "What is the SAT range at UCLA?",
    "What's the middle 50% ACT at Michigan?",
    "25th percentile SAT math score at Georgia Tech",
    "Is MIT test optional?",
    "Which colleges in Ohio are test-blind?",
    "Does Harvard require the SAT?",
    "How many schools in California are test optional?",  # counts get the hint too
    "What SAT scores do admitted students need at Duke? Give me the range",
])
def test_score_range_and_test_policy_questions_get_the_ipeds_hint(question):
    assert TEST_SCORES_HINT in question_hints(question)


@pytest.mark.parametrize("question", [
    "What's the average SAT score at MIT?",
    "Which 10 schools in Texas have the highest average SAT?",
    "What is the acceptance rate at UCLA?",
    "Act now: cheapest colleges in Utah",
])
def test_average_sat_and_other_questions_do_not(question):
    assert TEST_SCORES_HINT not in question_hints(question)


def test_prompt_routes_ranges_to_ipeds_admissions_and_lists_programs_years():
    prompt = build_prompt("schema", "2024-25", YEARS)
    assert "ipeds_admissions" in prompt and "'Considered but not required' (= test optional)" in prompt
    assert "schools.sat_average and\n  schools.act_median are only for \"average SAT/ACT\"" in prompt
    assert "programs has rows only for these years: 2020-21, 2021-22, 2022-23, 2024-25" in prompt
    assert "programs has rows only" not in build_prompt("schema", "2024-25")


def test_missing_programs_years():
    assert missing_programs_years(YEARS) == ["2023-24"]
    assert missing_programs_years(["2015-16", "2018-19"]) == ["2016-17", "2017-18"]
    assert missing_programs_years(["2024-25"]) == []


def test_programs_query_for_a_missing_year_is_sent_back(program_years):
    sql = "SELECT COUNT(*) FROM programs WHERE year = '2023-24' AND cip_code = '11.07'"
    error = missing_programs_year_error(sql)
    assert "no rows for 2023-24" in error and "cannot_answer" in error and "2024-25" in error
    assert missing_programs_year_error("SELECT COUNT(*) FROM programs WHERE year = '2022-23'") is None
    assert missing_programs_year_error("SELECT name FROM schools WHERE year = '2023-24'") is None  # not programs
    reply = json.loads(_Session().call("run_query", {"sql": sql}))
    assert "no rows for 2023-24" in reply["error"]


def test_trend_across_the_gap_gets_a_note(program_years, monkeypatch):
    monkeypatch.setattr(guardrails, "missing_programs_years", lambda: ["2023-24"])
    rows = [{"id": 1, "name": "A", "year": y, "earnings_median_1yr": 1} for y in YEARS]
    note = programs_gap_note(rows, "SELECT ... FROM programs p ...")
    assert note and "2023-24" in note and "from 2022-23 to 2024-25" in note
    assert programs_gap_note(rows[:3], "SELECT ... FROM programs") is None  # doesn't span the gap
    assert programs_gap_note(rows, "SELECT ... FROM schools") is None
    _, notes = guardrails.check_answer("How have CS earnings changed?", rows, "SELECT year FROM programs")
    assert any("2023-24" in n for n in notes)


def test_similar_schools_returns_the_number_asked_for(monkeypatch):
    seen = {}

    def fake_similar(**args):
        seen.update(args)
        return [{"id": 1, "name": "X", "role": "reference"}]

    monkeypatch.setattr(planner, "find_similar_schools", fake_similar)
    _Session("Find 5 schools like MIT but cheaper").call("find_similar_schools",
                                                        {"school_id": 166683, "cheaper": True, "limit": 25})
    assert seen["limit"] == 5
    _Session("Schools like MIT").call("find_similar_schools", {"school_id": 166683, "limit": 12})
    assert seen["limit"] == 12  # no number asked: the model's limit stands


def test_claude_calls_time_out_instead_of_holding_an_ai_slot_for_minutes(monkeypatch):
    """QA: the SDK default (10 minutes, 2 retries) let one stuck connection hold an AI slot for up to 30 minutes."""
    import answering
    import planner

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    client = planner.new_client()
    assert client.timeout == planner.AI_TIMEOUT_SEC == 60 and client.max_retries == 2
    monkeypatch.setattr(answering, "_client", None)
    monkeypatch.setattr(planner, "_client", None)
    assert answering._get_client().timeout == 60 and planner._get_client().timeout == 60
