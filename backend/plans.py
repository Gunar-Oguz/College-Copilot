"""
Plans (Visitor / Free / Pro / Professional), AI question limits and the AI priority queue.

- user_plans: one row per user who has started checkout or subscribed (Stripe ids, status,
  current_period_end, plan). Everyone else is on Free; signed-out people are Visitors.
- AI questions per plan (owner decision 2026-12-26, docs/LIMITS.md):
      Visitor 3 a day · Free 10 a day and 150 a month · Pro 60 a day and 800 a month ·
      Professional 200 a day and 2,000 a month. Paid plans count toward their own caps too.
  Days end at midnight U.S. Eastern; months are calendar months (Eastern).
- usage_tracking: questions per user (or per signed-out visitor, by hashed IP) per Eastern day;
  usage_monthly: the same per calendar month. Each limit check and its increment are one atomic
  statement, so parallel requests (any worker) can't go over.
- Site-wide pools for free questions (FREE_QUESTIONS_DAILY_CAP, of which ANON_QUESTIONS_DAILY_CAP for
  visitors) stop a flood of free use from spending the AI budget; paid plans never count toward them.
- AI requests take turns through a priority queue (at most AI_CONCURRENCY at once); paid plans go first.
"""

import hashlib
import heapq
import itertools
import logging
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from clock import EASTERN, eastern_today
from database import execute_sql, get_db_connection

logger = logging.getLogger(__name__)

# Daily limits reset at midnight Eastern (EASTERN lives in clock.py, shared with every date comparison).


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _cap(value: int) -> int | None:
    """0 (or less) in an env var means "no limit"."""
    return value if value > 0 else None


# AI questions per plan. Each can be changed with its env var, no deploy needed (0 = no limit).
VISITOR_DAILY_QUESTIONS = _env_int("VISITOR_DAILY_QUESTIONS", 3)
FREE_DAILY_QUESTIONS = _env_int("FREE_DAILY_QUESTIONS", 10)
FREE_MONTHLY_QUESTIONS = _env_int("FREE_MONTHLY_QUESTIONS", 150)
PRO_DAILY_QUESTIONS = _env_int("PRO_DAILY_QUESTIONS", 60)
PRO_MONTHLY_QUESTIONS = _env_int("PRO_MONTHLY_QUESTIONS", 800)
PROFESSIONAL_DAILY_QUESTIONS = _env_int("PROFESSIONAL_DAILY_QUESTIONS", 200)
PROFESSIONAL_MONTHLY_QUESTIONS = _env_int("PROFESSIONAL_MONTHLY_QUESTIONS", 2000)
QUESTION_LIMITS = {
    "visitor": {"daily": _cap(VISITOR_DAILY_QUESTIONS), "monthly": None},
    "free": {"daily": _cap(FREE_DAILY_QUESTIONS), "monthly": _cap(FREE_MONTHLY_QUESTIONS)},
    "pro": {"daily": _cap(PRO_DAILY_QUESTIONS), "monthly": _cap(PRO_MONTHLY_QUESTIONS)},
    "professional": {"daily": _cap(PROFESSIONAL_DAILY_QUESTIONS), "monthly": _cap(PROFESSIONAL_MONTHLY_QUESTIONS)},
}
PAID_PLANS = ("pro", "professional")
PLAN_LABELS = {"visitor": "Visitor", "free": "Free", "pro": "Pro", "professional": "Professional"}

