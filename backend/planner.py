"""Turn a question into data using Claude as a planner over deterministic tools.

Claude never states facts itself here. It calls tools that read the database,
then submits the id of the tool result that answers the question (or asks for
clarification, or says it cannot answer).
"""

import json
import os
import re
from dataclasses import dataclass, field

import anthropic

from claude_models import allows_forced_tools, default_model, effort_options, refused, supports_effort
from database import DB_ERRORS, UnsafeQueryError, get_latest_year, get_schema, run_readonly_query
from guardrails import missing_programs_year_error, programs_years, question_hints, requested_count, shape_hints
from locations import resolve_location
from majors import prompt_table
from school_lookup import resolve_school
from similar_schools import find_similar_schools

MAX_TOOL_ROUNDS = 8

# The model comes from CLAUDE_MODEL (default Claude Haiku 5.5) or, for a Deep answer, DEEP_MODEL: see
# claude_models.py. Thinking counts toward max_tokens on newer models, and their tokenizer uses ~30% more
# tokens for the same text, so the caps have headroom. A model that can't be forced to call a tool
# (Sonnet 5.6) thinks first, so it gets a larger cap.
PLANNER_MAX_TOKENS = 2000
AUTO_TOOLS_MAX_TOKENS = 8000
# Effort for models that have it (sent only to models with the setting, never to Haiku 4.5).
PLANNER_EFFORT = os.getenv("PLANNER_EFFORT", "").strip() or "low"
# Haiku 5.5 accepts a forced tool call but then skips thinking. Letting it think first (tool_choice "auto",
# low effort) scored higher on the evals at the same cost (docs/AI_MODEL_EVAL.md). PLANNER_THINK=0 forces tool
# calls again. Models without adaptive thinking (Haiku 4.5) always use forced tool calls.
PLANNER_THINK = os.getenv("PLANNER_THINK", "1").strip().lower() not in ("0", "false", "no")
DEEP_EFFORT = os.getenv("DEEP_EFFORT", "").strip() or "medium"
AUTO_TOOLS_RULE = ("\n\nEvery reply must be a tool call: never answer in text. Use run_query for the data, then "
                   "submit_answer.")

PREVIEW_ROWS = 20

INCOME_BRACKETS = [
    (30_000, "cost_net_price_income_0_30k", "$0-$30,000"),
    (48_000, "cost_net_price_income_30_48k", "$30,001-$48,000"),
    (75_000, "cost_net_price_income_48_75k", "$48,001-$75,000"),
    (110_000, "cost_net_price_income_75_110k", "$75,001-$110,000"),
    (float("inf"), "cost_net_price_income_110k_plus", "$110,001 and up"),
]

