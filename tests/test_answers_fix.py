"""Answer quality fixes from the 2026-12-27 inspection (docs/INSPECTION.md on branch inspection).

B2 derived statistics (Purdue "65.3% ... (549 of 3,311)"), M1 raw labels, M2 fallback casing, M3 earnings timing,
M4/M5 majors, m8 comparison gaps, m9 the $110k+ bracket, m11 nested parentheses, M13 seminaries and for-profits.
"""

import re
from pathlib import Path

import pytest

import answering
import guardrails
import majors
import planner
import presentation
from column_labels import LABELS

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PURDUE = [{"id": 243780, "name": "Purdue University-Main Campus", "cds_year": "2025-26", "pct_need_met_ftfy": 65.27,
           "need_fully_met_ftfy": 549, "with_need_ftfy": 3311}]
QUESTION = "Does Purdue meet full financial need?"


def _db_available() -> bool:
    try:
        presentation_rows = guardrails.execute_sql("SELECT 1 AS ok FROM schools LIMIT 1")
        return bool(presentation_rows)
    except Exception:  # noqa: BLE001 - no database
        return False


# ---------- B2: derived statistics ----------

@pytest.mark.parametrize("summary", [
    "At Purdue, 65.3% of first-year students with need had their need fully met (549 of 3,311).",  # the inspection
    "Purdue meets 65.3% of need on average; 549 of 3,311 (65.3%) had their need fully met.",
    "549 of 3,311 first-years, or 65.3%, had their need fully met.",
    "Purdue fully met the need of 65.3% of first-years with need.",
    "At Purdue, 20% (549 of 3,311) had their need met in full.",
])
def test_wrong_derived_statistics_are_rejected(summary):
    assert presentation.unsupported_numbers(summary, PURDUE, QUESTION)


@pytest.mark.parametrize("summary", [
    "In its 2025-26 Common Data Set, Purdue met 65.3% of need on average for first-years with need; 549 of 3,311 "
    "had their need fully met.",
    "At Purdue, 16.6% of first-year students with need had their need fully met (549 of 3,311).",
    "549 of 3,311 first-years with need, or 16.6%, had their need fully met at Purdue.",
    "At Purdue, 17% (549 of 3,311) had their need fully met.",
])
def test_correct_derived_statistics_pass(summary):
    assert presentation.unsupported_numbers(summary, PURDUE, QUESTION) == []


def test_a_count_is_not_a_percentage():
    assert presentation.unsupported_numbers("Purdue fully met 549% of need.", PURDUE, QUESTION)


TWO = [{"id": 166629, "name": "University of Massachusetts-Amherst", "cost_net_price_income_48_75k": 20100},
       {"id": 129020, "name": "University of Connecticut", "cost_net_price_income_48_75k": 27812}]


def test_comparison_may_state_the_gap_and_true_ratios():
    text = ("For a family earning $60,000, the University of Massachusetts-Amherst costs $20,100 a year, $7,712 less "
            "than the University of Connecticut at $27,812.")
    assert presentation.unsupported_numbers(text, TWO, "60,000") == []
    assert presentation.attribution_problems(text, TWO, "60,000") == []
    rounded = text.replace("$7,712", "about $7,700")
    assert presentation.unsupported_numbers(rounded, TWO, "60,000") == []
    assert presentation.unsupported_numbers("UConn costs 1.4 times as much as UMass Amherst.", TWO, "") == []
    assert presentation.unsupported_numbers("UConn costs 3 times as much as UMass Amherst.", TWO, "")
    assert presentation.unsupported_numbers("UConn costs $9,500 more than UMass Amherst.", TWO, "")


def test_summary_guardrail_retries_then_writes_its_own(monkeypatch):
    """The inspection's wrong summary twice in a row: the code-written summary is shown instead."""
    wrong = "At Purdue, 65.3% of first-year students with need had their need fully met (549 of 3,311)."

    class Message:
        stop_reason = "end_turn"
        usage = None
        content = [type("Block", (), {"type": "text", "text": wrong})()]

    class Client:
        class messages:  # noqa: N801 - mimics the SDK
            @staticmethod
            def create(**kwargs):
                return Message()

    monkeypatch.setattr(answering, "_get_client", lambda: Client())
    monkeypatch.setattr(answering, "school_aliases", lambda rows: {})
    stats = {}
    text = answering.write_summary(QUESTION, PURDUE, "", None, None, stats)
    assert stats["outcome"] == "fallback" and stats["calls"] == 2
    assert "65.3" in text and "fully met (549" not in text
    assert presentation.unsupported_numbers(text, PURDUE, QUESTION) == []


