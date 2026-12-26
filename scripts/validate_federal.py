#!/usr/bin/env python3
# ruff: noqa: E501  (long SQL rules read better on one line)
"""
Validate the federal additions (pseo_earnings, heightened_cash_monitoring,
financial_responsibility_scores, closed_schools) in a loaded database: row counts, IPEDS match
rates, value ranges, internal consistency and a cross-check of PSEO earnings against College
Scorecard program earnings. Prints a report; exit code 1 when a hard check fails.

    python scripts/validate_federal.py            # DATABASE_URL, or the local DB_* settings
"""

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from refresh_data import connect  # noqa: E402

TABLES = ("pseo_earnings", "heightened_cash_monitoring", "financial_responsibility_scores", "closed_schools")
MIN_ROWS = {"pseo_earnings": 20000, "heightened_cash_monitoring": 100, "financial_responsibility_scores": 1500,
            "closed_schools": 10000}
# SQL returning the number of rows that break a rule (must be 0).
RULES = {
    "pseo_earnings": [
        ("median earnings outside $1k-$500k", "SELECT count(*) FROM pseo_earnings WHERE y1_earnings_median NOT BETWEEN 1000 AND 500000 OR y5_earnings_median NOT BETWEEN 1000 AND 500000 OR y10_earnings_median NOT BETWEEN 1000 AND 500000"),
        ("percentiles out of order (p25 <= median <= p75)", "SELECT count(*) FROM pseo_earnings WHERE y1_earnings_p25 > y1_earnings_median OR y1_earnings_median > y1_earnings_p75 OR y5_earnings_p25 > y5_earnings_median OR y5_earnings_median > y5_earnings_p75 OR y10_earnings_p25 > y10_earnings_median OR y10_earnings_median > y10_earnings_p75"),
        ("figures without a cohort", "SELECT count(*) FROM pseo_earnings WHERE (y1_earnings_median IS NOT NULL AND y1_cohort IS NULL) OR (y5_earnings_median IS NOT NULL AND y5_cohort IS NULL) OR (y10_earnings_median IS NOT NULL AND y10_cohort IS NULL)"),
        ("cohorts outside 2001-2021", "SELECT count(*) FROM pseo_earnings WHERE left(coalesce(y1_cohort, y5_cohort, y10_cohort), 4)::int NOT BETWEEN 2001 AND 2021"),
        ("duplicate institution x degree x field rows", "SELECT count(*) FROM (SELECT opeid, degree_level, cip_code FROM pseo_earnings GROUP BY 1, 2, 3 HAVING count(*) > 1) d"),
    ],
    "heightened_cash_monitoring": [
        ("unknown monitoring level", "SELECT count(*) FROM heightened_cash_monitoring WHERE monitoring_level NOT IN ('HCM1', 'HCM2', 'Reimbursement')"),
        ("missing reason", "SELECT count(*) FROM heightened_cash_monitoring WHERE reason IS NULL"),
    ],
    "financial_responsibility_scores": [
        ("score outside -1.0 to 3.0", "SELECT count(*) FROM financial_responsibility_scores WHERE composite_score NOT BETWEEN -1 AND 3 OR composite_score_2021_22 NOT BETWEEN -1 AND 3 OR composite_score_2020_21 NOT BETWEEN -1 AND 3"),
        ("responsibility label disagrees with score", "SELECT count(*) FROM financial_responsibility_scores WHERE (composite_score >= 1.5 AND financial_responsibility <> 'Financially responsible') OR (composite_score >= 1.0 AND composite_score < 1.5 AND financial_responsibility <> 'Zone') OR (composite_score < 1.0 AND financial_responsibility <> 'Not financially responsible')"),
        ("fiscal year end outside 2022-07-01..2023-06-30", "SELECT count(*) FROM financial_responsibility_scores WHERE fiscal_year_end NOT BETWEEN '2022-07-01' AND '2023-06-30'"),
    ],
    "closed_schools": [
        ("closure dates outside 1950..today", "SELECT count(*) FROM closed_schools WHERE closed_date NOT BETWEEN '1950-01-01' AND current_date"),
        ("duplicate OPEID", "SELECT count(*) FROM (SELECT opeid FROM closed_schools GROUP BY 1 HAVING count(*) > 1) d"),
        ("still_listed_in_schools not set", "SELECT count(*) FROM closed_schools WHERE still_listed_in_schools IS NULL"),
        ("still listed without a school_id", "SELECT count(*) FROM closed_schools WHERE still_listed_in_schools AND school_id IS NULL"),
    ],
}


def one(cursor, sql, params=None):
    cursor.execute(sql, params)
    return cursor.fetchone()