COLUMN_NOTES = """
- schools has one row per (id, year). id is the IPEDS UNITID. Names are NOT unique.
- Rates (admission_rate, completion_rate, retention_rate, pell_grant_rate, etc.) are decimals 0-1, e.g. 0.25 = 25%.
- schools.admission_rate = 0 is a reporting error (no admissions reported); always add
  admission_rate > 0 when filtering, sorting or counting by acceptance rate.
- ownership: 1 = public, 2 = private nonprofit, 3 = private for-profit.
- University systems are groups, not one school; list their campuses with these name patterns
  (the only allowed name matching): UC = schools.name LIKE 'University of California-%';
  CUNY = schools.name LIKE 'CUNY %'; SUNY = schools.name LIKE 'SUNY%' OR schools.name LIKE
  'State University of New York%'.
- cost_avg_net_price is average annual net price. cost_net_price_income_* are net price by family
  income bracket; always get the right column from net_price_column.
- earnings_median_10yr is median earnings 10 years after entry, in dollars.
- avg_loan_amount is the MEDIAN federal loan debt of students who completed (not an average loan); call it median
  debt. first_gen_rate, female_share and avg_age describe federal aid students of 2015-17 (old, discontinued), not
  today's student body. loan_repayment_rate is discontinued and always NULL: never use it (cannot_answer).
- completion_rate is loaded only for year '2024-25', and earnings_median_10yr only for '2020-21' and
  '2024-25' (NULL in other years means not loaded). For these columns over several years, filter
  schools.year to those years.
- A negative net price means grants exceed the cost. When ranking or sorting by any net price column
  (cost_avg_net_price, cost_net_price_income_*), require that column > 0.
- state is a 2-letter code. Many columns are NULL for schools that did not report them.
- programs joins to schools on (programs.school_id = schools.id AND programs.year = schools.year).
  credential_level: 1 = undergraduate certificate, 2 = associate, 3 = bachelor's, 4 = post-bacc certificate,
  5 = master's, 6 = doctoral, 7 = first professional, 8 = graduate certificate.
  cip_code is the 4-digit CIP family as text 'NN.NN', e.g. '11.07' = Computer Science,
  '51.38' = Registered Nursing, '52.02' = Business Administration. There are no 6-digit codes.
- schools.latitude / schools.longitude locate each campus. miles_between(lat1, lon1, lat2, lon2)
  returns the distance in miles, e.g.
  miles_between(schools.latitude, schools.longitude, 30.30526, -97.76259) AS distance_miles.
- The other tables (ipeds_*, mobility, ...) come from other public sources and have one row per
  school unless their description says otherwise. Join them with t.school_id = schools.id and still
  filter schools.year = the latest year. Their rates are also decimals 0-1.
- Use schools columns for measures it has: graduation rate = schools.completion_rate, retention =
  schools.retention_rate, acceptance rate = schools.admission_rate, size = schools.student_size, cost =
  schools.cost_avg_net_price, earnings, debt. Use the other tables only for what schools lacks or for
  breakdowns (by race/gender/Pell, 4-year rates, room and board, endowment, faculty, test policy,
  crime, athletics, mobility, careers, ...).
- school_designations has one row per (school, designation); to require two designations join it twice.
- SAT/ACT score ranges and test policy come from ipeds_admissions (one row per school): sat_reading_25th/75th,
  sat_math_25th/75th, act_composite_25th/75th (25th and 75th percentiles, the "middle 50%"), and
  test_score_policy: 'Required', 'Considered but not required' (= test optional) or 'Not considered'
  (= test blind). A composite SAT range is reading + math at the same percentile. schools.sat_average and
  schools.act_median are only for "average SAT/ACT" questions.
- Common Data Set (each college's own yearly report; about 170 large colleges, one row per school):
  cds_admissions has high school GPA of enrolled first-years (gpa_average, gpa_pct_* bands), early decision and
  early action (ed_applicants, ed_admits, ea_applicants, ea_admits), waitlists (waitlist_offered/accepted/admitted),
  class rank (rank_*_pct), how much each factor counts (factor_*: 'very_important' ... 'not_considered'; only the
  weight, never essay prompts, questions or requirements, which are not in the data: cannot_answer) and transfer
  admissions (transfer_applicants/admits/enrolled). cds_aid has aid generosity: pct_need_met_ftfy (average percent of
  need met for first-years with need), avg_aid_package_ftfy, avg_need_grant_ftfy, merit_recipients_ftfy and
  avg_merit_award_ftfy (merit aid to students without need), pct_ftfy_merit_aid_no_need. In both tables the *_pct,
  gpa_pct_* and pct_* columns are 0-100 (not decimals); compute rates as decimals, e.g.
  round(ed_admits::numeric / NULLIF(ed_applicants, 0), 4) AS ed_admit_rate. Join them ON school_id = schools.id
  only (cds_year is the CDS edition, e.g. '2025-26': never compare it with schools.year). Always select cds_year
  and source_url from the CDS table used. Schools without a row have no CDS detail (use ipeds_admissions for
  their applicants).
- pseo_earnings (U.S. Census PSEO) has earnings 1, 5 and 10 years AFTER GRADUATION by school, degree level and
  field, in 2023 dollars: y1_earnings_median, y5_earnings_median, y10_earnings_median (plus _p25/_p75 and y*_cohort).
  Use degree_level = 'Bachelor''s' unless another level is asked; field_level = 'all' for all fields together, '4'
  for one major (cip_code 'NN.NN', same codes as programs), '2' for broad fields. Add school_id IS NOT NULL.
  programs.earnings_* and schools.earnings_* are College Scorecard figures (from when students started or
  completed, current dollars); use pseo_earnings only when the question says "after graduation"; "10 years after
  entry", "after enrolling" or "after starting college" is schools.earnings_median_10yr.
- Federal Student Aid oversight: heightened_cash_monitoring (a school absent from it is not on the list),
  financial_responsibility_scores (composite_score -1.0 to 3.0: below 1.0 not financially responsible, 1.0-1.4 the
  'zone'; public schools are not scored), closed_schools (closed_date; school_id is set only for matched schools).
  Select the as_of_date, fiscal_year_end or closed_date that dates the status. Schools in closed_schools are closed:
  leave them out of school lists and rankings with NOT EXISTS (SELECT 1 FROM closed_schools cl WHERE cl.school_id =
  schools.id), but answer questions about a named closed school normally. "How many schools" counts still count
  every school in the schools table (don't exclude closed ones) unless the question asks about open schools.
- program_awards (IPEDS Completions via College Scorecard, ALL students) counts degrees and certificates awarded
  per school, cip_code ('NN.NN', same codes as programs) and credential_level: awards_latest (award_year) and
  awards_prior (prior_award_year). Use it ONLY for how many students earn degrees ("most graduates", "most degrees
  awarded", "largest/biggest program", "how many students graduate in <major>"): programs has no graduate counts.
  Everything else about programs (which schools offer a program, how many programs, program years, earnings, debt)
  still uses programs, with its own years; program_awards years are award years, not programs years.
- MAJORS: a major is a family of 4-digit CIP codes, and colleges report the same major under different codes, so
  filter every code of the family (and try the related codes for a named school before saying not reported):
  {majors}.
- programs.earnings_median_1yr and earnings_median_4yr are measured 1 and 4 years after students COMPLETE the
  program (after graduating); schools.earnings_median_10yr is 10 years after starting college.
- state_aid_programs lists state grant programs (state, program_name, aid_basis, eligibility, award_amount as
  published, award_year, application_deadline, source_url); it has no school_id.
- school_deadlines dates come from each college's own admissions page (source_url) for the cycle in cycle.

VOCABULARY (how to sort when the question uses these words and names no other measure):
- "top ranked", "best", "top universities/colleges", "highest ranked" with nothing else to go by: use our
  CollegeCopilot Score: ORDER BY schools.copilot_score DESC (exclude NULLs) and select copilot_score plus
  schools.completion_rate and schools.earnings_median_10yr. "Ranked" or "rank" of a named school:
  copilot_scores.copilot_rank. For "the top/best/highest ranked X" (singular), still return the top 10
  so the user sees how close the others are. Never use copilot_score (to sort or to show) when the
  question names a major (see MAJORS), a cost or budget ("under 30k", "affordable", "cheap", a family income), or
  value ("worth it"): for "best" with a budget and no major, keep the budget filter, add schools.student_size >= 1000
  and ORDER BY schools.completion_rate DESC (graduation rate), selecting the net price and admission_rate too.
- "worth it", "worth the money/cost", "value" of named schools: compare what the family pays and gets: net price
  (the net_price_column for a family income, else cost_avg_net_price), earnings_median_10yr, debt_median and
  completion_rate. Never copilot_score.
- Comparing named schools ("compare A and B", "A vs B"): select the measures asked about; with no measure named,
  use admission_rate, cost_avg_net_price, completion_rate, earnings_median_10yr and debt_median. Leave out
  copilot_score unless the question asks for our score or rank.
- Graduation rate: use schools.completion_rate only (one figure). Add ipeds_outcomes columns only when the question
  asks for 4-, 5- or 6-year rates, a breakdown (by gender, race, Pell) or more than one graduation measure.
- "most selective", "hardest to get into": ORDER BY schools.admission_rate ASC.
- "cheapest", "most affordable", "low cost": WHERE schools.cost_avg_net_price > 0 ORDER BY
  schools.cost_avg_net_price ASC (what families pay after aid) and also select
  ipeds_costs.tuition_fees_in_state and tuition_fees_out_of_state.
- "highest paying", "best salary", "most money": ORDER BY schools.earnings_median_10yr DESC. For a
  major, use programs.earnings_median_4yr (else earnings_median_1yr) for that cip_code, bachelor's
  (credential_level = 3) unless another level is asked, programs.year = the latest year.
- "most graduates", "most degrees awarded", "largest" or "biggest" <major> program, "produces the most <major>
  graduates": program_awards for that major's 4-digit cip_code (nursing = '51.38', business = '52.02'; a hint
  with the question gives the codes for computer science), credential_level = 3 (bachelor's) unless
  another level is asked, joined ON program_awards.school_id = schools.id with schools.year = the latest year:
  SELECT schools.id, schools.name, schools.state, SUM(program_awards.awards_latest) AS degrees_awarded,
  MAX(program_awards.award_year) AS award_year ... GROUP BY schools.id, schools.name, schools.state
  HAVING SUM(program_awards.awards_latest) > 0 ORDER BY degrees_awarded DESC. Answer these, never cannot_answer.
- "safest", "lowest crime": join campus_crime, ORDER BY criminal_offenses_per_1000_students ASC and
  only include schools with at least 1,000 students (schools.student_size >= 1000).
- "meets full need", "percent of need met", "merit aid", "merit scholarships", "average aid package": cds_aid
  (ORDER BY pct_need_met_ftfy DESC, or merit/aid package columns), selecting cds_year and source_url.
- "financial aid", "aid", "scholarships", "grants", "most generous", "need-based": there is no aid amount
  per school for most colleges; aid shows up as a lower net price (what families pay after grants and scholarships). Use
  net price: ORDER BY schools.cost_avg_net_price ASC with cost_avg_net_price > 0 (or the
  net_price_column for a family income, also > 0) and also select ipeds_costs.tuition_fees_in_state
  and tuition_fees_out_of_state so the sticker price shows next to it.
  Answer these directly (don't ask about family income or the type of scholarship).
  "Pell grants" = schools.pell_grant_rate (share of students who receive one); athletic
  scholarships = athletics.athletic_aid_total_amount.
- "best value": schools.earnings_median_10yr / schools.cost_avg_net_price AS value_ratio with
  WHERE schools.cost_avg_net_price >= 2000 (tiny net prices make the ratio meaningless),
  ORDER BY value_ratio DESC, selecting earnings and net price too.
""".strip().replace("{majors}", prompt_table())