# ---------- M1: human labels for every column ----------

def _planner_columns() -> list[tuple[str, str]]:
    lines = (FIXTURES / "planner_columns.txt").read_text().splitlines()
    return [tuple(line.split(".", 1)) for line in lines if line and not line.startswith("#")]


def _labeled(column: str) -> bool:
    return column in presentation.COLUMNS or column in LABELS or column in presentation.HIDDEN_COLUMNS


def test_every_planner_column_has_a_label():
    missing = sorted({f"{t}.{c}" for t, c in _planner_columns() if not _labeled(c)})
    assert not missing, f"add labels to backend/column_labels.py: {missing}"


@pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")
def test_every_column_in_the_database_has_a_label():
    tables = ["schools", "programs", *(s["table_name"] for s in guardrails.execute_sql(
        "SELECT table_name FROM data_sources"))]
    rows = guardrails.execute_sql("SELECT table_name, column_name FROM information_schema.columns "
                                  "WHERE table_schema = 'public' AND table_name = ANY(%s)", (tables,))
    missing = sorted({f"{r['table_name']}.{r['column_name']}" for r in rows if not _labeled(r["column_name"])})
    assert not missing, f"add labels to backend/column_labels.py: {missing}"


_RAW_LABEL = re.compile(r"_|\b(?:ft|ftfy|pct|avg|amt)\b|\b25th composite\b|^[a-z]")


def test_labels_read_as_plain_english():
    labels = {k: v[0] for k, v in presentation.COLUMNS.items()} | LABELS
    bad = {k: v for k, v in labels.items() if "_" in v or re.search(r"\b(?:ftfy|ft|pct|avg)\b", v) or v[:1].islower()}
    assert not bad


def test_cards_show_words_not_database_names():
    row = {"id": 170976, "name": "University of Michigan-Ann Arbor", "cds_year": "2025-26", "factor_gpa":
           "very_important", "factor_class_rank": "not_considered", "with_need_ftfy": 3311, "need_fully_met_ft": 9000,
           "sat_reading_25th": 680, "admit_rate_men": 0.15, "grad_rate_total": 0.93}
    block = presentation.build_blocks([row])[0]
    shown = [(i["label"], i["display"]) for i in block["items"]]
    assert ("How much GPA counts", "Very important") in shown
    assert ("How much class rank counts", "Not considered") in shown
    assert all(not _RAW_LABEL.search(label) for label, _ in shown), shown


def test_unknown_computed_columns_are_spelled_out():
    assert presentation.column_meta("with_need_ftfy_share")[0] == "With need (first-years) (share)"
    assert "SAT" in presentation.column_meta("sat_total_25th")[0]
    assert "_" not in presentation.column_meta("avg_merit_amount")[0]


def test_field_of_study_earnings_are_after_graduating():
    assert presentation.column_meta("earnings_median_4yr")[0] == "Median earnings 4 yrs after graduating"
    rows = [{"id": 1, "name": "Texas A & M University-College Station", "program_name": "Registered Nursing.",
             "earnings_median_4yr": 85000}]
    ok = "Texas A&M nursing graduates earn a median $85,000 4 years after graduation."
    assert presentation.unsupported_numbers(ok, rows, "") == []


# ---------- M2: fallback summary ----------

def test_fallback_keeps_acronyms_and_reads_as_a_sentence():
    row = {"id": 170976, "name": "University of Michigan-Ann Arbor", "cds_year": "2025-26", "gpa_average": 3.9,
           "gpa_submitted_pct": 97.8, "gpa_pct_375_plus": 93.9}
    text = answering.fallback_summary([row])
    assert text.startswith("At University of Michigan-Ann Arbor, the average high school GPA is 3.90.")
    assert "gPA" not in text and "GPA 3.75 and higher 93.9%" in text
    assert answering.lower_first("SAT math, 25th percentile") == "SAT math, 25th percentile"
    assert answering.lower_first("Average net price") == "average net price"


