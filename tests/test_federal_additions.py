"""
Federal additions (PSEO earnings, FSA Heightened Cash Monitoring, composite scores, closed schools):
parsing, the IPEDS/OPEID crosswalk and the reference schema, on tiny in-memory fixtures. No network,
no database.
"""

import gzip
import io
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("dotenv")

import federal_guard  # noqa: E402
import federal_ids  # noqa: E402
import fsa_files  # noqa: E402
import load_closed_schools  # noqa: E402
import load_fsa_oversight  # noqa: E402
import load_pseo  # noqa: E402
from federal_ids import Crosswalk, clean_opeid  # noqa: E402

# A small IPEDS HD: institution 001234 has a main campus and a branch; 005678 has only a branch-coded
# campus; 009999 has two campuses sharing one 8-digit OPEID (ambiguous).
HD = [
    {"UNITID": "100001", "OPEID": "00123400"},
    {"UNITID": "100002", "OPEID": "00123401"},
    {"UNITID": "200001", "OPEID": "00567801"},
    {"UNITID": "300001", "OPEID": "00999900"},
    {"UNITID": "300002", "OPEID": "00999900"},
    {"UNITID": "400001", "OPEID": "-2"},
]


@pytest.fixture
def crosswalk():
    return Crosswalk.from_hd_rows(HD)


# ---------- crosswalk ----------

@pytest.mark.parametrize("raw, expected", [
    ("00123400", "00123400"), ("123400", "00123400"), (123400.0, "00123400"), ("001234-00", "00123400"),
    ("", None), (None, None), ("-2", None), ("0", None), ("ABC", None), ("123456789", None),
])
def test_clean_opeid(raw, expected):
    assert clean_opeid(raw) == expected


def test_crosswalk_exact_institution_and_campus(crosswalk):
    assert crosswalk.exact("00123401") == [100002]
    # institution-wide facts reach every campus; the branch is marked shared
    assert crosswalk.institution("00123400") == [(100001, False), (100002, True)]
    assert crosswalk.institution("00123401") == [(100001, False), (100002, True)]
    # no main campus in IPEDS: the exact campus stands in for it
    assert crosswalk.institution("00567801") == [(200001, False)]
    assert crosswalk.institution("00000001") == []
    assert crosswalk.campus("00123400") == 100001
    assert crosswalk.campus("00123401") == 100002
    assert crosswalk.campus("00123402") is None  # unknown branch: never falls back to the main campus
    assert crosswalk.campus("00999900") is None  # two UNITIDs share it: ambiguous
    # an IPEDS system office (SECTOR 0) sharing the flagship's OPEID does not make it ambiguous
    with_office = Crosswalk.from_hd_rows(HD + [{"UNITID": "500001", "OPEID": "00777700", "SECTOR": "1"},
                                               {"UNITID": "500002", "OPEID": "00777700", "SECTOR": "0"}])
    assert with_office.campus("00777700") == 500001
    assert with_office.institution("00777700") == [(500001, False)]
    assert federal_ids.HD_URL.startswith("https://nces.ed.gov/")


# ---------- hand-checked overrides (two real IPEDS units on one OPEID) ----------

OVERRIDE_HD = [
    {"UNITID": "214777", "OPEID": "00332900", "SECTOR": "1"}, {"UNITID": "479956", "OPEID": "00332900", "SECTOR": "1"},
    {"UNITID": "240453", "OPEID": "00389600", "SECTOR": "1"}, {"UNITID": "491288", "OPEID": "00389600", "SECTOR": "1"},
    {"UNITID": "240374", "OPEID": "00501500", "SECTOR": "1"}, {"UNITID": "491297", "OPEID": "00501500", "SECTOR": "1"},
    {"UNITID": "160621", "OPEID": "00202500", "SECTOR": "1"}, {"UNITID": "440916", "OPEID": "00202500", "SECTOR": "1"},
    {"UNITID": "151290", "OPEID": "00180500", "SECTOR": "2"}, {"UNITID": "492962", "OPEID": "00180500", "SECTOR": "2"},
]