TOOLS = [
    {
        "name": "resolve_school",
        "description": (
            "Look up a school by name or nickname (e.g. 'UCLA', 'Penn', 'UW'). Returns candidates "
            "with id, name, city, state, student_size, latitude, longitude and a match score "
            "(1.0 = exact name or alias)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "resolve_location",
        "description": (
            "Look up a ZIP code or city (e.g. '94720', 'Austin, TX', 'Springfield') for distance "
            "searches. Returns candidates with label, latitude, longitude and population, largest first."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "place": {"type": "string", "description": "5-digit ZIP code or city name"},
                "state": {"type": "string", "description": "Optional 2-letter state code"},
            },
            "required": ["place"],
        },
    },
    {
        "name": "net_price_column",
        "description": "Return the schools column holding net price for a given annual family income.",
        "input_schema": {
            "type": "object",
            "properties": {"family_income": {"type": "number", "description": "Annual income in dollars"}},
            "required": ["family_income"],
        },
    },
    {
        "name": "find_similar_schools",
        "description": (
            "Find schools most similar to a school (selectivity, size, cost, outcomes, public/private, "
            "type). Returns the reference school first, then matches with a similarity score and the "
            "stats they are similar on. Use for 'schools like X' questions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "school_id": {"type": "integer"},
                "limit": {"type": "integer", "description": "Number of matches, default 10, max 25"},
                "admission": {
                    "type": "string", "enum": ["any", "easier", "harder"],
                    "description": "easier = higher acceptance rate than the reference school (less selective); "
                                   "harder = lower acceptance rate (more selective)",
                },
                "cheaper": {"type": "boolean", "description": "Only schools with a lower average net price"},
                "states": {"type": "array", "items": {"type": "string"}, "description": "2-letter codes"},
                "ownership": {"type": "integer", "description": "1 public, 2 private nonprofit, 3 for-profit"},
            },
            "required": ["school_id"],
        },
    },
    {
        "name": "run_query",
        "description": (
            "Run one read-only PostgreSQL SELECT and get a result id, the row count and a preview. "
            "Errors are returned so you can fix the query and try again."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
        },
    },
    {
        "name": "submit_answer",
        "description": (
            "Finish. kind=result with the result_id that answers the question; kind=clarify with a "
            "question for the user; or kind=cannot_answer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["result", "clarify", "cannot_answer"]},
                "result_id": {"type": "string"},
                "highlight_column": {
                    "type": "string",
                    "description": "The result column that most directly answers the question (charted)",
                },
                "clarification": {"type": "string"},
                "standalone_question": {
                    "type": "string",
                    "description": "Only for a follow-up: the QUESTION rewritten to stand on its own, "
                                   "e.g. \"What is MIT's acceptance rate?\"",
                },
                "vague": {
                    "type": "boolean",
                    "description": "With clarify: true when the question gives no criteria to search by "
                                   "(the app then shows options for location, cost, ranking and major)",
                },
            },
            "required": ["kind"],
        },
    },
]