# ---------- M4 / M5: majors ----------

@pytest.mark.parametrize("question,key", [
    ("Best colleges for neuroscience under 30k", "neuroscience"),
    ("compare uw madison and university of minnesota for computer science", "computer_science"),
    ("Which Texas schools have the highest earnings for nursing graduates?", "nursing"),
    ("Computer engineering at Purdue", "computer_engineering"),
])
def test_majors_in_questions(question, key):
    assert majors.majors_in_question(question)[0]["key"] == key


@pytest.mark.parametrize("question", [
    "Which schools give the most financial aid?", "Which colleges have the highest economic mobility?",
    "Show me campus crime statistics at UC Berkeley", "How much is medical school tuition at Harvard?",
    "Is it worth it?",
])
def test_words_that_are_not_majors(question):
    assert majors.majors_in_question(question) == []


def test_major_hint_gives_every_code_and_forbids_our_score():
    hints = guardrails.question_hints("Best colleges for neuroscience under 30k")
    assert "'26.15'" in hints and "30.10" in hints and "Never ORDER BY copilot_score" in hints
    cs = guardrails.question_hints("compare uw madison and university of minnesota for computer science")
    assert "cip_code IN ('11.07', '11.01')" in cs and "related codes" in cs
    assert "LIKE '14.%'" in guardrails.question_hints("best engineering colleges in Ohio")


def test_list_and_ask_share_one_major_map():
    assert majors.resolve_major("neuro")["primary"] == ["26.15"]
    assert majors.resolve_major("undecided")["undecided"]
    assert set(majors.QUESTION_PATTERNS) <= {row[0] for row in majors.MAJOR_CIPS}


def test_planner_prompt_lists_majors_and_limits_our_score():
    prompt = planner.build_prompt("SCHEMA", "2024-25")
    assert "neuroscience 26.15" in prompt and "computer science 11.07, 11.01" in prompt
    assert "Never use copilot_score" in prompt and "worth it" in prompt
    assert "after students COMPLETE the" in prompt


# ---------- m9, m11, M13 ----------

def test_income_over_110k_note():
    rows = [{"name": "Boston University", "cost_net_price_income_110k_plus": 47504}]
    _, notes = guardrails.check_answer("What does BU cost at $120,000?", rows, "")
    assert guardrails.INCOME_110K_NOTE in notes


def test_source_line_has_no_nested_parentheses(monkeypatch):
    monkeypatch.setattr(answering, "get_latest_year", lambda: "2024-25")
    monkeypatch.setattr(answering, "get_data_sources", lambda: [
        {"table_name": "cds_aid", "source": "Common Data Set",
         "data_year": "2023-24 to 2026-27 (each school's latest)"}])
    line = answering.describe_sources("SELECT * FROM cds_aid")
    assert "(2023-24 to 2026-27, each school's latest)" in line and "))" not in line


@pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")
def test_seminaries_left_out_and_for_profits_labeled():
    telshe, jts, northwestern, west_coast_tx, ut_austin = 149329, 192040, 147767, 443331, 228778
    rows = [{"id": i, "name": n} for i, n in ((northwestern, "Northwestern University"),
                                               (telshe, "Telshe Yeshiva-Chicago"),
                                               (jts, "Jewish Theological Seminary of America"),
                                               (west_coast_tx, "West Coast University-Texas"),
                                               (ut_austin, "The University of Texas at Austin"))]
    kept, notes = guardrails.check_answer("Colleges with high earnings", rows, "")
    assert {r["id"] for r in kept} == {northwestern, west_coast_tx, ut_austin}
    assert any("Left out 2 religious seminaries" in n for n in notes)
    assert any("For-profit college in these results: West Coast University-Texas" in n for n in notes)
    kept, _ = guardrails.check_answer("Jewish colleges and seminaries", rows, "")
    assert len(kept) == 5  # asked for