def test_campus_overrides_pick_the_main_campus():
    cw = Crosswalk.from_hd_rows(OVERRIDE_HD)
    assert cw.campus("00332900") == 214777  # Penn State University Park, not World Campus
    assert cw.campus("00389600") == 240453  # UW-Milwaukee, not its Flex unit
    assert cw.campus("00501500") == 240374  # UW-Parkside, not its Flex unit
    assert cw.campus("00180500") == 151290  # Indiana Tech Fort Wayne
    assert cw.campus("00202500", "05", "52.02") == 160621  # Southern University Baton Rouge
    assert cw.campus("00202500", "18", "22.01") == 440916  # law degrees: Southern University Law Center
    assert cw.campus("00202500", "18", "22") == 440916
    assert cw.campus("00202500", "18", "00") is None  # all-fields professional doctorates mix both units
    assert cw.campus("00202500", "18", "51.38") == 160621  # nursing doctorates: the main campus
    assert cw.campus("00999900") is None  # no override: still ambiguous


def test_campus_override_is_ignored_when_ipeds_changes():
    # IPEDS no longer gives 214777 that OPEID: never force a stale match
    stale = Crosswalk.from_hd_rows([{"UNITID": "479956", "OPEID": "00332900"},
                                    {"UNITID": "499999", "OPEID": "00332900"}])
    assert stale.campus("00332900") is None
    # a single exact match wins over the override table as before
    single = Crosswalk.from_hd_rows([{"UNITID": "479956", "OPEID": "00332900"}])
    assert single.campus("00332900") == 479956


def test_campus_overrides_are_documented():
    doc = (ROOT / "docs" / "data" / "FEDERAL_ADDITIONS.md").read_text()
    for opeid, rule in federal_ids.CAMPUS_OVERRIDES.items():
        assert len(opeid) == 8 and opeid.isdigit() and opeid.endswith("00")
        assert rule.unitid not in rule.other_unitids and rule.evidence
        assert opeid in doc and str(rule.unitid) in doc


def test_pseo_uses_the_override_per_field():
    cw = Crosswalk.from_hd_rows(OVERRIDE_HD)
    rows = [pseo_row(inst="00202500", degree="18", cip="22.01", y1_p50_earnings="50000"),
            pseo_row(inst="00202500", degree="18", cip="00", agg="44", y1_p50_earnings="48000"),
            pseo_row(inst="00202500", degree="05", cip="00", agg="44", y1_p50_earnings="40000"),
            pseo_row(inst="00332900", degree="05", cip="00", agg="44", y1_p50_earnings="60000")]
    out = {(r[1], r[3], r[5]): r[0] for r in load_pseo.build_rows(rows, {}, {}, cw)}
    assert out == {("00202500", "Doctoral - professional practice", "22.01"): 440916,
                   ("00202500", "Doctoral - professional practice", "00"): None,
                   ("00202500", "Bachelor's", "00"): 160621,
                   ("00332900", "Bachelor's", "00"): 214777}


# ---------- load guards ----------

GUARD_COLUMNS = [("school_id", "INTEGER", ""), ("opeid", "TEXT", ""), ("value", "INTEGER", "")]


def test_guard_accepts_a_good_load():
    rows = [(1, "00123400", 5), (2, "00123401", None), (None, "00567800", 7)]
    federal_guard.check_rows("t", GUARD_COLUMNS, rows, min_rows=3, required=("opeid",),
                             min_share={"school_id": 0.6}, existing_rows=3)


@pytest.mark.parametrize("rows, limits, message", [
    ([], {}, "fewer than the minimum"),  # source renamed a sheet/column: nothing parsed
    ([(1, "00123400", 5)] * 2, {}, "fewer than the minimum"),
    ([(1, "00123400")] * 3, {}, "do not have 3 values"),  # shape changed
    ([(1, None, 5)] * 3, {"required": ("opeid",)}, "have no opeid"),
    ([(None, "00123400", 5)] * 3, {"min_share": {"school_id": 0.5}}, "only 0% of rows have school_id"),
    ([(1, "00123400", 5)] * 3, {"existing_rows": 10}, "would replace 10"),  # partial download
])
def test_guard_refuses_a_broken_load(rows, limits, message):
    with pytest.raises(federal_guard.LoadGuardError, match=message):
        federal_guard.check_rows("t", GUARD_COLUMNS, rows, min_rows=3, **limits)


def test_guard_allows_a_checked_shrink():
    federal_guard.check_rows("t", GUARD_COLUMNS, [(1, "00123400", 5)] * 3, min_rows=3, existing_rows=10,
                             allow_shrink=True)


