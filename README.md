# CollegeCopilot

[![CI](https://github.com/Gunar-Oguz/College-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Gunar-Oguz/College-Copilot/actions/workflows/ci.yml)

**College answers you can check.** CollegeCopilot answers questions about about 6,300 U.S. colleges in plain English
(cost at a family's income, admissions and test ranges, graduation, earnings by major, deadlines, federal
financial-health warnings) for students, parents, school counselors and independent consultants.

**The numbers never come from the AI.** Claude turns a question into read-only SQL through a small set of tools;
code formats every number from the result rows, and the short written summary is checked against the same rows
before anyone sees it. Every number is shown with its official source and year.

Live site: https://collegecopilot.onrender.com · Owner's day-to-day guide: [docs/OWNER_GUIDE.md](docs/OWNER_GUIDE.md)

## What's in it

| Area | What it does | Code |
|---|---|---|
| Ask | Chat answers as stat tiles, ranked bars, comparison tables and deadline lists, with source lines | `backend/answering.py`, `planner.py`, `presentation.py`, `frontend/chat.html` |
| School pages | Server-rendered profile per college at `/school/{id}/{slug}` (SEO), enhanced by JavaScript | `backend/school_seo.py`, `school_profile.py`, `frontend/school.html` |
| Lists | Reach / match / safety lists from fixed rules (no AI), list health check | `backend/school_list.py`, `list_health.py`, `frontend/lists.html` |
| Compare | Up to 3 schools (Free) or 10 (paid) side by side | `frontend/compare.html` |
| Family reports | Private links that expire after 30 days and can be turned off | `backend/family_report.py`, `frontend/report.html` |
| Professional workspace | Student folders with minimal data, caseload dashboard, deadlines, warnings, reports; 14-day trial | `backend/workspace.py`, `frontend/workspace.html` |
| Accounts | Supabase Auth (email and Google), age gate (13+), encrypted student profile, self-service deletion | `backend/user_data.py`, `accounts.py`, `field_crypto.py` |
| Plans and payments | Visitor / Free / Pro / Professional limits, Stripe Checkout, portal and webhooks | `backend/plans.py`, `billing.py` |
| Cost and reliability | Burst limits, daily spend hard stop, answer cache, cost dashboard, bot check | `backend/ai_costs.py`, `answer_cache.py`, `bot_check.py` |
| Content | Landing, pricing, help (`/help`), consultant page (`/for-consultants`), privacy, terms | `frontend/*.html`, `backend/help_page.py` |
| Admin | Usage, AI costs, feedback, reviews to moderate, account deletions to finish | `backend/admin_page.py`, `admin_auth.py` |

Plan limits (defaults in `backend/plans.py`, each overridable by env var): Visitor 3 AI questions a day; Free 10 a
day and 150 a month; Pro ($14.99/month or a $79 season pass) 60 and 800; Professional ($49/month, $39 for the first 50, 14-day trial) 200 and 2,000.
Days reset at midnight Eastern. Details: [docs/LIMITS.md](docs/LIMITS.md), [docs/PAYMENTS.md](docs/PAYMENTS.md).

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>frontend/*.html + static/"] -->|HTTPS| API["FastAPI<br/>backend/main.py"]
    API --> ANS["answering.py<br/>guardrails · planner · presentation"]
    ANS -->|tool calls| CL["Claude API<br/>(Haiku 5.5)"]
    ANS -->|read-only SQL as planner_ro| PG[("PostgreSQL<br/>college data + app tables")]
    API --> PG
    API --> SB["Supabase Auth"]
    API --> ST["Stripe"]
    API -. optional .-> RD["Redis (rate limits)"]
    API -. optional .-> SE["Sentry (scrubbed errors)"]
```

How one question is answered:

1. **Guardrails** (`guardrails.py`, `personal_details.py`): crisis messages get support resources; vague questions
   get quick replies; names, emails, phones and addresses are removed before any AI call; limits are checked
   (`plans.py`), and a cached answer is served if the same public question was answered today (`answer_cache.py`).
2. **Planner** (`planner.py`): Claude calls tools (`resolve_school`, `resolve_location`, `net_price_column`,
   `find_similar_schools`, `run_query`, `submit_answer`). `run_query` accepts one validated `SELECT`, runs it in a
   read-only transaction as the `planner_ro` role (public college tables only), with a 5-second timeout and 500 rows.
3. **Presentation** (`presentation.py`): rows become display blocks; code formats every number. The summary is
   checked (numbers, attribution, superlatives, plain-English words); a failing summary is rewritten once, then
   replaced by one written in code.

Pages are static HTML served by FastAPI with a shared footer partial, versioned `/static` URLs and a strict
Content-Security-Policy (no inline scripts: page scripts live in `frontend/static/pages/`). Design rules:
[docs/design/DESIGN_SYSTEM.md](docs/design/DESIGN_SYSTEM.md) and [PAGE_SPECS.md](docs/design/PAGE_SPECS.md).
`streamlit_app.py` is the older public demo (DuckDB); it is not the product.

## Local setup

Requirements: Python 3.11+ (CI runs 3.11 and 3.13), PostgreSQL 16+ with `pg_trgm`.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt          # app + tests + ruff
createdb collegecopilot
touch .env                                   # then fill in what you need (below)
```

Minimal `.env` for local work:

```
DATABASE_URL=postgresql:///collegecopilot
ANTHROPIC_API_KEY=...            # only needed to get AI answers; pages, lists and compare work without it
COLLEGE_SCORECARD_API_KEY=...    # only needed to load data (free key: https://api.data.gov/signup/)
```

Run the app:

```bash
cd backend
uvicorn main:app --reload --port 8000      # production runs: python serve.py (several workers)
```

Open http://localhost:8000. Without `SUPABASE_URL`/`SUPABASE_ANON_KEY` there is no sign-in; without Stripe keys paid
plans show "coming soon"; without `ADMIN_TOKEN` `/admin` opens only from this computer.

## Data loading

All data comes from official public sources (federal agencies, colleges' own sites and Common Data Sets, state aid
agencies); each table is registered in `data_sources` with its source, link and data year. Every table and column:
[docs/DATA_SOURCES.md](docs/DATA_SOURCES.md); accuracy reports and audits: [docs/data/](docs/data/).

```bash
pip install -r backend/requirements-data.txt
python scripts/refresh_data.py --list       # the loaders, in order
python scripts/refresh_data.py              # load everything into DATABASE_URL (stops at the first error)
python scripts/refresh_data.py --from load_ipeds   # resume from a step
python scripts/validate_federal.py          # checks that must pass before a production copy
```

`.github/workflows/data-refresh.yml` runs the same refresh monthly in a throwaway database. Copying to production is
a separate, manual step (`scripts/copy_to_production.sh`, see [docs/LAUNCH.md](docs/LAUNCH.md)); code agents never
touch production data.

## Tests and evals

```bash
ruff check .
python -m pytest -q                                            # with the local database
DATABASE_URL=postgresql://nobody@localhost:1/none python -m pytest -q   # also passes without one (DB tests skip)
```

The tests make no AI or network calls (Claude, Stripe and Supabase are faked). CI
([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs ruff and pytest on every push.

Evals call the real model and cost money, so run them on purpose:

```bash
python evals/run_eval.py          # 93 questions with ground-truth SQL; prints the score and the cost
python backend/evals.py           # end-to-end behavior checks
```

Latest results and model choice: [docs/AI_MODEL_EVAL.md](docs/AI_MODEL_EVAL.md) (Haiku 5.5, 93/93).
Load tests (AI mocked): [tests/load/README.md](tests/load/README.md). QA reports: [docs/QA_REPORT.md](docs/QA_REPORT.md).

## Deployment

Render (Docker, `backend/Dockerfile`, Blueprint [render.yaml](render.yaml)) with Supabase PostgreSQL and Supabase
Auth. Step-by-step launch guide: [docs/LAUNCH.md](docs/LAUNCH.md); owner steps for launch week:
[docs/launch/OWNER_LAUNCH_STEPS.md](docs/launch/OWNER_LAUNCH_STEPS.md); payments: [docs/PAYMENTS.md](docs/PAYMENTS.md);
search engines: [docs/launch/SEO.md](docs/launch/SEO.md).

## Environment variables

Every production variable is declared, with a comment, in [render.yaml](render.yaml). Limits and costs:
[docs/LIMITS.md](docs/LIMITS.md); payments: [docs/PAYMENTS.md](docs/PAYMENTS.md); security-related ones:
[docs/SECURITY.md](docs/SECURITY.md). The ones that matter most: `DATABASE_URL`, `ANTHROPIC_API_KEY`,
`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `APP_URL`, `SUPPORT_EMAIL`, `ADMIN_TOKEN`,
`PROFILE_ENCRYPTION_KEY` (keep a copy: without it saved profiles and student folders can't be read), the Stripe keys
and price ids, and the budget dials `FREE_QUESTIONS_DAILY_CAP` and `AI_SPEND_DAILY_LIMIT_USD`.

Never commit secrets: `.env` is ignored by git.

## Security and privacy

Threat model, pre-launch review, encryption, retention and what still needs a person (lawyer review of privacy terms
for minors, COPPA/FERPA questions): [docs/SECURITY.md](docs/SECURITY.md). The user-facing summary is the
[Privacy Policy](frontend/privacy.html) and the [Help page](frontend/help.html). Report a security problem privately
to the support email rather than in a public issue.

## Repository map

```
backend/     FastAPI app, answering pipeline, plans, billing, workspace, data loaders (load_*.py)
frontend/    Pages (*.html), partials/, static/ (common.css design tokens, auth.js, pages/*.js, img/)
scripts/     Data refresh, production copy, Stripe setup, deadline collection, checks
evals/       Question set with ground-truth SQL and the scorer
tests/       pytest suite (fakes for Claude, Stripe, Supabase), load tests
docs/        Limits, payments, security, data sources, design, launch, team handoffs
```
