"""
Load the Common Data Set (CDS) tables cds_admissions and cds_aid from data/cds_admissions.csv and
data/cds_aid.csv.

The CSVs are produced by scripts/cds/ (see docs/data/COMMON_DATA_SET.md): each value comes from the
college's own most recent official CDS file on its .edu site, read by two independent methods (a
deterministic parser and an AI reader); a value is kept only when both agree, and each school's
admissions counts were checked against federal IPEDS data for a matching year. Values that could not
be confirmed are empty (NULL), never guessed. Every row keeps its CDS year and source URL.

The CDS is published once a year (most colleges post the new year's file between November and
March). Re-check the source links with: python scripts/cds/check_cds_urls.py

Usage (from backend/):
    python load_cds.py
"""

import csv
from datetime import date
from urllib.parse import urlparse

from dotenv import load_dotenv

from database import get_db_connection
from source_data import DATA_DIR, ROOT_DIR, replace_table

load_dotenv(ROOT_DIR / ".env")

# A refresh that yields far fewer rows than the 167 (admissions) loaded in December 2026 means the build went wrong:
# refuse to replace the tables rather than silently shrink them.
MIN_ROWS = 100

ADMISSIONS_CSV = DATA_DIR / "cds_admissions.csv"
AID_CSV = DATA_DIR / "cds_aid.csv"

LEVEL_NOTE = "C7 importance in first-year admission: 'very_important', 'important', 'considered' or 'not_considered'; NULL = not reported or not confirmed"
FACTORS = [
    ("rigor", "rigor of secondary school record"),
    ("class_rank", "class rank"),
    ("gpa", "academic GPA"),
    ("test_scores", "standardized test scores"),
    ("essay", "application essay"),
    ("recommendations", "recommendation(s)"),
    ("interview", "interview"),
    ("extracurricular", "extracurricular activities"),
    ("talent", "talent/ability"),
    ("character", "character/personal qualities"),
    ("first_generation", "first-generation status"),
    ("alumni_relation", "alumni/ae relation (legacy)"),
    ("geographical_residence", "geographical residence"),
    ("state_residency", "state residency"),
    ("religious_affiliation", "religious affiliation/commitment"),
    ("volunteer_work", "volunteer work"),
    ("work_experience", "work experience"),
    ("applicant_interest", "level of applicant's interest (demonstrated interest)"),
]

COMMON_HEAD = [
    ("school_id", "INTEGER PRIMARY KEY", "IPEDS UNITID, joins to schools.id"),
    (
        "cds_year",
        "TEXT NOT NULL",
        "Common Data Set year, e.g. '2025-26' (admissions numbers are for the fall that starts it, e.g. Fall 2025)",
    ),
]
COMMON_TAIL = [
    (
        "source_url",
        "TEXT NOT NULL",
        "The college's own CDS file (.edu) holding the values: section C1 for cds_admissions, section H for cds_aid",
    ),
    ("source_page", "TEXT", "The college's web page that links to the CDS file"),
    ("retrieved_on", "DATE", "Date the CDS file was downloaded and read"),
]

