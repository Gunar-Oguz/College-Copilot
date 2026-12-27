# Limits, costs and reliability

Owner decisions (2026-12-26, docs/team/HANDOFFS.md): Visitor 3 AI questions a day; Free 10 a day and 150 a month;
Pro ($14.99/month or $79 season pass) 60 a day and 800 a month; Professional ($49/month, $39 founding) 200 a day and 2,000 a month. No Deep answers at launch.
This page explains how the code enforces that, what protects the AI budget, and what the owner sets up.
Code: `backend/plans.py`, `ai_costs.py`, `answer_cache.py`, `bot_check.py`, `monitoring.py`,
`personal_details.py`; tests: `tests/test_limits.py`.

## 1. AI questions per plan

| Plan | Per day | Per month | Env vars (0 = no limit) |
|---|---|---|---|
| Visitor (signed out, counted per hashed IP) | 3 | – | `VISITOR_DAILY_QUESTIONS` |
| Free account | 10 | 150 | `FREE_DAILY_QUESTIONS`, `FREE_MONTHLY_QUESTIONS` |
| Pro | 60 | 800 | `PRO_DAILY_QUESTIONS`, `PRO_MONTHLY_QUESTIONS` |
| Professional | 200 | 2,000 | `PROFESSIONAL_DAILY_QUESTIONS`, `PROFESSIONAL_MONTHLY_QUESTIONS` |

- Days end at **midnight U.S. Eastern** (daylight saving handled); months are calendar months in Eastern time.
- Paid plans count toward their own caps (before this change Pro was uncapped).
- Only AI answers count. Not counted: vague questions (quick-reply buttons), crisis messages, the personal-details
  reply (section 8), cached answers (section 3), and any question whose AI call fails (it is given back).
- Each check-and-count is one atomic SQL statement in PostgreSQL (`usage_tracking` per day, `usage_monthly` per
  month), so parallel requests on any worker can't go over.
- Professional: a subscription whose Stripe price is `STRIPE_PROFESSIONAL_MONTHLY_PRICE_ID` /
  `STRIPE_PROFESSIONAL_YEARLY_PRICE_ID` (or listed in the old `STRIPE_PROFESSIONAL_PRICE_IDS`), or has a lookup key
  starting with `collegecopilot_professional`, is stored as plan `professional` (docs/PAYMENTS.md). It unlocks every Pro feature (`plans.is_pro` is true for both paid plans).

### What people see at a limit

Kind, plain messages with the next step (finance doc 2.3, updated: no Deep answers, midnight Eastern):

| Who | Reason | Message (short) | Next step shown |
|---|---|---|---|
| Visitor | 3 today | "You've asked 3 questions today. Create a free account to keep going..." | Create a free account |
| Visitor | visitor pool full | "Lots of people are trying CollegeCopilot right now. Sign in (free) to keep asking." | Sign in |
| Free | 10 today | "...They come back at midnight Eastern. Pro gives you up to 60 questions a day..." | See Pro |
| Free | 150 this month | "...they come back on January 1. Everything else still works." | See Pro |
| Free | site-wide free pool full | "Free questions are taking a short break until midnight Eastern because of high demand..." | lists, compare |
| Pro / Professional | daily or monthly fair use | "You've reached today's fair-use limit of 60 questions... contact us and we'll help." | support email |
| Anyone | too fast (burst) | "You're asking faster than we can check answers. Please wait a minute..." | – |
| Anyone | daily spend hard stop | "New AI answers are paused for a little while..." | lists, compare |

`/ask` returns `kind: "limit"` with `usage` = `{used, limit, month_used, month_limit, plan, signed_in, resets_at,
reason, upgrade}`. The chat shows "N of 10 free questions left today"; paid plans see it only with 3 or fewer left.

## 2. Budget protection (order of checks in `/ask`)

1. Per-IP request rate limit (`RATE_LIMIT_PER_MINUTE`, default 20 a minute).
2. Personal-details reply, vague and crisis messages: no AI.
3. Bot check for visitors (section 5).
4. Answer cache (section 3): served free.
5. **Burst limit**: `AI_BURST_PER_MINUTE` (default 6) AI questions a minute per account and per IP for visitors;
   `AI_BURST_PER_MINUTE_IP` (default 30) per IP for signed-in people (a whole school may share one address).
   The Pro "fit" note counts toward the same per-account limit.
6. **Global hard stop**: when today's estimated AI spend reaches `AI_SPEND_DAILY_LIMIT_USD` (default $15, 0 = off),
   new AI answers pause for everyone until midnight Eastern. Cached answers and every non-AI page keep working.
