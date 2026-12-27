# Product inspection, 2026-12-27

Tough-customer audit of everything on `main` (1fe9cac) as of 27 Dec 2026, done by a principal PM / UX auditor.
I looked at it as five people: a **visitor**, a **16-year-old student**, a **parent**, an **independent consultant**
(on the in-app 14-day Professional trial) and the **admin**.

**How it was run.** The real app ran locally (`uvicorn main:app`) against `postgresql:///collegecopilot`, using
`tests/load/fake_supabase.py` for sign-in. Test tokens: `qa-18_plus-insp-parent`, `qa-13_17-insp-teen`,
`qa-18_plus-insp-consult`. The admin used a local ADMIN_TOKEN. The live site https://collegecopilot.onrender.com was
browsed as a visitor only, with no sign-in. Screenshots were taken in headless Chrome with device emulation
(390 = real phone viewport), in light and dark, and saved as `docs/design/screenshots/inspect-*.png`. Production was never touched.

**Claude API spend: $0.05** (local `ai_usage_daily`: $0.0101 before, $0.0604 after). That paid for 22 local AI
answers on Haiku 5.5. On the live site, both visitor questions came back with the daily limit, so they cost $0.00.
The cap was $1.

**Counts:** 2 blocker · 15 major · 17 minor · 6 polish (40 issues).

**What already works well.** Every page loads with no console errors and no sideways scrolling at 390 or 1440. Dark
mode is clean. All 21 internal links on the live site return 200 in under 1.5 s. The school profile is deep and every
number carries its source. The family report is excellent and prints well. The workspace dashboard is clear. The
limit messages are kind and offer free alternatives. Personal details a teen types are stripped and the teen is told so.
Account deletion works.

---

## Blockers

| # | Persona | Page | Issue | Screenshot | Recommended fix |
|---|---|---|---|---|---|
| B1 | Consultant | Ask, My Schools, Compare, Lists | **The in-app Professional trial does not unlock Professional limits.** After starting the trial (`POST /me/workspace/trial`, workspace allowed), `/api/subscription` still returns `plan: "free"`: 10 questions a day, 3 saved schools, compare 3, lists 2 per group. Chat says "9 of 10 free questions left today · Pro is coming soon" and shows Upgrade, all inside a paid-plan trial. /for-consultants and /pricing promise "200 AI questions a day", "unlimited saved schools, compare up to 10". Admin cost table also lists the consultant as Free. | docs/design/screenshots/inspect-chat-1440-answer.png, docs/design/screenshots/inspect-consultants-1440.png | In `plans.py`, the plan resolver should return `professional` (status `trialing`) while `user_workspace_trial` is active. Use it for every limit (ask, favorites, compare, lists) and in `/api/subscription`. Hide Upgrade and "Pro is coming soon" for trialing users. Add a regression test: start the trial, then check 200/day, unlimited saves and compare 10. |
| B2 | Parent | Ask | **The written summary got a number's meaning wrong.** "Does Purdue meet full financial need?" (first run) answered: "65.3% of first-year students with need had their need fully met (549 of 3,311)". But 549 of 3,311 is 16.6%. The 65.3% is the *average share of need met*. The summary checker accepted it because each number exists in the rows. A second run phrased it correctly, so the error is random. This breaks the core promise ("the summary is checked against the same rows"). | docs/design/screenshots/inspect-chat-1440-answer.png (second, correct run; first run in the API log) | Strengthen the checker. (1) When a sentence holds "X% … (A of B)", check A/B ≈ X. (2) Link each percent in a sentence to its column label and reject sentences that use the percent with a different noun phrase ("had their need fully met" vs "share of need met"). Add Purdue CDS aid as an eval case. Re-run the 93 evals. |

## Major

