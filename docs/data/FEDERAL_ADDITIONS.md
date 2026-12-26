# Federal additions (data team round 2, Senior Data Engineer 1)

Four official federal datasets added in December 2026, all joined to schools by IPEDS UNITID
(`school_id` = `schools.id`). Loaded into the local database only; the lead copies them to production
after QA (`scripts/copy_to_production.sh` picks them up automatically: it copies every table except the
app tables).

| Table | Source (official) | Data year | Rows | Schools matched | Size |
|---|---|---|---|---|---|
| `pseo_earnings` | U.S. Census Bureau, Post-Secondary Employment Outcomes (PSEO) | release R2026Q2 (graduates 2001-2021, 2023 dollars) | 60,266 | 1,038 | 12.4 MB |
| `heightened_cash_monitoring` | Federal Student Aid, Heightened Cash Monitoring list | as of 2026-09-01 (quarterly) | 500 | 495 | 0.1 MB |
| `financial_responsibility_scores` | Federal Student Aid, Financial Responsibility Composite Scores | award year 2022-23 (+2021-22, 2020-21) | 3,846 | 3,633 | 0.6 MB |
| `closed_schools` | Federal Student Aid, Weekly Closed School Search File (cumulative) | report of 2026-12-20 | 23,128 | 73 | 4.2 MB |

Total about **17 MB** (production: 223 MB used of 500 MB, so about 240 MB after the copy).
Each table is registered in `data_sources` with its source, URL and data year.

## Sources and download URLs

| Table | Loader | Download |
|---|---|---|
| `pseo_earnings` | `backend/load_pseo.py` | https://lehd.ces.census.gov/data/pseo/R2026Q2/all/pseoe_all.csv.gz and `pseo_all_institutions.csv` in the same folder; CIP labels https://lehd.ces.census.gov/data/schema/V4.14.1/label_cipcode.csv. Page: https://lehd.ces.census.gov/data/pseo_experimental.html |
| `heightened_cash_monitoring` | `backend/load_fsa_oversight.py` | https://studentaid.gov/sites/default/files/Schools-on-hcm-sep-2026.xlsx. Page: https://studentaid.gov/data-center/school/hcm |
| `financial_responsibility_scores` | `backend/load_fsa_oversight.py` | https://studentaid.gov/sites/default/files/ay-22-23-composite-scores.xls (and `ay-21-22-`, `ay-20-21-`). Page: https://studentaid.gov/data-center/school/composite-scores |
| `closed_schools` | `backend/load_closed_schools.py` | FSA Partner Connect public reports API: POST https://user-api.fsapartners.ed.gov/reports/search/weekly-closed-school (latest file id), then POST https://user-api.fsapartners.ed.gov/reports/download (a zip with one .xlsx). These are the calls the public page https://fsapartners.ed.gov/additional-resources/reports/weekly-closed-school-search-file makes; no sign-in. |

All are U.S. government works (public domain). Downloads are parsed as data only: file signatures are
checked (an HTML error page is rejected), spreadsheets are read cell by cell (openpyxl/xlrd, macros are
never run), and only the single .xlsx inside the closed-school zip is read.

Crosswalk: `backend/federal_ids.py` maps 8-digit OPEIDs to UNITIDs with the IPEDS HD2024 directory
(https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip). Institution-wide facts (HCM, composite score)
go to every campus sharing the 6-digit OPEID (branches flagged `shared_with_main_campus = true`).
PSEO uses the exact 8-digit match (or the main campus for an OPEID ending in 00). Closures use exact
matches only, so a closed branch never marks its main campus as closed. IPEDS system offices (SECTOR 0)
are skipped (Data QA fix ff736f9), and five OPEIDs shared by two real IPEDS units are mapped by hand
(next section). Row counts above are after both fixes (rerun 2026-12-26).

### Hand-checked campus overrides (`federal_ids.CAMPUS_OVERRIDES`)

IPEDS gives these OPEIDs to two real units (main campus plus an online, adult or law unit), so the
automatic rule cannot choose. Each choice was checked on 2026-12-26 against IPEDS HD2024 (UNITID, OPEID,
name, Carnegie class) and the Department of Education's DAPIP database (`InstitutionCampus.csv`: the
institution record for the OPEID and its additional locations). An override is used only while IPEDS
still gives that UNITID that exact OPEID; otherwise the row stays unmatched (never a forced match).

