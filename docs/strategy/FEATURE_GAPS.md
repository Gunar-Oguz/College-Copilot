# The 10 highest-impact features we lack

Prepared 2026-12-27 by the startup advisor (AI agent). Ranked by **value to paying customers (mainly independent consultants, then parents) divided
by effort**. Effort is a rough estimate for our agent team: S = days, M = 1-2 weeks, L = 3+ weeks. Every data source named below is official
(federal or state agencies, colleges' own .edu pages and Common Data Sets) per the team's data rules; nothing here needs rankings, reviews,
forums or paid datasets. Where user-entered data is involved, it is the family's own information and is treated like profile data (encrypted,
minimal, deletable).

Checked against the code on main (2026-12-27): none of the items below exists today, except where "builds on" says so.

## Summary table

| Rank | Feature | Serves | Value | Effort | Data needed |
|---|---|---|---|---|---|
| 1 | List builder that experienced counselors trust (finish the rebuild) | Consultants, families | Very high | M (in progress) | Already loaded + CIP map |
| 2 | Major-specific admission rules (capped, direct-admit, competitive majors) | Consultants, families | Very high | M | Colleges' own admissions pages |
| 3 | Financial-aid offer comparison (spring) | Families, consultants | Very high in Feb-Apr | M | Family's own offer letters + IPEDS cost of attendance |
| 4 | Branded family report (PDF) and export to consultants' tools | Consultants | High | S | None new |
| 5 | True cost for this family: in-state/out-of-state full price, net price calculator link, merit likelihood | Families, consultants | High | S-M | IPEDS, Scorecard, CDS H2A |
| 6 | GPA where it matters: expand Common Data Set coverage from ~150 to ~500 colleges | Consultants | High | L | Colleges' own CDS files |
| 7 | Application requirements per college (deadlines + test policy + CSS Profile + fee + essays) for top ~1,000 | Consultants, families | High | L | Colleges' own admissions and aid pages |
| 8 | Admission trends: 5-year acceptance rate, applicants, yield, test-submit share | Consultants, families | Medium-high | S | IPEDS earlier years |
| 9 | "What changed" alerts and weekly digest for saved schools and caseload | Consultants | Medium-high | M | Our own data refreshes; needs an email provider |
| 10 | Public accuracy audit and corrections page | Everyone (trust) | Medium-high | S | Sample checks against the original sources |

---

## 1. A list builder that experienced counselors trust (finish the rebuild)
- **Why:** The owner called the current builder "deeply disappointing", and a consultant's first test will be a list for a real student. A bad list
  ends the trial. A good one is our single best demo. This must ship before the public launch, not after.
- **Who:** consultants (per-student lists in the workspace), families (free funnel), the list health check.
- **What "done" means:** the release bar in HANDOFFS: ≥85% category agreement with the two-expert consensus on the 30 benchmark profiles, ≥70%
  overlap with at least one expert's recommendations, zero schools both experts call unrealistic, affordability rules always met; then remove "Beta".
  Show for each school the placement reason and what data it rests on.
- **Data:** all already loaded (IPEDS score ranges and test policy, Scorecard net price by income, IPEDS cost of attendance, CDS GPA/ED, program_awards
  with the CIP map in docs/counseling/LIST_METHOD.md). Fix the zip_codes leading-zero bug (MA/CT/RI/NH/VT/ME/NJ/PR missing).

## 2. Major-specific admission rules
- **Why:** The first question a demanding counselor asks about a computer science, engineering, nursing or business applicant is "is the major capped
  or direct-admit?" At many publics (for example, CS at large flagships) the major is far harder to get than the university. Without this, a "match"
  can be a reach, and our lists look naive.
- **Who:** consultants first; families with competitive majors.
- **Data:** a verified `major_admission_policies` table (LIST_METHOD.md already asks for it): for the ~300 most-applied colleges, whether each
  competitive major is direct-admit, capped/competitive entry, or open, quoted from the college's own admissions or department page, with URL and
  date; second-method check per the data rules. Use "Not reported" where the college does not say.

## 3. Financial-aid offer comparison (spring)
- **Why:** February-April is when families hold real offers and decide. Offer letters are notoriously confusing (loans shown as "aid", missing costs).
  This is the moment parents are most willing to pay and consultants most need a clean summary. It also fits our launch timing.
- **Who:** families (a reason to buy the season pass), consultants (a report they can send).
- **What:** the family types in each offer (grants/scholarships, loans, work-study, any stated cost); we place them next to the official cost of
  attendance, separate free money from loans, show 4-year cost, graduation rate, median debt and earnings, and flag missing costs. No AI numbers.
