# Homepage messaging brief (new welcome page) + /for-families brief

Prepared 2026-12-27 by the startup advisor (AI agent). For the UX writer and designer. Content only; no code was changed.
Rules for everything below: no invented numbers, no testimonials or logos until real customers give written permission, no "% chance", no
"COPPA/FERPA compliant" or "lawyer-approved" wording unless the lawyer writes it. Counts (colleges, deadlines, CDS colleges) must come live from the
database, as the current landing page already does. Prices must come from the pricing config/Stripe, never be typed into the page.

## 1. Goal and structure

One page that shows almost everything the product does, then lets each visitor choose their path:
- **Students and families** → ask a question, build a list, see what a school really costs. Free.
- **Counselors and consultants** → see the workspace, list checks and family reports. 14-day free trial.

Primary goal per audience: families = start using it free (first question or first list); consultants = start the trial.

## 2. Headline options

Pick one main headline; the tagline stays "College answers you can check."

1. **"College answers you can check."** Sub: "Cost at your income, admissions, outcomes and deadlines for every U.S. college, each number with its
   official source and year. For families, and for the counselors who advise them." *(recommended: short, already our brand)*
2. **"Every college number, with its receipt."** Same sub-line.
3. **"The college research you do in forty tabs, done in seconds, and every number cited."**
4. **"Know what a college will really cost, and where you stand, from official data."** *(family-leaning)*

Trust line under the headline (keep): **No ads · No college pays us · We never sell student data.**

## 3. Section order

1. **Hero**: headline, sub-line, the ask box (visitors get a few free questions), three example questions, and two clear doors:
   [I'm a student or parent → Start free] and [I'm a counselor or consultant → See the workspace].
2. **Proof strip (honest, live)**: "{colleges} U.S. colleges from federal data" · "{deadlines} Fall 2027 deadlines from colleges' own pages" ·
   "{cds_count} colleges' own Common Data Sets checked" · "Source and year on every number". All counts live.
3. **A real answer, shown**: the existing UCLA cost-by-income example card with its source line (a genuine output, labelled as an example).
4. **What it does (capability grid)**: the full list in section 4, grouped Ask · Research · Decide · Advise, each with a plan badge (Free / Pro / Professional).
5. **For students and families** (section 5).
6. **For counselors and consultants** (section 6), with real workspace screenshots using sample students.
7. **How we check our numbers**: numbers come from data, never typed by the AI; "Not reported" instead of guesses; data years shown; two-method
   checks for Common Data Sets; link to /help sources table and (once live) the monthly accuracy audit.
8. **What we don't do** (builds trust): no "% chance", no essays written for you, no selling names to colleges, not a replacement for the college's
   own net price calculator or your counselor's judgment.
9. **Pricing summary**: Free / Pro / Professional cards pulled from config, link to /pricing.
10. **FAQ** (6-8 questions, below).
11. **Final call to action, split by audience.**

## 4. Capability list with one-line benefits

Plan badge in brackets; confirm each against plans.py before publishing.

**Ask**
- **Plain-English questions about any U.S. college** [Free, daily limit]: "Cheapest public colleges in Ohio with graduation above 60%": an answer,
  chart and table in seconds, each with its source.
- **Earnings and debt by major** [Free]: what graduates of a specific major at a specific college earn and borrow.
- **Follow-up questions** [Free]: refine an answer without starting over.

**Research**
- **Full school profiles** [Free]: admissions, cost by income, majors, outcomes, campus safety, deadlines and federal oversight status on one page.
- **Cost at your family's income** [Free]: the average price after grants for families in your income range, not the sticker price.
- **Admitted-student GPA and Early Decision rates** [Free]: from colleges' own Common Data Sets, for the ~{cds_count} colleges that passed our checks.
- **Financial-health warnings** [Free]: federal cash monitoring, failing financial responsibility scores and closures, explained plainly.
- **State grant programs** [Free]: major state aid with amounts and deadlines quoted from the state agency.
- **Deadlines from colleges' own pages** [Free to view; calendar export on Pro]: ED, EA and regular deadlines for Fall 2027 with passed dates marked.

**Decide**
- **Side-by-side compare** [Free up to 3; Pro up to 10]: cost, graduation, earnings, safety; the stronger value marked on each line.
- **Reach, match and safety list builder** [Free, small lists; Pro larger]: a balanced list from scores, major, budget and home state, with the reason
  for every school. *(Show only after the rebuild passes the expert bar; until then keep the Beta label visible.)*
- **Saved schools, checklists and calendar (.ics)** [Pro]: keep the search organised and deadlines on your phone.
- **CSV export** [Pro]: take your list anywhere.

