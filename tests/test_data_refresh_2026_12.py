"""Data refresh December 2026 (docs/data/REFRESH_2026_12.md): NSF HERD FY2025 and College Scorecard year handling."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import load_all_years  # noqa: E402
import load_programs  # noqa: E402
import load_research  # noqa: E402


def test_herd_loader_reads_fy2025_from_nsf_and_labels_every_place_with_that_year():
    assert load_research.HERD_YEAR == 2025
    assert load_research.URL == "https://ncses.nsf.gov/821/assets/0/files/higher_education_r_and_d_2025.zip"
    assert load_research.URL.startswith("https://ncses.nsf.gov/")
    assert load_research.ZIP_PATH.name == "higher_education_r_and_d_2025.zip"
    assert load_research.SOURCE["year"] == "FY2025"
    total = dict((name, desc) for name, _, desc in load_research.COLUMNS)["rd_total_amount"]
    assert "FY2025" in total and "FY2024" not in total


def test_herd_loader_has_no_stale_fiscal_year_left():
    source = Path(load_research.__file__).read_text()
    assert "_2024" not in source and '"FY2024"' not in source and "in FY2024" not in source


def test_scorecard_newest_row_still_comes_from_latest_and_keeps_its_label():
    # The 2024-25 row is the API's "latest" view of the October 15 2026 release (graduation, earnings, debt).
    assert load_all_years.LAST_ACADEMIC_YEAR == 2024
    assert load_all_years.api_prefix(2024) == "latest"
    assert load_all_years.api_prefix(2023) == "2023"
    assert load_all_years.academic_year_label(2024) == "2024-25"
    assert "latest.aid.median_debt.completers.overall" in load_all_years.fields_for_api_year(2024)
    assert "2023.aid.median_debt.completers.overall" in load_all_years.fields_for_api_year(2023)


def test_programs_keep_2023_24_empty_rather_than_duplicating_latest():
    # In the October 2026 release the API's 2023 field-of-study view carries the same debt as "latest" and no
    # earnings, so loading it as 2023-24 would repeat the 2024-25 numbers under another year.
    assert load_programs.programs_response_key(2024) == "latest.programs.cip_4_digit"
    assert load_programs.programs_response_key(2023) is None
    assert load_programs.programs_response_key(2022) == "2022.programs.cip_4_digit"
