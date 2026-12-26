"""Deadline extraction (pass 1), the two-pass agreement and merge rules, and the deadline / state aid
loaders. Small inline fixtures only: no database, no network, no Claude API."""

import csv
import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import deadline_extract as dx  # noqa: E402
import load_deadlines  # noqa: E402
import load_state_aid  # noqa: E402


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


collect = _script("collect_deadlines")
refresh = _script("refresh_data")


def found(html, cycle_ok=True):
    kept, _ = dx.plausible(dx.parse_deadlines(dx.html_to_blocks(html)), cycle_ok)
    return {(f.deadline_type, f.deadline_date) for f in kept}


# ---------------------------------------------------------------- pass 1 parsing

def test_sentences_name_type_and_date():
    html = """<p>Our single-choice early action application is due Nov. 1.</p>
              <p>The regular decision application is due Jan. 1, 2027.</p>"""
    assert found(html) == {("restrictive_early_action", date(2026, 11, 1)), ("regular", date(2027, 1, 1))}


def test_heading_then_label_and_date_lines():
    html = """<h3>Early Decision Deadlines</h3><div>Application</div><div>November 2</div>
              <div>Notification Date</div><div>December 14</div>
              <h3>First-Year Regular Admission Deadlines</h3><div>Application*</div><div>January 5</div>
              <div>CSS Profile and FAFSA</div><div>February 1</div>"""
    assert found(html) == {("early_decision", date(2026, 11, 2)), ("regular", date(2027, 1, 5))}


def test_table_uses_the_deadline_column_not_notification():
    html = """<table><tr><th>Plan</th><th>Application deadline</th><th>Decision notification</th></tr>
              <tr><td>Early Action</td><td>November 15</td><td>January 31</td></tr>
              <tr><td>Regular Decision</td><td>February 1</td><td>March 31</td></tr></table>"""
    assert found(html) == {("early_action", date(2026, 11, 15)), ("regular", date(2027, 2, 1))}


def test_transposed_table():
    html = """<table><tr><th></th><th>Early Decision II</th><th>Regular Decision</th></tr>
              <tr><td>Application due</td><td>January 3</td><td>January 15</td></tr>
              <tr><td>Decisions released</td><td>February 15</td><td>April 1</td></tr></table>"""
    assert found(html) == {("early_decision_2", date(2027, 1, 3)), ("regular", date(2027, 1, 15))}


def test_transfer_notification_and_scholarship_dates_are_ignored():
    html = """<p>Transfer regular decision applications are due March 1.</p>
              <p>Early action decisions released by December 15.</p>
              <p>Merit scholarship priority deadline: December 1.</p>"""
    assert found(html) == set()


def test_uc_filing_period_gives_the_last_day():
    html = "<p>October 1 - November 30:</p><p>Submit your fall 2027 UC Application.</p>"
    assert found(html) == {("regular", date(2026, 11, 30))}


def test_rolling_admission_has_no_date():
    assert ("rolling", None) in found("<p>We review applications on a rolling admission basis.</p>")


def test_scripts_and_styles_are_never_read():
    html = "<script>var x = 'Early Decision: November 1';</script><style>p{}</style><p>Hello</p>"
    assert dx.page_text(dx.html_to_blocks(html)) == "Hello"


# ---------------------------------------------------------------- plausibility

def test_plausibility_checks():
    items = [dx.Found("early_decision", date(2027, 3, 1), True, ""),   # early deadline in March
             dx.Found("regular", date(2025, 1, 15), True, ""),         # outside the cycle
             dx.Found("regular", date(2027, 1, 15), False, ""),
             dx.Found("early_action", date(2026, 11, 1), False, "")]
    kept, dropped = dx.plausible(items, cycle_ok=True)
    assert {(f.deadline_type, f.deadline_date) for f in kept} == {("regular", date(2027, 1, 15)),
                                                                  ("early_action", date(2026, 11, 1))}
    assert len(dropped) == 2


def test_year_less_dates_dropped_on_a_page_about_another_cycle():
    html = "<p>Fall 2026 entry</p><p>Early action applications are due November 1.</p>"
    blocks = dx.html_to_blocks(html)
    current, stale = dx.cycle_signals(dx.page_text(blocks))
    assert (current, stale) == (0, 1)
    assert found(html, cycle_ok=current > 0 or stale == 0) == set()
    # A stated year in range still counts.
    assert found("<p>Fall 2026</p><p>Early action applications are due November 1, 2026.</p>", False) == {
        ("early_action", date(2026, 11, 1))}


def test_ed_after_regular_is_dropped():
    items = [dx.Found("early_decision", date(2027, 1, 10), True, ""), dx.Found("regular", date(2027, 1, 5), True, "")]
    kept, dropped = dx.plausible(items, True)
    assert [f.deadline_type for f in kept] == ["regular"] and "after the regular deadline" in dropped[0]


def test_fee():
    blocks = dx.html_to_blocks("<p>The application fee is $75 (fee waivers available).</p>")
    assert dx.find_fee(blocks) == 75
    assert dx.mentions_fee_waiver(dx.page_text(blocks))
    assert dx.find_fee(dx.html_to_blocks("<p>Application fee: $50 or $65 for international students</p>")) is None


# ---------------------------------------------------------------- two passes and merge

SCHOOL = {"unitid": 1, "name": "Test College", "pages": [{
    "url": "https://admissions.test.edu/deadlines", "fetched_at": "2026-12-26T10:00:00+00:00",
    "deadlines": [["early_action", "2026-11-01", False], ["regular", "2027-01-15", True]],
    "excerpt": "Early Action: November 1\nRegular Decision: January 15, 2027", "fee": None, "fee_waiver": False}]}


