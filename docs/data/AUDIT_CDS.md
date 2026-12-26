# Independent audit: Common Data Set tables (cds_admissions, cds_aid)

Data QA auditor, 2026-12-26. Branch audited: `origin/data-cds` at 81b083f (147 schools). Fixes pushed to
`data-cds` as 22f25c5. Claude API spend for this audit: **$0** (every re-check was done with code and by eye).

## Verdict: SHIP WITH FIXES

No wrong value was found in 2,127 stored values re-checked against the colleges' own files. The fixes below are about
provenance labels, one detection gap and a reload; none changes a number a user would see today.

## 1. Fresh random sample (40 colleges)

Sample: `random.Random('cds-audit-round2-2026-12-26').sample(147 ids, 40)`; the engineer's 30-school sample was not
recorded, so this is an independent draw. TCNJ (187134) refused the download (HTTP 403 to an automated client) and was
replaced by a second draw (Oregon State, 209542). Schools: 100663, 104151, 110583, 122612, 127060, 127565, 131469, 132657, 133650, 133669, 133951, 141060, 142115, 144050, 150400, 153603, 155399, 157085, 160977, 164748, 165015, 190415, 199102, 199281, 207500, 211440, 212009, 213385, 215293, 216764, 218663, 220978, 223232, 225627, 228723, 229027, 231174, 231712, 232186, 209542.

Each source file was re-downloaded from its `source_url` on the college's .edu site (one request per second, generic
client name, each file in its own folder, read only with `python -I`; nothing executed). Carnegie Mellon posts sections
separately, so its C and D files were also fetched from its CDS page.

Methods, deliberately different from the engineer's (pdfplumber plain text + Claude):
- **Fillable PDFs (8 schools):** the official CDS form-field values read with pypdf (e.g. `AP_RECD_1ST_N`,
  `EN_FRSH_GPA_3_P`, `FRSH_FT_ND_MET_P`, C7 `Q111_*`/`Q112_*`). Fully independent of any text layout.
- **Flattened PDFs (30) and Excel (2):** pdfplumber *layout* text / openpyxl cells, a separate label-line reader per
  item, H2 read by row letter (A, C, D, E, H, I, J, K, N, O) with column order checked, C11 column index recorded.
- **C7 ratings:** column of the check mark from character coordinates; for the 5 files that reader could not handle,
  and as a spot check of the reader on 2 more, the C7 table was rendered as an image and read by eye.
- Every item the automatic readers could not place (wrapped labels, garbled glyphs, 2-column layouts) was looked up by
  hand in the text.

| Field group | Values re-checked | Correct | Wrong | Note |
|---|---|---|---|---|
| C1 applicants / admits / enrolled, men / women | 262 | 262 | 0 | 7 totals are sums of gender rows, all confirmed |
| C2 waitlist | 59 | 59 | 0 | |
| C21/C22 early decision / early action | 23 | 23 | 0 | no ED/EA swap |
| C10 class rank | 165 | 165 | 0 | UTSA Excel fractions (0.16) correctly stored as 16 |
| C11 GPA bands (+ derived 3.75+) | 173 | 164 | 0 | 9 FIU values: see finding F3 |
| C12 average GPA / % submitting | 43 | 43 | 0 | |
| C7 factors | 535 | 535 | 0 | 132 form fields, 301 coordinates, 18 Excel, 84 by image |
| D2 transfers | 105 | 105 | 0 | |
| H2/H2A aid | 658 | 658 | 0 | first-year / all-undergraduate columns never swapped |
| Derived (admit_rate, pct_ftfy_need_aid, pct_ftfy_merit_aid_no_need) | 104 | 104 | 0 | recomputed |
| **Total** | **2,127** | **2,118 + 9 caveat** | **0** | |

Coverage: 879 of 2,902 fields in these 40 rows are empty. Most are items the school did not report (ED/EA, waitlist),
but the two-method rule also drops real values (e.g. Oregon State's whole H2 block, 16 of CSULB's C7 ratings). Empty
never means zero; it does mean the tables are thinner than the source.

