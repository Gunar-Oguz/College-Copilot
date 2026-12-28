"""Data audit round 3 (docs/data/AUDIT_ROUND3.md): loader and label fixes found by checking against official files."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import load_accreditation  # noqa: E402
import load_all_years  # noqa: E402
import load_recent_years  # noqa: E402
import presentation  # noqa: E402
import school_profile  # noqa: E402
import school_seo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPAYMENT_COUNT_FIELD = "repayment.3_yr_repayment.overall"  # RPY_3YR_N: number of borrowers, not a rate


def _scorecard_school(prefix: str) -> dict:
    return {"id": 484613, "school.name": "University of Phoenix-Arizona",
            f"{prefix}.student.size": 85991, f"{prefix}.{REPAYMENT_COUNT_FIELD}": 278519}


def test_loaders_no_longer_store_the_repayment_cohort_count_as_a_rate():
    for module, year in ((load_all_years, load_all_years.LAST_ACADEMIC_YEAR), (load_all_years, 2020),
                         (load_recent_years, load_recent_years.LAST_YEAR)):
        assert REPAYMENT_COUNT_FIELD not in module.fields_for_api_year(year)
        prefix = load_all_years.api_prefix(year) if module is load_all_years else str(year)
        row = module.school_row(_scorecard_school(prefix), "2024-25", year)
        assert len(row) == module.INSERT_SQL.count("%s")
        assert row[-1] is None  # loan_repayment_rate is the last column
        assert 278519 not in row


def test_schema_documents_scorecard_columns_for_the_planner():
    schema = (ROOT / "data" / "schema.sql").read_text()
    assert "COMMENT ON COLUMN schools.loan_repayment_rate IS 'Discontinued" in schema
    assert "COMMENT ON COLUMN schools.avg_loan_amount IS 'Median federal loan debt" in schema
    assert "COMMENT ON COLUMN schools.first_gen_rate" in schema and "2015-16 and 2016-17" in schema


def test_labels_say_what_the_numbers_are():
    columns = presentation.COLUMNS
    assert columns["avg_loan_amount"][0] == "Median debt of graduates"
    assert "loan_repayment_rate" not in columns and "loan_repayment_rate" in presentation.HIDDEN_COLUMNS
    assert columns["criminal_offenses_per_1000_students"][0].startswith("On-campus")
    assert "federal aid" in columns["first_gen_rate"][0] and "federal aid" in columns["female_share"][0]
    compare = {key: label for key, label, *_ in school_profile.COMPARE_METRICS}
    assert compare["crimes_per_1000"] == "On-campus crimes per 1,000 students"


def test_graduation_window_depends_on_the_kind_of_school():
    assert school_profile.graduation_window(4) == "within 6 years"
    assert school_profile.graduation_window(3) == "within 6 years"
    assert school_profile.graduation_window(2) == "within 150% of normal time"
    assert school_profile.graduation_window(None) == "within 150% of normal time"


def test_two_year_college_summary_does_not_promise_six_years():
    facts = {"name": "Santa Monica College", "type": "Public", "city": "Santa Monica", "state": "CA",
             "stats": {"graduation_rate": 0.3606, "graduation_window": "within 150% of normal time"},
             "net_price_by_income": []}
    text = school_seo.summary(facts)
    assert "36.1% of first-time, full-time students within 150% of normal time" in text
    assert "6 years" not in text


def test_school_page_captions_use_the_graduation_window_and_aid_population():
    js = (ROOT / "frontend" / "static" / "pages" / "school.js").read_text()
    seo = (ROOT / "backend" / "school_seo.py").read_text()
    for source in (js, seo):
        assert '"within 6 years")' not in source
        assert "of federal aid applicants, 2015-17" in source
    assert "s.graduation_window" in js


def test_accreditor_names_drop_dapip_history_text():
    raw = ("Accreditation Commission for Education in Nursing, Inc. ? May 6, 2013  Formerly: National League for "
           "Nursing Accrediting Commission")
    assert load_accreditation.agency_name(raw) == "Accreditation Commission for Education in Nursing, Inc."
    assert load_accreditation.agency_name("Higher Learning Commission") == "Higher Learning Commission"
    assert load_accreditation.agency_name("  ") is None
    assert load_accreditation.joined([load_accreditation.agency_name(raw), "Higher Learning Commission"]) == (
        "Accreditation Commission for Education in Nursing, Inc.; Higher Learning Commission")


def test_summary_writer_sees_median_debt_not_average_loan():
    import answering

    row = {"name": "University of Phoenix-Arizona", "avg_loan_amount": 31553, "federal_loan_rate": 0.625}
    assert answering._writer_row(row) == {"name": "University of Phoenix-Arizona", "median_debt_of_graduates": 31553,
                                          "federal_loan_rate": 0.625}
    assert row["avg_loan_amount"] == 31553  # the rows used for display and checks are unchanged
