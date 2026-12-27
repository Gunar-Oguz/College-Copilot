# CollegeCopilot launch plan

Prepared 2026-12-27 by the Head of Growth and Launch (AI agent). Inputs: docs/team/HANDOFFS.md, docs/strategy/MARKET_RESEARCH.md,
docs/strategy/POSITIONING_ONE_PAGER.md, docs/finance/ (finance-pricing branch), docs/LIMITS.md, docs/PAYMENTS.md, docs/LAUNCH.md and the
live site https://collegecopilot.onrender.com. No accounts were created and nothing was posted. Claude API spend for this work: $0.

Companion files: [CHANNELS.md](CHANNELS.md), [ANNOUNCEMENTS.md](ANNOUNCEMENTS.md), [SEO.md](SEO.md), [OWNER_LAUNCH_STEPS.md](OWNER_LAUNCH_STEPS.md).

## 1. The shape of the launch

| Phase | Dates (target) | Who | Goal |
|---|---|---|---|
| 0. Get ready | now - Jan 3, 2027 | owner + engineers | Every "must be true" item in section 2 checked |
| 1. Soft launch (invite-only, quiet) | Mon Jan 4 - Sun Jan 31, 2027 | 20-40 independent consultants (IECs), 10-20 school counselors, 50-100 families the owner knows or reaches one-to-one | Find wrong numbers, confusing screens and billing bugs while the audience is small and forgiving |
| 2. Public launch | target week of Feb 8, 2027 (only when section 2 "public" gates are all green) | everyone: Product Hunt, LinkedIn, consultant newsletters, Reddit where allowed, launch blog post | First 1,000 accounts and first paying consultants |
| 3. Learn and improve | Feb - early Apr 2027 (to day 90 = Apr 4) | owner weekly routine (section 5) | Fix the top feedback every week; decide prices/limits from real numbers |

Dates move if a gate is not green. **Launch on gates, not on dates.**

**Why these dates:** January is regular-decision deadline month (the ideal time to show consultants deadline and list tools);
February-April is when families get admission and aid offers and compare real costs (our strongest feature: cost at your
income, from official data). Product Hunt and LinkedIn work best on weekdays (Tue-Thu).

**Positioning used everywhere** (from the research): *College answers you can check.* Every number comes from official U.S.
data with its source and year; the AI never makes up numbers. No ads, no college pays us, we never sell student data.
Primary paying audience: independent consultants (Professional, $99/month, 14-day trial). Families and students: Free, Pro
$29.99/month or $199/year.

## 2. What must be true before announcing (dated checklist)

Owner steps are explained one at a time in [OWNER_LAUNCH_STEPS.md](OWNER_LAUNCH_STEPS.md). "Eng" = engineer task.

### 2a. Before the soft launch (target: done by Sun Jan 3, 2027)

| # | Item | Owner of task | Target date | How to check it is true |
|---|---|---|---|---|
| S1 | **Anthropic: card added + monthly spend limit set** (the $100 promo credit expires **Jan 16, 2027**; without a card the AI stops) | owner | Dec 30 | Console → Limits shows the limit (finance plan: $175/month org; $150 for the site) |
| S2 | Support email exists and works (e.g. support@ your domain), `SUPPORT_EMAIL` set in Render, a test email to it arrives | owner + eng | Dec 31 | Footer, privacy and terms show the address; you receive a test |
| S3 | Uptime monitor on `/health` and `/health/deep`, alert to owner's phone/email | owner | Dec 31 | Turn the alert test on once; it arrives |
| S4 | Error alerts (Sentry, free tier) `SENTRY_DSN` set in Render | owner + eng | Jan 2 | A test error appears in Sentry, with no personal data in it |
| S5 | Render logs show "Profile encryption: on"; encryption key and admin token saved in password manager | owner | Dec 30 | Owner confirms |
| S6 | Stripe in **test mode** end to end: Pro monthly, Pro yearly, Professional trial, cancel, failed card, refund (docs/PAYMENTS.md section 6) | owner + eng | Jan 3 | All 8 checks in docs/PAYMENTS.md pass |
| S7 | Admin page works: feedback list, AI cost dashboard, usage counts | owner | Jan 2 | Owner signs in at /admin and sees all three sections |
| S8 | A one-page "known limits" note for testers (deadlines cover ~410-450 schools, CDS data ~150 colleges, no "% chance") | eng/growth | Jan 3 | Linked in the invite email (ANNOUNCEMENTS.md section 4) |

