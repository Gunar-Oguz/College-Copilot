# CollegeCopilot pricing, unit economics and AI access

Prepared 2026-12-26 by the financial analyst (step 8). Branch `finance-pricing`. No code was changed; everything
marked "to build" is for the engineers after the owner decides. Claude API spend for this work: **$0** (no API calls).

Labels used below: **[measured]** = from our own runs or logs; **[official]** = from the vendor's pricing page,
read on 2026-12-26; **[estimate]** = my assumption, explained; **[benchmark]** = third-party industry figure.

---

## 0. The five things that matter

1. **One AI question costs about 1.5 cents today** (Claude Haiku 4.5) [measured, see §1]. That is cheap for a
   paying user and expensive for free users at scale: at 1,000 monthly users, free questions cost more than
   all hosting together.
2. **Anthropic now sells Claude Haiku 5.5 at one tenth of Haiku 4.5's price** ($0.10 / $0.50 per million tokens
   vs $1 / $5) [official], and Haiku 4.5's retirement date is "not sooner than October 15, 2026", a date that
   has already passed [official, model deprecations page]. Moving to Haiku 5.5 (after our 76-question eval
   passes on it, about $0.50 of API spend, owner approval needed) should cut the cost per question to about
   **0.3 cents** [estimate] and is the single biggest money decision in this document.
3. **Prices: Free, Pro $19/month or $149/year, Professional $49/month or $490/year.** Quality-first, above the
   $10 "generic AI" apps, below Road2College ($25-60) and far below counselor software ($69-229).
4. **Every plan gets an explicit AI allowance** with a daily and a monthly fair-use limit. Today Pro is
   uncapped and outside the site-wide cap, so one scripted Pro account could spend hundreds of dollars a day.
   The Anthropic Console spend limit is the last line of defense: **$175/month at launch** ($150 for the live site, $25 for agents).
5. **Break-even:** 4 Pro subscribers cover hosting (~$51/month). Covering free users too needs about
   350 monthly users at a 4% paid conversion on Haiku 4.5, or about 400 users at only 2% on Haiku 5.5.

---

## 1. Unit economics

### 1.1 How a question is answered (what we pay for)

Read from the code (`backend/planner.py`, `backend/answering.py`):

- **Planner:** up to 8 Claude calls (`MAX_TOOL_ROUNDS = 8`), `max_tokens=1500` each, forced tool use. The
  long system prompt (database schema + rules) is cached for 1 hour (`PROMPT_CACHE_TTL=1h`). On the eval the
  planner made **187 calls for 76 questions = 2.5 calls per question** [measured, docs/QA_REPORT.md].
- **Summary:** 1 more call (`max_tokens=300`), plus 1 retry if the number check rejects it.
- **List builder, list health check, family report, compare, school pages:** no AI (SQL rules). Only
  `pro_features.py` "fit" text uses one short call (`max_tokens=250`).

### 1.2 Model prices [official, platform.claude.com/docs/en/about-claude/pricing, read 2026-12-26]

| Model | Input | 1h cache write | Cache read | Output | Note |
|---|---|---|---|---|---|
| Claude Haiku 4.5 (live today) | $1.00 / MTok | $2.00 | $0.10 | $5.00 | retirement "not sooner than Oct 15, 2026" |
| Claude Haiku 5.5 (prompts ≤100K tokens) | $0.10 | $0.20 | $0.01 | $0.50 | ~30% more tokens for same text; thinking on by default |
| Claude Sonnet 5.6 | $2.00 | $4.00 | $0.10 | $10.00 | candidate "Deep answer" model |

MTok = one million tokens. Batch API is 50% off but our answers are live, so it does not apply.
Note: `evals/run_eval.py` prices cache writes at $1.25 (the 5-minute rate); the planner uses the 1-hour cache,
which is billed at $2.00, so the eval script slightly under-reports cost. Fix when convenient.

### 1.3 Cost per question

