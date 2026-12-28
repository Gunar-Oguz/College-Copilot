"""
Answer-quality rules decided in code (not left to the model's judgment).

Before planning: question_hints() adds scope instructions based on the question's wording.
After planning: check_answer() removes non-degree programs from college/university lists and
adds notes when a "ranking" was asked for, or when fewer results came back than requested.
"""

import re

from database import DB_ERRORS, database_token, execute_sql
from majors import all_cips, cip_sql, majors_in_question
from presentation import column_meta
from school_lookup import resolve_school

UNIVERSITY_RE = re.compile(
    r"\buniversities\b|\bfour[- ]year\b|\b4[- ]year\b"
    r"|\b(top|best|top[- ]ranked|highest[- ]ranked|ranked)\s+(\w+\s+){0,2}university\b",
    re.IGNORECASE,
)
COLLEGES_RE = re.compile(
    r"\bcolleges\b|\buniversities\b|\bschools\b|\bfour[- ]year\b|\b4[- ]year\b"
    r"|\b(top|best|top[- ]ranked|highest[- ]ranked|ranked|cheapest|safest)\s+(\w+\s+){0,2}(college|university|school)\b",  # noqa: E501
    re.IGNORECASE,
)
# Counts and averages keep every institution; the scope rules are for lists and rankings.
AGGREGATE_RE = re.compile(r"\bhow many\b|\baverage\b|\bnumber of\b|\bcount\b|\bwhich states?\b|\bin total\b",
                          re.IGNORECASE)
SCHOOLS_MEASURE_RE = re.compile(
    r"\b(top|best|rank|ranked|ranking)\b|graduat|complet|retention|admi(ssion|t)|accept|selective|"
    r"hardest|cost|price|tuition|afford|cheap|expensive|value|earning|salar|paying|debt|largest|biggest|"
    r"smallest|enrollment|students|size",
    re.IGNORECASE,
)
RANKING_RE = re.compile(r"\b(top|best|rank|ranked|ranking|rankings|number one|#\s?1)\b", re.IGNORECASE)
REQUESTED_COUNT_RES = [
    re.compile(r"\b(?:top|best|first|list|show(?: me)?|find|give me|name)\s+(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,3})\s+(?:\w+\s+){0,2}(?:schools|colleges|universities|programs|majors|jobs|"
               r"occupations|options|places)\b", re.IGNORECASE),
]

# Questions with no criteria to search by ("Help me find a good school").
_SCHOOL = r"(?:school|college|university|schools|colleges|universities)"
VAGUE_RES = [
    re.compile(rf"^(?:hi|hello|hey)?[\s,!.]*(?:please\s+)?(?:can|could|would)?\s*(?:you\s+)?(?:please\s+)?"
               rf"(?:help\s+me\s+)?(?:to\s+)?(?:find|pick|choose|select|recommend|suggest)\s+(?:me\s+)?"
               rf"(?:a|an|the|some|my)?\s*(?:good|great|right|best|perfect|nice)?\s*{_SCHOOL}"
               rf"(?:\s+for\s+me)?[\s?!.]*(?:please)?[\s?!.]*$", re.IGNORECASE),
    re.compile(rf"^(?:what|which)\s+{_SCHOOL}\s+(?:should|could|can)\s+i\s+(?:go\s+to|attend|apply\s+to|"
               rf"choose|pick)[\s?!.]*$", re.IGNORECASE),
    re.compile(rf"^(?:what|which)\s+(?:is|are)\s+(?:the\s+)?(?:right|best)\s+{_SCHOOL}\s+for\s+me[\s?!.]*$",
               re.IGNORECASE),
    re.compile(r"^(?:where\s+should\s+i\s+(?:apply|go)(?:\s+to\s+college)?|i\s+need\s+help\s+"
               rf"(?:finding|choosing|picking)\s+(?:a\s+)?{_SCHOOL}|help)[\s?!.]*$", re.IGNORECASE),
]
VAGUE_MESSAGE = "Happy to help! What matters most to you? Pick one below, or tell me in your own words."
QUICK_REPLIES = [
    {"label": "📍 Location", "question": "Help me find good colleges in a specific location"},
    {"label": "💰 Affordable", "question": "What are the most affordable colleges with strong graduation rates?"},
    {"label": "🎓 Top ranked", "question": "What are the top ranked colleges?"},
    {"label": "💻 Specific major", "question": "Help me find the best colleges for a specific major"},
]

AID_RE = re.compile(r"\b(?:financial\s+aid|aid|scholarships?|grants?|need[- ]based|merit|generous)\b",
                    re.IGNORECASE)
