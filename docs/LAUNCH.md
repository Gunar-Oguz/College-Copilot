# Launching CollegeCopilot

A step-by-step guide to putting CollegeCopilot online for real users on a budget of about **$15 a month**.
Plan on 1-2 hours. Do the steps in order.

## What it costs

| Piece | Service | Monthly cost |
|---|---|---|
| Website and API | Render **Starter** web service (always on, no cold starts) | $7 |
| Database | Supabase **Free** Postgres (the project you already use for sign-in) | $0 |
| Sign-in | Supabase Auth (Free) | $0 |
| AI answers | Claude Haiku, ~$0.01 per question | ~$8 at most, set by the daily cap below |
| Error alerts | Sentry Free | $0 |
| Uptime alerts | UptimeRobot Free | $0 |
| Payments | Stripe: no monthly fee, a share of each payment | $0 |
| Domain (optional) | Any registrar, e.g. Cloudflare or Porkbun | ~$1 ($10-15/year) |

**Keeping the AI bill under control.** Measured cost is about $0.009 per question (and ~$0.03 for the first
question after an hour with none). `FREE_QUESTIONS_DAILY_CAP` limits *free* AI
questions for all visitors together; its launch default is 100 a day (in `backend/plans.py`), about $30 a month at
most. Set the variable in Render → Environment to change it (0 = no cap). Pro questions are never capped,
since each $9 subscription pays for ~900 questions. When the cap is reached, visitors see a friendly
"come back tomorrow, or go Pro" message. Raise the cap in Render → Environment as revenue comes in.
Signed-out visitors together get at most `ANON_QUESTIONS_DAILY_CAP=10` of those a day, after which they are asked
to sign in free, so one person can't use up everyone's free questions. Each IP address can also make at most
`RATE_LIMIT_PER_MINUTE` (default 20) requests a minute to the question, feedback and school endpoints. A whole
classroom behind one school network shares an IP address: raise it if counselors run group sessions.

The database copy is about 270 MB of Supabase's free 500 MB (schools for every year, programs for the
latest four years, so trend questions about majors work). The app's health check queries the database every few seconds, so the free project is
never paused for inactivity.

---

## 1. Database: Supabase

1. Open your Supabase project → **Connect** (top bar) → **Session pooler**, and copy the connection string.
   It looks like `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-0-<region>.pooler.supabase.com:5432/postgres`.
   Use the **session pooler** (port 5432), not "Direct connection": Render can only reach the pooler.
   Replace `[YOUR-PASSWORD]` with the database password (Project Settings → Database → reset it if you don't know it).
2. Note the project's region (e.g. `us-east-1`). In `render.yaml`, `region: virginia` is right for
   `us-east-1`; pick the closest Render region otherwise (`oregon`, `ohio`, `frankfurt`, `singapore`).
3. Copy the data from your computer (takes about a minute):

   ```bash
   scripts/copy_to_production.sh "postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
   ```

   It prints the row counts and database size at the end. It never copies or touches accounts, saved
   schools, reviews, plans or logs, so you can run it again later to refresh the data.

The app keeps every table out of Supabase's public Data API (the browser has the public anon key, and
without this anyone could read tables through it). It does this at every start and the copy script does it
too. If you like, also turn the Data API off: Project Settings → Data API. Sign-in doesn't use it.

## 2. AI: Anthropic

1. In the Anthropic Console, create a new API key just for production, named e.g. "collegecopilot-prod".
2. Under **Limits**, set a monthly spend limit (e.g. **$10**). The daily cap already keeps you well under
   it; the limit is a second safety net.

## 3. Website: Render

1. Push this branch to GitHub and merge it.
2. Render → **New → Blueprint** → pick the `College-Copilot` repository. It reads `render.yaml` and
   creates the `collegecopilot` web service on the **Starter** plan.
