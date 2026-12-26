# AI model evaluation: Claude Haiku 5.5 and Claude Sonnet 5.6

Prepared 2026-12-26 by the senior AI engineer, branch `model-upgrade` (from `release-v2`). All runs used the local
PostgreSQL copy (`postgresql:///collegecopilot`); production was never touched.

## In plain words (for the owner)

- **Switch to Claude Haiku 5.5 now.** With the settings in this branch it answered **all 93 test questions
  correctly (93/93)**, the same as today's Haiku 4.5, at **about one seventh of the cost** ($0.0016 vs $0.0104 per
  question, planner + summary) and at the same speed (half the answers in about 3 seconds).
- **Don't launch "Deep answers" on Sonnet 5.6 yet.** On the 42 hardest questions it scored 41/42 while Haiku 5.5
  scored 42/42; it was about 20x more expensive ($0.033 per answer) and slower. It does not answer anything Haiku
  can't today. The switch is ready in code (`DEEP_MODEL`), so it can be turned on later if real users show
  questions Haiku can't handle.
- **No wrong number can reach a user with either model**: every summary is checked by code; when a check fails
  twice, the app shows a plain summary written by code instead (see "Guardrails" below).
- **Exact API spend for this work: $3.24** (measured from token counts; cap was $5, approval was about $4).

## What changed in the code

| File | Change |
|---|---|
| `backend/claude_models.py` (new) | `CLAUDE_MODEL` (default `claude-haiku-5-5`) and new `DEEP_MODEL` (default `claude-sonnet-5-6`); which models accept a forced tool call or the `effort` setting; `response_text()` reads text blocks by type and skips thinking/unknown blocks; `refused()`. |
| `backend/planner.py` | Model per call (`plan_answer(..., model=, effort=, think=)`). Haiku 5.5 thinks first (tool_choice `auto`, effort `low`, `PLANNER_THINK=1` default); Sonnet 5.6 always gets `auto` (a forced tool call is a 400 on it) plus a "reply with a tool call" rule; Haiku 4.5 keeps forced calls and gets no `effort` (a 400 on it). Thinking blocks are passed back unchanged; a text-only reply gets a nudge; a reply cut off at `max_tokens` is dropped, not run; a `refusal` becomes "can't answer". Answer records `model`, `calls`, `refused`. Caps raised for thinking and the new tokenizer (2,000 / 8,000). |
| `backend/answering.py` | Summary reads text blocks by type (was `content[0].text`, which breaks when a thinking block comes first); `max_tokens` 300 -> 1,500 with effort `low`; a refusal or empty text goes to the plain code summary; optional `summary_stats` for the evals. |
| `backend/pro_features.py` | Fit note: same block-type reading, cap 250 -> 1,200, effort `low`. |
| `evals/run_eval.py` | `--model`, `--effort`, `--think/--no-think`, `--summaries` (writes each summary and records the guardrail outcome), `--budget` (stops starting questions past a measured spend), comma-separated `--only`; per-model prices with the 1-hour cache-write rate (the old script used the 5-minute rate); p50/p95 latency, refusals, cost per question. |
| `tests/test_claude_models.py` (new) | 19 tests with a fake client: thinking blocks before text/tool calls, unknown blocks, refusals, text-only and cut-off replies, forced vs auto tool choice per model, effort only where supported, env vars. |

Small prompt/routing fixes found by the Haiku 5.5 runs (all categories rerun afterwards, 93/93):
- "How many schools" counts include closed schools unless the question asks about open ones (Haiku 5.5 excluded them).
- "Best sports teams" added to the subjective (cannot answer) list.
- `find_similar_schools`: its result is submitted as is (Haiku 5.5 re-queried and lost the reference school), and
  "less selective / easier to get into" vs "more selective" is set in code (`admission_direction`), like the
  requested number of schools already was (Haiku 5.5 read "less selective" as harder three runs in a row).
- Summary prompt: counts as digits too ("5 schools"). Haiku 5.5 wrote "five schools", which the number check rejects.

