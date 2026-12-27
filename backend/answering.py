"""
Answer one question: plan with Claude over the database tools, apply the guardrails, build the
display blocks and write the short summary.

Shared by the FastAPI app (main.py) and the Streamlit demo (streamlit_app.py); it has no web
framework, billing or account dependencies.
"""

import json
import logging
import re
from datetime import date

import anthropic
from pydantic import BaseModel

from database import MAX_ROWS, execute_sql, get_data_sources, get_latest_year
from guardrails import (QUESTION_WORDS, QUICK_REPLIES, VAGUE_MESSAGE, aid_note, check_answer, ranking_basis,
                        schools_named_in)
from claude_models import default_model, effort_options, refused, response_text
from planner import add_usage, new_client, plan_answer
from presentation import (HIDDEN_COLUMNS, TEXT_COLUMNS, attribution_problems, build_blocks, column_meta,
                          deadline_passed, format_value, today, unsupported_numbers)
from school_profile import school_basics

logger = logging.getLogger(__name__)

HISTORY_TURNS = 3  # earlier question/answer pairs sent to the planner for follow-ups
MEMORY_CHARS = 300  # an answer's summary is cut to about this length


class AskResponse(BaseModel):
    question: str
    kind: str  # "result", "clarify", "cannot_answer", "no_results", "limit" or "support"
    response: str  # short text answer (summary, clarifying question, or "I don't know")
    blocks: list[dict] = []
    notes: list[str] = []  # guardrail notes, e.g. what a "ranking" is ordered by
    source: str | None = None
    schools_considered: int = 0
    log_id: int | None = None  # for thumbs up/down
    vote_token: str | None = None  # sent back with a thumbs up/down to prove it's for this answer
    fallback: dict | None = None  # for "can't answer": what we do know, and questions we can answer
    usage: dict | None = None  # {"used", "limit", "plan"} for today's questions
    quick_replies: list[dict] = []  # [{"label", "question"}] buttons for vague questions
    memory: str | None = None  # short summary the chat sends back with follow-up questions
    source_links: list[dict] = []  # [{"label", "url"}]: each college's own file (CDS) or official page behind the rows
    link: dict | None = None  # {"label", "url"}: a page that answers better, e.g. the list builder