Soft launch can run **with payments in test mode** ("Pro coming soon" shows without live keys). Consultants in the soft launch
get the 14-day in-app workspace trial.

### 2b. Before the public launch (target: all green by Fri Feb 5, 2027)

| # | Item | Owner of task | Target date | How to check |
|---|---|---|---|---|
| P1 | **Lawyer review done** of privacy policy, terms, the age gate/minors flow, the consultant workspace (consultants storing minors' first names/notes), refund policy, and this marketing copy. Marketing never says "COPPA/FERPA compliant" or "lawyer-approved" unless the lawyer writes that wording | owner | Jan 22 | Lawyer's written notes; engineer applies edits; terms no longer show placeholder text |
| P2 | Business set up for Stripe (legal name, tax ID/EIN or SSN, bank account), **Stripe live mode on**, live price ids in Render, one real $29.99 purchase by the owner then refunded | owner | Jan 29 | Purchase and refund visible in Stripe live dashboard; plan switches on and back off in the app |
| P3 | **Custom domain** live (e.g. collegecopilot.com or similar), HTTPS, `APP_URL` updated, old onrender address redirects (301) to it, Supabase Auth URLs updated, Google sign-in tested | owner + eng | Jan 15 | Visiting the onrender address lands on the new domain; sign-in works |
| P4 | Email sending for sign-up confirmations from the custom domain (Supabase custom SMTP via Resend/Postmark) so emails don't land in spam | owner + eng | Jan 22 | Sign-up email from a new Gmail account lands in Inbox |
| P5 | SEO "must do" items from SEO.md section 9 (robots fix so Google can read school pages, canonical tags, sitemap) | eng | Jan 22 | Google Search Console "URL inspection" of a school page shows the school's numbers in the rendered page |
| P6 | Hosting sized for launch traffic (finance plan ~$51/month: Render Standard + Supabase paid with backups) and Redis set (Upstash free) | owner | Feb 1 | Render shows Standard; Supabase shows daily backups |
| P7 | Soft-launch "stop-ship" issues fixed: zero known wrong numbers, no open billing bug, all feedback marked "Mark done" or "Not doing" | eng | Feb 5 | /admin feedback list reviewed |
| P8 | Budget guards confirmed: `AI_SPEND_DAILY_LIMIT_USD=15`, `AI_MONTHLY_BUDGET_USD=150`, free pools 150/40 a day | eng | Feb 1 | /admin AI costs tiles show the hard stop and budget |
| P9 | Bot protection (Cloudflare Turnstile keys set) so a launch spike can't burn the free AI pool | owner + eng | Feb 1 | Visitor question shows the human check when expected |
| P10 | Announcement drafts reviewed by owner (and lawyer for claims) | owner | Feb 5 | ANNOUNCEMENTS.md drafts edited and approved |
| P11 | Product Hunt: owner's personal account exists, active a few weeks before posting (company accounts can't post) | owner | Jan 15 | Account created by owner (agents never create accounts) |

**Stop rule:** if any wrong number is reported during the soft launch, the public launch waits until the cause is fixed and the
same check passes across all schools (not only the reported one).

## 3. Soft launch (Jan 4 - Jan 31, 2027)

- **Invite list (owner builds it):** consultants the owner knows or can reach one-to-one (LinkedIn, local IEC groups, HECA/IECA
  members met at events), school counselors at 3-5 local high schools, families from the owner's own network. Aim: 40 IECs,
  20 counselors, 100 families invited; expect about half to try it.