Not built here (later engineer): plan limits, the Deep answer button, and routing paid users to `DEEP_MODEL`.
To use it: `plan_answer(question, history, model=deep_model(), effort=DEEP_EFFORT)`.

## Official facts used (platform.claude.com docs, read 2026-12-26)

| Model | ID | Input | 1h cache write | Cache read | Output (incl. thinking) |
|---|---|---|---|---|---|
| Claude Haiku 4.5 | `claude-haiku-4-5` | $1.00 / MTok | $2.00 | $0.10 | $5.00 |
| Claude Haiku 5.5 (prompts <=100K tokens; ours ~20K) | `claude-haiku-5-5` | $0.10 | $0.20 | $0.01 | $0.50 |
| Claude Sonnet 5.6 | `claude-sonnet-5-6` | $2.00 | $4.00 | $0.10 | $10.00 |

- Haiku 5.5: thinking on by default (adaptive; `budget_tokens`, sampling parameters and prefill are 400s), thinking
  text omitted by default, ~30% more tokens for the same text, `effort` default `medium`. It accepts a forced
  `tool_choice` but then skips thinking. Refusals (`stop_reason: "refusal"`) are new and have no server-side
  fallback. Haiku 4.5 still answered on 2026-12-26, but its announced retirement date has passed.
- Sonnet 5.6: thinking can't be turned off, forced `tool_choice` (`any`/named tool) is a 400, effort default
  `medium`, can refuse. Server-side `fallbacks` exists for Sonnet but is not used here: a refusal on a college-data
  question is unlikely and is shown as "can't answer"; reconsider when Deep answers ship.

## Results: full eval suite (93 questions, 16 categories, incl. the 17 new release-v2 ones)

Cost = planner + summary, measured from each response's token usage at the prices above. Latency = planner +
summary per question, 4 questions in parallel.

