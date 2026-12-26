"""
Score the question -> planner -> rows pipeline against known-correct answers.

Each case in questions.json has a truth_sql that computes the correct answer
and a check type:
  value         first generated row contains the truth value (numbers within 1%)
  top_n         generated ids are the correct top n (ties at the cutoff allowed)
  ids_set       generated ids are exactly the truth ids
  cannot_answer generator returns CANNOT_ANSWER
  clarify       generator asks which school was meant
  similar       n schools similar to `target`, all meeting the case's constraints

Usage (from the repo root, needs ANTHROPIC_API_KEY and Postgres):
    python evals/run_eval.py                 # run all cases
    python evals/run_eval.py --only lookup   # one category or case id
    python evals/run_eval.py --truth-only    # just check the truth SQL runs
    python evals/run_eval.py --model claude-sonnet-5-6 --effort medium --summaries --budget 1.50
        # another model; also write the summary and check it with the number guardrails;
        # stop starting new questions once the measured spend passes $1.50

The ground truth always comes from PostgreSQL. To run the planner on the DuckDB demo database:
    python evals/run_eval.py --backend duckdb --duckdb-path /path/to/collegecopilot.duckdb
    python evals/run_eval.py --compare-truth --duckdb-path ...   # truth SQL gives the same rows on both
"""

import argparse
import json
import os
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / "backend" / ".env")

from claude_models import default_model  # noqa: E402
from database import MAX_ROWS, execute_sql  # noqa: E402
from planner import USAGE_FIELDS, plan_answer  # noqa: E402

# USD per million tokens (platform.claude.com/docs/en/about-claude/pricing, read 2026-12-26): input, output
# (thinking is billed as output), cache write, cache read. Cache writes use the 1-hour rate (2x input), the
# TTL the planner uses (PROMPT_CACHE_TTL=1h). Haiku 5.5 rates are for prompts up to 100K tokens (ours ~20K).
PRICES = {
    "claude-haiku-4-5": {"input_tokens": 1.00, "output_tokens": 5.00,
                         "cache_creation_input_tokens": 2.00, "cache_read_input_tokens": 0.10},
    "claude-haiku-5-5": {"input_tokens": 0.10, "output_tokens": 0.50,
                         "cache_creation_input_tokens": 0.20, "cache_read_input_tokens": 0.01},
    "claude-sonnet-5-6": {"input_tokens": 2.00, "output_tokens": 10.00,
                          "cache_creation_input_tokens": 4.00, "cache_read_input_tokens": 0.10},
}


def usage_cost(model: str, usage: dict) -> float:
    prices = PRICES.get(model)
    if prices is None:
        raise SystemExit(f"No prices for {model}: add them to PRICES in evals/run_eval.py")
    return sum((usage or {}).get(name, 0) * prices[name] / 1e6 for name in USAGE_FIELDS)


class Spend:
    """Measured spend so far, shared by the worker threads, for the --budget stop."""

    def __init__(self, model: str, budget: float | None):
        self.model, self.budget, self.total, self.lock = model, budget, 0.0, threading.Lock()

    def add(self, *usages: dict) -> float:
        cost = sum(usage_cost(self.model, u) for u in usages)
        with self.lock:
            self.total += cost
        return cost

    def exhausted(self) -> bool:
        return self.budget is not None and self.total >= self.budget

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
ID_KEYS = ("id", "school_id")