class FakeConn:
    """Enough of a psycopg2 connection for guarded(): records every statement."""

    def __init__(self, existing):
        self.existing, self.sql = existing, []

    def cursor(self):
        conn = self

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=None):
                conn.sql.append(sql)
                self.result = ("x",) if "to_regclass" in sql else (conn.existing,)
                if "to_regclass" in sql and conn.existing is None:
                    self.result = (None,)

            def fetchone(self):
                return self.result

        return Cursor()


def test_loaders_check_before_replacing(monkeypatch):
    """Every federal loader calls the guard before replace_table, so a bad load never drops the old table."""
    for module in (load_pseo, load_fsa_oversight, load_closed_schools):
        source = Path(module.__file__).read_text()
        main = source[source.index("def main("):]
        assert "guarded(" in main and main.index("guarded(") < main.index("replace_table(")
    conn = FakeConn(existing=60000)
    with pytest.raises(federal_guard.LoadGuardError, match="would replace 60,000"):
        federal_guard.guarded(conn, "pseo_earnings", GUARD_COLUMNS, [(1, "x", 1)] * 100, min_rows=10)
    assert not any("DROP" in s for s in conn.sql)
    federal_guard.guarded(FakeConn(existing=None), "new_table", GUARD_COLUMNS, [(1, "x", 1)] * 100, min_rows=10)


def test_loader_minimums_are_below_the_current_sizes():
    assert load_pseo.MIN_ROWS < 60266 and load_fsa_oversight.HCM_MIN_ROWS < 502
    assert load_fsa_oversight.COMPOSITE_MIN_ROWS < 3851 and load_closed_schools.MIN_ROWS < 23128


# ---------- file safety ----------

def test_check_file_type_rejects_an_error_page(tmp_path):
    fake = tmp_path / "list.xlsx"
    fake.write_text("<html>Access denied</html>")
    with pytest.raises(ValueError, match="not a .xlsx file"):
        fsa_files.check_file_type(fake)
    assert not fake.exists()  # removed so the next run downloads it again
    good = tmp_path / "ok.gz"
    good.write_bytes(gzip.compress(b"a,b\n"))
    assert fsa_files.check_file_type(good) == good


def test_table_and_dates():
    rows = [["Title", None], [None, None], ["ID", " OPE  ID "], [1, "00123400"], [None, None], [9, "junk"]]
    assert fsa_files.table(rows, "OPEID") == [{"ID": 1, "OPE ID": "00123400"}]
    with pytest.raises(ValueError):
        fsa_files.table([["nothing"]], "OPEID")
    assert fsa_files.excel_date(45077) == date(2023, 5, 31)
    assert fsa_files.excel_date("12/18/2026") == date(2026, 12, 18)
    assert fsa_files.excel_date(date(2020, 1, 2)) == date(2020, 1, 2)
    assert fsa_files.excel_date(1985.0) is None and fsa_files.excel_date("soon") is None


def test_read_sheets_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active.title = "All HCM Schools"
    book.active.append(["ID", "OPEID"])
    book.active.append([1, "00123400"])
    path = tmp_path / "hcm.xlsx"
    book.save(path)
    assert fsa_files.read_sheets(path) == {"All HCM Schools": [["ID", "OPEID"], [1, "00123400"]]}


# ---------- PSEO ----------

def pseo_row(agg="48", inst="00123400", degree="05", cip="52.02", cohort="2016", years="3", **values):
    row = {"agg_level_pseo": agg, "institution": inst, "degree_level": degree, "cipcode": cip, "grad_cohort": cohort,
           "grad_cohort_years": years, "geo_level": "N"}
    for horizon in ("y1", "y5", "y10"):
        for part in ("p25_earnings", "p50_earnings", "p75_earnings", "grads_earn"):
            row[f"{horizon}_{part}"] = ""
    row.update(values)
    return row