SUMMARY_SYSTEM_PROMPT = """You are CollegeCopilot. Write a one- or two-sentence summary that
answers the question from the data. Tables and charts showing the full data appear below it.

RULES:
- Use ONLY the data provided. Never add schools, numbers, or facts that are not in it.
- Copy numbers exactly from the data. Rates are decimals: show 0.2546 as 25.5% (one decimal).
  Show money as whole dollars ($45,000).
- Rows with role "reference" are the school the user asked about.
- The rows were already selected to match the question: when it asks which schools meet a condition,
  every row meets it, even if the condition's column is not shown.
- The rows are already in the answer's order: the first row is the top, best or cheapest result.
  Never call a different school the top one, and never use reputation or outside rankings.
- When comparing two numbers, say "up" or "higher" only if the later or named value is larger.
- Put the school's name right next to every number about it ("Yale's graduation rate is 96.0%"), and
  before calling a school the highest, lowest, cheapest or most selective, check every row for that
  column. With three or more schools, prefer one short clause per school.
- If values the question needs are null, say they are not reported, but only when that exact column is null.
  Common Data Set waitlists: waitlist_offered = offered a spot, waitlist_accepted = accepted a spot on the list,
  waitlist_admitted = admitted from the waitlist (came off it).
- Write a student-faculty ratio of 6 as "6 to 1".
- Write numbers as digits, counts too ("5 schools", never "five schools"). Never say "ranked", "#1" or
  "number one" (say "top by" the measure), and never say "starting salary".
  Earnings timing: earnings_median_10yr is measured 10 years after starting college. earnings_median_1yr and
  earnings_median_4yr (earnings for one field of study) are 1 and 4 years after graduating (completing the
  program): say "after graduating", never "after starting college". y1_, y5_ and y10_earnings columns are Census
  PSEO earnings 1, 5 and 10 years after graduation in 2023 dollars; say "after graduation" and "2023 dollars".
- Only state a percentage that is a value in the data, or A divided by B when you write "(A of B)" next to it;
  check the division. Keep each number's meaning from its column: pct_need_met_* is the AVERAGE share of need met
  for students with need, not the share of students whose need was fully met (that is need_fully_met_* of
  with_need_*). Never write "N times" unless it is the ratio of two values in the data.
- When the question compares 2 or 3 schools on a measure (cheaper, higher, which is better on X), say which one
  is lower or higher and by how much (the exact difference, e.g. "UMass Amherst is $7,712 a year cheaper").
- A net price for incomes over $110,000 is for that whole federal group: say "for families earning over
  $110,000".
- Rows with cds_year come from that college's own Common Data Set: give the year with the number (e.g. "in its
  2025-26 Common Data Set"). Their *_pct, gpa_pct_* and pct_* values are already percentages (45.2 means 45.2%).
  gpa_average is the average high school GPA of enrolled first-year students, not of everyone admitted.
- If the question asks about financial aid, scholarships or grants and the data has net price, explain
  the link in a short clause: net price is what students pay after financial aid, so a lower net price
  means more aid. Never call net price an aid amount.
- A row with "deadline_passed": true is a deadline that has already passed for this cycle: say so.
- TODAY is given with the question. A closed_date on or before TODAY means the school has already closed:
  say it closed on that date, never that it is open, "has not closed" or "scheduled to close".
- Write for families, in plain English. Never use database words: never say "row", "rows", "column", "table",
  "dataset", "record", "field", "null", "query", "SQL", "CIP code", "UNITID" or a column name with underscores.
  Say "schools", "results", "not reported" and "field of study" instead. Write dates in words ("August 31, 2026"),
  never as 2026-08-31. Never explain how the data stores a value
  ("shown as 0.9264 in the data"): give the number once, in its readable form.
- No advice, opinions, markdown, or lists."""

NO_ANSWER_MESSAGE = (
    "I don't know. That question can't be answered from the data I have "
    "(College Scorecard, IPEDS and other public sources)."
)
NO_ANSWER_FOR_SCHOOL = "I don't have data to answer that, but here's what I do know about {name}."
NO_ANSWER_CLOSEST = ("I couldn't find a college by that exact name in the federal data. The closest name I know is "
                     "{name}; here's what I know about it.")
GENERAL_SUGGESTIONS = [
    "Top 10 universities in California by graduation rate",
    "Which colleges have the highest economic mobility?",
    "What jobs can a computer science major get?",
    "Compare Harvard and Yale on cost and outcomes",
]
NO_RESULTS_MESSAGE = "I couldn't find data matching your question. Try rephrasing?"

_client = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = new_client()
    return _client


def capped_at(source: str | None, row_count: int) -> int | None:
    """The row limit a query stopped at when it returned exactly that many rows, so more schools may match.

    Found in QA: "Test-optional colleges in Ohio" ran with LIMIT 50, got 50 rows, and the summary said "Ohio has
    50 test-optional colleges" (the data has 57)."""
    limits = re.findall(r"\bLIMIT\s+(\d+)\b", source or "", re.IGNORECASE)
    if row_count > 1 and limits and row_count == int(limits[-1]):
        return row_count
    return row_count if row_count >= MAX_ROWS else None


def count_claim_problems(summary: str, question: str, capped: int | None) -> list[str]:
    """A capped list's size stated as if it were the total ("50 colleges"), unless the question asked for it."""
    if not capped or re.search(rf"\b{capped}\b", question):
        return []
    if re.search(rf"\b{capped}\b", summary):
        return [f"the list stops at {capped} rows, so {capped} is not how many schools match: don't give a total"]
    return []


# Columns that name or describe a row rather than measure it (never the "number" of a code-written summary).
_LABEL_COLUMNS = ("field_name", "program_name", "credential_name", "degree_level", "deadline_type", "cycle",
                  "monitoring_level", "program", "title", "occupation", "sport", "state_name")