- **Invite email:** ANNOUNCEMENTS.md section 4 (consultants) and a short family version. Each invite asks for **one** thing:
  "use it on a real student question this week, then press Feedback on any page."
- **Weekly:** owner sends one short "what we fixed this week because of you" email to testers (builds trust, drives return).
- **Ask testers (adults only) for permission** before quoting anything they say publicly; save their written yes. No made-up or
  paraphrased "testimonials". Under-18 users are never asked for quotes.
- **Exit criteria for public launch:** at least 25 people used it on a real question; 10 consultants opened the workspace; at least
  one consultant says they would pay; no open wrong-number reports; Stripe live test passed.

## 4. 90-day plan (day 1 = Mon Jan 4, 2027; day 90 = Sun Apr 4, 2027)

### Metrics (all from tools we already have, no tracking pixels)

| Metric | Definition | Where to read it |
|---|---|---|
| New accounts | sign-ups per week | Supabase → Authentication → Users (count by date); admin "People" by plan |
| **Activation rate** | share of new accounts that got at least one AI answer **and** used one tool (list, compare, saved school, or report) in their first week. Proxy until an engineer adds a server-side aggregate: (questions asked + lists built + comparisons + schools saved in the week) vs new accounts | /admin usage counts (daily totals: questions asked, lists built, comparisons, schools saved, reports shared) |
| **Questions per active user** | AI answers in the week ÷ people who asked at least one | /admin AI costs → "By plan" table (AI answers, People) |
| **Free-to-paid conversion** | new paid subscriptions (Pro + Professional) ÷ new free accounts, same month; and Professional trials → paid after day 14 | Stripe dashboard (subscriptions, trials) + Supabase user count |
| **AI cost per user** | AI spend this week ÷ people who asked at least one; also cost per AI answer | /admin AI costs tiles ("Cost per AI answer", "Projected month") and Anthropic Console → Usage (the real bill) |
| Feedback volume and quality | feedback items per week; share of "Did this answer help you decide?" = yes; number of wrong-number reports (target 0) | /admin → Product feedback (filters, CSV export) |
| Shared family reports | reports shared and opened per week (consultant value) | /admin usage counts ("Reports shared", "Shared reports opened") |
| Uptime | % of time up; number of alerts | uptime monitor |
| Revenue | monthly recurring revenue (MRR) | Stripe dashboard |

Targets below are **estimates** to steer by, not promises. The market research day-90 goals (15 paying consultants, 100 active
counselors, 2,000 families, 500 shared reports) are the stretch line.

### Week by week

| Week (Mon) | Focus | Weekly goal | Metric to watch |
|---|---|---|---|
| 1 (Jan 4) | Soft launch wave 1: 15 IECs, 10 counselors, 30 families | 20 people ask a real question | feedback items >= 10; wrong numbers = 0 |
| 2 (Jan 11) | Fix week-1 feedback; wave 2 invites; Anthropic card in place before Jan 16 | 40 activated testers | activation >= 40% of testers |
| 3 (Jan 18) | Consultant workspace deep-use: ask 5 IECs for a 20-minute screen-share (owner) | 10 IECs create 3+ student folders | reports shared >= 15 |
| 4 (Jan 25) | Stripe live, domain, lawyer edits applied; stop-ship fixes | all public gates green | billing test pass; open stop-ship = 0 |
| 5 (Feb 1) | Prepare: Product Hunt page, blog post, LinkedIn post, consultant email list (opted-in only) | drafts approved | — |
| 6 (Feb 8) | **Public launch week**: blog post Mon, Product Hunt Tue, LinkedIn Tue, consultant email Wed, Reddit (only where rules allow) Thu | 500 new accounts | activation >= 35%; AI cost/day under $15 hard stop |
| 7 (Feb 15) | Follow up every comment and feedback; fix top 3 issues; publish "what we changed after launch" | 200 more accounts | feedback/week; questions per user >= 5 |
| 8 (Feb 22) | Consultant outreach: HECA/IECA communities (per CHANNELS.md), offer a free 30-min live demo webinar | 15 Professional trials started | trial starts |
| 9 (Mar 1) | Families: aid-offer season content ("compare your offers at your income") on blog + school pages | 2 helpful posts | organic visits to /school pages (Search Console) |
| 10 (Mar 8) | First trial cohort ends: ask non-converters why (one-question email) | 5 paying consultants | trial → paid >= 25% (estimate) |
| 11 (Mar 15) | Publish first public accuracy check (sample of numbers re-verified vs source) | accuracy page live | wrong-number reports = 0 |
| 12 (Mar 22) | Counselor channel: local PTAs / counselor networks (CHANNELS.md); free counselor accounts decision | 30 active counselors | — |
| 13 (Mar 29) | Day-90 review: price, limits, free pools, which channels worked; decide next 90 days | written review | MRR; cost per user; free-to-paid |