| OPEID | Chosen UNITID | Other unit on the OPEID (not chosen) | Evidence | PSEO rows matched |
|---|---|---|---|---|
| 00332900 | 214777 Penn State Main Campus (University Park) | 479956 World Campus | PSEO reports World Campus separately (code 0033290W, left unmatched); DAPIP institution 140711 at University Park | 202 |
| 00389600 | 240453 University of Wisconsin-Milwaukee | 491288 UW-Milwaukee Flex | DAPIP institution 150598 lists only 240453 | 122 |
| 00501500 | 240374 University of Wisconsin-Parkside | 491297 UW-Parkside Flex | DAPIP institution 150534 lists only 240374 | 43 |
| 00202500 | 160621 Southern University and A & M College (Baton Rouge) | 440916 Southern University Law Center | DAPIP institution 119243 lists 160621; the Law Center is its additional location. Law degrees (professional doctorate, CIP 22) go to 440916 (2 rows); the all-fields professional doctorate row mixes law and nursing graduates and stays unmatched (1 row) | 61 (+2 Law Center) |
| 00180500 | 151290 Indiana Institute of Technology (Fort Wayne) | 492962 Indiana Tech College of Professional Studies | DAPIP institution 115074 lists both UNITIDs under one institution; PSEO's figure for the OPEID includes College of Professional Studies (adult/online) graduates | 35 |

## Load guards (every federal loader)

`backend/federal_guard.py` checks each new load **before** `replace_table` drops the old table. A load
is refused (exception, non-zero exit, the old table is kept unchanged, `refresh_data.py` stops) when:

| Table | Minimum rows (current) | Never NULL | Mostly filled |
|---|---|---|---|
| `pseo_earnings` | 40,000 (60,266) | degree_level, field_level, cip_code | school_id on at least 80% of rows (now 96%) |
| `heightened_cash_monitoring` | 250 (500) | school_id, opeid, monitoring_level, as_of_date | |
| `financial_responsibility_scores` | 2,000 (3,846) | school_id, opeid | composite_score on at least 50% |
| `closed_schools` | 20,000 (23,128) | opeid, is_main_campus, closed_date | |

