# School list v2: benchmark results

Date: 2026-12-27. Branch: `list-v2`. Method: [LIST_METHOD.md](LIST_METHOD.md). Gold data: `counselor_a.json`, `counselor_b.json` (30 profiles in [PROFILES.json](PROFILES.json)).
Run it yourself: `python scripts/eval_school_list.py --markdown out.md` (local database only; no AI, no network).

**Release bar met: no.** Measures (c) unrealistic suggestions and (d) affordability violations are at 0, but (a) category
agreement is 78.3% (bar 85%) and (b) overlap is 40.4% (bar 70%). The Beta note stays on /lists.

## Before and after

| Measure | origin/main list builder | list-v2 |
|---|---|---|
| (a) Category agreement on the consensus set | 64.9% | **78.3%** |
| (b) Overlap with either counselor (union) | 21.2% | **40.4%** |
| (c) Suggested schools both counselors call unrealistic | 2 | **0** |
| (d) Affordability rule violations | 56 | **0** |
| Build time per list | | avg 35 ms, max 197 ms |

For reference, the two counselors agree with each other on 82.6% of the 650 schools both rated, and each one's
recommended schools overlap the other's by 71.7%. 85% agreement is above what two experts reach with each other.

## Latest run

| Measure | Result | Release bar |
|---|---|---|
| (a) Category agreement on the consensus set | 78.3% (419/535 placed; 100% of 537 consensus schools placeable) | at least 85% |
| (a') Same, only schools on the tool's lists | 66.7% (82/123) | (info) |
| Agreement with each counselor on all their ratings | A 70.9%, B 74.2% (the two counselors agree with each other on 82.6%) | (info) |
| (b) Overlap with counselor A | 37.1% | (info) |
| (b) Overlap with counselor B | 36.3% | (info) |
| (b) Overlap with either counselor (union) | 40.4% | at least 70% |
| (c) Suggested schools both experts call unrealistic | 0 | 0 |
| (d) Affordability rule violations | 0 | 0 |
| Average list size | 11.4 | 12 |
| Build time per list | avg 35 ms, max 197 ms | under 1 s |

Confusion on the consensus set (experts -> tool): likely->likely 208, likely->match 27, likely->reach 2, match->likely 38, match->match 81, match->reach 13, match->unrealistic 1, reach->likely 3, reach->match 19, reach->reach 95, reach->unrealistic 13, unrealistic->unrealistic 35

| Profile | Reach/Match/Likely | Agreement (consensus) | Overlap A / B / union | Unrealistic | Affordability |
|---|---|---|---|---|---|
| P01 Owner test case: neuroscience, SAT 1430, budget only | 3/5/4 | 14/15 | 4 / 4 / 4 of 12 | 0 | 0 |
| P02 Ohio, strong neuroscience student, middle income | 3/5/4 | 18/19 | 5 / 4 / 5 of 12 | 0 | 0 |
| P03 California, low income, first-gen, nursing | 3/5/4 | 7/14 | 6 / 6 / 7 of 12 | 0 | 0 |
| P04 Texas, test-optional, business | 3/5/4 | 11/17 | 5 / 5 / 5 of 12 | 0 | 0 |
| P05 New York, top scorer, computer science, full pay | 3/5/4 | 24/29 | 3 / 4 / 4 of 12 | 0 | 0 |
| P06 Florida, ACT student, engineering, Bright Futures | 3/5/4 | 14/18 | 6 / 5 / 6 of 12 | 0 | 0 |
| P07 Georgia, HOPE-eligible, undecided | 3/5/4 | 12/16 | 4 / 4 / 4 of 12 | 0 | 0 |
| P08 Massachusetts, art, small college preference | 3/5/4 | 13/17 | 3 / 3 / 3 of 12 | 0 | 0 |
| P09 Washington, low score, education major, close to home | 2/0/4 | 10/14 | 6 / 5 / 6 of 6 | 0 | 0 |
| P10 Illinois, CS, ACT 34, middle income | 3/5/4 | 20/25 | 6 / 6 / 6 of 12 | 0 | 0 |
| P11 Vermont, small state, environmental-minded biology, rural | 3/5/4 | 12/16 | 2 / 3 / 3 of 12 | 0 | 0 |
| P12 Wyoming, full-pay engineering, no distance limit | 3/5/4 | 16/21 | 6 / 6 / 6 of 12 | 0 | 0 |
| P13 North Dakota, nursing, low budget, ACT 22 | 2/5/4 | 12/13 | 7 / 7 / 8 of 11 | 0 | 0 |
| P14 New Mexico, first-gen, low income, psychology, SAT 1150 | 3/5/4 | 10/11 | 0 / 0 / 0 of 12 | 0 | 0 |
| P15 Maine, test-optional, art/design, no income given | 3/5/4 | 10/12 | 3 / 1 / 3 of 12 | 0 | 0 |
| P16 Arizona, Arizona Promise, nursing, SAT 1190 | 3/5/4 | 7/11 | 3 / 4 / 4 of 12 | 0 | 0 |
| P17 Pennsylvania, ED-willing, economics, SAT 1480 | 3/5/4 | 17/22 | 6 / 5 / 7 of 12 | 0 | 0 |
| P18 North Carolina, in-state flagship hopeful, neuroscience, ACT 30 | 3/5/4 | 24/26 | 8 / 8 / 8 of 12 | 0 | 0 |
| P19 Michigan, low GPA high score mismatch, CS | 0/5/4 | 12/18 | 7 / 8 / 8 of 9 | 0 | 0 |
| P20 Minnesota, music, medium income, ACT 27 | 3/5/4 | 14/17 | 4 / 5 / 5 of 12 | 0 | 0 |
| P21 Delaware, small state, nursing, full pay, near home | 3/5/4 | 9/20 | 6 / 6 / 7 of 12 | 0 | 0 |
| P22 Tennessee, HOPE, business, SAT 1120, large school | 3/5/4 | 14/18 | 4 / 4 / 4 of 12 | 0 | 0 |
| P23 International-style high scorer without state: full pay, biomedical engineering | 3/5/4 | 27/29 | 6 / 6 / 6 of 12 | 0 | 0 |
| P24 Alabama, very low budget, undecided, ACT 19 | 1/0/3 | 12/18 | 3 / 2 / 3 of 4 | 0 | 0 |
| P25 Utah, finance, ACT 28, low cost preference | 3/5/4 | 13/13 | 2 / 2 / 2 of 12 | 0 | 0 |
| P26 Oregon, test-optional, neuroscience, small liberal arts | 3/5/4 | 11/15 | 2 / 2 / 3 of 12 | 0 | 0 |
| P27 Indiana, electrical engineering, SAT 1350 | 3/5/4 | 12/16 | 2 / 2 / 2 of 12 | 0 | 0 |
| P28 Alaska, remote, education, SAT 1050, no budget given | 3/5/4 | 14/17 | 2 / 1 / 2 of 12 | 0 | 0 |
| P29 New Jersey, pre-med biology, SAT 1390, middle income | 3/5/4 | 16/20 | 3 / 4 / 4 of 12 | 0 | 0 |
| P30 Illinois, rural, both tests, undecided, ED-willing, full pay | 3/5/4 | 14/18 | 3 / 2 / 3 of 12 | 0 | 0 |


## Owner example: SAT 1430, budget $55,000, neuroscience, no income, no home state

**Before (origin/main):**
- Reach: Massachusetts Institute of Technology (5%, $20,111 average); Princeton University (5%, $6,128 average); California Institute of Technology (3%, $16,075 average); Yale University (4%, $23,777 average); Columbia University in the City of New York (4%, $21,590 average).
- Match: College of the Holy Cross (18%, $38,782 average); Case Western Reserve University (37%, $41,190 average); Lafayette College (31%, $34,433 average); Santa Clara University (48%, $50,062 average); Kenyon College (31%, $38,512 average).
- Safety: The University of the South (57%, $27,872 average); Muhlenberg College (72%, $28,905 average); St Lawrence University (54%, $28,651 average); Drake University (64%, $29,127 average); Saint Louis University (75%, $24,398 average).
- Problems: five single-digit admit-rate schools as reaches, "within your budget" on aided students' average net price
  without knowing the income, 5/5/5 shape, no likely-school checks, no mention that home state and income are missing.

**After (list-v2):** 3 reach / 5 match / 4 likely, every school offers a bachelor's in Neurobiology and Neurosciences (CIP 26.15).
- Reach (easiest first): William & Mary; University of North Carolina at Chapel Hill; University of Michigan-Ann Arbor.
- Match: Ohio State; Pittsburgh; Wisconsin-Madison; UT Austin; Binghamton.
- Likely: Minnesota-Twin Cities; Indiana-Bloomington; Vermont; Virginia Tech.
- Prices are the full cost of attendance (out of state), never "within budget"; the list asks for home state and income.
  Duke, Northwestern, Johns Hopkins and similar are left out as long shots (21 schools), and 62 are over budget at full price.
- Agreement with the counselors' consensus categories for this profile: 14 of 15.

## What changed during calibration (general rules only, no per-profile or per-school code)

1. Placement grid: band B (20-35% admitted) with a score in the upper half of the middle 50% is a Match (both counselors);
   band A stays Reach only, and a score more than a quarter of the range below p25 at band A is a long shot.
2. Selective schools with no score comparison (test-optional student or no published range) need a strong GPA or score
   (band A: GPA 3.9 / SAT 1300; band B: 3.75 / 1200), else long shot. GPA under 3.0 makes band C a long shot.
3. Test-optional fallback (placing a weak score as a non-submitter) only at bands C-E, never A/B.
4. Competitive majors (nursing, CS, engineering) step one category harder at large publics and schools under 35% admitted
   with 100+ graduates a year in the major.
5. Fit weights calibrated by logistic regression on which candidates the counselors recommended (graduation rate,
   home-state public, distance, size, program size, preferences); prestige and outside rankings are not used.
6. Price wording: "within your budget" only with an income bracket or full pay; no income means full cost of attendance;
   the aided-students average is labelled an estimate and is never used to call a likely school affordable.

## What blocks the 85% / 70% bars

- **Knowledge outside public data.** The counselors use automatic merit scholarships (Alabama, Arizona, Utah),
  regional tuition deals (WUE, Academic Common Market), program-level caps (nursing direct admit) and current test
  policies (UT Austin requires scores again; IPEDS still lists it as test-optional). Most category misses are one step
  apart: 65 of the 116 consensus misses are match vs likely, 32 are reach vs match, and 14 are reach vs unrealistic.
- **Our affordability rule is stricter than the counselors.** 98 counselor-recommended schools have a certain price over
  the family's budget (they count on merit aid we can't see); the method excludes those, so overlap can't reach 70%.
- **Picks are personal.** A model fitted to the counselors' own picks using every column we have reaches about 50% top-12
  agreement; the two counselors overlap only 71.7% with each other.
- **Thin profiles.** P09, P24 and P19 get short lists because the budget, distance and GPA rules leave few schools that are
  both realistic and affordable; the list says why instead of padding with long shots.

Next steps that would move the numbers: a merit-aid table (automatic awards by score/GPA), a regional-tuition table,
and a current test-policy table maintained by the counseling team.