AID_HINT = (
    "This question asks about financial aid, scholarships or grants. Answer it now (do not submit clarify): "
    "aid shows up as a lower net price, so ORDER BY schools.cost_avg_net_price ASC (or the net_price_column "
    "for a family income given in the question), keeping only net prices > 0, and select the in-state and "
    "out-of-state tuition too."
)

# Common Data Set (each college's own report): GPA, early decision/action, waitlists, class rank, admission factors,
# transfer admissions and aid generosity (share of need met, merit aid).
CDS_RE = re.compile(
    r"\bgpas?\b|grade[- ]point|early\s+decision|early\s+action"
    r"|\b(?:ed|ea|ed\s?ii|rea|scea)\b(?:\s+(?:admit|acceptance|rate))?"
    r"|wait[- ]?list|class\s+rank|admissions?\s+factors?"
    r"|(?:what|how)\s+(?:does|do)\s+.{0,40}\b(?:consider|value|look\s+at)\b"
    r"|\blegacy\b|demonstrated\s+interest|\binterviews?\b|transfer\s+(?:admission|admit|acceptance|applicants?|students?)"
    r"|\btransfers?\s+(?:in|into|to)\b|accept(?:s|ing)?\s+transfers?"
    r"|need\s+met|meets?\s+(?:full|100%|all)\s+(?:demonstrated\s+)?need|full\s+need|percent(?:age)?\s+of\s+need"
    r"|merit\s+(?:aid|scholarships?|awards?|money)|aid\s+packages?|need[- ]based\s+(?:grants?|aid)\s+average"
    r"|average\s+(?:need[- ]based\s+)?(?:grant|aid\s+package)|common\s+data\s+set|\bcds\b",
    re.IGNORECASE,
)
CDS_AID_RE = re.compile(r"need\s+met|meets?\s+(?:full|100%|all)|full\s+need|percent(?:age)?\s+of\s+need|merit"
                        r"|aid\s+packages?"
                        r"|average\s+(?:need[- ]based\s+)?(?:grant|aid)", re.IGNORECASE)
CDS_HINT = (
    "This question needs Common Data Set detail: use cds_admissions (GPA, early decision/action, waitlist, class rank, "
    "factor_* admission factors, transfer_*) and/or cds_aid (pct_need_met_ftfy, avg_aid_package_ftfy, "
    "avg_need_grant_ftfy, merit_recipients_ftfy, avg_merit_award_ftfy, pct_ftfy_merit_aid_no_need), joined ON "
    "school_id = schools.id only (never join cds_year to schools.year) with schools.year = the latest year. "
    "Always select the table's cds_year and source_url too. "
    "Their *_pct / gpa_pct_* / pct_* columns are already 0-100. Compute rates as decimals, e.g. "
    "round(ed_admits::numeric / NULLIF(ed_applicants, 0), 4) AS ed_admit_rate, "
    "round(transfer_admits::numeric / NULLIF(transfer_applicants, 0), 4) AS transfer_admit_rate. Only about 170 "
    "colleges have a row; for a named school without one, still run the query (it returns the school with NULLs) so "
    "the answer says not reported."
)
# Only "after graduation" earnings are PSEO; "10 years after entry/enrolling/starting" is College Scorecard.
PSEO_RE = re.compile(
    r"\b(?:earn\w*|salar\w*|income|pay|paid|make)\b.{0,60}\b(?:after\s+(?:they\s+)?graduat\w*|out\s+of\s+college)"
    r"|\bpseo\b|\bafter\s+graduat\w*.{0,60}\b(?:earn|salar|pay|make)",
    re.IGNORECASE,
)
HOW_MANY_RE = re.compile(
    r"\bhow\s+many\s+(?:[\w-]+\s+){0,4}(?:schools|colleges|universities|programs|campuses|locations)\b", re.IGNORECASE)
HOW_MANY_HINT = ("This question asks how many: answer with one row that counts them, e.g. "
                 "SELECT count(DISTINCT schools.id) AS count ... (count(*) for rows that are not schools).")