7. The plan's daily and monthly limits.
8. **Site-wide free pools** (paid plans never count): `FREE_QUESTIONS_DAILY_CAP` (default 150 a day, Free and
   visitors together) and, of those, `ANON_QUESTIONS_DAILY_CAP` (default 40) for visitors. Values from the
   analyst's table: raise them (env var, no deploy) when they are hit 3 days in a week and conversion holds.

The Anthropic Console spend limit stays the last line of defense (analyst: $175/month org, $150 production).

## 3. Answer cache

- Same normalized question, asked again the same Eastern day, gets the checked answer already given (24 hours at most,
  `ANSWER_CACHE_TTL_SEC`; `ANSWER_CACHE=off` turns it off).
- Never cached: follow-ups, and any question with personal context (first-person or family words such as "my", "I",
  "our", "my daughter", or anything the scrubber removes). `/ask` never uses a profile, so a public question has the
  same answer for everyone.
- Key: SHA-256 of the normalized question + data version (latest data year and newest `data_sources.loaded_at`, so a
  data refresh invalidates everything) + Eastern date + model. The question text is not stored in the cache.
- **Cached answers don't count against limits** (they cost nothing). Choice: a family re-asking a common question
  shouldn't lose a question; abuse is still bounded by the per-IP request limit.
- /admin shows the hit rate and has a "Clear the answer cache" button.

## 4. Cost dashboard (/admin → AI costs)

- Every AI answer's tokens (planner + summary) are stored in `query_logs` (`model`, `input_tokens`,
  `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cost_usd`, `plan`, `cached`), still without a user id.
- `ai_usage_daily` (day, account id or hashed visitor key, plan, answers, cached answers, cost) feeds today's and this
  month's spend, cost per plan, top accounts (ids only), cache hit rate, the projected month, and the hard stop.
- Prices: official per-million-token prices (Haiku 5.5 $0.10 in / $0.50 out / $0.20 1-hour cache write / $0.01
  cache read), read 2026-12-26; unknown models are priced like Sonnet 5.6 so they are never shown as free. These are
  estimates; the Console is the bill.
- Warning when month-to-date spend passes `AI_BUDGET_WARN_PCT` (default 80) percent of `AI_MONTHLY_BUDGET_USD`
  (default 150).

## 5. Bot protection: Cloudflare Turnstile (decision)

Chosen over proof-of-work or a honeypot because Render already sits behind Cloudflare, Turnstile is free, has no image
puzzles, sets no tracking cookies, and needs only one origin (`https://challenges.cloudflare.com`) in the CSP's
`script-src` and `frame-src`, added only when a site key is set. A honeypot does nothing against scripts that call
the API directly; proof-of-work slows phones more than bots.

- Visitors: the first question shows a one-click check; the server verifies the token with Cloudflare
  (`TURNSTILE_SECRET_KEY`) and returns a signed pass bound to the hashed IP (`HUMAN_PASS_HOURS`, default 12). Signed-in
  people are never asked. If Cloudflare is unreachable the check passes (logged) and the visitor limits still apply.
- Sign-up: Supabase Auth has built-in Turnstile support. With `SUPABASE_CAPTCHA=on` the pages send a token with
  sign-up, sign-in and password reset.
- Off (no check, no CSP change) until both keys are set. Stricter visitor limits apply either way (3 a day per IP,
  40 a day site-wide).

Owner steps (about 10 minutes): Cloudflare dashboard → Turnstile → Add widget, name "CollegeCopilot", hostnames
(the onrender.com host and the custom domain), mode "Managed". Copy the site key to `TURNSTILE_SITE_KEY` and the
secret key to `TURNSTILE_SECRET_KEY` in Render. Optional, after a test: Supabase → Authentication → Attack Protection
→ enable CAPTCHA, provider Turnstile, paste the same secret key, then set `SUPABASE_CAPTCHA=on` in Render (turning one on
without the other breaks sign-up, so do both together).

## 6. Reliability

### Redis
Every per-minute limit goes through `counters.get_store()`: Redis when `REDIS_URL` is set (shared by all workers,
survives redeploys), memory otherwise. That covers the request rate limit, the AI burst limit, admin sign-in
attempts, feedback and page-view limits. Daily and monthly question counts, site-wide pools, the spend ledger and the
answer cache live in PostgreSQL on purpose: they must survive a Redis eviction or restart, are already shared by every
worker, and cost one small query each. If Redis fails, limits fall back to per-worker memory and a warning is logged.