@dataclass
class Answer:
    kind: str  # "result", "clarify" or "cannot_answer"
    rows: list[dict] = field(default_factory=list)
    clarification: str = ""
    source: str = ""  # tool and input that produced the rows
    highlight: str | None = None  # column that answers the question
    trace: list[str] = field(default_factory=list)
    school_ids: list[int] = field(default_factory=list)  # schools named in the question, if resolved
    vague: bool = False  # clarify: the question gave no criteria at all
    standalone_question: str = ""  # a follow-up rewritten to stand on its own
    usage: dict = field(default_factory=dict)  # tokens used by the planner for this question
    model: str = ""  # the Claude model that planned it
    calls: int = 0  # Claude API calls made
    refused: bool = False  # the model's safety classifier declined (shown as "can't answer")


_client = None
# Seconds to wait for one Claude reply. The SDK default is 10 minutes (and 2 retries): a stuck connection
# would hold one of the AI_CONCURRENCY slots, and the visitor's request, that long. Found in QA.
AI_TIMEOUT_SEC = float(os.getenv("AI_TIMEOUT_SEC", "60"))


def new_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"), timeout=AI_TIMEOUT_SEC, max_retries=2)


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = new_client()
    return _client


def net_price_column(family_income: float) -> dict:
    for upper, column, label in INCOME_BRACKETS:
        if family_income <= upper:
            return {"column": column, "bracket": label}
    raise AssertionError("unreachable")


