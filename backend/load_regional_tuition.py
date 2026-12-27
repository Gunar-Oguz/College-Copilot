"""
Load regional tuition exchange programs from data/regional_tuition.csv into regional_tuition.

One row per (program, college). Programs and where each list comes from (official program pages only, read
2026-12-27; see docs/counseling/LIST_METHOD.md section 5.5):
  - WUE, Western Undergraduate Exchange (WICHE): participating colleges charge students from the other WICHE states
    no more than 150% of in-state tuition. https://www.wiche.edu/tuition-savings/wue/wue-list-of-schools/
  - MSEP, Midwest Student Exchange Program (MHEC): participating publics charge residents of the other MSEP states
    no more than 150% of in-state tuition.
    https://mhec.org/what-we-do/programs/reduced-tuition-for-students-msep/
  - MN_RECIPROCITY, Minnesota tuition reciprocity with North Dakota and Wisconsin (South Dakota ended after
    2023-24): residents pay a reciprocity rate close to in-state tuition at the partner state's public colleges.
    https://ohe.mn.gov/paying-college/other-ways-pay/tuition-reciprocity (every public college in the host state).
Not loaded, because they depend on the major and on approval by the home state: the Academic Common Market (SREB)
and the New England Regional Student Program (NEBHE RSP). The school list says so instead of pricing them.

school_id is the IPEDS unit id, matched by name and state when the CSV was built; rows whose college is not in
IPEDS (new or merged campuses) keep an empty school_id and are skipped.

Usage (from backend/):
    python load_regional_tuition.py
"""

import csv

from dotenv import load_dotenv

from database import get_db_connection
from source_data import DATA_DIR, ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

CSV_PATH = DATA_DIR / "regional_tuition.csv"
PROGRAMS = {"WUE", "MSEP", "MN_RECIPROCITY"}
STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
             "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY GU MP PR VI".split())

COLUMNS = [
    ("school_id", "INTEGER NOT NULL", "IPEDS unit id of the host college"),
    ("program", "TEXT NOT NULL", "WUE, MSEP or MN_RECIPROCITY"),
    ("host_state", "TEXT NOT NULL", "State of the college"),
    ("institution_name", "TEXT NOT NULL", "College name as the program lists it"),
    ("two_year", "BOOLEAN", "Two-year college"),
    ("home_states", "TEXT NOT NULL", "Space-separated states whose residents can get the rate (not the host state)"),
    ("max_tuition_share_of_in_state", "NUMERIC", "Tuition cap as a share of the college's in-state tuition (1.5 = 150%)"),
    ("rule", "TEXT", "The program rule in plain words"),
    ("source_url", "TEXT NOT NULL", "Official program page"),
    ("checked_on", "DATE", "Date the official page was read"),
]


def read_rows(path=CSV_PATH) -> list[tuple]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["program"] not in PROGRAMS:
                raise ValueError(f"{row['institution_name']}: unknown program {row['program']!r}")
            if not row["source_url"].startswith("https://"):
                raise ValueError(f"{row['institution_name']}: source_url must be an https official page")
            homes = row["home_states"].split()
            if row["host_state"] not in STATES or not homes or set(homes) - STATES:
                raise ValueError(f"{row['institution_name']}: bad state codes")
            share = float(row["max_tuition_share_of_in_state"])
            if not 1.0 <= share <= 2.0:
                raise ValueError(f"{row['institution_name']}: tuition share {share} out of range")
            if not row["school_id"]:
                continue   # not in IPEDS (new or merged campus): kept in the CSV for the record only
            rows.append((int(row["school_id"]), row["program"], row["host_state"], row["institution_name"],
                         row["two_year"] == "yes", " ".join(h for h in homes if h != row["host_state"]), share,
                         row["rule"], row["source_url"], row["checked_on"] or None))
    return rows


def main():
    rows = read_rows()
    with get_db_connection() as conn:
        replace_table(
            conn, "regional_tuition", COLUMNS, rows,
            f"{len(rows)} colleges in regional tuition exchange programs (WUE, MSEP, Minnesota reciprocity), from "
            "the official program pages, read Dec 2026. One row per program and college.",
            {"name": "WICHE (WUE), MHEC (MSEP), Minnesota Office of Higher Education (reciprocity)",
             "url": "https://www.wiche.edu/tuition-savings/wue/wue-list-of-schools/",
             "year": "2026-27"},
        )
        conn.commit()
    print(f"Loaded {len(rows)} regional tuition rows")


if __name__ == "__main__":
    main()
