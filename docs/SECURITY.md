# Security and privacy

Who uses CollegeCopilot: high-school students (many under 18), parents and counselors. It stores grades, test
scores and family finances, and takes Stripe payments. This page is the threat model, the controls in the code,
and what still needs a person.

> **Needs a lawyer before launch.** Nothing here or in the app is a legal opinion, and the user-facing pages make no
> compliance claims on purpose. Before launch, a lawyer should review: **COPPA** (the under-13 block and what
> happens if a child gets through), **FERPA** (counselors entering student records; the privacy policy asks them
> not to), **state student-privacy laws** (e.g. California SOPIPA/CCPA-CPRA and similar laws on minors' data and
> on selling or advertising), the privacy policy and terms wording, and the Stripe/Anthropic/Supabase data terms.

## Pre-launch security review (2026-12-27)

The whole app was reviewed from an attacker's side on branch `security-review`, which starts from `release-v3` (plan
limits, answer cache, Turnstile, Sentry, the Professional workspace and Stripe). Tests for every fix are in
`tests/test_security_review.py`. No Claude API calls were made and production was not touched.

### Findings and fixes

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Medium | **A teen could buy a plan or open the student workspace.** The age answer is stored in Supabase user metadata, and users can edit that from the browser (`supabase.auth.updateUser`). A 13-17 account could switch it to "18 or older", then use checkout or start the workspace trial, which holds other children's data. | **Fixed.** The first "13-17" answer the server sees is now saved in `user_activity.minor_seen`, which the browser can't change. `_is_adult` checks it for checkout, the workspace trial and `can_purchase`. Nothing is saved for under-13 or adult answers. |
| 2 | Medium | **A missing `CLIENT_IP_HEADER` let visitors fake their IP address.** When that header was absent, the app used the left end of `X-Forwarded-For`, which the visitor writes. (`request.client.host` is no better: uvicorn copies the same value into it.) Changing that header gave a fake new IP each time, which got around per-IP rate limits, burst limits and the 3-a-day visitor limit. The site-wide pool of 40 visitor questions a day still capped the cost. | **Fixed.** The app now uses the entry `TRUSTED_PROXY_HOPS` from the right (default 1), and logs a warning in production when the configured header is missing. |
| 3 | Medium | **The planner's SQL check didn't name three new tables.** `validate_select` didn't block `usage_monthly`, `ai_usage_daily` (account ids) or `answer_cache`. The `planner_ro` role still blocked them, so this only mattered if that role failed to set up. | **Fixed.** `validate_select` now refuses every name in `database.APP_TABLES`. A new app table is covered as soon as it is added there. |
| 4 | Medium | **The production copy could drop a future app table.** `copy_to_production.sh` skips app tables only from a hand-kept list. A new `user_*` table missing from that list would be copied from the local database, and `pg_restore --clean` would drop and replace the live table. | **Fixed.** The script also skips the patterns `user_*` and `*report*`, the same rule as `is_app_table`. A test checks that every app table created in `backend/` is covered. |
| 5 | Low | **Family report links could reach Sentry.** `/report/<token>` links are secret: anyone holding one sees a family's list and income range. They were kept in Sentry error URLs. | **Fixed.** Tokens are removed from the URL, the transaction name and messages. |
| 6 | Low | **`/api/subscription?sync=true` had no rate limit.** Each call asks Stripe, so a signed-in script could use up the Stripe API rate limit. | **Fixed.** It now uses the `billing` rate limit. |
| 7 | Low | **Known vulnerabilities in pinned packages** (pip-audit): starlette 1.2.0 (form-field DoS, URL path parsing), anyio 4.13.0, certifi 2026.5.20 (compromised CA), requests 2.32.5. | **Fixed.** Upgraded to starlette 1.3.1, anyio 4.14.2, certifi 2026.10.18 and requests 2.33.0. pip-audit on `backend/requirements.txt` is now clean. Still open: pillow 13.0.0, used only by the Streamlit demo (`requirements.txt`), has no fixed version yet. |
| 8 | Low | **Expired or oversized sign-in tokens went to Supabase.** Each one cost a network call. | **Fixed.** They are refused locally, from the token's own `exp` claim and an 8 KB size cap. |
| 9 | Low | **Account deletion left a small counter.** The user's daily feedback counter (`usage_tracking` key `feedback:<id>`, kept 2 days) stayed behind. | **Fixed.** It is now deleted with the account. |
| 10 | Info | **Browser hardening.** The HTML escapers didn't escape `'`. The chat link check allowed `//host` (an open redirect). Deadline `source_url` links had no scheme check. None of these can be exploited today. | **Fixed.** Added `&#39;`, a `^/(?!/)` check and a `^https?://` check. |

