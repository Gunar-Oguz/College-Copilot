"""
Server-rendered parts of the Help page (/help) and the consultant page (/for-consultants).

- Data sources: one row per official source with its link, what we use it for and the data year. The years are
  read from the data_sources table (registered by every loader), so a data refresh updates the page; without a
  database the years written here are shown (they match docs/DATA_SOURCES.md on 2026-12-27).
- Plan limits: the numbers come from plans.py (and its env vars), never typed into the page.
No AI is used anywhere in this module.
"""

import html
import logging
import re
import threading
import time

import family_report
import plans
import workspace
from database import execute_sql

logger = logging.getLogger(__name__)

# (source, agency or publisher, official link, what we use it for, fallback data year, data_sources tables)
# "schools" is the College Scorecard core table: its year is the newest schools.year.
SOURCES = [
    ("College Scorecard", "U.S. Department of Education", "https://collegescorecard.ed.gov/data/",
     "Cost, net price by family income, graduation, debt, earnings, and degrees awarded by major",
     "2024-25", ("schools", "program_awards")),
    ("IPEDS", "National Center for Education Statistics", "https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx",
     "Admissions, SAT and ACT ranges, test policy, cost of attendance, enrollment, faculty and graduation",
     "2023-24", ("ipeds_admissions", "ipeds_costs", "ipeds_enrollment", "ipeds_outcomes", "ipeds_profile")),
    ("Common Data Set", "Published by each college", "https://commondataset.org/",
     "GPA of enrolled students, Early Decision and Early Action, and how much need colleges meet "
     "(only for colleges whose report passed our checks)",
     "2023-24 to 2026-27 (each college's latest)", ("cds_admissions", "cds_aid")),
    ("Post-Secondary Employment Outcomes", "U.S. Census Bureau", "https://lehd.ces.census.gov/data/pseo_experimental.html",
     "Earnings of graduates by major", "R2026Q2 release", ("pseo_earnings",)),
    ("Heightened Cash Monitoring list", "Federal Student Aid", "https://studentaid.gov/data-center/school/hcm",
     "Federal financial-health warnings", "as of 2026-09-01", ("heightened_cash_monitoring",)),
    ("Financial Responsibility Composite Scores", "Federal Student Aid",
     "https://studentaid.gov/data-center/school/composite-scores", "Federal financial-health scores",
     "award year 2022-23", ("financial_responsibility_scores",)),
    ("Closed School Search File", "Federal Student Aid",
     "https://fsapartners.ed.gov/additional-resources/reports/weekly-closed-school-search-file",
     "Colleges that have closed", "report date 2026-12-20", ("closed_schools",)),
    ("Official Cohort Default Rates", "Federal Student Aid",
     "https://fsapartners.ed.gov/knowledge-center/topics/default-management/official-cohort-default-rates-schools",
     "Share of former students who defaulted on federal loans", "FY2023", ("cohort_default_rates",)),
    ("Campus Safety and Security", "U.S. Department of Education", "https://ope.ed.gov/campussafety/",
     "Crimes reported on and near campus (Clery Act)", "Calendar year 2024", ("campus_crime",)),
    ("Equity in Athletics Data Analysis", "U.S. Department of Education", "https://ope.ed.gov/athletics/",
     "Sports teams and athletics", "2024-25", ("athletics",)),
    ("Accreditation database (DAPIP)", "U.S. Department of Education", "https://ope.ed.gov/dapip/",
     "School and program accreditation", "as of Oct 2026", ("accreditation",)),
    ("Occupational Employment and Wage Statistics", "U.S. Bureau of Labor Statistics", "https://www.bls.gov/oes/tables.htm",
     "Wages and job outlook by career, and local wages", "May 2025", ("occupations",)),
    ("American Community Survey", "U.S. Census Bureau", "https://www.census.gov/programs-surveys/acs/data/summary-file.html",
     "The community around each campus", "2020-2024", ("area_demographics",)),
    ("Higher Education Research and Development Survey", "National Science Foundation",
     "https://ncses.nsf.gov/surveys/higher-education-research-development", "Research spending", "FY2024",
     ("research_spending",)),
    ("GI Bill Comparison Tool", "U.S. Department of Veterans Affairs",
     "https://www.va.gov/education/gi-bill-comparison-tool/", "GI Bill benefits and veteran students",
     "CY 2025", ("gi_bill",)),
]
# Public, non-government sources, listed apart so nobody mistakes them for official records.
OTHER_SOURCES = [
    ("Opportunity Insights", "Research group", "https://opportunityinsights.org/data/",
     "Economic mobility research", "1980-82 birth cohorts", ("mobility",)),
    ("IRS Form 990 filings", "Through ProPublica Nonprofit Explorer", "https://projects.propublica.org/nonprofits/api",
     "Finances of private nonprofit colleges", "mostly tax year 2023", ("irs_990",)),
]
# A label before a table's year when one source row has more than one year.
YEAR_LABELS = {"program_awards": "degrees by major: "}
CACHE_SECONDS = 3600
_cache: dict = {}
_lock = threading.Lock()