## 2. Year labels, cohort, units, derived shares

- **Year:** for 37 of 40 files the C1 text ("enrolled ... in Fall 2025") matches `cds_year`. Three files print the
  year with unreadable glyphs (FAU, Kentucky, Texas A&M); their file names and the federal check agree with the label.
  Several files carry an old page header (CSULB, UChicago, UVM say "2024-25" in footers) but the C1 fall is 2025;
  the label correctly follows C1.
- **Cohort:** all C1/C10-C12 values are first-time, first-year degree-seeking, as the CDS defines them. H2 `_ftfy`
  values are first-time full-time first-years (FIU: 3,453 = full-time only, while C1 enrolled 5,854 includes part-time,
  as the CDS intends).
- **Aid year (labelling caveat):** H2 describes the cohort the school chose; most 2025-26 files say "if reporting on
  Fall 2024 cohort", Oregon State reports Fall 2025. Fixed in the table comment and docs (see Fixes).
- **Units:** percents are 0-100 everywhere (Excel fractions converted), `admit_rate` is 0-1, money in dollars
  (cents kept in the CSV, rounded to whole dollars by the INTEGER columns).
- **Derived shares:** all recomputed exactly. The `pct_ftfy_need_aid` comment said "awarded need-based aid"; H2 row D is
  "students with need awarded any aid". Comment corrected.

## 3. Systematic parser errors

None found: no shifted columns, no men/women swaps, no ED/EA swaps, GPA three-column tables always stored from the
"all enrolled students" column (index 3 of 3 in every such file), H2 first-year/all-undergraduate order always right.
A consistency scan of all 147 rows (gender sums, ED <= all, rank monotone, GPA bands ~100, H2 C >= D >= E, ftfy <= ft)
flagged 8 rows; 5 were opened and every one is printed that way in the source (Reed 341 admits of unknown sex,
Montclair waitlist admitted 1,129 > accepted 671, Harvard 936 fully met > 932 aided, TAMU-San Antonio E > D for
full-time, CSU Sacramento average grant > average package). CCNY refused the download.

## Findings (errors with evidence)

| # | Severity | Finding | Evidence | Status |
|---|---|---|---|---|
| F1 | Medium | `source_url` is the first file of a section-by-section posting, so it can point to a file that does not hold the value | Carnegie Mellon: `cds_2026_a-general-information-30sept2026.pdf` (2 pages, section A) cited for C1/C7/D values that are in the separate C and D files; Reed's aid row cites `CDS_secC_202526.pdf`; Richmond cites `CDS2025-2026SectionA.pdf` (not opened) | Open: build_csv.py has `source_urls` in compared.json; write the file holding C1 for cds_admissions and the H file for cds_aid (or add a `source_urls` column) and rebuild |
| F2 | Low-Med | The C1 residency-total row is skipped when the PDF has no space after "first-year", so a file whose gender rows and residency total disagree is not caught | FAU 2025-26: men 16,189 + women 27,512 = 43,701 (stored) but the residency row prints 41,299 (admits and enrolled agree). parse_cds.py `first-year\s+(.*?)` needs `\s*` | Open (changes the next build, so not patched blind); the stored 43,701 is the CDS's primary C1 item |
| F3 | Low | When only one GPA column is filled the parser takes it, even if it is the "submitted test scores" column | FIU fillable form: values only in `FRSH_GPA_SUBMIT_*_P`, the "all students" fields empty; stored 65 / 14 / 14 / 5 / 2 / 0 ... labelled as all first-years | Open: label as caveat or require the "all" column |
| F4 | Low | Database is one build behind the CSV on 2 money values | cds_aid 216287 avg_need_grant_ftfy CSV 74,043.46 vs DB 74,044; 243780 avg_aid_package_ft 15,103.45 vs 15,104 | Lead: rerun `python backend/load_cds.py` (also loads the corrected comments) |
| F5 | Low | Loader accepted any host containing ".edu" and would replace the tables with an empty CSV | `".edu" in host`; no row guard | **Fixed** 22f25c5 |
| F6 | Low | Aid year and `pct_ftfy_need_aid` labels | see section 2 | **Fixed** 22f25c5 (comments + docs) |