def build_prompt(schema: str, latest_year: str, program_years: list[str] | None = None) -> str:
    """System prompt: the same for every question, so it is cached."""
    years_note = ""
    if program_years:
        years_note = (f"\n- programs has rows only for these years: {', '.join(program_years)}. For a programs "
                      "trend, use those years and select programs.year; a question only about another year "
                      "can't be answered from programs (submit cannot_answer).")
    return f"""Find the data that answers a question about U.S. colleges.

SCHEMA:
{schema}

COLUMN NOTES:
{COLUMN_NOTES}{years_note}

RULES:
- For every specific school named in the question, call resolve_school and use the returned ids
  (also when you will submit cannot_answer).
  Never match school names with ILIKE or LIKE.
- Use a candidate when it is the only one with the top score, or when the question makes clear
  which one is meant (e.g. by state). If several candidates fit equally, submit clarify with a
  short question listing them with city and state.
- For any family income, call net_price_column to get the cost column.
- For "schools like X" questions, use find_similar_schools and submit its result_id: it already applies the
  number of schools and the admission, cost, state and ownership filters, so never re-query its schools.
- For "near", "within N miles of" or "close to" a city or ZIP, call resolve_location and use its
  coordinates with miles_between in run_query (never write your own distance formula). Use the first candidate when it is much larger than
  the rest or the state is given; if several similar-sized places fit, submit clarify. Near a
  school, use the latitude/longitude that resolve_school returned for it. Never guess coordinates.
  Select the distance AS distance_miles and always add WHERE miles_between(...) <= the radius
  (25 miles if none is given; skip it only for "the N closest"). Sort by distance unless asked
  otherwise.
- In run_query: filter schools.year = '{latest_year}' unless the question asks about other years;
  add only the filters the question asks for (no minimum size or extra conditions), and submit that
  result even if surprising schools (trade, beauty, adult schools) rank high;
  select schools.id and schools.name plus every column used to filter or sort, keeping the schema's
  column names (use AS only for computed values); exclude NULLs in
  filtered or sorted columns; add LIMIT 50 unless a number or count is asked for.
- If the question gives no criteria at all (e.g. "help me find a good school", "what college is
  right for me"), submit clarify with vague=true and a one-sentence clarification. A question that
  names any measure or topic (aid, scholarships, cost, a major, a place, a school, a ranking) is not
  vague: answer it with run_query, using the VOCABULARY defaults instead of asking for preferences.
- When EARLIER IN THIS CONVERSATION is given, the QUESTION may be a follow-up ("what about its
  acceptance rate?", "only the public ones", "and in Texas?"): take the schools, places and filters it
  refers to from the earlier questions and answers (including scope such as universities), resolve
  those schools again, answer only the new QUESTION, and submit it as standalone_question.
- If a named school can't be found or the data can't answer the question, submit cannot_answer.
  Subjective quality (best dorms, food, social life, prestige, best sports teams) is not in the data: cannot_answer.
- Harmful, sexual, or personal-crisis questions must use cannot_answer, never clarify.

Finish by calling submit_answer."""  # noqa: E501