FALLBACK_MEASURES = 3  # numbers per school in a code-written summary


def _measures(rows: list[dict], order_key: str | None = None) -> list[str]:
    """Columns worth stating, most relevant first: the sort column, then numbers present in the first row."""
    first = rows[0]
    keys = [k for k in first if k not in HIDDEN_COLUMNS and k not in TEXT_COLUMNS and k not in _LABEL_COLUMNS
            and not k.endswith(("_url", "_cohort")) and k not in ("role", "similarity", "name", "matched")]
    keys = [k for k in keys if any(r.get(k) is not None and not isinstance(r.get(k), (str, list)) for r in rows)]
    if order_key in keys:
        keys.remove(order_key)
        keys.insert(0, order_key)
    return keys


def _stat(row: dict, key: str) -> str | None:
    value = row.get(key)
    if value is None:
        return None
    label, fmt, _ = column_meta(key, value)
    label = re.sub(r"\b(\d{4}) (\d{2})\b", r"\1-\2", label)  # "tuition fees 2020 21" -> "2020-21"
    return f"{lower_first(label)} {format_value(value, fmt)}"


def lower_first(text: str) -> str:
    """Lowercase the first letter for use mid-sentence, but never an acronym or name: "GPA 3.75 and higher" stays
    (inspection M2: the fallback said "gPA 3.75 and higher"), "SAT math" stays, "Average net price" -> "average"."""
    first = text.split(" ", 1)[0]
    if len(first) > 1 and (sum(c.isupper() for c in first) > 1 or any(c.isdigit() for c in first)):
        return text
    return text[:1].lower() + text[1:]


# Labels that read as "the <label> is <value>" in a sentence ("the average high school GPA is 3.90").
_SENTENCE_LABEL_RE = re.compile(r"^(?:average|median|acceptance|graduation|retention|net price|total|in-state|"
                                r"out-of-state|tuition|room and board|early|federal|student loan|research|"
                                r"endowment|monthly|transfer rate|economic mobility)", re.IGNORECASE)


def _one_row_summary(row: dict, school: str | None, measures: list[str]) -> str:
    """One result as sentences: "At X, the average high school GPA is 3.90. Also: GPA 3.75 and higher 93.9%."
    (inspection M2: the old one-line dump read "gPA 3.75 and higher")."""
    label = _row_label(row)
    who = f"{school}{f' ({label})' if label else ''}" if school else label
    stats = [k for k in measures[:FALLBACK_MEASURES] if row.get(k) is not None]
    if not stats:
        return f"Here is what the data shows for {who or 'this result'}."
    first, rest = stats[0], stats[1:]
    first_label, fmt, _ = column_meta(first, row.get(first))
    first_label = re.sub(r"\b(\d{4}) (\d{2})\b", r"\1-\2", first_label)
    value = format_value(row[first], fmt)
    if _SENTENCE_LABEL_RE.match(first_label):
        lead = f"At {who}, the {lower_first(first_label)} is {value}." if who else \
            f"The {lower_first(first_label)} is {value}."
    else:
        lead = f"{who or 'In the data'}: {lower_first(first_label)} {value}."
    if not rest:
        return lead
    return f"{lead} Also: {'; '.join(s for k in rest if (s := _stat(row, k)))}."


def _row_label(row: dict) -> str | None:
    return next((str(row[k]) for k in _LABEL_COLUMNS if isinstance(row.get(k), str) and row[k].strip()), None)


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _asked_first(measures: list[str], rows: list[dict], question: str) -> list[str]:
    """Measures the question names ("graduation rate") before the others, so the fallback answers it first."""
    words = set(re.findall(r"[a-z]{5,}", question.lower()))
    if not words:
        return measures
    named = [k for k in measures
             if words & set(re.findall(r"[a-z]{5,}", column_meta(k, rows[0].get(k))[0].lower()))]
    return named + [k for k in measures if k not in named]