| # | Persona | Page | Issue | Screenshot | Recommended fix |
|---|---|---|---|---|---|
| M1 | All | Ask | **Answer tiles show raw database labels and enum values:** "With need ftfy", "Need fully met ft", "Factor gpa: very_important", "Factor class rank: not_considered", "Sat reading 25th", "Admit rate men", "Grad rate total" next to "Graduation rate" and "Bachelor grad rate 6yr" (three graduation figures for Ohio State), "Sat 25th composite". | docs/design/screenshots/inspect-chat-1440-answer.png, docs/design/screenshots/inspect-chat-390-answer-dark.png | Finish the label dictionary in `presentation.py` for every column the planner can read. Map enum values ("very_important" → "Very important"). Add a test that fails when a displayed label is snake_case, ends in a column abbreviation (ft, ftfy, 25th composite) or is not in the dictionary. Show one graduation figure unless the user asks for more. |
| M2 | Student | Ask | **The fallback summary reads like a data dump and has a casing bug:** "University of Michigan-Ann Arbor: average high school GPA 3.90; first-years who sent a GPA 97.8%; gPA 3.75 and higher 93.9%." | docs/design/screenshots/inspect-chat-390-answer-dark.png | The lowercase-first helper must not lowercase acronyms (GPA, SAT, ACT, ED). Write fallbacks as sentence templates per answer type ("The average admitted GPA is 3.90; 93.9% had 3.75 or higher."). Put the fallback rate on the admin dashboard. |
| M3 | Parent, student | Ask | **Earnings by major are labeled wrongly.** Chat says "median earnings four years after *starting college*" for field-of-study earnings. College Scorecard measures those after *completing* the program, and the landing page correctly says "after graduating". | docs/design/screenshots/inspect-chat-390-table.png | Label `programs.earnings_median_1yr/4yr` as "1/4 years after graduating" in labels and summary rules. Keep "10 years after starting college" only for institution-level earnings. Add an eval check. |
| M4 | Student | Ask | **False "not reported".** "compare uw madison and university of minnesota for computer science" said UW-Madison "has no computer science figures reported". `programs` has UW-Madison CIP 11.01 bachelor's earnings of $80,566 (1 yr) and $119,655 (4 yr), 2024-25. The planner matched only CIP 11.07. | n/a (API) | Give the planner a shared major → CIP-family map (computer science = 11.01, 11.07, 11.08…; neuroscience = 26.15, …), the same map as docs/counseling LIST_METHOD. Never say "not reported" before trying the family. Add an eval case. |
| M5 | Student | Ask | **"Best colleges for neuroscience under 30k" ignored the major and ranked by prestige:** MIT, Princeton, Caltech (all admit under 5%). No neuroscience filter, sorted by CollegeCopilot Score. This is the exact failure the owner flagged in the list builder. | n/a (API) | When a major is named, join `programs`/`program_awards` on the CIP family and say so in the summary. For "best" with no metric, sort by a stated measure (graduation rate, earnings for that major, net price), never by Score. Show a spread of admit rates to students. |
| M6 | Student | My Schools | **The health check reassures falsely.** A teen with only UCLA saved (9% admit) sees a green "No problems found in 1 school". | docs/design/screenshots/inspect-saved-390-teen.png | Apply `all_reach` / `no_safety` from 1 school up. Add a "List is short (under 6 schools)" caution. Never show the green "no problems" state on a list with no match or safety. |
| M7 | Visitor | Ask (live) | **The visitor limit is per IP, so a shared network locks everyone out.** From this network, the first live question returned "You've asked 3 questions today". Students on school or library Wi-Fi, or a whole family, share 3 questions a day, and the message blames the user. | n/a (live API) | Count visitor questions per device (signed first-party cookie). Keep a higher per-IP ceiling (for example 30/day). When the IP ceiling is the cause, say "Free questions from this network are used up today. Create a free account to keep going." |
| M8 | All, esp. paying | Help, Privacy, Terms, Pricing | **No support or contact email anywhere.** Help's "Contact and support" offers only the feedback form. The privacy policy says parents can ask us to show or delete data, but not how. Paying customers need a billing contact. | docs/design/screenshots/inspect-help-1440.png | Owner sets `SUPPORT_EMAIL` (custom domain). Show it in help #contact, privacy, terms, pricing FAQ and the footer. |
| M9 | Consultant, visitor | Pricing | **The Professional trial can't be started from Pricing.** The Professional card shows only a disabled "Payments coming soon", while /for-consultants has a working "Start your free trial" (in-app, no card). | docs/design/screenshots/inspect-pricing-1440.png | When payments are off, the Professional CTA should read "Start 14-day free trial" and use the /for-consultants flow. When Stripe is on, keep one trial story (card or no card) on all pages. |
| M10 | Parent, student | Lists (entry + plan-limit path) | **The "see more" path is a dead end.** "Showing 2 of 118" badges can't be clicked. The upsell "2,274 more schools fit your answers" ends at a disabled "Pro is coming soon". Free shows 6 schools in total, fewer than a real list (8–12). | docs/design/screenshots/inspect-lists-1440-results-free.png | Make "Showing 2 of N" a button that opens the upgrade dialog (or a notify-me while payments are off). For the rebuild branch: give Free a complete 3/5/4 list per LIST_METHOD, and give Pro "show more" with pagination. Keep the order by fit or chance within each group (owner's request). |
| M11 | Visitor | Landing | **The landing page over-promises the list builder.** "Reach, match and safety lists … clear rules" and "A balanced list from your scores, budget and home state", while /lists is labeled Beta and is being rebuilt after the owner's test failed. | docs/design/screenshots/inspect-landing-1440.png | Add the same "Beta" tag on the landing list cards and in the families section until the rebuild passes the ≥85% agreement bar. |
| M12 | Parent, student | School page, Compare, Ask | **The proprietary rank leads the page.** "96.2 CollegeCopilot Score · #54 of 3,060" sits in every school hero, is the first row of AI comparisons, and is the default "top result by CollegeCopilot Score" sort. This contradicts "facts first / no rankings" and the owner's anti-prestige direction. | docs/design/screenshots/inspect-school-390-dark.png, docs/design/screenshots/inspect-school-1440.png | Remove the rank from heroes and default sorts. Keep the score in its own "Our score (how it works)" section. Have the planner never sort "best" by Score unless asked. |
| M13 | Parent, student | Ask, Lists | **Special-focus schools appear in general results.** "Telshe Yeshiva-Chicago" in the colleges-near-Chicago answer, "Jewish Theological Seminary of America" as a *Match* in lists, and the for-profit "West Coast University-Texas" at the top of nursing earnings with no label. | docs/design/screenshots/inspect-lists-1440-results-free.png | Leave out Carnegie special-focus religious institutions from general searches unless asked. Badge for-profit schools ("For-profit") in tables and cards. |
| M14 | Parent | Compare | **Compare with more than 3 schools on Free fails completely.** A shared /compare link with 4 ids shows "4 of 3", a red error box and no table. | docs/design/screenshots/inspect-compare-1440-4free.png | Show the first 3 with a note "Free compares 3 at a time: remove one to see the 4th". Keep all chips. |
| M15 | All signed-in | Header, My Schools, Compare, Lists, school pages | **Every upgrade path ends at "coming soon".** Header Upgrade button, "Save unlimited with Pro", locked Deadline calendar / Export CSV / "Why this school?", the compare upsell and the list upsell all lead to Pricing, where both paid plans say "Payments coming soon". Someone ready to pay can't, and we capture nothing. | docs/design/screenshots/inspect-saved-1440-parent.png, docs/design/screenshots/inspect-compare-1440-4free.png, docs/design/screenshots/inspect-pricing-1440.png | Owner decision: either switch Stripe on, or, until then, replace Upgrade CTAs with "Notify me when Pro opens" (one-tap, stores the account id) and hide the header Upgrade button when `payments_enabled` is false. |

