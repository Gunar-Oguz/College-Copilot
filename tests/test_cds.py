"""Tests for the Common Data Set tables: the deterministic CDS parser (scripts/cds/parse_cds.py), the
loader's checks (backend/load_cds.py), the shipped CSVs and the URL re-check helpers. No network, no database."""

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "cds"
sys.path.insert(0, str(ROOT / "backend"))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parse_cds = load_module("parse_cds", ROOT / "scripts" / "cds" / "parse_cds.py")
check_urls = load_module("check_cds_urls", ROOT / "scripts" / "cds" / "check_cds_urls.py")
load_cds = pytest.importorskip("load_cds")


def parse(name):
    return parse_cds.parse([str(FIXTURES / name)], with_c7=False)


# ---------- parser ----------


def test_parser_reads_a_2025_26_form():
    d = parse("form_2025.pdf")
    assert (d["applicants_total"], d["admits_total"], d["enrolled_total"]) == (69617, 61533, 13665)
    assert (d["applicants_men"], d["applicants_women"]) == (33554, 36042)
    assert (d["waitlist_offered"], d["waitlist_accepted"], d["waitlist_admitted"]) == (4571, 2100, 310)
    assert (d["ed_applicants"], d["ed_admits"], d["ea_applicants"], d["ea_admits"]) == (5939, 1102, 12000, 4000)
    assert d["rank_top_tenth_pct"] == 29.9 and d["rank_top_half_pct"] == 87.1 and d["rank_submitted_pct"] == 52.0
    assert d["gpa_average"] == 3.52 and d["gpa_submitted_pct"] == 97.8
    assert (d["transfer_applicants"], d["transfer_admits"], d["transfer_enrolled"]) == (7648, 6945, 3677)


def test_parser_takes_the_all_students_gpa_column():
    # The 'all students' column is the mix of the 'submitted scores' and 'did not submit' columns.
    d = parse("form_2025.pdf")
    assert d["gpa_pct_4_0"] == 9.0 and d["gpa_pct_375_399"] == 27.5 and d["gpa_pct_below_100"] == 0.0


def test_parser_reads_financial_aid_rows():
    d = parse("form_2025.pdf")
    assert (d["h2_degree_seeking_ftfy"], d["h2_degree_seeking_ft"]) == (13981, 60276)
    assert d["pct_need_met_ftfy"] == 62 and d["pct_need_met_ft"] == 59
    assert d["avg_aid_package_ftfy"] == 19469  # "$ 19,469" with a space after the dollar sign
    assert d["avg_need_grant_ftfy"] == 16089
    assert (d["merit_recipients_ftfy"], d["avg_merit_award_ftfy"]) == (5284, 10188)


def test_parser_rejoins_wrapped_rows_of_older_forms():
    d = parse("wrapped_2023.pdf")
    assert (d["applicants_total"], d["admits_total"], d["enrolled_total"]) == (11039, 3641, 779)


def test_parser_leaves_inconsistent_totals_empty():
    # Gender rows (68,153) disagree with the printed total (60,000): no applicants total is guessed.
    d = parse("inconsistent.pdf")
    assert "applicants_total" not in d
    # The 'another gender' box holding men + women is read as the total, not added on top.
    assert d["admits_total"] == 44576


def test_parser_reads_spreadsheets_and_c7_columns():
    d = parse_cds.parse([str(FIXTURES / "sheet_2024.xlsx")])
    assert d["applicants_total"] == 18727 and d["admits_total"] == 4056
    assert d["rank_top_tenth_pct"] == 44.1  # 0.441 formatted as a percent in the sheet
    assert d["c7_rigor"] == "very_important" and d["c7_class_rank"] == "not_considered"
    assert d["c7_essay"] == "important"
    assert d["c7_interview"] is None  # two marks: ambiguous, left empty


