# Application deadlines and state grant programs

Data engineer 3, December 2026. Two tables: `school_deadlines` (extended) and `state_aid_programs` (new).
Both are loaded into the local database only; the lead copies them to production after QA
(`scripts/copy_to_production.sh` copies every data table, these two included).

## 1. Application deadlines (`school_deadlines`)

### Coverage

| | Before | Now |
|---|---|---|
| Rows | 213 | 879 |
| Schools | 116 | 455 |
| Of the 1,500 four-year colleges with the most applicants | about 110 | 452 (30%) |
| Of the top 100 by applicants | | 85 |

Rows by type: regular 237, early action 232, rolling 151, early decision 127, early decision II 73,
priority 54, restrictive early action 6. 725 rows come from official pages read on 2026-12-26; 156
are earlier rows (Common App 2026-27 grid and admissions pages) that no newer official page contradicted.
Application fee is filled for 68 schools, a fee waiver sentence for 83.

**Why not 1,500.** All 1,500 sites were visited (about 10,600 page requests plus robots.txt checks; robots.txt
obeyed, one request per second per site). 512 schools had a page where the HTML parser found a deadline; both passes agreed on
at least one deadline for 375. The rest: admissions pages built by JavaScript (no dates in the HTML),
sites that block automated readers (HTTP 403, e.g. University of Michigan, UC Santa Cruz, NYU), robots.txt
refusals (UC Merced and 100+ pages), deadlines only in PDFs or images, or pages that simply do not state a
date. We chose to leave these schools empty rather than guess. A browser-based reader could raise
coverage later.

### How a deadline gets in (`scripts/collect_deadlines.py`)

1. **crawl / deepen**: from `schools.school_url` (.edu only) follow admissions and deadline links, up to 8
   pages per school, then a second look (deeper links, three common paths) where nothing was found. Client
   name: a generic research client. No cookies, forms or personal data are sent. Pages are saved and parsed
   as text only, never executed.
2. **pass 1, HTML parser** (`backend/deadline_extract.py`): finds deadline names (ED, ED II, EA, REA/SCEA,
   regular, priority, rolling) next to dates in sentences, label/date lines and tables (uses the table's
   "deadline" column, never "notification"); skips transfer, international, graduate, financial aid,
   scholarship, housing, notification, portfolio/audition and similar dates.
3. **pass 2, Claude API** (claude-opus-5-6, Batches API, low effort): reads the same page text, independently
   lists first-year Fall 2027 deadlines and must copy the exact sentence each comes from.
4. **merge**: a deadline is kept only if both passes give the same type and date on the same page **and** the
   Claude quote is found word for word in the page. Plausibility checks: date between Aug 1, 2026 and Jul
   31, 2027; ED/EA/REA between Oct 1 and Jan 15; ED II between Dec 1 and Feb 28; regular not before Nov 1;
   ED and REA not after the regular deadline; a date without a year is dropped when the page names another
   cycle (e.g. "Fall 2026", "2027-28"). Rolling rows never carry a date (a date next to "rolling" can mean
   when review starts or ends); the page sentence keeps it.
   Application fee: kept only when the parser and Claude find the same single amount ($10-$150) and the quote
   is on the page. Fee waiver note: a sentence quoted from the page.
5. **existing rows**: kept unless a newer official page gives another date for the same type. All changes are
   in `data/school_deadlines_changes.csv`: 56 confirmed (source updated to the official page), 7 added to
   schools that already had rows, 1 replaced (George Mason early action Nov 1 to Nov 15: the page says it was
   extended).

**Cost:** Claude API USD 3.41 in total (474 + 38 schools, plus a 9-school trial), budget was USD 15.

### Accuracy (hand check)

`scripts/collect_deadlines.py sample` style random sample (seed 2027) of 40 schools with official-page rows,
86 rows, each compared by hand with the text of the saved official page:

- 85 of 86 rows matched the page (type and date): 98.8%.
- 1 error: Simon's Rock "rolling admission after April 1" was stored as a rolling row dated April 1. Fixed for
  all schools by the rule above (rolling rows have no date; 10 rows changed).
- After the fix: 0 errors found in the sample. Missing deadlines (a page lists EA II but only EA I passed
  both checks) are more common than wrong ones: the method prefers leaving a row out.

### Audit fixes (data QA round 2, docs/data/AUDIT_ROUND2.md)

- Removed a Stonehill "Early Decision II, December 1" row: the sentence was a fee-waiver promotion; the page
  table gives ED Nov 15 and ED II Feb 1 (both kept).
- Cooper Union: the Dec 1 early decision row is the School of Architecture deadline, not ED II (Nov 1 is the
  School of Engineering); the notes now say so.
