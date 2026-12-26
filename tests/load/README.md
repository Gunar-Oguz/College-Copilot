# Load test

Simulates **1,000 users, at most 50 at a time**, against the real app running locally, with the AI switched
off so a run costs nothing. Each user loads the home and chat pages, the plan/limits call, a school search,
two school profiles (API and page), a compare, one question to `/ask`, the lists page, and (6 in 10 users,
signed in) their profile, a reach/match/safety list and a saved school: 10-11 requests per user.

## Files

- `load_test.py`: the scenario (plain `asyncio` + `httpx`, already in the dev requirements). Prints p50/p95/p99
  latency, error rate and requests per second, overall and per endpoint, as JSON.
- `qa_server.py`: starts the real app with the Claude calls replaced by a canned answer after `QA_FAKE_AI_MS`
  (default 300 ms) and without campus photo downloads. Never used in production.
- `fake_supabase.py`: a stand-in for Supabase Auth, so signed-in requests work without a Supabase project.
  Tokens look like `qa-18_plus-<user id>` (also `13_17`, `under_13`, `none` for the age-gate checks).

## Run it

Use a copy of the local database so test accounts don't land in your working data:

```bash
createdb -T collegecopilot collegecopilot_qa
python tests/load/fake_supabase.py --port 54321 &
DB_NAME=collegecopilot_qa SUPABASE_URL=http://127.0.0.1:54321 SUPABASE_ANON_KEY=qa-anon \
  CLIENT_IP_HEADER=x-qa-ip FREE_QUESTIONS_DAILY_CAP=100000 ANON_QUESTIONS_DAILY_CAP=100000 \
  WEB_CONCURRENCY=3 DB_POOL_MAX=4 DB_POOL_SIZE=4 ANTHROPIC_API_KEY= \
  PYTHONPATH=backend:tests/load python tests/load/qa_server.py &
python tests/load/load_test.py --users 1000 --concurrency 50
# afterwards: stop both servers, then  dropdb collegecopilot_qa
```

Each simulated user has its own IP address (header `x-qa-ip`, trusted through `CLIENT_IP_HEADER`), so the
per-IP limit (20 requests/minute) applies per user as in production. Raise the two daily caps as shown,
or the site-wide free-question pools (100/day, 10/day signed out) answer most `/ask` calls with the
"come back tomorrow" message.

`QA_FAKE_AI_MS=3000` makes the fake AI as slow as the real one (2-6 s), which shows the real bottleneck: at
most `AI_CONCURRENCY` (4) questions per worker are answered at once. Results from 2026-12-25 are in
docs/QA_REPORT.md.

Never point this at the production site: it would use up the real daily caps and the Supabase connection limit.