def _years_from_database() -> dict[str, str]:
    """{table: data year} from data_sources plus the newest College Scorecard year; {} without a database."""
    years: dict[str, str] = {}
    try:
        for row in execute_sql("SELECT table_name, data_year FROM data_sources"):
            if row.get("data_year"):
                years[row["table_name"]] = str(row["data_year"])
        latest = execute_sql("SELECT max(year) AS year FROM schools")
        if latest and latest[0].get("year"):
            years["schools"] = str(latest[0]["year"])
    except Exception as e:  # noqa: BLE001 - no database or no table: the page shows the years written above
        logger.warning("Help page data years unavailable: %s", type(e).__name__)
        return {}
    return years


def data_years() -> dict[str, str]:
    with _lock:
        cached = _cache.get("years")
        if cached and cached[0] > time.monotonic():
            return cached[1]
    years = _years_from_database()
    with _lock:
        # Cache a database answer for an hour, a failure only for a minute (so it recovers quickly).
        _cache["years"] = (time.monotonic() + (CACHE_SECONDS if years else 60), years)
    return years


def _year_for(tables: tuple, fallback: str, years: dict[str, str]) -> str:
    found: list[str] = []
    for table in tables:
        year = years.get(table)
        if year and not any(year in f for f in found):
            found.append((YEAR_LABELS.get(table, "") if found else "") + year)
    return "; ".join(found) if found else fallback


def _rows(sources: list, years: dict[str, str]) -> str:
    out = []
    for name, agency, url, use, fallback, tables in sources:
        year = _year_for(tables, fallback, years)
        out.append(
            "<tr>"
            f'<th scope="row"><a href="{html.escape(url)}" rel="noopener" target="_blank">{html.escape(name)}'
            '<span class="sr-only"> (opens in a new tab)</span></a>'
            f'<span class="source-agency">{html.escape(agency)}</span></th>'
            f"<td>{html.escape(use)}</td>"
            f'<td class="source-year">{html.escape(year)}</td>'
            "</tr>")
    return "".join(out)


def sources_table(years: dict[str, str] | None = None) -> str:
    years = data_years() if years is None else years
    head = ('<thead><tr><th scope="col">Source</th><th scope="col">What we use it for</th>'
            '<th scope="col">Data year</th></tr></thead>')
    return (
        '<div class="table-scroll"><table class="data-table help-sources">'
        '<caption class="sr-only">Official sources, what each is used for, and the data year</caption>'
        f"{head}<tbody>{_rows(SOURCES, years)}</tbody></table></div>"
        '<h3 class="help-subhead">Other public sources</h3>'
        '<p>Not government records, but public and widely used. Answers that use them say so.</p>'
        '<div class="table-scroll"><table class="data-table help-sources">'
        '<caption class="sr-only">Other public sources, what each is used for, and the data year</caption>'
        f"{head}<tbody>{_rows(OTHER_SOURCES, years)}</tbody></table></div>")


# ---------- Plan numbers ----------

def _fmt(value) -> str:
    return "Unlimited" if value is None else f"{int(value):,}"


PLAN_VALUE_PATTERN = re.compile(r'(<span data-plan-value="(\w+)\.(\w+)">)[^<]*(</span>)')
# Other numbers a content page states, from the code that enforces them.
FACTS_PATTERN = re.compile(r'(<span data-fact="([\w-]+)">)[^<]*(</span>)')


def facts() -> dict[str, str]:
    return {
        "report-days": str(family_report.REPORT_DAYS),
        "trial-days": str(workspace.TRIAL_DAYS),
        "grace-days": str(workspace.WORKSPACE_GRACE_DAYS),
        "max-students": f"{workspace.MAX_STUDENTS:,}",
    }


def fill_numbers(text: str) -> str:
    """Write today's plan limits (plans.plan_catalog) and fixed facts into a page's marked spans, so the page is
    right without JavaScript; auth.js refreshes the same plan spans from /api/subscription."""
    catalog = plans.plan_catalog()
    known = facts()

    def plan_value(m: re.Match) -> str:
        values = catalog.get(m.group(2)) or {}
        if m.group(3) not in values:
            return m.group(0)
        return m.group(1) + _fmt(values[m.group(3)]) + m.group(4)

    def fact(m: re.Match) -> str:
        return m.group(1) + html.escape(known[m.group(2)]) + m.group(3) if m.group(2) in known else m.group(0)

    return FACTS_PATTERN.sub(fact, PLAN_VALUE_PATTERN.sub(plan_value, text))
