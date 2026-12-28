"""Release v2 QA fixes: PSEO answer tables, closure wording, unknown-college fallback, personal data in logs,
and the Common Data Set GPA on school lists."""

import datetime
from pathlib import Path

import answering
import app_logs
import presentation
import school_list
import site_feedback
from pages import page_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

UMICH = [
    {"id": 170976, "name": "University of Michigan-Ann Arbor", "cip_code": "11.01",
     "field_name": "Computer and Information Sciences, General", "y1_earnings_median": 111091,
     "y5_earnings_median": 170449, "y10_earnings_median": 213404},
    {"id": 170976, "name": "University of Michigan-Ann Arbor", "cip_code": "11.04",
     "field_name": "Information Science/Studies", "y1_earnings_median": 85613,
     "y5_earnings_median": None, "y10_earnings_median": None},
]


def test_pseo_table_for_one_school_puts_name_above_and_fields_first():
    [table] = presentation.build_blocks(UMICH, "y5_earnings_median")
    assert table["type"] == "table"
    assert table["title"] == "University of Michigan-Ann Arbor" and table["title_school_id"] == 170976
    assert table["first_is_school"] is False
    labels = [c["label"] for c in table["columns"]]
    # field first, no repeated school name, no CIP code, earnings in time order with short headings
    assert labels == ["Field of study", "Median, 1 yr after graduation", "Median, 5 yrs after graduation",
                      "Median, 10 yrs after graduation"]
    assert table["columns"][1]["full_label"] == "Median earnings 1 yr after graduation (2023 dollars)"
    assert table["rows"][0]["cells"][0] == "Computer and Information Sciences, General"
    assert all(r["school_id"] is None for r in table["rows"])


def test_pseo_table_for_several_schools_keeps_school_column_and_field_next_to_it():
    rows = [{**UMICH[0], "id": 1, "name": "A"}, {**UMICH[0], "id": 2, "name": "B"}] * 1
    rows += [{**UMICH[1], "id": i, "name": n} for i, n in ((3, "C"), (4, "D"), (5, "E"), (6, "F"), (7, "G"))]
    blocks = presentation.build_blocks(rows, "y1_earnings_median")
    table = blocks[-1]
    assert "title" not in table
    assert [c["label"] for c in table["columns"]][:2] == ["School", "Field of study"]


def test_closed_school_summary_must_not_say_it_has_not_closed(monkeypatch):
    monkeypatch.setattr(answering, "today", lambda: datetime.date(2026, 12, 26))
    rows = [{"id": 165264, "name": "Laboure College of Healthcare", "closed_date": datetime.date(2026, 9, 13)}]
    bad = "Labouré College of Healthcare has not closed yet, but it is scheduled to close on September 13, 2026."
    assert answering.closure_problems(bad, rows)
    assert not answering.closure_problems("Laboure College of Healthcare closed on September 13, 2026.", rows)
    future = [{**rows[0], "closed_date": datetime.date(2027, 3, 1)}]
    assert not answering.closure_problems("It is scheduled to close on March 1, 2027.", future)


def test_summary_prompt_gets_todays_date():
    assert "TODAY" in answering.SUMMARY_SYSTEM_PROMPT


def test_made_up_college_is_not_passed_off_as_a_real_one(monkeypatch):
    monkeypatch.setattr(answering, "school_basics", lambda ids: [{"id": 231174, "name": "University of Vermont"}])
    made_up = answering.cannot_answer_response("What is the acceptance rate at Northbridge Polytechnic University of "
                                               "Vermont?", [231174])
    assert made_up.response.startswith("I couldn't find a college by that exact name")
    real = answering.cannot_answer_response("What is the mascot at University of Vermont?", [231174])
    assert real.response == answering.NO_ANSWER_FOR_SCHOOL.format(name="University of Vermont")
    nickname = answering.cannot_answer_response("What is UVM's mascot?", [231174])
    assert nickname.response == answering.NO_ANSWER_FOR_SCHOOL.format(name="University of Vermont")


def test_personal_identifiers_are_removed_before_logging():
    text = ("My daughter is 15, lives at 12 Oak Street in Austin TX 78701, SSN 123-45-6789, call 512-555-0199 "
            "or mail mom@example.com. Which Texas colleges cost under $20,000?")
    clean = app_logs.scrub_personal(text)
    for gone in ("12 Oak Street", "123-45-6789", "512-555-0199", "mom@example.com"):
        assert gone not in clean
    assert "Texas colleges cost under $20,000" in clean and "78701" in clean
    plain = "Top 10 schools by SAT 1400-1500 in 2024, top 100 25 2024"
    assert app_logs.scrub_personal(plain) == plain
    assert "123-45-6789" not in site_feedback.clean_text("my ssn 123-45-6789")


def test_over_budget_flag_says_average_when_the_income_range_is_not_reported(monkeypatch):
    import list_health

    monkeypatch.setattr(list_health, "scorecard_year", lambda: "2024-25")
    schools = [{"id": 1, "name": "Carnegie Mellon University", "net_price": 31944,
                "net_price_basis": "average_fallback"},
               {"id": 2, "name": "Cheap U", "net_price": 9000, "net_price_basis": "income"}]
    [flag] = list_health.cost_flags(schools, {"budget": 30000, "family_income": 85000})
    text = str(flag)
    assert "on average" in text and "for your family's income" not in text


def test_school_list_carries_cds_gpa_and_honest_gpa_wording(monkeypatch):
    monkeypatch.setattr(school_list, "_columns", lambda: {"schools": {"id"}, "cds_admissions": {"gpa_average",
                                                                                              "cds_year"}})
    sql = school_list._base_sql(["1 = 1"])
    assert "LEFT JOIN cds_admissions cds" in sql and "cds.gpa_average AS gpa_average" in sql
    row = {"id": 1, "name": "X", "city": "C", "state": "AL", "admission_rate": 0.5, "gpa_average": 3.45,
           "cds_year": "2025-26"}
    profile = school_list.normalize({"gpa": 3.0})
    placed = school_list.place(profile, row)
    c = {"row": row, "placed": placed, "price": school_list.price_for(profile, row), "fit": None, "distance": None}
    item = school_list._item(profile, c)
    assert item["cds_gpa"] == 3.45 and item["cds_year"] == "2025-26"
    # The GPA is used against the college's own Common Data Set figure, and the card says so.
    assert "cds_gpa" in placed["adjustments"] and any("Common Data Set" in r for r in item["reasons"])
    item = school_list._item(profile, {**c, "row": {**row, "gpa_average": None}})
    assert item["cds_gpa"] is None and item["cds_year"] is None
    page = page_source("lists.html")
    assert "no national public data reports" not in page and "cds_gpa" in page
