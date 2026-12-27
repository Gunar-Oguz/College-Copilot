# Security and privacy

Who uses CollegeCopilot: high-school students (many under 18), parents and counselors. It stores grades, test
scores and family finances, and takes Stripe payments. This page is the threat model, the controls in the code,
and what still needs a person.

> **Needs a lawyer before launch.** Nothing here or in the app is a legal opinion, and the user-facing pages make no
> compliance claims on purpose. Before launch, a lawyer should review: **COPPA** (the under-13 block and what
> happens if a child gets through), **FERPA** (counselors entering student records; the privacy policy asks them
> not to), **state student-privacy laws** (e.g. California SOPIPA/CCPA-CPRA and similar laws on minors' data and
> on selling or advertising), the privacy policy and terms wording, and the Stripe/Anthropic/Supabase data terms.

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
| Browser | XSS, clickjacking | CSP (`default-src 'self'`, scripts from self + jsDelivr), `frame-ancestors 'none'`, nosniff, COOP same-origin, HSTS on https; CORS limited to `APP_URL`, methods GET/POST/PUT/DELETE, headers Authorization/Content-Type |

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
- `pip-audit` wasn't available in the review environment; dependencies are pinned recent releases. Run
  `pip-audit -r backend/requirements.txt` in CI or before launch.
- `/me` write routes rely on auth + daily limits, not per-IP rate limits.

## Env vars (security-related)

`PROFILE_ENCRYPTION_KEY` (required at launch), `PROFILE_ENCRYPTION_OLD_KEYS`, `ADMIN_TOKEN`, `SUPABASE_SERVICE_ROLE_KEY`
(server only), `USAGE_SALT`, `FEEDBACK_SECRET`, `STRIPE_WEBHOOK_SECRET`, `CLIENT_IP_HEADER`, `PROFILE_RETENTION_DAYS`,
`INACTIVE_ACCOUNT_DAYS`, `RETENTION_CLEANUP`, `TURNSTILE_SECRET_KEY` (server only), `TURNSTILE_SITE_KEY` (public),
`SUPABASE_CAPTCHA`, `HUMAN_PASS_HOURS`, `SENTRY_DSN`, `AI_SPEND_DAILY_LIMIT_USD`.

## CSP and third parties added on branch reliability-limits

- Cloudflare Turnstile: `https://challenges.cloudflare.com` in `script-src` and `frame-src`, only when both Turnstile
  keys are set. The widget runs on visitors' first question (and sign-up when `SUPABASE_CAPTCHA=on`). Cloudflare sees the
  visitor's IP and browser signals for the check; the privacy policy should name Cloudflare as a processor before it is
  turned on (lawyer review item).
- Sentry: server-side only (no browser script, no CSP change).
