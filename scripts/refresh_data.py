#!/usr/bin/env python3
"""
Refresh all college data: run every data loader in the right order, log each step, stop on the
first error.

    python scripts/refresh_data.py                      # every step, into DATABASE_URL (or local DB_*)
    python scripts/refresh_data.py --list               # show the steps and exit
    python scripts/refresh_data.py --dry-run            # print the commands without running them
    python scripts/refresh_data.py --from load_ipeds    # resume after a failed step
    python scripts/refresh_data.py --only load_deadlines document_sources
    python scripts/refresh_data.py --skip load_irs990 load_designations

The loaders read the same settings as the app: DATABASE_URL (or DB_NAME/DB_USER/DB_HOST/...) for the
database and COLLEGE_SCORECARD_API_KEY (free, https://api.data.gov/signup/) for the College Scorecard
steps. Both may come from the repository's .env file.

WARNING: the schools and programs steps drop and reload those tables (--recreate). Point this at your
local database or at a throwaway one (the GitHub Actions workflow uses a fresh Postgres container),
never straight at production; copy to production afterwards with scripts/copy_to_production.sh.

Each run is logged to logs/refresh_<UTC timestamp>.log as well as the terminal. A final check makes sure
the core tables are not empty. Exit code 0 means every selected step succeeded.
"""

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
LOG_DIR = ROOT_DIR / "logs"

# College Scorecard years kept in the schools and programs tables (API year prefixes, 2024 = 2024-25).
FIRST_YEAR, LAST_YEAR = 2015, 2024


@dataclass(frozen=True)
class Step:
    name: str
    args: tuple[str, ...]
    about: str
    needs_scorecard_key: bool = False

    @property
    def script(self) -> Path:
        return BACKEND_DIR / self.args[0]


# Order matters:
#   schools first (every other table joins to it; aliases, ZIP codes and census read it);
#   load_ipeds before load_mobility, load_default_rates and compute_scores (they use IPEDS files/tables);
#   compute_scores after the sources it scores; document_sources last (it documents what was loaded).
STEPS: tuple[Step, ...] = (
    Step("load_all_years", ("load_all_years.py", "--recreate", "--start-year", str(FIRST_YEAR),
                            "--end-year", str(LAST_YEAR)),
         "College Scorecard schools, one row per school and year", needs_scorecard_key=True),
    Step("load_programs", ("load_programs.py", "--recreate", "--start-year", str(FIRST_YEAR),
                           "--end-year", str(LAST_YEAR)),
         "College Scorecard field-of-study programs", needs_scorecard_key=True),
    Step("load_aliases", ("load_aliases.py",), "school nicknames", needs_scorecard_key=True),
    Step("load_zipcodes", ("load_zipcodes.py",), "school coordinates and distance search", needs_scorecard_key=True),
    Step("load_ipeds", ("load_ipeds.py",), "IPEDS admissions (incl. SAT/ACT ranges), costs, enrollment, ..."),
    Step("load_mobility", ("load_mobility.py",), "Opportunity Insights economic mobility"),
    Step("load_campus_safety", ("load_campus_safety.py",), "Clery Act campus crime"),
    Step("load_default_rates", ("load_default_rates.py",), "federal student loan cohort default rates"),
    Step("load_athletics", ("load_athletics.py",), "EADA / Title IX athletics"),
    Step("load_research", ("load_research.py",), "NSF HERD research spending"),
    Step("load_gi_bill", ("load_gi_bill.py",), "VA GI Bill Comparison Tool"),
    Step("load_accreditation", ("load_accreditation.py",), "DAPIP accreditation"),
    Step("load_irs990", ("load_irs990.py",), "IRS Form 990 via ProPublica (~10 min on a first run)"),
    Step("load_careers", ("load_careers.py",), "BLS wages and projections, O*NET, CIP-to-SOC crosswalk"),
    Step("load_census", ("load_census.py",), "Census ACS demographics per campus ZIP (~400 MB download)"),
    Step("load_designations", ("load_designations.py",), "AACSB, Phi Beta Kappa, CTCL, QuestBridge, Posse lists"),
    Step("load_program_awards", ("load_program_awards.py",),
         "College Scorecard / IPEDS degrees awarded per college and field of study (needs the Scorecard API key)"),
    Step("load_pseo", ("load_pseo.py",), "Census PSEO graduate earnings by degree and field (~14 MB download)"),
    Step("load_fsa_oversight", ("load_fsa_oversight.py",), "FSA Heightened Cash Monitoring and composite scores"),
    Step("load_closed_schools", ("load_closed_schools.py",), "FSA cumulative closed school list"),
    Step("load_cds", ("load_cds.py",), "Common Data Set admissions and aid details from data/cds_*.csv"),
    Step("load_regional_tuition", ("load_regional_tuition.py",),
         "regional tuition exchanges (WUE, MSEP, Minnesota reciprocity) from data/regional_tuition.csv"),
    Step("compute_scores", ("compute_scores.py",), "CollegeCopilot Score"),
    Step("load_deadlines", ("load_deadlines.py",), "application deadlines from data/school_deadlines.csv"),
    Step("load_state_aid", ("load_state_aid.py",), "state grant programs from data/state_aid_programs.csv"),
    Step("document_sources", ("document_sources.py",), "regenerate docs/DATA_SOURCES.md"),
)
STEP_NAMES = [s.name for s in STEPS]

