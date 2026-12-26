from answering import unique_rows


def test_unique_rows_drops_exact_repeats_in_order():
    rows = [{"id": 1, "v": 2}, {"id": 2, "v": 3}, {"v": 2, "id": 1}, {"id": 2, "v": 4}]
    assert unique_rows(rows) == [{"id": 1, "v": 2}, {"id": 2, "v": 3}, {"id": 2, "v": 4}]