def fallback_summary(rows: list[dict], capped: int | None = None, order: str | None = None,
                     question: str = "") -> str:
    """A plain summary written in code when the AI summary can't be shown: every number is copied from the rows
    and formatted the way the table shows it, so it is always grounded (QA v3: bare "Found 6 results.")."""
    if not rows:
        return NO_RESULTS_MESSAGE
    reference = next((r for r in rows if r.get("role") == "reference"), None)
    if reference:
        others = [str(r["name"]) for r in rows if r is not reference and r.get("name")]
        if not others:
            return f"No similar schools found for {reference.get('name')}."
        return f"{len(others)} schools similar to {reference.get('name')}, starting with {_join(others[:3])}."
    order_key = next((k for k in rows[0] if order and column_meta(k)[0].lower() == order), None)
    measures = _measures(rows, order_key)
    if not order_key:
        measures = _asked_first(measures, rows, question)
    names = [r.get("name") for r in rows]
    schools = list(dict.fromkeys(str(n) for n in names if n))
    if len(schools) <= 1 and (schools or len(rows) == 1):
        school = schools[0] if schools else None
        if len(rows) == 1:
            return _one_row_summary(rows[0], school, measures)
        # One school, several rows (majors, degree levels, deadlines, years): the first measure per row.
        key = measures[0] if measures else None
        parts = [f"{_row_label(r) or r.get('year') or 'one result'}: {_stat(r, key)}" for r in rows[:3]
                 if key and _stat(r, key)]
        more = f" ({len(rows) - 3} more below)" if len(rows) > 3 else ""
        if parts:
            return f"For {school or 'this school'}, {'; '.join(parts)}{more}."
        return f"Here is what the data shows for {school or 'this school'}: {len(rows)} results below."
    # Several schools: the first three in the answer's order, with the measure it is sorted by.
    key = order_key or (measures[0] if measures else None)
    parts = []
    for row in rows[:3]:
        who = row.get("name") or _row_label(row) or "One result"
        value = row.get(key) if key else None
        shown = None if not key else "not reported" if value is None else \
            format_value(value, column_meta(key, value)[1])
        parts.append(f"{who} ({shown})" if shown else str(who))
    label = column_meta(key, rows[0].get(key))[0] if key else None
    # The measure's name once, in the lead; each school with its own value.
    lead = (f"In order of {order}: " if order else f"{label}: " if label else "")
    tail = " These are examples, not every match." if capped else (
        f" {len(rows) - 3} more {'is' if len(rows) == 4 else 'are'} below." if len(rows) > 3 else "")
    return f"{lead}{_join(parts)}.{tail}"


def school_aliases(rows: list[dict]) -> dict[int, list[str]]:
    """Known nicknames of the schools in the rows (e.g. 'UCLA'), for the attribution check."""
    ids = list({r.get("id", r.get("school_id")) for r in rows} - {None})
    ids = [i for i in ids if isinstance(i, int)]
    if len(ids) < 2:
        return {}
    aliases: dict[int, list[str]] = {}
    for row in execute_sql("SELECT school_id, alias FROM school_aliases WHERE school_id = ANY(%s)", (ids,)):
        aliases.setdefault(row["school_id"], []).append(row["alias"])
    return aliases


# Database words a family shouldn't see in a summary (the data words in the prompt are for the model only).
_JARGON = re.compile(r"\b(?:rows?|columns?|null|nulls|dataset|datasets|SQL|quer(?:y|ies) results?|CIP(?: codes?)?|"
                     r"unitids?|fields? (?:is|are) (?:empty|missing)|in the database|[a-z]+_[a-z0-9_]+"
                     r"|(?:shown|stored|recorded) as [\w .]{0,40}? in the data"
                     r"|still listed in (?:the )?schools(?: table| data)?)\b",
                     re.IGNORECASE)