- Removed Eastern New Mexico "priority Aug 1, 2026": the page says "apply by Aug. 1 for fall", which for Fall
  2027 is Aug 1, 2027 (outside this cycle's window), not a date that has already passed.
- So 879 rows / 454 schools; the counts by type above are from before these fixes (early decision now 126,
  priority 53).
- Merge rule to fix before the next run: a second date of the same type from a different page is not a
  second round; and Aug dates "for fall" belong to the cycle year.

### Caveats

- 524 of 881 rows come from pages that do not write the year ("Early Action: November 1"); the year is
  inferred for the Fall 2027 cycle (Aug-Dec = 2026, Jan-Jul = 2027) and the note says so. Pages naming
  another cycle were excluded.
- Deadlines can change during the cycle (George Mason extended its EA). Always show "confirm on the school's
  site" (the app already does).
- Earlier rows (verification = earlier research) come from the Common App 2026-27 grid; they were kept because
  the task said to keep existing rows unless contradicted. New rows never use the Common App grid or any
  third-party list.
- One school name can map to two IPEDS ids (St. John's College, Annapolis and Santa Fe share one page).
- Rows are checked against the page as read on the check date, not against the school by phone or e-mail.

### Columns

| Column | Meaning |
|---|---|
| unitid | IPEDS UNITID (= schools.id) |
| deadline_type | early_decision, early_decision_2, early_action, restrictive_early_action, regular, rolling, priority |
| deadline_date | Last day to apply; NULL for rolling |
| notes | "Early Action II" when a second round, the quoted sentence ("Page says: ..."), and "year not written on the page" when inferred |
| source_url | The official page (older rows: the Common App grid) |
| cycle | Fall 2027 |
| application_fee | US dollars when the page states one amount; NULL = not reported |
| fee_waiver_note | Fee waiver sentence from the page; NULL = not reported |
| checked_on | Date the page was read (2026-12-26); NULL for older rows |
| verification | "official page; HTML parser and Claude agree" or "earlier research (Common App grid and admissions pages)" |

Existing columns are unchanged, so the planner, school pages and calendar export keep working.

### Refresh next cycle

```
W=/tmp/deadlines   # scratch folder outside the repo
python scripts/collect_deadlines.py crawl  --work $W
python scripts/collect_deadlines.py pass1  --work $W
python scripts/collect_deadlines.py deepen --work $W && python scripts/collect_deadlines.py pass1 --work $W
python scripts/collect_deadlines.py pass2  --work $W        # ANTHROPIC_API_KEY in .env (or --env-file)
python scripts/collect_deadlines.py merge  --work $W        # add --data-dir /tmp/x for a trial run
python backend/load_deadlines.py
```
Change `CYCLE`, `FIRST_DAY`/`LAST_DAY` and the cycle words in `backend/deadline_extract.py` first.

## 2. State grant programs (`state_aid_programs`)

23 programs in 17 states: the 15 most populous states (CA, TX, FL, NY, PA, IL, OH, GA, NC, MI, NJ, VA, WA,
AZ, TN) plus MA and LA. Sources: official state agency sites only (CSAC, THECB, HESC, Florida DOE OSFA,
GSFC, ISAC, PHEAA, HESAA, Ohio DHE, CFNC/NCSEAA, MI Student Aid, SCHEV, WSAC, Arizona Board of Regents,
Massachusetts OSFA, TSAC, LOSFA).

**Every number is quoted.** Each dollar amount, percentage and date in award_amount and application_deadline
must appear in award_quote or deadline_quote (the loader refuses the file otherwise), and
`scripts/verify_state_aid.py` downloads each official page (HTML or PDF) and checks that every quote is on it.
Result on 2026-12-26: **14 programs verified** (all quotes found): Cal Grant A and B, TEXAS Grant, NY TAP,
Excelsior, Bright Futures FAS and FMS, FSAG, GA HOPE and Zell Miller (hours only; the per-hour dollar table is
not machine-readable), NJ TAG, Next NC, Michigan Achievement Scholarship, Arizona Promise, MASSGrant Plus.

**9 programs have "Not reported" amounts and deadlines** because the official page blocks automated readers or
shows its content only with JavaScript: IL MAP, PA State Grant, OH OCOG, VA VTAG, VA Commonwealth Award/VGAP,
WA College Grant, TN HOPE, LA TOPS (the only readable LOSFA page is a rules page from 2000, not used). They keep
program name, agency, need/merit, a plain eligibility summary without numbers, and the official URL. A person
with a normal browser can fill these in a few minutes each; run the verify script afterwards.

Caveats: award years differ (2026-27 for TX, FL, NJ, MA; other pages state no year, so award_year says
"current page" with the check date). Some deadlines shown are for 2026-27 (MA June 30,
2026) because 2027-28 dates are not yet posted; NY TAP shows both (06/30/2027 for 2026-27, 06/30/2028 for 2027-28). Amounts are maximums or ranges as published, not what a given
student will get.

| Column | Meaning |
|---|---|
| state | Two-letter code |
| program_name, administering_agency | As named by the agency |
| aid_basis | need, merit, need and merit, or neither (residency-based) |
| eligibility | Plain-words summary |
| award_amount, award_year | As published; "Not reported" when the page could not be read |
| award_quote | Exact words from the page with the amounts (several separated by " \|\| ") |
| application_deadline, deadline_quote | Plain words and the exact words from the page |
| schools | Which colleges (in-state public, private, ...) |
| source_url, deadline_source_url | Official pages with the quotes |
| checked_on | 2026-12-26 |
| verification | Verify script result, or why amounts are not reported |

## Files

- `backend/deadline_extract.py` (pass 1 parser), `scripts/collect_deadlines.py` (crawl, passes, merge)
- `backend/load_deadlines.py`, `backend/load_state_aid.py` (loaders, registered in data_sources; both steps in
  `scripts/refresh_data.py`)
- `scripts/verify_state_aid.py`
- `data/school_deadlines.csv`, `data/school_deadlines_changes.csv`, `data/state_aid_programs.csv`
- `tests/test_deadlines_state_aid.py` (inline fixtures, no network)