ADMISSIONS_COLUMNS = (
    COMMON_HEAD
    + [
        ("applicants_total", "INTEGER", "C1: first-time, first-year degree-seeking applicants (all genders)"),
        ("applicants_men", "INTEGER", "C1: applicants who are men"),
        ("applicants_women", "INTEGER", "C1: applicants who are women"),
        ("admits_total", "INTEGER", "C1: first-time, first-year applicants admitted"),
        ("admits_men", "INTEGER", "C1: admitted men"),
        ("admits_women", "INTEGER", "C1: admitted women"),
        (
            "enrolled_total",
            "INTEGER",
            "C1: admitted first-time, first-year students who enrolled (full- and part-time)",
        ),
        (
            "admit_rate",
            "NUMERIC",
            "admits_total / applicants_total as a decimal (0-1), like ipeds_admissions.admit_rate",
        ),
        ("waitlist_offered", "INTEGER", "C2: qualified applicants offered a place on the waiting list"),
        ("waitlist_accepted", "INTEGER", "C2: applicants who accepted a place on the waiting list"),
        ("waitlist_admitted", "INTEGER", "C2: wait-listed students admitted"),
        ("ed_applicants", "INTEGER", "C21: early decision applications received (NULL if no ED plan or not reported)"),
        ("ed_admits", "INTEGER", "C21: applicants admitted under early decision"),
        ("ea_applicants", "INTEGER", "C22: early action applications received (optional item in the CDS)"),
        ("ea_admits", "INTEGER", "C22: applicants admitted under early action"),
        (
            "rank_top_tenth_pct",
            "NUMERIC",
            "C10: percent of first-years (who reported class rank) in the top tenth of their high school class, 0-100",
        ),
        ("rank_top_quarter_pct", "NUMERIC", "C10: percent in the top quarter, 0-100"),
        ("rank_top_half_pct", "NUMERIC", "C10: percent in the top half, 0-100"),
        ("rank_bottom_half_pct", "NUMERIC", "C10: percent in the bottom half, 0-100"),
        ("rank_bottom_quarter_pct", "NUMERIC", "C10: percent in the bottom quarter, 0-100"),
        ("rank_submitted_pct", "NUMERIC", "C10: percent of first-years who submitted a class rank, 0-100"),
        (
            "gpa_average",
            "NUMERIC",
            "C12: average high school GPA of enrolled first-years who submitted a GPA (4.0 scale, may be weighted)",
        ),
        ("gpa_submitted_pct", "NUMERIC", "C12: percent of first-years who submitted a high school GPA, 0-100"),
        (
            "gpa_pct_4_0",
            "NUMERIC",
            "C11: percent of first-years with a GPA of exactly 4.0 (forms from 2025-26 on; earlier forms fold it into 3.75 and higher)",
        ),
        ("gpa_pct_375_399", "NUMERIC", "C11: percent with GPA 3.75-3.99 (forms from 2025-26 on)"),
        (
            "gpa_pct_375_plus",
            "NUMERIC",
            "C11: percent with GPA 3.75 and higher. Older forms report it directly; for newer forms it is gpa_pct_4_0 + gpa_pct_375_399",
        ),
        ("gpa_pct_350_374", "NUMERIC", "C11: percent with GPA 3.50-3.74"),
        ("gpa_pct_325_349", "NUMERIC", "C11: percent with GPA 3.25-3.49"),
        ("gpa_pct_300_324", "NUMERIC", "C11: percent with GPA 3.00-3.24"),
        ("gpa_pct_250_299", "NUMERIC", "C11: percent with GPA 2.50-2.99"),
        ("gpa_pct_200_249", "NUMERIC", "C11: percent with GPA 2.00-2.49"),
        ("gpa_pct_100_199", "NUMERIC", "C11: percent with GPA 1.00-1.99"),
        ("gpa_pct_below_100", "NUMERIC", "C11: percent with GPA below 1.0"),
        *[("factor_" + key, "TEXT", f"C7 {label}: " + LEVEL_NOTE.split(": ", 1)[1]) for key, label in FACTORS],
        ("transfer_applicants", "INTEGER", "D2: transfer applicants (degree-seeking)"),
        ("transfer_admits", "INTEGER", "D2: transfer applicants admitted"),
        ("transfer_enrolled", "INTEGER", "D2: admitted transfer students who enrolled"),
        (
            "federal_check",
            "TEXT",
            "How the school's CDS admissions counts were checked against IPEDS: a matching year, or 'wider tolerance' "
            "(newest file only: admit rate within 8 points of fall 2024, applicants within 35% of fall 2023, plus a hand check of C1)",
        ),
        (
            "transfer_source_url",
            "TEXT",
            "The CDS file holding section D2 (transfers); differs from source_url when the college posts sections separately",
        ),
    ]
    + COMMON_TAIL
)