**Cost guardrails all 90 days:** if "Projected month" on /admin passes $150, lower `FREE_QUESTIONS_DAILY_CAP` before anything else;
paid users are never cut. If AI cost per active user passes $0.50/month on Free, review the free limit (finance estimate:
~$0.0016 per answer on Haiku 5.5, so 150 answers ≈ $0.24).

## 5. Weekly feedback routine (owner, every Monday, ~45 minutes)

1. **/admin → Product feedback** (10 min). Filter to the last 7 days. Read every item. For each: *Approve / Hide* if it is a
   review, *Mark done* when fixed. Export CSV if you want a record.
2. **Sort into 4 buckets** (10 min): (a) wrong number or wrong source → stop-ship, fix this week; (b) confusing words or screen →
   copy fix; (c) missing feature people ask for twice or more → add to the list; (d) billing/account problem → answer the person
   from the support inbox the same day.
3. **/admin → AI costs** (5 min). Note: spend this week, projected month, cost per AI answer, cache hit rate, answers by plan.
   Compare with the budget ($150/month for the site).
4. **/admin → Usage counts** (5 min). Note the 14-day totals: questions asked, lists built, comparisons, schools saved, reports
   shared/opened, feedback sent. Write the numbers in a simple spreadsheet, one row per week.
5. **Stripe dashboard** (5 min). New subscriptions, trials started, trials converted, cancellations (read cancellation reasons).
6. **Support inbox** (5 min). Anything unanswered over 48 hours gets answered now.
7. **Pick the top 3 fixes** for the week and give them to the engineer agent in one message. Then email testers/users "what we
   changed" (1 paragraph).

Monthly add-on: read Search Console (which school pages people find us through) and the Anthropic Console bill vs the admin
estimate.

## 6. Honest-marketing rules (apply to every post, email and page)

- **No fake or paid-for reviews or testimonials**, no reviews from staff or family without disclosure (FTC rule on consumer
  reviews and testimonials, in force since Oct 21, 2024: https://www.ftc.gov/business-guidance/resources/consumer-reviews-testimonials-rule-questions-answers).
  Quote real users only with their written permission; never quote minors.
- **No "best", "#1", "most accurate", "guaranteed"**, no admissions-outcome promises, no "% chance" claims.
- **No legal-compliance claims** ("COPPA compliant", "FERPA compliant") unless the lawyer approves exact wording. Say what we do
  instead: "We don't use ads, analytics or tracking cookies" (true per privacy.html; re-check before each launch post).
- **Minors:** never target under-13s; no ads targeted at teens; no tracking pixels (Meta/TikTok/Google ads pixels) without a
  lawyer's review; students are reached through parents, counselors and consultants first. COPPA background:
  https://www.ftc.gov/business-guidance/resources/complying-coppa-frequently-asked-questions
- **Email:** only to people who asked or whom the owner knows personally; every marketing email has the business's postal address
  and a working unsubscribe, honored within 10 business days (FTC CAN-SPAM guide:
  https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business). No bought lists.
- **Numbers in marketing** (6,273 colleges, ~150 Common Data Sets, deadlines for ~410-450 schools) must be re-checked against the
  live site's /api/stats on the day of posting.
- **Disclose ownership** when the owner posts about the product anywhere ("I built this").