- **Data:** the family's own offer letters (entered by an adult, encrypted, deletable); IPEDS cost of attendance by residency/housing; Scorecard
  graduation, debt and earnings. Optional: link each college's net price calculator (IPEDS).

## 4. Branded family report (PDF) and export to consultants' tools
- **Why:** Consultants sell their own expertise. A report with the consultant's name/logo and a clean PDF is something they can send under their brand;
  export to CSV in the column layout CollegePlannerPro and Google Sheets accept lets us sit next to their CRM instead of competing with it. This is the
  feature that most directly justifies the Professional price.
- **Who:** consultants.
- **Builds on:** existing family report links and favorites CSV export.
- **Data:** none new (the consultant's name and an optional logo they upload; no student names, as today).

## 5. True cost for this family
- **Why:** "What will we actually pay?" is the most common parent question. Today we show average net price by income bracket; a counselor also
  expects full price by residency (in-state vs out-of-state at publics), a link to each college's own net price calculator, and whether the college
  gives merit aid to students without need.
- **Who:** families (full-pay and upper-middle income especially), consultants.
- **Data:** IPEDS total price in-state/out-of-state on campus; IPEDS net price calculator URL; Scorecard net price by income; CDS H2A merit fields
  (% of first-years with non-need aid and average award) where reported (~133 colleges), "Not reported" elsewhere; state grant programs (already 23).

## 6. GPA where it matters: expand Common Data Set coverage
- **Why:** Every counselor and parent thinks in GPA. Federal data has none; we have CDS GPA for only ~90-167 colleges. Expanding to the ~500 most
  applied-to colleges makes placement and the list health check far more convincing.
- **Who:** consultants, families.
- **Data:** each college's own Common Data Set (sections C11-C12 GPA, C1 ED/EA, C7 factors, H2A merit), using the existing two-method extraction and
  federal cross-checks; keep only agreeing values.

## 7. Application requirements per college
- **Why:** A demanding consultant expects on day one, for every school on a list: deadlines by round (ED/ED2/EA/REA/RD), test policy for this cycle,
  whether the CSS Profile is required, application fee and fee-waiver policy, number of supplemental essays, and recommendation requirements. ChatGPT's
  planner does this job for students; we must match it with sources.
- **Who:** consultants (caseload dashboard), families.
- **Builds on:** deadlines for ~410-450 colleges.
- **Data:** each college's own admissions and financial-aid pages (CSS Profile requirement stated by the college), with URL, quote and date; yearly refresh.

## 8. Admission trends
- **Why:** "Is this school getting harder?" is a standard question; a 5-year trend of applicants, acceptance rate, yield and the share of students
  submitting scores makes a placement explainable and shows test-optional inflation honestly.
- **Who:** consultants, families.
- **Data:** IPEDS admissions files for earlier years (same official source as today's 2023-24 data). Cheap: one loader and one chart.

## 9. "What changed" alerts and weekly digest
- **Why:** Consultants manage dozens of students. A weekly email ("3 deadlines in the next 14 days across your caseload; Northeastern changed its test
  policy; a school on Maria's list was added to Heightened Cash Monitoring") brings them back every week, which is what keeps a subscription alive.
- **Who:** consultants; later Pro families.
- **Data:** our own monthly data refresh diffs (deadlines, test policy, HCM, closures). Needs a transactional email provider and custom domain
  (owner account; listed as open in HANDOFFS).

## 10. Public accuracy audit and corrections page
- **Why:** Our whole pitch is "answers you can check." Publishing a monthly sample (for example, 100 random numbers checked against the original
  source, with the pass rate) and a corrections log turns a claim into proof, and it is something college-funded competitors are unlikely to copy.
- **Who:** everyone; especially consultants deciding whether to trust us in front of clients.
- **Data:** a random sample of our displayed numbers compared with the source files and pages (existing audit scripts).

---

## Also expected on day one (smaller, do alongside)
- Each capability labelled with its plan on the homepage and pricing page (today the homepage shows Professional features under "School counselors").
- Remove student reviews, "Priority answers" and the Score as a headline (trust brand).
- A support email on the product's own domain (today the footer shows a personal Gmail).
- Student folder fields a consultant expects: class year, GPA (unweighted/weighted), intended major, ED choice, and status per school (considering,
  applying, applied, admitted, denied, waitlisted, enrolled), with no full names, as today.
- Print-friendly school profile and comparison pages.

## Deliberately not on this list
Essay help, recommendation letters, application tracking inside Common App, "% chance" numbers, scholarships databases from lead-generation sites,
student reviews, a native mobile app. Others do these well, or they conflict with the official-data rule.