3. Fill in the environment variables it asks for:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | the Supabase session pooler string from step 1 |
   | `ANTHROPIC_API_KEY` | the key from step 2 |
   | `SUPABASE_URL`, `SUPABASE_ANON_KEY` | same as your `.env` |
   | `SUPABASE_SERVICE_ROLE_KEY` | Supabase → Project Settings → API → `service_role` secret (see below) |
   | `APP_URL` | leave empty for now; set it after the first deploy (step 4) |
   | `SUPPORT_EMAIL` | the email address users should write to (shown on Terms and Privacy) |
   | `STRIPE_*` | leave empty to launch free; see step 6 |
   | `SENTRY_DSN` | see step 7, or leave empty |
   | `PROFILE_ENCRYPTION_KEY` | **required**: run `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`, paste the output here **and** save it in your password manager (see below) |

   `ADMIN_TOKEN`, `USAGE_SALT` and `FEEDBACK_SECRET` are generated for you. `CLIENT_IP_HEADER`,
   `ANON_QUESTIONS_DAILY_CAP`, `RETENTION_CLEANUP` and the database pool sizes are already set;
   `FREE_QUESTIONS_DAILY_CAP` uses its launch default (100/day) unless you add it. `REDIS_URL` is optional:
   paste an Upstash Redis (free tier) `rediss://` URL so the per-minute rate limits are shared by every worker
   and survive redeploys; without it each worker counts on its own.

   **About `SUPABASE_SERVICE_ROLE_KEY`:** it lets the server delete a user's sign-in account when they
   use "Delete my account". It can read and change everything in your Supabase project, so it goes
   **only** in Render's environment (and your local `.env`): never in the browser, the frontend files, or
   git. Without it, deleting an account still removes all app data and cancels Pro, and the user id is
   listed on `/admin` under "Account deletions to finish" so you can delete the sign-in by hand
   (Supabase → Authentication → Users).

   **About `PROFILE_ENCRYPTION_KEY`:** students' GPA, SAT/ACT, family income and budget are encrypted in the
   database with this key, and the privacy policy says so, so set it before the first real user. If the key is
   lost, those saved values can't be recovered (users would re-enter them); if it leaks, rotate it (see
   docs/SECURITY.md). Without it the server logs an error at startup and stores those fields unencrypted.
4. After the first deploy, copy the service URL (e.g. `https://collegecopilot.onrender.com`), set
   `APP_URL` to it, and save (Render redeploys).
5. Open `https://<your-app>/health`. It should say `"status": "healthy"` with about 6,000 schools.

## 4. Sign-in: Supabase Auth and Google

1. Supabase → Authentication → **URL Configuration**: set **Site URL** to your `APP_URL`, and add it to
   **Redirect URLs** (keep `http://localhost:8000` for development).
2. Google Cloud Console → **OAuth consent screen**: fill in the app name, support email, and links to
   `<APP_URL>/privacy` and `<APP_URL>/terms`, then **Publish app** (move it from "Testing" to
   "In production"). In Testing, only accounts you list by hand can sign in.
3. Supabase's built-in email sender only allows a few emails an hour. That's fine at launch, because most people
   use "Continue with Google". If email sign-ups grow, add a free SMTP sender (e.g. Resend or Brevo
   free tier) under Authentication → Emails → SMTP Settings.

## 5. Smoke test (10 minutes)

On your phone and your computer:

- [ ] Home page loads quickly; "Try it free" opens the chat.
- [ ] Ask "What's the acceptance rate at UCLA?" and get an answer with a source line.
- [ ] Sign up with Google, save a school, add a note, sign out and back in: it's still there.
- [ ] Open a school page, compare two schools, open `/pricing`, `/terms`, `/privacy`.
- [ ] Open a broken link like `/nope` and see the friendly "couldn't find that page" page.
- [ ] Open `<APP_URL>/admin`, paste `ADMIN_TOKEN` (Render → Environment shows it) into the sign-in form, and see your test questions.
- [ ] Create an account choosing "Under 13": the form stops and no account is made. Close the tab, open the site
      again, and sign up as 13-17: the parent/guardian box is required.
- [ ] Render logs after deploy say `Profile encryption: on` (not "PROFILE_ENCRYPTION_KEY is not set").
- [ ] Paste the URL into a message to yourself: the preview shows the CollegeCopilot image.

## 6. Payments: Stripe (optional at launch)

You can launch free and turn on Pro later. Until Stripe keys are set, the Pro button says "Payments coming soon".

1. Activate your Stripe account (business details, bank account) and switch to **live mode**.
2. Developers → API keys: create a **restricted key** (`rk_live_...`) and copy the publishable key.
   **Restricted key permissions** (everything else stays "None"):

   | Resource | Permission |
   |---|---|
   | Customers | Write |
   | Checkout Sessions | Write |
   | Subscriptions | Write |
   | Customer portal | Write |
   | Refunds | Write (early fraud warnings are refunded automatically) |
   | Prices | Read |
   | Charges | Read |
   | Invoices | Read |

3. Product catalog → **Add product**: "CollegeCopilot Pro", $9.00 USD, recurring monthly. Copy the price id
   (`price_...`). In production the app never creates prices by itself, so `STRIPE_PRICE_ID` is required.
4. Developers → Webhooks → add endpoint `<APP_URL>/api/webhook` with the events listed in the README's
   "Plans and payments" section; copy its signing secret.
5. Settings → Billing → **Customer portal**: save a configuration (allow cancel and payment-method updates).
6. Settings → Billing → **Subscriptions and emails**:
   - Under failed payments ("Manage failed payments"), turn on Smart Retries and set
     **"If all retries for a payment fail" → cancel the subscription**. (The app also stops giving Pro to a
     past-due subscription 7 days after the unpaid month started.)
   - Under customer emails, turn on **emails for successful payments** (receipts) and **failed payments**,
     so parents always get a Stripe receipt and a notice if a card is declined.
