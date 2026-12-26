# Data audit, round 2 (independent Data QA)

Date: 2026-12-26. Auditor: Data QA (did not build these datasets). Scope: `data-federal-2` (DE1) and
`data-deadlines-stateaid` (DE3). The Common Data Set work (`data-cds`) is not in scope yet.

Method: fresh random samples (my own seeds, not the engineers' samples), each value compared with the
official source re-downloaded today from the URL in the loader (files parsed as data only, never run;
college pages fetched at most one request per second, generic client name). Database read only (no table
changed). Code read for silent failure modes.

## Verdicts

| Dataset | Sample accuracy | Verdict |
|---|---|---|
| pseo_earnings | 30 / 30 rows exact (100%) | **SHIP WITH FIXES**: rerun `load_pseo` after the crosswalk fix (pushed) |
| heightened_cash_monitoring | 15 / 15 (100%) | **SHIP** (rerun `load_fsa_oversight` with the crosswalk fix) |
| financial_responsibility_scores | 15 / 15 (100%) | **SHIP** (same rerun) |
| closed_schools | 20 / 20 (100%); all 23,128 rows of the file loaded | **SHIP**, plus a backend follow-up (closed schools still listed as open) |
| school_deadlines | 50 / 50 sampled rows (100%); 3 wrong rows found by logic checks (fixed, pushed) | **SHIP WITH FIXES**: reload with `load_deadlines.py` |
| state_aid_programs | 14 / 14 verified programs correct (100% of quotes on the page) | **SHIP WITH FIXES**: reload with `load_state_aid.py`; 1 dead link open |

The local database still holds the pre-fix data; the lead should rerun the four loaders named above
before copying to production.

## 1. Federal additions (data-federal-2)

### Samples

- **PSEO (30 rows)**: every row recomputed from `pseoe_all.csv.gz` (R2026Q2): same institution, degree,
  field level and CIP; for each horizon the latest cohort with a published median; p25, median, p75,
  graduates and cohort label all identical in 30 of 30. Units: Census documentation says earnings are
  "converted to 2023 dollars using the CPI-U"; the column comments say 2023 dollars. Correct.
- **HCM (15 rows)**: level, reason, institution type and OPEID match `Schools-on-hcm-sep-2026.xlsx` in 15 of
  15; branch campuses correctly flagged `shared_with_main_campus` (e.g. Chamberlain University-Georgia,
  Ottawa University-Milwaukee). As-of date 2026-09-01 matches the sheet names.
- **Composite scores (15 rows)**: score, fiscal year end (Excel serial converted correctly, e.g. 45107 =
  2023-06-30) and label match `ay-22-23-composite-scores.xls` in 14 of 14; the 15th (Ross Medical) has no
  2022-23 row in the file and correctly has a NULL score. File header: "eZ-Audit as of December 17, 2024".
- **Closed schools (20 rows)**: date, name and city match the newest weekly file (report 2026-12-20) in 20 of
  20. The file has 23,128 school rows followed by a summary table; the loader stops at the blank row, so all
  23,128 rows are loaded and the summary is not.

### Errors found

1. **Crosswalk dropped major flagships from PSEO (fixed, commit ff736f9).** `Crosswalk.campus()` returns no
   match when two IPEDS UNITIDs share the exact OPEID. IPEDS gives system offices the flagship's OPEID, so
   77 PSEO institutions had `school_id` NULL, including **Texas A&M (167 rows), Texas Tech (147), North
   Texas (140), UT Knoxville (138), CU Boulder (128)**. FEDERAL_ADDITIONS.md says the unmatched ones are
   merged or closed colleges; these are not. Fix: the crosswalk now skips IPEDS administrative units
   (SECTOR 0), with a test. Checked against HD2024: these 5 now match. Still unmatched after the fix
   (two real campuses share one OPEID, so the rule cannot choose safely): Penn State (202 rows, Main vs
   World Campus), UW-Milwaukee and UW-Parkside (vs their "Flex" units), Southern University Baton Rouge
   (vs its Law Center), Indiana Tech. Recommendation: map these by hand to the main campus in a small
   override table. The other unmatched ones are merged or closed colleges (Connecticut and Dallas
   colleges, Ivy Tech regions, and so on), as the doc says.
2. **The workflow ignored a failed validation (fixed, same commit).** `python scripts/validate_federal.py |
   tee -a logs/refresh.log` runs under GitHub's default `bash -e` without pipefail, so the step's exit code
   was tee's (0). A failed check would not have stopped the dump or "Copy to production". Added
   `set -o pipefail`.

### Logic and code review (open items, not fixed)

- **No row floor in the loaders.** `replace_table` drops and recreates the table even with 0 rows. If FSA
  renames the "All HCM" sheet or the "CLOSED DATE" column, or Census changes `agg_level_pseo` codes, the
  loader succeeds with an empty table. The workflow now stops (validator plus pipefail), but a local
  `refresh_data.py` run checks only `MIN_ROWS` (schools, programs, ipeds_admissions, deadlines). Add the
  four federal tables to `MIN_ROWS` (left alone here to avoid a merge conflict with the deadlines branch,
  which edits the same line), or raise inside each loader below a minimum.
- `download()` never downloads again once a file exists (same name), so a corrupted cached CSV
  (`pseo_all_institutions.csv`, `label_cipcode.csv` have no signature check) would be reused. Low risk.
- HCM and composite file URLs are pinned by hand (quarterly and yearly); stale data is the main risk.
  Show `as_of_date` in the UI (already in the doc).
- **Closed schools still shown as open elsewhere**: 50 main campuses that FSA lists as closed are in
  `schools` (2024-25), 12 with a CollegeCopilot Score (e.g. Siena Heights, Anna Maria, Lourdes, Trinity
  Christian, University of Valley Forge, Sterling College). None has a deadline row. Backend should flag or
  hide them in search, lists and scores. Also `data_sources.matched_schools` = 73 counts matches to
  `schools`; 241 rows have a `school_id` (HD2024 match).
- Composite and HCM rows also sit on IPEDS system offices; after the crosswalk fix they no longer do.

## 2. Deadlines and state aid (data-deadlines-stateaid)

### Deadlines sample

50 rows picked at random (md5 order, seed "audit-r2-qa") from the 749 rows whose source is a .edu page,
each page fetched again today: **50 of 50 match** (type and date; for rolling rows, rolling admission is on
the page and no date is stored). This covers ED, ED II, EA, EA II (in notes), regular, priority and rolling
rows, and 1 earlier-research row (CSU Long Beach, Nov 30, 2026: correct).

### Errors found by logic checks (outside the sample; fixed in commit 53728c0)

1. **Stonehill College**: an "Early Decision II, Dec 1, 2026" row came from the promo sentence "Apply Early
   Decision by December 1 using fee waiver code 1948". The page table says ED Nov 15 and ED II Feb 1 (both
   already stored). Row removed.