def test_only_agreeing_and_quoted_deadlines_are_kept():
    claude = {"data": {"deadlines": [
        {"page": 1, "deadline_type": "early_action", "month": 11, "day": 1, "year": None,
         "quote": "Early Action: November 1"},
        {"page": 1, "deadline_type": "regular", "month": 1, "day": 20, "year": 2027,
         "quote": "Regular Decision: January 15, 2027"},
        {"page": 1, "deadline_type": "early_decision", "month": 11, "day": 1, "year": None,
         "quote": "not on the page"},
    ]}}
    items, _ = collect.claude_items(claude, SCHOOL)
    assert [i["deadline_type"] for i in items] == ["early_action", "regular"]  # invented quote dropped
    both = collect.agreed(SCHOOL, items)
    assert [(b["type"], b["date"]) for b in both] == [("early_action", "2026-11-01")]  # January 20 disagrees


def old_row(kind, day):
    return {k: "" for k in collect.CSV_FIELDS} | {"unitid": "1", "school_name": "Test College", "deadline_type": kind,
                                                  "deadline_date": day, "source_url": "https://grid.example/old.pdf",
                                                  "cycle": "Fall 2027"}


def test_merge_keeps_old_rows_and_records_changes():
    fresh = collect.school_rows(1, "Test College", [
        {"type": "early_action", "date": "2026-11-01", "url": "https://admissions.test.edu/d", "quote": "EA: Nov 1",
         "year_stated": False, "fetched_at": "2026-12-26T10:00:00"},
        {"type": "regular", "date": "2027-01-15", "url": "https://admissions.test.edu/d", "quote": "RD: Jan 15",
         "year_stated": True, "fetched_at": "2026-12-26T10:00:00"}], fee=70, waiver=None)
    old = [old_row("early_action", "2026-11-01"), old_row("regular", "2027-01-05"), old_row("priority", "2026-12-01")]
    final, changes = collect.merge_existing(old, {1: fresh})
    by_type = {r["deadline_type"]: r for r in final}
    assert set(by_type) == {"early_action", "regular", "priority"}
    assert by_type["regular"]["deadline_date"] == "2027-01-15"  # newer official page wins
    assert by_type["priority"]["verification"].startswith("earlier research")  # kept, not contradicted
    assert by_type["early_action"]["application_fee"] == 70
    kinds = {c["change"].split(":")[0] for c in changes}
    assert kinds == {"replaced", "confirmed by official page (source updated)"}


def test_a_second_round_the_page_does_not_mention_is_kept():
    fresh = collect.school_rows(1, "Test College", [
        {"type": "early_action", "date": "2026-11-02", "url": "https://admissions.test.edu/d", "quote": "EA: Nov 2",
         "year_stated": False, "fetched_at": "2026-12-26T10:00:00"}], fee=None, waiver=None)
    old = [old_row("early_action", "2026-11-02"), old_row("early_action", "2027-02-01")]
    final, changes = collect.merge_existing(old, {1: fresh})
    assert sorted(r["deadline_date"] for r in final) == ["2026-11-02", "2027-02-01"]
    assert [c["change"] for c in changes] == ["confirmed by official page (source updated)"]


def test_rolling_rows_never_carry_a_date():
    item = {"url": "https://x.edu/a", "year_stated": False, "fetched_at": "2026-12-26T10:00:00"}
    rows = collect.school_rows(1, "X", [{**item, "type": "rolling", "date": "2027-04-01",
                                         "quote": "Rolling admission after April 1"},
                                        {**item, "type": "rolling", "date": None, "quote": "Rolling admission"}],
                               fee=None, waiver=None)
    assert len(rows) == 1 and rows[0]["deadline_date"] == "" and "April 1" in rows[0]["notes"]


# ---------------------------------------------------------------- loaders and pipeline

def test_deadline_csv_loads_and_old_layout_still_reads(tmp_path):
    rows = load_deadlines.read_rows()
    assert len(rows) >= 213 and all(len(r) == len(load_deadlines.COLUMNS) for r in rows)
    assert all(r[2] is None or dx.FIRST_DAY <= r[2] <= dx.LAST_DAY for r in rows)
    old = tmp_path / "old.csv"
    old.write_text("unitid,school_name,deadline_type,deadline_date,notes,source_url,cycle\n"
                   "1,X,regular,2027-01-05,,https://x.edu,Fall 2027\n")
    assert load_deadlines.read_rows(old)[0][6:] == (None, None, None, None)


def test_deadline_rows_from_official_pages_cite_edu_pages():
    with open(load_deadlines.CSV_PATH, newline="", encoding="utf-8") as f:
        official = [r for r in csv.DictReader(f) if (r.get("verification") or "").startswith("official page")]
    for r in official:
        assert ".edu" in r["source_url"].split("/")[2] and r["checked_on"] and "Page says" in r["notes"]


def test_state_aid_csv_every_number_is_quoted(tmp_path):
    rows = load_state_aid.read_rows()
    assert len(rows) >= 20 and len({r[0] for r in rows}) >= 15
    bad = tmp_path / "bad.csv"
    with open(load_state_aid.CSV_PATH, newline="", encoding="utf-8") as f:
        first = next(csv.DictReader(f))
    first["award_amount"] = "Up to $99,999"
    with open(bad, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, first.keys())
        w.writeheader()
        w.writerow(first)
    with pytest.raises(ValueError, match="99,999"):
        load_state_aid.read_rows(bad)


def test_state_aid_step_runs_after_deadlines():
    names = refresh.STEP_NAMES
    assert names.index("load_deadlines") < names.index("load_state_aid") < names.index("document_sources")
    assert refresh.MIN_ROWS["state_aid_programs"] == 15