**Advise**
- **Student folders** [Professional]: one private, encrypted folder per student with first name or initials only.
- **List health check** [Professional; Free for one list if plans.py keeps that]: flags no affordable school, all reaches, bunched deadlines, risky schools.
- **Caseload dashboard** [Professional]: every deadline and list warning across all students.
- **One-click family report** [Professional]: a printable, cited report for each family, link expires in 30 days, no student names.

## 5. Students and families section

- **Heading:** "Know what you'd pay, and where you stand."
- **Body:** "Ask anything about a college in plain English. See the price for families at your income, not the sticker price. Build a balanced
  list with the reason for every school. Every number shows where it came from."
- **Three highlights:** Cost at your income · Lists with reasons, no made-up chances · Deadlines from the college's own page.
- **Teen note (small):** "Students 13 and older can use the free plan. Paid plans are bought by a parent or guardian."
- **CTA:** primary [Start free, no card]; secondary [Ask a question now].

## 6. Counselors and consultants section

- **Heading:** "Every student you advise, checked against official data."
- **Body:** "A folder for each student, their list checked for cost, balance and deadlines, one dashboard for your caseload, and a family report you
  can send in one click. Works alongside the practice software you already use."
- **Three highlights:** List health check · Caseload deadlines · Cited family reports.
- **Privacy line:** "First names or initials only. Encrypted. No ads, and no college pays us."
- **School counselors line:** "School counselors can use a free account today; we are working on a version for schools."
- **CTA:** primary [Start your 14-day free trial]; secondary [See the workspace] → /for-consultants.

## 7. Honest proof points we can use today

- Live counts from our database (colleges, deadlines, CDS colleges).
- Named sources with years: College Scorecard 2024-25, IPEDS 2023-24, colleges' Common Data Sets 2023-24 to 2026-27, Federal Student Aid lists
  with their dates, Census PSEO.
- "Numbers are formatted by code from official data, never typed by the AI."
- "No ads. No college pays us. We never sell student data."
- Our measured answer-quality test (93 of 93 questions answered correctly in our own evaluation) **only if** the page says it is our internal test
  and links to how it was run; otherwise leave it out.
- Later, once true: monthly accuracy audit pass rate; real consultant quotes with written permission; number of family reports shared.

Never use: user counts we don't have, "trusted by thousands", star ratings, fake logos, "AI counselor" claims, admission-chance claims.

## 8. FAQ (suggested questions)
1. Where do your numbers come from? 2. Does the AI ever make up numbers? 3. Is it free? What do paid plans add? 4. Can you tell me my chances?
(No; we place schools with clear rules and show why.) 5. How is this different from ChatGPT or Niche? (Cited official numbers; no college pays us.)
6. Is it safe for teens? 7. I'm a consultant: does it replace my CRM? (No; it works alongside it.) 8. How current is the data?

## 9. Calls to action per audience
| Where | Families | Counselors and consultants |
|---|---|---|
| Hero | Start free | See the workspace |
| Audience section | Start free, no card / Ask a question now | Start your 14-day free trial / See the workspace |
| After pricing | Start free | Start free trial |
| Final band | "Ask your first question" | "Try it with one real student this week" |

## 10. SEO
- **Title (≤60 chars):** `CollegeCopilot: College answers you can check`
- **Meta description (≤155 chars):** `Cost at your income, admissions, outcomes and deadlines for 6,000+ U.S. colleges, each number with its official source. Free for families.`
- **H1:** the chosen headline. One H1 only.
- Open Graph title/description match; og-image already redrawn.
- Keep JSON-LD Organization + WebSite (search action to the ask box) if the SEO engineer's setup supports it.

---

## 11. Short brief: /for-families page (recommended)

Why: parents search for cost and aid questions ("what will we pay at X", "compare financial aid offers"), and the homepage must also serve
consultants. A family page can rank for those searches and carry the spring offer-comparison feature when it exists.

- **Title:** `College costs for your family, from official data · CollegeCopilot`
- **Meta:** `See what families at your income pay after grants, compare colleges side by side, and build a balanced list. Every number cited. Free to start.`
- **H1:** "What will college really cost your family?"
- **Sections:** (1) cost at your income with the live example card; (2) compare up to 3 schools free; (3) build a balanced list (with honest Beta note
  until the rebuild passes); (4) deadlines and state grants; (5) financial-health warnings ("is this college financially stable?"); (6) aid-offer
  comparison (only when built: "Got your offers? Compare grants, loans and the real 4-year cost"); (7) for teens and parents: privacy, adult-only
  purchases; (8) Free vs Pro (season pass) from config; (9) FAQ.
- **CTA:** [Start free, no card]; secondary [Ask a question].
- **Honesty:** net price is an average for families in your income range, not a personal offer; always run the college's own net price calculator (link it).
