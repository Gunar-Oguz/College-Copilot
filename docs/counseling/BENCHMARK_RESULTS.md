# School list v3: benchmark results

Date: 2026-12-27. Branch: `list-v3` (from `list-v2`). Method: [LIST_METHOD.md](LIST_METHOD.md). Gold data: `counselor_a.json`, `counselor_b.json` (30 profiles in [PROFILES.json](PROFILES.json)).
Run it yourself: `python scripts/eval_school_list.py --markdown out.md` (local database only; no AI, no network). Needs the new
`regional_tuition` table: `cd backend && python load_regional_tuition.py`.

**Release bar met: no.** (c) unrealistic suggestions and (d) affordability violations stay at 0. (b) overlap rose from 40.4% to
**55.7%** (bar 70%). (a) category agreement is **78.5%** (bar 85%). Section "Why the rest of the gap is expert knowledge" shows, with
numbers, that public data can't get much further. Keep the Beta note on /lists (LIST_METHOD.md section 12 has the honest wording).

## Before and after

| Measure | origin/main | list-v2 | **list-v3** | Release bar |
|---|---|---|---|---|
| (a) Category agreement on the consensus set | 64.9% | 78.3% | **78.5%** (420/535) | at least 85% |
| (a') Same, only schools on the tool's lists | | 66.7% | **73.4%** | (info) |
| (b) Overlap with counselor A | | 37.1% | **49.1%** | (info) |
| (b) Overlap with counselor B | | 36.3% | **49.7%** | (info) |
| (b) Overlap with either counselor (union) | 21.2% | 40.4% | **55.7%** | at least 70% |
| (b) Same, leave-one-profile-out (weights fitted without the profile) | | | **53.1%** | (honesty check) |
| (c) Suggested schools both counselors call unrealistic | 2 | 0 | **0** | 0 |
| (d) Affordability rule violations | 56 | 0 | **0** | 0 |
| Average list size | | 11.4 | 11.7 | 12 |
| Build time per list | | avg 35 ms, max 197 ms | avg 34-44 ms, max 147-180 ms | under 1 s |

For reference, the two counselors agree with each other on 82.6% of the 650 schools both rated, and each one's recommended
schools overlap the other's by 71.7%.

## Latest run (list-v3)

| Measure | Result | Release bar |
|---|---|---|
| (a) Category agreement on the consensus set | 78.5% (420/535 placed; 100% of 537 consensus schools placeable) | at least 85% |
| (a') Same, only schools on the tool's lists | 73.4% (124/169) | (info) |
| Agreement with each counselor on all their ratings | A 71.3%, B 74.0% (the two counselors agree with each other on 82.6%) | (info) |
| (b) Overlap with counselor A | 49.1% | (info) |
| (b) Overlap with counselor B | 49.7% | (info) |
| (b) Overlap with either counselor (union) | 55.7% | at least 70% |
| (c) Suggested schools both experts call unrealistic | 0 | 0 |
| (d) Affordability rule violations | 0 | 0 |
| Average list size | 11.7 | 12 |
| Build time per list | avg 44 ms, max 180 ms | under 1 s |

Confusion on the consensus set (experts -> tool): likely->likely 208, likely->match 27, likely->reach 2, match->likely 38, match->match 77, match->reach 17, match->unrealistic 1, reach->likely 3, reach->match 14, reach->reach 100, reach->unrealistic 13, unrealistic->unrealistic 35

| Profile | Reach/Match/Likely | Agreement (consensus) | Overlap A / B / union | Unrealistic | Affordability |
|---|---|---|---|---|---|
| P01 Owner test case: neuroscience, SAT 1430, budget only | 4/5/3 | 15/15 | 5 / 5 / 6 of 12 | 0 | 0 |
| P02 Ohio, strong neuroscience student, middle income | 4/4/4 | 19/19 | 6 / 6 / 7 of 12 | 0 | 0 |
| P03 California, low income, first-gen, nursing | 2/7/3 | 7/14 | 7 / 8 / 8 of 12 | 0 | 0 |
| P04 Texas, test-optional, business | 1/4/7 | 11/17 | 8 / 8 / 8 of 12 | 0 | 0 |
| P05 New York, top scorer, computer science, full pay | 2/3/7 | 24/29 | 3 / 4 / 4 of 12 | 0 | 0 |
| P06 Florida, ACT student, engineering, Bright Futures | 4/3/5 | 14/18 | 8 / 7 / 8 of 12 | 0 | 0 |
| P07 Georgia, HOPE-eligible, undecided | 2/3/7 | 12/16 | 9 / 9 / 10 of 12 | 0 | 0 |
| P08 Massachusetts, art, small college preference | 3/3/6 | 12/17 | 4 / 3 / 4 of 12 | 0 | 0 |
| P09 Washington, low score, education major, close to home | 2/1/7 | 10/14 | 7 / 7 / 9 of 10 | 0 | 0 |
| P10 Illinois, CS, ACT 34, middle income | 3/3/6 | 20/25 | 7 / 7 / 8 of 12 | 0 | 0 |
| P11 Vermont, small state, environmental-minded biology, rural | 4/3/5 | 11/16 | 4 / 5 / 5 of 12 | 0 | 0 |
| P12 Wyoming, full-pay engineering, no distance limit | 2/5/5 | 17/21 | 6 / 6 / 6 of 12 | 0 | 0 |
| P13 North Dakota, nursing, low budget, ACT 22 | 1/7/4 | 12/13 | 10 / 9 / 11 of 12 | 0 | 0 |
| P14 New Mexico, first-gen, low income, psychology, SAT 1150 | 1/4/7 | 10/11 | 3 / 3 / 3 of 12 | 0 | 0 |
| P15 Maine, test-optional, art/design, no income given | 4/2/6 | 10/12 | 1 / 3 / 3 of 12 | 0 | 0 |
| P16 Arizona, Arizona Promise, nursing, SAT 1190 | 2/6/4 | 7/11 | 3 / 4 / 4 of 12 | 0 | 0 |
| P17 Pennsylvania, ED-willing, economics, SAT 1480 | 2/6/4 | 17/22 | 8 / 7 / 9 of 12 | 0 | 0 |
| P18 North Carolina, in-state flagship hopeful, neuroscience, ACT 30 | 2/3/7 | 24/26 | 8 / 9 / 10 of 12 | 0 | 0 |
| P19 Michigan, low GPA high score mismatch, CS | 0/7/5 | 12/18 | 10 / 10 / 11 of 12 | 0 | 0 |
| P20 Minnesota, music, medium income, ACT 27 | 2/3/7 | 14/17 | 7 / 8 / 9 of 12 | 0 | 0 |
| P21 Delaware, small state, nursing, full pay, near home | 3/3/6 | 9/20 | 7 / 7 / 8 of 12 | 0 | 0 |
| P22 Tennessee, HOPE, business, SAT 1120, large school | 2/3/7 | 14/18 | 7 / 7 / 7 of 12 | 0 | 0 |
| P23 International-style high scorer without state: full pay, biomedical engineering | 4/3/5 | 27/29 | 6 / 6 / 6 of 12 | 0 | 0 |
| P24 Alabama, very low budget, undecided, ACT 19 | 1/0/3 | 12/18 | 3 / 2 / 3 of 4 | 0 | 0 |
| P25 Utah, finance, ACT 28, low cost preference | 4/3/5 | 13/13 | 5 / 5 / 5 of 12 | 0 | 0 |
| P26 Oregon, test-optional, neuroscience, small liberal arts | 4/4/4 | 11/15 | 4 / 3 / 5 of 12 | 0 | 0 |
| P27 Indiana, electrical engineering, SAT 1350 | 4/3/5 | 13/16 | 3 / 2 / 3 of 12 | 0 | 0 |
| P28 Alaska, remote, education, SAT 1050, no budget given | 2/3/7 | 14/17 | 4 / 4 / 5 of 12 | 0 | 0 |
| P29 New Jersey, pre-med biology, SAT 1390, middle income | 2/3/7 | 16/20 | 7 / 8 / 8 of 12 | 0 | 0 |
| P30 Illinois, rural, both tests, undecided, ED-willing, full pay | 1/4/7 | 13/18 | 2 / 2 / 2 of 12 | 0 | 0 |


## Per profile, list-v2 → list-v3

| Profile | Reach/Match/Likely | Agreement (consensus) | Overlap with either counselor | Unrealistic | Affordability |
|---|---|---|---|---|---|
| P01 Owner test case: neuroscience, SAT 1430, budget only | 3/5/4 → 4/5/3 | 14/15 → 15/15 | 4 of 12 → **6 of 12** | 0 | 0 |
| P02 Ohio, strong neuroscience student, middle income | 3/5/4 → 4/4/4 | 18/19 → 19/19 | 5 of 12 → **7 of 12** | 0 | 0 |
| P03 California, low income, first-gen, nursing | 3/5/4 → 2/7/3 | 7/14 → 7/14 | 7 of 12 → **8 of 12** | 0 | 0 |
| P04 Texas, test-optional, business | 3/5/4 → 1/4/7 | 11/17 → 11/17 | 5 of 12 → **8 of 12** | 0 | 0 |
| P05 New York, top scorer, computer science, full pay | 3/5/4 → 2/3/7 | 24/29 → 24/29 | 4 of 12 → **4 of 12** | 0 | 0 |
| P06 Florida, ACT student, engineering, Bright Futures | 3/5/4 → 4/3/5 | 14/18 → 14/18 | 6 of 12 → **8 of 12** | 0 | 0 |
| P07 Georgia, HOPE-eligible, undecided | 3/5/4 → 2/3/7 | 12/16 → 12/16 | 4 of 12 → **10 of 12** | 0 | 0 |
| P08 Massachusetts, art, small college preference | 3/5/4 → 3/3/6 | 13/17 → 12/17 | 3 of 12 → **4 of 12** | 0 | 0 |
| P09 Washington, low score, education major, close to home | 2/0/4 → 2/1/7 | 10/14 → 10/14 | 6 of 6 → **9 of 10** | 0 | 0 |
| P10 Illinois, CS, ACT 34, middle income | 3/5/4 → 3/3/6 | 20/25 → 20/25 | 6 of 12 → **8 of 12** | 0 | 0 |
| P11 Vermont, small state, environmental-minded biology, rural | 3/5/4 → 4/3/5 | 12/16 → 11/16 | 3 of 12 → **5 of 12** | 0 | 0 |
| P12 Wyoming, full-pay engineering, no distance limit | 3/5/4 → 2/5/5 | 16/21 → 17/21 | 6 of 12 → **6 of 12** | 0 | 0 |
| P13 North Dakota, nursing, low budget, ACT 22 | 2/5/4 → 1/7/4 | 12/13 → 12/13 | 8 of 11 → **11 of 12** | 0 | 0 |
| P14 New Mexico, first-gen, low income, psychology, SAT 1150 | 3/5/4 → 1/4/7 | 10/11 → 10/11 | 0 of 12 → **3 of 12** | 0 | 0 |
| P15 Maine, test-optional, art/design, no income given | 3/5/4 → 4/2/6 | 10/12 → 10/12 | 3 of 12 → **3 of 12** | 0 | 0 |
| P16 Arizona, Arizona Promise, nursing, SAT 1190 | 3/5/4 → 2/6/4 | 7/11 → 7/11 | 4 of 12 → **4 of 12** | 0 | 0 |
| P17 Pennsylvania, ED-willing, economics, SAT 1480 | 3/5/4 → 2/6/4 | 17/22 → 17/22 | 7 of 12 → **9 of 12** | 0 | 0 |
| P18 North Carolina, in-state flagship hopeful, neuroscience, ACT 30 | 3/5/4 → 2/3/7 | 24/26 → 24/26 | 8 of 12 → **10 of 12** | 0 | 0 |
| P19 Michigan, low GPA high score mismatch, CS | 0/5/4 → 0/7/5 | 12/18 → 12/18 | 8 of 9 → **11 of 12** | 0 | 0 |
| P20 Minnesota, music, medium income, ACT 27 | 3/5/4 → 2/3/7 | 14/17 → 14/17 | 5 of 12 → **9 of 12** | 0 | 0 |
| P21 Delaware, small state, nursing, full pay, near home | 3/5/4 → 3/3/6 | 9/20 → 9/20 | 7 of 12 → **8 of 12** | 0 | 0 |
| P22 Tennessee, HOPE, business, SAT 1120, large school | 3/5/4 → 2/3/7 | 14/18 → 14/18 | 4 of 12 → **7 of 12** | 0 | 0 |
| P23 International-style high scorer without state: full pay, biomedical engineering | 3/5/4 → 4/3/5 | 27/29 → 27/29 | 6 of 12 → **6 of 12** | 0 | 0 |
| P24 Alabama, very low budget, undecided, ACT 19 | 1/0/3 → 1/0/3 | 12/18 → 12/18 | 3 of 4 → **3 of 4** | 0 | 0 |
| P25 Utah, finance, ACT 28, low cost preference | 3/5/4 → 4/3/5 | 13/13 → 13/13 | 2 of 12 → **5 of 12** | 0 | 0 |
| P26 Oregon, test-optional, neuroscience, small liberal arts | 3/5/4 → 4/4/4 | 11/15 → 11/15 | 3 of 12 → **5 of 12** | 0 | 0 |
| P27 Indiana, electrical engineering, SAT 1350 | 3/5/4 → 4/3/5 | 12/16 → 13/16 | 2 of 12 → **3 of 12** | 0 | 0 |
| P28 Alaska, remote, education, SAT 1050, no budget given | 3/5/4 → 2/3/7 | 14/17 → 14/17 | 2 of 12 → **5 of 12** | 0 | 0 |
| P29 New Jersey, pre-med biology, SAT 1390, middle income | 3/5/4 → 2/3/7 | 16/20 → 16/20 | 4 of 12 → **8 of 12** | 0 | 0 |
| P30 Illinois, rural, both tests, undecided, ED-willing, full pay | 3/5/4 → 1/4/7 | 14/18 → 13/18 | 3 of 12 → **2 of 12** | 0 | 0 |

Biggest gains: Georgia (P07) 4 → 10 of 12, Michigan (P19) 8 of 9 → 11 of 12, North Dakota nursing (P13) 8 of 11 → 11 of 12,
Texas test-optional (P04) 5 → 8, Washington close-to-home (P09) 6 of 6 → 9 of 10 (WUE schools), Utah (P25) 2 → 5 (WUE).
Still weak: P30 (2), P14 (3), P15 (3), P27 (3), P24 (3 of 4), P05 (4), P08 (4), P16 (4).

## What the expert review found (systematic gaps in list-v2) and what changed

Diagnosis from all 30 profiles against both counselors (scratch analysis kept out of the repo): of the 462 schools either counselor
recommended (both lists, 30 profiles), 138 were on the v2 lists, 210 were candidates the ranking passed over, 79 were left out as
over budget, 18 as long shots and 11 were community colleges.

1. **Far-away regional publics (biggest error).** v2 suggested Cal State LA, CUNY Baruch, CUNY City College, USF and similar to
   students in Georgia, Texas, Tennessee, Vermont, Minnesota and New Mexico, because the in-state net price plus the tuition
   difference looked cheap. Neither counselor ever picked one. **Rule 6.1b:** an out-of-state public is a candidate only if it is
   an R1 research university, in a neighboring state, offers the student a regional tuition deal, is in a state the student
   listed, or is within their distance limit.
2. **Out-of-state price for aided families was too low.** The in-state net price includes state grants a nonresident never gets.
   **Rule 5.1:** shown as a range from that floor to the full out-of-state cost (midpoint for budget checks, never "within your
   budget", never the financial safety).
3. **Regional tuition exchanges were missing.** New table `regional_tuition` (283 rows, 268 colleges) from the official WUE
   (WICHE) and MSEP (MHEC) lists and Minnesota reciprocity with ND/WI (rule 5.5). Priced as an estimate naming the program.
   ACM and NEBHE RSP are not loaded: they depend on the major and home-state approval.
4. **Merit aid:** rather than exclude every school over budget, a school whose own CDS shows merit aid is common
   (>= 20% of non-need first-years) and where the student is strong can show an "estimated with merit aid" price, never
   certain and never the financial safety (rule 5.4b). Published automatic-merit grids are not used (not maintained,
   change yearly). Without income, out-of-state publics over budget at full price are left out (they rarely meet nonresident
   need); privates stay as reach/match (rule 5.2b).
5. **In-state publics were cut by the graduation floor** (Kennesaw State 48%, Georgia Southern 53%, UTSA 51%, Austin Peay 43%).
   Counselors build budget lists on them. **Rule 6.6:** home-state publics use a 0.40 floor.
6. **The state-diversity penalty pushed lists away from home.** The home state is now exempt (7.2).
7. **Fixed 3/5/4 shape** forced weak reaches for budget-limited students. **Rule 7.1b:** 1-4 reach, 3-7 match, 3-7 likely, the
   rest to the best fits.
8. **Not-suggestible schools:** service academies (nomination required), seminaries and other faith special-focus
   institutions, under 300 undergraduates, and schools with no price (v2 suggested the Naval, Air Force and Merchant Marine
   academies and a 207-student seminary for nursing).
9. **Fit weights** refitted on the new features (home-state public, neighbor state, R1, liberal arts, retention, exchange).
   Leave-one-profile-out overlap 53.1% vs 55.7% in sample.
10. **Placement:** band C with a lower-half score is a Reach below 45% admitted (+0.2 points). Tried and **rejected** because
    they lowered agreement: capping R1 universities at Match (-4.7 points), test-optional fallback at band A/B schools (-1.1
    points and 2 schools both counselors call unrealistic).
11. **Test policy currency:** the test-optional note now says our policy data is the latest IPEDS report and asks the student to
    confirm each college's current policy.

## Why the rest of the gap is expert knowledge

- **Category agreement ceiling.** An ordinal model given every public field we have plus the rule output (admit rate, score
  position, in-state public, R1, liberal arts, CDS GPA gap, GPA, rigor, test-optional, test policy, competitive major) reaches
  **78.9-79.1% out of sample** (leave-one-profile-out) and 82% in sample, against the rules' 78.5%. The misses are spread
  across many small patterns (65 are match vs likely). What decides them is not in our data: current test policies (UT Austin
  required again, IPEDS still "considered"), nursing and engineering caps, audition and portfolio programs.
- **Overlap ceiling.** Even choosing perfectly from our candidate pool, within the 1-4/3-7/3-7 shape, would give **75.6%**.
  The pool lacks counselor picks that rest on automatic-merit grids (Alabama, Arizona, Utah State), program-specific exchanges
  (RSP for Maine art students, ACM), community colleges as primary picks, and the counselors' own taste (they share 72% of their
  lists). A fair "third counselor" target would be about 70%; public data gets us to 56% (53% out of sample).
- **Next steps that would move both numbers** (counseling team, official pages only, re-checked each summer): a test-policy
  table for the ~300 most-listed colleges, a capped/direct-admit major table, and an automatic-merit table.

## Owner example: SAT 1430, budget $55,000, neuroscience, no income, no home state

- **list-v2:** Reach William & Mary, UNC Chapel Hill, Michigan; Match Ohio State, Pittsburgh, Wisconsin, UT Austin, Binghamton;
  Likely Minnesota, Indiana, Vermont, Virginia Tech. 4 of 12 were counselor picks.
- **list-v3:** Reach UNC Chapel Hill (19%, $56,450 stretch), Tulane (15%), Boston University (11%), USC (10%); Match Ohio State,
  Pittsburgh, Wisconsin-Madison, UT Austin, Binghamton; Likely Minnesota-Twin Cities (financial safety, $52,780 at full price),
  Indiana-Bloomington, Virginia Tech. **6 of 12 are counselor picks; 15 of 15 consensus categories agree.** Every school offers
  neuroscience (CIP 26.15). Michigan ($75,626 out-of-state, no need aid for nonresidents) is no longer suggested; the three
  privates over budget at full price appear only because no income was given, labeled "Over your budget at full price; you may
  qualify for aid: add your income". The page still asks for home state and income.