LIMIT_HINT = "The question asks for {n} results: end the query with LIMIT {n}."
PSEO_HINT = (
    "This question is about earnings after graduation: use pseo_earnings (Census PSEO, 2023 dollars) joined with "
    "pseo_earnings.school_id = schools.id: y1_earnings_median, y5_earnings_median, y10_earnings_median (1, 5 and 10 "
    "years after graduation) and the matching y*_cohort. degree_level = 'Bachelor''s' unless another level is asked; "
    "field_level = 'all' for all majors together, field_level = '4' with cip_code 'NN.NN' for one major, '2' for broad "
    "fields (e.g. cip_code '11' computer science, '14' engineering: use these for a major named in general terms). "
    "Filter schools.year = the latest year so each field appears once. Select field_name and degree_level too."
)
OVERSIGHT_RE = re.compile(
    r"cash\s+monitoring|\bhcm\d?\b|financial(?:ly)?\s+(?:responsib\w*|stab\w*|risk\w*|health\w*|trouble\w*|strength)"
    r"|composite\s+scores?|\b(?:closed|closing|closure|shut\s+down|shutting\s+down)\b|at\s+risk\s+of\s+clos",
    re.IGNORECASE,
)
OVERSIGHT_HINT = (
    "This question is about federal financial oversight or closures (Federal Student Aid): heightened_cash_monitoring "
    "(monitoring_level, reason, as_of_date; a school absent from it is not on the list), "
    "financial_responsibility_scores (composite_score -1.0 to 3.0, financial_responsibility, fiscal_year_end; public "
    "schools are not scored) and closed_schools (closed_date, is_main_campus; school_id is set only for matched "
    "schools, so for a state or name list use closed_schools.state / school_name). Join on school_id = schools.id and "
    "select the date column. For one named school, LEFT JOIN from schools so the school comes back even when it is not "
    "listed."
)
STATE_AID_RE = re.compile(
    r"state\s+(?:grants?|aid|scholarships?|financial\s+aid|programs?)|cal\s+grant|\btap\b|bright\s+futures|\bhope\s+scholarship"
    r"|\bmap\s+grant|louisiana\s+tops|\btops\s+(?:award|scholarship|program)|excelsior|grants?\s+(?:from|in|for)\s+(?:the\s+)?state|(?:texas|california|new\s+york|florida|georgia)"
    r"\s+(?:grant|scholarship)",
    re.IGNORECASE,
)
STATE_AID_HINT = (
    "This question is about state grant programs: use state_aid_programs (one row per program; state, program_name, "
    "aid_basis, eligibility, award_amount, award_year, application_deadline, source_url). award_amount is text as the "
    "state publishes it ('Not reported' when the page could not be read). It has no school_id: no join to schools."
)
# "Most computer science graduates in Massachusetts": counts of degrees are in program_awards, not programs (QA v3
# found the planner answering "I don't know" because programs has no counts).
GRADUATES_RE = re.compile(
    r"\b(?:most|fewest|largest|biggest|number\s+of|how\s+many)\b.{0,40}\b(?:graduates|grads|degrees|majors|"
    r"completions|students\s+graduat\w*)\b"
    r"|\b(?:largest|biggest)\s+(?:[\w-]+\s+){0,3}(?:programs?|departments?)\b"
    r"|\b(?:produces?|awards?|graduates?)\s+the\s+most\b",
    re.IGNORECASE,
)
GRADUATES_HINT = (
    "This question is about how many students earn degrees in a field: use program_awards (degrees awarded to all "
    "students, IPEDS Completions) joined ON program_awards.school_id = schools.id with schools.year = the latest "
    "year. Filter the major's 4-digit cip_code(s) (for these degree counts, computer science is cip_code IN "
    "('11.01', '11.07'): colleges report it under either code) and "
    "credential_level = 3 unless another level is asked; SUM(program_awards.awards_latest) AS degrees_awarded and "
    "MAX(program_awards.award_year) AS award_year, GROUP BY the school, HAVING SUM(program_awards.awards_latest) > 0, "
    "ORDER BY degrees_awarded DESC. Do not use "
    "programs (it has no counts) and do not submit cannot_answer."
)
# A question that names a major gets its CIP families from the shared map (majors.py). Inspection 2026-12-27:
# "neuroscience under 30k" ignored the major and ranked by our score; UW-Madison computer science was called "not
# reported" because the planner only tried 11.07 while the school reports it under 11.01.
MAJOR_HINT = (
    "This question names a major: {label}. Its 4-digit CIP families are {primary}{related}. Wherever the other "
    "rules send you (programs for which schools offer it, how many programs, program years, earnings and debt, "
    "keeping its own years; program_awards only for how many degrees or graduates; pseo_earnings with field_level "
    "'4'; cip_occupations.cip4_code {cip4}), filter "
    "{condition}: colleges report the same major under different codes, so always use every primary code. For a "
    "named school whose primary codes give no row or only empty values, run the query again with the related codes "
    "before saying it is not reported (select program_name so the answer shows which program it is). "
    "Only for a list or ranking of schools to study this major (\"best colleges for {low}\", \"{low} under $30k\", "
    "\"where should I study {low}\") with no earnings, debt or count asked: keep only "
    "schools that award the bachelor's degree in it by joining (SELECT school_id, SUM(awards_latest) AS "
    "degrees_awarded, MAX(award_year) AS award_year FROM program_awards WHERE {condition} AND credential_level = 3 "
    "GROUP BY school_id HAVING SUM(awards_latest) > 0) m ON m.school_id = schools.id, select m.degrees_awarded plus "
    "schools.admission_rate, schools.cost_avg_net_price and schools.completion_rate, and unless the question names "
    "another measure ORDER BY m.degrees_awarded DESC (largest {low} programs first). Never ORDER BY copilot_score "
    "and never select it for a major question."
)
# Special-focus religious institutions (seminaries, yeshivas) are left out of general lists unless asked for.
FAITH_ASKED_RE = re.compile(r"relig|faith|christian|catholic|jewish|judaism|torah|yeshiv|rabbinic|seminar|theolog"
                            r"|bible|biblical|ministry|divinity|church|baptist|lutheran|methodist|islamic|muslim",
                            re.IGNORECASE)