| Source | Questions | Cost | Per question |
|---|---|---|---|
| QA eval on Postgres, planner only [measured] | 76 | $0.54 | $0.0071 |
| Launch measurement, warm cache (docs/LAUNCH.md) [measured] | – | – | $0.009 (≈$0.03 for the first question after the cache expires) |
| Owner's eval figure, planner + summary [measured] | 76 | $1.22 | $0.016 |

Token counts per question are **not logged** in production (`query_logs` has no token columns), so I could not
verify against live traffic. The planner already collects `answer.usage`; storing it is a to-build item (§6).

**Planning figures** (what the projections use):

| Case | Haiku 4.5 (today) | Haiku 5.5 (after migration) [estimate] | Why |
|---|---|---|---|
| Typical question, all calls | **$0.015** | **$0.003** | upper end of measured range; 5.5 = 1/10 price × 1.3 tokenizer × ~2 for thinking at low effort |
| Long follow-up / 8 tool rounds (worst normal case) | $0.05 | $0.01 | 8 calls with growing context |
| With an answer cache for repeated questions (to build) | ~$0.011 | ~$0.002 | assumes 25-30% of free questions are repeats of the top questions shown on /admin [estimate] |
| "Deep answer" on Sonnet 5.6 | – | **$0.04** | ~25K cached + ~8K new input, ~2K output incl. thinking [estimate; measure with a 20-question eval, ~$1] |

Haiku 5.5 migration notes for engineers (from the official migration guide): thinking is on by default, so code
that reads `message.content[0].text` (the summary in `answering.py`) must read blocks by type; thinking counts
toward `max_tokens` (the 300-token summary cap must grow); use `output_config.effort: "low"`; check that the
planner's forced `tool_choice: {"type": "any"}` works with thinking on Haiku 5.5 before switching; re-run the
76-question eval and the summary number checks. **Do not switch without the eval at 76/76.**

### 1.4 Fixed monthly costs

| Item | Plan | Monthly | Source |
|---|---|---|---|
| Web server | Render 1 CPU / 2 GB ("Standard", plan id 1c-2g), 3 workers | $25 | [official] render.com/pricing |
| Render workspace | Hobby (1 seat) | $0 | [official]; Pro workspace $25 only if more seats are needed |
| Database + sign-in | Supabase Pro: 8 GB disk, 100K auth users, daily backups 7 days, never paused | $25 | [official] supabase.com/pricing (Free pauses after 1 week idle and has no backups: not acceptable for a paid product) |
| Domain | any registrar | ~$1.25 | [estimate] $10-15/year |
| Redis (Upstash), Sentry, UptimeRobot | free tiers | $0 | per docs/LAUNCH.md |
| **Total fixed** | | **≈ $51** | today the site runs on Render Starter $7 + Supabase Free |

Step-ups [estimate]: above ~1,500 monthly users, Render 2 CPU / 4 GB ($85) + Supabase compute upgrade
(~$15) ≈ **$126**; above ~4,000, two web instances + larger database ≈ **$255**. QA's load test supports the
first step: 3 workers handled 1,000 users / 50 concurrent with 0 errors; the bottleneck is AI concurrency
(4 per worker), not the server.

### 1.5 Payment fees [official, stripe.com/pricing and stripe.com/tax/pricing]

Card 2.9% + $0.30; Stripe Billing 0.7% of subscription volume; Stripe Tax Basic 0.5% per transaction where we are
registered (no-code integrations like Checkout). Total ≈ **4.1% + $0.30 per charge**.

| Price | Net after fees |
|---|---|
| Pro $19/month | $17.92 |
| Pro $149/year | $142.59 ($11.88/month) |
| Professional $49/month | $46.69 |
| Professional $490/year | $469.61 ($39.13/month) |

Blended (assume 30% choose yearly [estimate]): **Pro ≈ $16.11/month, Professional ≈ $44.42/month**.

### 1.6 Cost per active user by usage profile (AI only)

