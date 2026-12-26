"""
Load Fall 2027 application deadlines from data/school_deadlines.csv into school_deadlines.

Two kinds of rows (see the verification column and docs/data/DEADLINES_AND_STATE_AID.md):
- rows collected in Dec 2026 by scripts/collect_deadlines.py from each college's own admissions
  pages (.edu), kept only when an HTML parser and the Claude API independently agree on the type and
  date and the quoted sentence is really on the page;
- earlier rows researched for the Fall 2027 cycle (Common App 2026-27 grid and admissions pages),
  kept unless a newer official page contradicts them (changes: data/school_deadlines_changes.csv).

Every row cites its source_url. Update the CSV each admissions cycle and rerun.

Usage (from backend/):
    python load_deadlines.py
"""

import csv
from datetime import date

from dotenv import load_dotenv

from database import get_db_connection
from source_data import DATA_DIR, ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

CSV_PATH = DATA_DIR / "school_deadlines.csv"
TYPES = {"early_decision", "early_decision_2", "early_action", "restrictive_early_action", "regular",
         "rolling", "priority"}

COLUMNS = [
    ("unitid", "INTEGER NOT NULL", "IPEDS UNITID, joins to schools.id"),
    ("deadline_type", "TEXT NOT NULL", "early_decision, early_decision_2, early_action, restrictive_early_action, "
                                       "regular, rolling or priority"),
    ("deadline_date", "DATE", "Application deadline for the cycle; NULL for rolling admission with no date"),
    ("notes", "TEXT", "Details, e.g. 'Early Action II', the sentence quoted from the page, or 'UC application'"),
    ("source_url", "TEXT", "Official admissions page (or, for older rows, the Common App grid) where the date was confirmed"),
    ("cycle", "TEXT", "Entry term the deadline is for, e.g. 'Fall 2027'"),
    ("application_fee", "INTEGER", "First-year application fee in US dollars when the same page states it; NULL = not reported"),
    ("fee_waiver_note", "TEXT", "Fee waiver sentence quoted from the page when it states one; NULL = not reported"),
    ("checked_on", "DATE", "Date the official page was read; NULL for older rows"),
    ("verification", "TEXT", "How the row was confirmed: 'official page; HTML parser and Claude agree' or earlier research"),
]


def _int(value: str) -> int | None:
    return int(value) if value and value.strip() else None


def read_rows(path=CSV_PATH) -> list[tuple]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["deadline_type"] not in TYPES:
                raise ValueError(f"Unknown deadline_type {row['deadline_type']!r} for {row['school_name']}")
            day = date.fromisoformat(row["deadline_date"]) if row["deadline_date"] else None
            if day is None and row["deadline_type"] != "rolling":
                raise ValueError(f"{row['school_name']}: {row['deadline_type']} deadline without a date")
            checked = row.get("checked_on") or ""
            rows.append((int(row["unitid"]), row["deadline_type"], day, row["notes"] or None,
                         row["source_url"] or None, row["cycle"] or None, _int(row.get("application_fee") or ""),
                         row.get("fee_waiver_note") or None, date.fromisoformat(checked) if checked else None,
                         row.get("verification") or None))
    return rows


def main():
    rows = read_rows()
    schools = len({r[0] for r in rows})
    with get_db_connection() as conn:
        replace_table(
            conn, "school_deadlines", COLUMNS, rows,
            f"Application deadlines for {schools} colleges, Fall 2027 cycle, from the colleges' own admissions "
            "pages (checked Dec 2026) plus earlier researched rows. Several rows per school, one per deadline type.",
            {"name": "Colleges' official admissions pages (.edu), checked Dec 2026; earlier rows from the "
                     "Common App 2026-27 grid and admissions pages",
             "url": "https://github.com/Gunar-Oguz/College-Copilot/blob/main/docs/data/DEADLINES_AND_STATE_AID.md",
             "year": "Fall 2027 entry"},
        )
        with conn.cursor() as cursor:
            cursor.execute("CREATE INDEX ON school_deadlines (unitid)")
        conn.commit()
    print(f"Loaded {len(rows)} deadlines for {schools} schools")


if __name__ == "__main__":
    main()