def _numeric(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    return None


def _matches(truth, candidate) -> bool:
    t, c = _numeric(truth), _numeric(candidate)
    if t is not None and c is not None:
        targets = [t, t * 100] if 0 < abs(t) <= 1 else [t]
        return any(abs(c - x) <= max(abs(x) * 0.01, 0.0005) for x in targets)
    if isinstance(truth, str) and isinstance(candidate, str):
        return truth.strip().lower() == candidate.strip().lower()
    return False


def _row_ids(rows: list[dict]) -> list | None:
    if not rows:
        return []
    for key in ID_KEYS:
        if rows and key in rows[0]:
            return [row[key] for row in rows]
    return None


def check_value(case, truth_rows, rows):
    truth = truth_rows[0]["value"]
    if not rows:
        return False, "no rows returned"
    # Listing exactly the matching schools also answers "how many" questions.
    if case["category"] == "count" and len(rows) == truth and len(rows) < MAX_ROWS:
        return True, ""
    candidates = {k: v for k, v in rows[0].items() if k not in ID_KEYS and k != "year"}
    if any(_matches(truth, v) for v in candidates.values()):
        return True, ""
    return False, f"expected {truth}, first row was {candidates}"


def check_top_n(case, truth_rows, rows):
    n = case["n"]
    cutoff = truth_rows[n - 1]["rank_value"]
    required = {r["id"] for r in truth_rows[:n] if r["rank_value"] != cutoff}
    eligible = required | {r["id"] for r in truth_rows if r["rank_value"] == cutoff}
    ids = _row_ids(rows)
    if ids is None:
        return False, "result has no id column"
    got = set(ids)
    if len(got) != n:
        return False, f"expected {n} schools, got {len(got)}"
    if not required <= got:
        return False, f"missing {sorted(required - got)}"
    if not got <= eligible:
        return False, f"unexpected {sorted(got - eligible)}"
    return True, ""


def check_ids_set(case, truth_rows, rows):
    ids = _row_ids(rows)
    if ids is None:
        return False, "result has no id column"
    expected = {r["id"] for r in truth_rows}
    got = set(ids)
    if got == expected:
        return True, ""
    return False, f"missing {sorted(expected - got)}, unexpected {sorted(got - expected)}"


def check_similar(case, truth_rows, rows):
    reference = [r for r in rows if r.get("role") == "reference"]
    similar = [r for r in rows if r.get("role") == "similar"]
    if len(reference) != 1 or reference[0]["id"] != case["target"]:
        return False, "reference school missing or wrong (similarity tool not used?)"
    target = reference[0]
    if len(similar) != case["n"]:
        return False, f"expected {case['n']} similar schools, got {len(similar)}"
    if any(r["id"] == case["target"] for r in similar):
        return False, "reference school listed as similar"
    if case.get("admission") == "easier" and not all(
        r["admission_rate"] is not None and r["admission_rate"] > target["admission_rate"] for r in similar
    ):
        return False, "a school is not easier to get into"
    if case.get("cheaper") and not all(
        r["cost_avg_net_price"] is not None and r["cost_avg_net_price"] < target["cost_avg_net_price"]
        for r in similar
    ):
        return False, "a school is not cheaper"
    if case.get("states") and not all(r["state"] in case["states"] for r in similar):
        return False, "a school is outside the requested states"
    return True, ""


CHECKS = {
    "value": check_value,
    "top_n": check_top_n,
    "ids_set": check_ids_set,
    "similar": check_similar,
}


def load_truth(case) -> list[dict]:
    if case["check"] in ("cannot_answer", "clarify", "similar"):
        return []
    rows = execute_sql(case["truth_sql"])
    if not rows:
        raise ValueError("truth_sql returned no rows")
    if case["check"] == "value" and rows[0]["value"] is None:
        raise ValueError("truth value is NULL")
    if case["check"] == "top_n" and len(rows) < case["n"]:
        raise ValueError(f"truth has fewer than {case['n']} rows")
    return rows


def summary_check(case, answer) -> dict:
    """Write the summary for a result the way the app does, and record how the number guardrails judged it."""
    import answering  # imported here: only --summaries needs it

    stats: dict = {}
    response, _, _ = answering.answer_question(case["question"], summary_stats=stats, plan=answer)
    return {"kind": response.kind, "outcome": stats.get("outcome", "not_needed"), "calls": stats.get("calls", 0),
            "usage": stats.get("usage", {}), "refused": stats.get("refused", False), "text": response.response}


def run_case(case, truth=None, model=None, effort=None, summaries=False, spend=None, think=None) -> dict:
    result = {"id": case["id"], "category": case["category"], "question": case["question"]}
    if spend is not None and spend.exhausted():
        result.update(passed=False, skipped=True, reason="skipped: budget reached", seconds=0)
        return result
    start = time.perf_counter()
    try:
        if isinstance(truth, Exception):
            raise truth
        truth_rows = truth if truth is not None else load_truth(case)
        answer = plan_answer(case["question"], model=model, effort=effort, think=think)
        result["seconds_planner"] = round(time.perf_counter() - start, 2)
        result["trace"] = answer.trace
        result["usage"] = answer.usage
        result.update(model=answer.model, calls=answer.calls, refused=answer.refused)
        if spend is not None:
            spend.add(answer.usage)
        if case["check"] == "cannot_answer":
            passed = answer.kind == "cannot_answer"
            reason = "" if passed else "answered instead of saying it can't"
        elif case["check"] == "clarify":
            passed = answer.kind == "clarify"
            reason = "" if passed else "guessed instead of asking which school"
        elif answer.kind == "clarify":
            passed, reason = False, f"asked unnecessarily: {answer.clarification}"
        elif answer.kind == "cannot_answer":
            passed, reason = False, "said it can't answer"
        else:
            result["row_count"] = len(answer.rows)
            passed, reason = CHECKS[case["check"]](case, truth_rows, answer.rows)
        if summaries and answer.kind == "result":
            result["summary"] = summary_check(case, answer)
            if spend is not None:
                spend.add(result["summary"]["usage"])
    except Exception as exc:  # report every failure as a result, keep going
        passed, reason = False, f"{type(exc).__name__}: {exc}".strip()
    result.update(passed=passed, reason=reason, seconds=round(time.perf_counter() - start, 2))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="category or case id to run (several: comma-separated)")
    parser.add_argument("--truth-only", action="store_true", help="only validate truth_sql")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--backend", choices=["postgres", "duckdb"], default="postgres",
                        help="database the planner uses (the truth always comes from PostgreSQL)")
    parser.add_argument("--duckdb-path", help="DuckDB file for --backend duckdb (default: $DUCKDB_PATH)")
    parser.add_argument("--compare-truth", action="store_true",
                        help="check every truth_sql returns the same rows on PostgreSQL and DuckDB")
    parser.add_argument("--label", default="", help="added to the results file name")
    parser.add_argument("--model", help="planner and summary model (default: $CLAUDE_MODEL or claude_models default)")
    parser.add_argument("--effort", help="planner effort (low, medium, high) for models that have it")
    parser.add_argument("--think", action=argparse.BooleanOptionalAction, default=None,
                        help="--no-think forces tool calls (no thinking); default: the planner's PLANNER_THINK")
    parser.add_argument("--summaries", action="store_true",
                        help="also write each result's summary and record the number-guardrail outcome")
    parser.add_argument("--budget", type=float, help="stop starting questions once measured spend reaches this (USD)")
    args = parser.parse_args()
    if args.model:
        os.environ["CLAUDE_MODEL"] = args.model  # the summary reads it too
    model = default_model()
    duckdb_path = args.duckdb_path or os.getenv("DUCKDB_PATH")
    os.environ.pop("DUCKDB_PATH", None)
    os.environ["DB_BACKEND"] = "postgres"

    cases = json.loads((EVAL_DIR / "questions.json").read_text())
    if args.only:
        wanted = set(args.only.split(","))  # comma-separated categories and case ids
        cases = [c for c in cases if wanted & {c["id"], c["category"]}]

    if args.truth_only:
        bad = 0
        for case in cases:
            try:
                load_truth(case)
            except Exception as exc:
                bad += 1
                print(f"BAD  {case['id']}: {exc}")
        print(f"{len(cases) - bad}/{len(cases)} truth queries OK")
        sys.exit(1 if bad else 0)

    if args.compare_truth:
        sys.exit(compare_truth(cases, duckdb_path))

    truths = []
    for case in cases:  # ground truth from PostgreSQL, before switching the planner's backend
        try:
            truths.append(load_truth(case))
        except Exception as exc:
            truths.append(exc)
    if args.backend == "duckdb":
        if not duckdb_path:
            parser.error("--backend duckdb needs --duckdb-path or DUCKDB_PATH")
        os.environ.update(DB_BACKEND="duckdb", DUCKDB_PATH=duckdb_path)

    spend = Spend(model, args.budget)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda c, t: run_case(c, t, model, args.effort, args.summaries, spend, args.think),
                                cases, truths))

    for r in results:
        mark = "SKIP" if r.get("skipped") else "PASS" if r["passed"] else "FAIL"
        print(f"{mark}  {r['id']:<28} {r['reason']}")

    print("\nBy category:")
    categories = sorted({r["category"] for r in results})
    for category in categories:
        group = [r for r in results if r["category"] == category]
        print(f"  {category:<14} {sum(r['passed'] for r in group)}/{len(group)}")
    total = sum(r["passed"] for r in results)
    ran = [r for r in results if not r.get("skipped")]
    print(f"\nTOTAL {total}/{len(results)} ({100 * total / len(results):.0f}%) on {args.backend} with {model}"
          + (f" (effort {args.effort})" if args.effort else "")
          + {True: " thinking", False: " no thinking", None: ""}[args.think]
          + (f", {len(results) - len(ran)} skipped" if len(ran) < len(results) else ""))
    usage = {name: sum(r.get("usage", {}).get(name, 0) for r in results) for name in USAGE_FIELDS}
    cost = usage_cost(model, usage)
    calls = sum(r.get("calls", 0) for r in results)
    print(f"Planner: {calls} calls, tokens {usage}, ${cost:.4f} (${cost / max(len(ran), 1):.5f}/question)")
    refusals = [r["id"] for r in results if r.get("refused")]
    print(f"Refusals (safety classifier): {len(refusals)} {refusals}")
    times = sorted(r["seconds"] for r in ran)
    if times:
        p95 = times[min(len(times) - 1, round(0.95 * (len(times) - 1)))]
        print(f"Latency per question (planner{' + summary' if args.summaries else ''}): "
              f"p50 {statistics.median(times):.1f}s, p95 {p95:.1f}s")
    if args.summaries:
        checked = [r["summary"] for r in results if "summary" in r]
        s_usage = {name: sum(s["usage"].get(name, 0) for s in checked) for name in USAGE_FIELDS}
        s_cost = usage_cost(model, s_usage)
        outcomes = {k: sum(s["outcome"] == k for s in checked)
                    for k in ("passed_first", "passed_retry", "fallback", "not_needed")}
        print(f"Summaries: {len(checked)} written, guardrails {outcomes}, "
              f"{sum(s['calls'] for s in checked)} calls, ${s_cost:.4f}")
        cost += s_cost
    print(f"Measured spend this run: ${cost:.4f} (${cost / max(len(ran), 1):.5f} per question)")

    RESULTS_DIR.mkdir(exist_ok=True)
    label = f"-{args.backend}-{model}{'-' + args.label if args.label else ''}"
    out = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}{label}.json"
    out.write_text(json.dumps(results, indent=2, default=str))
    print(f"Details: {out}")


