"""
Reading Federal Student Aid spreadsheets safely: check that a download really is the expected file
type (not an HTML error page), and read .xls/.xlsx sheets as plain rows. Files are only parsed as
data; nothing in them is ever executed (openpyxl/xlrd read cell values only, macros are ignored).
"""

from datetime import date, datetime
from pathlib import Path

MAGIC = {
    ".xlsx": b"PK\x03\x04",
    ".zip": b"PK\x03\x04",
    ".xls": b"\xd0\xcf\x11\xe0",
    ".gz": b"\x1f\x8b",
}


def check_file_type(path: Path) -> Path:
    """Raise ValueError when the file does not start with the signature of its extension."""
    signature = MAGIC.get(path.suffix.lower())
    if signature and not path.read_bytes()[: len(signature)] == signature:
        path.unlink(missing_ok=True)  # so the next run downloads it again
        raise ValueError(f"{path.name} is not a {path.suffix} file (the server may have sent an error page)")
    return path


def read_sheets(path: Path) -> dict[str, list[list]]:
    """Every sheet of an .xls or .xlsx workbook as lists of cell values (dates as date objects)."""
    check_file_type(path)
    if path.suffix.lower() == ".xls":
        import xlrd

        book = xlrd.open_workbook(path)
        sheets = {}
        for sheet in book.sheets():
            rows = []
            for r in range(sheet.nrows):
                row = []
                for c in range(sheet.ncols):
                    cell = sheet.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        row.append(xlrd.xldate_as_datetime(cell.value, book.datemode).date())
                    else:
                        row.append(cell.value)
                rows.append(row)
            sheets[sheet.name] = rows
        return sheets

    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = {}
    for sheet in book.worksheets:
        sheet.reset_dimensions()  # some FSA files declare a wrong sheet size
        sheets[sheet.title] = [
            [v.date() if isinstance(v, datetime) else v for v in row] for row in sheet.iter_rows(values_only=True)
        ]
    return sheets


def table(rows: list[list], first_header: str = "OPEID") -> list[dict]:
    """Rows below the header row (the first row with a cell matching first_header, ignoring case
    and spaces), as dicts keyed by the trimmed header text. Stops at the first fully empty row."""
    def key(value) -> str:
        return " ".join(str(value or "").split())

    wanted = first_header.replace(" ", "").upper()
    for index, row in enumerate(rows):
        if any(key(v).replace(" ", "").upper() == wanted for v in row):
            header = [key(v) for v in row]
            out = []
            for values in rows[index + 1:]:
                if all(v in (None, "") for v in values):
                    break
                out.append(dict(zip(header, values)))
            return out
    raise ValueError(f"no header row with {first_header!r}")


def excel_date(value) -> date | None:
    """A date from a date cell, an Excel serial number or an M/D/YYYY string."""
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and 20000 < value < 80000:
        from datetime import timedelta

        return date(1899, 12, 30) + timedelta(days=int(value))
    if isinstance(value, str):
        for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                pass
    return None