2. **Cooper Union**: "Early Decision II, Dec 1" is really the School of Architecture's (only) ED deadline. The
   Nov 1 ED row is the School of Engineering's. Notes now name the school. Cause: the merge treats a second
   date of the same type, from a different page, as a second round.
3. **Eastern New Mexico**: "apply by Aug. 1 for fall" stored as 2026-08-01, a date that had already passed.
   For Fall 2027 that is Aug 1, 2027, outside the cycle window. Row removed. Cause: the year rule "Aug-Dec
   = 2026" breaks for "for fall" dates in August.

Result: 879 rows / 454 schools. Deadline accuracy with these: 50/50 in the random sample; 3 wrong rows
in 881 found by targeted checks (all three fixed). No duplicate (school, type, date) rows; every
unitid exists in `schools`; all rows say Fall 2027; no rolling row has a date.

Open (not fixed):
- **130 rows cite the Common App requirements grid** (`content.commonapp.org`), not a .edu page. The round 2
  rule says official sources only. Re-confirm them on the schools' own pages or label them as Common App in
  the UI.
- 524 rows have an assumed year (written in the notes). The sample found no wrong year among them. The
  known exception (August "for fall") is fixed above, but the merge code still has the rule.
- 397 rows already passed (Nov and Dec 2026 dates). They are correct for Fall 2027, but the UI should say
  "passed".
- Merge code (`scripts/collect_deadlines.py`): fix the "second date = round II" and August-year rules before
  the next run, or they come back.

### State aid: all 14 verified programs

Every official page was downloaded again (24 URLs). Every award and deadline quote is on its page (some
needed whitespace and table-cell normalization), and the amounts in `award_amount` match the quotes:
Cal Grant A/B (CSU $7,248, UC $16,278, private $4,000-$9,358, access $1,648), TEXAS Grant ($5,399 per
semester, FY2027), NY TAP ($1,000-$5,665, NTI $125,000), Excelsior ($125,000), Bright Futures FAS/FMS
(100%/75%, 3.50/3.00 GPA, Aug 31 FFAA), FSAG ($200 minimum), GA HOPE (15/12 hours) and Zell Miller, NJ TAG
2026-27 ($3,098/$9,496/$10,964/$14,404), Next NC ($80,000 AGI, $3,000/$5,000, June 1), Michigan
Achievement ($5,500 a year, $27,500), Arizona Promise (2.5 GPA, Apr 1), MASSGrant Plus ($1,200, June 30,
2026). **14 of 14 correct.**