AID_COLUMNS = (
    COMMON_HEAD
    + [
        (
            "degree_seeking_ftfy",
            "INTEGER",
            "H2 row A: degree-seeking first-time, full-time first-year students (the cohort the aid figures describe)",
        ),
        ("degree_seeking_ft", "INTEGER", "H2 row A: degree-seeking full-time undergraduates (including first-years)"),
        ("with_need_ftfy", "INTEGER", "H2 row C: first-time, full-time first-years determined to have financial need"),
        ("with_need_ft", "INTEGER", "H2 row C: full-time undergraduates determined to have financial need"),
        ("need_aid_awarded_ftfy", "INTEGER", "H2 row D: first-years with need who were awarded any financial aid"),
        ("need_aid_awarded_ft", "INTEGER", "H2 row D: full-time undergraduates with need awarded any financial aid"),
        ("need_grant_awarded_ftfy", "INTEGER", "H2 row E: first-years awarded any need-based scholarship or grant"),
        (
            "need_grant_awarded_ft",
            "INTEGER",
            "H2 row E: full-time undergraduates awarded any need-based scholarship or grant",
        ),
        ("need_fully_met_ftfy", "INTEGER", "H2 row H: first-years whose need was fully met"),
        ("need_fully_met_ft", "INTEGER", "H2 row H: full-time undergraduates whose need was fully met"),
        (
            "pct_need_met_ftfy",
            "NUMERIC",
            "H2 row I: average percent of financial need met for first-years awarded need-based aid, 0-100",
        ),
        ("pct_need_met_ft", "NUMERIC", "H2 row I: average percent of need met, full-time undergraduates, 0-100"),
        (
            "avg_aid_package_ftfy",
            "INTEGER",
            "H2 row J: average financial aid package (USD) of first-years with need who were awarded aid",
        ),
        ("avg_aid_package_ft", "INTEGER", "H2 row J: average financial aid package (USD), full-time undergraduates"),
        (
            "avg_need_grant_ftfy",
            "INTEGER",
            "H2 row K: average need-based scholarship/grant (USD) of first-years who received one",
        ),
        (
            "avg_need_grant_ft",
            "INTEGER",
            "H2 row K: average need-based scholarship/grant (USD), full-time undergraduates",
        ),
        (
            "merit_recipients_ftfy",
            "INTEGER",
            "H2A row N: first-years WITHOUT financial need who received institutional non-need (merit) scholarships or grants (excludes athletic awards)",
        ),
        ("merit_recipients_ft", "INTEGER", "H2A row N: full-time undergraduates without need who received merit aid"),
        ("avg_merit_award_ftfy", "INTEGER", "H2A row O: average merit (non-need) award (USD) of those first-years"),
        ("avg_merit_award_ft", "INTEGER", "H2A row O: average merit award (USD), full-time undergraduates"),
        (
            "pct_ftfy_need_aid",
            "NUMERIC",
            "need_aid_awarded_ftfy / degree_seeking_ftfy * 100: percent of first-time full-time first-years who had financial need and were awarded any aid (H2 row D / row A). The CDS has no 'any aid' total (it also excludes merit aid to students without need); use IPEDS for that",
        ),
        (
            "pct_ftfy_merit_aid_no_need",
            "NUMERIC",
            "merit_recipients_ftfy / degree_seeking_ftfy * 100: percent of first-years without need who got merit aid",
        ),
    ]
    + COMMON_TAIL
)

INTEGER_TYPES = {"INTEGER", "INTEGER PRIMARY KEY"}


def convert(value: str, sql_type: str):
    """CSV text to a Python value: '' is NULL; integers and decimals by column type."""
    if value is None or value == "":
        return None
    if sql_type in INTEGER_TYPES:
        return int(round(float(value)))
    if sql_type == "NUMERIC":
        return float(value)
    if sql_type == "DATE":
        return date.fromisoformat(value)
    return value


def read_rows(path, columns) -> list[tuple]:
    names = [name for name, _, _ in columns]
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = set(names) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} lacks columns: {', '.join(sorted(missing))}")
        for row in reader:
            values = tuple(
                convert(row[name], sql_type.split()[0] if sql_type.startswith("TEXT") else sql_type)
                for name, sql_type, _ in columns
            )
            check_row(dict(zip(names, values)), path.name)
            rows.append(values)
    return rows


