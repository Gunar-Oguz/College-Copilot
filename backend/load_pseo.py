"""
Load Census Post-Secondary Employment Outcomes (PSEO) earnings into pseo_earnings: earnings of
graduates 1, 5 and 10 years after graduation, by institution, degree level and field of study.

PSEO links college graduate records from partner institutions and state systems (about 1,100
institutions in the 2026 release) to Census LEHD job records, so it covers graduates who work in
any state, unlike most state wage records. Earnings are annual, in 2023 dollars, for graduates with
substantial employment; Census suppresses small cells (left NULL here).

Rows kept: institution x degree level x field, at three field levels (all fields, 2-digit CIP and
4-digit CIP; master's and research doctorates are only published at 2 digits). PSEO publishes each
row per graduation cohort (3-year cohorts for bachelor's, 5-year for others); for each horizon the
most recent cohort with published earnings is kept, and its years are stored next to the values.

PSEO identifies institutions by 8-digit OPEID; school_id (IPEDS UNITID) comes from the IPEDS HD
directory (federal_ids.Crosswalk.campus). Rows whose institution has no IPEDS match keep a NULL
school_id and the PSEO institution name.

Usage (from backend/):
    python load_pseo.py
"""

import argparse
import csv
import gzip
import io

from dotenv import load_dotenv

from database import get_db_connection
from federal_guard import guarded
from federal_ids import clean_opeid, load_crosswalk
from source_data import DATA_DIR, ROOT_DIR, download, num, replace_table

load_dotenv(ROOT_DIR / ".env")

RELEASE = "R2026Q2"
BASE_URL = f"https://lehd.ces.census.gov/data/pseo/{RELEASE}/all/"
EARNINGS_URL = BASE_URL + "pseoe_all.csv.gz"
INSTITUTIONS_URL = BASE_URL + "pseo_all_institutions.csv"
CIP_LABELS_URL = "https://lehd.ces.census.gov/data/schema/V4.14.1/label_cipcode.csv"
FOLDER = DATA_DIR / "pseo" / RELEASE
SOURCE = {"name": "Post-Secondary Employment Outcomes (PSEO), U.S. Census Bureau",
          "url": "https://lehd.ces.census.gov/data/pseo_experimental.html",
          "year": f"{RELEASE} release: graduates of 2001-2021, earnings in 2023 dollars"}

# agg_level_pseo values for institution-level rows by cohort (all fields / 2-digit CIP / 4-digit CIP).
INSTITUTION_LEVELS = {"44": "all", "46": "2", "48": "4"}
DEGREE_LEVELS = {
    "01": "Certificate < 1 year", "02": "Certificate 1-2 years", "03": "Associate's",
    "04": "Certificate 2-4 years", "05": "Bachelor's", "06": "Post-baccalaureate certificate",
    "07": "Master's", "08": "Post-master's certificate", "17": "Doctoral - research/scholarship",
    "18": "Doctoral - professional practice",
}
HORIZONS = ("y1", "y5", "y10")

COLUMNS = [
    ("school_id", "INTEGER", "IPEDS UNITID, joins to schools.id (NULL when the PSEO institution has no IPEDS match)"),
    ("opeid", "TEXT", "8-digit OPEID used by PSEO for the institution"),
    ("institution_name", "TEXT", "Institution name in PSEO"),
    ("degree_level", "TEXT", "Degree level: Certificate < 1 year, Certificate 1-2 years, Associate's, Certificate 2-4 years, Bachelor's, Post-baccalaureate certificate, Master's, Post-master's certificate, Doctoral - research/scholarship, Doctoral - professional practice"),
    ("field_level", "TEXT", "'all' = all fields of study combined, '2' = 2-digit CIP family, '4' = 4-digit CIP (same format as programs.cip_code, e.g. '52.02')"),
    ("cip_code", "TEXT", "CIP code: '00' for all fields, 'NN' for a 2-digit family, 'NN.NN' for 4 digits (joins to programs.cip_code)"),
    ("field_name", "TEXT", "Field of study name (CIP 2020 title)"),
] + [
    column
    for horizon, years in (("y1", "1 year"), ("y5", "5 years"), ("y10", "10 years"))
    for column in (
        (f"{horizon}_cohort", "TEXT", f"Graduation years of the cohort behind the {years} figures, e.g. '2016-2018' (most recent cohort with published data)"),
        (f"{horizon}_earnings_p25", "INTEGER", f"25th percentile annual earnings {years} after graduation, 2023 dollars"),
        (f"{horizon}_earnings_median", "INTEGER", f"Median annual earnings {years} after graduation, 2023 dollars"),
        (f"{horizon}_earnings_p75", "INTEGER", f"75th percentile annual earnings {years} after graduation, 2023 dollars"),
        (f"{horizon}_graduates_employed", "INTEGER", f"Graduates with earnings counted {years} after graduation (the sample size)"),
    )
]


