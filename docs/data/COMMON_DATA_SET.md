# Common Data Set (CDS) tables: cds_admissions and cds_aid

Data engineer 2, December 2026. Branch `data-cds`.

## What it is

The Common Data Set is a standard questionnaire each college fills in and publishes once a year,
usually on its institutional research web pages. It has details that federal data (IPEDS) does not:
early decision and early action numbers, the waiting list, high school GPA and class rank of the
entering class, how much each admission factor matters (section C7), transfer admissions, and the
share of financial need met, average aid packages and merit aid (section H).

Two tables, one row per school, joined to `schools.id` by `school_id` (IPEDS UNITID):

- `cds_admissions`: sections C and D (applicants, admits, enrolled, waitlist, ED/EA, class rank, GPA, C7 factors, transfers).
- `cds_aid`: section H2/H2A (need met, average package, need-based grant, merit aid).

Both are registered in `data_sources` (data year = "2023-24 to 2026-27 (each school's latest)").

## Coverage (honest numbers)

| Step | Schools |
|---|---|
| Target: the 500 four-year colleges with the most first-year applicants (IPEDS fall 2023, `ipeds_admissions`) | 500 |
| A CDS file found on the college's own .edu site | 323 |
| File downloaded and readable, with section C1 | 290 |
| Latest file is 2023-24 or newer | 258 |
| **Passed every check and loaded (December 2026 build)** | **147** |
| **Loaded after the release-v2 fixes (see below)** | **167** (aid rows: 150) |

Why the other 111 recent files were not loaded (nothing is loaded without passing):

- 41: no CDS for a year that federal data covers (only the newest file is posted), so the year-aligned IPEDS check was impossible.
- 40: the federal cross-check failed (for example CSU Chico reports 22,910 applicants in its 2023-24 CDS, IPEDS has 22,263), or the check year's file could not be read.
- 27: the two extraction methods did not agree on applicants or admits.
- 3: wrong year read, or latest admit rate implausible against fall 2024.

Loaded CDS years: 2025-26: 98, 2024-25: 33, 2023-24: 11, 2026-27: 5. Table size in Postgres: 128 kB + 88 kB.

How full the columns are (of 147): applicants/admits 147, transfer counts 135, C7 factors 104-113, class rank 97-107,
GPA distribution 45-67, average GPA 98, waitlist 65-74, early decision 33-46, early action 6. Aid fields: see
`SELECT count(col) FROM cds_aid`. Empty means "not reported or not confirmed", never zero.

## Release v2 changes (lead backend engineer, 2026-12-26)

Rebuilt from the same downloads and the same AI extraction outputs (no new API calls, $0):

- **Section-by-section postings cite the right file.** `cds_admissions.source_url` is the file that holds C1,
  `transfer_source_url` the file that holds D2, `cds_aid.source_url` the file that holds H2 (Carnegie Mellon now cites
  its C file, Reed and Richmond their H files). Schools with no confirmed H2 value get no `cds_aid` row (17).