def check_row(row: dict, where: str) -> None:
    """Range checks that must hold for every loaded row (the build already enforced them)."""
    sid = row["school_id"]
    if not row.get("source_url", "").startswith("https://") and not row.get("source_url", "").startswith("http://"):
        raise ValueError(f"{where}: school {sid} has no source URL")
    if not (urlparse(row["source_url"]).hostname or "").endswith(".edu"):
        raise ValueError(f"{where}: school {sid} source is not a .edu site")
    if row.get("transfer_source_url") and not (urlparse(row["transfer_source_url"]).hostname or "").endswith(".edu"):
        raise ValueError(f"{where}: school {sid} transfer source is not a .edu site")
    for name, value in row.items():
        if value is None or isinstance(value, (str, date)):
            continue
        if value < 0:
            raise ValueError(f"{where}: school {sid} {name} is negative")
        if (name.endswith("_pct") or name.startswith(("gpa_pct_", "pct_"))) and value > 100:
            raise ValueError(f"{where}: school {sid} {name} is over 100")
    if row.get("gpa_average") is not None and not 0 < row["gpa_average"] <= 5:
        raise ValueError(f"{where}: school {sid} gpa_average out of range")
    for small, big in (
        ("admits_total", "applicants_total"),
        ("ed_admits", "ed_applicants"),
        ("ea_admits", "ea_applicants"),
        ("transfer_admits", "transfer_applicants"),
    ):
        if row.get(small) is not None and row.get(big) is not None and row[small] > row[big]:
            raise ValueError(f"{where}: school {sid} {small} > {big}")
    for level in (v for k, v in row.items() if k.startswith("factor_")):
        if level not in (None, "very_important", "important", "considered", "not_considered"):
            raise ValueError(f"{where}: school {sid} has unknown factor level {level!r}")


def year_range(rows, columns) -> str:
    index = [name for name, _, _ in columns].index("cds_year")
    years = sorted({r[index] for r in rows})
    return years[0] if len(years) == 1 else f"{years[0]} to {years[-1]} (each school's latest)"


def main():
    admissions = read_rows(ADMISSIONS_CSV, ADMISSIONS_COLUMNS)
    aid = read_rows(AID_CSV, AID_COLUMNS)
    if len(admissions) < MIN_ROWS or len(aid) < MIN_ROWS:
        raise SystemExit(
            f"Refusing to load: only {len(admissions)} admissions / {len(aid)} aid rows (expected at least {MIN_ROWS}); "
            "check the CDS build before replacing the tables"
        )
    with get_db_connection() as conn:
        replace_table(
            conn,
            "cds_admissions",
            ADMISSIONS_COLUMNS,
            admissions,
            f"Common Data Set admissions detail (sections C and D) for {len(admissions)} of the 500 four-year colleges "
            "with the most applicants, from each college's own most recent CDS: applicants/admits by gender, waitlist, "
            "early decision/action, class rank, high school GPA, admission factors (C7) and transfers. One row per "
            "school; NULL = not reported or not confirmed by two methods. For other schools use ipeds_admissions.",
            {
                "name": "Common Data Set, published by each college (institutional research office)",
                "url": "https://commondataset.org/",
                "year": year_range(admissions, ADMISSIONS_COLUMNS),
            },
        )
        replace_table(
            conn,
            "cds_aid",
            AID_COLUMNS,
            aid,
            "Common Data Set financial aid detail (section H2/H2A) for the same colleges: percent of need met, "
            "average aid package, average need-based grant, merit (non-need) aid recipients and average award, for "
            "first-time full-time first-years (_ftfy) and all full-time undergraduates (_ft). One row per school. "
            "cds_year is the CDS edition; the H2 figures describe the aid cohort the school chose to report, "
            "usually the fall before it (e.g. Fall 2024 in a 2025-26 CDS), sometimes the same fall.",
            {
                "name": "Common Data Set, published by each college (institutional research office)",
                "url": "https://commondataset.org/",
                "year": year_range(aid, AID_COLUMNS),
            },
        )
        conn.commit()
    print(f"Loaded {len(admissions)} cds_admissions rows and {len(aid)} cds_aid rows")


if __name__ == "__main__":
    main()
