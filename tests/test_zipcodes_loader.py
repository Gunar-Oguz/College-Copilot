"""Tests for the ZIP code loader: zero-padding and the Census Gazetteer check (no network, no database)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import load_zipcodes  # noqa: E402

CSV_HEADER = "zip_code;usps_city;stusps_code;ste_name;population;geo_point_2d\n"
CSV_ROWS = (
    "2771;Seekonk;MA;Massachusetts;15000.0;41.84, -71.32\n"
    "2138;Cambridge;MA;Massachusetts;38000.0;42.38004, -71.13464\n"
    "728;Ponce;PR;Puerto Rico;;18.03, -66.62\n"
    "10979;Sterling Forest;NY;New York;162.0;41.18272, -74.31501\n"
    "06390;Fishers Island;NY;New York;200.0;41.26, -72.0\n"
    "06339;Ledyard;CT;Connecticut;9000.0;41.44, -72.0\n"
    "abc;Bad;XX;Nowhere;;1, 2\n"
    "10980;No Point;NY;New York;;\n"
)
GAZETTEER = (
    "GEOID|GEOIDFQ|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG\n"
    "02138|860Z200US02138|1|0|1|0|42.379981|-71.135002\n"
    "02771|860Z200US02771|1|0|1|0|42.50|-71.32\n"
    "02133|860Z200US02133|1|0|1|0|42.3588|-71.0638\n"
    "06338|860Z200US06338|1|0|1|0|41.47|-71.97\n"
    "99999|860Z200US99999|1|0|1|0|60.0|-150.0\n"
)


def write_fixtures(tmp_path: Path) -> tuple[Path, Path]:
    csv_path = tmp_path / "zipcodes.csv"
    csv_path.write_text(CSV_HEADER + CSV_ROWS, encoding="utf-8-sig")  # with a byte order mark, like the real file
    gazetteer_path = tmp_path / "2026_Gaz_zcta_national.txt"
    gazetteer_path.write_text(GAZETTEER, encoding="utf-8")
    return csv_path, gazetteer_path


def test_zip_codes_are_zero_padded_and_keep_city_and_state(tmp_path):
    csv_path, _ = write_fixtures(tmp_path)
    rows = {row[0]: row for row in load_zipcodes.read_zip_codes(csv_path)}
    assert rows["02771"][:3] == ("02771", "Seekonk", "MA")
    assert rows["00728"][:4] == ("00728", "Ponce", "PR", None)
    assert rows["02138"][4:] == (42.38004, -71.13464)
    assert "10979" in rows
    assert "00abc" not in rows and "10980" not in rows  # not a number / no coordinates


def test_gazetteer_reads_pipe_and_tab_files(tmp_path):
    _, gazetteer_path = write_fixtures(tmp_path)
    coords = load_zipcodes.read_gazetteer(gazetteer_path)
    assert coords["02133"] == (42.3588, -71.0638)
    tab_path = tmp_path / "2020_Gaz_zcta_national.txt"
    tab_path.write_text("GEOID\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG       \n"
                        "00601\t1\t0\t1\t0\t18.180555\t-66.749961     \n", encoding="utf-8")
    assert load_zipcodes.read_gazetteer(tab_path) == {"00601": (18.180555, -66.749961)}


def test_gazetteer_reports_disagreements_and_adds_missing_zctas_with_one_state(tmp_path):
    csv_path, gazetteer_path = write_fixtures(tmp_path)
    rows = load_zipcodes.read_zip_codes(csv_path)
    coords = load_zipcodes.read_gazetteer(gazetteer_path)

    far = load_zipcodes.coordinate_disagreements(rows, coords)
    assert [(z, s) for z, s, _ in far] == [("02771", "MA")]  # ~45 miles off; Cambridge agrees

    added, skipped = load_zipcodes.gazetteer_additions(rows, coords)
    assert added == [("02133", "", "MA", None, 42.3588, -71.0638)]
    assert skipped == ["06338", "99999"]  # prefix 063 is CT and NY; 999 is not in the CSV

    merged = load_zipcodes.merge_gazetteer(rows, gazetteer_path)
    assert len(merged) == len(rows) + 1
    assert load_zipcodes.merge_gazetteer(rows, tmp_path / "missing.txt") == rows


def test_gazetteer_path_prefers_env_then_latest_file(tmp_path, monkeypatch):
    monkeypatch.setattr(load_zipcodes, "GAZETTEER_DIR", tmp_path)
    monkeypatch.delenv("ZIP_GAZETTEER_FILE", raising=False)
    assert load_zipcodes.gazetteer_path() is None
    for year in (2024, 2026, 2025):
        (tmp_path / f"{year}_Gaz_zcta_national.txt").write_text("GEOID\n")
    assert load_zipcodes.gazetteer_path().name == "2026_Gaz_zcta_national.txt"
    monkeypatch.setenv("ZIP_GAZETTEER_FILE", "/elsewhere/gaz.txt")
    assert load_zipcodes.gazetteer_path() == Path("/elsewhere/gaz.txt")


def test_school_coordinates_are_kept_without_the_api_key():
    assert "s.latitude IS NULL" in load_zipcodes.UPDATE_MISSING_SCHOOLS_SQL
    assert "IS NULL" not in load_zipcodes.UPDATE_SCHOOLS_SQL
