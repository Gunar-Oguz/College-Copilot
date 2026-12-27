"""
Load how many degrees and certificates each college awards in each field of study (program_awards).

Source: U.S. Department of Education College Scorecard, field of study data (latest release, October 2026),
fields counts.ipeds_awards1 / ipeds_awards2 (IPEDSCOUNT1 / IPEDSCOUNT2 in the data files). Scorecard takes these
from the IPEDS Completions survey, which every college receiving federal aid must file: "the number of recognized
postsecondary credentials conferred by field of study for two consecutive award years" (Field of Study technical
documentation, October 2026). The data dictionary defines them as "Number of awards to all students in year 1 / year
2 of the pooled debt cohort"; the latest pooled cohort is award years 2022-23 and 2023-24 (documentation, Exhibit 5).

Unlike programs.earnings_* (students with federal aid only), these counts cover ALL students. A student with two
majors in one field is counted twice. Fields are 4-digit CIP families (same codes as programs.cip_code), so
computer science (11.07) is one field; a college may award related degrees under other codes (11.01 computer and
information sciences, 14.09 computer engineering).

Why: "Which universities in Massachusetts have the most computer science graduates?" had no data to answer from
(programs has earnings and debt, not counts). Official federal data only; nothing estimated.

Usage (from backend/):
    python load_program_awards.py [--allow-shrink]
"""

import argparse
import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv

from database import get_db_connection
from federal_guard import check_rows, current_row_count
from source_data import ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

API_URL = "https://api.data.gov/ed/collegescorecard/v1/schools"
PER_PAGE = 100
REQUEST_DELAY_SEC = 1.0
MAX_RETRIES = 6
TABLE = "program_awards"
# The two award years behind ipeds_awards1 / ipeds_awards2 in the October 2026 release. A new Scorecard release
# moves them forward: update these with the release (the documentation's pooled cohort years).
AWARD_YEAR_1 = "2022-23"
AWARD_YEAR_2 = "2023-24"
RELEASE = "October 2026"
SOURCE = {
    "name": "College Scorecard field of study data (IPEDS Completions award counts), U.S. Department of Education",
    "url": "https://collegescorecard.ed.gov/data/",
    "year": f"award years {AWARD_YEAR_1} and {AWARD_YEAR_2} ({RELEASE} release)",
}
CREDENTIALS = {1: "Undergraduate certificate", 2: "Associate's", 3: "Bachelor's", 4: "Post-baccalaureate certificate",
               5: "Master's", 6: "Doctoral", 7: "First professional", 8: "Graduate certificate"}

COLUMNS = [
    ("school_id", "INTEGER", "IPEDS UNITID, joins to schools.id"),
    ("cip_code", "TEXT", "4-digit CIP family 'NN.NN', same codes as programs.cip_code (e.g. '11.07' computer science)"),
    ("program_name", "TEXT", "Field of study name (CIP title)"),
    ("credential_level", "INTEGER", "1 undergraduate certificate, 2 associate, 3 bachelor's, 4 post-bacc certificate, "
                                    "5 master's, 6 doctoral, 7 first professional, 8 graduate certificate"),
    ("credential_name", "TEXT", "Credential level in words, e.g. Bachelor's"),
    ("awards_latest", "INTEGER", f"Degrees or certificates awarded to all students in award year {AWARD_YEAR_2} "
                                 "(IPEDS Completions); use this for 'most graduates' questions"),
    ("awards_prior", "INTEGER", f"Degrees or certificates awarded to all students in award year {AWARD_YEAR_1}"),
    ("award_year", "TEXT", f"Award year of awards_latest ('{AWARD_YEAR_2}')"),
    ("prior_award_year", "TEXT", f"Award year of awards_prior ('{AWARD_YEAR_1}')"),
]
DESCRIPTION = ("Degrees and certificates awarded per college, field of study (4-digit CIP) and credential level, for "
               "ALL students, from IPEDS Completions via College Scorecard. One row per (school_id, cip_code, "
               "credential_level). Use for 'most graduates / degrees awarded in <major>' questions.")


def cip(code) -> str | None:
    text = str(code or "").strip()
    return f"{text[:2]}.{text[2:4]}" if len(text) == 4 and text.isdigit() else None


def count(value) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def award_row(school_id: int, program: dict) -> tuple | None:
    """One table row from one Scorecard program, or None when it has no code, level or count."""
    level = (program.get("credential") or {}).get("level")
    code = cip(program.get("code"))
    counts = program.get("counts") or {}
    latest, prior = count(counts.get("ipeds_awards2")), count(counts.get("ipeds_awards1"))
    if not code or level not in CREDENTIALS or (latest is None and prior is None):
        return None
    title = (program.get("title") or "").strip().rstrip(".") or None
    return (school_id, code, title, level, CREDENTIALS[level], latest, prior, AWARD_YEAR_2, AWARD_YEAR_1)


def fetch_page(api_key: str, page: int) -> dict:
    params = {"api_key": api_key, "fields": "id,latest.programs.cip_4_digit", "all_programs_nested": "true",
              "per_page": PER_PAGE, "page": page}
    for attempt in range(MAX_RETRIES):
        time.sleep(REQUEST_DELAY_SEC)
        try:
            response = requests.get(API_URL, params=params, timeout=(10, 60))
        except requests.RequestException:
            time.sleep(15 * (attempt + 1))
            continue
        if response.status_code == 429:
            time.sleep(30)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError(f"Scorecard API page {page} failed after {MAX_RETRIES} tries")


def fetch_rows(api_key: str, workers: int = 4) -> list[tuple]:
    """Every school's programs, a few pages at a time (well under the API's 1,000 requests an hour)."""
    first = fetch_page(api_key, 0)
    total = (first.get("metadata") or {}).get("total", 0)
    pages = [first]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, data in enumerate(pool.map(lambda p: fetch_page(api_key, p), range(1, -(-total // PER_PAGE))), 2):
            pages.append(data)
            print(f"  page {done}: {min(done * PER_PAGE, total):,} / {total:,} schools", flush=True)
    rows, seen = [], set()
    for data in pages:
        for school in data.get("results") or []:
            for program in school.get("latest.programs.cip_4_digit") or []:
                row = award_row(school.get("id"), program)
                if row and row[0] is not None and (key := (row[0], row[1], row[3])) not in seen:
                    seen.add(key)
                    rows.append(row)
    schools = sum(len(d.get("results") or []) for d in pages)
    if schools < total:
        raise RuntimeError(f"Scorecard API returned {schools:,} of {total:,} schools")
    print(f"  {len(rows):,} programs from {schools:,} schools", flush=True)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-shrink", action="store_true")
    args = parser.parse_args()
    api_key = os.getenv("COLLEGE_SCORECARD_API_KEY")
    if not api_key:
        raise SystemExit("COLLEGE_SCORECARD_API_KEY is not set")
    rows = fetch_rows(api_key)
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT DISTINCT id FROM schools")
            known = {r[0] for r in cursor.fetchall()}
        rows = [r for r in rows if r[0] in known]
        check_rows(TABLE, COLUMNS, rows, min_rows=100_000, required=("school_id", "cip_code", "credential_level"),
                   min_share={"awards_latest": 0.8}, existing_rows=current_row_count(conn, TABLE),
                   allow_shrink=args.allow_shrink)
        replace_table(conn, TABLE, COLUMNS, rows, DESCRIPTION, SOURCE)
        with conn.cursor() as cursor:
            cursor.execute(f"CREATE INDEX ON {TABLE} (cip_code, credential_level)")
        conn.commit()


if __name__ == "__main__":
    main()