Also for every table: each row must have one value per column, and a new load more than 20% smaller
than the table it replaces is refused (a partial download or a renamed sheet). After checking the
source by hand, `--allow-shrink` accepts a real drop. Both oversight tables are checked before either
is replaced. Tests: `tests/test_federal_additions.py` (guard cases and "guard runs before
replace_table" in every loader).

## Refresh

`scripts/refresh_data.py` runs `load_pseo`, `load_fsa_oversight` and `load_closed_schools` (before
`compute_scores`); the monthly workflow then runs `python scripts/validate_federal.py`.

- Closed schools: always the newest weekly file (found through the API), so the monthly run is current.
- HCM: FSA posts a new quarterly file under a new name (lists as of Dec/Mar/Jun/Sep 1). Update
  `HCM_URL`/`HCM_AS_OF` in `load_fsa_oversight.py`, or run
  `python load_fsa_oversight.py --hcm-url <url> --hcm-as-of YYYY-MM-DD`. The page is a JavaScript app,
  so the loader cannot discover the new name by itself.
- Composite scores: published once a year (2022-23 is the newest posted as of Dec 2026). Add the new
  file at the top of `COMPOSITE_URLS` and rename the year columns.
- PSEO: new releases about twice a year (`RELEASE` in `load_pseo.py`; R2026Q4 is announced).

## Validation results (`python scripts/validate_federal.py`, 2026-12-26)

All hard checks passed:

- Row counts above minimums; every table registered in `data_sources`.
- Ranges: PSEO medians all within $1k-$500k; p25 <= median <= p75 everywhere; every figure has its
  cohort; cohorts within 2001-2021; no duplicate institution x degree x field. Composite scores all within
  -1.0 to 3.0, labels agree with FSA's thresholds, fiscal year ends within 7/2022-6/2023. HCM levels only
  HCM1/HCM2/Reimbursement, every row has a reason. Closure dates within 1950..today, no duplicate OPEIDs.
- Rerun 2026-12-26 (after the crosswalk fix, overrides and guards): all hard checks passed again;
  PSEO 1,037 of 1,107 institutions match a school in `schools`; cross-check 11,580 pairs, correlation
  0.931, median ratio 1.059, 86% within 25%. Figures below are from the first run.
- Match rates: HCM 414 of 414 U.S. institutions (70 foreign schools on the list have no IPEDS record);
  composite scores 2,854 of 2,871 (the 17 unmatched are closed schools); PSEO 1,027 of 1,107 institutions
  (unmatched are merged or closed colleges, e.g. Connecticut community colleges merged into CT State,
  Dallas colleges merged into Dallas College); closed locations since 2020: 73 of 3,398 (most closed
  schools are no longer in IPEDS 2024, as expected).
- **Cross-check with College Scorecard**: PSEO 1-year median earnings of bachelor's graduates vs Scorecard
  1-year median earnings, same school and 4-digit CIP: 11,106 pairs, correlation **0.93**, median ratio
  PSEO/Scorecard **1.06**, 85% of pairs within 25%. Cohorts, dollar years and samples differ, so close
  agreement (not identity) is what we expect.
- Internal consistency: of 184 schools on HCM for "Financial Responsibility", 93 have a 2022-23 composite
  score below 1.5; the others were placed for other financial triggers or later years (expected). 4 public
  schools have a composite row: all are former private schools that became public (UMass Global,
  University of Arizona Global Campus, UT Southern, University of Arkansas Grantham) and carry only older
  scores.
- Spot check: University of Texas at Austin bachelor's, PSEO 1-year median $56,601 (2019-2021 graduates),
  10-year $110,926 (2010-2012 graduates).

## Column meanings (for the backend engineer)

Column descriptions are also stored as Postgres comments (listed in `docs/DATA_SOURCES.md` and
`data/federal_schema.sql`).

**Important:** `database.get_schema()` includes every table registered in `data_sources`, so these four
tables already appear in the planner's schema prompt once loaded (about 50 extra column lines). No
planner code was changed; routing rules and answer wording are still to do.

### pseo_earnings (one row per institution x degree level x field)
- `school_id` (NULL when no IPEDS match), `opeid`, `institution_name`.
- `degree_level`: Certificate < 1 year, Certificate 1-2 years, Associate's, Certificate 2-4 years,
  Bachelor's, Post-baccalaureate certificate, Master's, Post-master's certificate, Doctoral -
  research/scholarship, Doctoral - professional practice.
- `field_level`: 'all' (all fields), '2' (CIP family, e.g. '52'), '4' (e.g. '52.02', same format as
  `programs.cip_code`). Then `cip_code`, `field_name`.
- For each horizon y1, y5, y10: `y1_cohort` (graduation years, e.g. '2016-2018'), `y1_earnings_p25`,
  `y1_earnings_median`, `y1_earnings_p75` (annual, 2023 dollars), `y1_graduates_employed` (sample size);
  same for y5_ and y10_. Each horizon uses the most recent cohort with published data, so y1 and y10
  describe different graduating classes.
- Typical use: `WHERE school_id = ? AND field_level = 'all'` for a school's overall figures by degree;
  join `programs` on (school_id, cip_code) for a major.

### heightened_cash_monitoring (listed schools only)
- `school_id` (primary key), `opeid`, `fsa_institution_name`, `shared_with_main_campus`,
  `monitoring_level` ('HCM1', 'HCM2', 'Reimbursement'), `reason` (FSA wording), `institution_type`,
  `as_of_date`.
- Absence means "not on the list on as_of_date". Present it neutrally: a federal oversight status, not a
  closure, not a loss of aid, not a quality rating.

### financial_responsibility_scores (private nonprofit and for-profit only)
- `school_id` (primary key), `opeid`, `fsa_institution_name`, `shared_with_main_campus`,
  `institution_type` ('Non Profit'/'Proprietary'), `composite_score` (2022-23, -1.0 to 3.0, NULL if not
  in that year), `fiscal_year_end`, `financial_responsibility` ('Financially responsible' >= 1.5, 'Zone'
  1.0-1.4, 'Not financially responsible' < 1.0), `composite_score_2021_22`, `composite_score_2020_21`.
- Public colleges are never scored: answer "not applicable", not "missing".

### closed_schools (cumulative closures of OPEID locations)
- `school_id` (exact match only, mostly NULL), `opeid`, `is_main_campus`, `closed_date`, `school_name`,
  `location_name`, `address`, `city`, `state`, `zip`, `country`, `still_listed_in_schools`.

### Closed schools still listed in `schools` (for the backend: flag or hide)

`closed_schools.still_listed_in_schools` is true when FSA lists the location as closed but the school
is still in the latest year of `schools` (College Scorecard 2024-25 predates the closure). The clean
list (one row per school, no duplicates):

```sql
SELECT c.school_id, s.name, c.closed_date, c.is_main_campus, c.opeid
FROM closed_schools c JOIN schools s ON s.id = c.school_id AND s.year = (SELECT max(year) FROM schools)
WHERE c.still_listed_in_schools
ORDER BY c.closed_date DESC;
```

On 2026-12-26 (FSA report of 2026-12-20): **73 schools**, 50 of them main-campus closures and 23 closed
branch campuses that have their own IPEDS record; 21 have a CollegeCopilot Score (e.g. Siena Heights,
Anna Maria, Lourdes, Trinity Christian, University of Valley Forge, Sterling College, The Landing
School). Closure dates run from 2023-03-01 to 2026-12-18. A column, not a view, on purpose: a view on
`schools` would block the loaders that drop and recreate `schools`. It is computed when
`load_closed_schools.py` runs, after `schools` is loaded (refresh order); rerun it after a schools
reload. Suggested wording: "Federal Student Aid lists this school as closed on <date>." For a branch
(`is_main_campus = false`) say the campus closed, not the institution. Pages and the planner were
not changed.
- For "has X closed?" or "closures in my state since 2024" (filter by state and closed_date). A branch
  closure (`is_main_campus = false`) does not mean the institution closed.

## Skipped

**Financial Value Transparency / program-level debt-to-earnings and earnings premium (PPD:2026).** The
only official program-level D/E and earnings-premium data is the Department of Education's "2026 Program
Performance Data", posted as six XLSX files on ed.gov's negotiated rulemaking page (AHEAD session 2).
www.ed.gov sits behind an Azure bot-protection challenge that returns HTTP 403 to every automated
download (checked 2026-12-26), and getting around bot protection is not allowed, so it was not loaded.
ED also labels PPD:2026 as preliminary data for rulemaking (reissued Jan 2 and Jan 7, 2026), not final
FVT rates. The FSA "FVT/GE Transparency Spreadsheet" on fsapartners.ed.gov (Dec 11, 2026) was checked:
it only says which FVT files each college has submitted, no outcomes, so it was not loaded either. Final
FVT/GE rates have not been published. Next step: once a person downloads the PPD files from ed.gov in a
browser (or ED publishes final rates on an automatable host), a loader can read them from `data/fvt/`.
Until then, program debt and earnings come from College Scorecard (`programs`).

**PSEO flows** (`pseof_all.csv.gz`, 196 MB: the industry and state where graduates work): not loaded, too
large for the production budget for what it adds; earnings cover the main questions.

## Known caveats

- PSEO covers only about 1,100 participating institutions (mostly public, in partner states such as TX,
  CO, VA, NY, PA, OH, WI). A missing school means "does not participate", never "no earnings". Small
  cells are suppressed by Census (NULL). Master's and research doctorates are published only at 2-digit
  CIP.
- PSEO earnings are for graduates with substantial employment found in LEHD job records (any state);
  self-employed and federal workers are not covered.
- HCM and closures change weekly or quarterly; always show `as_of_date` or the report date.
- Composite scores lag: 2022-23 reflects fiscal years ending mid-2022 to mid-2023.
- The crosswalk uses IPEDS HD2024; schools that changed OPEID or merged after 2024 may not match.
