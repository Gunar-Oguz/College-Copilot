"""
What the AI costs: price per answer from its token counts, a daily spend ledger, the site-wide hard stop
and the numbers behind the admin cost dashboard.

- Every AI answer's tokens (planner + summary) are priced here with the official per-million-token prices
  (platform.claude.com/docs/en/about-claude/pricing, read 2026-12-26). The planner caches its long
  instructions for 1 hour, so cache writes are priced at the 1-hour rate. Prices are estimates of the bill:
  the Anthropic Console stays the source of truth.
- ai_usage_daily: one row per Eastern day per account (or hashed visitor key) with questions, cached answers
  and estimated cost. No question text. Kept 90 days; deleted with the account.
- Hard stop: when today's estimated spend reaches AI_SPEND_DAILY_LIMIT_USD, new AI answers pause for
  everyone until midnight Eastern (cached answers, school pages, lists and compare keep working).
- AI_MONTHLY_BUDGET_USD: the dashboard warns at AI_BUDGET_WARN_PCT percent of it (default 80).
"""

import calendar
import logging
import os
import threading
import time
from decimal import Decimal

from database import execute_sql, get_db_connection
from plans import month_start, usage_day

logger = logging.getLogger(__name__)

# USD per million tokens: input, 1-hour cache write, cache read, output.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.20, 0.01, 0.50),
    "claude-haiku-4-5": (1.00, 2.00, 0.10, 5.00),
    "claude-sonnet-5-6": (2.00, 4.00, 0.10, 10.00),
    "claude-sonnet-5-5": (2.00, 4.00, 0.10, 10.00),
}
UNKNOWN_MODEL_PRICE = PRICES["claude-sonnet-5-6"]  # a model we don't know is priced high, never at zero

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ai_usage_daily (
    day DATE NOT NULL,
    user_key TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'free',
    questions INTEGER NOT NULL DEFAULT 0,
    cached INTEGER NOT NULL DEFAULT 0,
    cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    PRIMARY KEY (day, user_key)
);
"""


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name, "").strip()
    try:
        return float(value) if value else default
    except ValueError:
        logger.error("%s is not a number; using %s", name, default)
        return default


def daily_limit_usd() -> float:
    """AI_SPEND_DAILY_LIMIT_USD (default 15, 0 = no hard stop)."""
    return _env_float("AI_SPEND_DAILY_LIMIT_USD", 15.0)


def monthly_budget_usd() -> float:
    """AI_MONTHLY_BUDGET_USD (default 150, the analyst's production workspace limit)."""
    return _env_float("AI_MONTHLY_BUDGET_USD", 150.0)


def warn_fraction() -> float:
    return _env_float("AI_BUDGET_WARN_PCT", 80.0) / 100


def ensure_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def _price(model: str | None) -> tuple:
    base = (model or "").strip()
    for prefix in ("global.", "us.", "eu.", "anthropic."):
        base = base.removeprefix(prefix)
    for name, price in PRICES.items():
        if base.startswith(name):
            return price
    return UNKNOWN_MODEL_PRICE


def cost_usd(usage: dict | None, model: str | None) -> float:
    """Estimated USD for token counts {'input_tokens', 'output_tokens', 'cache_creation_input_tokens',
    'cache_read_input_tokens'} on a model."""
    if not usage:
        return 0.0
    inp, write, read, out = _price(model)
    total = (inp * (usage.get("input_tokens") or 0) + write * (usage.get("cache_creation_input_tokens") or 0)
             + read * (usage.get("cache_read_input_tokens") or 0) + out * (usage.get("output_tokens") or 0))
    return round(total / 1_000_000, 6)


def merge_usage(*parts: dict | None) -> dict:
    total: dict = {}
    for part in parts:
        for name, value in (part or {}).items():
            if isinstance(value, (int, float)):
                total[name] = total.get(name, 0) + value
    return total


def record(user_key: str, plan: str, cost: float, cached: bool = False, question: bool = True) -> None:
    """Add one answer (or one other AI call when question=False) to today's ledger. Never raises."""
    try:
        conn = get_db_connection()
        try:
            with conn, conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO ai_usage_daily (day, user_key, plan, questions, cached, cost_usd)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (day, user_key) DO UPDATE SET
                        plan = EXCLUDED.plan,
                        questions = ai_usage_daily.questions + EXCLUDED.questions,
                        cached = ai_usage_daily.cached + EXCLUDED.cached,
                        cost_usd = ai_usage_daily.cost_usd + EXCLUDED.cost_usd
                    """,
                    (usage_day(), user_key, plan, 1 if (question and not cached) else 0, 1 if cached else 0,
                     Decimal(str(cost))),
                )
        finally:
            conn.close()
    except Exception as e:  # the ledger must never break an answer
        logger.error("Could not record AI cost: %s", type(e).__name__)
    with _spend_lock:
        if _spend_cache["day"] == usage_day():
            _spend_cache["usd"] += cost


# Today's spend, cached per process for a few seconds so the hard stop costs at most one small query per window.
_spend_cache: dict = {"day": None, "usd": 0.0, "at": 0.0}
_spend_lock = threading.Lock()
SPEND_CACHE_SEC = 15


def spend_today(fresh: bool = False) -> float:
    today = usage_day()
    with _spend_lock:
        if not fresh and _spend_cache["day"] == today and time.monotonic() - _spend_cache["at"] < SPEND_CACHE_SEC:
            return _spend_cache["usd"]
    try:
        rows = execute_sql("SELECT COALESCE(SUM(cost_usd), 0) AS usd FROM ai_usage_daily WHERE day = %s", (today,))
        usd = float(rows[0]["usd"]) if rows else 0.0
    except Exception as e:
        logger.error("Could not read today's AI spend: %s", type(e).__name__)
        return _spend_cache["usd"] if _spend_cache["day"] == today else 0.0
    with _spend_lock:
        _spend_cache.update(day=today, usd=usd, at=time.monotonic())
    return usd


def spending_paused() -> bool:
    """True once today's estimated AI spend has reached AI_SPEND_DAILY_LIMIT_USD (the global hard stop)."""
    limit = daily_limit_usd()
    return limit > 0 and spend_today() >= limit


def admin_summary() -> dict:
    """Numbers for the admin cost dashboard (ids only, no question text)."""
    today, month = usage_day(), month_start()
    days_in_month = calendar.monthrange(month.year, month.month)[1]
    totals = execute_sql(
        """
        SELECT COALESCE(SUM(cost_usd) FILTER (WHERE day = %s), 0) AS today_usd,
               COALESCE(SUM(cost_usd), 0) AS month_usd,
               COALESCE(SUM(questions) FILTER (WHERE day = %s), 0) AS today_questions,
               COALESCE(SUM(questions), 0) AS month_questions,
               COALESCE(SUM(cached) FILTER (WHERE day = %s), 0) AS today_cached,
               COALESCE(SUM(cached), 0) AS month_cached
        FROM ai_usage_daily WHERE day >= %s
        """,
        (today, today, today, month),
    )[0]
    by_plan = execute_sql(
        """
        SELECT plan, SUM(questions) AS questions, SUM(cached) AS cached, SUM(cost_usd) AS cost_usd,
               COUNT(DISTINCT user_key) AS people
        FROM ai_usage_daily WHERE day >= %s GROUP BY plan ORDER BY SUM(cost_usd) DESC
        """,
        (month,),
    )
    top_users = execute_sql(
        """
        SELECT user_key, MAX(plan) AS plan, SUM(questions) AS questions, SUM(cost_usd) AS cost_usd
        FROM ai_usage_daily WHERE day >= %s GROUP BY user_key
        ORDER BY SUM(questions) DESC, SUM(cost_usd) DESC LIMIT 10
        """,
        (month,),
    )
    days = execute_sql(
        "SELECT day, SUM(questions) AS questions, SUM(cached) AS cached, SUM(cost_usd) AS cost_usd "
        "FROM ai_usage_daily WHERE day >= %s GROUP BY day ORDER BY day DESC LIMIT 14",
        (today.fromordinal(today.toordinal() - 13),),
    )
    month_usd = float(totals["month_usd"])
    elapsed = today.day
    answered_today = int(totals["today_questions"]) + int(totals["today_cached"])
    answered_month = int(totals["month_questions"]) + int(totals["month_cached"])
    budget = monthly_budget_usd()
    return {
        "today_usd": float(totals["today_usd"]), "month_usd": month_usd,
        "today_questions": int(totals["today_questions"]), "month_questions": int(totals["month_questions"]),
        "cache_hit_rate_today": int(totals["today_cached"]) / answered_today if answered_today else None,
        "cache_hit_rate_month": int(totals["month_cached"]) / answered_month if answered_month else None,
        "cost_per_question_month": month_usd / int(totals["month_questions"]) if totals["month_questions"] else None,
        "projected_month_usd": month_usd / elapsed * days_in_month if elapsed else month_usd,
        "by_plan": [{**r, "cost_usd": float(r["cost_usd"] or 0)} for r in by_plan],
        "top_users": [{**r, "cost_usd": float(r["cost_usd"] or 0)} for r in top_users],
        "days": [{**r, "cost_usd": float(r["cost_usd"] or 0)} for r in days],
        "monthly_budget_usd": budget, "daily_limit_usd": daily_limit_usd(), "warn_fraction": warn_fraction(),
        "budget_warning": bool(budget > 0 and month_usd >= budget * warn_fraction()),
        "paused": spending_paused(),
    }