Errors and fixes:
1. NY TAP: the doc said the 2027-28 deadline was not yet posted. The HESC page shows "06/30/2028 For Academic
   Year 2027-28", the cycle these students need. Added, with its quote (fixed).
2. Cal Grant A/B `award_year` said "Current CSAC table". The table heading says "2027-28 Academic Year"; now
   "2027-28" (fixed).
3. **TN HOPE `source_url` returns HTTP 404** (tn.gov). This is a "Not reported" row, but users would get a
   dead link. A person needs to find the current TSAC page (open).
4. OH OCOG is marked "blocked or script-only", but its page served the 2026-27 award table to a plain
   request today, so it could be filled. WSAC and PHEAA pages returned no award text; ISAC and SCHEV
   returned 403. (Coverage note, not a data error.)

### Code review

- `load_state_aid.py` refuses any $, date or % in amount/deadline text that is not inside a quote. Good.
  `verify_state_aid.py` reports a non-200 page as "QUOTE NOT FOUND" (no silent pass). `--update`
  rewrites only the verification column.
- `load_deadlines.py` rejects unknown types and dated-less non-rolling rows. An empty CSV is caught by
  `MIN_ROWS` (100); `state_aid_programs` has a minimum of 15.
- Tests: 34 passed (deadlines/state aid + refresh), 39 passed (federal + refresh). ruff clean on the
  changed files.

## 3. Joins (unitid / OPEID)

- PSEO sample: 24 of 30 rows matched; all 24 are the right school and campus (e.g. ASU to "Campus
  Immersion", UW-Madison, UMass Boston). The 6 unmatched: 3 merged or closed colleges (Eastfield, NW
  Connecticut CC, Ivy Tech Region 10), and TAMU Galveston, Penn State Dickinson Law and an Ivy Tech region,
  which have no IPEDS UNITID of their own. No wrong matches.
- HCM and composite: branch rows get the institution's status with `shared_with_main_campus = true`. No
  wrong matches in 30.
- Closed schools: exact 8-digit matches only, so a closed branch never marks its main campus closed.
  Checked on DeVry-Nevada, San Joaquin Valley College branches and Rasmussen-Green Bay.
- Deadlines: St. John's College (Annapolis and Santa Fe) share one page and are mapped to both (noted by
  DE3). Virginia Wesleyan's page is now batten.edu (the school renamed itself); the mapping is right.

## 4. Licensing and terms

| Source | Terms |
|---|---|
| Census PSEO (lehd.ces.census.gov) | U.S. government work, public domain. Census calls PSEO "experimental": cite "U.S. Census Bureau, PSEO" and label it experimental. |
| FSA HCM list, composite scores (studentaid.gov) | U.S. government work, public domain. |
| FSA closed school file (fsapartners.ed.gov API) | Public data, no sign-in, but the API is not documented and could change without notice. Keep `--file` as a fallback. |
| IPEDS HD2024 (nces.ed.gov) | Public domain. |
| College admissions pages (.edu) | Dates are facts (not copyrightable). The short "Page says" quotes are fair use. Keep honoring robots.txt and the 1 request/second limit. Always show "confirm on the school's site". |
| State agency pages (CA, TX, NY, FL, GA, NJ, NC, MI, AZ, MA) | Facts and short quotes are fine. Some states assert copyright on their sites, so do not copy whole pages and always link the official page. |
| Common App requirements grid (130 deadline rows) | Owned by The Common Application, not an official college or government source. Outside the round 2 rule. Replace these with the schools' own pages. |

## Fixes pushed

- `data-federal-2` ff736f9: crosswalk skips IPEDS system offices (plus a test); workflow validation step uses
  pipefail.
- `data-deadlines-stateaid` 53728c0: removed 2 wrong deadline rows, relabeled the Cooper Union rows, added
  the NY TAP 2027-28 deadline, Cal Grant award year 2027-28, doc updated.

Next for the lead: rerun `load_pseo`, `load_fsa_oversight`, `load_deadlines`, `load_state_aid` locally, then
`python scripts/validate_federal.py`, then copy to production.
