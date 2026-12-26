"""
Load Federal Student Aid's cumulative closed school list into closed_schools: every school location
(by 8-digit OPEID) that FSA records as closed, with the closure date. FSA compiles the file every
Sunday on FSA Partner Connect ("Weekly Closed School Search File").

The file sits behind Partner Connect's public reports API: a POST to /reports/search/weekly-closed-school
returns the latest file's id, and a POST to /reports/download returns a zip holding one .xlsx. Both are
the same calls the public page https://fsapartners.ed.gov/additional-resources/reports/weekly-closed-school-search-file
makes; no sign-in is needed.

school_id is filled only when the closed location's 8-digit OPEID matches an IPEDS UNITID exactly, so
the closure of a branch location never marks the main campus as closed. Most closed schools have no
current IPEDS record (they closed years ago), so school_id is NULL for most rows.

still_listed_in_schools marks closed locations that are still in the latest year of the schools table
(College Scorecard 2024-25 data predates their closure). The backend can flag or hide them:
    SELECT school_id, closed_date, is_main_campus FROM closed_schools WHERE still_listed_in_schools
Run this loader after the schools table is loaded (refresh_data.py does).

Usage (from backend/):
    python load_closed_schools.py [--file path/to/WKCL.xlsx]
"""

import argparse
import io
import zipfile
from pathlib import Path

import requests
from dotenv import load_dotenv

from database import get_db_connection
from federal_guard import guarded
from federal_ids import clean_opeid, load_crosswalk
from fsa_files import check_file_type, excel_date, read_sheets, table
from source_data import DATA_DIR, ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

API = "https://user-api.fsapartners.ed.gov"
SEARCH_URL = API + "/reports/search/weekly-closed-school"
DOWNLOAD_URL = API + "/reports/download"
PAGE_URL = "https://fsapartners.ed.gov/additional-resources/reports/weekly-closed-school-search-file"
FOLDER = DATA_DIR / "fsa" / "closed_schools"
HEADERS = {"Content-Type": "application/json", "Origin": "https://fsapartners.ed.gov",
           "User-Agent": "CollegeCopilot data loader"}

COLUMNS = [
    ("school_id", "INTEGER", "IPEDS UNITID when the closed location's 8-digit OPEID matches one exactly (joins to schools.id); NULL for most rows"),
    ("opeid", "TEXT", "8-digit OPEID of the closed location (last 2 digits: 00 = main campus, others = additional locations)"),
    ("is_main_campus", "BOOLEAN", "True when the OPEID ends in 00 (the institution's main location closed); false for a branch or additional location"),
    ("closed_date", "DATE", "Date FSA records for the closure"),
    ("school_name", "TEXT", "School name on the FSA list"),
    ("location_name", "TEXT", "Location name on the FSA list"),
    ("address", "TEXT", "Street address of the closed location"),
    ("city", "TEXT", "City"),
    ("state", "TEXT", "Two-letter state (blank for foreign schools)"),
    ("zip", "TEXT", "ZIP code"),
    ("country", "TEXT", "Country for foreign schools; NULL for U.S. schools"),
    ("still_listed_in_schools", "BOOLEAN", "True when school_id is in the latest year of the schools table: FSA lists the location as closed but the school directory (College Scorecard) still lists it, so search, lists and scores should flag or hide it. NULL when the schools table was not loaded"),
]

# Load guards (federal_guard): the cumulative list only grows (23,128 rows on 2026-12-20).
MIN_ROWS = 20000


def latest_file(session=requests) -> tuple[dict, bytes]:
    """The newest weekly report's metadata and its zip bytes."""
    response = session.post(SEARCH_URL, data="null", headers=HEADERS, timeout=60)
    response.raise_for_status()
    report = response.json()[0]
    download = session.post(DOWNLOAD_URL, json={"docType": report["docType"], "docStorageId": report["docStorageId"]},
                            headers=HEADERS, timeout=300)
    download.raise_for_status()
    return report, download.content


