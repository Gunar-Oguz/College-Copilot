# CollegeCopilot list method: building a balanced college list from our data

Author: Lead College Admissions Counselor (CollegeCopilot team), 2026-12-27.
Status: method specification for the next version of backend/school_list.py and frontend/lists.html. No code was changed.
Benchmark: [PROFILES.json](PROFILES.json) (30 student profiles in the input format defined in section 2).

## 0. What went wrong, and the rules this method follows

The owner's test (SAT 1430, budget $55,000, neuroscience, no income, no state) showed four failures:

| Failure | Cause in the current code | Rule in this method |
|---|---|---|
| Major ignored | `major_words()` searches program names for "neuroscience"; CIP 26.15 is named "Neurobiology and Neurosciences" | Majors map to CIP codes (section 4); program strength comes from `program_awards` counts |
| Reaches were 3-6% schools far above the student's scores | Every school under 15% admit is a reach "whatever the scores", then groups are sorted by `copilot_score` (which contains a selectivity term) | A reach must be reachable: the score must be inside or near the middle 50% (section 3.5). Ranking never uses selectivity or prestige (section 6) |
| "Within your budget" for Duke (~$87K cost of attendance) | Without income, the all-income average net price (aided students only) was compared to the budget | Without income, price = cost of attendance; the words "within your budget" need a known income or full-pay status (section 5) |
| Matches/safeties = small privates, no publics | Sorting by `copilot_score`; no diversity rule | Fit ranking + diversity rules: in-state publics, size and type mix, a financial safety (sections 6-7) |

Principles (from the professional literature, section 10):
1. **Every school on the list should be one the student would be happy to attend** and can afford. A safety the family cannot pay for is not a safety (NACAC; Clark and Barnard).
2. **Placement is a probability statement, not a ranking.** Schools admitting under 20% are reaches for every applicant: at those schools most applicants with top scores are denied (Chetty, Deming and Friedman 2023; NACAC State of College Admission: grades, rigor and scores are necessary, not sufficient).
3. **Honesty about the data.** Each line on the page says which data it rests on and what we do not know (GPA at most schools, major caps, merit aid at most schools). When data are missing, the method chooses the more cautious category, never the more flattering one.
4. **No prestige-first sorting.** Fit (academic, major, money, outcomes, preferences) decides which schools are shown.

## 1. Data the method uses (all local, read-only; verified 2026-12-27)