def test_c7_reader_uses_column_positions():
    def word(text, x, top):
        return {"text": text, "x0": x, "x1": x + 6 * len(text), "top": top}

    words = [
        word("C7", 20, 80),
        word("Very", 175, 100),
        word("Important", 199, 100),
        word("Important", 260, 100),
        word("Considered", 330, 100),
        word("Not", 400, 100),
        word("Considered", 422, 100),
        word("Rigor", 64, 110),
        word("of", 96, 110),
        word("secondary", 110, 110),
        word("record", 120, 110),
        word("X", 205, 110),
        word("Class", 64, 117),
        word("rank", 98, 117),
        word("X", 450, 117),
        word("Interview", 64, 124),
        word("X", 345, 124),
    ]
    r = parse_cds.c7_from_words(words)
    assert r["rigor"] == "very_important" and r["class_rank"] == "not_considered" and r["interview"] == "considered"


def test_c1_gender_rows_that_contradict_the_total_row_are_flagged():
    # FAU 2025-26: the gender rows add up to 43,701 but the residency total row says 41,299.
    lines = [
        "Total first-time, first-year men who applied 16189",
        "Total first-time, first-year women who applied 27512",
        "Total first-time, first-year(degree-seeking) whoapplied 25020 15063 1216 41299",
        "Total first-time, first-year men who were admitted 8686",
        "Total first-time, first-year women who were admitted 15337",
        "Total first-time, first-year (degree-seeking)whowere admitted 16345 6956 722 24023",
    ]
    d = parse_cds.parse_c1(lines)
    assert d.get("applicants_total") is None and "_c1_inconsistent_applicants" in d
    assert d["admits_total"] == 24023 and "_c1_inconsistent_admits" not in d


def test_c1_rounding_size_gap_keeps_the_gender_sum():
    lines = [
        "Total first-time, first-year men who applied 19128",
        "Total first-time, first-year women who applied 22122",
        "Total first-time, first-year(degree-seeking) whoapplied 36749 2245 2253 41247",
    ]
    d = parse_cds.parse_c1(lines)
    assert d["applicants_total"] == 41250 and not any(k.startswith("_c1") for k in d)


GPA_HEAD = [
    "C11 Percentage of all enrolled, degree-seeking, first-time, first-year students who had high school GPA",
    "Score Range (Students who (Students who did (All enrolled",
    "submitted scores) not submit scores) students)",
]
GPA_ROWS_TEXT = [
    "Percent who had GPA of 4.0 65",
    "Percent who had GPA between 3.75 and 3.99 14",
    "Percent who had GPA between 3.50 and 3.74 14",
    "Percent who had GPA between 3.25 and 3.49 5",
    "Percent who had GPA between 3.00 and 3.24 2",
]


def test_single_gpa_column_from_test_submitters_is_not_taken():
    # FIU: only the 'submitted scores' column is filled; the totals row shows it.
    d = parse_cds.parse_c11(GPA_HEAD + GPA_ROWS_TEXT + ["Totals should = 100% 100 0 0"], False, ())
    assert all(v is None for v in d.values())


def test_single_gpa_column_under_all_enrolled_is_taken():
    d = parse_cds.parse_c11(GPA_HEAD + GPA_ROWS_TEXT + ["Totals should = 100% 0 0 100"], False, ())
    assert d["gpa_pct_4_0"] == 65 and d["gpa_pct_300_324"] == 2


def test_single_gpa_column_that_cannot_be_placed_is_not_taken():
    d = parse_cds.parse_c11(GPA_HEAD + GPA_ROWS_TEXT + ["Totals should = 100%"], False, ())
    assert all(v is None for v in d.values())


def test_hand_checked_newer_year_files_are_loaded_with_the_wider_tolerance_note():
    with open(ROOT / "scripts" / "cds" / "hand_checked_c1.csv", newline="") as f:
        hand = {r["school_id"]: r for r in csv.DictReader(f)}
    with open(load_cds.ADMISSIONS_CSV, newline="", encoding="utf-8") as f:
        rows = {r["school_id"]: r for r in csv.DictReader(f)}
    wider = {sid for sid, r in rows.items() if r["federal_check"].startswith("wider tolerance")}
    assert wider and wider <= set(hand)
    for sid in wider:
        assert int(float(rows[sid]["applicants_total"])) == int(hand[sid]["applicants_total"])
        assert int(float(rows[sid]["admits_total"])) == int(hand[sid]["admits_total"])