def save_xlsx(zip_bytes: bytes, folder: Path, proc_date: str) -> Path:
    """Write the one .xlsx inside the zip (never extracting other members) and return its path."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".xlsx") and "/" not in n and "\\" not in n]
        if len(names) != 1:
            raise ValueError(f"expected one .xlsx in the closed-school zip, found {archive.namelist()}")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"closed_schools_{proc_date}.xlsx"
        path.write_bytes(archive.read(names[0]))
    return check_file_type(path)


def parse(rows: list[list]) -> tuple[str | None, list[dict]]:
    """(report date, records) from the sheet: summary lines on top, then CLOSED DATE / OPEID / ... rows."""
    report_date = next((str(r[1]) for r in rows if r and str(r[0] or "").strip().upper() == "REPORT DATE"), None)
    records = []
    for row in table(rows, "OPEID"):
        values = {k.upper(): v for k, v in row.items()}
        opeid = clean_opeid(values.get("OPEID"))
        closed = excel_date(values.get("CLOSED DATE"))
        if not opeid or not closed:
            continue

        def text(key):
            value = " ".join(str(values.get(key) or "").split())
            return value or None

        records.append({"opeid": opeid, "closed_date": closed, "school_name": text("SCHOOL NAME"),
                        "location_name": text("LOCATION"), "address": text("ADDRESS"), "city": text("CITY"),
                        "state": text("STATE"), "zip": text("ZIP CODE"), "country": text("COUNTRY (FOREIGN)")})
    return report_date, records


def build_rows(records: list[dict], crosswalk, listed_ids: set[int] | None = None) -> list[tuple]:
    """listed_ids: school ids in the latest year of schools (None when that table is missing)."""
    rows = []
    for r in records:
        exact = crosswalk.exact(r["opeid"])
        school_id = exact[0] if len(exact) == 1 else None
        listed = None if listed_ids is None else school_id in listed_ids
        rows.append((school_id, r["opeid"], r["opeid"].endswith("00"), r["closed_date"],
                     r["school_name"], r["location_name"], r["address"], r["city"], r["state"], r["zip"], r["country"],
                     listed))
    rows.sort(key=lambda row: (row[3], row[1]), reverse=True)
    return rows


def latest_school_ids(conn) -> set[int] | None:
    """Ids of the schools in the latest year of the schools table, or None when it does not exist."""
    with conn.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.schools')")
        if cursor.fetchone()[0] is None:
            return None
        cursor.execute("SELECT id FROM schools WHERE year = (SELECT max(year) FROM schools)")
        return {row[0] for row in cursor.fetchall()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Load FSA's cumulative closed school list.")
    parser.add_argument("--file", type=Path, help="Use an already downloaded weekly closed school .xlsx")
    parser.add_argument("--allow-shrink", action="store_true",
                        help="Accept a load more than 20%% smaller than the current table (check the source first)")
    args = parser.parse_args(argv)

    if args.file:
        path = check_file_type(args.file)
    else:
        report, content = latest_file()
        path = save_xlsx(content, FOLDER, report["procDate"])
    report_date, records = parse(next(iter(read_sheets(path).values())))
    crosswalk = load_crosswalk()
    with get_db_connection() as conn:
        listed_ids = latest_school_ids(conn)
        if listed_ids is None:
            print("  WARNING: no schools table; still_listed_in_schools left NULL")
        rows = build_rows(records, crosswalk, listed_ids)
        guarded(conn, "closed_schools", COLUMNS, rows, args.allow_shrink, min_rows=MIN_ROWS,
                required=("opeid", "is_main_campus", "closed_date"))
        replace_table(
            conn, "closed_schools", COLUMNS, rows,
            "Federal Student Aid cumulative list of closed school locations (OPEID level) with closure dates, "
            f"report of {report_date}. A main-campus closure has is_main_campus = true; branch closures do not "
            "mean the institution closed. school_id is set only for an exact OPEID match to an IPEDS campus. "
            "still_listed_in_schools = true marks closed locations still listed in the schools table.",
            {"name": "Closed School Search File, Federal Student Aid (FSA Partner Connect)", "url": PAGE_URL,
             "year": f"cumulative, report date {report_date}"},
        )


if __name__ == "__main__":
    main()