### Checked and found sound (no change needed)

- **Authorization and IDOR.** Every `/me` and workspace query filters on the signed-in user's id, with RLS as a second layer. Folders use random public ids, and someone else's folder, note or report gives 404. Report revoke checks the folder. The billing portal only opens the caller's own Stripe customer. Admin routes need the session plus CSRF token, or the Bearer token.
- **Stripe.** Signature check, live/test mode check, and an event-id claim table that is released on failure (replays and duplicates do nothing). The plan always comes from the subscription's Stripe price, read back from Stripe, never from the event or metadata. There is no way to become Professional without a live Stripe subscription or the one in-app trial (adults only).
- **SQL.** All app SQL uses parameters. Planner SQL runs as `planner_ro`, read-only, with a 5-second timeout and a 500-row cap.
- **Prompt injection.** The model only sees public college data. Chat history comes from the browser but only affects that person's own answer, and answers with history are never cached.
- **Answer cache.** Only stand-alone public questions are cached, never ones with personal words or details, and never answers built from a profile.
- **Turnstile.** Checked on the server. The pass is HMAC-signed and bound to the hashed IP. Cloudflare rejects reused tokens.
- **XSS.** Every frontend page that shows model, review, note, student-name, feedback or error text escapes it. `admin_page.py` and `family_report.py` escape everything.
- **CSRF and headers.** Sign-in uses bearer tokens; write routes check Origin; admin has a CSRF token. CSP, `frame-ancestors 'none'`, nosniff, COOP and HSTS are set.
- **Encryption.** AES-256-GCM with an HKDF-derived key. The associated data binds each value to its user, field and folder.
- **Logs and Sentry.** No access logs, scrubbed Sentry events, and no student data in log lines.
- **Retention and deletion.** Every per-user table is covered.
- **Secrets.** All 196 commits on every branch were scanned for Stripe, Supabase, Anthropic, AWS, GitHub and Slack keys, JWTs, private keys and database URLs with passwords. No real secret was found. The only match is `docker-compose.yml`: a password for the throwaway local Docker database, not used anywhere real.

### What remains (accepted or needs a person)

- **Fixed (polish v4):** CSP no longer allows `'unsafe-inline'` scripts: page scripts moved to `frontend/static/pages/`, and supabase-js is loaded only from its pinned version folder with Subresource Integrity (sha384). Inline styles are still allowed (style attributes). Headless Chrome found no CSP violations on any page (visitor, teen and adult).
- **Medium (cloud check):** rate limits trust `CF-Connecting-IP` (`CLIENT_IP_HEADER`). This is safe only if every request reaches Render through Cloudflare, which overwrites that header.
- **Low:** age is self-attested. A teen who answers "18 or older" from the start isn't caught (lawyer review item).
- **Low:** one person can make several free accounts, each with its own 14-day workspace trial. Supabase CAPTCHA and a card-required Stripe trial would close this.
- **Low:** sign-in tokens are checked by calling Supabase, cached 5 minutes per worker. A deleted account's token can work up to 5 minutes on another worker. Random junk tokens still cost one Supabase call each. Checking JWTs locally against the project's JWKS would fix both.
- **Low:** the workspace stores folders as plain JSON if `PROFILE_ENCRYPTION_KEY` is missing. Render generates the key; confirm it is set.
- **Info:** Render's own platform logs record request paths, including `/report/<token>`.

### What the owner (or cloud architect) must do

1. Deploy this branch. The new `minor_seen` column is added automatically at startup.
2. Check that IP addresses can't be faked on the live site. While signed out, ask one question. Then load `/api/subscription` twice: once normally, and once with a made-up header `CF-Connecting-IP: 203.0.113.99`. Both should show `questions_today` = 1. If the made-up header shows 0, Cloudflare isn't overwriting it: set `CLIENT_IP_HEADER` to the header Render sets for the real client, or remove it so the app falls back to `X-Forwarded-For` with `TRUSTED_PROXY_HOPS`.
3. In Render's logs, confirm the line "Profile encryption: on".
4. Add `pip-audit -r backend/requirements.txt` to CI.
5. Consider turning on Supabase CAPTCHA (`SUPABASE_CAPTCHA=on` with Turnstile) to slow mass sign-ups and trial farming.
6. Support: someone who signed up at 17 and has turned 18 can't buy on that account. After checking, support can clear the flag with `UPDATE user_activity SET minor_seen = FALSE WHERE user_id = '<id>'`, or they can make a new account.
7. The lawyer items above are unchanged.