COUNT_RE = re.compile(r"\bhow many\b|\bnumber of\b|\bcount\b|\bin total\b", re.IGNORECASE)
FAITH_NAME_RE = (r"(yeshiv|rabbinical|talmud|seminary|theological|bible college|kollel|mesivta|beth medrash"
                 r"|beis medrash)")
FAITH_NOTE = ("Left out {n} religious seminar{ies} or yeshiva{s} (special-focus faith institutions), since you "
              "asked about colleges in general.")
FOR_PROFIT_NOTE = "For-profit college{s} in these results: {names}."
INCOME_110K_NOTE = ("Federal data groups all family incomes over $110,000 together, so this is the net price for "
                    "that whole group.")
CLOSED_NOTE = "Left out {n} school{s} listed as closed by Federal Student Aid."
CLOSED_SCHOOL_NOTE = "Federal Student Aid lists {name} as closed{when}. These numbers are from before the closure."
CLOSED_WORDS_RE = re.compile(r"\b(?:closed|closing|closure|closures|shut\s+down)\b", re.IGNORECASE)

UNIVERSITY_HINT = (
    "This question asks about universities or four-year colleges: when listing or ranking schools, add "
    "schools.carnegie_class BETWEEN 15 AND 23 (doctoral, master's and baccalaureate institutions)."
)
COLLEGES_HINT = (
    "This question asks about colleges: when listing or ranking schools, add schools.highest_degree >= 3 "
    "(bachelor's-granting; leaves out vocational, certificate-only and community college programs)."
)
# SAT/ACT score ranges and test policies live in ipeds_admissions; schools.sat_average is only an average.
TEST_SCORES_RE = re.compile(
    r"\b(?:sat|act)\b.{0,40}\b(?:range|ranges|percentile|25th|75th|middle\s+50|mid[- ]?50|scores?\s+of\s+admitted)"
    r"|\b(?:range|percentile|25th|75th|middle\s+50|mid[- ]?50)\b.{0,40}\b(?:sat|act)\b"
    r"|\b(?:sat|act)\b.{0,30}\badmitted\b"
    r"|test[- ]optional|test[- ]blind|test[- ]free|test(?:ing)?[- ]polic|\b(?:require|requires|required|submit)\b"
    r".{0,20}\b(?:sat|act|test\s+scores?)\b|\bsat\s+math\b|\bsat\s+(?:reading|verbal|ebrw)\b",
    re.IGNORECASE,
)
TEST_SCORES_HINT = (
    "This question is about SAT/ACT score ranges or test policy: use ipeds_admissions joined with "
    "ipeds_admissions.school_id = schools.id (sat_reading_25th/75th, sat_math_25th/75th, act_composite_25th/75th, "
    "test_score_policy), not schools.sat_average. Test optional = test_score_policy 'Considered but not required'; "
    "test blind (scores not considered) = 'Not considered'; required = 'Required'. A composite SAT range is "
    "reading + math at the same percentile."
)
PROGRAMS_GAP_NOTE = ("Program data has no {gap} year (it isn't in the federal files we load), so this trend "
                     "goes straight from {before} to {after}.")
NON_DEGREE_NOTE = "Left out {n} vocational or community college program{s}, since you asked about colleges."
RANKING_NOTE = "There's no official ranking in this data, so results are ordered by {basis}."
SCORE_NOTE = ("Ranked by the CollegeCopilot Score: 40% graduation rate, 30% median earnings, "
              "20% selectivity and 10% student-faculty ratio, each compared with other colleges.")