def test_pseo_keeps_the_latest_published_cohort_per_horizon(crosswalk):
    rows = [
        pseo_row(cohort="2013", y1_p50_earnings="40000", y1_p25_earnings="30000", y1_p75_earnings="50000",
                 y1_grads_earn="80", y5_p50_earnings="55000", y10_p50_earnings="70000", y10_grads_earn="40"),
        pseo_row(cohort="2016", y1_p50_earnings="42000", y1_grads_earn="90", y5_p50_earnings="58000"),
        pseo_row(cohort="2019"),  # suppressed everywhere: never chosen
        pseo_row(agg="42", cohort="0000", y1_p50_earnings="99999"),  # all-cohort pool: not used
        pseo_row(agg="36", inst="06", y1_p50_earnings="1"),  # state-level: not an institution
        pseo_row(inst="00123401", degree="07", cip="52", agg="46", cohort="2011", years="5", y1_p50_earnings="61000"),
        pseo_row(inst="00777700", cip="00", agg="44", y5_p50_earnings="50000"),  # no IPEDS match
        pseo_row(inst="00123400", cip="11.07", y1_p50_earnings=""),  # all suppressed: dropped
    ]
    names = {"00123400": "Example U", "00777700": "Unlisted College"}
    fields = {"52.02": "Business Administration", "52": "Business", "00": "All Instructional Programs"}
    out = load_pseo.build_rows(rows, names, fields, crosswalk)
    assert len(out) == 3
    columns = [c[0] for c in load_pseo.COLUMNS]
    by_key = {(r[1], r[5]): dict(zip(columns, r)) for r in out}
    bachelor = by_key[("00123400", "52.02")]
    assert bachelor["school_id"] == 100001 and bachelor["degree_level"] == "Bachelor's"
    assert bachelor["field_level"] == "4" and bachelor["field_name"] == "Business Administration"
    assert (bachelor["y1_cohort"], bachelor["y1_earnings_median"], bachelor["y1_graduates_employed"]) == (
        "2016-2018", 42000, 90)
    assert (bachelor["y5_cohort"], bachelor["y5_earnings_median"]) == ("2016-2018", 58000)
    assert (bachelor["y10_cohort"], bachelor["y10_earnings_median"], bachelor["y10_graduates_employed"]) == (
        "2013-2015", 70000, 40)
    masters = by_key[("00123401", "52")]
    assert masters["school_id"] == 100002 and masters["degree_level"] == "Master's"
    assert masters["y1_cohort"] == "2011-2015"
    assert masters["institution_name"] is None and masters["field_level"] == "2"
    unmatched = by_key[("00777700", "00")]
    assert unmatched["school_id"] is None and unmatched["institution_name"] == "Unlisted College"
    assert unmatched["field_level"] == "all"


def test_pseo_reads_gzipped_csv(tmp_path):
    path = tmp_path / "pseoe_all.csv.gz"
    path.write_bytes(gzip.compress(b"\xef\xbb\xbf" + b"institution,label\n00123400,Example U\n"))
    assert load_pseo.read_text_csv(path) == [{"institution": "00123400", "label": "Example U"}]
    assert load_pseo.cohort_label("2016", "3") == "2016-2018" and load_pseo.cohort_label("0000", "3") is None
    assert load_pseo.EARNINGS_URL.startswith("https://lehd.ces.census.gov/data/pseo/R")


# ---------- Heightened Cash Monitoring ----------

HCM_SHEETS = {
    "All HCM Schools as of 09-01-26": [
        ["Institutions on Heightened Cash Monitoring as of 09-01-2026"] + [None] * 8,
        ["Source: Partner Connect"] + [None] * 8,
        ["ID", "OPEID", "Institution Name", "City", "State", "Country", "Institution Type Desc", "Monitor Method",
         "Reason On Description"],
        [1, "00123400", "Example U", "Town", "AL", "United States", "Private Non-Profit", "HCM - Cash Monitoring 1",
         "Financial  Responsibility"],
        [2, "00567801", "Branchy College", "City", "AR", "United States", "Proprietary", "HCM - Cash Monitoring 2",
         "Severe Program Review Findings"],
        [3, "00845200", "Abroad University", "Far", None, "Wales", "Foreign Private Non-Profit",
         "HCM - Cash Monitoring 1", "Financial Responsibility"],
    ],
    "HCM 1 Schools": [["ID", "OPEID", "Monitor Method"], [1, "00123400", "HCM - Cash Monitoring 1"]],
    "Reimbursement School 09-01-26": [["Title"], ["ID", "OPE ID", "Institution Name"], ["No Data", None, None]],
}