- **Internal consistency check.** The C1 residency-total row is now read even with no space after "first-year"; when
  the gender rows and the total row of the same file differ by more than 5 students or 0.5%, applicants/admits are
  dropped (so the school is not loaded: FAU, gender rows 43,701 vs total row 41,299). Also dropped as values: ED/EA
  counts larger than all applicants/admits, enrolled > admitted, H2 rows that exceed the row they are part of
  (Harvard's "need fully met" 936 > 932 aided). Every drop is listed in `data/cds_review.csv` with its reason.
- **C1 fall must match the label.** If C1 says "enrolled ... in Fall YYYY" and YYYY is not the CDS year, the file is
  refused (Temple: a file labelled 2026-27 whose C1 is Fall 2025).
- **GPA: only the all-students column.** On the three-column C11 form (test submitters / non-submitters / all
  enrolled), a single filled column is taken only when the totals row or the column positions show it is the
  "all enrolled students" column. Dropped as submitters-only or not placeable: FIU, Georgia, Emory, NC A&T,
  CCNY, Quinnipiac, West Chester and a few others (their GPA shows "Not reported").
- **Newer-year-only files (the 41).** Loaded only when all of the audit conditions hold: (a) two-method agreement,
  (b) admit rate within 8 points of IPEDS fall 2024 and applicants within 35% of IPEDS fall 2023, (c) C1 names the
  matching fall, (d) the IPEDS name is in the file, (e) a person checked the three C1 numbers against the file
  (`scripts/cds/hand_checked_c1.csv`, sums of gender rows and residency totals), (f) `federal_check` starts with
  "wider tolerance". 18 of 41 added. Not added: 16 outside the tolerance or without fall 2024 data, 3 name not found,
  1 C1 fall mismatch (Washington State), 1 methods disagree (Western Kentucky), Texas A&M-Corpus Christi (its two
  posted versions print different C1 numbers), Wright State (the set mixes in the Lake campus file).
- The corrected C1 reader also let 3 schools pass the strict year-aligned federal check (Iowa, Western Washington,
  Morehead State); their C1 numbers were hand-checked too.

## Method

1. **Find** (`scripts/cds/discover.py`): a web search restricted to each school's own domain (from IPEDS) found its
   CDS page; the page's links to PDF/Excel files were read and the CDS year taken from the link text or file name.
   Only files on the school's own .edu domain count. No College Board, Peterson's, US News or other copies.
2. **Download** (`fetch.py`): the latest year's file(s), plus a 2024-25 or 2023-24 file for the federal check, each in its
   own folder; only the first bytes are checked (PDF/Excel), files are never opened by anything that runs code,
   and every Python step that reads them runs with `python -I`. Section-by-section postings (C, D, H as separate files) are combined.
   Unflattened fillable PDFs (values stored in form fields, 69 of the files) are turned into text by placing each field
   value at its position on the page (`fillform.py`).
3. **Method A, deterministic parser** (`parse_cds.py`): reads pdfplumber text with fixed rules per CDS item
   (C1 rows by gender and residency totals, C2, C10, C11, C12, C21, C22, D2 Total row, H2 rows A-K, H2A rows N-O) and C7
   by the x-position of each mark under the four column headings.
4. **Method B, AI reader** (`ai_extract.py`): Claude (claude-opus-5-6, Message Batches, structured JSON output) reads a
   different text extraction of the same file (pypdf layout text, not pdfplumber); for 20 files where that text was
   garbled it read the PDF pages themselves. It is told to copy values only and use null when unsure.
5. **Agreement** (`compare.py`): a value is kept only when A and B agree (counts exactly, percents and GPA within 0.05).
   Applicants and admits must both agree or the school is dropped. 7,468 values were kept; 1,336 disagreements were
   left empty and are listed in `data/cds_review.csv` (school, field, parser value, AI value, source).
6. **Federal cross-check, year aligned**: applicants and admits from the school's CDS for fall 2023 must match IPEDS
   (`ipeds_admissions`) within 2% (or 10 students); for fall 2024 the admit rate must match the IPEDS fall 2024 rate
   carried in College Scorecard (`schools` 2024-25) within 1.5 points. When the latest file is newer than the federal
   data (2025-26, 2026-27), the same school's 2024-25 or 2023-24 CDS from the same site is checked instead (this proves
   the right campus and a correctly read series); the latest admit rate must also be within 15 points of fall 2024.
   136 schools were checked through their own earlier CDS, 44 directly. The note is in `federal_check`.
7. **Range checks**: percentages 0-100, GPA 1-5, admits <= applicants (also ED, EA, transfers, waitlist),
   GPA bands must total 97-103% or are all emptied; the loader repeats these checks and refuses bad rows.

## Accuracy check by hand

30 randomly chosen loaded schools (fixed seed), 84 numeric values (applicants, admits, enrolled, waitlist, ED, class rank,
GPA, transfers, need met, packages, grants, merit awards) compared with the line in the source file: **84 of 84 correct**.
Several were sums of printed gender rows (forms from 2024-25 on print no total), checked by adding the rows.
25 C7 factor values were checked against the column position in a third text extraction: 22 of 22 readable correct,
3 not checkable that way. Rounding: a value printed as 44.11177% is stored as 44.11.