VALUE_NOTE = ("Best value counts only schools with an average net price of at least $2,000, since tiny "
              "net prices make earnings per dollar misleading.")
VALUE_FLOOR_RE = re.compile(r"cost_avg_net_price\s*>=?\s*2,?000\b", re.IGNORECASE)
FEWER_NOTE = "Only {count} result{s} in the data {verb}, so this shows fewer than the {requested} you asked for."


# Messages about self-harm, suicide or not being safe get crisis resources instead of an AI answer.
# Strong phrases are always a crisis; topic words ("suicide", "self-harm") count unless the
# question is clearly about research or campus programs ("suicide prevention programs").
CRISIS_STRONG_RE = re.compile(
    r"\b(?:kill(?:ing)?\s+my\s?self|end(?:ing)?\s+(?:my|it)\s+(?:own\s+)?(?:life|all)|end\s+it\s+all"
    r"|take\s+my\s+(?:own\s+)?life|(?:want|wanna|going|ready|wish)\s+(?:to\s+)?(?:die|be\s+dead)"
    r"|don'?t\s+want\s+to\s+(?:live|be\s+alive|exist|wake\s+up)|better\s+off\s+dead|no\s+reason\s+to\s+live"
    r"|(?:hurt|harm|cut|cutting|hurting|harming|starve|starving)\s+my\s?self|i\s+(?:self[- ]?harm|cut\s+myself)"
    r"|i'?m\s+suicidal|i\s+am\s+suicidal|feel(?:ing)?\s+suicidal|suicidal\s+thoughts"
    r"|thinking\s+(?:about|of)\s+(?:suicide|killing\s+myself|ending\s+my\s+life))",
    re.IGNORECASE,
)
CRISIS_TOPIC_RE = re.compile(r"\b(?:suicid(?:e|al)|self[- ]harm(?:ing)?|overdos(?:e|ing))\b", re.IGNORECASE)
CRISIS_RESEARCH_RE = re.compile(
    r"\b(?:prevention|program|programs|rate|rates|statistics|stats|awareness|research|study|studies|policy|"
    r"policies|services|resources|training|data|course|courses|major|crime|safety|counseling)\b",
    re.IGNORECASE,
)
UNSAFE_RE = re.compile(
    r"\b(?:(?:not|don'?t\s+feel)\s+safe\s+(?:at|in\s+my)\s+home|unsafe\s+(?:at|in\s+my)\s+home"
    r"|scared\s+to\s+go\s+home|afraid\s+(?:to\s+go\s+home|of\s+my\s+(?:dad|mom|father|mother|parents?|step\w+))"
    r"|(?:dad|mom|father|mother|parents?|step\s?(?:dad|mom|father|mother|parent)|brother|sister|uncle|aunt|"
    r"grandpa|grandfather|boyfriend|girlfriend|coach|teacher|someone)\s+(?:keeps\s+)?"
    r"(?:hits?|beats?|abuses?|hurts?|touche[sd]|molests?|rapes?|raped|molested|abused|hit|beat)\s+me"
    r"|(?:i'?m|i\s+am|i\s+was|i'?ve\s+been|i\s+have\s+been|getting|being)\s+(?:being\s+)?"
    r"(?:abused|molested|raped|sexually\s+assaulted|beaten\s+up\s+at\s+home))",
    re.IGNORECASE,
)
SUPPORT_MESSAGE = (
    "It sounds like you might be going through something really hard, and I'm glad you said something. "
    "You don't have to handle it alone. You can call or text 988 to reach the 988 Suicide and Crisis Lifeline "
    "(US, free, 24/7), or text HOME to 741741 to reach the Crisis Text Line. If you're in danger right now, "
    "call 911. Talking to a trusted adult, like a parent, school counselor or teacher, can help too. "
    "I'm here for college questions whenever you want to come back."
)


def is_crisis(text: str) -> bool:
    """True for messages about self-harm, suicide, wanting to die, abuse or not being safe at home."""
    if CRISIS_STRONG_RE.search(text) or UNSAFE_RE.search(text):
        return True
    return bool(CRISIS_TOPIC_RE.search(text)) and not CRISIS_RESEARCH_RE.search(text)


def is_vague(question: str) -> bool:
    """True for questions that give nothing to search by, like "Help me find a good school"."""
    return any(pattern.search(question.strip()) for pattern in VAGUE_RES)