def test_hcm_records_and_rows(crosswalk):
    records = load_fsa_oversight.hcm_records(HCM_SHEETS)
    assert [(r["opeid"], r["level"]) for r in records] == [
        ("00123400", "HCM1"), ("00567801", "HCM2"), ("00845200", "HCM1")]
    assert records[0]["reason"] == "Financial Responsibility"
    rows = load_fsa_oversight.hcm_rows(records, crosswalk, date(2026, 9, 1))
    assert [(r[0], r[3], r[4]) for r in rows] == [
        (100001, False, "HCM1"), (100002, True, "HCM1"), (200001, False, "HCM2")]
    assert all(r[7] == date(2026, 9, 1) for r in rows)
    assert load_fsa_oversight.monitoring_level("Reimbursement") == "Reimbursement"
    assert load_fsa_oversight.monitoring_level("something else") is None


# ---------- composite scores ----------

def composite_sheet(score_header, rows):
    return [["Composite Scores For Private, Non-Profit and Proprietary Institutions"] + [None] * 8,
            ["Item#", "OPEID", "Institution Name", "City", "State", "Zip Code", "Institution Fiscal Year End",
             "Institution Type", score_header]] + rows


def test_composite_scores(crosswalk):
    latest = load_fsa_oversight.composite_records(composite_sheet(
        "Composite Score for Institution's Fiscal Year Ending Between 07/01/2022 - 6/30/2023",
        [[1.0, "00123400", "Example U", "Town", "AL", "1", 45077.0, "Non Profit", 1.25],
         [2.0, "00567801", "Branchy College", "City", "AR", "2", date(2022, 12, 31), "Proprietary", -0.6]]))
    older = load_fsa_oversight.composite_records(composite_sheet(
        "Composite Score for Institution's Fiscal Year Ending Between 07/01/2021 - 6/30/2022",
        [[1.0, "00123400", "Example U", "Town", "AL", "1", 44712.0, "Non Profit", 3.0],
         [2.0, "00999900", "Gone College", "Here", "AK", "3", 44712.0, "Proprietary", 0.9]]))
    assert latest["00567801"]["score"] == -0.6 and latest["00123400"]["fiscal_year_end"] == date(2023, 5, 31)
    rows = load_fsa_oversight.composite_rows({"2022_23": latest, "2021_22": older, "2020_21": {}}, crosswalk)
    columns = [c[0] for c in load_fsa_oversight.COMPOSITE_COLUMNS]
    by_id = {r[0]: dict(zip(columns, r)) for r in rows}
    assert by_id[100001]["financial_responsibility"] == "Zone" and by_id[100001]["composite_score_2021_22"] == 3.0
    assert by_id[100002]["shared_with_main_campus"] and by_id[100002]["composite_score"] == 1.2
    assert by_id[200001]["financial_responsibility"] == "Not financially responsible"
    # only in the older file: no current score, the old one is kept
    assert by_id[300001]["composite_score"] is None and by_id[300001]["financial_responsibility"] is None
    assert by_id[300001]["composite_score_2021_22"] == 0.9
    assert [load_fsa_oversight.responsibility(s) for s in (3.0, 1.5, 1.4, 1.0, 0.9, -1.0, None)] == [
        "Financially responsible", "Financially responsible", "Zone", "Zone", "Not financially responsible",
        "Not financially responsible", None]


# ---------- closed schools ----------

CLOSED_ROWS = [
    [None] * 9,
    ["REPORT DATE", "2026-12-20"] + [None] * 7,
    ["TOTAL", 24413.0] + [None] * 7,
    ["CLOSED DATE", "OPEID", "SCHOOL NAME    ", "LOCATION  ", "ADDRESS", "CITY  ", "STATE", "ZIP CODE",
     "COUNTRY (FOREIGN)   "],
    ["12/18/2026", "00123401", "Example U - Branch", "Example U - Branch", "1 Main St", "Town", "AL", "36000", None],
    ["11/25/2026", "00567800", "Branchy College", "Branchy College", "2 Side St", "City", "AR", "72000", None],
    ["10/01/1999", "00845299", "Abroad U", "Abroad U", "3 High St", "Far", None, None, "Wales"],
    [1985.0, 1.0, 0.0, 1.0, None, None, None, None, None],  # summary table at the bottom of the sheet
]


def test_closed_schools_match_exactly_only(crosswalk):
    report_date, records = load_closed_schools.parse(CLOSED_ROWS)
    assert report_date == "2026-12-20" and len(records) == 3
    rows = load_closed_schools.build_rows(records, crosswalk)
    by_opeid = {r[1]: r for r in rows}
    assert by_opeid["00123401"][0] == 100002 and by_opeid["00123401"][2] is False  # the branch, not the main campus
    assert by_opeid["00567800"][0] is None and by_opeid["00567800"][2] is True  # no exact IPEDS match
    assert by_opeid["00845299"][10] == "Wales" and by_opeid["00845299"][3] == date(1999, 10, 1)
    assert rows[0][3] == date(2026, 12, 18)  # newest first
    assert all(r[11] is None for r in rows)  # no schools table given: unknown, not "false"


