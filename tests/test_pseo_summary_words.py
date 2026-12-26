from presentation import unsupported_numbers

ROWS = [{"id": 1, "name": "U", "field_name": "Engineering", "y1_earnings_median": 81908, "y5_earnings_median": 110483}]


def test_pseo_year_words_are_allowed():
    summary = "U's engineering graduates earned $81,908 one year and $110,483 five years after graduation."
    assert unsupported_numbers(summary, ROWS, "") == []


def test_number_words_still_checked_without_pseo_columns():
    rows = [{"id": 1, "name": "U", "earnings_median_10yr": 80000}]
    assert unsupported_numbers("U earns $80,000 five years after starting.", rows, "") == ["five"]