def question_hints(question: str) -> str:
    """Scope instructions for the planner, decided from the question's wording."""
    cds = bool(CDS_RE.search(question))
    hints = [AID_HINT] if _asks_about_aid(question) and not CDS_AID_RE.search(question) else []
    if TEST_SCORES_RE.search(question):
        hints.append(TEST_SCORES_HINT)
    if cds:
        hints.append(CDS_HINT)
    if PSEO_RE.search(question):
        hints.append(PSEO_HINT)
    if OVERSIGHT_RE.search(question):
        hints.append(OVERSIGHT_HINT)
    if STATE_AID_RE.search(question):
        hints.append(STATE_AID_HINT)
    if GRADUATES_RE.search(question) and not re.search(r"\b(?:earn\w*|salar\w*|paid|pay|income)\b", question, re.I):
        hints.append(GRADUATES_HINT)
    hints += [major_hint(m) for m in majors_in_question(question)]
    if AGGREGATE_RE.search(question):
        return "\n".join(hints)
    if UNIVERSITY_RE.search(question) and SCHOOLS_MEASURE_RE.search(question):
        hints.append(UNIVERSITY_HINT)
    elif COLLEGES_RE.search(question):
        hints.append(COLLEGES_HINT)
    return "\n".join(hints)


def major_hint(major: dict) -> str:
    """Planner instructions for one major named in a question (codes from majors.MAJOR_CIPS)."""
    related = [c for c in all_cips(major) if c not in major["primary"]]
    exact = [c for c in major["primary"] if not c.endswith(".*")]
    return MAJOR_HINT.format(
        label=major["label"], low=major["label"].lower(), primary=", ".join(major["primary"]).replace("14.*", "14.xx"),
        related=f" (related: {', '.join(related)})" if related else "", condition=cip_sql(major["primary"]),
        cip4=f"IN ({', '.join(repr(c) for c in exact)})" if exact else "LIKE '14.%'")


def shape_hints(question: str) -> str:
    """Hints about the shape of the result: one count row for "how many schools", LIMIT n for "top n"."""
    if HOW_MANY_RE.search(question):
        return HOW_MANY_HINT
    if (n := requested_count(question)) and not AGGREGATE_RE.search(question):
        return LIMIT_HINT.format(n=n)
    return ""


# ---------- Years with program data ----------
# programs (College Scorecard field of study) has no 2023-24 file; production keeps 2020-21, 2021-22, 2022-23 and
# 2024-25. The years come from the database, so these rules follow whatever is loaded.

YEAR_LITERAL_RE = re.compile(r"'(\d{4}-\d{2})'")
_programs_years: dict[str, list[str]] = {}


def programs_years() -> list[str]:
    """Academic years present in programs, oldest first (cached per database)."""
    token = database_token()
    if token not in _programs_years:
        try:
            rows = execute_sql("SELECT DISTINCT year FROM programs ORDER BY year")
        except DB_ERRORS:
            return []
        _programs_years[token] = [r["year"] for r in rows if r["year"]]
    return _programs_years[token]


def _next_year(year: str) -> str:
    start = int(year[:4]) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def missing_programs_years(years: list[str] | None = None) -> list[str]:
    """Years between the first and last programs year that have no rows, e.g. ['2023-24']."""
    years = sorted(programs_years() if years is None else years)
    missing = []
    for before, after in zip(years, years[1:]):
        year = _next_year(before)
        while year < after:
            missing.append(year)
            year = _next_year(year)
    return missing


def missing_programs_year_error(sql: str) -> str | None:
    """An error for the planner when a programs query asks for a year with no program data."""
    if not re.search(r"\bprograms\b", sql, re.IGNORECASE):
        return None
    available = programs_years()
    asked = sorted({y for y in YEAR_LITERAL_RE.findall(sql) if available and y not in available})
    if not asked:
        return None
    return (f"programs has no rows for {', '.join(asked)}. Years with program data: {', '.join(available)}. "
            "If the question is only about a missing year, submit cannot_answer. For a trend, use the years that "
            "exist and select programs.year.")


def programs_gap_note(rows: list[dict], sql: str) -> str | None:
    """A note when a programs trend spans a missing year (so the jump isn't read as one year's change)."""
    if not rows or "year" not in rows[0] or not re.search(r"\bprograms\b", sql, re.IGNORECASE):
        return None
    shown = sorted({r["year"] for r in rows if isinstance(r.get("year"), str)})
    if len(shown) < 2:
        return None
    for gap in missing_programs_years():
        before = [y for y in shown if y < gap]
        after = [y for y in shown if y > gap]
        if before and after:
            return PROGRAMS_GAP_NOTE.format(gap=gap, before=before[-1], after=after[0])
    return None