def cohort_label(first_year: str, years: str) -> str | None:
    """'2016', '3' -> '2016-2018'."""
    if not first_year.isdigit() or first_year == "0000":
        return None
    length = int(num(years) or 1)
    return first_year if length <= 1 else f"{first_year}-{int(first_year) + length - 1}"


def latest_by_horizon(records: list[dict]) -> dict[str, dict]:
    """For each horizon, the most recent cohort row whose median earnings are published."""
    chosen = {}
    for horizon in HORIZONS:
        published = [r for r in records if num(r.get(f"{horizon}_p50_earnings")) is not None]
        if published:
            chosen[horizon] = max(published, key=lambda r: r["grad_cohort"])
    return chosen


def build_rows(earnings_rows, institution_names: dict[str, str], field_names: dict[str, str], crosswalk) -> list[tuple]:
    groups: dict[tuple, list[dict]] = {}
    for row in earnings_rows:
        level = INSTITUTION_LEVELS.get(row["agg_level_pseo"])
        if not level or row.get("geo_level", "N") != "N" or row["degree_level"] not in DEGREE_LEVELS:
            continue
        groups.setdefault((row["institution"], row["degree_level"], level, row["cipcode"]), []).append(row)

    rows = []
    for (institution, degree, level, cip), records in groups.items():
        chosen = latest_by_horizon(records)
        if not chosen:
            continue  # everything suppressed
        opeid = clean_opeid(institution)
        values = []
        for horizon in HORIZONS:
            record = chosen.get(horizon)
            if record is None:
                values += [None] * 5
                continue
            values += [cohort_label(record["grad_cohort"], record["grad_cohort_years"])]
            values += [num(record[f"{horizon}_{p}_earnings"]) for p in ("p25", "p50", "p75")]
            values += [num(record[f"{horizon}_grads_earn"])]
        rows.append((crosswalk.campus(opeid, degree, cip), opeid, institution_names.get(institution),
                     DEGREE_LEVELS[degree], level, cip, field_names.get(cip), *values))
    rows.sort(key=lambda r: (r[1] or "", r[3], r[4], r[5]))
    return rows


def read_text_csv(path) -> list[dict]:
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


# Load guards (federal_guard): R2026Q2 gave 60,266 rows, 95% of them matched to IPEDS.
MIN_ROWS = 40000
MIN_MATCHED_SHARE = 0.8


def main(argv=None):
    parser = argparse.ArgumentParser(description="Load Census PSEO earnings into pseo_earnings.")
    parser.add_argument("--allow-shrink", action="store_true",
                        help="Accept a load more than 20%% smaller than the current table (check the source first)")
    args = parser.parse_args(argv)
    earnings = read_text_csv(download(EARNINGS_URL, FOLDER / "pseoe_all.csv.gz"))
    institutions = {r["institution"]: r["label"] for r in read_text_csv(download(INSTITUTIONS_URL, FOLDER / "pseo_all_institutions.csv"))}
    fields = {r["cipcode"]: r["label"] for r in read_text_csv(download(CIP_LABELS_URL, DATA_DIR / "pseo" / "label_cipcode.csv"))}
    rows = build_rows(earnings, institutions, fields, load_crosswalk())
    opeids = {r[1] for r in rows}
    matched = {r[1] for r in rows if r[0] is not None}
    print(f"  PSEO institutions with published earnings: {len(opeids):,}, matched to IPEDS: {len(matched):,}")
    with get_db_connection() as conn:
        guarded(conn, "pseo_earnings", COLUMNS, rows, args.allow_shrink, min_rows=MIN_ROWS,
                # opeid may be NULL: PSEO codes a few units with letters (e.g. Penn State World Campus 0033290W)
                required=("degree_level", "field_level", "cip_code"),
                min_share={"school_id": MIN_MATCHED_SHARE})
        replace_table(
            conn, "pseo_earnings", COLUMNS, rows,
            "Census Post-Secondary Employment Outcomes (PSEO, release " + RELEASE + "): annual earnings of "
            "graduates 1, 5 and 10 years after graduation by institution, degree level and field (all fields, "
            "2-digit or 4-digit CIP), in 2023 dollars. Only about 1,100 participating institutions (mostly "
            "public, in partner states); a school missing here means it does not participate, not zero earnings. "
            "Each horizon uses the most recent graduation cohort with published data (see *_cohort). "
            "Filter field_level = 'all' for a school's overall figure by degree level.",
            SOURCE,
        )
        with conn.cursor() as cursor:
            cursor.execute("ANALYZE pseo_earnings")  # fresh statistics for joins with programs
        conn.commit()


if __name__ == "__main__":
    main()