### Sentry (optional, `SENTRY_DSN`)
`monitoring.py`: no request bodies, cookies, query strings, user blocks, breadcrumbs, extra data or local variables;
only harmless headers; every message and exception text goes through the personal-data scrubber. No traces.
Owner: sentry.io → free Developer plan → new project "Python / FastAPI" → copy the DSN to `SENTRY_DSN` in Render.
Set `SENTRY_ENVIRONMENT=staging` on any non-production copy.

### /health/deep and a free uptime monitor
`GET /health/deep` checks the database, the planner's read-only role (a real `SET ROLE planner_ro` + SELECT, which is
what every AI question needs) and Redis when set. It returns only `{"status": "healthy"|"unhealthy", "checks":
{"database": "ok"|"failed", "planner_role": ..., "redis": "ok"|"failed"|"off"}}` with 200 or 503: no error text, host
names, versions or counts. Rate limited like other endpoints. Render's own health check stays on `/health`.

Owner steps (UptimeRobot free plan, 5-minute checks; Better Stack's free plan works the same way):
1. Create a free account at uptimerobot.com.
2. Add New Monitor → type HTTP(s) → URL `https://<your-domain>/health/deep` → interval 5 minutes.
3. Alert contact: the owner's email (and the phone app if wanted). Save.
4. Optional: a public status page from the same dashboard.

### Supabase custom SMTP for sign-in emails
Supabase's built-in email sender is meant for testing: it sends only a few emails an hour and may refuse addresses
outside the project team, so confirmation and password-reset emails would fail at launch. Use a real email provider.

Options (check each provider's pricing page; all need a domain you control):
- **Resend**: simple, free tier for low volume, good docs for Supabase.
- **Postmark**: excellent delivery for sign-in emails, small monthly fee.
- **Amazon SES**: cheapest at volume, more setup (sandbox exit request).
- **Brevo** or **SendGrid**: free tiers with daily caps.

Steps (owner, about 20 minutes plus DNS time):
1. Buy or use the custom domain (planned with hosting).
2. Create the provider account; add the domain; add the DNS records it shows (SPF, DKIM, and a DMARC record such as
   `v=DMARC1; p=none`) at the domain registrar; wait until the provider says "verified".
3. Create SMTP credentials (host, port 465 or 587, username, password/API key).
4. Supabase → Authentication → Emails → SMTP Settings → Enable custom SMTP: paste host, port, username, password;
   sender email e.g. `no-reply@<domain>`, sender name "CollegeCopilot". Save, then send yourself a test sign-up.
5. Supabase → Authentication → Rate Limits: raise "emails per hour" to fit expected sign-ups (e.g. 100).
6. Optional: edit the email templates (Authentication → Emails → Templates) to match the site's wording.
No passwords go into this repository or Render; they live only in Supabase.

## 7. Plain-English answers

The summary prompt now forbids database words ("rows", "columns", "null", "CIP code", column names). A guardrail
(`answering.jargon_problems`) rejects a summary that still has them and asks for a rewrite; if the rewrite has the
right numbers but one leftover word, the word is swapped for a plain one ("results", "not reported",
"field-of-study code"). Clarifying questions get the same swap.

## 8. Personal details typed by students

Handled in code before any AI call, using no question:
- Identifiers (email, phone, street address, SSN, birth date, "my name is ...") are removed; the AI and the log see only
  the rest. The answer carries a note: "We removed the personal details you typed... and didn't save them."
- "What are my chances / can I get into / where should I apply" questions get a friendly pointer to the list builder
  (`/lists`, which keeps nothing) with an "Open the list builder" button and factual questions about any school named,
  instead of a flat refusal.

## Env vars added on this branch

`VISITOR_DAILY_QUESTIONS`, `FREE_MONTHLY_QUESTIONS`, `PRO_DAILY_QUESTIONS`, `PRO_MONTHLY_QUESTIONS`,
`PROFESSIONAL_DAILY_QUESTIONS`, `PROFESSIONAL_MONTHLY_QUESTIONS`, `AI_BURST_PER_MINUTE`, `AI_BURST_PER_MINUTE_IP`,
`AI_SPEND_DAILY_LIMIT_USD`, `AI_MONTHLY_BUDGET_USD`, `AI_BUDGET_WARN_PCT`, `ANSWER_CACHE`, `ANSWER_CACHE_TTL_SEC`,
`ANSWER_CACHE_VERSION`, `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`, `SUPABASE_CAPTCHA`, `HUMAN_PASS_HOURS`,
`STRIPE_PROFESSIONAL_PRICE_IDS`, `SENTRY_ENVIRONMENT`. Changed defaults: `FREE_QUESTIONS_DAILY_CAP` 100 → 150,
`ANON_QUESTIONS_DAILY_CAP` 10 → 40.