| Profile | Questions / month [estimate] | Haiku 4.5 | Haiku 5.5 |
|---|---|---|---|
| Visitor, no account | 4 | $0.06 | $0.01 |
| Free, light | 15 | $0.23 | $0.05 |
| Free, at the monthly limit | 150 | $2.25 | $0.45 |
| Pro, typical family | 100 + 15 deep | $2.10 | $0.90 |
| Pro, at fair-use limit | 800 + 150 deep | $18.00 | $8.40 |
| Professional, typical (25 students) | 500 + 100 deep | $11.50 | $5.50 |
| Professional, at fair-use limit | 2,000 + 400 deep | $46.00 | $22.00 |

Fair-use limits are set so that even a user at the limit costs no more than their net payment on today's model
(Pro $18.00 vs $17.92 net; Professional $46 vs $46.69 net). Almost nobody reaches them (§2.3).

### 1.7 Break-even

- **Hosting only:** a Pro subscriber contributes $16.11 − $2.10 = $14.01/month → **4 Pro subscribers** cover the $51.
- **Hosting + free users (assumptions: 60% of monthly users are visitors, 40% make accounts; 85% of payers on
  Pro, 15% on Professional):**

| Conversion of account holders to paid | Haiku 4.5 | Haiku 5.5 |
|---|---|---|
| 2% (conservative) | ~4,600 monthly users (free questions eat nearly all revenue) | **~400** |
| 4% (base) | **~350** | ~200 |
| 7% (optimistic) | ~150 | ~100 |

This is the clearest reason to migrate to Haiku 5.5: on Haiku 4.5 the business only works if conversion is good.

---

## 2. Plans and explicit AI access

### 2.1 Plan table

| | Visitor (no account) | Free account | Pro (families, students) | Professional (independent consultants, counselors) |
|---|---|---|---|---|
| **Price** | $0 | $0 | **$19/month or $149/year** (save 35%) | **$49/month or $490/year** (2 months free) |
| **AI questions per day** | 3 | 10 | 60 | 200 |
| **AI questions per month** | – | 150 | 800 | 2,000 |
| **Deep answers** (stronger model, multi-step) | – | – | 10/day, 150/month | 30/day, 400/month |
| **Students** | – | 1 (yourself) | 1 family (up to 2 students) | up to 25 active students (+$20 per extra 25) |
| School pages, sources, compare | yes, compare 2 | compare 3, save 3 | compare 10, unlimited saves | same as Pro |
| Reach/match/safety lists | – | 2 per group | 5 per group (up to 10) | same, per student |
| List health check | – | 1 list | unlimited | unlimited, per student |
| Family report (share link) | – | 1 active link | 5 active links | unlimited, with consultant's name |
| Deadlines | view | view | tracker for saved schools | across the whole caseload |
| Export | – | – | CSV | CSV for every student |
| Queue priority when busy | last | normal | first | first |
| Data retention | none | 2 years (current policy) | while subscribed | while subscribed |

Why these numbers:

- **Visitor 3/day:** enough to feel the product ("college answers you can check") in one sitting; sign-up is free
  and takes 30 seconds, so a low wall pushes people to make an account, which lets us remember lists and email
  them. Cost 4.5 cents per visitor-day worst case on Haiku 4.5.
- **Free 10/day, 150/month:** keeps today's 10/day (already on the site); the monthly cap stops one free user from
  using 300/month (= $4.50) every month. 150 is ~5x what a typical free user asks [estimate].
- **Pro 60/day, 800/month:** a family's whole research session rarely exceeds 30 questions; 60/day feels
  unlimited. The monthly cap keeps the worst case at our net revenue (§1.6). We call it "Unlimited for normal
  use (fair-use limit 60 a day)" on the pricing page; we do not say "unlimited" without the qualifier.
- **Professional 200/day, 2,000/month:** an IEC with 25 students doing ~20 questions each per month uses ~500;
  2,000 is 4x headroom. More students: buy another 25-student block, which also raises the limits by
  the same amount.
