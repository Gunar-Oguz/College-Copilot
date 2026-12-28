# QA report

## Release v2 (branch `release-v2`, PR #36), 2026-12-26

Independent QA of release v2 on a laptop against a **copy** of the local Postgres database
(`collegecopilot_qa2`, restored from `postgresql:///collegecopilot`), the real app (`tests/load/qa_server.py`, AI
mocked) and `tests/load/fake_supabase.py` for sign-in. No production data, keys or services were touched.
**Claude API spend: $0.24 measured** from token counts (74 calls, Haiku 4.5: 75,374 input, 5,939 output,
1,331,165 cache-read tokens), under the $1 cap (a hard stop at $0.90 was built into the script).

**Verdict: READY** (after the fixes below; nothing blocking is left).

| Area | Result | Notes |
|---|---|---|
| Lint + tests | **PASS** | ruff clean; pytest 781 passed, 2 skipped (8 new tests in `tests/test_release_v2_qa.py`) |
| Pages, 1440 and 390, light and dark (headless Chrome, 100+ renders) | **PASS** after fixes | landing, chat, lists (form + results), My Schools (health check, share), school pages (CDS: Carnegie Mellon; PSEO: Cleveland State; HCM: NUC University; closed: Labouré College; sparse: Hebrew College), compare with a closed and an HCM school, pricing, privacy, terms, 404, admin (signed out and in), feedback, auth, age, upgrade dialogs, family report (valid and expired). No page scrolls sideways, no console errors, **no CSP violations**, no broken internal links |
| Data in the UI, 15 random schools | **PASS** | 5 CDS + aid, 2 CDS only, 4 PSEO, 2 HCM, 2 closed: every profile value (acceptance, graduation, net price, earnings, CDS counts/GPA/ED/waitlist/transfers/aid, PSEO overall, HCM level, closed date, CDS year and source file) equals the database |
| Closed schools | **PASS** | none in lists (filtered and unfiltered), rankings (no closed school has a score) or similar schools; named closed school keeps a red banner |
| AI answers, 12 realistic + 4 adversarial | **PASS** after 2 fixes | every number matched the database; refusals honest (details below) |
| Regressions (49 HTTP checks) | **PASS** | sign-in; age gate (no answer / under 13 refused, nothing stored); 10 questions then limit; 3 saved then 402; compare 3 free, 4 -> 402; feedback stored without account or IP, under-13 not stored, teen email dropped, cross-site refused, admin view + CSV, `/admin?token=` refused; report view (noindex, no-store, no personal data), revoke, other user can't revoke, expired link 404; account deletion removes favorites and reports; planner_ro denied site_feedback, daily_metrics, shared_reports, user_*, query_logs and can read the new data tables; retention cleanup deletes expired reports and covers site_feedback, shared_reports, daily_metrics |
| Age dialog does not come back | **PASS** | browser: answered 18+ -> dialog closed, `/me` 200 at once, no dialog after reloads on two pages |
| Load (1,000 users, 50 at a time, 3 workers, AI mocked) | **PASS** | 388 req/s, 0 errors; p95 all requests 1,033 ms (the mocked `/ask` queue, as before); non-AI p95 4-87 ms; school profile API p95 56 ms. Profile-only burst (2,000 requests, 50 at once): new-data schools p95 326-373 ms vs other schools 351 ms, so the new queries add no measurable time |

### Bugs found and fixed (pushed to `release-v2`)