## Minor

| # | Persona | Page | Issue | Screenshot | Recommended fix |
|---|---|---|---|---|---|
| m1 | Parent | Landing vs school page | BU admit rate is 12.8% on the landing card (CDS 2025-26) and 11.1% on the profile and in answers (IPEDS 2023-24). Both are true, but nothing explains why they differ. | docs/design/screenshots/inspect-landing-1440.png, docs/design/screenshots/inspect-school-1440.png | Show source and year next to every admit rate in tiles. Add one line where both appear: "College's own report (2025-26) vs federal (2023-24)". |
| m2 | Student (13–17) | My Schools, Pricing | Minors still see "Save unlimited with Pro" and Pro purchase cards, though only adults can buy. | docs/design/screenshots/inspect-saved-390-teen.png, docs/design/screenshots/inspect-pricing-390-teen.png | For `13_17`, hide upsell links. On Pricing, show "Paid plans are bought by a parent or guardian". |
| m3 | Visitor | Header (mobile) | The Upgrade (lightning) button shows to signed-out visitors next to Sign up. | docs/design/screenshots/inspect-school-390-dark.png | Visitors get Sign up only. |
| m4 | All | Workspace | Three `<h1>` on one page (one empty): bad for screen readers. | docs/design/screenshots/inspect-workspace-1440-consultant.png | One h1 per visible view. Use h2 for the others. |
| m5 | All | My Schools (/chat#saved) | Document title and h1 stay "Ask CollegeCopilot" while My Schools is shown. | docs/design/screenshots/inspect-saved-1440-parent.png | Set the title to "My Schools · CollegeCopilot" and move focus to the My schools heading. |
| m6 | Consultant | Workspace | The Activity panel is empty with no empty-state text. | docs/design/screenshots/inspect-workspace-1440-consultant.png | "Nothing yet. Adding students, schools and reports shows here." |
| m7 | Parent | Ask | "Is Northeastern worth it compared to Boston College?" opens with the CollegeCopilot Score row and never addresses value at the family's income. | n/a (API) | For value questions, lead with net price at the saved income, earnings and debt. Drop the Score row. |
| m8 | Parent | Ask | "Which is cheaper … UMass Amherst or UConn?" lists both numbers but never names the cheaper one. | n/a (API) | Summary rule: comparisons state the winner and the gap ("UMass Amherst is about $7,700 a year cheaper"). |
| m9 | Parent | Ask | "BU cost at $120,000" uses the open-ended "$110k+" bracket without saying so, and gives no cost-of-attendance context. | n/a (API) | Add the note "Federal data groups all incomes over $110,000" plus a sticker-price tile. |
| m10 | All | Compare (mobile) | "Average review: Not reported" for every school; a row of nothing. | docs/design/screenshots/inspect-compare-390.png | Hide measures where every value is missing. |
| m11 | All | Ask | Source line with nested parentheses: "(2023-24 to 2026-27 (each school's latest))". | docs/design/screenshots/inspect-chat-1440-answer.png | Change to "2023-24 to 2026-27, each school's latest". |
| m12 | All | Nav, workspace, landing, chat | Naming drifts: "Students" tab, "Professional workspace", "consultant workspace", "Student workspace" (title); the chat persona chip says "I'm a counselor" while the plan targets "independent consultants"; "My Schools" (nav) vs "My schools" (h1). | docs/design/screenshots/inspect-workspace-1440-consultant.png, docs/design/screenshots/inspect-chat-1440-answer.png | Pick one: nav "Workspace", page "Professional workspace", chip "I'm a counselor or consultant", "My Schools" everywhere. |
| m13 | Parent | School page (390) | The action row clips the third button ("Compare") with no hint that it scrolls. | docs/design/screenshots/inspect-school-390-dark.png | Wrap into two rows, or add a fade edge to show it scrolls. |
| m14 | Parent, student | Plans | Free saves only 3 schools, but a list needs 8–12. The health check and family report are judged on 3 schools. | docs/design/screenshots/inspect-saved-1440-parent.png | Owner decision: Free 10 saved schools. Keep the upsell on calendar/CSV/fit. |
| m15 | All | Account deletion | Locally the sign-in isn't deleted without the service key (admin shows "Account deletions to finish"), and the old token still reads `/me/favorites` (200, empty) right after deletion. | docs/design/screenshots/inspect-admin-1440-dashboard.png | Confirm `SUPABASE_SERVICE_ROLE_KEY` is set on Render. Reject tokens of deleted user ids at once (deny-list until token expiry). |
| m16 | Family recipient | Report (expired) | The expired or invalid report page has no next step for the family. | docs/design/screenshots/inspect-report-expired-1440.png | Add "Ask the person who shared it for a new link" and a "Try CollegeCopilot" CTA. |
| m17 | Dev/admin | API | Timestamps mix local time without a zone (`created_at 11:25`) and UTC (`trial ends_at 19:25`) in the same responses. | n/a | Return ISO-8601 with an offset everywhere. Format in the browser. |

## Polish

| # | Persona | Page | Issue | Screenshot | Recommended fix |
|---|---|---|---|---|---|
| p1 | Visitor | Landing | Very long (about 10 desktop screens). "How we check", "Built for checking" and the FAQ repeat the trust message, and the Professional workspace appears only deep in "Who it helps". | docs/design/screenshots/inspect-landing-1440.png, docs/design/screenshots/inspect-landing-390.png | Cut to hero → 3 capability cards → "For families / For consultants" split with a CTA each → trust → pricing → FAQ. |
| p2 | Visitor | Landing | The hero says what the product is for families, but consultants have no entry point above the fold. | docs/design/screenshots/inspect-landing-1440.png | Add a hero secondary link "For consultants: 14-day free trial →". |
| p3 | All | Compare (mobile) | 13 measures as stacked cards make a very long page. | docs/design/screenshots/inspect-compare-390.png | Add a sticky section jump (Cost · Admissions · Outcomes · Campus). |
| p4 | Admin | Admin | The "Recent 👎 answers" heading uses an emoji, and an Oct 20 item sits among Dec data. | docs/design/screenshots/inspect-admin-1440-dashboard.png | Plain heading. Filter to the last 30 days. |
| p5 | Student | Ask | Ohio State answer: "graduation rate 88.0% … overall completion rate 87.7%". Two near-identical numbers confuse. | n/a | Show one (the 6-year bachelor's rate) unless asked. |
| p6 | Consultant | Workspace | Deadline rows repeat "Maya R." for every school. | docs/design/screenshots/inspect-workspace-1440-consultant.png | Group by student when there are 3 or more deadlines in a row. |

---

## Answer quality: 15 realistic questions (local, Haiku 5.5)

| # | Who | Question | Verdict | Note |
|---|---|---|---|---|
| 1 | Parent | BU cost at $120k | OK | Correct bracket figure ($47,504); no bracket note (m9) |
| 2 | Parent | UMass vs UConn at $60k | OK | Doesn't name the cheaper one (m8) |
| 3 | Parent | Ohio State graduation | OK | Three graduation labels (M1, p5) |
| 4 | Parent | Texas nursing earnings | Wrong wording | "after starting college" (M3); for-profit not labeled (M13) |
| 5 | Parent | Northeastern vs BC "worth it" | Weak | Leads with Score; no value framing (m7, M12) |
| 6 | Parent | Michigan GPA | OK data, bad labels | "Factor gpa: very_important" (M1) |
| 7 | Parent | Purdue full need | **Wrong** | Misstated statistic (B2) |
| 8 | Parent | Near Chicago, >50% admit, <$20k | OK | Yeshiva in results (M13) |
| 9 | Student | UCLA SAT | Good | Says test-blind ("Not considered"); raw labels |
| 10 | Student | Neuroscience under 30k | **Wrong** | Major ignored, prestige sort (M5) |
| 11 | Student | Tufts ED deadline | Excellent | ED I passed, ED II Jan 4 |
| 12 | Student | Georgia Tech out of state | Good | Honest about missing out-of-state data |
| 13 | Student | UW vs Minnesota CS | **Wrong** | False "not reported" (M4) |
| 14 | Student | Merit aid at 1400 SAT | Good | Raw labels |
| 15 | Student | Teen with name and address | Excellent | Details stripped, explained, pointed to lists |

Average latency was 5.9 s (3.6–11.4 s). Score: 3 wrong, 1 weak, 11 OK or better. For a product whose promise is
"answers you can check", a 20% wrong rate on realistic questions is the biggest risk after B1.

## Missing features a paying customer expects

1. **A way to pay**, or at least a waitlist. Also receipts and invoices, and a plan / billing page that shows the current plan correctly (B1, M15).
2. **A support email** and response promise, and a status page (M8).
3. **Lifecycle emails:** welcome, trial ends in 3 days, deadline reminders (7 days / 1 day), weekly "what changed" for saved schools.
4. **An application tracker with status** (researching → applied → admitted / denied / waitlisted → deposit), application fee, supplemental essays count, recommendation letters, test policy per school.
5. **Net price for a specific income**, not just 5 brackets. Link to each college's official net price calculator. SAI/aid estimate explained.
6. **Browse and filter without AI:** a school search page with filters (state, size, admit rate, cost at my income, major offered) that doesn't use questions.
7. **Saved chat history** (threads) and "save this answer to My Schools / a student".
8. **Consultant:** read-only family or student portal link per folder (live, not a 30-day snapshot), branded PDF reports (logo), CSV import of a caseload, per-student tasks and reminders, meeting-notes template, a second seat for an assistant, yearly Professional price.
9. **Parent:** more than one student (siblings) on one Pro account, share with a co-parent.
10. **Trust pages:** data freshness and changelog ("data updated on …"), an accessibility statement, an "export my data" button.
11. **Install as an app** (PWA manifest + icon) for phones, the main device per the design system.

## Top 10 fixes, ranked

1. **B1:** the Professional trial must get Professional limits and lose the Free and Upgrade messaging.
2. **B2:** the summary checker must check meaning, not just numbers (ratio and label match); re-run the evals.
3. **M15 / M9 / M10:** switch on Stripe or replace every dead "coming soon" upgrade with notify-me; start the Professional trial from Pricing.
4. **M1 + M2:** human labels for every column and enum, sentence-style fallbacks, fix "gPA".
5. **M4 + M5:** major-aware answers (CIP-family map shared with the list method); no Score/prestige default sort.
6. **M3:** correct the "after graduating" vs "after starting college" earnings wording.
7. **M8:** a support email everywhere (owner sets SUPPORT_EMAIL).
8. **M6:** the health check flags short or one-school lists; no false green.
9. **M7:** device-based visitor limits with a higher per-IP ceiling and honest wording.
10. **M12 + M13:** take the rank out of heroes and default sorts; filter special-focus schools and label for-profits.

## Screenshots

All in `docs/design/screenshots/`: inspect-landing-{1440,390,1440-dark,390-dark}, inspect-chat-{1440-empty,390-empty,1440-answer,390-answer-dark,390-table,390-limit}, inspect-school-{1440,390,390-dark}, inspect-compare-{1440,390,1440-4free}, inspect-lists-{1440,390-parent,1440-results-free,390-results-visitor}, inspect-pricing-{1440,390,390-teen}, inspect-help-{1440,390-dark}, inspect-consultants-{1440,390}, inspect-privacy-390, inspect-terms-1440, inspect-404-1440, inspect-report-{1440,390,expired-1440}, inspect-saved-{1440-parent,390-parent,390-teen}, inspect-workspace-{1440-visitor,1440-consultant,390-consultant,1440-student-dark,390-student}, inspect-admin-{1440-login,1440-dashboard}, inspect-live-{landing-1440,landing-390,school-390,pricing-1440}.

No code was changed: no broken links were found, and the typos found (m11, the "gPA" casing) are in code paths that
engineers should fix with tests.