# ---------- loader ----------


def test_shipped_csvs_pass_the_loader_checks():
    admissions = load_cds.read_rows(load_cds.ADMISSIONS_CSV, load_cds.ADMISSIONS_COLUMNS)
    aid = load_cds.read_rows(load_cds.AID_CSV, load_cds.AID_COLUMNS)
    assert len(admissions) >= 100 and 100 <= len(aid) <= len(admissions)
    ids = [r[0] for r in admissions]
    assert len(ids) == len(set(ids))
    assert {r[0] for r in aid} <= set(ids)  # no aid row without its admissions row
    years = {r[1] for r in admissions}
    assert years <= {"2023-24", "2024-25", "2025-26", "2026-27"}


def test_every_row_keeps_an_official_source():
    with open(load_cds.ADMISSIONS_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            host = row["source_url"].split("/")[2]
            assert host.endswith(".edu"), row["source_url"]
            assert row["cds_year"] and row["federal_check"].strip()


def good_row(**changes):
    row = {name: None for name, _, _ in load_cds.ADMISSIONS_COLUMNS}
    row.update(
        school_id=1,
        cds_year="2025-26",
        applicants_total=100,
        admits_total=50,
        source_url="https://ir.example.edu/cds.pdf",
        factor_gpa="important",
    )
    row.update(changes)
    return row


@pytest.mark.parametrize(
    "changes",
    [
        {"source_url": "https://www.collegeboard.org/cds.pdf"},
        {"source_url": "https://edu.example.com/cds.pdf"},
        {"source_url": "https://ir.example.edu.example.com/cds.pdf"},
        {"admits_total": 101},
        {"rank_top_tenth_pct": 120.0},
        {"gpa_average": 6.0},
        {"factor_gpa": "very important"},
        {"waitlist_offered": -1},
    ],
)
def test_check_row_rejects_bad_values(changes):
    load_cds.check_row(good_row(), "test")
    with pytest.raises(ValueError):
        load_cds.check_row(good_row(**changes), "test")


def test_convert():
    assert load_cds.convert("", "INTEGER") is None
    assert load_cds.convert("63732.05", "INTEGER") == 63732
    assert load_cds.convert("44.11", "NUMERIC") == 44.11
    assert load_cds.convert("2025-26", "TEXT") == "2025-26"


def test_cds_loader_is_in_the_refresh_pipeline():
    refresh = load_module("refresh_data_cds", ROOT / "scripts" / "refresh_data.py")
    assert "load_cds" in refresh.STEP_NAMES


# ---------- URL re-check ----------


def test_start_year_and_newer_links():
    assert check_urls.start_year("CDS 2025-2026") == 2025
    assert check_urls.start_year("cds_2024-25.pdf") == 2024
    assert check_urls.start_year("2019 and 2021") is None
    html = (
        '<a href="/ir/CDS_2025-26.pdf">2025-26</a><a href="/ir/CDS_2026-27.pdf">2026-2027 CDS</a>'
        '<a href="/ir/CDS_2026-27_definitions.pdf">definitions</a>'
    )
    assert check_urls.newer_links(html, "https://ir.example.edu/cds/", 2025) == [
        "https://ir.example.edu/ir/CDS_2026-27.pdf"
    ]


def test_is_document():
    assert check_urls.is_document(b"%PDF-1.7")
    assert check_urls.is_document(b"PK\x03\x04")
    assert not check_urls.is_document(b"<html>")


def test_loader_refuses_a_shrunken_build(monkeypatch):
    # An almost empty CSV must not replace the tables (nothing touches the database before this check).
    monkeypatch.setattr(load_cds, "read_rows", lambda path, columns: [()] * 3)
    monkeypatch.setattr(load_cds, "get_db_connection", lambda: pytest.fail("database must not be opened"))
    with pytest.raises(SystemExit):
        load_cds.main()