- **$19 Pro:** the research shows generic AI college apps at $9.99-10 (Apply Genius, CollegeCalcAI), Road2College
  at $24.99-59.99/month for cost insight, U.S. News College Compass $59.95/year. We are more trustworthy than the
  $10 apps (every number from official data, with source and year) and narrower than Road2College's community.
  $19 signals quality; the $149 yearly plan matches how families buy: one application season (~12 months) at the
  price of 8 months. Current $9 undervalues the product and leaves no room for the Deep answer model.
- **$49 Professional:** IECs charge ~$6,400 per student and $239/hour (IECA 2022, CollegePlannerPro 2025 survey)
  and already pay $69-229/month for CRM software (CollegePlannerPro). Saving 15 minutes a month pays for the plan.
  The research suggested $29-49; I recommend the top of the range because it replaces hours of CDS and net-price
  hunting, and a 14-day free trial lowers the risk for the buyer. Raising later is harder than starting right.
- **School counselors (public schools):** recommend a free Professional seat for verified public-school counselors
  (Title I first), per the market research; cost per counselor is about $5-12/month in AI [estimate]. Cap the
  program (e.g. first 100 counselors) until revenue supports more. **Owner decision.**

### 2.2 Should paid plans get a stronger model?

Yes, as an explicit, limited extra called **Deep answer**, not as a silent swap:

- Use **Claude Sonnet 5.6** ($2/$10 per MTok [official]) when (a) the user taps "Deep answer" on a hard question
  (multi-school, multi-step, "compare these 8 schools on cost for $80K income"), or (b) the Haiku planner gives up
  (`cannot_answer`) and the user is on a paid plan: retry once on Sonnet before saying "I can't answer".
- Cost ≈ **$0.04 per deep answer** [estimate], about 2.7x a Haiku 4.5 question and ~13x a Haiku 5.5 question.
  At the Pro limit (150/month) that is $6; typical use (15/month) is $0.60.
- Numbers still come from the database, never the model; a stronger model only plans the query better.
- Measure before launch: run the 76 eval questions plus the ~20 hardest real questions on Sonnet 5.6 (~$3
  of API spend, owner approval) and only ship Deep answer if it answers questions Haiku cannot.
- Not worth it: Opus-class models ($4/$20) for every paid question. The data, not reasoning depth, decides
  answer quality here.

### 2.3 What happens at a limit (messages, kind and clear)

Engineers: reset at **midnight U.S. Eastern** (today it is midnight UTC = 7 p.m. Eastern, confusing for families).

| Who | When | Message |
|---|---|---|
| Visitor | 3 questions used | "You've asked 3 questions today. Create a free account to keep going: it's free, takes 30 seconds, and saves your lists." [Sign up free] |
| Visitor | site-wide visitor pool full | "Lots of people are trying CollegeCopilot right now. Sign in (free) to keep asking." |
| Free | 10 today | "You've used today's 10 free questions. They come back at midnight Eastern. Pro gives you up to 60 a day, Deep answers and unlimited list checks." [See Pro] |
| Free | 150 this month | "You've used this month's 150 free questions; they come back on [date]. Everything else (school pages, lists, compare) still works." |
| Free | site-wide free cap reached | "Free questions are taking a short break until midnight Eastern because of high demand. School pages, lists and compare still work." |
| Pro / Professional | daily fair-use limit | "You've reached today's fair-use limit of 60 questions, which protects the service for everyone. It resets at midnight Eastern. If you need more for your work, reply to this email and we'll help." (Professional: suggests adding a student block.) |
| Pro / Professional | Deep answers used | "You've used today's Deep answers. Regular answers still work and are checked the same way." |

Show the remaining count quietly near the ask box ("7 of 10 left today") once a user has 3 or fewer left.

### 2.4 Abuse protections

Already in the code: per-user and per-hashed-IP daily counts (atomic), site-wide free and visitor pools, refund of a
question when the AI fails, Redis rate limits, priority queue, disputes/early-fraud warnings/full refunds cancel Pro.