## 4. The 41 newer-year-only files

They passed nothing yet except being found; they lack a same-school earlier CDS for the year-aligned IPEDS check.
Empirical tolerances from the 103 loaded 2025-26/2026-27 schools (which did pass the strict check):

- |CDS admit rate - IPEDS fall 2024 admit rate|: median 1.6 points, 95th percentile 7.7, max 13.0 points.
- |CDS applicants / IPEDS fall 2023 applicants - 1|: median 10%, 95th percentile 31%, max 68%.

Recommended alternative check (all must pass): (a) the existing two-method agreement on applicants and admits;
(b) admit rate within 8 points of IPEDS fall 2024 and applicants within 35% of IPEDS fall 2023 (tighten to 25% of
fall 2024 once ADM2024 counts are loaded); (c) C1 text names the fall that matches `cds_year`; (d) the institution
name in the file matches the IPEDS name or campus (multi-campus systems: ASU, Pitt, OU, CUNY); (e) a hand check of
the three C1 numbers of every one of the 41 (about 120 numbers, under an hour, no API); (f) `federal_check` says
"wider tolerance" so the app can show it.

Risk estimate: (a) already stops misreads; the wider window would accept about 92% of good files and would still
reject a wrong-campus file in most cases. The remaining risks are a sibling campus with a similar size and admit
rate, and a prior-year file posted under a new name; (c) and (d) cover those. Expected residual: under 1 school in 41
with a wrong C1 series after (e). Recommendation: safe to add with (a)-(f); do not add on (b) alone. Not loaded.

## 5. Code review: silent failures and refresh safety

- `compare.py` caches parser results in `det_cache.json` keyed only by school and year; a corrected re-download of
  the same year reuses the old parse. Delete the cache (or key it by file hash) on refresh; the docs' "scratch
  folder" advice avoids it only if the folder is new.
- `parse_cds.c7_from_pdf` swallows every exception and returns nothing (safe: values stay empty, but a broken
  pdfplumber upgrade would silently empty C7 for all schools). Log the count of schools with no C7.
- `replace_table` drops and recreates the table; with the new row guard an empty or broken build can no longer wipe
  it. Both CSVs are read and checked before the database is opened.
- `check_row` does not test waitlist admitted <= offered (compare.py does); source quirks like Montclair exist, so
  leave it, but show the waitlist with its source.
- `check_cds_urls.py` only reports; it never changes data. Good.
- Tests: 22 pass on data-cds (19 before plus 3 new). ruff check passes; ruff format would reformat the pre-existing
  test file only.

## 6. Licensing and citation

The CDS is a public questionnaire; each college publishes its own answers. Facts (counts, percents) are not
copyrightable in the U.S., but the files' text and layout belong to the college, and the CDS template belongs to the
Common Data Set Initiative (College Board, Peterson's, U.S. News). So: store numbers, not the PDFs; always cite as
"Source: [College], Common Data Set [year], [source_url], retrieved [date]"; link the college's own file; do not imply
endorsement by the CDS Initiative or the college; keep using only .edu copies (no College Board or U.S. News
redistributions). Some sites refuse automated clients (TCNJ, CCNY returned 403): do not work around that; ask the
school or skip it.

## Lead to do before production

1. Rerun `python backend/load_cds.py` from data-cds (F4, new comments).
2. Fix F1 in build_csv.py and rebuild, or at least correct the CMU, Reed (aid) and Richmond URLs.
3. Decide F2/F3 (patch parser, rebuild, re-check FAU and FIU).
4. The 41 files only with checks (a)-(f) above.