def _comparable(rows: list[dict]) -> list[tuple]:
    def norm(value):
        number = _numeric(value)
        return round(number, 6) if number is not None else value
    return [tuple(norm(v) for v in row.values()) for row in rows]


def compare_truth(cases, duckdb_path: str | None) -> int:
    """Every truth_sql must give the same rows (numbers to 6 decimals) on both backends."""
    if not duckdb_path:
        raise SystemExit("--compare-truth needs --duckdb-path or DUCKDB_PATH")
    cases = [c for c in cases if c.get("truth_sql")]
    postgres = [_comparable(execute_sql(c["truth_sql"])) for c in cases]
    os.environ.update(DB_BACKEND="duckdb", DUCKDB_PATH=duckdb_path)
    bad = 0
    for case, expected in zip(cases, postgres):
        got = _comparable(execute_sql(case["truth_sql"]))
        # Ties may come back in a different order; the scorers allow that too.
        same = got == expected or sorted(map(repr, got)) == sorted(map(repr, expected))
        if not same:
            bad += 1
            print(f"DIFF {case['id']}: postgres {expected[:3]} duckdb {got[:3]}")
    print(f"{len(cases) - bad}/{len(cases)} truth queries give the same rows on PostgreSQL and DuckDB")
    return 1 if bad else 0


if __name__ == "__main__":
    main()