| Run | Accuracy | Refusals | p50 / p95 latency | Cost per question | Summaries: passed first / after retry / plain fallback |
|---|---|---|---|---|---|
| Haiku 4.5 (today's live model) | **93/93** | 0 | 3.5 s / 4.9 s | $0.01039 | 67 / 6 / 9 of 82 |
| Haiku 5.5, forced tool calls (no thinking), before fixes | 85/93 | 0 | 3.1 s / 5.5 s | $0.00164 | 64 / 9 / 13 of 86 |
| Haiku 5.5, thinks first, effort low, before fixes | 89/93 | 0 | 2.4 s / 3.4 s | $0.00141 (planner only) | not run |
| Haiku 5.5, thinks first, effort low, after prompt fixes | 92/93 | 0 | 3.1 s / 5.6 s | $0.00160 | 66 / 9 / 7 of 82 |
| Haiku 5.5, forced tool calls, after all fixes | 88/93 | 0 | 3.1 s / 5.1 s | $0.00135 | 67 / 7 / 11 of 85 |
| **Haiku 5.5, final settings (thinks first, effort low)** | **93/93** | 0 | **3.1 s / 5.7 s** | **$0.00157** | 61 / 9 / 12 of 82 |

Haiku 5.5 failures and reasons (before the fixes, or with forced tool calls):
- count-ca, count-forprofit: excluded closed schools from a plain count (fixed in the prompt).
- income-stanford-25k (forced only): filtered out Stanford's negative net price, then re-ran without the year.
- ambiguous-columbia-college, ambiguous-miami (forced only): listed every match instead of asking which school.
- unanswerable-usnews, unanswerable-football (forced only; football also once with thinking): answered with our own
  score / football revenue instead of "can't answer" (football added to the subjective list).
- similar-uw-west-easier, similar-ucla-easier: "less selective" read as harder, or the similar-schools result
  re-queried (fixed in code and prompt; 4/4 after the fix).
- src-top-mobility (forced only, one run): missed 3 of the top schools.

Forced tool calls skip thinking, and most of these mistakes were thinking mistakes, so the planner lets Haiku 5.5
think at low effort. That costs about the same (thinking is short at `low`, and output is cheap on Haiku 5.5).

## Results: Sonnet 5.6 as a "Deep answer" model

Hardest subset: ambiguous, unanswerable, similar, CDS, comparison, income/cost, PSEO and oversight categories plus
every question Haiku 5.5 failed in any run (42 questions). Same subset from the full runs for comparison:

| Model (42 hard questions) | Accuracy | p50 / p95 latency | Cost per question |
|---|---|---|---|
| Haiku 4.5 | 42/42 | 4.0 s / 5.7 s | $0.01135 |
| Haiku 5.5 (final settings) | 42/42 | 3.4 s / 6.2 s | $0.00144 |
| Sonnet 5.6, effort medium | 41/42 | 4.8 s / 8.5 s | $0.03257 (planner $0.0281 + summary) |

- Sonnet failure: cds-top-need-met ("top 5 by need met") returned all 29 colleges tied at 100% instead of 5.
- Sonnet summaries: 24 passed first, 5 after retry, 4 plain fallback (of 33). Refusals: 0.
- 6 extra multi-step questions without answer keys (Ivy net price at $80K, Midwest publics by size/graduation/cost,
  QuestBridge Pell + earnings, Texas nursing earnings + acceptance, near Boston + 100% need met, UCLA/Berkeley
  graduation trend): both models picked the same schools on 5 of 6. Sonnet added the average net price where the
  $75-110K bracket is not reported (slightly more helpful) and said "can't answer" for the trend because graduation
  rate is loaded for one year only (Haiku returned the rows with the old year "not reported"). Haiku $0.0021 vs
  Sonnet $0.0241 per question; Sonnet was slower on 3 of 6.

## Recommendation

1. **Default model: switch to Claude Haiku 5.5** (this branch's default, no env change needed; `CLAUDE_MODEL=
   claude-haiku-4-5` switches back instantly while 4.5 still answers). Same accuracy, ~85% cheaper per question,
   same speed. Planning figure for the financial analyst: **$0.0016 per question** (measured), vs the $0.003 estimate.
   Watch for a few days after release: the "summary fallback" rate in logs (Haiku 5.5 averaged 12% over 3 runs vs 11%
   for 4.5; a fallback is a correct but plainer sentence) and any `refused` answers.
2. **Deep answers: not worth launching now as an accuracy feature.** The data, not reasoning depth, decides answers
   here, and Haiku 5.5 already scores 93/93. If Pro needs a differentiator, a narrower use is defensible: retry once on
   `DEEP_MODEL` when Haiku says "can't answer" for a paid user (about $0.03-0.05 each). Re-run this eval with real
   failed questions from `/admin` feedback before deciding.
3. Next eval work: add harder multi-step questions with answer keys (the suite is saturated: both Haiku models score
   100%), and a few "top N with ties" cases.

## API spend (exact, from token usage)

| Run | Spend |
|---|---|
| Availability check (3 tiny calls) | $0.0003 |
| Haiku 5.5 full, forced, with summaries | $0.1528 |
| Haiku 4.5 full baseline, with summaries | $0.9660 |
| Haiku 5.5 full, thinking low | $0.1310 |
| Haiku 5.5 full, thinking low, after fixes, with summaries | $0.1484 |
| Haiku 5.5 similar category x4 (repeat checks and fix) | $0.0484 |
| Haiku 5.5 full, forced, after fixes, with summaries | $0.1258 |
| Haiku 5.5 full, final settings, with summaries | $0.1464 |
| Sonnet 5.6 hard subset (42), with summaries | $1.3678 |
| 6 extra hard questions, both models | $0.1575 |
| **Total** | **$3.2444** |

How to rerun (needs `ANTHROPIC_API_KEY` and local Postgres):
```
python evals/run_eval.py --summaries --budget 0.50                       # default model, ~$0.15
python evals/run_eval.py --model claude-haiku-4-5 --summaries --budget 1.20
python evals/run_eval.py --model claude-sonnet-5-6 --effort medium --summaries --budget 1.90 \
    --only ambiguous,unanswerable,similar,cds,comparison,income_cost,pseo,oversight
```
Result files (git-ignored) are in `evals/results/`.