## Threat model (short)

| Asset | Threat | Controls |
|---|---|---|
| Student profile (GPA, SAT/ACT, income, budget) | DB dump, leaked backup or read-only DB access; one user reading another's | AES-256-GCM in the app (`field_crypto.py`, key from `PROFILE_ENCRYPTION_KEY`), bound to user id + column; every query filters on the user id plus row-level security (RLS); planner role can't read `user_*` tables; deleted after 12 months without sign-in |
| Professional workspace (counselors' student folders and notes) | A consultant seeing another's students; a DB dump revealing minors' details; folders kept after the consultant leaves | Minimal fields only (first name or initials, class year, SAT/ACT, state/ZIP, income range, budget, major); full names, emails, phone numbers, SSNs and birthdates refused by the server (`workspace.clean_*`), not just the form; folder details and notes AES-256-GCM sealed, bound to user id + folder id; every query filters on the consultant's id plus RLS, random public folder ids (unguessable, no counting); 404 for anything not yours; Origin check on writes, per-IP rate limits; audit log of deletes (counts only, no names); retention below. No AI is used on workspace data |
| School-list inputs (SAT, ACT, ZIP, income, budget, major) | Kept or logged after the request | Used for one response only: no writes, no logging (errors log the exception type only), rate-limit keys are `group + hashed IP` (tests in `tests/test_security_privacy.py`) |
| Accounts / sessions | Token theft, forged identity | Supabase Auth; server checks every token with Supabase (cached 5 min by hash, never the raw token); bearer tokens, not cookies, so no CSRF on `/me`; personal responses `Cache-Control: no-store` |
| Children under 13 | Sign-up and data collection | Neutral age question first (Under 13 / 13-17 / 18+), no birth date; nothing else shown until 13+; under 13 blocked for the tab session; Google accounts made from the sign-in tab answer before any app data is written, and "Under 13" deletes the new account; server refuses `/me` routes (403 `age_check`) until the answer is recorded, and writes nothing (not even activity) before it |
| Admin dashboard | Token in URLs/history/proxy logs; CSRF; brute force | Sign-in form → HttpOnly, SameSite=Strict, Secure, `Path=/admin` 8-hour HMAC session (`admin_auth.py`); CSRF token + Origin check on every admin POST; `?token=` ignored; 10 sign-in attempts/min per IP; Bearer header for scripts |
| Supabase service-role key | Leak = full project access | Read in exactly one function (`accounts._service_role_key`), used for one call (see below); never sent to browsers; `/config` refuses to publish a service-role/`sb_secret_` key placed in `SUPABASE_ANON_KEY` |
| Database | SQL injection via the AI planner | `validate_select` (single SELECT, blocklist of schemas/functions/app tables), read-only transaction, 5 s timeout, 500-row cap, and the `planner_ro` role that can only read college-data tables. School-list SQL is fully parameterised (the price column comes from a fixed list) |
| Payments | Forged/replayed webhooks, double charges | Stripe signature check, live/test mode check, event-id claim table for idempotency (released if processing fails so Stripe retries), state re-read from Stripe; idempotency keys on customer and checkout creation; errors return "Webhook rejected" without details |
| Availability / cost | Abuse of AI and endpoints; bots; one scripted paid account | Per-IP rate limits and per-account/per-IP AI burst limits (Redis when set); daily and monthly AI limits for every plan including paid; site-wide free pools; a global daily AI spend hard stop (`AI_SPEND_DAILY_LIMIT_USD`); Cloudflare Turnstile for signed-out questions when keys are set (server-side verification, signed pass bound to the hashed IP); paid priority queue (docs/LIMITS.md) |
| Logs / error reports | Leaking personal data | Uvicorn access logs off; questions only in `query_logs` without user id (90 days), with AI tokens and cost; Sentry (`monitoring.py`) drops body, cookies, query string, user, breadcrumbs, extra data and local variables, keeps only harmless headers, and scrubs emails/phones/addresses/SSNs from messages |
| Personal details typed in chat | A student's name, email, phone, address or birth date reaching the AI or logs | Removed in code before the AI call and before logging (`personal_details.py`); chances questions get a list-builder pointer without calling the AI |
| Answer cache | One person's answer shown to another | Only stand-alone questions with no first-person/family words or identifiers; `/ask` never uses profiles; key is a hash (no question text stored) |
| Browser | XSS, clickjacking | CSP (`default-src 'self'`, scripts from self + the pinned supabase-js folder with SRI, no inline scripts), `frame-ancestors 'none'`, nosniff, COOP same-origin, HSTS on https; CORS limited to `APP_URL`, methods GET/POST/PUT/DELETE, headers Authorization/Content-Type |

## Which code needs the Supabase service-role key

Only `backend/accounts.py` → `delete_auth_user()` → `DELETE {SUPABASE_URL}/auth/v1/admin/users/{user_id}`, called
from `DELETE /me/account` for the signed-in user's own id. Everything else uses least privilege:

- Checking sign-in: the public anon key (`GET /auth/v1/user`).
- Database: `DATABASE_URL` (the app's own Postgres role) with per-user RLS; AI SQL runs as `planner_ro`.
- `restrict_public_api()` revokes all table privileges from Supabase's `anon` and `authenticated` roles, so the
  public anon key can't read app tables through Supabase's REST API.

If the key is unset, account deletion still removes all app data and lists the user on `/admin` to delete the
sign-in by hand. Remaining risk: `DATABASE_URL` is the project's owner role (it creates tables and roles at
startup). A follow-up could split a migration role from a runtime role without CREATE/BYPASSRLS.

## Encryption at rest (profiles)

- Fields: `gpa`, `sat`, `act`, `family_income`, `budget` are sealed together into `user_profiles.sensitive_enc`
  (`enc:v1:<key id>:<nonce+ciphertext>`); their plain columns stay NULL. Major, home state and size preference stay
  plain (less sensitive, and not wanted in queries either way).
- Why in the app and not Postgres `pgcrypto`: the key never travels to the database (no key in SQL text, logs or
  `pg_stat_statements`), and a database or backup leak alone doesn't reveal the values. Supabase already encrypts
  disks; this protects against dumps, backups and stray read access.
- **No key (local dev):** plain columns, as before. In production a missing key logs an error at startup. A key
  shorter than 32 characters stops startup.
- **Migration:** at startup (under the startup lock) `migrate_profile_encryption()` encrypts rows still in plain
  columns and re-encrypts rows sealed with an old key. It's idempotent.
- **Rotation:** new value in `PROFILE_ENCRYPTION_KEY`, old one in `PROFILE_ENCRYPTION_OLD_KEYS`; deploy; after the log
  says "re-encrypted", remove the old key.
- **Lost key:** encrypted values can't be read; the app shows those fields as empty (users re-enter them). Keep the
  key in the password manager, separate from database backups.

### Professional workspace

- `user_students.profile_enc` holds a folder's details and `user_student_notes.body_enc` each note, sealed with the
  same key and format as profiles. The associated data is the consultant's user id plus
  `user_students.profile:<folder id>` / `user_student_notes.body:<folder id>`, so a ciphertext copied into another
  account or folder doesn't open (it shows as "Locked folder").
- `workspace.migrate_encryption()` runs at startup next to the profile migration (seals plain rows, re-seals old keys).
- Income is stored as a range key (`48_75k`), never an exact amount; family reports made from a folder carry the
  schools, groups, the bracket's stand-in income, budget and state, never the student's name.

## Retention (matches frontend/privacy.html)

Run daily by `accounts.run_cleanup()` (on when `APP_URL` is set, or `RETENTION_CLEANUP=on`):

| Data | Kept |
|---|---|
| Student profile | deleted after `PROFILE_RETENTION_DAYS` (365) without a sign-in (`user_activity.last_seen`, else the profile's last update) |
| Saved schools, notes, checklists, reviews, profile, counts | deleted after `INACTIVE_ACCOUNT_DAYS` (730) without a sign-in, unless a live Pro subscription |
| Questions, answer feedback (`query_logs`, `feedback`) | 90 days (not linked to accounts) |
| Product feedback (`site_feedback`: page group, optional school id, text, rating, optional reply email) | 90 days; no account id, IP or browser details; email only from signed-in users or visitors who say they are 18+, nothing stored from under-13 visitors |
| Shared family reports (`shared_reports`: token hash, owner id, school ids/groups, encrypted income/budget/state) | until the link expires (30 days), the owner turns it off, or the account is deleted; only the SHA-256 of the link token is stored |
| Usage counts (`daily_metrics`: day, event, page group, count) | 2 years; aggregate counts only, no user, IP or question text |
| Daily AI limits (`usage_tracking`) | 2 days; rate-limit counters about 1 minute |
| Monthly AI limits (`usage_monthly`: account id or hashed visitor key, month, count) | about 70 days; deleted with the account |
| AI cost ledger (`ai_usage_daily`: day, account id or hashed visitor key, plan, answers, cost; no question text) | 90 days; deleted with the account |
| Answer cache (`answer_cache`: hashed key, public answer) | until it expires (24 hours at most); no personal data |
| Review reports | 1 year |
| Workspace student folders, their school lists and notes (`user_students`, `user_student_schools`, `user_student_notes`) | while the consultant has Professional or a live trial; deleted `WORKSPACE_GRACE_DAYS` (90) after access ends (`workspace.delete_lapsed`), on "Delete all student folders", per folder on delete, and on account deletion; archived folders follow the same rules |
| Report links made from a folder (`shared_reports.student_ref`) | as other report links, and deleted with the folder |
| Workspace activity log (`user_workspace_audit`: action, folder id, counts) | 1 year; no names or notes |
| Trial state (`user_workspace`: trial start/end, last access day) | until account deletion (it stops a second trial) |
| Teen flag (`user_activity.minor_seen`: the account once answered "13-17") | until account deletion; stops a later switch to "18 or older" from unlocking purchases and the workspace |
| Everything for an account | removed on "Delete my account" (app rows, `user_activity`, Stripe customer, Supabase sign-in) |
| Backups | manual dumps: delete after 30 days (docs/LAUNCH.md) |

Not automatic: deleting the Supabase sign-in (email) of long-inactive accounts. Decide with legal review whether to
add it (it needs the service-role key).

The limits tables (`usage_monthly`, `ai_usage_daily`, `answer_cache`) are app tables too, listed in
`database.APP_TABLES` and in the copy script's exclusions.

The workspace tables (`user_workspace`, `user_students`, `user_student_schools`, `user_student_notes`,
`user_workspace_audit`) start with `user_`, so they are app tables too (planner role and `validate_select` refuse them),
have forced RLS, and are listed in `scripts/copy_to_production.sh` APP_TABLES so a data copy never replaces them.

All three product-v2 tables (`site_feedback`, `shared_reports`, `daily_metrics`) are app tables: listed in
`database.APP_TABLES`, unreadable by the planner role and `validate_select`, locked from Supabase's public API, and
never copied by `scripts/copy_to_production.sh`. The release-v2 data tables (`cds_admissions`, `cds_aid`,
`pseo_earnings`, `heightened_cash_monitoring`, `financial_responsibility_scores`, `closed_schools`,
`state_aid_programs`, `school_deadlines`) are public institutional data with no personal data.

## Known gaps and follow-ups

- Subresource Integrity for supabase-js from jsDelivr is still a TODO (docs/LAUNCH.md has the command).
- Consultants store minors' planning details for their clients. Terms/privacy need lawyer review for this
  (consultant as the family's service provider, data processing terms). The workspace keeps the data minimal meanwhile.
- No parent-verified consent flow; 13-17 users self-attest that a parent knows. Legal review decides if more is
  needed (and for counselors using it with students).
- Supabase user metadata (age answer) can be edited by the user; it records their answer, it doesn't prove age.
- `pip-audit` ran in the 2026-12-27 review (section above); add it to CI so new advisories are caught.
- `/me` write routes rely on auth + daily limits, not per-IP rate limits.

## Env vars (security-related)

`PROFILE_ENCRYPTION_KEY` (required at launch), `PROFILE_ENCRYPTION_OLD_KEYS`, `ADMIN_TOKEN`, `SUPABASE_SERVICE_ROLE_KEY`
(server only), `USAGE_SALT`, `FEEDBACK_SECRET`, `STRIPE_WEBHOOK_SECRET`, `CLIENT_IP_HEADER`, `PROFILE_RETENTION_DAYS`,
`INACTIVE_ACCOUNT_DAYS`, `RETENTION_CLEANUP`, `TURNSTILE_SECRET_KEY` (server only), `TURNSTILE_SITE_KEY` (public),
`SUPABASE_CAPTCHA`, `HUMAN_PASS_HOURS`, `SENTRY_DSN`, `AI_SPEND_DAILY_LIMIT_USD`, `TRUSTED_PROXY_HOPS` (default 1: proxies that append
to `X-Forwarded-For`, used only when `CLIENT_IP_HEADER` is missing).

## CSP and third parties added on branch reliability-limits

- Cloudflare Turnstile: `https://challenges.cloudflare.com` in `script-src` and `frame-src`, only when both Turnstile
  keys are set. The widget runs on visitors' first question (and sign-up when `SUPABASE_CAPTCHA=on`). Cloudflare sees the
  visitor's IP and browser signals for the check; the privacy policy should name Cloudflare as a processor before it is
  turned on (lawyer review item).
- Sentry: server-side only (no browser script, no CSP change).