7. In Render, set `STRIPE_SECRET_KEY` (the `rk_live_` key), `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET`
   and `STRIPE_PRICE_ID`. `APP_URL` must be set too: without it the app refuses to open checkout. The
   app checks that the price, the key and incoming webhooks are all in the same mode (live or test).
8. Buy Pro once with your own card, check that the plan shows as Pro, then cancel and refund yourself in Stripe
   (a full refund ends Pro right away).

## 7. Alerts: know before your users do

- **Uptime:** create a free UptimeRobot account → New monitor → HTTP(s) → `<APP_URL>/health`, every
  5 minutes, alert to your email. `/health` answers 503 if the database can't be reached.
- **Errors:** create a free Sentry account → new project → Python / FastAPI → copy the **DSN** into
  Render's `SENTRY_DSN`. Sentry emails you when something breaks, with the exact line of code.

## 8. Your own domain (optional, recommended for marketing)

Buy a domain (~$10-15/year). Render → your service → Settings → **Custom Domains** → add it and create the
DNS records it shows (HTTPS is free and automatic). Then update `APP_URL`, the Supabase Site URL and
Redirect URLs, the Stripe webhook URL, and the Google consent screen links.

## 9. Get found

- **Google Search Console:** add your domain, then submit `<APP_URL>/sitemap.xml`. It lists about 3,100
  school pages, each with its own title and description ("UCLA (Los Angeles, CA): graduation rate 93%, …"),
  which is how people searching for a school can find you.
- Share links anywhere: every page has a preview image and description.

---

## Running it

- **Usage and bad answers:** `/admin` (sign in with `ADMIN_TOKEN`) shows questions per day, response times and 👎 answers with their SQL.
- **Backups:** Supabase Free has no automatic backups. Once a week, save your users' data (takes seconds):

  ```bash
  pg_dump "<DATABASE_URL>" --data-only --format=custom --file=backup-$(date +%F).dump \
    -t user_favorites -t user_notes -t user_reviews -t user_plans -t user_profiles -t user_checklist_items \
    -t user_activity
  ```

  These files contain students' data: keep them only on an encrypted disk (FileVault on a Mac is enough), never
  email or upload them, and **delete backups older than 30 days** (the privacy policy promises deleted data is
  gone from backups within 30 days). `user_profiles` values stay encrypted in the dump when
  `PROFILE_ENCRYPTION_KEY` is set; never store the key next to the backups.
  The college data itself can always be rebuilt with `scripts/copy_to_production.sh`. When revenue allows,
  Supabase Pro ($25/month) adds daily backups.
- **Data refresh:** `python scripts/refresh_data.py` reloads everything locally in the right order and stops
  at the first error; then run `scripts/copy_to_production.sh` again. GitHub Actions also rebuilds the data
  monthly in a throwaway database (`.github/workflows/data-refresh.yml`; add the free
  `COLLEGE_SCORECARD_API_KEY` repository secret to turn it on). To publish from there, add the
  `PRODUCTION_DATABASE_URL` secret and run the workflow by hand with "Copy to production" ticked. See
  "Data refresh" in `docs/DATA_SOURCES.md`. Update `data/school_deadlines.csv` each admissions cycle.
- **Security checks after deploy:**
  - The pages send a Content-Security-Policy that allows scripts only from this site and jsDelivr (supabase-js) and
    network calls only to this site and `SUPABASE_URL`. If you change `SUPABASE_URL`, redeploy so the policy follows.
  - TODO: add Subresource Integrity to the supabase-js `<script>` tags (`chat`, `compare`, `landing`, `pricing`,
    `school` pages). It couldn't be computed offline. On a machine with internet access run
    `curl -s https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/dist/umd/supabase.min.js | openssl dgst -sha384 -binary | openssl base64 -A`
    and add `integrity="sha384-<output>"` next to `crossorigin="anonymous"` (or copy the file to `frontend/static/`
    and drop jsDelivr from the policy in `backend/main.py`).
  - Logs: the server logs never contain questions or IP addresses (access logs are off). Questions are kept only in
    the `query_logs` table for `/admin`.
  - Planner SQL runs as the `planner_ro` database role, created at startup, which can read only the college-data
    tables. If the logs say "Could not set up the planner_ro role", the database user lacks CREATEROLE.
- **Growing:** raise `FREE_QUESTIONS_DAILY_CAP` as Pro revenue comes in. For ~1,000 users switch the web service to
  **Standard** (2 GB): the server starts 3 worker processes by itself (`backend/serve.py`; `WEB_CONCURRENCY`
  overrides), each with up to `DB_POOL_MAX` (4) database connections, so 12 in total, under the 15 that
  Supabase's session pooler allows. If the database passes ~400 MB,
  lower `PROGRAM_YEARS` to 2 when copying, or move to Supabase Pro.