| Table.column | Source / year | Coverage (bachelor's-granting schools, latest Scorecard year 2024-25 = 2,667) | Use |
|---|---|---|---|
| `schools.admission_rate`, `ipeds_admissions.admit_rate` | Scorecard 2024-25 / IPEDS 2023-24 | 1,697 with rate > 0 | Admit band. Use `ipeds_admissions.admit_rate` first (same year as the score ranges), else `schools.admission_rate`. 0 = reporting error, treat as missing |
| `ipeds_admissions.sat_reading_25th/75th, sat_math_25th/75th` | IPEDS 2023-24 | 981 | SAT range (sum of section percentiles, see 3.2) |
| `ipeds_admissions.act_composite_25th/75th` | IPEDS 2023-24 | 963 | ACT range |
| `ipeds_admissions.test_score_policy` | IPEDS | Required 100 / Considered but not required 1,100 / Not considered 772 (all levels) | Test-optional and test-blind rules |
| `ipeds_admissions.sat_submit_rate`, `act_submit_rate` | IPEDS | ~1,165 | Test-optional inflation of reported ranges (3.3) |
| `ipeds_profile.open_admission` | IPEDS | 593 open | Open admission = admission safety |
| `cds_admissions.gpa_average`, `gpa_pct_*`, `factor_*`, `ed_applicants/ed_admits`, `ea_*` | Each college's Common Data Set 2023-24 to 2026-27 | 167 schools; GPA average 90; GPA distribution 70; ED counts 37 | GPA position (3.4), ED/EA rates (3.8), factor wording |
| `ipeds_enrollment.first_year_in_state_share` | IPEDS 2023-24 | 1,245 | In-state vs out-of-state at publics (3.6) |
| `schools.cost_net_price_income_*` (5 brackets), `cost_avg_net_price` | Scorecard | 2,133 (0-30K) to 1,847 (110K+); average 2,185 | Net price for the family's bracket (5) |
| `ipeds_costs.total_price_in_state_on_campus`, `total_price_out_of_state_on_campus`, `tuition_fees_*` | IPEDS 2023-24 | 1,691 | Cost of attendance (full pay) |
| `cds_aid.pct_ftfy_merit_aid_no_need`, `avg_merit_award_ftfy`, `pct_need_met_ftfy` | CDS | 133 merit, 147 need met | Merit-aid likelihood and need met, only where reported (5.4) |
| `ipeds_profile.net_price_calculator_url` | IPEDS | most schools | Link on every card |
| `program_awards` (cip_code 4-digit "26.15", credential_level 3 = bachelor's, `awards_latest` 2023-24, `awards_prior` 2022-23) | Scorecard field of study (IPEDS Completions), Oct 2026 release | 66,069 bachelor's rows; 312 schools award 26.15 | Major offered + program size (4) |
| `programs.earnings_median_4yr`, `debt_median` (cip "26.15"-style, credential_level 3, year 2024-25) | Scorecard field of study | partial (privacy-suppressed for small programs) | Program outcomes (6.4) |
| `program_accreditation` (DAPIP) | ED, Oct 2026 | CCNE 1,850, ACEN 1,552 program rows | Nursing: CCNE/ACEN/NLN CNEA accreditation |
| `school_designations` | AACSB, PBK, CTCL, QuestBridge, Posse | 557 AACSB | Business: AACSB; low-income: QuestBridge note |
| `schools.completion_rate`, `retention_rate`, `earnings_median_10yr`; `ipeds_outcomes.bachelor_grad_rate_6yr`, `grad_rate_pell` | Scorecard / IPEDS | ~2,000 | Outcomes and quality floor (6.4, 6.6) |
| `ipeds_profile.locale`, `schools.student_size`, `ownership`, `latitude/longitude`, `zip_codes` | IPEDS / Scorecard / Census | most | Preferences |
| `school_deadlines` | Official admissions pages, Fall 2027 | 208 regular, 190 EA, 115 ED | Deadline line on the card |
| `state_aid_programs` | State agencies 2026-27 | 23 programs, 17 states | Home-state aid note |
| `closed_schools`, `heightened_cash_monitoring` | FSA | | Exclusions |

**Data we do not have** (the page must not pretend otherwise): admitted-student GPA outside the 167 CDS schools; rigor/course data for any school; admit rates by major, direct-admit or capped-major status; in-state vs out-of-state admit rates (only the in-state share of enrolled first-years); merit scholarship criteria; admit rates by ED/EA outside CDS; demonstrated-interest policy outside CDS (`factor_applicant_interest`).

Data defect found while writing this method: **`zip_codes` has no rows for MA, CT, RI, NH, VT, ME, NJ or PR** (ZIP codes starting with 0 were probably lost as integers). Students there cannot use distance or ZIP-derived home state. Fix before the new list ships; the benchmark has profiles that catch it.

## 2. Student inputs

### 2.1 Required (the list is not built without them)

| Field | Values | Why |
|---|---|---|
| `home_state` | 2-letter code, or `"INTL"` | In-state publics, out-of-state price, state aid. If only `home_zip` is given, derive it. Without a home state the page asks for it; if the user insists, every public is priced at out-of-state cost and no in-state rules apply |
| `intended_major` | text or `"undecided"` | Major mapping (4). "Undecided" is a valid answer |
| At least one of: `sat`, `act`, `gpa_unweighted`, or `test_optional_intent=true` | | An academic anchor. Without any, see 3.10 |

### 2.2 Strongly recommended (the page explains the effect of leaving them out)

| Field | Values | Effect when missing |
|---|---|---|
| `family_income` | dollars/year, or bracket key `0_30k`, `30_48k`, `48_75k`, `75_110k`, `110k_plus` | Price = cost of attendance; no "within budget" claims based on aid (5) |
| `full_pay` | bool | true = family will pay cost of attendance without need-based aid (income irrelevant) |
| `budget` | dollars/year the family can pay (all costs, before loans) | No financial-fit filter; financial fit shown as price only |
| `sat` (400-1600, best total or superscore) and/or `act` (1-36) | | 3.2 |
| `gpa_unweighted` (0-4.0) | | Used against CDS GPA where present, and as a cap (3.4) |
| `test_optional_intent` | bool | true = student will not send scores; scores are not used at schools that do not require them |

### 2.3 Optional

| Field | Values | Use |
|---|---|---|
| `gpa_weighted` | 0-5.0 | Shown only; CDS GPA definitions vary (many schools report weighted, some unweighted). Used only when `gpa_unweighted` is missing, as `min(weighted, 4.0)` minus 0.15 |
| `rigor` | `most` (most demanding courses available), `very`, `rigorous`, `standard` | Cap rule 3.4 (counselor-report scale used by the Common App School Report) |
| `home_zip` | 5 digits (string, keep leading zero) | Distance |
| `max_distance_miles` | 1-3000 | Hard filter |
| `regions` / `states` | list | Hard filter when given as "only"; soft preference when "prefer" (`state_mode: "only" \| "prefer"`) |
| `size_pref` | `small` (<5,000 undergrads), `medium` (5,000-14,999), `large` (15,000+), list allowed | Soft preference (6.5) unless `size_mode: "only"` |
| `setting_pref` | `city`, `suburb`, `town`, `rural` (first word of `ipeds_profile.locale`) | Soft preference |
| `ownership_pref` | `public`, `private`, `any` | Hard filter when given |
| `ed_willing` | bool | ED notes (3.8) |
| `first_gen`, `pell_eligible` | bool | Show `grad_rate_pell`, QuestBridge/Posse notes; never used in placement |
| `exclude_ids`, `pin_ids` | lists | User-pinned schools are placed and shown in the right group even if the fit rank would not choose them |

Validation: SAT must be a multiple of 10; ACT integer; GPA unweighted <= 4.0 (values 4.01-5.0 entered in that field are treated as weighted with a note). Income and budget are stored only for the request (privacy rules for minors apply).

## 3. Placement: reach, match, safety

Placement uses an **admit band** (from the acceptance rate) and an **academic position** (from scores, and GPA where the school's CDS reports it), adjusted for test-optional reporting, residency, competitive majors and rigor. Labels on the page: **Reach**, **Match** (called "target" by many counselors) and **Likely** (shown as "Safety" in the list header; the card says "Likely: very likely to admit you" because nothing is guaranteed).

### 3.1 Admit band

`rate` = `ipeds_admissions.admit_rate` if > 0, else `schools.admission_rate` if > 0.

| Band | Rate | Meaning |
|---|---|---|
| A | < 0.20 | Reach for every applicant, whatever the scores |
| B | 0.20 to < 0.35 | Very selective; never Likely |
| C | 0.35 to < 0.60 | Selective |
| D | 0.60 to < 0.80 | Moderately selective |
| E | >= 0.80, or `open_admission = true` | Broadly accessible |

No rate and not open admission: not placed, not suggested (shown only if the user pins it, with "We can't place this school: it reports no acceptance rate").

Why 20%: below about 20% admit, top-decile scores and grades are typical of the applicant pool and most such applicants are denied; NACAC and most counselor guides (Clark and Barnard 2019; Selingo 2020) define these as reaches for everyone. Bands B-E follow the common practice of combining admit rate with academic position; the cut points are chosen so that a student exactly at the school's median lands in Match for C and D, and Likely only when both the rate and the position are favorable.

### 3.2 Academic position from test scores

1. **Score range.** SAT range = (reading 25th + math 25th, reading 75th + math 75th). Note: adding section percentiles is not the true composite percentile (it slightly widens the range); this is the standard approximation from IPEDS and is stated in the help text. ACT range = composite 25th-75th.
2. **Concordance** (ACT/College Board 2018 concordance tables, section 10). If the student has only one test and the school reports only the other, convert:
   ACT to SAT: 36=1590, 35=1540, 34=1500, 33=1460, 32=1430, 31=1400, 30=1370, 29=1340, 28=1310, 27=1280, 26=1240, 25=1210, 24=1180, 23=1140, 22=1110, 21=1080, 20=1040, 19=1010, 18=970, 17=930, 16=890, 15=850, 14=800, 13=760, 12=710, 11=670, 10=630, 9=590.
   SAT to ACT: 1570-1600=36, 1530-1560=35, 1490-1520=34, 1450-1480=33, 1420-1440=32, 1390-1410=31, 1360-1380=30, 1330-1350=29, 1300-1320=28, 1260-1290=27, 1230-1250=26, 1200-1220=25, 1160-1190=24, 1130-1150=23, 1100-1120=22, 1060-1090=21, 1030-1050=20, 990-1020=19, 960-980=18, 920-950=17, 880-910=16, 830-870=15, 780-820=14, 730-770=13, 690-720=12, 650-680=11, 620-640=10, 590-610=9.
   The enhanced ACT (from 2025) reports a composite on the same 1-36 scale; use the same table until ACT publishes a new concordance.
3. **Position index** `p = (score - p25) / (p75 - p25)`. If `p75 = p25` use `p = (score - p25) / 40` for SAT, `/ 2` for ACT. When the student has both tests (or a converted one), compute `p` for each available pair and use the **higher** (colleges accept either test and use the stronger).
4. **Zones:**

| Zone | p | Plain words on the card |
|---|---|---|
| far_below | < -0.5 | "well below the middle 50%" |
| below | -0.5 to < 0 | "just below the middle 50%" |
| low | 0 to < 0.5 | "in the lower half of the middle 50%" |
| high | 0.5 to <= 1.0 | "in the upper half of the middle 50%" |
| above | > 1.0 | "above the middle 50%" |

5. **When scores are not used at a school** (position = none): `test_score_policy = "Not considered"` (test-blind); the student chose test-optional and the school does not require scores; or the school reports no range for either test. Then 3.4 (CDS GPA) or 3.10 (rate only) applies.
6. **Score-required schools and test-optional students:** if `test_optional_intent = true` and policy = "Required", the school is not suggested (pinned: "Requires SAT/ACT scores").

### 3.3 Test-optional reporting adjustment

At schools with policy "Considered but not required", the reported middle 50% describes only students who sent scores, so it overstates the class. Rules:
- If `sat_submit_rate` (or `act_submit_rate` for the test used) < 0.50: a student in the **low** zone is treated as **below** (scores at the 25th-50th percentile of submitters often hurt more than they help), and the card adds "Most admitted students did not send scores; consider applying test-optional here if your score is below the middle of this range." (Practice advice consistent with NACAC and the colleges' own test-optional guidance.)
- If the student is in the **below** or **far_below** zone at a test-optional school, placement is computed twice: with the score, and as test-optional (position = none, 3.4/3.10). Use the **better** of the two and say "Placed as a test-optional applicant." This reflects what the student would actually do.

### 3.4 GPA and rigor

GPA is the most important factor in admissions (NACAC State of College Admission: grades in college-prep courses and in all courses lead every year), but we only know admitted-student GPA at CDS schools. Rules:

1. **CDS GPA position** (schools with `cds_admissions.gpa_average`): `g = gpa_unweighted - gpa_average`.
   - g <= -0.30: one step harder (Likely->Match, Match->Reach) and "Your GPA is below this college's average of X (CDS YEAR)".
   - -0.30 < g < +0.05: no change.
   - g >= +0.05 and score zone is high/above or none: may lift a "none"-position placement (3.10) by one step, never to Likely in bands A-B.
   - When `gpa_pct_375_plus` exists, show "X% of first-years had a GPA of 3.75 or higher".
   CDS GPA averages mix weighted and unweighted scales; the card says so ("colleges report GPA differently") and the rule only moves one step.
2. **GPA cap (all schools, when a GPA is given):**
   - `gpa_unweighted` < 3.30: band C maximum = Match; bands A and B = Reach (already).
   - `gpa_unweighted` < 3.00: band C maximum = Reach; band D maximum = Match.
   - `gpa_unweighted` >= 3.85 does not lift any placement (no data to support a lift).
3. **Rigor cap:** `rigor = "standard"` makes band A and B schools long shots (not suggested, 3.5) and caps band C at Match. Rigor never lifts a placement. Where CDS says `factor_rigor = "very_important"`, the card adds "This college rates course rigor as very important."

### 3.5 Placement grid (scores available)

Rows: admit band. Columns: score zone after 3.3.

| Band | far_below | below | low | high | above |
|---|---|---|---|---|---|
| A (< 20%) | long shot | long shot | Reach | Reach | Reach |
| B (20-35%) | long shot | Reach | Reach | Reach | Match |
| C (35-60%) | Reach | Reach | Match | Match | Likely if rate >= 0.50, else Match |
| D (60-80%) | Reach | Match | Match | Likely | Likely |
| E (>= 80%) | Match | Match | Likely | Likely | Likely |

- **Long shot** = admission odds well below the school's own rate. Long shots are **never auto-suggested**. If the user pins one, it is shown in Reach with "Long shot: your score is well below the middle 50% here". This removes the "Duke for a 1430" problem: Duke's SAT range is 1510-1570, p = -1.3.
- Open admission: Likely, basis "open admission" (unless 3.7 competitive-major rule applies).
- v3 calibration: band C with a score in the lower half of the middle 50% ("low") is a **Reach** below a 45% acceptance rate (both counselors: Rochester 36%, UIUC 44% with a lower-half score). Band B "high" is a Match (v2).
- Then apply, in this order: 3.4 GPA/rigor caps, 3.6 residency, 3.7 competitive majors. Each adjustment moves at most one step; the total move from the grid is at most two steps; no adjustment can make a band A school anything but Reach or long shot.

### 3.6 In-state vs out-of-state at public universities

We do not have residency-specific admit rates. We have `first_year_in_state_share`. At publics that enroll mostly residents and are selective, out-of-state admission is much harder than the blended rate (state caps and preferences; e.g. UNC Chapel Hill limits out-of-state first-years to 18% by Board of Governors policy, and the University of California and the University of Texas give residents priority by statute). Rules for `ownership = 1`:

| Student | Condition | Adjustment |
|---|---|---|
| Out of state | in-state share >= 0.75 and rate < 0.50 | one step harder; card: "Mostly in-state students (X% of first-years); admission is harder from out of state" |
| Out of state | in-state share >= 0.75 and rate 0.50-0.80 | no change, same note |
| In state | in-state share >= 0.75 and band B or C | one step easier, never better than Match in band B; card: "You're in-state: this university admits mostly residents" |
| any | in-state share missing | no change; if CDS `factor_state_residency` is "considered"/"important", show that wording |

These are cautious one-step moves; when real residency admit rates are loaded (many CDS files have none; some universities publish them), replace the rule with the residency rate in 3.1.

### 3.7 Competitive (capped or direct-admit) majors

Some majors admit into the program at entry with a lower rate than the university (common for computer science, engineering, nursing, business and some health majors at large publics; e.g. University of Washington, UIUC, Purdue, Georgia Tech, UT Austin, Texas A&M). **We have no per-school data on this.** Rules until a verified table exists:
- Competitive-major set: CS group (11.01, 11.07, 14.09), engineering (14.xx), nursing (51.38), business (52.01, 52.02, 52.03, 52.08, 52.14), plus 51.20 pharmacy and 51.23 rehabilitation sciences when added.
- If the student's primary major is in the set, the school is a **public with undergrad size >= 15,000 or any school with rate < 0.50**, and the school's awards in that CIP group are >= 100 a year: one step harder (Likely->Match, Match->Reach), and the card says "Popular majors like this can be more selective than the university as a whole. Check whether [school] admits directly to the major."
- **Nursing:** also require program accreditation by CCNE, ACEN or NLN CNEA (`program_accreditation`, accreditor name contains "Commission on Collegiate Nursing Education", "Accreditation Commission for Education in Nursing" or "Commission for Nurse Education Accreditation", or the NY Board of Regents nursing entry). Not accredited: not suggested.
- **Safety rule for competitive majors:** at least one Likely school must be one where the rule above did not fire (smaller program or rate >= 0.50 and size < 15,000), so the student has a safety for the major, not just for the university.
- Follow-up data task: a verified `major_admission_policies` table (school, CIP, direct-admit yes/no, program admit rate if published, source URL), starting with the 100 largest programs in each competitive major. When a row exists it replaces the heuristic.

### 3.8 Early decision and early action

ED counts exist for 37 CDS schools. ED rate = `ed_admits / ed_applicants`; EA likewise.
- Placement is never changed by ED (ED pools include recruited athletes and legacies; the raw ED rate overstates the benefit).
- If `ed_willing` and the school is Reach in band B or C with zone high/above, and its CDS ED rate exists: card adds "Early Decision rate X% vs overall Y% (CDS YEAR). ED is binding: apply ED only if this is your clear first choice and the price is confirmed with the net price calculator." (NACAC Guide to Ethical Practice: binding ED commitments; families must be able to compare aid.)
- If the family needs aid (income given and not full_pay) the ED line always includes the affordability warning; if income is missing, ED notes are not shown.
- Deadline line from `school_deadlines` (EA/ED/REA/regular dates, Fall 2027 cycle, with the source link).

### 3.9 Open admission and test-blind schools
- Open admission: Likely; shown only if it passes the quality floor (6.6). Card: "Open admission: admits every qualified applicant."
- Test-blind ("Not considered"): position none; 3.4 then 3.10.

### 3.10 No usable score (no scores, test-optional student, test-blind school, or no range)

| Band | Without CDS GPA comparison | With CDS GPA, g >= +0.05 | With CDS GPA, g <= -0.30 |
|---|---|---|---|
| A | Reach | Reach | long shot |
| B | Reach | Reach | long shot |
| C | Reach | Match | Reach |
| D | Match | Likely | Reach |
| E | Likely | Likely | Match |

Band C without a score comparison is Reach (not Match) because the most important evidence is missing; this is the cautious side. Card: "Placed by acceptance rate only (no score comparison)". If the student gave neither scores nor GPA, the page says the list is generic and asks for a GPA.

### 3.11 Scores above every range (e.g. SAT 1580)
Zone is "above" almost everywhere. Band A stays Reach; band B becomes Match; the risk becomes over-reliance on scores. Extra rules: at least 4 band-A/B schools may be shown as Reach (if the list size allows) and safeties must pass the stronger quality floor (6.6). Card for band A: "Your score is above the middle 50%, but most applicants with top scores are not admitted here."

## 4. Major: mapping, offering and strength

### 4.1 Mapping text to CIP codes
The major field is matched (case-insensitive, synonyms) to a CIP group; the matched group is shown to the user ("Neuroscience: we look for Neurobiology and Neurosciences, CIP 26.15") with a link to change it. The mapping table lives in code (`MAJOR_CIPS`), reviewed by the counselor role. Starter table (codes verified present in `program_awards`, bachelor's school counts in brackets):

| Major (synonyms) | Primary CIP (counts as "offers this major") | Related CIP (used only to fill, labeled) |
|---|---|---|
| Neuroscience, neurobiology, behavioral neuroscience | 26.15 Neurobiology and Neurosciences [312] | 30.10 Biopsychology [27], 30.25 Cognitive Science [63], 42.27 Research and Experimental Psychology [223]; last resort 26.01 Biology [1,380] labeled "no neuroscience major: biology" |
| Nursing, BSN, registered nurse | 51.38 Registered Nursing [1,255] | none (51.39 practical nursing is never used) |
| Computer science, software, programming | 11.07 Computer Science [773], 11.01 Computer and Information Sciences [905] | 14.09 Computer Engineering [377], 11.04 Information Science [288] |
| Engineering (undeclared) | any 14.xx | |
| Mechanical / electrical / civil / chemical / biomedical / aerospace / computer engineering | 14.19 / 14.10 / 14.08 / 14.07 / 14.05 / 14.02 / 14.09 | 14.01 Engineering, General [250] |
| Business, management | 52.02 Business Administration [1,587], 52.01 Business/Commerce [426] | 52.03 Accounting, 52.08 Finance, 52.14 Marketing, 45.06 Economics |
| Finance / accounting / marketing | 52.08 / 52.03 / 52.14 | 52.02 |
| Education, teaching | 13.12 Teacher Education, Specific Levels [1,203], 13.13 Specific Subject Areas [943], 13.10 Special Education [586], 13.01 Education, General [384] | |
| Art, studio art, fine arts | 50.07 Fine and Studio Arts [1,069] | 50.04 Design and Applied Arts [661] |
| Design / graphic design | 50.04 | 50.07 |
| Music / theatre | 50.09 [1,070] / 50.05 [863] | |
| Biology, pre-med (not a major) | 26.01 [1,380], 26.02 [709] | 26.15, 40.05 Chemistry; card: "Pre-med is a path, not a major" |
| Psychology | 42.01 [1,351] | 42.27 |
| Economics | 45.06 [784] | 52.01 |
| Undecided / exploring | no filter | breadth: number of distinct bachelor's CIPs (2023-24) >= 40 preferred (median school 25, 75th pct 43) |

Unrecognized text: fall back to word search in `program_awards.program_name` and `programs.program_name` (both 4-digit CIP titles), show the match found, and ask the user to confirm.

### 4.2 Offered
A school **offers the major** if it has a `program_awards` bachelor's row (credential_level 3) in a primary CIP with `awards_latest > 0` or `awards_prior > 0`, or `awards_latest` NULL (privacy-suppressed small program: offered, size unknown). A row with both years 0 means no recent graduates: treated as not offered, unless the school is pinned. Related CIPs fill only when fewer than 25 schools in total pass the hard filters with the primary CIP; they are labeled on the card. Undecided students: no filter.

### 4.3 Major strength (used in ranking only, never in placement)
`awards = max(awards_latest, awards_prior)` summed over the primary CIPs (NULL = 5 for ranking, shown as "small program").
- **Program size score** `S_size = percentile rank of ln(1 + awards)` among the candidate schools that offer the major (0-1).
- **Program depth** `S_depth = awards / total bachelor's awards at the school` (all CIPs, same year), percentile-ranked among candidates. Captures a small college where neuroscience is a large share.
- `S_major = 0.6 * S_size + 0.4 * S_depth`. Bonus +0.10 (cap 1.0): nursing program accredited (always required anyway: no bonus), business AACSB (`school_designations`), program earnings from `programs.earnings_median_4yr` (same 4-digit CIP, bachelor's, latest year) in the candidates' top third.
- Card line: "Neurobiology and Neurosciences: 274 bachelor's degrees in 2023-24" or "Small program (counts withheld for privacy)".
- Undecided: `S_major` = percentile of breadth (distinct bachelor's CIPs).

## 5. Financial fit

### 5.1 Price the family is shown

| Situation | Price used | Label |
|---|---|---|
| `full_pay = true` | Cost of attendance: `total_price_in_state_on_campus` (in-state public or any private) or `total_price_out_of_state_on_campus` (out-of-state public) | "Full price (cost of attendance 2023-24)" |
| Income given, <= $110,000 | Scorecard net price for the bracket (`cost_net_price_income_*`); at an out-of-state public add `tuition_fees_out_of_state - tuition_fees_in_state` (the Scorecard bracket is for in-state students at publics); never above the cost of attendance | "Typical net price for families earning $X-$Y (aided students)" |
| Income given, <= $110,000, **out-of-state public** (v3) | A range: low = in-state bracket net price + tuition difference (a floor: the in-state figure includes state grants a nonresident won't get), high = out-of-state cost of attendance; budget comparisons use the midpoint; never "within your budget", never a financial safety; over budget at the midpoint is left out | "Out of state: between $A and $B ...; out-of-state aid is limited" |
| A regional tuition deal applies (5.5) | In-state cost of attendance (or in-state bracket net price) plus the deal's extra tuition (WUE/MSEP: up to 50% of in-state tuition more; Minnesota reciprocity: about in-state); an estimate, never certain, never the financial safety | "With the WUE rate: about $X a year (tuition capped at 150% of in-state; full out-of-state cost $Y). Each college decides who gets the rate" |
| Income $110,001-$199,999 | Net price for the 110K+ bracket as the low estimate, cost of attendance as the high estimate; budget comparisons use the **midpoint** | "Between $A and $B depending on aid; use the net price calculator" |
| Income >= $200,000 | Cost of attendance (the 110K+ bracket mixes families just over $110K with aid recipients and understates price for high incomes); need-based aid is unlikely, merit aid may apply (5.4) | "Full price unless you receive merit aid" |
| **Income missing and not full pay** | **Cost of attendance**, with the all-income average net price shown underneath as information only | "Full price $X. Many families pay less: average net price for aided students $Y. Add your income for your price." |
| Bracket missing at the school | Average net price, then cost of attendance; marked "estimate" | |
| No price data at all | Unknown | "Price not reported" |

Negative net prices are shown as $0. Net prices are aided students' averages and can be off by thousands for one family: every card links the school's `net_price_calculator_url` and the federal Student Aid Estimator.

### 5.2 Financial fit category (needs a budget)

- **Fits budget**: price <= budget. With income missing this means "fits at full price".
- **Stretch**: price <= budget * 1.15 or price - budget <= $5,000.
- **Over budget**: otherwise. Over-budget schools are **not suggested** when the price is certain (full pay, cost of attendance basis with income known to be >= $200K, or income-bracket price). When income is missing, schools whose cost of attendance is over budget **may** be suggested only as Reach or Match with "Over your budget at full price; you may qualify for aid: add your income", at most half of the list, and never as the financial safety.
- **Unknown price**: suggested only as Reach, at most one, labeled.

The words **"within your budget" appear only when the price basis is cost of attendance, or the family's income bracket is known.** They never appear for an all-income average.

### 5.3 Financial safety
At least one Likely school must be a **financial safety**: price certain and <= budget (or, with no budget, the lowest-price Likely school whose price is certain). Price is certain when it is the cost of attendance, or (income known, <= $110K) the in-state public bracket net price <= 0.85 * budget. A home-state public flagship or regional public usually fills this role; the selection step (7) forces one in if any qualifies.

**5.2b (v3).** When income is missing, a private college over budget at full price can still be shown as Reach/Match (need-based aid may close the gap), but an **out-of-state public** over budget at full price is left out: public universities rarely meet need for nonresidents. Exception: the college's own CDS shows merit aid is common for students like this one (5.4).

### 5.4 Merit aid (only from data)
Show "Merit aid possible" only when the school's CDS reports `pct_ftfy_merit_aid_no_need >= 15` (the column is a percentage, e.g. 56.1 at Utah State: at least 15% of first-years without financial need received merit aid) **and** the student is in zone high/above (or above the CDS GPA average). Card: "X% of first-years without financial need received merit aid, averaging $Y (CDS YEAR)". **5.4b (v3): price with merit, as an honest estimate.** When a school is over budget or a stretch, its CDS reports `pct_ftfy_merit_aid_no_need >= 20` with an average award, and the student meets the 5.4 strength test, the card may show "Estimated with merit aid: about $X a year (price before merit $Y; Z% of first-years without financial need got merit aid averaging $W, CDS). Merit aid isn't guaranteed." The school's fit is then judged on that estimate, but it is never certain, never the financial safety, never "within your budget" (wording: "Fits your budget only with merit aid like this"). Published automatic-merit tables (score/GPA grids on university pages) are **not** used: they change every year and only a maintained, verified table could support them. Also show `pct_need_met_ftfy` when the family needs aid ("Meets on average X% of need").

### 5.5 Regional tuition exchanges (v3; table `regional_tuition`, data/regional_tuition.csv)
Official program pages only, read 2026-12-27 (loader: backend/load_regional_tuition.py):
- **WUE** (WICHE, https://www.wiche.edu/tuition-savings/wue/wue-list-of-schools/): residents of AK, AZ, CA, CO, HI, ID, MT, NV, NM, ND, OR, SD, UT, WA, WY (and Guam, CNMI) pay no more than 150% of in-state tuition at participating colleges (170 listed; 166 matched to IPEDS; 4 new or merged campuses skipped).
- **MSEP** (MHEC, https://mhec.org/what-we-do/programs/reduced-tuition-for-students-msep/): residents of IN, KS, MN, MO, NE, ND, OH, WI pay no more than 150% of in-state tuition at the 33 participating publics. (The page blocks scripted downloads; the list was read through the page and recorded by hand.)
- **Minnesota reciprocity** (Minnesota Office of Higher Education, https://ohe.mn.gov/paying-college/other-ways-pay/tuition-reciprocity): MN with ND and WI at public colleges; the South Dakota agreement ended after 2023-24. The OHE page blocks automated reading; its terms were confirmed through a search excerpt of that page and a Minnesota State system budget document. **Data team: re-verify by hand each year.**
- **Not loaded:** Academic Common Market (SREB) and New England RSP (NEBHE): both depend on the major and on approval by the home state, so a general rule would overstate them. A deal widens where the list looks (6.1b) and is priced as an estimate (5.1); each card names the program and says each college decides who gets the rate.

### 5.6 State aid
If `state_aid_programs` has programs for the home state, the list footer names them with award amount and deadline and source link (e.g. Cal Grant, TEXAS Grant, Georgia HOPE/Zell Miller, Florida Bright Futures). Not subtracted from prices.

## 6. Choosing which schools to show (fit ranking)

### 6.1 Candidate pool (hard filters)
`schools.year` = latest, `highest_degree >= 3`, not in `closed_schools`, not `online_only` (unless asked), not on Heightened Cash Monitoring 2, offers the major (4.2), passes user hard filters (ownership, distance, states "only", size "only", test-required exclusion for test-optional students), placement not long shot / not unplaceable, financial rules 5.2, quality floor 6.6.

### 6.1b Where a list looks (v3)
- **Out-of-state public universities** are candidates only when they have a national draw (Carnegie 2021 R1, "highest research activity"), are in a **neighboring state** (shared border, Census TIGER/Line), offer the student a **regional tuition deal** (5.5), are in a state the student listed, or are within the student's distance limit. Regional publics elsewhere mean full nonresident price, no state aid and little merit money; neither counselor ever picked one (v2 suggested e.g. Cal State campuses and CUNY colleges to students in Georgia, Texas and Vermont).
- **Never auto-suggested:** federal service academies (admission needs a congressional nomination and medical/fitness clearance), faith-related special-focus institutions (Carnegie: seminaries, rabbinical and bible colleges), institutions with fewer than 300 undergraduates, and schools with no price at all.

### 6.2 Fit score (0-100), computed within each category

`Fit = 30*S_academic + 25*S_major + 20*S_money + 15*S_outcomes + 10*S_prefs`

**As implemented (v2-v3):** a weighted sum of `fit_features()` (the five scores above plus graduation rate, retention, log size, log program size, public, home state, home-state public, neighboring state, rough distance from home or from the home state's center, Carnegie R1 and liberal-arts types, over/stretch, religious affiliation, tuition exchange), with weights from a logistic fit on which candidates the two counselors recommended (ridge 1.0). Checked out of sample: leave-one-profile-out overlap 53.1% vs 55.7% in sample, so the weights are not memorizing profiles.

No term uses admission rate, prestige, rankings or `copilot_score` (copilot_score contains a selectivity component; it remains a separate page feature).

### 6.3 S_academic (how well the school fits this student's level)
Target position by category: Reach center p* = 0.35, Match p* = 0.75, Likely p* = 1.10. `S_academic = max(0, 1 - |p - p*| / 1.0)`. Without a position: 0.5, plus 0.2 if CDS GPA g >= 0 (cap 1). Effect: reaches the student can realistically win rank first; matches where the student is a strong peer rank first; safeties are near the student's level, not far below it (avoids under-matching: Hoxby and Avery 2013; Bowen, Chingos and McPherson 2009).

### 6.4 S_money and S_outcomes
- `S_money`: Fits budget 1.0; Stretch 0.5; unknown 0.2; over budget (income missing only) 0.1. No budget: `1 - percentile(price)` among candidates. +0.1 if merit flag (cap 1).
- `S_outcomes` = mean of available percentile ranks among all bachelor's schools: `bachelor_grad_rate_6yr` (else `completion_rate`), `retention_rate`, `earnings_median_10yr`; for students with income < $48K or `pell_eligible`, use `grad_rate_pell` instead of the overall graduation rate when present. Missing all: 0.3.

### 6.5 S_prefs
Mean of the preferences the student gave (each 1 = fits, 0.5 = adjacent, 0 = no): size (adjacent = neighboring size class), setting (city~suburb and town~rural adjacent), distance (1 within half of `max_distance_miles`, falling linearly to 0.5 at `max_distance_miles`; no distance given: not scored), states "prefer" (1/0), ownership "prefer" (1/0). No preferences given: 0.5 for all.

### 6.6 Quality floor (schools never suggested)
- Graduation rate (`bachelor_grad_rate_6yr` or `completion_rate`) below a floor that depends on the student: SAT >= 1350 (ACT >= 29) or GPA >= 3.8: 0.65; SAT 1150-1340 (ACT 23-28): 0.55; otherwise 0.45. Missing graduation rate: allowed only as Reach/Match, at most one.
- `retention_rate` < 0.60 (any student).
- For Likely schools the floor is +0.05 higher: a safety must be a school the student would attend.
- If applying the floor leaves fewer than the target number in a category, lower it in 0.05 steps to 0.40 and add a note.
- **Home-state publics (v3)** use a floor of 0.40 whatever the student's level: their averages reflect open-access commuter populations, and both counselors build affordable lists on them (Kennesaw State, Georgia Southern, UT San Antonio, Austin Peay).

### 6.7 Tie-breakers
Fit (rounded to 0.1), then S_major, then lower price, then higher graduation rate, then name. Never `copilot_score` or admit rate.

## 7. List size, balance and diversity

### 7.1 Target counts
| Plan | Reach | Match | Likely | Total |
|---|---|---|---|---|
| Pro / Professional default | 3 | 5 | 4 | 12 |
| Pro maximum (`per_category` up to 10 stays as today) | up to 10 each, same ratios |
| Free | 2 | 2 | 2 | 6 (at least one Likely must be the financial safety) |

Counselors commonly recommend 8-12 applications with more matches than reaches and at least two likely schools (Clark and Barnard; NACAC guidance on balanced lists). If Reach has more available than needed it never borrows slots; if Likely or Match is short, the shortfall is reported, never filled by reaches.

**7.1b Shape follows the student (v3).** Both counselors vary the shape ("balance follows the student, not a fixed 4/4/4"). From the default 3/5/4 each group gets at least 1 reach, 3 match, 3 likely and at most 4, 7, 7; after the minimums and the forced picks, the remaining slots go to the best fits across groups. The free 2/2/2 list keeps its fixed shape. A shortfall note appears only below the minimum.

### 7.2 Greedy selection with diversity (per category, in this order: Likely, Match, Reach)
Pick the highest Fit school; then each next pick maximizes `Fit - penalties`:
- -8 if the same state as 3 already chosen in the list, except the home state (skip when states "only" has one state; v3: counselors build budget lists on the home state, so it is never penalized);
- -5 if the same ownership type as 75% of the list so far (keeps a public/private mix when no ownership preference);
- -4 if the same size class as all previous picks in the category (when no size preference);
- -20 if the same university system name prefix (e.g. "University of California-") already appears twice;
- -25 for a second school with the same name root ("... Main Campus" branch campuses).
Forced picks (applied first, if any candidate qualifies): (1) **one financial safety** (5.3) among Likely; (2) **at least one home-state public** in the whole list (Likely or Match first), when `home_state` is a US state and no ownership "private" filter; (3) for competitive majors, the major-safe Likely school (3.7); (4) user pins.

### 7.3 Shortfalls and notes
Each category below target gets a note naming the binding constraint (budget, distance, major offered, quality floor), with the counts left out (`available` / `left_out`, as today). If no Likely school passes, the page says so and suggests the in-state public options or community college transfer pathways rather than showing nothing.

## 8. What each school card says (in this order, plain English)

1. **Why this category**, one line, from the placement path. Examples:
   - "Reach: admits 18% of applicants, so it's a reach for everyone. Your SAT 1430 is in the middle 50% (1350-1530)."
   - "Match: your SAT 1430 is in the upper half of the middle 50% (1330-1480); 51% admitted."
   - "Likely: your SAT 1430 is above the middle 50% (1240-1420); 57% admitted."
   - "Match (adjusted): out-of-state applicants face a harder bar here: 79% of first-years are in-state."
2. **Major**: "Neurobiology and Neurosciences: 274 bachelor's degrees in 2023-24." or the related-program label.
3. **Price** per 5.1, with "fits your budget" / "stretch" / "over budget at full price" only under the 5.2 rule, plus the calculator link.
4. **Outcomes**: graduation rate, median earnings 10 years after entry (and program earnings when present).
5. **Extras when present**: CDS GPA, merit line, ED/EA rates, deadline, test-optional advice, distance, size/setting.
6. **Data line**: "Data: IPEDS 2023-24 admissions, Scorecard 2024-25, CDS 2025-26." Each placement keeps `basis` and `adjustments` (list of rule ids: `grid`, `to_submitter`, `cds_gpa`, `gpa_cap`, `rigor_cap`, `residency`, `competitive_major`) so QA can audit every card.

Words never used: "guaranteed", "you will get in", "within your budget" (outside 5.2), "best", "top".

## 9. Worked example: the owner's test (SAT 1430, budget $55,000, neuroscience, no income, no state)

Before building, the page asks for home state and income. If the user skips both: publics are priced at out-of-state cost of attendance; residency placement adjustments (3.6) are not applied because residency is unknown, but the in-state-share note is shown (e.g. Binghamton: 83% of first-years are in-state).
- Major: 26.15, 312 bachelor's schools.
- Long shots removed: Duke (1510-1570, p = -1.3), Bates (1400-1510 but band A: p = 0.27 is "low": Reach, allowed), etc.
- Reach candidates (band A/B, zone low-high, cost of attendance shown): e.g. Georgia Tech (16%, 1330-1530, p = 0.50, out-of-state cost of attendance $49,636: fits at full price), University of Michigan (18%, p = 0.44, $75,626: over at full price), UNC Chapel Hill (19%, p = 0.38, out-of-state rule: stays Reach, $56,450 stretch), UT Austin (29%, p = 0.77, 88% in-state, out-of-state: Reach), Lehigh (29%, p = 0.57).
- Match candidates (band C, zone low/high): University of Wisconsin-Madison (43%, p = 0.47, 272 neuroscience degrees, $58,303 stretch), Binghamton (38%, p = 0.65, 242 degrees, $49,747 fits at full price), University of Maryland (45%, p = 0.40, 108 degrees), Ohio State (51%, p = 0.67, 274 degrees, $56,737 stretch), University of Pittsburgh (50%, p = 0.89, 171 degrees). William & Mary (33%) is band B, so Reach.
- Likely candidates: University of Minnesota-Twin Cities (77%, p = 0.71, band D high: Likely, 93 degrees, $52,780 fits at full price), Virginia Tech (57%, p = 1.06, band C above with rate >= 50%: Likely, 219 degrees), University of Colorado Boulder (83%, p = 1.05: Likely, 133 degrees). University of Arizona (86%, p = 1.04, 90 degrees) is excluded by the quality floor for a Likely school at SAT 1430 (graduation rate 66.7% < 70%) unless the floor has to be lowered.
- Financial safety (cost of attendance <= $55,000, Likely): Minnesota ($52,780) qualifies. BYU (69%, p = 0.88: Likely; $22,992; 145 neuroscience degrees) would also qualify; the card notes it is sponsored by The Church of Jesus Christ of Latter-day Saints (`ipeds_profile.religious_affiliation`).
These numbers come from the local database on 2026-12-27; the final list depends on the ranking weights.

**v3 output (list-v3, 2026-12-27):** Reach: UNC Chapel Hill (19%, $56,450 stretch), Tulane (15%), Boston University (11%), USC (10%) — the three privates are over budget at full price and shown only because no income was given (need-based aid may close the gap). Match: Ohio State, Pittsburgh, Wisconsin-Madison, UT Austin, Binghamton. Likely: Minnesota-Twin Cities (financial safety, $52,780 at full price), Indiana-Bloomington, Virginia Tech. All 15 consensus categories for this profile agree with both counselors; 6 of 12 schools are counselor picks (v2: 4). Out-of-state publics over $55,000 at full price (Michigan) are no longer suggested.

## 10. Sources

Professional standards and guidance
- NACAC, Guide to Ethical Practice in College Admission (successor to the Statement of Principles of Good Practice): https://www.nacacnet.org/guide-to-ethical-practice-in-college-admission/ (site blocks automated checks; title verified from NACAC references)
- NACAC, State of College Admission 2019 (factors in admission decisions, ED/EA, test policy): https://www.nacacnet.org/wp-content/uploads/2022/10/soca2019_all.pdf
- IECA (Independent Educational Consultants Association), Principles of Good Practice: https://www.iecaonline.com/ (site blocks automated checks)
- HECA (Higher Education Consultants Association) professional standards: https://www.hecalive.org/
- Common Data Set Initiative (definitions of C1 admissions, C7 factors, C11-C12 GPA, C21-C22 ED/EA, H2/H2A aid): https://commondataset.org/ (site blocks automated checks)

Federal data definitions
- College Scorecard data documentation (net price by income, Title IV students, field-of-study data): https://collegescorecard.ed.gov/data/data-documentation/ and https://collegescorecard.ed.gov/assets/InstitutionDataDocumentation.pdf
- IPEDS Admissions survey component (test policy, 25th/75th percentile scores of enrolled first-years, submit rates): https://nces.ed.gov/ipeds/survey-components/7
- CIP 2020 taxonomy (NCES): https://nces.ed.gov/ipeds/cipcode/
- Net price calculators (required by the Higher Education Opportunity Act 2008): https://collegecost.ed.gov/net-price ; Federal Student Aid Estimator: https://studentaid.gov/resources/aid-estimator ; grants overview: https://studentaid.gov/understand-aid/types/grants
- College Navigator (school facts): https://nces.ed.gov/collegenavigator/

Tests and concordance
- ACT/SAT Concordance Tables (ACT and College Board, 2018): https://satsuite.collegeboard.org/media/pdf/guide-2018-act-sat-concordance.pdf and https://www.act.org/content/act/en/products-and-services/the-act/scores/act-sat-concordance.html
- Chetty, Deming and Friedman, "Standardized Test Scores and Academic Performance at Ivy-Plus Colleges" (2024): https://opportunityinsights.org/wp-content/uploads/2024/01/SAT_ACT_on_Grades.pdf

Research on fit, undermatching and selective admissions
- Chetty, Deming and Friedman, "Diversifying Society's Leaders? The Determinants and Causal Effects of Admission to Highly Selective Private Colleges" (2023): https://opportunityinsights.org/paper/collegeadmissions/
- Hoxby and Avery, "The Missing 'One-Offs': The Hidden Supply of High-Achieving, Low-Income Students" (2013): https://www.nber.org/papers/w18586 and https://www.brookings.edu/articles/the-missing-one-offs-the-hidden-supply-of-high-achieving-low-income-students/
- Bowen, Chingos and McPherson, *Crossing the Finish Line: Completing College at America's Public Universities* (Princeton University Press, 2009) (undermatching, graduation outcomes).

Practitioner books (list building, likely schools, financial fit)
- Rick Clark and Brennan Barnard, *The Truth about College Admission: A Family Guide to Getting In and Staying Together* (Johns Hopkins University Press, 2019).
- Jeffrey Selingo, *Who Gets In and Why: A Year Inside College Admissions* (Scribner, 2020) (institutional priorities, "buyers vs sellers" schools and merit aid).
- Ron Lieber, *The Price You Pay for College* (Harper, 2021) (net price, merit aid, ED and affordability).

State residency policies cited in 3.6 (examples; confirm before quoting numbers on the page): UNC System Board of Governors out-of-state enrollment cap (18% of first-years at UNC Chapel Hill); University of California resident admission priority; Texas Education Code top-percent automatic admission for Texas residents (UT Austin sets its percentage each year).

## 11. Benchmark use
For each profile in PROFILES.json, the QA role builds the list and checks automatically: (1) no long shot auto-suggested; (2) every suggested school offers the mapped primary CIP (or is labeled related); (3) no "within your budget" without income/full-pay basis; (4) target counts met or a shortfall note given; (5) at least one financial safety; (6) a home-state public present when one qualifies; (7) no category sorted by admit rate or copilot_score; (8) each card's `adjustments` consistent with the rules. A counselor then reviews 10 profiles by hand for face validity (would a professional counselor give this list?).


## 12. What public data cannot capture, and how the product should say so (v3)

Evidence (docs/counseling/BENCHMARK_RESULTS.md): a model given every public field we have plus the rule output reaches only **79% category agreement out of sample** (82% in sample) on the 531 consensus schools, against the 85% bar; and a perfect choice from our candidate pool would reach only **76% overlap** (the tool gets 56%, 53% out of sample), against the 70% bar. The remaining gap is knowledge the counselors brought that is not in federal or CDS data:
- current test policies (IPEDS lags a cycle: e.g. a flagship that returned to required testing still shows "considered");
- program caps and direct-admit rules for nursing, engineering, CS and business, which change yearly;
- published automatic merit grids and institution-specific scholarships;
- program-specific exchanges (ACM, RSP), audition and portfolio programs, and each counselor's personal picks (the two counselors share only 72% of their lists).

**Presentation:** keep the Beta label and call the list "a researched starting list, not a final list". On each card show what the placement is based on (score position, admit rate, CDS GPA) and the price basis (certain, estimate, exchange, merit). Add one line at the top: "Check each college's current test policy, major admission rules and scholarships before you apply; a counselor can adjust this list." For Professional (counselor) users, the list is a first draft they edit, which matches how counselors work. A maintained, verified table of test policies, capped majors and automatic merit (official pages, re-checked each summer) is the next step that would move both numbers.