def scorecard_cross_check(cursor) -> dict:
    """PSEO 1-year median earnings of bachelor's graduates vs College Scorecard 1-year median earnings
    for the same school and 4-digit CIP (latest Scorecard year with a value)."""
    cursor.execute("""
        WITH p AS MATERIALIZED (
            SELECT school_id, cip_code, y1_earnings_median FROM pseo_earnings
            WHERE field_level = '4' AND degree_level = 'Bachelor''s' AND y1_earnings_median IS NOT NULL
              AND school_id IS NOT NULL
        ), sc AS MATERIALIZED (
            SELECT DISTINCT ON (school_id, cip_code) school_id, cip_code, earnings_median_1yr
            FROM programs WHERE credential_level = 3 AND earnings_median_1yr IS NOT NULL
              AND school_id IN (SELECT school_id FROM p)
            ORDER BY school_id, cip_code, year DESC
        )
        SELECT p.y1_earnings_median, sc.earnings_median_1yr
        FROM p JOIN sc ON sc.school_id = p.school_id AND sc.cip_code = p.cip_code
    """)
    pairs = cursor.fetchall()
    if len(pairs) < 3:
        return {"pairs": len(pairs)}
    pseo = [float(a) for a, _ in pairs]
    scorecard = [float(b) for _, b in pairs]
    ratios = [a / b for a, b in zip(pseo, scorecard)]
    return {
        "pairs": len(pairs),
        "correlation": round(statistics.correlation(pseo, scorecard), 3),
        "median_ratio": round(statistics.median(ratios), 3),
        "within_25pct": round(sum(0.75 <= r <= 1.25 for r in ratios) / len(ratios), 3),
    }


def main() -> int:
    conn = connect()
    ok = True
    try:
        with conn.cursor() as cursor:
            print("Federal additions validation\n")
            for table in TABLES:
                if one(cursor, "SELECT to_regclass(%s)", (f"public.{table}",))[0] is None:
                    print(f"FAIL {table}: missing")
                    ok = False
                    continue
                rows, matched, size = one(cursor, f"""
                    SELECT count(*), count(DISTINCT t.school_id) FILTER (WHERE s.id IS NOT NULL),
                           pg_total_relation_size('{table}')
                    FROM {table} t LEFT JOIN (SELECT DISTINCT id FROM schools) s ON s.id = t.school_id""")
                status = "ok  " if rows >= MIN_ROWS[table] else "FAIL"
                ok = ok and rows >= MIN_ROWS[table]
                print(f"{status} {table}: {rows:,} rows, {matched:,} schools matched, {size / 1048576:.1f} MB")
                registered = one(cursor, "SELECT data_year FROM data_sources WHERE table_name = %s", (table,))
                print(f"     data_sources: {registered[0] if registered else 'NOT REGISTERED'}")
                ok = ok and registered is not None
                for label, sql in RULES[table]:
                    bad = one(cursor, sql)[0]
                    ok = ok and bad == 0
                    print(f"     {'ok  ' if bad == 0 else 'FAIL'} {label}: {bad}")

            # HCM and composite-score tables hold matched schools only; their source-level match rates are
            # printed by backend/load_fsa_oversight.py.
            print("\nMatch rates (source institutions with an IPEDS school in schools):")
            for label, sql in [
                ("PSEO institutions", "SELECT count(DISTINCT opeid), count(DISTINCT opeid) FILTER (WHERE school_id IN (SELECT id FROM schools)) FROM pseo_earnings"),
                ("closed locations since 2020 (most closed before IPEDS 2024)", "SELECT count(*), count(*) FILTER (WHERE school_id IN (SELECT id FROM schools)) FROM closed_schools WHERE closed_date >= '2020-01-01'"),
            ]:
                total, hit = one(cursor, sql)
                print(f"  {label}: {hit:,} of {total:,} ({hit / total:.0%})" if total else f"  {label}: none")

            print("\nConsistency:")
            hcm_fin, low = one(cursor, """
                SELECT count(*), count(*) FILTER (WHERE f.composite_score < 1.5)
                FROM heightened_cash_monitoring h JOIN financial_responsibility_scores f USING (school_id)
                WHERE h.reason = 'Financial Responsibility' AND NOT h.shared_with_main_campus""")
            print(f"  HCM 'Financial Responsibility' schools with a 2022-23 score below 1.5: {low} of {hcm_fin}")
            public = one(cursor, """
                SELECT count(DISTINCT f.school_id) FROM financial_responsibility_scores f
                JOIN schools s ON s.id = f.school_id AND s.year = (SELECT max(year) FROM schools) WHERE s.ownership = 1""")[0]
            print(f"  public schools with a composite score (expected about 0): {public}")
            listed, main_listed, scored = one(cursor, """
                SELECT count(*), count(*) FILTER (WHERE c.is_main_campus), count(*) FILTER (WHERE s.copilot_score IS NOT NULL)
                FROM closed_schools c JOIN schools s ON s.id = c.school_id AND s.year = (SELECT max(year) FROM schools)
                WHERE c.still_listed_in_schools""")
            print(f"  FSA-closed locations still listed in schools (backend should flag or hide): {listed} "
                  f"({main_listed} main campuses, {scored} with a CollegeCopilot Score)")
            print(f"  PSEO vs College Scorecard (bachelor's, same school and 4-digit CIP, 1-year median): {scorecard_cross_check(cursor)}")
    finally:
        conn.close()
    print("\nRESULT:", "all hard checks passed" if ok else "some checks FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
