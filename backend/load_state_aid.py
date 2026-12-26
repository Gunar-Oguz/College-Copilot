"""
Load state grant and scholarship programs from data/state_aid_programs.csv into state_aid_programs.

The CSV was researched in Dec 2026 from official state agency websites only. Every dollar amount
and date in award_amount and application_deadline is quoted word for word in award_quote or
deadline_quote; scripts/verify_state_aid.py re-reads the official pages and checks each quote.
Programs whose official page could not be read automatically keep 'Not reported' instead of a number.

Usage (from backend/):
    python load_state_aid.py
"""

import csv
import re

from dotenv import load_dotenv

from database import get_db_connection
from source_data import DATA_DIR, ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

CSV_PATH = DATA_DIR / "state_aid_programs.csv"
BASIS = {"need", "merit", "need and merit", "neither (residency-based)"}

COLUMNS = [
    ("state", "TEXT NOT NULL", "Two-letter state code"),
    ("program_name", "TEXT NOT NULL", "Official program name"),
    ("administering_agency", "TEXT", "State agency that runs the program"),
    ("aid_basis", "TEXT", "need, merit, need and merit, or neither (residency-based)"),
    ("eligibility", "TEXT", "Who can get it, in plain words"),
    ("award_amount", "TEXT", "Award amount or range as published (every number is in award_quote); 'Not reported' when the official page could not be read"),
    ("award_year", "TEXT", "Academic year the amount is for, as the source states it"),
    ("award_quote", "TEXT", "Words copied exactly from the official page that contain the amounts (several quotes separated by ' || ')"),
    ("application_deadline", "TEXT", "How and when to apply, in plain words (every date is in deadline_quote)"),
    ("deadline_quote", "TEXT", "Words copied exactly from the official page with the deadline"),
    ("schools", "TEXT", "Which colleges the award can be used at (in-state public, private, ...)"),
    ("source_url", "TEXT", "Official state agency page with the award quote"),
    ("deadline_source_url", "TEXT", "Official page with the deadline quote when it is a different page"),
    ("checked_on", "DATE", "Date the official pages were read"),
    ("verification", "TEXT", "Result of scripts/verify_state_aid.py, or why amounts are not reported"),
]

NUMBER = re.compile(r"\$\s?[\d,]+(?:\.\d+)?|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b(?:January|February|March|April|May|June|"
                    r"July|August|September|October|November|December)\s+\d{1,2}\b|\b\d+%")


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split()).lower()


def unquoted_numbers(row: dict) -> list[str]:
    """Dollar amounts, dates and percentages in award_amount/application_deadline that no quote contains."""
    quotes = norm(row["award_quote"] + " " + row["deadline_quote"])
    return [m.group(0) for field in ("award_amount", "application_deadline")
            for m in NUMBER.finditer(row[field]) if norm(m.group(0)) not in quotes]


def read_rows(path=CSV_PATH) -> list[tuple]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["aid_basis"] not in BASIS:
                raise ValueError(f"{row['program_name']}: unknown aid_basis {row['aid_basis']!r}")
            if missing := unquoted_numbers(row):
                raise ValueError(f"{row['program_name']}: numbers not found in a quote: {missing}")
            if not row["source_url"].startswith("https://"):
                raise ValueError(f"{row['program_name']}: source_url must be an https official page")
            rows.append(tuple(row[name] or None for name, _, _ in COLUMNS))
    return rows


def main():
    rows = read_rows()
    with get_db_connection() as conn:
        replace_table(
            conn, "state_aid_programs", COLUMNS, rows,
            f"{len(rows)} state grant and scholarship programs (largest states and major merit/need programs), "
            "from official state agency websites, checked Dec 2026. One row per program.",
            {"name": "Official state higher education / student aid agency websites",
             "url": "https://github.com/Gunar-Oguz/College-Copilot/blob/main/docs/data/DEADLINES_AND_STATE_AID.md",
             "year": "2026-27 where published (see award_year)"},
        )
        with conn.cursor() as cursor:
            cursor.execute("CREATE INDEX ON state_aid_programs (state)")
        conn.commit()
    print(f"Loaded {len(rows)} state aid programs for {len({r[0] for r in rows})} states")


if __name__ == "__main__":
    main()