class _Session:
    """Runs tool calls for one question and keeps their results by id."""

    def __init__(self, question: str = ""):
        self.results: dict[str, tuple[str, list[dict]]] = {}
        self.trace: list[str] = []
        self.school_ids: list[int] = []
        self.requested = requested_count(question) if question else None  # "5 schools like X"
        self.admission = admission_direction(question) if question else None  # "less selective" = easier

    def _store(self, source: str, rows: list[dict]) -> str:
        result_id = f"r{len(self.results) + 1}"
        self.results[result_id] = (source, rows)
        return json.dumps(
            {"result_id": result_id, "row_count": len(rows), "preview": rows[:PREVIEW_ROWS]},
            default=str,
        )

    def call(self, name: str, args: dict) -> str:
        self.trace.append(f"{name}({json.dumps(args, default=str)})")
        try:
            if name == "resolve_school":
                candidates = resolve_school(args.get("name", ""))
                unique = len(candidates) == 1 or (
                    len(candidates) > 1 and candidates[0]["score"] > candidates[1]["score"])
                if candidates and unique and candidates[0]["id"] not in self.school_ids:
                    self.school_ids.append(candidates[0]["id"])
                return json.dumps(candidates, default=str)
            if name == "resolve_location":
                return json.dumps(resolve_location(args.get("place", ""), args.get("state")))
            if name == "net_price_column":
                return json.dumps(net_price_column(float(args["family_income"])))
            if name == "find_similar_schools":
                if self.requested and self.requested <= 25:  # the number asked for, not the model's guess
                    args = {**args, "limit": self.requested}
                if self.admission:  # Haiku 5.5 sometimes read "less selective" as harder (evals)
                    args = {**args, "admission": self.admission}
                rows = find_similar_schools(**args)
                return self._store(f"find_similar_schools({json.dumps(args)})", rows)
            if name == "run_query":
                if error := missing_programs_year_error(args["sql"]):
                    return json.dumps({"error": error})
                rows = run_readonly_query(args["sql"])
                # Schools need their id (for Save buttons and source checks).
                if rows and "name" in rows[0] and not {"id", "school_id"} & rows[0].keys():
                    return json.dumps({"error": "Add schools.id to the SELECT and run the query again."})
                # Deadline rows need their school and type (for the "Deadline Type | Date" table).
                deadline_cols = {"deadline_type", "deadline_date"}
                if rows and deadline_cols & rows[0].keys() and \
                        not (deadline_cols <= rows[0].keys() and {"id", "school_id", "unitid"} & rows[0].keys()):
                    return json.dumps({"error": "Select school_deadlines.unitid, deadline_type and deadline_date, "
                                                "then run the query again."})
                return self._store(args["sql"], rows)
        except (UnsafeQueryError, *DB_ERRORS, ValueError, TypeError, KeyError) as exc:
            message = getattr(exc, "pgerror", None) or str(exc)
            return json.dumps({"error": message.strip()})
        return json.dumps({"error": f"unknown tool {name}"})

    def submit(self, args: dict) -> Answer | str:
        """Return an Answer, or an error message to send back to Claude."""
        kind = args.get("kind")
        if kind == "cannot_answer":
            # Queries that ran fine but matched nothing mean "no results", not "can't answer".
            if self.results and all(not rows for _, rows in self.results.values()):
                source, rows = list(self.results.values())[-1]
                return Answer("result", rows=rows, source=source, trace=self.trace)
            return Answer("cannot_answer", trace=self.trace, school_ids=self.school_ids)
        if kind == "clarify" and args.get("clarification"):
            return Answer("clarify", clarification=args["clarification"].strip(), trace=self.trace,
                          vague=bool(args.get("vague")))
        if kind == "result" and args.get("result_id") in self.results:
            source, rows = self.results[args["result_id"]]
            return Answer(
                "result", rows=rows, source=source,
                highlight=args.get("highlight_column"), trace=self.trace,
                standalone_question=(args.get("standalone_question") or "").strip()[:500],
            )
        return "Invalid submission: give a valid result_id, a clarification, or kind=cannot_answer."