# Minimum rows a successful refresh must leave behind (a loader that "succeeds" with an empty
# download is caught here instead of being copied to production).
MIN_ROWS = {"schools": 5000, "programs": 100000, "ipeds_admissions": 1000, "school_deadlines": 100,
            "state_aid_programs": 15, "regional_tuition": 200,
            "cds_admissions": 100}


def select_steps(only=None, skip=None, start=None) -> list[Step]:
    """The steps to run, in pipeline order. Unknown names raise ValueError."""
    for name in [*(only or []), *(skip or []), *([start] if start else [])]:
        if name not in STEP_NAMES:
            raise ValueError(f"unknown step {name!r}; steps are: {', '.join(STEP_NAMES)}")
    steps = list(STEPS)
    if start:
        steps = steps[STEP_NAMES.index(start):]
    if only:
        steps = [s for s in steps if s.name in only]
    if skip:
        steps = [s for s in steps if s.name not in skip]
    return steps


class Log:
    """Writes timestamped lines to the terminal and to a log file."""

    def __init__(self, path: Path | None):
        self.file = None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.file = open(path, "a", encoding="utf-8")

    def __call__(self, message: str) -> None:
        line = f"[{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z] {message}"
        print(line, flush=True)
        if self.file:
            self.file.write(line + "\n")
            self.file.flush()

    def raw(self, text: str) -> None:
        print(text, end="", flush=True)
        if self.file:
            self.file.write(text)

    def close(self) -> None:
        if self.file:
            self.file.close()


def run_step(step: Step, log: Log, python: str = sys.executable) -> int:
    """Run one loader from backend/, streaming its output into the log. Returns its exit code."""
    process = subprocess.Popen([python, "-u", *step.args], cwd=BACKEND_DIR, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, errors="replace")
    for line in process.stdout:
        log.raw("    " + line)
    return process.wait()


def run_pipeline(steps: list[Step], log: Log, runner=run_step) -> bool:
    """Run steps in order and stop at the first failure. Returns True when all succeeded."""
    timings = []
    for number, step in enumerate(steps, 1):
        log(f"STEP {number}/{len(steps)} {step.name}: {step.about}")
        log(f"  $ python {' '.join(step.args)}")
        started = time.monotonic()
        try:
            code = runner(step, log)
        except OSError as error:
            log(f"  could not start {step.name}: {error}")
            code = 1
        seconds = time.monotonic() - started
        timings.append((step.name, seconds, code))
        if code != 0:
            log(f"FAILED {step.name} (exit code {code}) after {seconds:.0f}s. Later steps were not run.")
            remaining = steps[number:]
            if remaining:
                log(f"  Fix the problem, then resume with: python scripts/refresh_data.py --from {step.name}")
            summarize(timings, log)
            return False
        log(f"  ok {step.name} in {seconds:.0f}s")
    summarize(timings, log)
    return True


