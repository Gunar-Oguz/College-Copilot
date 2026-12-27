# Counselor B: gold-standard lists, principles and open questions

These 30 lists are my own professional judgment. I did not look at LIST_METHOD.md, school_list.py or gold-a. Facts come from our database: admit rates and SAT/ACT ranges, CIP bachelor's completions, net price by income, and IPEDS cost of attendance. Anything marked "(my knowledge)" in a `why` line comes from my own counseling experience and is not in our data.

## Principles

1. **Categories describe admission odds for this student in this major.**
   - Reach: under about 25-30% odds.
   - Match: about 40-70%.
   - Likely: 80% or higher.
   - Unrealistic: a long shot not worth an application slot.
   - Any school admitting under 15% is a reach for everyone, even a perfect scorer.
   - Capped or competitive majors move a school one step harder: UIUC/CMU CS, impacted CSU nursing, Purdue FYE to ECE, BYU Marriott, Cal Poly engineering, UD nursing.
   - In-state applicants at selective publics (UNC, UGA, UF, UIUC) get one step easier than out-of-state ones. Out-of-state and international applicants get one step harder.
2. **Scores use the middle 50% range.** At or below the 25th percentile at a selective school is a reach. Above the 75th percentile at a school admitting 50% or more is likely. GPA and rigor adjust this:
   - A 2.9 GPA with standard rigor (P19) is placed by GPA, not by the 1450.
   - Standard rigor caps optimism (P09, P24).
3. **Affordability:**
   - Full-pay families: cost of attendance must be at or under the budget. Out-of-state COA = in-state COA − in-state tuition + out-of-state tuition.
   - Other families: net price for their income band against the budget, for privates and in-state publics.
   - Out-of-state publics: COA minus realistic merit or WUE/reciprocity. Where that is uncertain, `unknown`.
   - Our data has no 75-110K net price for privates. For P02, P10, P11, P18, P20, P25 and P27 I estimated from the neighboring bands and from known policies (UChicago, Rice, MIT, Stanford, Vanderbilt and JHU tuition-free thresholds; Duke Carolinas Promise; meets-full-need schools). Those cells are judgment calls.
   - For full-need schools at incomes of 110-200K, the 110K+ average overstates the price, so I used `unknown` rather than `no`.
4. **Recommended 12:**
   - Never unrealistic.
   - Affordable `yes` or `unknown`, except P24, where every 4-year option breaks a $6K budget. There I recommended the cheapest ones with the gap named, plus community colleges.
   - Must offer the major, judged by CIP completions. Exceptions are noted in the `why` line (P18 NC publics, NM Tech's tiny psychology program).
   - Includes the home-state flagship or public whenever it fits.
5. **Balance follows the student, not a fixed 4/4/4.** Where the budget removes every affordable reach (P06, P22, P25, P27, P28), the list leans match/likely. I did not add unaffordable reaches to make it look balanced.
6. **Community colleges count as real recommendations** where they are the honest best route: AZ nursing (P16), AL $6K budget (P24), DE nursing safety (P21). For P03 the strongest unlisted option is Fresno City College's nursing associate's degree followed by a CSU transfer.

## Profiles where the right answer is genuinely uncertain

- **P01:** No GPA, income or home state, so placements are wide and affordability is mostly `unknown`. I leaned toward more likely schools. Rochester and Tufts teach neuroscience under other CIPs, so they show 0 neuroscience grads and I left them out.
- **P03:** No direct-entry BSN is truly "likely" for a 3.6 student. CSU nursing is impacted and admits by local area. Fresno State's local-area priority is the key fact.
- **P04:** UT Austin and Texas A&M now require scores (A&M per our data, UT from my knowledge), so they are unrealistic for a student who won't submit.
- **P06:** UF is the only affordable reach. Alabama, UAH and Mississippi State depend on out-of-state merit tables I could not verify in our data.
- **P08 and P15:** Art admission is mostly portfolio, so categories are softer than for academic majors. P15 has no income, so private prices are `unknown`.
- **P14:** Grinnell, Macalester and Whitman are reaches only through test-optional plus first-gen context. Our net price figures likely understate New Mexico's Opportunity Scholarship. UNM works only if she lives at home in Albuquerque.
- **P16:** Arizona Promise covers tuition but not housing. The Maricopa nursing associate's degree with concurrent ASU/NAU enrollment is the realistic path, and the list reflects that.
- **P18:** In our data, only UNC, Duke and Davidson offer CIP 26.15 in North Carolina. I recommended NC State, UNCW, App State, ECU and UNCA without that CIP because they are the right affordable choices for a neuroscience-minded student (via biology or psychology tracks). A strict CIP filter would drop them.
- **P19:** A high-score, low-GPA student. The spread of reasonable placements at MSU, Michigan Tech and Hope is wide.
- **P20:** Music admission is audition-dominated, so academic categories matter less.
- **P21:** Wilmington University and Bowie State have low grad rates. They are included because the 200-mile radius and $45K cost cap leave few accredited options. Coppin State (26% grad rate) is excluded.
- **P23:** International status makes every publicly reported admit rate optimistic. Northwestern ($91.3K) and USC ($90.5K) miss the $90K cap only barely.
- **P25:** A $15K budget at $100K income leaves Notre Dame as the only reach worth testing for aid.
- **P27:** Every reach is unaffordable or unrealistic. Purdue is the anchor, as a match for EE.
- **P28:** No budget was given. I treated in-state and WUE schools as the realistic set and marked WUE prices `unknown`.