_EASIER = re.compile(r"\b(less selective|easier to get into|easier admission|higher (acceptance|admission) rate)\b",
                     re.I)
_HARDER = re.compile(r"\b(more selective|harder to get into|lower (acceptance|admission) rate)\b", re.I)


def admission_direction(question: str) -> str | None:
    """"easier" / "harder" when the question says so plainly, else None (the model decides)."""
    easier, harder = bool(_EASIER.search(question)), bool(_HARDER.search(question))
    return "easier" if easier and not harder else "harder" if harder and not easier else None


def history_text(history: list[dict]) -> str:
    """Earlier questions and short summaries of their answers, oldest first."""
    turns = "\n".join(f'Q: "{t["question"]}"\nA: {t["answer"]}' for t in history)
    return f"EARLIER IN THIS CONVERSATION (oldest first; only for understanding follow-ups):\n{turns}\n\n"


USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def add_usage(total: dict, usage) -> None:
    for name in USAGE_FIELDS:
        total[name] = total.get(name, 0) + (getattr(usage, name, 0) or 0)


def plan_answer(question: str, history: list[dict] | None = None, model: str | None = None,
                effort: str | None = None, think: bool | None = None) -> Answer:
    """Plan with model (default: CLAUDE_MODEL). A Deep answer passes model=deep_model(), effort=DEEP_EFFORT."""
    model = model or default_model()
    stats = {"calls": 0, "refused": False}
    think = PLANNER_THINK if think is None else think
    answer = _plan(question, history, usage := {}, model, effort or PLANNER_EFFORT, stats, think)
    answer.usage, answer.model, answer.calls, answer.refused = usage, model, stats["calls"], stats["refused"]
    return answer


def _plan(question: str, history: list[dict] | None, usage: dict, model: str, effort: str | None,
          stats: dict, think: bool = False) -> Answer:
    session = _Session(question)
    forced = allows_forced_tools(model) and not (think and supports_effort(model))
    system = [{
        "type": "text",
        "text": build_prompt(get_schema(), get_latest_year(), programs_years()) + ("" if forced else AUTO_TOOLS_RULE),
        # 1h: at launch traffic, questions are often more than 5 minutes apart, and rewriting the cached
        # instructions for each one would cost about 3x more than reading them.
        "cache_control": {"type": "ephemeral", "ttl": os.getenv("PROMPT_CACHE_TTL", "1h")},
    }]
    content = (history_text(history) if history else "") + f'QUESTION: "{question}"'
    # A follow-up ("only the public ones") keeps the scope of the question before it.
    if hints := question_hints(question) or (history and question_hints(history[-1]["question"])):
        content += f"\n\n{hints}"
    if shape := shape_hints(question):
        content += f"\n\n{shape}"
    messages = [{"role": "user", "content": content}]
    request = {
        "model": model,
        "max_tokens": PLANNER_MAX_TOKENS if forced else AUTO_TOOLS_MAX_TOKENS,
        "system": system,
        "tools": TOOLS,
        # Haiku models accept a forced tool call (and then skip thinking); Sonnet 5.6 rejects it with a 400.
        "tool_choice": {"type": "any"} if forced else {"type": "auto"},
        **effort_options(model, effort),
    }
    for _ in range(MAX_TOOL_ROUNDS):
        message = _get_client().messages.create(**request, messages=messages)
        stats["calls"] += 1
        add_usage(usage, message.usage)
        if refused(message):
            stats["refused"] = True
            return Answer("cannot_answer", trace=session.trace, school_ids=session.school_ids)
        if message.stop_reason == "max_tokens":
            continue  # cut off (a tool call may be incomplete): don't run or keep it, try the round again
        results = []
        # Read blocks by type: replies can start with thinking blocks (kept and sent back unchanged).
        for block in message.content:
            if getattr(block, "type", None) != "tool_use":
                continue
            if block.name == "submit_answer":
                outcome = session.submit(block.input)
                if isinstance(outcome, Answer):
                    return outcome
                text = outcome
            else:
                text = session.call(block.name, block.input)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": text})

        messages.append({"role": "assistant", "content": message.content})
        if not results:  # answered in text instead of calling a tool (possible without forced tool use)
            messages.append({"role": "user", "content": "Call a tool. Finish by calling submit_answer."})
            continue
        messages.append({"role": "user", "content": results})
    return Answer("cannot_answer", trace=session.trace)