# Last resort if the rewrite still has one: a plain word in its place.
_PLAIN_WORDS = [
    (re.compile(r"\bCIP codes?\b", re.IGNORECASE), "field-of-study code"),
    (re.compile(r"\b(?:these|the) (\d+ )?rows\b", re.IGNORECASE), lambda m: f"these {m.group(1) or ''}results"),
    (re.compile(r"\brows\b", re.IGNORECASE), "results"),
    (re.compile(r"\brow\b", re.IGNORECASE), "result"),
    (re.compile(r"\bcolumns?\b", re.IGNORECASE), "measure"),
    (re.compile(r"\b(?:is|are) null\b", re.IGNORECASE), "is not reported"),
    (re.compile(r"\bnull\b", re.IGNORECASE), "not reported"),
    (re.compile(r"\bdataset\b", re.IGNORECASE), "data"),
    # closed_schools.still_listed_in_schools, paraphrased with the table name
    (re.compile(r"\bstill listed in (?:the )?schools(?: table| data)?\b", re.IGNORECASE),
     "still listed in federal college data"),
]


_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def readable_dates(text: str) -> str:
    """2026-08-31 -> August 31, 2026 (QA v3: answers showed database-style dates)."""
    def words(m: re.Match) -> str:
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return m.group(0)
        return f"{day:%B} {day.day}, {day.year}"
    return _ISO_DATE_RE.sub(words, text)


def jargon_problems(summary: str) -> list[str]:
    """Database words in a summary (rows, columns, null, CIP code, snake_case names...)."""
    found = sorted({m.group(0) for m in _JARGON.finditer(summary)})
    if not found:
        return []
    return [f"it uses database words ({', '.join(found)}): write in plain English for a family, say schools or "
            "results, not reported, field of study"]


def plain_english(text: str) -> str:
    """Swap the most common database words for plain ones (a safety net after the rewrite)."""
    for pattern, plain in _PLAIN_WORDS:
        text = pattern.sub(plain, text)
    return text


def summary_problems(summary: str, rows: list[dict], context: str, aliases: dict[int, list[str]]) -> list[str]:
    """Why a summary can't be shown: numbers not in the data, or credited to the wrong school."""
    bad = unsupported_numbers(summary, rows, context)
    if bad:
        return [f"numbers or claims not in the data: {', '.join(bad)}"]
    # A Common Data Set year ("2025-26 Common Data Set") is a source label the prompt asks for, not a value to
    # credit to one school: leave the rows' own CDS years out of the attribution check.
    years = {str(r["cds_year"]) for r in rows if r.get("cds_year")}
    checked = summary
    for year in years:
        checked = checked.replace(year, "")
    return attribution_problems(checked, rows, context, aliases)


_NOT_CLOSED_RE = re.compile(r"\b(?:not\s+(?:yet\s+)?closed|hasn'?t\s+(?:yet\s+)?closed"
                            r"|(?:scheduled|set|planning|plans)\s+to\s+close"
                            r"|will\s+close|is\s+(?:still\s+)?open|remains\s+open)\b", re.IGNORECASE)


def closure_problems(summary: str, rows: list[dict]) -> list[str]:
    """A school whose closed_date has passed must not be described as open or about to close."""
    def passed(value) -> bool:
        try:
            return date.fromisoformat(str(value)[:10]) <= today()
        except ValueError:
            return False
    if any(passed(r.get("closed_date")) for r in rows if r.get("closed_date")) and _NOT_CLOSED_RE.search(summary):
        return [f"the closed_date has already passed (today is {today().isoformat()}): the school has closed"]
    return []


def describe_sources(query: str) -> str:
    """Name the datasets behind an answer, based on the tables its query used."""
    sources = [f"U.S. Department of Education College Scorecard, {get_latest_year()} data"]
    for table in get_data_sources():
        if re.search(rf"\b{table['table_name']}\b", query):
            # "(2023-24 to 2026-27 (each school's latest))" read badly (inspection m11): no nested parentheses.
            year = re.sub(r"\s*\(([^()]*)\)", r", \1", str(table["data_year"] or "")).strip()
            source = f"{table['source']} ({year})" if year else table["source"]
            if source not in sources:
                sources.append(source)
    return "; ".join(sources)