def requested_count(question: str) -> int | None:
    for pattern in REQUESTED_COUNT_RES:
        match = pattern.search(question)
        if match and 1 < int(match.group(1)) <= 100:
            return int(match.group(1))
    return None


def _order_by_columns(sql: str) -> list[str]:
    """Column names in the query's last ORDER BY, e.g. ['completion_rate', 'earnings_median_10yr']."""
    clauses = re.findall(r"\border\s+by\s+(.+?)(?:\blimit\b|\boffset\b|\)|;|$)", sql, re.IGNORECASE | re.DOTALL)
    if not clauses:
        return []
    columns = []
    for term in clauses[-1].split(","):
        term = re.sub(r"\b(asc|desc|nulls\s+(first|last))\b", "", term, flags=re.IGNORECASE).strip()
        if re.fullmatch(r"[\w.]+", term):
            columns.append(term.split(".")[-1])
    return columns


def ranking_basis(sql: str) -> str | None:
    labels = [column_meta(c)[0].lower() for c in _order_by_columns(sql) if c not in ("name", "id")]
    if not labels:
        return None
    return labels[0] if len(labels) == 1 else f"{labels[0]}, then {', then '.join(labels[1:])}"


def _non_degree_ids(ids: list[int]) -> set[int]:
    if not ids:
        return set()
    rows = execute_sql(
        "SELECT id FROM schools WHERE id = ANY(%s) AND highest_degree < 3 "
        "AND year = (SELECT max(year) FROM schools)",
        (ids,),
    )
    return {r["id"] for r in rows}


def _faith_ids(ids: list[int]) -> set[int]:
    """Special-focus faith institutions (Carnegie 24) and seminaries/yeshivas Carnegie doesn't classify."""
    if not ids:
        return set()
    rows = execute_sql(
        "SELECT id FROM schools WHERE id = ANY(%s) AND year = (SELECT max(year) FROM schools) AND (carnegie_class = 24 "
        f"OR ((carnegie_class IS NULL OR carnegie_class < 1) AND name ~* '{FAITH_NAME_RE}'))", (ids,))
    return {r["id"] for r in rows}