def test_closed_schools_still_listed_in_schools(crosswalk):
    _, records = load_closed_schools.parse(CLOSED_ROWS)
    rows = load_closed_schools.build_rows(records, crosswalk, listed_ids={100002, 100001})
    by_opeid = {r[1]: r for r in rows}
    assert by_opeid["00123401"][11] is True  # closed branch campus still in schools
    assert by_opeid["00567800"][11] is False and by_opeid["00845299"][11] is False  # no school_id
    rows = load_closed_schools.build_rows(records, crosswalk, listed_ids=set())
    assert not any(r[11] for r in rows)
    assert load_closed_schools.COLUMNS[11][0] == "still_listed_in_schools"


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_closed_school_zip_is_read_as_data_only(tmp_path):
    xlsx = b"PK\x03\x04 pretend workbook"
    path = load_closed_schools.save_xlsx(zip_bytes({"WKCL.1.xlsx": xlsx}), tmp_path, "2026-12-20")
    assert path.name == "closed_schools_2026-12-20.xlsx" and path.read_bytes() == xlsx
    for members in ({"../evil.xlsx": xlsx}, {"a.xlsx": xlsx, "b.xlsx": xlsx}, {"run.exe": b"MZ"}):
        with pytest.raises(ValueError):
            load_closed_schools.save_xlsx(zip_bytes(members), tmp_path, "x")


def test_closed_school_api_calls_without_network():
    calls = []

    class Response:
        def __init__(self, payload=None, content=b""):
            self.payload, self.content = payload, content

        def raise_for_status(self):
            pass

        def json(self):
            return self.payload

    class Session:
        def post(self, url, **kwargs):
            calls.append((url, kwargs.get("json")))
            if url.endswith("/weekly-closed-school"):
                return Response([{"docType": "WEEKLY_CLOSED_REPORT", "procDate": "2026-12-20", "docStorageId": "42"}])
            return Response(content=b"zip")

    report, content = load_closed_schools.latest_file(Session())
    assert report["procDate"] == "2026-12-20" and content == b"zip"
    assert calls[1] == (load_closed_schools.DOWNLOAD_URL, {"docType": "WEEKLY_CLOSED_REPORT", "docStorageId": "42"})
    assert all(url.startswith("https://user-api.fsapartners.ed.gov/") for url, _ in calls)


# ---------- wiring ----------

def test_sources_are_official_gov_downloads():
    urls = [load_pseo.EARNINGS_URL, load_pseo.INSTITUTIONS_URL, load_pseo.CIP_LABELS_URL, load_fsa_oversight.HCM_URL,
            *load_fsa_oversight.COMPOSITE_URLS.values(), load_closed_schools.SEARCH_URL,
            load_closed_schools.DOWNLOAD_URL]
    assert all(u.startswith("https://") and u.split("/")[2].endswith(".gov") for u in urls)


def test_schema_file_matches_loaders():
    import federal_schema

    expected = federal_schema.render()
    actual = (ROOT / "data" / "federal_schema.sql").read_text()
    assert actual == expected, "regenerate: cd backend && python federal_schema.py > ../data/federal_schema.sql"


def test_refresh_runs_the_federal_loaders_before_scores_and_docs():
    import refresh_data

    names = refresh_data.STEP_NAMES
    for step in ("load_pseo", "load_fsa_oversight", "load_closed_schools"):
        assert names.index(step) < names.index("compute_scores") < names.index("document_sources")
    workflow = (ROOT / ".github" / "workflows" / "data-refresh.yml").read_text()
    assert "python scripts/validate_federal.py" in workflow


def test_copy_to_production_copies_the_new_tables():
    script = (ROOT / "scripts" / "copy_to_production.sh").read_text()
    app_tables = script[script.index("APP_TABLES=("):script.index(")", script.index("APP_TABLES=("))]
    for table in ("pseo_earnings", "heightened_cash_monitoring", "financial_responsibility_scores", "closed_schools"):
        assert table not in app_tables and table in script
