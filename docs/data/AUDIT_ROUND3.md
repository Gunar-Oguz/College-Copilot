# Data audit, round 3 (2026-12-27)

Auditor: Principal Data Quality Auditor (branch `data-audit-3`). Scope: every table registered in `data_sources`
plus `program_awards`, `school_deadlines`, `state_aid_programs` and `cds_*`, checked against official files
downloaded today into new empty folders (treated as data, never executed), plus the live site as a visitor.

Method: for each source, random rows were drawn with a fixed seed from the local database (`postgresql:///collegecopilot`,
which is what production is copied from) and compared value by value with the official file or API, independently of
the loaders (own field mapping, checked against the official data dictionaries). Ten schools of different types were
then read on https://collegecopilot.onrender.com (`/api/school/<id>` and the server-rendered page): Harvard, UT
Austin, UC Berkeley, Santa Monica College, University of Phoenix-Arizona, Howard, Oberlin, Aveda Institute-Denver,
Western Governors University, Diné College. Live values equal the local ones, so every data finding below applies to
production too.

## Verdict per source

| Source (tables) | Values checked | Result | Verdict |
|---|---|---|---|
| College Scorecard institutions (`schools`) | 390 (10 schools x 13 fields x 3 year/prefix pairs) | 2023-24 row: 120/130 (the 10 misses are `avg_loan_amount` NULL where the current release has a value). 2024-25 row: admissions, net price, Pell, size, retention match the 2024 file; completion, earnings, debt come from an older release. `loan_repayment_rate` holds a borrower COUNT | **FAIL** (fixed in code; data refresh needed) |
| College Scorecard field of study (`programs`) | 25 programs | 13/25: 4-year earnings match; 1-year earnings and median debt are from the previous release | **FAIL: stale** (refresh) |
| `program_awards` (Scorecard / IPEDS Completions) | 25 | 25/25 | PASS |
| IPEDS (`ipeds_profile`, `_admissions`, `_enrollment`, `_costs`, `_finance`, `_faculty`, `_outcomes`) | 270 | 270/270; variable mapping re-checked against the IPEDS dictionaries (SISCAT, CHG*AY3, TUITION6/7, ISPROF*, DVEF15) | PASS |
| Clery (`campus_crime`) | 60 | 60/60 (counts summed over campuses, per-1,000 recomputed) | PASS (label fixed) |
| EADA (`athletics`, `athletics_sports`) | 50 + 30 | 80/80 | PASS |
| FSA cohort default rates (`cohort_default_rates`) | 30 | 30/30 (rate, numerator, denominator) | PASS |
| FSA HCM (`heightened_cash_monitoring`) | 10 | 10/10 | PASS |
| FSA composite scores (`financial_responsibility_scores`) | 10 | 10/10 | PASS |
| FSA closed schools (`closed_schools`) | 10 | 10/10 against the 2026-12-27 weekly file | PASS (weekly refresh due) |
| NSF HERD (`research_spending`) | 10 | 10/10 against FY2024 | PASS, **stale** (FY2025 published) |
| VA GI Bill (`gi_bill`) | 20 | 20/20 against today's file | PASS |
| DAPIP (`accreditation`, `program_accreditation`) | 10 + 10 | 10/10; 9/10 (the miss is an agency name with DAPIP history text, see fixes) | PASS (name cleanup fixed) |
| Census PSEO (`pseo_earnings`) | 17 | 17/17 | PASS |
| Opportunity Insights (`mobility`) | 40 | 40/40 | PASS (source is .org, research data, static) |
| IRS 990 via ProPublica (`irs_990`) | 20 | 20/20 against the ProPublica API | PASS as loaded; source is a third-party mirror, not .gov (rule exception, see open items) |
| Census ACS (`area_demographics`) | 10 (5 ZCTAs x 2) | 10/10 against the 2020-2024 summary file | PASS |
| BLS OEWS (`area_wages`, `occupations`) | 9 metros + 20 | 29/29 via the BLS public API (May 2025) | PASS |
| Designations (`school_designations`) | 10 | 10/10 found on the AACSB, PBK and QuestBridge pages | PASS |
| Common Data Set (`cds_admissions`, `cds_aid`) | 15 (5 colleges x applicants/admits/enrolled) | 15/15 (URI's numbers are PDF form fields, found there) | PASS |
| Deadlines (`school_deadlines`) | 12 | 12/12 dates found on the cited .edu page | PASS |
| State aid (`state_aid_programs`) | 10 | 10/10 award quotes found on the official page or PDF | PASS |
| `copilot_scores` | 3,060 rows | inputs equal `schools` 2024-25 (acceptance 1.0 for open admission, by design) | PASS (recompute after the Scorecard refresh) |

Not separately checked this round: `cip_occupations`, `mobility_admissions_by_income`, `zip_codes` (same files as checked
tables; round 1/2 checks stand).

## Mismatches found (evidence)

1. **`schools.loan_repayment_rate` is a count, shown as a percent.** The loaders read
   `repayment.3_yr_repayment.overall`, which the October 2026 data dictionary defines as RPY_3YR_N, "Number of students
   in the 3-year repayment rate cohort", marked Discontinued (latest cohorts FY2013-14). Local and live values: Phoenix
   278,519; Harvard 420; Wichita State 5,585. `presentation.py` labelled it "Loan repayment rate" (percent). A local
   answer to "What is the loan repayment rate at Harvard University?" said "the data lists ... 420".
2. **Scorecard 2024-25 row mixes releases.** Example UC Berkeley: ours completion 0.9286 / earnings 92,446 / debt
   13,000; current API `latest` 0.9327 / 100,212 / 12,416. Same pattern for all 10 sampled schools. Our 2023-24 row has
   no `avg_loan_amount` though the current API has it (Mount Saint Mary 26,000). Scorecard README: "Released October
   15, 2026"; data page "updated November 2, 2026". Our load (2026-10-20) predates it.
3. **`programs` 2024-25 is from the previous Scorecard release:** e.g. school 377564 CIP 05.01 bachelor's: ours 1-yr
   earnings 43,668 / debt 14,922, API 43,984 / 12,952 (4-yr earnings equal).
4. **Graduation rate "within 6 years" on two-year colleges.** `completion_rate` is 150% of normal time: 6 years only
   at four-year schools (Scorecard uses the four-year rate for schools awarding bachelor's degrees); about 3 years for
   an associate degree. Santa Monica College's page said "36.1% within 6 years".
5. **"First-generation 43.2% of students"** (Diné College live page): `first_gen_rate` is PAR_ED_PCT_1STGEN, NSLDS
   federal aid applicants, AY2015-16 and 2016-17 pooled, discontinued. Same for `female_share` (labelled "Women") and
   `avg_age`: they describe the 2015-17 federal-aid earnings cohort, not current enrollment.
6. **"Average loan"** label (`presentation.py`) on `avg_loan_amount`, which is GRAD_DEBT_MDN, the median federal debt of
   completers. A local answer said "Median debt ... is not reported. The school's average loan amount is $31,553,
   which is a different measure" (Phoenix); the two are the same number.
7. **"Crimes per 1,000 students"** counts on-campus Clery offenses only (loader definition); label did not say so.
8. **Accreditor names** in DAPIP carry history text: "Accreditation Commission for Education in Nursing, Inc. ? May
   6, 2013  Formerly: National League for Nursing Accrediting Commission" (the "?" is in the official CSV). 1,552
   `program_accreditation` rows and 3 `accreditation` rows show it.
9. **Scorecard year semantics (documented, not changed).** Per the Institution_Cohort_Map, a Scorecard file year is
   the IPEDS collection year: the 2024 (2024-25) file holds net price and Pell for academic year 2023-24, and the
   `latest` prefix now points net price, Pell and completion to the 2025-26 file (academic year 2024-25; completion
   cohort fall 2019) and earnings to 2022-23 (students who entered in 2011-13, measured 2022-23). The loader's
   design (newest row = `latest`) is right: after the refresh the 2024-25 row's net price really is 2024-25. Older
   rows' net price lags one academic year behind their label (affects trend charts only).

## Fixes made on `data-audit-3` (tests: `tests/test_data_audit_round3.py`)

- `backend/load_all_years.py`, `backend/load_recent_years.py`: stop requesting RPY_3YR_N; `loan_repayment_rate` is
  always NULL (column kept for compatibility).
- `data/schema.sql`: column comments the planner reads (`avg_loan_amount` = median debt of completers,
  `completion_rate` = 150% of normal time, `first_gen_rate`/`female_share`/`avg_age` = 2015-17 federal aid students,
  `loan_repayment_rate` discontinued, `cost_avg_net_price` population).
- `backend/presentation.py`: "Median debt of graduates"; `loan_repayment_rate` hidden; "On-campus crimes per 1,000
  students"; first-generation and women labels name the 2015-17 federal-aid population.
- `backend/planner.py` COLUMN_NOTES: same three facts, and never use `loan_repayment_rate`.
- `backend/answering.py`: the summary writer sees `avg_loan_amount` as `median_debt_of_graduates` (display and
  number checks still use the original rows).
- `backend/school_profile.py`, `backend/school_seo.py`, `frontend/static/pages/school.js`: graduation caption is
  "within 6 years" only for bachelor's-granting schools, otherwise "within 150% of normal time"; summary says "of
  first-time, full-time students"; first-generation caption "of federal aid applicants, 2015-17"; compare label
  "On-campus crimes per 1,000 students"; the Scorecard source line now reads "College Scorecard 2024-25 (acceptance,
  retention, net price; graduation and earnings follow students who started earlier)".
- `backend/load_accreditation.py`: `agency_name()` keeps the current accreditor name.

Checks: ruff clean; full pytest 1064 passed, 1 skipped; without a database (`DATABASE_URL=postgresql://nobody@localhost:1/none`)
848 passed, 217 skipped. End-to-end answer evals (`backend/evals.py`, local DB, Haiku 5.5): three full runs 34/34,
32/34, 33/34; the failing case (`top-mobility`) passed both targeted reruns, so the misses are model variability.
Not touched: `backend/school_list.py`, `frontend/lists.html`. No local or production data was modified.

## Freshness

| Source | Ours | Latest official found 2026-12-27 | Action |
|---|---|---|---|
| College Scorecard institutions | partly pre-Oct-2026 release | Oct 15 2026 release (updated Nov 2) | **Refresh** |
| College Scorecard field of study | previous release | Oct 2026 release | **Refresh** |
| program_awards | Oct 2026 release | same | none |
| IPEDS | HD/IC 2024-25, ADM/EF/GR/finance 2023-24 | same (ADM2024, EF2024A, IC2024_AY, DRVGR2024, F2324 all 404 at nces.ed.gov) | none |
| Clery | CY2024 (Crime2025EXCEL) | same (Crime2026EXCEL not found) | none |
| EADA | 2024-25 | same (2025-2026 not found) | none |
| Cohort default rates | FY2023 (Sept 2026) | same | none |
| HCM | 2026-09-01 | Dec 2026 list not at the usual URL; page needs a browser | check the page |
| Composite scores | award year 2022-23 | same (2023-24 file not found) | none |
| Closed schools | report 2026-12-20 (23,128 rows) | report 2026-12-27 (23,176 rows) | weekly refresh |
| NSF HERD | FY2024 | **FY2025** (`higher_education_r_and_d_2025.zip`, 7.6 MB) | **Refresh** |
| GI Bill | flags Oct 2026, CY2025 counts | today's file matches sampled rows | none |
| DAPIP | Oct 2026 | live download | rerun with the name fix |
| PSEO | R2026Q2 | R2026Q2 | none |
| ACS | 2020-2024 5-year | same (2021-2025 5-year not in the summary file yet) | none |
| OEWS | May 2025 | May 2025 | none |
| CDS / deadlines / state aid | Dec 2026 checks | n/a (college and state pages) | none |

## Production steps for the lead (after merging `data-audit-3`)

1. Right away on production (no reload needed): `UPDATE schools SET loan_repayment_rate = NULL;` and run the seven
   `COMMENT ON COLUMN schools...` statements from `data/schema.sql` (so the planner sees them before the refresh).
   Cached answers expire within a day (`answer_cache`, midnight Eastern); clear it if the repayment answer must go now.
2. In `backend/load_research.py` set `ZIP_PATH`/`URL` to `higher_education_r_and_d_2025.zip` and the year to FY2025
   (SOURCE year and the column descriptions that say FY2024), then spot-check 10 totals against the file.
3. Locally (needs `COLLEGE_SCORECARD_API_KEY`; `--recreate` drops and reloads `schools` AND `programs`, so keep these
   together):
   `python scripts/refresh_data.py --only load_all_years load_programs load_zipcodes compute_scores load_research load_accreditation load_closed_schools`
   then `python scripts/validate_federal.py` and `python scripts/refresh_data.py --only document_sources`.
4. Verify locally: Berkeley (110635) 2024-25 earnings_median_10yr 100,212, completion 0.9327, avg_loan_amount 12,416,
   loan_repayment_rate NULL; `SELECT count(*) FROM program_accreditation WHERE accreditor LIKE '% ? %'` = 0.
5. Copy with `scripts/copy_to_production.sh <production DATABASE_URL>` as in release v4, then reload a school page.

## Still open

- IRS 990 comes from ProPublica's API, a third-party copy of IRS e-file data, not a .gov source. Values match
  ProPublica; switching to IRS Form 990 e-file data (irs.gov) would satisfy the official-only rule.
- Opportunity Insights is a research .org (Harvard-based); data is official-quality but static (1980-82 birth cohorts).
- The admissions section mixes Scorecard fall 2024 acceptance rate with IPEDS fall 2023 applicants/admits (sourced on
  the page, but two different years side by side) until NCES publishes ADM2024.
- First-generation, women share and age are 10 years old and aid-only; consider hiding them or using IPEDS instead.
- Historical Scorecard rows label net price by file year (one academic year later than the data year).

## Claude API spend

$0.0047 for 3 local answers (logged in query_logs) plus three full 34-case eval runs and two single-case reruns
(not logged; estimated $0.05-0.07 per full run at Haiku 5.5 rates). Total about $0.20 (estimate), cap $1.