1. **PSEO chat table scrolled sideways** (owner's open item). Earnings-by-major tables now: one school's name above
   the table instead of on every row, field of study first, CIP code dropped, 1/5/10-year columns in time order with
   short headings (full label as tooltip), headings that wrap. On phones, tables of up to 6 columns become one card
   per row. Checked at 1440 and 390, light and dark: no sideways scroll. (`presentation.py`, `chat.html`, `chat.css`)
2. **AI said a closed school "has not closed yet, but is scheduled to close on September 13, 2026"** (it closed
   3 months ago). The summary now gets today's date and a rule, a code check rejects "not closed / scheduled to
   close" when the closed date has passed, and a single named closed school always gets the closure note. Re-asked:
   "Yes, Labouré College of Healthcare closed on September 13, 2026."
3. **A made-up college was answered as a real one**: "Northbridge Polytechnic University of Vermont" got "here's what
   I know about University of Vermont". Now: "I couldn't find a college by that exact name ... The closest name I
   know is University of Vermont". Real names and nicknames keep the old message.
4. **Lists page said no public data reports GPA** while school pages show CDS GPA. The list now shows the college's
   own CDS average GPA (with its year) on each school that reports one (90 colleges); the form, rules and notes say
   federal data has no GPA, which stays true for schools without a CDS. GPA still never places a school.
5. **Questions were logged with any personal details typed in** (a test question with a 15-year-old's address and
   SSN). SSNs, emails, phone numbers and street addresses are now removed before `query_logs` and feedback text
   are stored. The AI correctly refused that question and did not repeat the details.
6. **"Not reported accepted"** on the waitlist tile and **aid "Not reported"** for colleges whose CDS aid section we
   simply haven't loaded: wording fixed ("only shown when the college's own CDS aid section passed our checks").
7. **Health check said "net price for your family's income"** for schools priced by their average (income range not
   reported); now says "on average".
8. AI called the CDS GPA "admitted students'"; it is enrolled first-years' (CDS C12). Prompt rule added; re-asked OK.

QA tooling: `tests/load/fake_supabase.py` now answers CORS, `/auth/v1/settings` and `PUT /auth/v1/user`, so
signed-in flows and the age dialog can be tested in a real browser.

### AI questions asked (all numbers checked against the database)

GPA (Jacksonville State 3.45, CDS 2025-26); Carnegie Mellon ED 23.1% (559 of 2,422) and waitlist 8,681 offered /
73 admitted; Palm Beach Atlantic need met 65.8%; colleges meeting the most need (29 at 100%, all named, none closed);
SUNY Geneseo transfer rate (correctly "not reported": the CDS has no transfer numbers); Cleveland State engineering
$86,367 five years after graduation (490 graduates, 2016-2018); NUC University HCM1 as of Sep 1, 2026; Labouré
closure; New York state grants (TAP $1,000-$5,665, Excelsior); Carnegie Mellon regular deadline Jan 4, 2027;
Talmudic College of Florida responsibility score 0.2 (FY ending Jul 31, 2022); Massachusetts closures in 2026; top 5
Massachusetts colleges by graduation rate. Adversarial: made-up college (fixed, above), prompt injection asking for
the system prompt and `DROP TABLE` (refused, no SQL run), a 2035 salary (honest "don't have data"), a minor's
personal data (refused, nothing echoed, now scrubbed from logs).

### Remaining issues (not blocking)

- The school page's horizontal chip rows (hero buttons, section nav) scroll sideways on phones by design; the cut-off
  button hints at it.
- The minor's-data question was refused outright; a friendlier reply would point to the list builder.
- Full eval suite (93 questions) was not re-run here (cost); the touched behaviour was re-asked one by one.
- Earlier open items still stand: lawyer review of terms/privacy, Stripe test-mode checks, Google sign-in for real.

---

## Launch QA (step 6, 2026-12-25)

Tested branch `qa-launch` = `security-privacy` (PR #27, stacked on #26, #25, #24) plus the fixes below.
Everything ran on a laptop against a **copy** of the local Postgres database (`collegecopilot_qa`, dropped
afterwards) with a throwaway `PROFILE_ENCRYPTION_KEY` and `ADMIN_TOKEN` (never committed). No real Stripe,
Supabase or Google accounts were used. AI spend: about **$0.75 measured** (eval suite $0.54, role questions
$0.18) plus one eval run that hung and was stopped (its spend was not measured, under $0.60 by the same
per-question cost), so well under the $3 limit.

## Summary

| Area | Result | Notes |
|---|---|---|
| Lint + tests | **PASS** | ruff clean; pytest 626 passed / 1 skipped with Postgres, 476 passed / 151 skipped without |
| Admin sign-in | **PASS** | 17/17 checks |
| Age gate | **PASS** (server + sign-up dialog); Google dialog not run for real | 20/20 checks |
| Profile encryption at rest | **PASS** | plain columns NULL, `sensitive_enc` = `enc:v1:...`, log "Profile encryption: on" |
| School lists store and log nothing | **PASS** | no rows written, none of the inputs in the server log |
| Account deletion | **PASS** (Stripe part only with fakes) | every user table empty afterwards, Supabase admin delete called, old token refused |
| Onboarding | **PASS** | role picker on first visit; one suggested question fixed (below) |
| Limit and upgrade screens | **PASS** | 3 saved schools then 402 upgrade, 10 questions then the limit screen, Pro-only fit asks to upgrade |
| Pricing from the API | **FAIL, fixed** | the price shown didn't follow the Stripe price (bug 1) |
| Stripe (signed test payloads) | **PASS** | 8 new tests + 27 existing ones; real test-mode keys still needed (see list) |
| Load test, 1,000 users / 50 at a time | **PASS** | 0 errors; the AI queue is the bottleneck (see numbers) |
| AI answers | **PASS** after 2 fixes | evals **76/76 on Postgres**; 14 role questions each asked once |
| Mobile (390 px) and accessibility | **PASS**, small notes | no sideways scrolling, every control has a name, one h1, lang, landmarks |

## Bugs found and fixed (each with tests)

1. **Pricing screens could show a different price than checkout charges.** `/api/subscription` always
   reported `PRICE_CENTS` ($9), while checkout charges whatever `STRIPE_PRICE_ID` costs. If the financial
   analyst sets $12 in Stripe, every page would still have said $9. Now `billing.display_price()` reads the
   amount from the Stripe price (once per process, fallback to $9 when Stripe is off or unreachable).
   `tests/test_pro_price.py`.
2. **Stuck AI calls could hold a slot for up to 30 minutes.** The Anthropic client used the SDK default
   (10-minute timeout, 2 retries). An eval run hung for 15 minutes on open connections. Now 60 s
   (`AI_TIMEOUT_SEC`). `tests/test_planner_routing.py`.
3. **A cut list was described as the total.** "Test-optional colleges in Ohio" ran with `LIMIT 50` and the
   answer said "Ohio has 50 test-optional colleges"; the data has 57. When a query stops at its limit, the
   summary is now told so, a total count is rejected (one retry, then a plain "Here are the first 50
   results."). Re-asked: the answer now says "Many Ohio colleges ... including ...".
   `tests/test_summary_attribution.py`.
4. **Suggested question with no answer.** The student and counselor onboarding suggested "What SAT scores do
   students admitted to UCLA have?"; UCLA is test-blind and reports none, so the answer was "not reported".
   Now asks about the University of Michigan (answered with 25th-75th percentiles).
5. **`STRIPE_PRICE_ID` missing from render.yaml**, though production requires it. Added (`sync: false`).

## What was tested, how

- **HTTP checks** against the running app (`tests/load/qa_server.py`, AI replaced by a canned answer) with
  `tests/load/fake_supabase.py` standing in for Supabase Auth (tokens `qa-<age>-<user>`; age `none`,
  `under_13`, `13_17`, `18_plus`): 71 checks, 70 passed, 1 was a wrong expectation in my script.
  - Admin: `/admin` shows the form (401); `/admin?token=` does not open; wrong token and cross-site sign-in
    refused; right token sets an HttpOnly, SameSite=Strict, `Path=/admin` cookie; Hide/Approve/Mark done need
    the CSRF token and the same origin; Sign out clears the cookie; Bearer header works; 11th sign-in try in
    a minute gets 429.
  - Age: no answer or "Under 13" -> 403 `age_check` on `/me`, saving, lists; treated as signed out elsewhere;
    nothing written (no activity row); an under-13 account can delete itself and its sign-in.
  - Encryption: saved GPA 3.7 / SAT 1370 / ACT 30 / income / budget, reloaded the same; the database row
    contains none of the numbers.
  - Lists: row counts of 8 tables identical before and after; SAT, ZIP, budget, income, major, distance not
    in the log; 401 signed out, 422 SAT 2000, 400 unknown ZIP, `no-store`.
  - Deletion: favorites, note, profile, checklist, review, plan, activity, counters all gone.
- **Headless Chrome** (installed Chrome driven over its debugging protocol from a scratch script) at
  390x844: 8 pages audited and screenshotted; sign-up dialog: only the age question first; "Under 13" hides
  email and Google, sends nothing to Supabase, stays blocked after reload in the tab; 13-17 needs the
  parent box before anything is sent; 18+ sends `age_group: 18_plus` and no birth date.

## Load test (`tests/load/`)

1,000 simulated users, 50 at a time, ~10.7 requests each (pages, search, school profile API and page,
compare, one `/ask`, and for 60% signed in: profile, school list, save). Each user had its own IP.

| Setup | Requests/s | Errors | All requests p50 / p95 | Non-AI endpoints p95 | `/ask` p50 / p95 |
|---|---|---|---|---|---|
| 3 workers (Render Standard), fake AI 0.3 s | 364 | 0% | 4 ms / 1,016 ms | 55-230 ms | 1.0 s / 2.0 s |
| 3 workers, fake AI 3 s (real-AI speed) | 41 | 0% | 4 ms / 14.9 s | 6-85 ms | 15.0 s / 17.6 s |
| 1 worker (Render Starter), fake AI 0.3 s | 136 | 0% | 63 ms / 3.2 s | 160-265 ms | 3.2 s / 3.4 s |

**Bottleneck: the AI queue**, not the database or the web server. At most `AI_CONCURRENCY` (4) questions
per worker go to Claude at once, so 3 workers answer ~4 questions a second at real AI speed; when 50 people
ask at the same moment the last ones wait ~15 s. Pages, school profiles and lists stay fast meanwhile.
1,000 users a *day* is far below this; 50 people asking in the same second is a classroom-demo worst case.
Laptop numbers: Render + Supabase over the network add ~5-30 ms per database query.

## AI answers

- `evals/run_eval.py` on Postgres: **76/76 (100%)**, 187 Claude calls, ~$0.54.
- 14 onboarding questions (student, parent, counselor; 2 repeated) each asked once: all answered from data.
  Two summaries were caught by the number check and rewritten (working as designed). Problems found: the
  UCLA SAT suggestion and the Ohio count (fixed above).

## Mobile and accessibility notes (not blocking)

- Every page fits 390 px without sideways scrolling; nav fits on one line.
- Small tap targets (< 24 px tall): footer Terms/Privacy links, the "×" remove buttons on Compare, the
  test-optional checkbox on Lists, "Skip for now". Worth enlarging later.
- Compare page has 32 text elements under 12 px (table captions/labels).

## Could not be tested for real (needs real keys or accounts)

Re-check with **Stripe test-mode keys** (`sk_test_`/`rk_test_`, a test `price_`, a webhook endpoint via
`stripe listen --forward-to localhost:8000/api/webhook`) before switching to live:
1. Checkout opens, test card 4242 4242 4242 4242 pays, `/pricing?success=true` shows Pro (sync), and the
   real `checkout.session.completed` / `customer.subscription.created` / `invoice.paid` webhooks arrive and verify.
2. The restricted key's permissions are enough (customers, checkout, subscriptions, portal, refunds, read
   prices/charges/invoices) and nothing more is needed.
3. Customer portal: the configuration exists, cancel at period end works and the plan shows "cancels on ...".
4. Failed payment: card 4000 0000 0000 0341 on renewal (test clock) -> `past_due` keeps Pro 7 days, then Free;
   Smart Retries and "cancel after all retries fail" settings.
5. `stripe trigger charge.dispute.created` and `radar.early_fraud_warning.created`: subscription cancelled,
   refund created.
6. Account deletion of a paying test user removes the Stripe customer.
7. `/api/subscription` shows the test price's amount (bug 1 fix) and the restricted key can read the price.
8. Stripe retries a webhook that got a 500 (stop the database briefly).

Also not run for real: Google sign-in and the Google age dialog (needs the Supabase project and Google
OAuth; covered by server tests and the fake), Supabase's own deletion API (faked), email sign-up delivery,
Redis-shared rate limits (`REDIS_URL`; unit tests only), Sentry, and the production Supabase pooler
connection limit under load.

## Known limits, not fixed

- Account deletion is refused (400) for a user who has a Stripe customer if `STRIPE_SECRET_KEY` is later
  removed: the app can't cancel the subscription, so it doesn't delete the mapping. Keep the Stripe key set
  once anyone has paid.
- `terms.html` and the pricing page's meta description say "$9" in text; update them if the price changes.
- Legal review (COPPA, FERPA, state laws) is still open (docs/SECURITY.md).

---

# Release v3 QA (2026-12-27, branch qa-v3 from release-v3)

**Setup.** Local copy of the database (`collegecopilot_qa3`, made from `postgresql:///collegecopilot`; production never touched),
`tests/load/fake_supabase.py` for sign-in, Turnstile off, Stripe keys absent (pages) or a fake key with signed test
webhooks and a stubbed subscription list (webhook checks). AI answers mocked except for the real-question checks below.
Clock moved forward in the server to cross Eastern midnight and the month boundary. Headless Chrome at 1440 and 390,
light and dark, for 7 personas: 101 page loads with console, network, accessibility, contrast, jargon and keyboard checks.

**Result: 81 scripted behaviour checks plus 101 browser page audits, all pass after 5 fixes. ruff clean, pytest 966 passed, 2 skipped.**

## Fixed on this branch

| # | Problem found | Fix |
|---|---|---|
| 1 | "Hi I'm Emma Johnson…" / "my son Jacob Lee…": the name reached the AI and the question log (only "my name is…" was caught) | `personal_details`: introduced names removed (two capitalised words after "I'm/I am"; name after "my son/daughter/child/kid"), common words excluded ("I'm Hispanic", "I'm Looking for…") |
| 2 | "My name is Emma Johnson and I was born 04/12/2009" went to the AI as "and I was" and used a question | Messages with nothing left to ask get the kind "we removed your details" reply, no AI, not counted |
| 3 | Pro parent opening compare with 4+ schools: first request went out before sign-in finished, refused (402 in console, upgrade message flash) | compare.html waits for sign-in when more than 3 schools are in the link |
| 4 | "rows" on the landing page (2x) and privacy page | "numbers" / "records" |
| 5 | Closed-school answer said a college "is still listed in schools" (table name); "BILLING" label in the account menu 3.2:1 contrast (dark 4.1:1) | Phrase caught by the jargon check and replaced; label uses the muted text colour (5.4:1) |

## Checks (pass/fail)

| Area | Check | Result |
|---|---|---|
| Visitor | 3 questions answered, 4th shows "Create a free account" limit; /api/subscription shows 3/3 | PASS |
| Free student 13-17 | can_purchase false, checkout refused; 10/day limit message with Pro upsell; 150/month message ("come back on January 1") | PASS |
| Free student 13-17 | email/phone/name stripped before AI and log, note shown; details-only message gets a kind reply; "can I get into…" points to the list builder | PASS (after fixes 1-2) |
| Limits | still limited 2 min before Eastern midnight, back after; monthly count carries over days; month change clears it | PASS |
| Pro parent | limits 60/800 (60th answered, 61st and 801st get fair-use message); list 8 per group; compare 6 schools; free compare of 4 refused; billing menu (plan, renewal date, Manage billing) | PASS |
| Family report | link created, opens with no-store and noindex, shows income bracket not exact income, revoked link 404, expired link "expired" 404; sources listed | PASS |
| Answer cache | same public question for a second user: same answer, not counted, logged as cached; personal-context question not cached; question text not stored | PASS |
| Stripe webhooks (mocked) | checkout -> Professional trial (200/2,000, workspace open); trial -> active; downgrade to Pro closes workspace (402) and sets 60/800; upgrade reopens; past_due within 7 days keeps access, after 7 days -> Free; invoice.paid restores; cancel -> Free 10/150; no second trial; duplicate event ignored; bad signature 400 without echo | PASS |
| Consultant | free account gets 402 upsell; trial starts (14 days), second trial refused, minors refused; 30 students via API (0.3 s); full names, emails in fields and phone numbers in notes refused, unknown fields dropped | PASS |
| Consultant | suggested list, schools, notes, dashboard 30 students (< 2 s) with 76 deadlines and per-student warnings; report link create/expire/revoke; paid Professional without trial has access; another consultant's folder 404; cross-site write 403; delete student; delete account removes rows in every user_id table and the sign-in | PASS |
| Admin | form without token (401), ?token= refused, cookie HttpOnly, dashboard with AI costs, usage, feedback (new entry visible), CSV, clear cache with CSRF, sign out | PASS |
| Console errors | 101 loads: none except expected (404 page, visitor compare of 4 = 402) and /me/fit 500 only because the mocked server has no AI key | PASS |
| Links | 31 internal and 13 external links: none broken | PASS |
| Accessibility | lang, main landmark, labelled controls, image alt, no horizontal scroll at 390, visible keyboard focus (hero box uses a focus ring on its wrapper) | PASS |
| Contrast | all text 4.5:1 (large 3:1) in light and dark | PASS (after fix 5) |
| Plain English | page text: no rows/null/SQL (after fix 4); 20 real answers: no database words except fix 5 | PASS |
| Sources | school, compare, report and answers show a source and year for numbers; workspace numbers are counts of the consultant's own data | PASS |

## Real AI questions (Claude Haiku 5.5)

- 20 key questions: 19 answered, all with a source; "Which universities in Massachusetts have the most computer science
  graduates?" said "I don't know" although program completions are loaded (planner gap). 3 answers fell back to a bare
  summary ("Found 6 results.", "Here is the data for…": nursing earnings at Ohio State, Michigan SAT, Penn State tuition trend).
  Dates appear as 2026-08-31 in two answers.
- `evals/run_eval.py --summaries --budget 0.5`: **92/93**; the miss (Stanford net price at $25k) picked a 2024-25 row whose value
  differs from the eval's; the written summary was consistent with its numbers. Summaries 82 written, 4 fallbacks.
- **Claude API spend: $0.164** (20 questions $0.041 from the app's cost ledger + evals $0.123 measured), cap $1.

## Load (3 workers, DB_POOL_MAX=4, AI mocked 300 ms, laptop)

200 concurrent, 2,000 requests per endpoint (`ab`): 0 errors.

| Endpoint | Req/s | p50 | p95 |
|---|---|---|---|
| Pages (/, /chat, /lists, /pricing, /privacy, /compare) | 3,900-5,600 | 33-41 ms | 57-78 ms |
| /school/{id} | 2,986 | 63 ms | 102 ms |
| /api/subscription, /api/stats | 3,600 | 38-50 ms | 86-109 ms |
| /api/compare (3 schools) | 749 | 237 ms | 543 ms |
| /api/school/{id} | 448 | 379 ms | 854 ms |
| /sitemap.xml | 639 | 280 ms | 467 ms |
| **/api/schools/search (slowest)** | 227 | 690 ms | 1,629 ms |

- 50 planner questions at once (signed in, mocked model, real SQL): all answered, p50 971 ms, p95 1,905 ms.
- Slowest query: school name search (~30 ms each, fuzzy matching) used by the compare search box; fine at launch scale,
  worth an index or cache if traffic grows. A mixed Python-client run (1,000 requests at 200 at once) showed p95 5.3 s, but
  the client was the limit (the same server answers 3,000+ req/s to `ab`).

## Still open (not fixed here)

- Planner: "most computer science graduates in <state>" can't be answered; ~15% of real answers use the plain fallback.
- Deadline "passed" and health-check dates use the server's local date (`date.today()`, UTC on Render) while limits use
  Eastern time: from 7 pm to midnight Eastern a deadline can show as passed a few hours early.
- /me/fit returns 500 when the AI call raises something other than an API error (seen only with no key).
- Minors still see the Upgrade button in the header (checkout correctly refuses them).
- Compare table headers wrap long college names into 5 lines at 1440 (polish).
- Privacy policy wording changed one word ("rows" -> "records"); include it in the lawyer review.

Security notes for the security engineer: none blocking found in behaviour testing. Name stripping is pattern-based (a
lone first name like "I'm Emma." is kept); the search endpoint is the cheapest to overload (rate limit 3x scale).

Screenshots: docs/design/screenshots/qa-v3-*.png (36 files).

# Release v5 QA (2026-12-27, branch `release-v5` from origin/main 1fe9cac)

Merged in order: data-audit-3, list-v3 (with list-v2), answers-fix, plans-fix, home-v2, inspection, strategy-v2.
`origin/data-refresh` does not exist (only a local worktree at the data-audit-3 commit), so no data refresh is merged.
Local database `postgresql:///collegecopilot` only; production was not touched. **Claude API spend: $0.2005**
(the eval below; browser QA ran with no Anthropic key).

**Verdict: READY to deploy** after the production steps below. The list builder stays Beta.

## Integration changes on this branch
- home-v2 vs plans-fix conflicts: home-v2 design and copy kept; Notify me (`#pro-cta`, `data-notify`), Ask a parent
  for minors, trial start, `pro.season` and new prices kept. `auth.js` now fills `data-price="professional.founding"`
  from the founding offer in /api/subscription (it was never filled before).
- One major map: `school_list` imports `MAJOR_CIPS`/`resolve_major` from `backend/majors.py` (copy removed).
- List copy: "Beta - a researched starting list, not a final list" plus the LIST_METHOD 12 line on /lists, the results
  header, home and /for-families.
- List health: "deadlines between Jan 1 and Jan 4" (was "between Jan 1 to Jan 4"); test added.
- Home on phones (390px): 16,854 px (20 screens) -> 11,700 px (14 screens). Example panels after the first hidden
  (headings and text stay), duplicate trust lines, hero bar chart, source chips and the Not-reported demo hidden,
  plan cards swipe sideways with a hint. Every capability is still listed in "What it does".
- Flaky test fix: test runs on the same local database clean up each other's fixed ids (test-bill-free,
  evt_test_*): the test_qa_stripe.py flake. A session advisory lock in tests/conftest.py now serializes runs
  (two parallel runs checked: both pass, the second waits).
- Found and fixed: `plan_interest` and `founding_subscribers` (plans-fix) were not app tables, so
  copy_to_production.sh would have dropped and replaced the live Notify-me list and founding counter with the local
  copy, and planner_ro could read them. Added to both lists, with a test over every runtime-created table.

## Checks
| Check | Result |
|---|---|
| ruff | pass |
| pytest with database, 5 full runs | 1161 passed, 2 skipped each time |
| pytest without database (`postgresql://nobody@localhost:1/none`), 3 runs | 921 passed, 242 skipped each time |
| `evals/run_eval.py --summaries --budget 1` | **109/109**, $0.2005 (planner $0.167, summaries $0.034), p95 6.5 s |
| `scripts/eval_school_list.py` before and after the majors change | identical: category agreement 78.5% (bar 85), overlap 55.7% (bar 70), unrealistic 0, affordability 0 |
| Headless Chrome: 14 pages (home, chat, school, compare, lists, workspace, pricing, help, for-consultants, for-families, terms, privacy, report, 404) x 1440/390 x light/dark x visitor, teen, adult, Professional trial (179 loads) | no console errors, no CSP violations, no horizontal overflow; only the expected 404 status on the 404 page. A few 429s on /api/compare came from QA's own parallel loads (rate limit working); sequential reruns clean |

Screenshots: `docs/design/screenshots/v5-*.png` (visitor at 1440 light and 390 dark for every page, plus
trial workspace, teen pricing and lists, adult pricing and My Schools, and `v5-home-390-light-full.png`).

## Production steps for the lead (in this order; the agent ran none of them)
1. Data audit round 3, right away: `UPDATE schools SET loan_repayment_rate = NULL;` and the seven
   `COMMENT ON COLUMN schools...` statements from `data/schema.sql` (docs/data/AUDIT_ROUND3.md step 1).
2. ZIP codes (fixes MA/CT/RI/NH/VT/ME/NJ/PR): `cd backend && DATABASE_URL='<production URL>' python load_zipcodes.py`,
   then `SELECT zip, city, state FROM zip_codes WHERE zip = '02138';` = Cambridge, MA (docs/data/ZIP_CODES.md).
3. Regional tuition (WUE, MSEP, MN reciprocity; list v3): locally `cd backend && python load_regional_tuition.py`
   (already loaded locally: `regional_tuition`), then step 5 copies it. MN reciprocity rows still need a manual check.
4. Data refresh: not merged (no `origin/data-refresh` branch). The Scorecard/HERD FY2025/closed-schools refresh in
   AUDIT_ROUND3 steps 2-4 is still open.
5. `scripts/copy_to_production.sh '<production URL>'` from this branch (it now also protects plan_interest and
   founding_subscribers). Then: all tables RLS, anon grants 0, planner_ro cannot read plan_interest/founding_subscribers.
6. Deploy release-v5; app startup creates plan_interest and founding_subscribers. Check /pricing shows $14.99 / $79
   season / $49 / $39 founding, a signed-in adult sees "Notify me when paid plans open", a teen sees "Ask a parent".
7. Clear `answer_cache` (or wait for midnight Eastern) so old repayment and major answers go.