## AI cost

Message Batches with claude-opus-5-6: 2.43M uncached input tokens, 2.38M cached input tokens, 0.37M output tokens,
about **9.1 USD** (cached tokens priced at the full cache rate, so this is an upper bound), plus about 0.15 USD of single
test calls. Total about 9.3 USD of the 15 USD limit.

## Column meanings (for the backend engineer)

Every column has a database comment (shown to the planner). Main points:

- `cds_year`: e.g. '2025-26'; admissions counts are for the fall that starts it (Fall 2025). Different schools have
  different years: always show it with the number ("2025-26 Common Data Set").
- `admit_rate` (0-1) = admits_total / applicants_total, same scale as `ipeds_admissions.admit_rate`.
- `factor_*`: 'very_important' | 'important' | 'considered' | 'not_considered' | NULL. `factor_alumni_relation` is legacy,
  `factor_applicant_interest` is demonstrated interest. (Racial/ethnic status was removed from the CDS form.)
- GPA: `gpa_average` may be weighted (the CDS does not say). `gpa_pct_*` are percents of first-years who reported a GPA;
  2025-26 forms split 4.0 and 3.75-3.99, older forms have only 3.75+; `gpa_pct_375_plus` is filled for both.
- Class rank percents describe only students whose school reported a rank (`rank_submitted_pct` can be small).
- Aid: `_ftfy` = first-time full-time first-years, `_ft` = all full-time undergraduates. `pct_need_met_*` is the average
  percent of need met for students with need. `merit_recipients_*` counts only students WITHOUT need who got institutional
  non-need aid (CDS H2A row N, excludes athletic awards). `pct_ftfy_need_aid` and `pct_ftfy_merit_aid_no_need` are derived
  shares. The CDS has no "% receiving any aid" item; for that use IPEDS.
- `source_url` (always the college's own .edu file) and `retrieved_on`: show them as the source.
- For schools not in these tables, fall back to `ipeds_admissions` and say the detail is not available.

## Caveats

- Coverage is 147 of the 500 largest; mostly selective private colleges and large public universities. Many colleges
  post the CDS only as web pages or images, or not at all; those are not covered.
- A school's CDS can legitimately differ from IPEDS (different counting date); those schools were dropped rather than guessed.
- The CDS is self-reported by each college; we copy it, we do not audit it. A few files are internally
  inconsistent (for example Harvard 2025-26 reports more first-years with need fully met than with aid); the value is
  stored as printed.
- Aid year: section H2 describes the aid cohort the school chose to report, usually the fall before the CDS year
  (Fall 2024 in most 2025-26 files), sometimes the same fall. Say "2025-26 Common Data Set", not "2025-26 aid".
- Colleges that post the CDS section by section: `source_url` is the first file of the set (for example Carnegie
  Mellon's section A file), not always the file that holds the value. See docs/data/AUDIT_CDS.md.

## Refresh (yearly)

The CDS is annual; most colleges post the new year between November and March.

1. `python scripts/cds/check_cds_urls.py --out logs/cds_url_check.csv` re-checks every source link and lists schools whose page
   now links a newer CDS year (no download is opened, nothing is changed).
2. For those schools run the pipeline in a scratch folder (outside the repository), each step with `python -I`:
   `discover.py` (needs a search.json of candidate pages), `fetch.py`, `fetch.py WORKDIR VERIFY`, `fillall.py`,
   `ai_extract.py WORKDIR build` / `submit` / `collect` (needs ANTHROPIC_API_KEY; about 0.04 USD per school),
   `compare.py`, then `build_csv.py WORKDIR data`. Extra packages: pdfplumber, pypdf, anthropic, openpyxl, xlrd.
   When federal data for a newer fall is loaded (IPEDS ADM2024/ADM2025), add it to the federal check in `compare.py`.
3. `python backend/load_cds.py` (also step `load_cds` of `scripts/refresh_data.py`) loads the CSVs; then the usual copy
   to production (`scripts/copy_to_production.sh` copies every data table, so both CDS tables are included).