# THE BUDGET DIAL (docs/finance/PRICING_AND_AI_ACCESS.md section 3.2): all free AI questions together (Free
# accounts and visitors), per Eastern day. Override with FREE_QUESTIONS_DAILY_CAP (0 = no cap). Paid plans are
# never counted here. Launch default 150 (analyst): at about $0.002 a question on Haiku 5.5, at most ~$0.30 a
# day. Past the cap, free users see "free questions are taking a short break until midnight Eastern".
LAUNCH_FREE_QUESTIONS_DAILY_CAP = 150
FREE_QUESTIONS_DAILY_CAP = _env_int("FREE_QUESTIONS_DAILY_CAP", LAUNCH_FREE_QUESTIONS_DAILY_CAP)
GLOBAL_FREE_KEY = "global:free"
# Of those, signed-out visitors share this smaller pool per Eastern day; past it they are asked to sign in
# (free). Stops one person rotating IP addresses from using up everyone's free questions. 0 = no cap.
LAUNCH_ANON_QUESTIONS_DAILY_CAP = 40
ANON_QUESTIONS_DAILY_CAP = _env_int("ANON_QUESTIONS_DAILY_CAP", LAUNCH_ANON_QUESTIONS_DAILY_CAP)
GLOBAL_ANON_KEY = "anon:global"
# Reach / match / safety lists (POST /me/school-list): schools shown in each of the three groups.
FREE_LIST_PER_CATEGORY = 2      # free: a short list of 6
PRO_LIST_PER_CATEGORY = 5       # Pro default: 15
PRO_LIST_PER_CATEGORY_MAX = 10  # Pro can ask for up to 30
FREE_SAVED_SCHOOLS = 3
FREE_COMPARE_SCHOOLS = 3
PRO_COMPARE_SCHOOLS = 10
FREE_VISIBLE_REVIEWS = 2
PRO_STATUSES = {"active", "trialing", "past_due"}  # live subscriptions; past_due: Stripe is retrying the payment
# past_due keeps Pro for this long, so a failed card can't mean Pro forever. Stripe starts the new period
# before charging for it, so the clock starts at the unpaid period's start (its end if that is unknown).
PAST_DUE_GRACE = timedelta(days=7)
# The families' season pass (owner decision 2026-12-27; docs/strategy/VERDICT.md "Application season pass: $79 for
# 12 months, one payment"): Pro for this many months from the purchase, with no automatic renewal.
SEASON_PASS_MONTHS = 12
# Founding price for Professional: the first FOUNDING_LIMIT consultants who subscribe (owner decision 2026-12-27).
FOUNDING_LIMIT = _env_int("FOUNDING_LIMIT", 50)
INTEREST_PLANS = ("pro", "professional")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_plans (
    user_id TEXT PRIMARY KEY,
    plan TEXT NOT NULL DEFAULT 'free',
    stripe_customer_id TEXT UNIQUE,
    stripe_subscription_id TEXT,
    current_period_end TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    status TEXT,
    cancel_at_period_end BOOLEAN DEFAULT FALSE,
    updated_at TIMESTAMP DEFAULT NOW()
);
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS current_period_start TIMESTAMP;
-- 'month' or 'year' (from the subscription's Stripe price) and the end of a Stripe free trial, for the billing menu.
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS billing_interval TEXT;
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS trial_end TIMESTAMP;
-- The families' season pass (one payment, no renewal): Pro until season_pass_until. The checkout session and payment
-- intent tie a refund or dispute back to the pass. Subscriptions never touch these columns.
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS season_pass_until TIMESTAMP;
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS season_pass_session TEXT;
ALTER TABLE user_plans ADD COLUMN IF NOT EXISTS season_payment_intent TEXT;

-- "Notify me when paid plans open": a flag and the plan of interest on the account (no new email is collected; the
-- account already has one). One row per account; deleted with the account.
CREATE TABLE IF NOT EXISTS plan_interest (
    user_id TEXT PRIMARY KEY,
    plan TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Professional subscribers who got the founding price (first FOUNDING_LIMIT). A place stays used once taken.
CREATE TABLE IF NOT EXISTS founding_subscribers (
    user_id TEXT PRIMARY KEY,
    subscription_id TEXT,
    claimed_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS usage_tracking (
    user_id TEXT NOT NULL,
    date DATE NOT NULL,
    question_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, date)
);

-- Questions per calendar month (month = its first day, Eastern), for the monthly limits.
CREATE TABLE IF NOT EXISTS usage_monthly (
    user_id TEXT NOT NULL,
    month DATE NOT NULL,
    question_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, month)
);

-- Stripe event ids already handled (webhooks can arrive more than once).
CREATE TABLE IF NOT EXISTS stripe_events (
    id TEXT PRIMARY KEY,
    type TEXT,
    received_at TIMESTAMP DEFAULT NOW()
);
"""


def ensure_plan_tables() -> None:
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)


def usage_day(now: datetime | None = None) -> date:
    """Today in U.S. Eastern time: daily limits and site-wide pools reset at midnight Eastern."""
    return eastern_today(now)


utc_today = usage_day  # old name, kept for callers outside this module


def month_start(day: date | None = None) -> date:
    return (day or usage_day()).replace(day=1)


def next_month_start(day: date | None = None) -> date:
    first = month_start(day)
    return (first + timedelta(days=32)).replace(day=1)


def next_daily_reset(now: datetime | None = None) -> datetime:
    """The next midnight Eastern, as an aware datetime (handles daylight saving)."""
    tomorrow = usage_day(now) + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=EASTERN)


# ---------- Plans ----------

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def app_trial_end(user_id: str | None, now: datetime | None = None) -> datetime | None:
    """End of the account's running in-app Professional trial (user_workspace, no card), or None.

    Read here (not through workspace.py, which imports this module) under the same row-level security as the
    workspace: app.user_id is set for the one statement's transaction. Any database trouble means "no trial"."""
    if not user_id:
        return None
    try:
        conn = get_db_connection()
    except Exception as e:  # no database: Free
        logger.debug("No trial check: %s", type(e).__name__)
        return None
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
            cursor.execute("SELECT trial_ends_at FROM user_workspace "
                           "WHERE user_id = %s AND trial_started_at IS NOT NULL", (user_id,))
            row = cursor.fetchone()
    except Exception as e:  # the workspace tables don't exist yet
        logger.debug("No trial check: %s", type(e).__name__)
        return None
    finally:
        conn.close()
    ends = row[0] if row else None
    return ends if ends and ends > (now or _utcnow()) else None


def get_plan(user_id: str | None) -> dict:
    """{'plan': 'free'|'pro'|'professional', 'status', 'current_period_end', 'cancel_at_period_end', 'has_billing',
    'interval' ('month'/'year'/'season' or None), 'trial_end', 'subscribed_plan' (the plan of the stored subscription,
    live or not: what the billing menu names when a payment failed), 'source'}.

    source says where a paid plan comes from: 'subscription' (Stripe), 'season_pass' (the families' one-time pass,
    no renewal), 'app_trial' (the 14-day in-app Professional trial, no card) or None on Free. The plan the account
    gets is the best of them: a live Stripe subscription first; an in-app Professional trial lifts Free or a Pro
    season pass/subscription to Professional limits while it runs (owner blocker B1, docs/INSPECTION.md)."""
    row = None
    if user_id:
        rows = execute_sql("SELECT * FROM user_plans WHERE user_id = %s", (user_id,))
        row = rows[0] if rows else None
    paid = bool(row and row["plan"] in PAID_PLANS
                and status_is_pro(row["status"], row["current_period_end"], row.get("current_period_start")))
    out = {
        "plan": row["plan"] if paid else "free",
        "status": row["status"] if row else None,
        "current_period_end": row["current_period_end"] if row else None,
        "cancel_at_period_end": bool(row and row["cancel_at_period_end"]),
        "has_billing": bool(row and row["stripe_customer_id"]),
        "interval": row.get("billing_interval") if row else None,
        "trial_end": row.get("trial_end") if row else None,
        "subscribed_plan": row["plan"] if row and row.get("stripe_subscription_id") else None,
        "source": "subscription" if paid else None,
        "subscription_live": paid,  # a live Stripe subscription, whatever else adds to it (checkout reads this)
        "season_pass_until": None,
    }
    season_until = row.get("season_pass_until") if row else None
    if season_until and season_until > _utcnow():
        out["season_pass_until"] = season_until
        if not paid:
            out.update(plan="pro", status="season", current_period_end=season_until, cancel_at_period_end=True,
                       interval="season", trial_end=None, source="season_pass")
    if out["plan"] != "professional":
        trial_end = app_trial_end(user_id)
        if trial_end:
            out.update(plan="professional", status="trialing", trial_end=trial_end, current_period_end=trial_end,
                       cancel_at_period_end=False, interval=None, source="app_trial")
    return out


def status_is_pro(status: str | None, period_end: datetime | None, period_start: datetime | None = None) -> bool:
    """active/trialing are Pro; past_due only for PAST_DUE_GRACE (times are naive UTC)."""
    if status in ("active", "trialing"):
        return True
    if status == "past_due":
        anchor = period_start or period_end
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        return bool(anchor and anchor + PAST_DUE_GRACE > now)
    return False


def is_pro(user_id: str | None) -> bool:
    """On a paid plan (Pro or Professional): unlocks every Pro feature. Professional adds its own tools."""
    return get_plan(user_id)["plan"] in PAID_PLANS


def plan_name(user_id: str | None) -> str:
    """'visitor' (signed out), 'free', 'pro' or 'professional'."""
    return get_plan(user_id)["plan"] if user_id else "visitor"


def question_limits(plan: str) -> dict:
    """{'daily': n or None, 'monthly': n or None} AI questions for a plan name (see QUESTION_LIMITS)."""
    return dict(QUESTION_LIMITS.get(plan) or QUESTION_LIMITS["free"])


def limits_for(user_id: str | None) -> dict:
    plan = plan_name(user_id)
    pro = plan in PAID_PLANS
    questions = question_limits(plan)
    return {
        "plan": plan if plan != "visitor" else "free",
        "daily_questions": questions["daily"],
        "monthly_questions": questions["monthly"],
        "saved_schools": None if pro else FREE_SAVED_SCHOOLS,
        "compare_schools": PRO_COMPARE_SCHOOLS if pro else FREE_COMPARE_SCHOOLS,
        "school_list_per_category": PRO_LIST_PER_CATEGORY_MAX if pro else FREE_LIST_PER_CATEGORY,
    }


def plan_catalog() -> dict:
    """What each plan includes, for the pricing page and upgrade screens (None = unlimited)."""
    def questions(plan: str) -> dict:
        q = question_limits(plan)
        return {"daily_questions": q["daily"], "monthly_questions": q["monthly"]}
    paid = {"saved_schools": None, "compare_schools": PRO_COMPARE_SCHOOLS,
            "school_list_per_category": PRO_LIST_PER_CATEGORY_MAX, "visible_reviews": None}
    return {
        "visitor": questions("visitor"),
        "free": {**questions("free"), "saved_schools": FREE_SAVED_SCHOOLS,
                 "compare_schools": FREE_COMPARE_SCHOOLS, "school_list_per_category": FREE_LIST_PER_CATEGORY,
                 "visible_reviews": FREE_VISIBLE_REVIEWS},
        "pro": {**questions("pro"), **paid},
        "professional": {**questions("professional"), **paid},
    }


def save_customer(user_id: str, customer_id: str) -> None:
    execute_write(
        """
        INSERT INTO user_plans (user_id, stripe_customer_id) VALUES (%s, %s)
        ON CONFLICT (user_id) DO UPDATE SET stripe_customer_id = EXCLUDED.stripe_customer_id, updated_at = NOW()
        """,
        (user_id, customer_id),
    )


def customer_id_for(user_id: str) -> str | None:
    rows = execute_sql("SELECT stripe_customer_id FROM user_plans WHERE user_id = %s", (user_id,))
    return rows[0]["stripe_customer_id"] if rows else None


def user_for_customer(customer_id: str) -> str | None:
    rows = execute_sql("SELECT user_id FROM user_plans WHERE stripe_customer_id = %s", (customer_id,))
    return rows[0]["user_id"] if rows else None


def save_subscription(user_id: str, customer_id: str | None, subscription_id: str, status: str,
                      period_end: datetime | None, cancel_at_period_end: bool,
                      period_start: datetime | None = None, paid_plan: str = "pro", interval: str | None = None,
                      trial_end: datetime | None = None) -> None:
    """paid_plan: which paid plan the subscription is for ('pro' or 'professional'; billing reads it from the price).

    The plan column keeps the paid plan while Stripe is retrying a payment (past_due), so the billing menu can say
    "your Pro payment failed"; get_plan() decides from the status and the grace period whether it is live. Every
    other status (canceled, unpaid, incomplete, incomplete_expired, paused) is stored as 'free'."""
    paid_plan = paid_plan if paid_plan in PAID_PLANS else "pro"
    plan = paid_plan if status in PRO_STATUSES else "free"
    interval = interval if interval in ("month", "year") else None
    execute_write(
        """
        INSERT INTO user_plans (user_id, plan, stripe_customer_id, stripe_subscription_id, current_period_end,
                                status, cancel_at_period_end, current_period_start, billing_interval, trial_end)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET
            plan = EXCLUDED.plan,
            stripe_customer_id = COALESCE(EXCLUDED.stripe_customer_id, user_plans.stripe_customer_id),
            stripe_subscription_id = EXCLUDED.stripe_subscription_id,
            current_period_end = EXCLUDED.current_period_end,
            status = EXCLUDED.status,
            cancel_at_period_end = EXCLUDED.cancel_at_period_end,
            current_period_start = EXCLUDED.current_period_start,
            billing_interval = EXCLUDED.billing_interval,
            trial_end = EXCLUDED.trial_end,
            updated_at = NOW()
        """,
        (user_id, plan, customer_id, subscription_id, period_end, status, cancel_at_period_end, period_start,
         interval, trial_end),
    )


def first_time_event(event_id: str, event_type: str) -> bool:
    """Record a Stripe event; False if it was already handled."""
    rows = execute_write(
        "INSERT INTO stripe_events (id, type) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING RETURNING id",
        (event_id, event_type),
    )
    return bool(rows)


def forget_event(event_id: str) -> None:
    """Undo first_time_event (processing failed), so Stripe's retry is processed."""
    execute_write("DELETE FROM stripe_events WHERE id = %s", (event_id,))


def forget_customer(customer_id: str | None) -> None:
    """The Stripe customer was deleted: back to Free, and a new customer is made at the next checkout."""
    if not customer_id:
        return
    execute_write(
        """
        UPDATE user_plans SET plan = 'free', status = 'canceled', stripe_customer_id = NULL,
            stripe_subscription_id = NULL, cancel_at_period_end = FALSE, updated_at = NOW()
        WHERE stripe_customer_id = %s
        """,
        (customer_id,),
    )


def add_months(moment: datetime, months: int) -> datetime:
    """The same day and time `months` later (the last day of the month when that day doesn't exist)."""
    month_index = moment.month - 1 + months
    year, month = moment.year + month_index // 12, month_index % 12 + 1
    for day in (moment.day, 30, 29, 28):
        try:
            return moment.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    raise ValueError("bad date")


def season_pass_end(purchased_at: datetime) -> datetime:
    """When a season pass bought at purchased_at (naive UTC) ends: SEASON_PASS_MONTHS later, no renewal."""
    return add_months(purchased_at, SEASON_PASS_MONTHS)


def grant_season_pass(user_id: str, customer_id: str | None, session_id: str, payment_intent: str | None,
                      purchased_at: datetime) -> datetime:
    """Store a paid season pass (from the checkout webhook). The same checkout session twice changes nothing; a second
    pass bought while one runs starts when the first one ends. Returns the end."""
    rows = execute_sql("SELECT season_pass_until, season_pass_session FROM user_plans WHERE user_id = %s", (user_id,))
    current = rows[0] if rows else {}
    if current.get("season_pass_session") == session_id and current.get("season_pass_until"):
        return current["season_pass_until"]
    start = purchased_at
    if current.get("season_pass_until") and current["season_pass_until"] > start:
        start = current["season_pass_until"]
    ends = season_pass_end(start)
    execute_write(
        """
        INSERT INTO user_plans (user_id, stripe_customer_id, season_pass_until, season_pass_session,
                                season_payment_intent)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET
            stripe_customer_id = COALESCE(EXCLUDED.stripe_customer_id, user_plans.stripe_customer_id),
            season_pass_until = EXCLUDED.season_pass_until, season_pass_session = EXCLUDED.season_pass_session,
            season_payment_intent = EXCLUDED.season_payment_intent, updated_at = NOW()
        """,
        (user_id, customer_id, ends, session_id, payment_intent),
    )
    return ends


def end_season_pass(customer_id: str | None = None, payment_intent: str | None = None) -> int:
    """End a season pass now (full refund, dispute or fraud warning), by its payment or by the customer."""
    if payment_intent:
        rows = execute_write("UPDATE user_plans SET season_pass_until = NOW() AT TIME ZONE 'UTC', updated_at = NOW() "
                             "WHERE season_payment_intent = %s AND season_pass_until IS NOT NULL RETURNING user_id",
                             (payment_intent,))
        if rows:
            return len(rows)
    if customer_id:
        rows = execute_write("UPDATE user_plans SET season_pass_until = NOW() AT TIME ZONE 'UTC', updated_at = NOW() "
                             "WHERE stripe_customer_id = %s AND season_pass_until > NOW() AT TIME ZONE 'UTC' "
                             "RETURNING user_id", (customer_id,))
        return len(rows)
    return 0


# ---------- "Notify me when paid plans open" ----------

def note_interest(user_id: str, plan: str) -> dict:
    """Flag the account as wanting to hear when paid plans open, for a plan ('pro' or 'professional')."""
    if plan not in INTEREST_PLANS:
        raise ValueError("Pick Pro or Professional.")
    execute_write(
        """
        INSERT INTO plan_interest (user_id, plan) VALUES (%s, %s)
        ON CONFLICT (user_id) DO UPDATE SET plan = EXCLUDED.plan, updated_at = NOW()
        """,
        (user_id, plan),
    )
    return {"plan": plan}


def interest_for(user_id: str | None) -> dict | None:
    if not user_id:
        return None
    rows = execute_sql("SELECT plan FROM plan_interest WHERE user_id = %s", (user_id,))
    return {"plan": rows[0]["plan"]} if rows else None


def forget_interest(user_id: str) -> None:
    execute_write("DELETE FROM plan_interest WHERE user_id = %s", (user_id,))


def interest_counts() -> dict:
    """{'pro': n, 'professional': n} for the admin page."""
    rows = execute_sql("SELECT plan, count(*) AS n FROM plan_interest GROUP BY plan")
    counts = {name: 0 for name in INTEREST_PLANS}
    counts.update({r["plan"]: int(r["n"]) for r in rows if r["plan"] in counts})
    return counts


# ---------- Founding price (first FOUNDING_LIMIT Professional subscribers) ----------

def founding_claimed() -> int:
    return int(execute_sql("SELECT count(*) AS n FROM founding_subscribers")[0]["n"])


def founding_remaining() -> int:
    return max(0, FOUNDING_LIMIT - founding_claimed())


def is_founding(user_id: str) -> bool:
    return bool(execute_sql("SELECT 1 AS ok FROM founding_subscribers WHERE user_id = %s", (user_id,)))


def claim_founding(user_id: str, subscription_id: str | None) -> bool:
    """Record a founding subscriber (a Professional subscription with the founding discount). Once per account."""
    rows = execute_write(
        "INSERT INTO founding_subscribers (user_id, subscription_id) VALUES (%s, %s) "
        "ON CONFLICT (user_id) DO NOTHING RETURNING user_id",
        (user_id, subscription_id),
    )
    return bool(rows)


def execute_write(sql: str, params: tuple) -> list[dict]:
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(sql, params)
            if cursor.description:
                names = [d.name for d in cursor.description]
                return [dict(zip(names, row)) for row in cursor.fetchall()]
            return []
    finally:
        conn.close()


# ---------- Daily question limits ----------

def visitor_id(ip: str | None) -> str:
    """A signed-out visitor's usage key: a salted hash of their IP address (the IP isn't stored)."""
    salt = os.getenv("USAGE_SALT") or os.getenv("SUPABASE_ANON_KEY") or "collegecopilot"
    digest = hashlib.sha256(f"{salt}:{ip or 'unknown'}".encode()).hexdigest()[:32]
    return f"anon:{digest}"


def consume_question(usage_key: str, limit: int | None) -> tuple[bool, int]:
    """Count a question if under the limit (None = unlimited). Returns (allowed, count today)."""
    today = usage_day()
    if limit is None:
        rows = execute_write(
            """
            INSERT INTO usage_tracking (user_id, date, question_count) VALUES (%s, %s, 1)
            ON CONFLICT (user_id, date) DO UPDATE SET question_count = usage_tracking.question_count + 1
            RETURNING question_count
            """,
            (usage_key, today),
        )
        return True, rows[0]["question_count"]
    rows = execute_write(
        """
        INSERT INTO usage_tracking (user_id, date, question_count) VALUES (%s, %s, 1)
        ON CONFLICT (user_id, date) DO UPDATE SET question_count = usage_tracking.question_count + 1
            WHERE usage_tracking.question_count < %s
        RETURNING question_count
        """,
        (usage_key, today, limit),
    )
    if rows:
        return True, rows[0]["question_count"]
    return False, questions_today(usage_key)


def consume_free_budget() -> bool:
    """Count one free question against the site-wide daily cap. False once the cap is reached."""
    if FREE_QUESTIONS_DAILY_CAP <= 0:
        return True
    allowed, _ = consume_question(GLOBAL_FREE_KEY, FREE_QUESTIONS_DAILY_CAP)
    return allowed


def consume_anon_budget() -> bool:
    """Count one signed-out question against the site-wide visitor pool. False once it is full."""
    if ANON_QUESTIONS_DAILY_CAP <= 0:
        return True
    allowed, _ = consume_question(GLOBAL_ANON_KEY, ANON_QUESTIONS_DAILY_CAP)
    return allowed


def refund_question(usage_key: str) -> None:
    """Undo one counted question (it was counted, then refused by the site-wide cap)."""
    execute_write(
        "UPDATE usage_tracking SET question_count = GREATEST(question_count - 1, 0) WHERE user_id = %s AND date = %s",
        (usage_key, usage_day()),
    )


def questions_today(usage_key: str) -> int:
    rows = execute_sql("SELECT question_count FROM usage_tracking WHERE user_id = %s AND date = %s",
                       (usage_key, usage_day()))
    return rows[0]["question_count"] if rows else 0


def consume_month(usage_key: str, limit: int | None) -> tuple[bool, int]:
    """Like consume_question, for this calendar month. Returns (allowed, count this month)."""
    month = month_start()
    guard = "WHERE usage_monthly.question_count < %s" if limit is not None else ""
    rows = execute_write(
        f"""
        INSERT INTO usage_monthly (user_id, month, question_count) VALUES (%s, %s, 1)
        ON CONFLICT (user_id, month) DO UPDATE SET question_count = usage_monthly.question_count + 1 {guard}
        RETURNING question_count
        """,
        (usage_key, month, limit) if limit is not None else (usage_key, month),
    )
    if rows:
        return True, rows[0]["question_count"]
    return False, questions_this_month(usage_key)


def refund_month(usage_key: str) -> None:
    execute_write(
        "UPDATE usage_monthly SET question_count = GREATEST(question_count - 1, 0) WHERE user_id = %s AND month = %s",
        (usage_key, month_start()),
    )


def questions_this_month(usage_key: str) -> int:
    rows = execute_sql("SELECT question_count FROM usage_monthly WHERE user_id = %s AND month = %s",
                       (usage_key, month_start()))
    return rows[0]["question_count"] if rows else 0


class Quota:
    """The outcome of consume_quota: allowed, or the reason ('daily' / 'monthly'), with the counts."""

    def __init__(self, allowed: bool, reason: str | None, used_today: int, used_month: int):
        self.allowed, self.reason, self.used_today, self.used_month = allowed, reason, used_today, used_month


def consume_quota(usage_key: str, plan: str) -> Quota:
    """Count one AI question against the plan's daily and monthly limits, atomically per limit.

    The daily count is taken first; if the month is already full, it is given back."""
    limits = question_limits(plan)
    allowed, used = consume_question(usage_key, limits["daily"])
    if not allowed:
        return Quota(False, "daily", used, questions_this_month(usage_key) if limits["monthly"] else 0)
    if limits["monthly"] is None and plan == "visitor":
        return Quota(True, None, used, 0)  # visitors have no monthly limit (and no stable identity)
    month_ok, month_used = consume_month(usage_key, limits["monthly"])
    if not month_ok:
        refund_question(usage_key)
        return Quota(False, "monthly", max(used - 1, 0), month_used)
    return Quota(True, None, used, month_used)


def refund_quota(usage_key: str, plan: str) -> None:
    """Give back a question counted by consume_quota (the AI failed, or a site-wide pool refused it)."""
    refund_question(usage_key)
    if plan != "visitor":
        refund_month(usage_key)


# ---------- What people see at a limit ----------

def _month_name(day: date) -> str:
    return f"{day:%B} {day.day}"


def limit_message(reason: str, plan: str, limits: dict | None = None, support_email: str | None = None) -> str:
    """The kind, plain message for a limit (docs/finance/PRICING_AND_AI_ACCESS.md 2.3, without Deep answers).

    reason: 'daily', 'monthly', 'anon_pool', 'free_pool', 'burst' or 'paused'."""
    limits = limits or question_limits(plan)
    daily, monthly = limits.get("daily"), limits.get("monthly")
    back = _month_name(next_month_start())
    contact = f" write to {support_email}" if support_email else " contact us"
    if reason == "burst":
        return "You're asking faster than we can check answers. Please wait a minute, then try again."
    if reason == "paused":
        return ("New AI answers are paused for a little while to keep CollegeCopilot running smoothly. School pages, "
                "lists and compare still work. Please try again later today.")
    if reason == "anon_pool":
        return "Lots of people are trying CollegeCopilot right now. Sign in (free) to keep asking."
    if reason == "free_pool":
        return ("Free questions are taking a short break until midnight Eastern because of high demand. School pages, "
                "lists and compare still work.")
    if plan == "visitor":
        return (f"You've asked {daily} questions today. Create a free account to keep going: it's free, "
                f"takes about a minute, and lets you save schools and build lists.")
    if plan == "free" and reason == "daily":
        pro = question_limits("pro")["daily"]
        return (f"You've used today's {daily} free questions. They come back at midnight Eastern. Pro gives you up to "
                f"{pro} questions a day, more saved schools and longer school lists.")
    if plan == "free":
        return (f"You've used this month's {monthly} free questions; they come back on {back}. Everything else "
                f"(school pages, lists, compare) still works.")
    more = (" For a bigger caseload," + contact + " and we'll help." if plan == "professional"
            else " If you need more for your work," + contact + " and we'll help.")
    if reason == "daily":
        return (f"You've reached today's fair-use limit of {daily} questions, which protects the service for "
                f"everyone. It resets at midnight Eastern.{more}")
    return (f"You've reached this month's fair-use limit of {monthly:,} questions, which protects the service for "
            f"everyone. It resets on {back}.{more}")


# ---------- Priority queue for AI requests ----------

class PriorityGate:
    """At most `slots` holders at once; waiting Pro requests are admitted before Free ones."""

    def __init__(self, slots: int):
        self._slots = slots
        self._busy = 0
        self._waiting: list[tuple[int, int]] = []
        self._order = itertools.count()
        self._cond = threading.Condition()

    @contextmanager
    def turn(self, pro: bool):  # pro: any paid plan
        ticket = (0 if pro else 1, next(self._order))
        with self._cond:
            heapq.heappush(self._waiting, ticket)
            while self._busy >= self._slots or self._waiting[0] != ticket:
                self._cond.wait()
            heapq.heappop(self._waiting)
            self._busy += 1
        try:
            yield
        finally:
            with self._cond:
                self._busy -= 1
                self._cond.notify_all()


ai_gate = PriorityGate(int(os.getenv("AI_CONCURRENCY", "4")))
