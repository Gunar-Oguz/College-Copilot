# Counselor A — notes on the gold lists

Independent lists for the 30 profiles in PROFILES.json. Written without reading LIST_METHOD.md, backend/school_list.py or the gold-b branch.

## Principles
- **Twelve schools, balanced.** Usually 2–4 reach, 4–5 match, 4–5 likely. A student whose only option is in-state and low-cost gets more likelies. A top scorer gets more reaches, because nothing under about 15% admit is a match for anyone.
- **The category is about getting into the major, not just the school.** Nursing, CS, engineering and BME at large publics are capped or progression-gated. They are placed one step harder than the school's overall admit rate suggests (UIUC CS, Purdue engineering, every impacted CSU BSN, UCF/UF ME).
- **Below about 15% admit, a school is always a reach.** "Unrealistic" means the student's scores or GPA are well below the middle 50%, or the school requires tests and the student is test-optional, or (for nursing) the program admits a tiny share of applicants.
- **GPA beats test scores** when they disagree (P19: 1450 SAT with a 2.9 GPA). Rigor "standard" also pulls placement down.
- **Price comes first.** Every likely should also be a financial safety. "affordable" means: yes = in-state or out-of-state public net price for the income bracket, or COA, fits the budget. no = clearly above budget with no realistic merit or need route. unknown = it depends on need aid or merit we can't see (most private colleges, and every college when income isn't given).
- **Full-need privates can be "yes" for middle and low incomes** (Penn and Rice tuition-free under thresholds, UChicago under $125K, Emory, Davidson, the top liberal arts colleges). Most of them are still reaches.
- **Large automatic merit (beyond our data):** Alabama (1420+/ACT 32 full out-of-state tuition), Arizona, Iowa State, Indiana, Michigan Tech, Missouri S&T, Utah State. Tuition and reciprocity deals: Arizona Promise, HOPE, Bright Futures, NM Opportunity/Lottery, ND–MN and MN–WI reciprocity, WUE, UMaine Flagship Match, New England RSP.
- **Test policy (beyond our data):** I treated UT Austin and Texas A&M as test-required for test-optional students. Our IPEDS field says UT Austin is "considered but not required", which is out of date.
- **Community colleges** (unitids outside the 4-year set) are recommended only where the budget makes them the honest financial safety: P16 (Maricopa/Pima nursing with concurrent BSN), P09, P14 and P24.
- **Major offering:** I checked program_awards 4-digit CIPs. Exceptions: in P18 (NC neuroscience), only UNC-CH has 26.15 among NC publics, so NC State, UNCW, App State, Charlotte and Greensboro are listed as biology/psychology routes. For P15, the in-state Maine publics have no 50.04, so out-of-state and RSP routes dominate.
- Graduation rate matters for likelies. I avoided schools under about 40% unless the budget forced them (P24, P28 Alaska publics).

## Profiles where the right answer is uncertain
- **P01:** No income and no home state. Every private's affordability is unknown, so the list leans on merit publics. With income given, need-based privates (Emory, Brandeis) could become affordable.
- **P03 / P16:** Low-income nursing. Impacted CSU and Arizona BSN programs make true likelies rare. Placement depends on GPA cut-offs that change every year. P16 cannot fill 12 affordable four-year BSN options at a $10K budget.
- **P09 / P24 / P28:** Budget or quality floors bind. Most four-year options exceed P24's $6K budget, and commuting from home is the deciding variable. P28 has no budget, so its affordability is mostly unknown. The Alaska publics are cheap but have low graduation rates.
- **P13:** Gustavus/Minnesota reach status for ACT 22 nursing is a judgment call.
- **P15:** Test-optional design applicant with no GPA comparison and no income. The portfolio, which our data doesn't have, will decide most outcomes.
- **P17 / P05:** At high scores and incomes, it's a judgment call whether Michigan, Maryland, Purdue and Wisconsin CS are reach or match, and how many Ivies to list. Affordability at $180K income (P17) depends on assets.
- **P20:** Music admission is audition-driven, so the categories reflect academics only.
- **P25:** BYU fits only if the student is comfortable with its religious requirements (ecclesiastical endorsement). Otherwise swap in another Utah option.
- **P26:** Small private, test-optional, $45K budget at $125K income. Most need-based nets sit right at the budget, so many affordability calls are unknown.
