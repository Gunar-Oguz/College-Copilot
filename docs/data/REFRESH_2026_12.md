# Data refresh, December 2026 (branch `data-refresh`, from `data-audit-3`)

Follows docs/data/AUDIT_ROUND3.md. Official sources only: College Scorecard API (api.data.gov), NSF NCSES
(ncses.nsf.gov), FSA Partner Connect (fsapartners.ed.gov). Downloads went into new empty folders and were read as data.

## What was refreshed (local `postgresql:///collegecopilot`, 2026-12-27)

| Table | Before | After |
|---|---|---|
| `schools` (Scorecard, 2015-16..2024-25) | 2024-25 completion/earnings/debt from a pre-Oct-2026 release; 2023-24 median debt empty | reloaded from the October 15 2026 release (updated Nov 2): 62,720 rows (6,272 x 10 years); 2023-24 `avg_loan_amount` filled for 4,693 schools |
| `programs` (Scorecard field of study) | 1-year earnings and debt from the previous release | reloaded: 1,877,190 rows; 2024-25 = 215,613 (1-yr earnings 51,938, debt 37,101) |
| `research_spending` (NSF HERD) | FY2024, 671 rows | **FY2025**, 684 rows (675 match schools) |
| `closed_schools` (FSA) | report 2026-12-20, 23,128 | report 2026-12-27, 23,131 records |
| dependents | | `zip_codes`/coordinates (99.1% of school rows), `copilot_scores` (3,089), `accreditation` + `program_accreditation` (name fix applied, 0 names with history text), `docs/DATA_SOURCES.md` |

`program_awards` is not affected (already the October 2026 release; it does not read `schools`/`programs`).

Year labels are unchanged: the 2024-25 row is the API's `latest` view (net price/Pell from the 2025-26 file, i.e.
academic year 2024-25; earnings measured 2022-23), older rows use the year prefix (AUDIT_ROUND3 item 9).
`programs` 2023-24 stays empty on purpose: the API's 2023 field-of-study view has the same debt as `latest` and no
earnings, so loading it would repeat 2024-25 numbers under another year (`load_programs.programs_response_key`).
Note that the 2024-25 row's Pell share and net price now come from the newer file, so they changed too
(e.g. Drake Pell 0.2169 -> 0.2797).

Code: `backend/load_research.py` (`HERD_YEAR = 2025`, URL/file/labels derived from it), `backend/help_page.py`
(FY2025), `backend/load_programs.py` (docstring), tests `tests/test_data_refresh_2026_12.py`.

## Independent checks (own parsing and field mapping, not the loaders)

| Check | Reference | Result |
|---|---|---|
| `schools` 2024-25: 25 random schools + Berkeley x 7 fields (ADM_RATE, UGDS, MD_EARN_WNE_P10, MD_EARN_WNE_P6, GRAD_DEBT_MDN, PCTPELL, C150 pooled suppressed), two seeds | Most-Recent-Cohorts-Institution_11022026 (official download linked from collegescorecard.ed.gov/data) | 182/182 both times |
| `schools` 2023-24: 25 random schools x 4 fields (median debt, admission rate, Pell, size) | Scorecard API, own query | 100/100 |
| `programs` 2024-25: 25 random + the auditor's example x 3 fields (EARN_MDN_1YR, EARN_MDN_4YR, DEBT_ALL_STGP_ANY_MDN) | Most-Recent-Cohorts-Field-of-Study_10152026 | 78/78 |
| `research_spending`: 30 random single-unit schools x (total 01.g, federal 01.a) | herd2025.csv | 60/60 |
| `closed_schools`: 25 random rows (OPEID, date, name) | weekly file of 2026-12-27 | 25/25; the 45 extra spreadsheet lines are the file's year-summary table, not records |

Auditor examples now match: Berkeley (110635) 2024-25 earnings 100,212, completion 0.9327, median debt 12,416,
`loan_repayment_rate` NULL; Mount Saint Mary College 2023-24 debt 26,000; school 377564 CIP 05.01 bachelor's 1-yr
earnings 43,984, debt 12,952. `scripts/validate_federal.py`: all hard checks passed.

## Size

Local database: 534 MB (all 10 program years). Production simulated by running
`scripts/copy_to_production.sh postgresql:///cc_prod_sim` (local scratch database) with the default `PROGRAM_YEARS=4`
(2024-25, 2022-23, 2021-22, 2020-21; 875,604 rows): **272 MB** (programs 164 MB, schools 27 MB), plus the live app
tables. Well inside Supabase's free 500 MB; keep `PROGRAM_YEARS=4`.

## Production steps for the lead (after merging `data-audit-3` and `data-refresh`)

1. Make sure the local database is this refreshed one (`psql postgresql:///collegecopilot -Atc "select earnings_median_10yr
   from schools where id=110635 and year='2024-25'"` returns 100212). To redo it from scratch:
   `python scripts/refresh_data.py --only load_all_years load_programs load_zipcodes compute_scores load_research load_accreditation load_closed_schools`
   then `python scripts/validate_federal.py` and `python scripts/refresh_data.py --only document_sources`
   (about 2 hours for the Scorecard API steps; `--recreate` empties `schools`/`programs` meanwhile, so this run
   loaded them into a scratch database first and swapped them in with one transaction:
   `pg_dump <scratch> --data-only -t schools -t programs -f d.sql`, then
   `psql postgresql:///collegecopilot --single-transaction -v ON_ERROR_STOP=1 -c "TRUNCATE programs, schools" -f d.sql`).
2. Optional, a few minutes before the copy: `UPDATE schools SET loan_repayment_rate = NULL;` on production
   (AUDIT_ROUND3 step 1). The copy below replaces the table anyway and brings the column comments.
3. Copy: `scripts/copy_to_production.sh "<production DATABASE_URL>"` (default `PROGRAM_YEARS=4`). Expect
   "Schools: 62720, programs: 875604, database size: about 275 MB".
4. Check on the live site: `/api/school/110635` shows earnings 100,212 and graduation 93.3%; the help page lists
   research spending FY2025. Cached answers expire at midnight Eastern (`answer_cache`); clear it to show new numbers now.

## Claude API spend

One `evals/run_eval.py --summaries --budget 0.3` run on the refreshed local data: **92/93** (only miss: `src-top-mobility` asked an unnecessary question, the same model-variability case as in round 3), measured $0.1525.