To build:
1. **Paid fair-use caps** (daily and monthly) and Deep answer caps. Pro is currently uncapped and does not count
   toward any pool: with 3 workers × 4 AI slots and ~15 s per question, one scripted account could ask ~48
   questions a minute ≈ $1,000/day on Haiku 4.5. The Console spend limit would stop it, but would also stop
   every other user.
2. **Burst limit:** at most 6 AI questions per minute per account or IP (people don't type faster).
3. **Verified email** before a free account's first question; block known disposable-email domains.
4. **Professional seat sharing:** more than 2 simultaneous sessions → ask to sign in again.
5. **Question length cap** (e.g. 1,000 characters) and history cap (last 4 turns) so follow-ups can't grow tokens.
6. **Token logging + daily cost alert** (§3.3): an email when AI spend for a day exceeds 2x the 7-day average.
7. Stripe Radar defaults on; one free trial per card (Stripe Checkout setting) for the Professional trial.

---

## 3. Cost protection settings

### 3.1 Anthropic Console

- **Separate workspaces:** "Production" (the key in Render) and "Agents & development" (keys for data and QA
  agents). Give each its own workspace spend limit, so an agent's mistake cannot shut down the live site.
  Workspaces "control costs" per the official docs (platform.claude.com/docs/en/manage-claude/workspaces).
- **Organization monthly spend limit** (Console → Spending → Spend limits) [official: each usage tier has a
  monthly cap: Start $500, Build $1,000, Scale $200,000]:

| Stage | Org limit | Production workspace | Development workspace | Reasoning |
|---|---|---|---|---|
| Launch (≤ 300 monthly users), Haiku 4.5 | **$175** | **$150** | **$25** | worst-case capped free spend $70 (≤ half of $150) + paid usage + margin |
| After Haiku 5.5 migration | $175 | $150 | $25 | same limit now covers ~5x more users |
| ~1,000 monthly users | $400 (Haiku 4.5) / $175 (5.5) | $375 / $150 | $25 | free worst case $186 on 4.5 must stay ≤ half the production limit |
| ~10,000 monthly users | $1,000 (Haiku 5.5 only) | $950 | $50 | expected AI ~$400-700; needs Build tier; on Haiku 4.5 it would need ~$2,200/month, above the Build cap |

- **Alerts:** the docs I read do not describe Console email alerts for spend, so do not rely on them. Instead:
  the owner checks Console → Usage every Monday (2 minutes), and we build our own alert from logged tokens
  at 50% and 80% of the monthly limit, plus the daily spike alert above.
- **Billing:** the $100 promo credit expires **2027-01-16** ($86.65 left on 2026-12-26). Add a card and buy
  a small prepaid amount (e.g. $50) before then, or every AI answer stops that day.
- **Rule of thumb:** the capped worst-case free spend should be ≤ 50% of the production limit, so a busy free day
  can never shut off paying users.

### 3.2 Site-wide daily caps for free usage

Current code: `FREE_QUESTIONS_DAILY_CAP` = 100/day (all free users, plans.py), `ANON_QUESTIONS_DAILY_CAP` = 10/day
(render.yaml), `FREE_DAILY_QUESTIONS` = 10 per user. Expected free demand (4 questions per visitor, 15 per free
account per month): ~28/day at 100 monthly users, ~275/day at 1,000, ~2,750/day at 10,000. So the current 100 cap
would turn people away at ~400 monthly users, and visitors at 10/day are blocked almost immediately.

| Monthly users | Free cap / day | Of which visitors | Worst case free spend per month (Haiku 4.5 / 5.5) |
|---|---|---|---|
| Launch to ~300 | **150** | **40** | $70 / $14 |
| ~1,000 | 400 | 120 | $186 / $37 |
| ~3,000 | 1,000 (only after 5.5) | 300 | – / $93 |
| ~10,000 | 4,000 (only after 5.5) | 1,000 | – / $372 |

Raise the cap when it is hit on 3 days in a week **and** paid conversion holds; both values are env vars, no deploy
needed. Paid users never count toward these caps.

### 3.3 Projected monthly AI cost and revenue (steady state, caps set to meet demand)

Assumptions [estimate]: 60% visitors / 40% account holders; payers 85% Pro, 15% Professional; usage per §1.6;
fixed cost per §1.4. Conversion = share of account holders who pay. Benchmarks [benchmark]: First Page Sage 2025
puts freemium-to-paid at about 2.6-3.7% (86 SaaS companies, 2022-2025); ChartMogul's SaaS Conversion Report calls
3-5% "good" for self-serve freemium (median 8% across products, including trials); RevenueCat's State of Subscription
Apps 2025 reports ~2.1% for freemium consumer apps by day 35 and says Education lags. Those are secondary-sourced
summaries; verify with the primary reports. I use **2% conservative, 4% base, 7% optimistic**.

| Monthly users | Conversion | Pro / Prof. payers | Revenue (net of fees) | AI cost, Haiku 4.5 | AI cost, Haiku 5.5 | Fixed | Profit 4.5 / 5.5 |
|---|---|---|---|---|---|---|---|
| 100 | 2% | 0.7 / 0.1 | $16 | $15 | $3 | $51 | −$50 / −$38 |
| 100 | 4% | 1.4 / 0.2 | $33 | $18 | $5 | $51 | −$36 / −$23 |
| 100 | 7% | 2.4 / 0.4 | $57 | $22 | $6 | $51 | −$16 / −$1 |
| 1,000 | 2% | 6.8 / 1.2 | $163 | $152 | $38 | $51 | −$40 / +$74 |
| 1,000 | 4% | 13.6 / 2.4 | $326 | $178 | $49 | $51 | +$96 / +$225 |
| 1,000 | 7% | 23.8 / 4.2 | $570 | $218 | $69 | $51 | +$301 / +$451 |
| 10,000 | 2% | 68 / 12 | $1,629 | $1,523 | $375 | $255 | −$149 / +$998 |
| 10,000 | 4% | 136 / 24 | $3,257 | $1,786 | $499 | $255 | +$1,216 / +$2,503 |
| 10,000 | 7% | 238 / 42 | $5,700 | $2,180 | $684 | $255 | +$3,265 / +$4,760 |

(Fractions of a payer are averages. The 100-user row is "launch month": we lose ~$40/month, which is the
cost of getting started.)

---

## 4. Launch budget and first-year projection

### 4.1 One-time launch budget

| Item | Cost | Status |
|---|---|---|
| Domain, first year | $12-15 [estimate] | owner |
| Haiku 5.5 eval (76 questions) + Sonnet 5.6 Deep answer eval (~100 questions) | ~$4 API [estimate] | needs approval |
| Lawyer review of privacy policy and terms (COPPA, FERPA, state laws), recommended by security | $1,000-3,000 [estimate; quotes vary widely] | owner |
| Business entity (e.g. single-member LLC), if wanted | $50-500 state fee [estimate, varies by state] | owner |
| Stripe, Stripe Tax setup | $0 (fees per sale only) | – |
| First month at the new hosting level | $51 | approve upgrade |
| **Total without lawyer and entity** | **≈ $70** | |

### 4.2 First-year projection (12 months)

Monthly users grow steadily from the start to the month-12 level shown. Same assumptions as §3.3.

| Scenario | Users month 1 → 12 | Conversion | Revenue year 1 | AI cost (4.5 / 5.5) | Fixed | Profit year 1 (4.5 / 5.5) | Payers in month 12 |
|---|---|---|---|---|---|---|---|
| Conservative | 100 → 1,000 | 2% | $792 | $739 / $183 | $612 | **−$559 / −$3** | 8 |
| Base | 200 → 3,000 | 4% | $4,243 | $2,322 / $649 | $837 | **+$1,084 / +$2,757** | 48 |
| Optimistic | 500 → 10,000 | 7% | $22,996 | $8,799 / $2,762 | $1,653 | **+$12,544 / +$18,581** | 280 |

Not included: lawyer, entity, marketing, and the owner's time. Seasonality is real (applications peak
September-January, decisions March-May); expect most yearly Pro purchases in late summer and fall. The base case
monthly run-rate at month 12 is ~$980 revenue.