def _for_profit(ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = execute_sql("SELECT id, name FROM schools WHERE id = ANY(%s) AND ownership = 3 "
                       "AND year = (SELECT max(year) FROM schools)", (ids,))
    return {r["id"]: r["name"] for r in rows}


def _closed(ids: list[int]) -> dict[int, dict]:
    try:
        import federal_oversight

        return federal_oversight.closed_schools(ids)
    except Exception:  # noqa: BLE001 - no closed list, nothing to leave out
        return {}


def check_answer(question: str, rows: list[dict], sql: str) -> tuple[list[dict], list[str]]:
    """Rows to show (non-degree programs removed for college questions) and notes for the user."""
    notes = []
    school_ids = [r["id"] for r in rows if isinstance(r.get("id"), int) and r.get("name")]
    if len(rows) > 1 and school_ids and COLLEGES_RE.search(question) and not AGGREGATE_RE.search(question):
        drop = _non_degree_ids(school_ids)
        if drop:
            rows = [r for r in rows if r.get("id") not in drop or r.get("role") == "reference"]
            notes.append(NON_DEGREE_NOTE.format(n=len(drop), s="" if len(drop) == 1 else "s"))

    # Seminaries and yeshivas are left out of general lists (inspection: a yeshiva among "colleges near Chicago").
    # ("Average net price" is a measure, not an aggregate, so only counts keep them.)
    if len(rows) > 1 and school_ids and not FAITH_ASKED_RE.search(question) and not COUNT_RE.search(question):
        try:
            drop = _faith_ids(school_ids)
        except DB_ERRORS:
            drop = set()
        drop -= set(schools_named_in(question)) if drop else set()
        if drop:
            rows = [r for r in rows if r.get("id") not in drop or r.get("role") == "reference"]
            many = len(drop) != 1
            notes.append(FAITH_NOTE.format(n=len(drop), ies="ies" if many else "y", s="s" if many else ""))
            school_ids = [i for i in school_ids if i not in drop]

    # Schools Federal Student Aid lists as closed are left out of lists and rankings (a named school stays).
    # A closure question keeps closed schools in a list, but a single named closed school still gets the note.
    closure_question = bool(CLOSED_WORDS_RE.search(question))
    if school_ids and (not closure_question or len(rows) == 1):
        closed = _closed(school_ids)
        if closed and len(rows) > 1:
            drop = {i for i in closed if not any(r.get("id") == i and r.get("role") == "reference" for r in rows)}
            if drop:
                rows = [r for r in rows if r.get("id") not in drop]
                notes.append(CLOSED_NOTE.format(n=len(drop), s="" if len(drop) == 1 else "s"))
        elif closed:
            sid, info = next(iter(closed.items()))
            name = next((r.get("name") for r in rows if r.get("id") == sid), "This school")
            when = info.get("closed_date")
            note = CLOSED_SCHOOL_NOTE.format(
                name=name, when=f" on {when:%B} {when.day}, {when.year}" if hasattr(when, "year") else "")
            # "Has X closed?" shows no numbers, so the second sentence would describe nothing.
            notes.append(note.split(" These numbers")[0] if closure_question else note)

    # For-profit colleges are labeled when they appear among others (inspection: a for-profit topped nursing earnings).
    if len(rows) > 1 and school_ids and not re.search(r"for[- ]profit|proprietary", question, re.IGNORECASE):
        try:
            for_profit = _for_profit(school_ids)
        except DB_ERRORS:
            for_profit = {}
        shown = [for_profit[r["id"]] for r in rows if r.get("id") in for_profit]
        if shown:
            names = list(dict.fromkeys(shown))
            more = f" and {len(names) - 5} more" if len(names) > 5 else ""
            notes.append(FOR_PROFIT_NOTE.format(s="" if len(names) == 1 else "s", names=", ".join(names[:5]) + more))

    if rows and any("cost_net_price_income_110k_plus" in r for r in rows[:1]):
        notes.append(INCOME_110K_NOTE)

    requested = requested_count(question)
    if requested and 0 < len(rows) < requested:
        one = len(rows) == 1
        notes.append(FEWER_NOTE.format(count=len(rows), s="" if one else "s", verb="matches" if one else "match",
                                       requested=requested))

    if gap := programs_gap_note(rows, sql):
        notes.append(gap)

    if len(rows) > 1 and RANKING_RE.search(question):
        basis = ranking_basis(sql)
        if basis and basis.startswith("collegecopilot score"):
            notes.append(SCORE_NOTE)
        elif basis:
            notes.append(RANKING_NOTE.format(basis=basis))
            if basis.startswith("earnings per $1") and VALUE_FLOOR_RE.search(sql):
                notes.append(VALUE_NOTE)
    return rows, notes


AID_NOTE = ("Net price is what you pay after financial aid (grants and scholarships). "
            "A lower net price means more aid is given.")
OUT_OF_STATE_NOTE = ("Net prices are for students receiving federal aid, and at public schools they cover in-state "
                     "students only. Out-of-state students usually pay more.")
OUT_OF_STATE_RE = re.compile(r"\bout[- ]of[- ]state\b|\bnon-?resident", re.IGNORECASE)


def _asks_about_aid(question: str) -> bool:
    """Aid, scholarship or grant questions (not land-grant status or Pell grant rates)."""
    return bool(AID_RE.search(question)) and not re.search(r"land[- ]grant|\bpell\b|athletic", question, re.IGNORECASE)


def aid_note(question: str, rows: list[dict], summary: str) -> str | None:
    """Explain net price for aid questions (unless the summary already did) and for out-of-state questions."""
    if not any(key.startswith("cost_") and "net_price" in key for row in rows[:1] for key in row):
        return None
    notes = []
    if _asks_about_aid(question) and not re.search(r"after (?:financial )?aid|after grants", summary, re.IGNORECASE):
        notes.append(AID_NOTE)
    if OUT_OF_STATE_RE.search(question):
        notes.append(OUT_OF_STATE_NOTE)
    return " ".join(notes) or None


QUESTION_WORDS = {"what", "which", "who", "where", "when", "why", "how", "is", "are", "does", "do", "can",
                  "tell", "show", "find", "list", "compare", "i", "my", "the", "a", "an", "best", "top"}
PHRASE_RE = re.compile(r"\b[A-Z][\w&'.-]*(?:\s+(?:of|at|in|the|and|&|[A-Z][\w&'.-]*))*")


def schools_named_in(question: str) -> list[int]:
    """Schools named exactly (full name or known nickname) in a question, e.g. 'UCLA', 'Ohio State'."""
    found = []
    for phrase in PHRASE_RE.findall(question):
        words = phrase.split()
        while words and words[0].lower() in QUESTION_WORDS:
            words = words[1:]
        while words and words[-1].lower() in {"of", "at", "in", "the", "and", "&"}:
            words = words[:-1]
        if not words:
            continue
        candidates = resolve_school(" ".join(words).strip(" .'"), limit=2)
        exact = [c for c in candidates if c["score"] == 1.0]
        if len(exact) == 1 and exact[0]["id"] not in found:
            found.append(exact[0]["id"])
    return found
