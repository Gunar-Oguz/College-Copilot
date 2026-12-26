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