def summarize(timings, log: Log) -> None:
    log("Summary:")
    for name, seconds, code in timings:
        log(f"  {'ok    ' if code == 0 else 'FAILED'} {name:<20} {seconds:7.0f}s")


def connect():
    import psycopg2

    if url := os.getenv("DATABASE_URL"):
        return psycopg2.connect(url, connect_timeout=10)
    return psycopg2.connect(dbname=os.getenv("DB_NAME", "collegecopilot"), user=os.getenv("DB_USER", os.getenv("USER")),
                            host=os.getenv("DB_HOST", "localhost"), password=os.getenv("DB_PASSWORD") or None,
                            port=os.getenv("DB_PORT", "5432"), connect_timeout=10)


def verify(log: Log, min_rows: dict[str, int] = MIN_ROWS) -> bool:
    """Check that the core tables exist and hold enough rows; log the database size."""
    conn = connect()
    ok = True
    try:
        with conn.cursor() as cursor:
            for table, minimum in min_rows.items():
                cursor.execute("SELECT to_regclass(%s)", (f"public.{table}",))
                if cursor.fetchone()[0] is None:
                    log(f"  CHECK FAILED: table {table} is missing")
                    ok = False
                    continue
                cursor.execute(f"SELECT count(*) FROM {table}")
                count = cursor.fetchone()[0]
                status = "ok" if count >= minimum else "CHECK FAILED"
                ok = ok and count >= minimum
                log(f"  {status}: {table} has {count:,} rows (minimum {minimum:,})")
            cursor.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
            log(f"  database size: {cursor.fetchone()[0]}")
    finally:
        conn.close()
    return ok


def preflight(steps: list[Step], log: Log) -> bool:
    """Fail fast, before hours of loading, when the database or the API key is missing."""
    ok = True
    if any(s.needs_scorecard_key for s in steps) and not os.getenv("COLLEGE_SCORECARD_API_KEY"):
        log("COLLEGE_SCORECARD_API_KEY is not set (get a free key at https://api.data.gov/signup/ "
            "and put it in .env), or skip the Scorecard steps.")
        ok = False
    try:
        connect().close()
    except Exception as error:  # any connection problem stops the run here
        log(f"Cannot connect to the database: {str(error).strip()}")
        ok = False
    return ok


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run every data loader in order.",
                                     epilog="Steps: " + ", ".join(STEP_NAMES))
    parser.add_argument("--list", action="store_true", help="List the steps and exit")
    parser.add_argument("--dry-run", action="store_true", help="Print the commands without running them")
    parser.add_argument("--from", dest="start", metavar="STEP", help="Start at this step (resume after a failure)")
    parser.add_argument("--only", nargs="+", metavar="STEP", help="Run only these steps")
    parser.add_argument("--skip", nargs="+", metavar="STEP", help="Skip these steps")
    parser.add_argument("--no-verify", action="store_true", help="Skip the final row-count check")
    parser.add_argument("--log-file", type=Path, help="Log file (default: logs/refresh_<timestamp>.log)")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        steps = select_steps(args.only, args.skip, args.start)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if args.list or args.dry_run:
        for number, step in enumerate(steps, 1):
            print(f"{number:2}. {step.name:<20} python backend/{' '.join(step.args)}   # {step.about}")
        return 0

    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT_DIR / ".env")
    except ImportError:
        pass

    log_path = args.log_file or LOG_DIR / f"refresh_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log"
    log = Log(log_path)
    try:
        log(f"Data refresh: {len(steps)} step(s). Log: {log_path}")
        if not preflight(steps, log):
            log("Stopped before loading anything.")
            return 1
        if not run_pipeline(steps, log):
            return 1
        if not args.no_verify:
            log("Checking the result...")
            if not verify(log):
                log("Refresh finished but the check failed: do not copy this data to production.")
                return 1
        log("Refresh finished successfully.")
        return 0
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())