What moves the numbers most, in order: (1) Haiku 5.5 migration, (2) paid conversion, (3) the Professional plan
(one Professional payer ≈ 2.8 Pro payers), (4) answer caching of repeated free questions.

---

## 5. Stripe setup plan

### 5.1 Products and prices to create (test mode first, then live)

| Product | Price | Lookup key | Notes |
|---|---|---|---|
| CollegeCopilot Pro | $19.00 / month | `collegecopilot_pro_monthly_v2` | new key; the old `collegecopilot_pro_monthly` ($9) is archived, not deleted |
| CollegeCopilot Pro | $149.00 / year | `collegecopilot_pro_yearly` | |
| CollegeCopilot Professional | $49.00 / month | `collegecopilot_professional_monthly` | 14-day free trial set on the Checkout Session, card required |
| CollegeCopilot Professional | $490.00 / year | `collegecopilot_professional_yearly` | |
| Extra 25 students (Professional add-on) | $20.00 / month | `collegecopilot_professional_seats25` | later; quantity-based |

- Tax behavior: **exclusive** (U.S. norm: tax added at checkout). Product tax code: SaaS, personal use for Pro and
  SaaS, business use for Professional (codes `txcd_10103000` and `txcd_10103001` as I recall them: confirm the exact
  code in the Stripe Dashboard's tax code picker).
- Code today supports one price (`STRIPE_PRICE_ID`, `PRICE_CENTS = 900` in billing.py) and one plan ("pro").
  To build: price ids per plan and interval, a "professional" plan in plans.py, a monthly/yearly toggle on the
  pricing page, and replacing the hard-coded "$9" in terms.html and the pricing meta text.
- Customer Portal: allow cancel at period end, switch monthly↔yearly and Pro↔Professional (prorated), update card,
  see invoices. Do not allow pausing at first.
- Statement descriptor: `COLLEGECOPILOT`. Receipts and failed-payment emails on (Stripe Billing settings).
- Smart Retries on for failed payments (the app already gives 7 days of grace, `PAST_DUE_GRACE`).

### 5.2 Test-mode checklist

1. Checkout for each of the 4 prices with test card 4242 4242 4242 4242; plan becomes Pro/Professional on the
   success page and after the webhook.
2. Card requiring 3-D Secure (4000 0025 0000 3155) completes; declined card (4000 0000 0000 0002) shows a clear error.
3. Professional trial: trial starts with no charge, `trialing` counts as paid, converts on day 14 (use a Stripe test
   clock to jump ahead); cancel during trial → no charge.
4. Renewal with a failing card (test clock + 4000 0000 0000 0341): `past_due`, 7 days of access, then Free.
5. Customer Portal: cancel at period end (access until the end date), switch monthly→yearly (proration invoice),
   Pro→Professional upgrade.
6. Full refund in the Dashboard → subscription canceled at once (already coded); partial refund → stays active.
7. Dispute with test card 4000 0000 0000 0259 → subscription canceled.
8. Webhook replay (Stripe CLI `stripe events resend`) is processed once.
9. Delete account while subscribed → Stripe subscription canceled and customer deleted.
10. Stripe Tax: checkout with addresses in a taxing and a non-taxing state shows the right tax line.
11. Pricing page and /api/subscription show the Stripe price, not a hard-coded one.
12. Switch to live keys only after all of the above pass; set `STRIPE_PRICE_ID` (or the new per-plan ids) to
    live price ids; make one real $19 purchase with the owner's card and refund it.

### 5.3 Taxes (Stripe Tax)

- U.S. states decide separately whether SaaS and digital subscriptions are taxable; roughly 20-25 states tax SaaS
  in some form [estimate; verify with a tax advisor]. You must collect only where you are registered: your home state
  and states where you pass "economic nexus" thresholds (commonly $100,000 in sales or, in some states, 200
  transactions a year [estimate]). At our first-year revenue that is most likely **only the home state**.
- Turn on Stripe Tax with the business address, set tax code per product, enable **automatic tax** in Checkout,
  and register in the home state if it taxes SaaS (owner, with the state's revenue department). Stripe Tax's
  threshold monitoring tells you when another state needs registration [official: included in both plans].
- Tax Basic (0.5% per transaction) is enough; Tax Complete ($90+/month, filings) is not worth it below ~$10K/month.
- Keep invoices: Stripe stores them; download yearly reports for income tax.

### 5.4 Refund policy (suggested, publish on the pricing page and in terms)

- **Monthly plans:** cancel anytime, access stays until the end of the paid month, no partial refunds.
  First-time subscribers: **full refund within 7 days**, no questions asked (one per customer).
- **Yearly plans:** full refund within **14 days**; after that, cancel renewal anytime and keep access for the year.
  Exceptions (e.g. a student's plans changed) at the owner's discretion: be generous; a refund costs us only the fee
  and a few cents of AI.
- **Professional trial:** no charge if canceled within 14 days; reminder email 3 days before the trial ends
  (Stripe setting), which also lowers disputes.
- Refunds go back to the original card; Stripe does not return its fee on refunds.

### 5.5 What the owner must do personally (agents cannot)

1. **Stripe account activation:** legal business type (individual/sole proprietor or LLC), legal name, SSN or EIN,
   date of birth, home/business address, phone, **bank account for payouts**, website URL, product description
   ("online college research tool, subscriptions"), statement descriptor, support email. Turn on two-factor sign-in.
2. **Stripe Tax:** confirm head-office address, choose home-state registration (needs the state tax registration
   number, done on the state's website).
3. **Approve the prices** in §2 (or change them) and the refund policy; publish both after the lawyer's review.
4. **Anthropic:** add a card before 2027-01-16; set the spend limits in §3.1; create the two workspaces.
5. **Approve hosting upgrades:** Render 1 CPU / 2 GB ($25) and Supabase Pro ($25), about **$51/month total**.
6. **Approve evals** for Haiku 5.5 and Sonnet 5.6 (~$4 of API spend).
7. Hire a lawyer for privacy/terms (security's recommendation) and decide on a business entity.

---

## 6. To build (engineering, after decisions; not done here)

1. Store tokens per question in `query_logs` (`input_tokens`, `output_tokens`, cache read/write, model) and show
   AI cost per day on /admin; daily spike and 50%/80% monthly alerts.
2. Plan limits: monthly counters, paid fair-use caps, Deep answer caps, burst limit, reset at midnight Eastern.
3. Professional plan: plan value, multi-student workspace, seat blocks, trial.
4. Stripe: per-plan and per-interval prices; pricing page toggle; remove hard-coded $9.
5. Haiku 5.5 migration behind `CLAUDE_MODEL` (already an env var) after the eval; Deep answer on Sonnet 5.6.
6. Answer cache for repeated free questions (same normalized question + same data year → reuse the answer for 24 h).
7. Fix `evals/run_eval.py` cache-write price for the 1-hour cache ($2.00, not $1.25).

## Sources

- Anthropic pricing: https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-26)
- Anthropic model deprecations: https://platform.claude.com/docs/en/about-claude/model-deprecations
- Anthropic rate and spend limits: https://platform.claude.com/docs/en/api/rate-limits
- Render pricing: https://render.com/pricing · Supabase pricing: https://supabase.com/pricing
- Stripe pricing: https://stripe.com/pricing · Stripe Tax pricing: https://stripe.com/tax/pricing
- Conversion benchmarks: First Page Sage freemium conversion study (2025, via search summaries);
  ChartMogul SaaS Conversion Report https://chartmogul.com/reports/saas-conversion-report/ ;
  RevenueCat State of Subscription Apps 2025 https://www.revenuecat.com/state-of-subscription-apps-2025
- Competitor prices: docs/strategy/MARKET_RESEARCH.md (branch strategy-research), which cites each vendor page
- Our measurements: docs/QA_REPORT.md, docs/LAUNCH.md, evals/run_eval.py