def unique_rows(rows: list[dict]) -> list[dict]:
    """Drops exact repeats (e.g. a join with every year of schools when no year column is shown), keeping order."""
    seen, out = set(), []
    for row in rows:
        key = json.dumps(row, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


SUMMARY_MAX_TOKENS = 1500
SUMMARY_EFFORT = "low"


# Column names that read as something else to the summary writer (College Scorecard data dictionary).
WRITER_COLUMN_NAMES = {"avg_loan_amount": "median_debt_of_graduates"}


def _writer_row(row: dict) -> dict:
    return {WRITER_COLUMN_NAMES.get(key, key): value for key, value in row.items()}


def write_summary(question: str, rows: list[dict], context: str, order: str | None = None,
                  capped: int | None = None, stats: dict | None = None) -> str:
    """Claude's summary if every number in it is in the data and credited to the right school.

    A summary that fails is regenerated once with the problems listed; if that fails too, a plain
    summary written in code is shown instead.
    """
    order_line = (
        f"\n\nROW ORDER: the rows are ranked by {order}; row 1 is the top result. If the question asks "
        f"for the top, best or a ranking, name row 1 as the top by {order} (there is no official ranking)."
        if order and len(rows) > 1 else ""
    )
    if capped and not re.search(rf"\b{capped}\b", question):
        order_line += (f"\n\nLIST CUT: the query stopped at {capped} rows, so more schools may match. Never say how "
                       f"many schools match in total or call these \"{capped} schools\"; describe them as examples.")
    messages = [{
        "role": "user",
        "content": f'TODAY: {today().isoformat()}\nQUESTION: "{question}"{order_line}\n\nDATA ({len(rows)} rows):\n'
                   f"{json.dumps([_writer_row(r) for r in rows], default=str)}",
    }]
    aliases = school_aliases(rows)
    for attempt in range(2):
        model = default_model()
        # Newer models think first (counted in max_tokens), so the cap leaves room; low effort keeps it short.
        message = _get_client().messages.create(
            model=model, max_tokens=SUMMARY_MAX_TOKENS, system=SUMMARY_SYSTEM_PROMPT, messages=messages,
            **effort_options(model, SUMMARY_EFFORT))
        if stats is not None:
            stats["calls"] = stats.get("calls", 0) + 1
            add_usage(stats.setdefault("usage", {}), getattr(message, "usage", None))
        if refused(message):
            if stats is not None:
                stats["refused"] = True
            break
        # Keep only the first paragraph: the data is shown below, so a table or list is redundant.
        summary = response_text(message).split("\n\n")[0].strip()
        factual = (["no summary text"] if not summary else []) or count_claim_problems(summary, question, capped) or \
            closure_problems(summary, rows) or \
            summary_problems(summary, rows, f"{question} {context}", aliases)
        problems = factual or jargon_problems(summary)
        if not problems:
            if stats is not None:
                stats["outcome"] = "passed_first" if attempt == 0 else "passed_retry"
            return readable_dates(summary)
        if not factual and attempt == 1 and not jargon_problems(plain := plain_english(summary)):
            if stats is not None:  # right numbers, one database word left: swap the word rather than drop it
                stats["outcome"] = "passed_plain"
            return readable_dates(plain)
        logger.warning("Summary rejected (attempt %d): %s | %s", attempt + 1, problems, summary)
        messages += [{"role": "assistant", "content": summary},
                     {"role": "user", "content": "That summary has errors: " + "; ".join(problems)
                      + ". Rewrite it from the data, naming the school next to each number."}]
    if stats is not None:
        stats["outcome"] = "fallback"
    return fallback_summary(rows, capped, order, question)



SUMMARY_ROW_LIMIT = 100
CDS_TABLES = ("cds_admissions", "cds_aid")
MAX_SOURCE_LINKS = 12
PSEO_NOTE = ("PSEO earnings are for graduates, measured 1, 5 and 10 years after graduation, in 2023 dollars "
             "(U.S. Census Bureau).")
CDS_NOTE = ("Common Data Set figures are each college's own report for the year shown; colleges publish a new one "
            "each year.")


def _row_school_id(row: dict):
    value = row.get("id", row.get("school_id", row.get("unitid")))
    return value if isinstance(value, int) else None


def with_cds_sources(rows: list[dict], sql: str | None) -> list[dict]:
    """Common Data Set answers always carry each school's CDS year and the college's own file, even when the
    query did not select them (code adds them, so no CDS number is shown without its source and year)."""
    used = [t for t in CDS_TABLES if re.search(rf"\b{t}\b", sql or "")]
    if not used or not rows or all(r.get("cds_year") and r.get("source_url") for r in rows):
        return rows
    ids = [i for i in {_row_school_id(r) for r in rows} if i is not None]
    if not ids:
        return rows
    meta = {r["school_id"]: r for r in execute_sql(
        f"SELECT school_id, cds_year, source_url FROM {used[0]} WHERE school_id = ANY(%s)", (ids,))}
    out = []
    for row in rows:
        found = meta.get(_row_school_id(row), {})
        out.append({**row, "cds_year": row.get("cds_year") or found.get("cds_year"),
                    "source_url": row.get("source_url") or found.get("source_url")})
    return out


def source_links(rows: list[dict]) -> list[dict]:
    """Links to the official file or page behind each row (a college's CDS file, a state agency page)."""
    links, seen = [], set()
    for row in rows:
        url = row.get("source_url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        who = row.get("name") or row.get("program_name") or row.get("state") or "Source"
        label = f"{who}: Common Data Set {row['cds_year']}" if row.get("cds_year") else f"{who}: official page"
        links.append({"label": str(label), "url": url})
        if len(links) >= MAX_SOURCE_LINKS:
            break
    return links


def source_notes(sql: str | None, rows: list[dict]) -> list[str]:
    notes = []
    first = rows[0] if rows else {}
    if re.search(r"\bpseo_earnings\b", sql or "") and any(re.match(r"y(1|5|10)_", k) for k in first):
        notes.append(PSEO_NOTE)
    if any(r.get("cds_year") for r in rows):
        notes.append(CDS_NOTE)
    return notes


def _named_alone(question: str, name: str) -> bool:
    """False when the school's name sits inside a longer proper name in the question ("Northbridge Polytechnic
    University of Vermont" holds "University of Vermont"), so the answer doesn't pass one off as the other."""
    match = re.search(re.escape(name), question, re.IGNORECASE)
    if not match:
        return True  # named by a nickname, or found by the planner
    before = question[:match.start()].split()
    if len(before) < 2:
        return True  # the name starts the question (or follows its first word)
    word = before[-1].strip("\"'(")
    return not (word[:1].isupper() and word.lower() not in QUESTION_WORDS)


def cannot_answer_response(question: str, school_ids: list[int]) -> AskResponse:
    """'I don't know', plus what we do know about the school and questions we can answer."""
    school = school_basics(school_ids[:1])
    if not school:
        return AskResponse(question=question, kind="cannot_answer", response=NO_ANSWER_MESSAGE,
                           fallback={"school": None, "suggestions": GENERAL_SUGGESTIONS})
    name = school[0]["name"]
    message = NO_ANSWER_FOR_SCHOOL if _named_alone(question, name) else NO_ANSWER_CLOSEST
    suggestions = [
        f"What is the graduation rate at {name}?",
        f"How much does {name} cost for a family making $75,000?",
        f"Find 5 schools similar to {name}",
        f"Show me campus crime at {name}",
    ]
    return AskResponse(question=question, kind="cannot_answer", response=message.format(name=name),
                       fallback={"school": school[0], "suggestions": suggestions})


def with_school_names(rows: list[dict]) -> list[dict]:
    """Add the school name to rows that only carry its id (e.g. deadline rows keyed by unitid)."""
    ids = {r.get("unitid", r.get("school_id")) for r in rows if not r.get("name")} - {None}
    ids = [i for i in ids if isinstance(i, int)]
    if not ids:
        return rows
    names = {r["id"]: r["name"] for r in execute_sql("SELECT id, name FROM schools WHERE id = ANY(%s)", (ids,))}
    return [{**r, "name": names.get(r.get("unitid", r.get("school_id")))} if not r.get("name") else r
            for r in rows]


def with_deadline_cycle(rows: list[dict]) -> list[dict]:
    """Add the admissions cycle (e.g. 'Fall 2027') to deadline rows that don't carry it."""
    ids = {r.get("unitid", r.get("school_id", r.get("id"))) for r in rows
           if "deadline_date" in r and not r.get("cycle")} - {None}
    ids = [i for i in ids if isinstance(i, int)]
    if not ids:
        return rows
    cycles = {r["unitid"]: r["cycle"] for r in execute_sql(
        "SELECT unitid, max(cycle) AS cycle FROM school_deadlines WHERE unitid = ANY(%s) GROUP BY unitid", (ids,))}
    return [{**r, "cycle": cycles.get(r.get("unitid", r.get("school_id", r.get("id"))))}
            if "deadline_date" in r and not r.get("cycle") else r for r in rows]


def vague_response(question: str) -> AskResponse:
    return AskResponse(question=question, kind="clarify", response=VAGUE_MESSAGE, quick_replies=QUICK_REPLIES)


def memory_of(response: AskResponse, rows: list[dict]) -> str:
    """A short version of an answer for follow-up questions: its summary and the schools it showed."""
    text = response.response
    if len(text) > MEMORY_CHARS:
        text = text[:MEMORY_CHARS].rsplit(" ", 1)[0] + "..."
    names = list(dict.fromkeys(str(r["name"]) for r in rows if r.get("name")))
    if response.fallback and response.fallback.get("school"):
        names = names or [response.fallback["school"]["name"]]
    if names:
        more = f" and {len(names) - 5} more" if len(names) > 5 else ""
        text += f" Schools shown: {', '.join(names[:5])}{more}."
    return text


def answer_question(question: str, history: list[dict] | None = None, summary_stats: dict | None = None,
                    plan=None) -> tuple[AskResponse, list[dict], str]:
    """The answer, the rows behind it, and the SQL or tool call that produced them.

    plan: an Answer already planned (the evals reuse theirs); summary_stats collects the summary's guardrail outcome.
    """
    answer = plan or plan_answer(question, history)
    if summary_stats is not None:  # the planner's tokens too, for the cost ledger
        summary_stats["plan_usage"], summary_stats["model"] = dict(answer.usage or {}), answer.model
    logger.info("Plan: kind=%s, %d tool calls", answer.kind, len(answer.trace))  # not the trace: it quotes the question
    trace = "\n".join(answer.trace)
    if answer.kind == "cannot_answer":
        school_ids = answer.school_ids or schools_named_in(question)
        return cannot_answer_response(question, school_ids), [], trace
    if answer.kind == "clarify":
        if answer.vague:
            return vague_response(question), [], trace
        return AskResponse(question=question, kind="clarify", response=plain_english(answer.clarification)), [], trace

    asked = answer.standalone_question or question  # what a follow-up means on its own
    rows, notes = check_answer(asked, answer.rows, answer.source)
    capped = capped_at(answer.source, len(rows))
    rows = unique_rows(rows)
    rows = with_cds_sources(with_deadline_cycle(with_school_names(rows[:SUMMARY_ROW_LIMIT])), answer.source)
    logger.info("Results: %d rows", len(rows))
    if not rows:
        return AskResponse(question=question, kind="no_results", response=NO_RESULTS_MESSAGE), [], answer.source

    source = describe_sources(answer.source)
    # Only the question and the source line may supply numbers; the SQL (LIMIT 10, thresholds) may not.
    summary_rows = [{**r, "deadline_passed": deadline_passed(r["deadline_date"])} if r.get("deadline_date") else r
                    for r in rows]
    summary = write_summary(asked, summary_rows, source, ranking_basis(answer.source), capped, summary_stats)
    if note := aid_note(asked, rows, summary):
        notes.append(note)
    notes += source_notes(answer.source, rows)
    response = AskResponse(
        question=question,
        kind="result",
        response=summary,
        blocks=build_blocks(rows, answer.highlight),
        notes=notes,
        source=source,
        schools_considered=len(rows),
        source_links=source_links(rows),
    )
    return response, rows, answer.source
