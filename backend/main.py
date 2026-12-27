import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit

import anthropic
import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import accounts
import admin_auth
import admin_page
import ai_costs
import analytics
import answer_cache
import app_logs
import billing
import bot_check
import counters
import family_report
import help_page
import federal_oversight  # noqa: F401 (used by school_profile; imported here so tests can patch it)
import field_crypto
import list_health
import moderation
import monitoring
import personal_details
import photos
import plans
import school_seo
import pro_features
import school_list
import school_lookup
import site_feedback
import stripe
import user_data
import workspace
from answering import (  # noqa: F401 (re-exported: tests and evals use main.<name>)
    HISTORY_TURNS,
    MEMORY_CHARS,
    AskResponse,
    _get_client,
    answer_question,
    cannot_answer_response,
    memory_of,
    vague_response,
)
from claude_models import default_model
from database import ensure_planner_role, execute_sql, get_latest_year, restrict_public_api, startup_lock
from guardrails import QUICK_REPLIES, SUPPORT_MESSAGE, VAGUE_MESSAGE, is_crisis, is_vague, schools_named_in  # noqa: F401
from school_profile import compare_schools, school_basics, school_profile, search_schools

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

load_dotenv(BASE_DIR / ".env")
load_dotenv(ROOT_DIR / ".env")


# Optional error alerts (Sentry's free plan is enough): SENTRY_DSN on, personal data scrubbed (backend/monitoring.py).
scrub_sentry_event = monitoring.scrub_event
monitoring.init_sentry()

@asynccontextmanager
async def lifespan(_app: FastAPI):
    with startup_lock():  # several workers start at once: one sets up the tables at a time
        try:
            user_data.ensure_user_tables()
            app_logs.ensure_log_tables()
            photos.ensure_photo_table()
            plans.ensure_plan_tables()
            pro_features.ensure_pro_tables()
            accounts.ensure_account_tables()
            site_feedback.ensure_tables()
            analytics.ensure_tables()
            family_report.ensure_tables()
            ai_costs.ensure_tables()
            answer_cache.ensure_tables()
            workspace.ensure_tables()
            restrict_public_api()
            if not school_lookup.ensure_search_index():
                logger.warning("School name search index is missing (see docs/LAUNCH.md): search works, slower")
        except psycopg2.Error as e:
            logger.error("Could not create user or log tables: %s", e)
        ensure_planner_role()  # after the tables exist, so the app tables are left out of its grants
        field_crypto.check_config(billing.production())  # a malformed key stops startup here, on purpose
        try:
            pro_features.migrate_profile_encryption()
        except psycopg2.Error as e:
            logger.error("Profile encryption migration failed: %s", type(e).__name__)
        try:
            workspace.migrate_encryption()
        except psycopg2.Error as e:
            logger.error("Workspace encryption migration failed: %s", type(e).__name__)
    stop_cleanup = accounts.start_cleanup_thread()  # retention: daily, from startup
    yield
    analytics.flush()  # usage counts still in memory
    if stop_cleanup:
        stop_cleanup.set()


app = FastAPI(title="CollegeCopilot", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")

# The pages and the API share one origin, so cross-site calls are only needed when APP_URL is unset
# (local development). Sign-in uses a bearer token, not cookies.
_app_url = os.getenv("APP_URL", "").rstrip("/")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[_app_url] if _app_url else ["*"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

def _supabase_origin() -> str:
    """The Supabase project origin the browser signs in with (from SUPABASE_URL), for connect-src."""
    match = re.match(r"https?://[\w.-]+(:\d+)?", os.getenv("SUPABASE_URL", "").strip())
    return match.group(0) if match else "https://*.supabase.co"


# Scripts come only from this site (frontend/static, page scripts in static/pages/) and the pinned supabase-js file
# on jsDelivr, which every page loads with a Subresource Integrity hash. No inline scripts, so no 'unsafe-inline' for
# scripts (an injected <script> or onclick= can't run). Styles still allow inline style attributes.
# Stripe Checkout and Google sign-in are full-page redirects, so they need no entries here.
# Cloudflare Turnstile (bot check) needs its one origin in script-src and frame-src, only when it is configured.
SUPABASE_JS_SOURCE = "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/"  # the pinned version's folder only


def content_security_policy(turnstile: bool = False) -> str:
    extra = f" {bot_check.TURNSTILE_ORIGIN}" if turnstile else ""
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' {SUPABASE_JS_SOURCE}{extra}",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: https://upload.wikimedia.org https://thumb.wikimedia.org https://*.googleusercontent.com",
        f"connect-src 'self' {_supabase_origin()}",
        *([f"frame-src{extra}"] if turnstile else []),
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "object-src 'none'",
    ])


CONTENT_SECURITY_POLICY = content_security_policy(bot_check.enabled())

SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# Personal data and admin pages are never kept by the browser cache or a shared proxy.
NO_STORE_PREFIXES = ("/me/", "/admin", "/api/subscription", "/api/create-checkout-session", "/api/billing-portal",
                     "/report/", "/api/feedback")
# Never in search results: personal pages, the admin, shared family reports, the workspace app and raw API data.
NOINDEX_PREFIXES = ("/me/", "/admin", "/report/", "/workspace", "/api/", "/config")
# /static files: a URL with ?v=<content hash> (added by _page_html) never changes, so browsers keep it for a year;
# a bare URL (from a script or stylesheet) is re-checked after 10 minutes.
STATIC_CACHE_VERSIONED = "public, max-age=31536000, immutable"
STATIC_CACHE_BARE = "public, max-age=600"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    path = request.url.path
    if path.startswith(NO_STORE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"
    if path.startswith(NOINDEX_PREFIXES):
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    if path.startswith("/static/") and response.status_code in (200, 304):
        versioned = "v" in parse_qs(request.url.query)
        response.headers["Cache-Control"] = STATIC_CACHE_VERSIONED if versioned else STATIC_CACHE_BARE
    if request.headers.get("x-forwarded-proto") == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


# One copy of the site for search engines: with CANONICAL_HOST_REDIRECT=1 and APP_URL on the custom domain, a GET
# to any other host (e.g. collegecopilot.onrender.com) gets a 301 to the same path on APP_URL. Health checks and
# Stripe webhooks are left alone so monitors and Stripe keep working. Off by default (turn on once the domain is live).
REDIRECT_SKIP_PREFIXES = ("/health", "/api/webhook", "/stripe/webhook")


def canonical_host() -> str | None:
    if os.getenv("CANONICAL_HOST_REDIRECT", "").strip().lower() not in ("1", "true", "yes", "on") or not _app_url:
        return None
    return urlsplit(_app_url).hostname


@app.middleware("http")
async def redirect_to_canonical_host(request: Request, call_next):
    host = canonical_host()
    if (host and request.method in ("GET", "HEAD") and not request.url.path.startswith(REDIRECT_SKIP_PREFIXES)
            and request.headers.get("host", "").split(":")[0].lower() != host.lower()):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(_app_url + request.url.path + query, status_code=301)
    return await call_next(request)


class RateLimiter:
    """At most `limit` requests per key in any `window`-second span.

    Counted in counters.get_store(): shared by every worker through Redis when REDIS_URL is set, else in
    this process's memory. Pass `store` to use a private store (tests).
    """

    def __init__(self, limit: int, window: float = 60.0, store: counters.CounterStore | None = None):
        self.limit = limit
        self.window = window
        self._store = store

    @property
    def store(self) -> counters.CounterStore:
        return self._store or counters.get_store()

    def allow(self, key: str, limit: int | None = None) -> bool:
        limit = self.limit if limit is None else limit
        # The window is part of the key, so limiters with different windows never share counts.
        return self.store.allow(f"w{self.window:g}:{key}", limit, self.window)

    def clear(self) -> None:
        self.store.clear()


rate_limiter = RateLimiter(int(os.getenv("RATE_LIMIT_PER_MINUTE", "20")))
RATE_LIMIT_MESSAGE = "You're going a little fast. Please wait a minute and try again."


def _ip_key(http: Request) -> str:
    """The visitor's IP as a salted hash, for rate-limit keys (Redis never holds raw IP addresses)."""
    return plans.visitor_id(_client_ip(http)).removeprefix("anon:")


def _rate_limit(http: Request, group: str, scale: int = 1) -> None:
    """429 when this visitor's IP has made too many requests to this group of endpoints in the last minute.

    The key is only the endpoint group and the hashed IP: never anything from the request body."""
    if not rate_limiter.allow(f"{group}:{_ip_key(http)}", rate_limiter.limit * scale):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MESSAGE)


_PROCESS_SECRET = secrets.token_hex(32)


def vote_token(log_id: int) -> str:
    """Proof that a thumbs up/down is for an answer this server gave (sent back to /feedback)."""
    secret = os.getenv("FEEDBACK_SECRET") or os.getenv("USAGE_SALT") or _PROCESS_SECRET
    return hmac.new(secret.encode(), str(log_id).encode(), hashlib.sha256).hexdigest()


def _with_log(response: AskResponse, log_id: int | None) -> AskResponse:
    response.log_id = log_id
    response.vote_token = vote_token(log_id) if log_id is not None else None
    return response


class Turn(BaseModel):
    question: str = Field(max_length=500)
    answer: str = Field(max_length=800)  # the "memory" text returned with that answer


class HumanCheckRequest(BaseModel):
    token: str = Field(max_length=2048)


class AskRequest(BaseModel):
    question: str = Field(max_length=500)
    history: list[Turn] = Field(default=[], max_length=10)  # this chat's earlier turns, oldest first


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    """For Render's health check and uptime monitors: 503 when the database can't be reached."""
    try:
        result = execute_sql(
            "SELECT COUNT(*) AS total FROM schools WHERE year = %s", (get_latest_year(),)
        )
        total = result[0]["total"] if result else 0
    except Exception as e:
        logger.error("Health check: database unavailable: %s", e)
        return Response('{"status": "database unavailable"}', status_code=503, media_type="application/json")
    return {"status": "healthy", "schools_in_database": total}


@app.api_route("/health/deep", methods=["GET", "HEAD"])
def health_deep(http: Request):
    """For uptime monitors: database, the planner's read-only role and Redis (when REDIS_URL is set).

    Answers only "ok" / "failed" / "off" per check: no error text, versions, counts or host names."""
    _rate_limit(http, "health")
    checks: dict[str, str] = {}
    try:
        execute_sql("SELECT 1 AS ok")
        checks["database"] = "ok"
    except Exception as e:
        logger.error("Deep health: database failed: %s", type(e).__name__)
        checks["database"] = "failed"
    if checks["database"] == "ok":
        try:  # the role every AI question runs as (SET ROLE planner_ro + SELECT on the college data)
            from database import backend, planner_role_ready, run_readonly_query
            ready = planner_role_ready() if backend() == "postgres" else True
            run_readonly_query("SELECT id FROM schools LIMIT 1", max_rows=1)
            checks["planner_role"] = "ok" if ready else "failed"
        except Exception as e:
            logger.error("Deep health: planner role failed: %s", type(e).__name__)
            checks["planner_role"] = "failed"
    else:
        checks["planner_role"] = "failed"
    store = counters.get_store()
    checks["redis"] = ("ok" if store.ping() else "failed") if hasattr(store, "ping") else "off"
    healthy = all(v in ("ok", "off") for v in checks.values())
    body = {"status": "healthy" if healthy else "unhealthy", "checks": checks}
    return Response(json.dumps(body), status_code=200 if healthy else 503, media_type="application/json",
                    headers={"Cache-Control": "no-store"})


def _log(question: str, sql: str | None, answer: str, started: float, kind: str, ai: dict | None = None) -> int | None:
    """Log a question (with its AI tokens and cost when it used the AI); logging problems never break the answer."""
    try:
        return app_logs.log_query(question, sql, answer, round((time.monotonic() - started) * 1000), kind, ai)
    except psycopg2.Error as e:
        logger.error("Could not log query: %s", e)
        return None


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value.lstrip("-").isdigit() else default


def _optional_user_id(authorization: str | None) -> str | None:
    """The signed-in user's id, or None for visitors and expired sessions."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        return None
    try:
        user = user_data.get_user(token)
    except user_data.AuthError:
        return None
    if not age_confirmed(user):
        return None  # treated as signed out until they answer the age question
    accounts.record_activity(user["id"])
    accounts.note_age_group(user["id"], user.get("user_metadata"))
    return user["id"]


AGE_CHECK_MESSAGE = "Please confirm your age to keep using your account."


def age_confirmed(user: dict) -> bool:
    """The account answered the sign-up age question with 13 or older (stored in Supabase user metadata).

    The browser writes this metadata, so it is a record of the user's answer, not proof of age."""
    meta = user.get("user_metadata") or {}
    return bool(meta.get("age_confirmed_at")) and meta.get("age_group") != "under_13"


def _client_ip(http: Request) -> str | None:
    """The visitor's IP, for the signed-out daily limit.

    Set CLIENT_IP_HEADER to a header your host's edge proxy overwrites (on Render, which sits behind
    Cloudflare: cf-connecting-ip). X-Forwarded-For is a fallback only: a visitor can send their own,
    and some proxies append to it instead of replacing it.
    """
    trusted = (os.getenv("CLIENT_IP_HEADER") or "").strip()
    if trusted and http.headers.get(trusted):
        return http.headers[trusted].split(",")[0].strip()
    if trusted and billing.production():
        _warn_once("client-ip", "CLIENT_IP_HEADER (%s) is missing from a request; falling back to "
                                "X-Forwarded-For. Check the host's proxy settings.", trusted)
    # The left end of X-Forwarded-For is whatever the visitor sent; each proxy appends the address it saw, so
    # the trustworthy entry is TRUSTED_PROXY_HOPS from the right (1: the address our own proxy saw).
    # (request.client.host can't be used either: uvicorn runs with forwarded_allow_ips="*", which copies the
    # left end into it.)
    forwarded = [h.strip() for h in (http.headers.get("x-forwarded-for") or "").split(",") if h.strip()]
    if forwarded:
        hops = max(1, _env_int("TRUSTED_PROXY_HOPS", 1))
        return forwarded[-hops] if len(forwarded) >= hops else forwarded[0]
    return http.client.host if http.client else None


_warned: set[str] = set()


def _warn_once(key: str, message: str, *args) -> None:
    if key not in _warned:
        _warned.add(key)
        logger.warning(message, *args)


# AI questions per minute: per account (default 6) and per IP address (6 for visitors, 30 when signed in, since a
# whole school can share one address). Counted in Redis when REDIS_URL is set. 0 turns a limit off.
def _ai_burst_ok(http: Request, user_id: str | None) -> bool:
    per_account = _env_int("AI_BURST_PER_MINUTE", 6)
    per_ip = _env_int("AI_BURST_PER_MINUTE_IP", 30) if user_id else per_account
    ok_ip = per_ip <= 0 or rate_limiter.allow(f"ai-burst:ip:{_ip_key(http)}", per_ip)
    ok_user = per_account <= 0 or not user_id or rate_limiter.allow(f"ai-burst:user:{user_id}", per_account)
    return ok_ip and ok_user


def _usage(plan: str, signed_in: bool, used: int, month_used: int | None = None) -> dict:
    limits = plans.question_limits(plan)
    return {"used": used, "limit": limits["daily"], "month_used": month_used, "month_limit": limits["monthly"],
            "plan": plan, "signed_in": signed_in, "resets_at": plans.next_daily_reset().isoformat()}


# usage.reason the chat page reads: its own limit ("daily"/"monthly") or something site-wide ("busy", "burst",
# "paused"), which isn't about anything the person did.
_REASON_SHOWN = {"anon_pool": "busy", "free_pool": "busy"}


def _limit_response(question: str, reason: str, plan: str, usage: dict, started: float) -> AskResponse:
    message = plans.limit_message(reason, plan, support_email=os.getenv("SUPPORT_EMAIL") or None)
    usage["reason"] = _REASON_SHOWN.get(reason, reason)
    if reason in ("daily", "monthly") and plan in ("visitor", "free"):
        usage["upgrade"] = "signup" if plan == "visitor" else "pro"
    response = AskResponse(question=question, kind="limit", response=message, usage=usage)
    return _with_log(response, _log(question, None, message, started, "limit", {"plan": plan}))


def _personal_list_response(question: str, removed: bool) -> AskResponse:
    """Questions about one student's chances: point to the list builder, with factual questions they can ask."""
    names = []
    try:
        names = [s["name"] for s in school_basics(schools_named_in(question)[:2])]
    except Exception as e:  # suggestions are a nicety; never fail the reply
        logger.info("No school suggestions: %s", type(e).__name__)
    suggestions = [q for name in names for q in (
        f"What SAT and ACT scores do admitted students at {name} have?", f"What is the acceptance rate at {name}?")]
    suggestions = suggestions[:3] or ["Which colleges in Ohio are test-optional?",
                                      "Compare acceptance rates at UCLA and UC Berkeley"]
    text = personal_details.LIST_BUILDER_MESSAGE + (" " + personal_details.REMOVED_NOTE if removed else "")
    return AskResponse(question=question, kind="clarify", response=text, link=personal_details.LIST_BUILDER_LINK,
                       quick_replies=[{"label": s, "question": s} for s in suggestions])


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, http: Request, authorization: str | None = Header(default=None),
        x_human_pass: str | None = Header(default=None)):
    _rate_limit(http, "ask")
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Type a question first.")

    # Questions are not written to the server log (they go to query_logs, scrubbed, kept 90 days).
    started = time.monotonic()
    if is_vague(question):  # answered without the AI, so it doesn't count toward the daily limit
        response = _with_log(vague_response(question), _log(question, None, VAGUE_MESSAGE, started, "clarify"))
        response.memory = response.response
        return response
    if is_crisis(question):  # crisis resources, without the AI or the daily limit; the text isn't stored
        _log("[support message]", None, "[support message]", started, "support")
        return AskResponse(question=question, kind="support", response=SUPPORT_MESSAGE)

    # Personal details (names, emails, phones, addresses, birth dates) never reach the AI or the logs.
    cleaned, removed = personal_details.remove_identifiers(question)
    if personal_details.asks_for_personal_list(cleaned):
        response = _personal_list_response(cleaned, removed)
        _log(cleaned, None, response.response, started, "personal")
        response.memory = response.response
        return response
    asked = personal_details.without_placeholders(cleaned) if removed else question
    if removed and (not asked or is_vague(asked) or personal_details.asks_nothing(asked)):
        response = AskResponse(question=question, kind="clarify", quick_replies=QUICK_REPLIES,
                               response=f"{personal_details.REMOVED_NOTE} {VAGUE_MESSAGE}")
        _log(cleaned, None, response.response, started, "clarify")
        return response

    user_id = _optional_user_id(authorization)
    plan = plans.plan_name(user_id)
    paid = plan in plans.PAID_PLANS
    usage_key = user_id or plans.visitor_id(_client_ip(http))

    # Bot check for signed-out visitors (Cloudflare Turnstile, only when configured).
    if not user_id and bot_check.enabled() and not bot_check.pass_valid(x_human_pass, usage_key):
        raise HTTPException(status_code=403, detail="verify_human")

    # A common public question already answered today: no AI, and it doesn't count toward any limit.
    history = request.history[-HISTORY_TURNS:]
    cacheable = not removed and answer_cache.cacheable(question, history)
    if cacheable and (hit := answer_cache.get(question)):
        response = AskResponse(**{**hit["response"], "question": question})
        text = " ".join([response.response, *response.notes])
        _with_log(response, _log(question, response.source, text, started, response.kind,
                                 {"plan": plan, "cached": True, "cost_usd": 0}))
        ai_costs.record(usage_key, plan, 0.0, cached=True)
        response.usage = _usage(plan, bool(user_id), plans.questions_today(usage_key))
        response.memory = hit.get("memory")
        return response

    if not _ai_burst_ok(http, user_id):
        return _limit_response(question, "burst", plan, _usage(plan, bool(user_id), 0), started)
    if ai_costs.spending_paused():  # the site-wide daily AI spend hard stop (AI_SPEND_DAILY_LIMIT_USD)
        return _limit_response(question, "paused", plan, _usage(plan, bool(user_id), 0), started)

    quota = plans.consume_quota(usage_key, plan)
    usage = _usage(plan, bool(user_id), quota.used_today, quota.used_month if plan != "visitor" else None)
    if not quota.allowed:
        return _limit_response(question, quota.reason, plan, usage, started)
    # Free questions share site-wide pools (visitors a smaller one), so no one can use up everyone's.
    pools: list[str] = []
    refused = None
    if not paid:
        if not user_id:
            if not plans.consume_anon_budget():
                refused = "anon_pool"
            elif plans.ANON_QUESTIONS_DAILY_CAP > 0:
                pools.append(plans.GLOBAL_ANON_KEY)
        if not refused:
            if not plans.consume_free_budget():
                refused = "free_pool"
            elif plans.FREE_QUESTIONS_DAILY_CAP > 0:
                pools.append(plans.GLOBAL_FREE_KEY)
    if refused:
        for key in pools:
            plans.refund_question(key)
        plans.refund_quota(usage_key, plan)
        usage["used"] = max(quota.used_today - 1, 0)
        return _limit_response(question, refused, plan, usage, started)

    def give_back() -> None:  # the AI failed: the question doesn't count
        plans.refund_quota(usage_key, plan)
        for key in pools:
            plans.refund_question(key)

    stats: dict = {}
    try:
        with plans.ai_gate.turn(paid):  # paid plans are answered first when the AI is busy
            turns = [t.model_dump() for t in history]
            response, rows, sql = answer_question(asked, turns, stats)
    except psycopg2.Error as e:
        logger.error("Database error: %s", type(e).__name__)
        give_back()
        _log(asked, None, f"Database error: {type(e).__name__}", started, "error")
        raise HTTPException(status_code=500, detail="Database error while answering the question")
    except anthropic.APIError as e:
        logger.error("Claude API error: %s", type(e).__name__)
        give_back()
        _log(asked, None, f"Claude API error: {type(e).__name__}", started, "error")
        raise HTTPException(status_code=502, detail="We couldn't get an answer just now. Please try again in a moment.")

    tokens = ai_costs.merge_usage(stats.get("plan_usage"), stats.get("usage"))
    model = stats.get("model") or default_model()
    cost = ai_costs.cost_usd(tokens, model)
    ai_costs.record(usage_key, plan, cost)
    if removed:
        response.question = question
        response.notes = [personal_details.REMOVED_NOTE, *response.notes]
    text = " ".join([response.response, *response.notes])
    _with_log(response, _log(asked, sql, text, started, response.kind,
                             {"model": model, "usage": tokens, "cost_usd": cost, "plan": plan}))
    analytics.count("question_asked", "/chat")
    response.memory = memory_of(response, rows)
    if cacheable:
        answer_cache.put(question, response.model_dump(), response.memory)
    response.usage = usage
    return response


@app.post("/api/verify-human")
def verify_human(request: HumanCheckRequest, http: Request):
    """Check a Cloudflare Turnstile token and return a short-lived pass for signed-out questions (bot_check.py)."""
    _rate_limit(http, "verify-human")
    if not bot_check.enabled():
        return {"pass": None, "enabled": False}
    if not bot_check.verify_token(request.token):
        raise HTTPException(status_code=403, detail="We couldn't confirm the check. Please try again.")
    return {"pass": bot_check.make_pass(plans.visitor_id(_client_ip(http))), "enabled": True,
            "hours": bot_check.pass_hours()}


class FeedbackRequest(BaseModel):
    log_id: int
    rating: str  # "up" or "down"
    vote_token: str = Field(default="", max_length=128)  # returned with the answer by /ask


@app.post("/feedback")
def feedback(request: FeedbackRequest, http: Request):
    _rate_limit(http, "feedback")
    if request.rating not in ("up", "down"):
        raise HTTPException(status_code=400, detail="rating must be 'up' or 'down'")
    if not hmac.compare_digest(request.vote_token.encode(), vote_token(request.log_id).encode()):
        raise HTTPException(status_code=403, detail="This answer can't be rated")
    if not app_logs.save_feedback(request.log_id, request.rating):
        raise HTTPException(status_code=404, detail="Answer not found")
    return {"saved": True}


# ---------- Product feedback and usage counts ----------

SITE_FEEDBACK_PER_MINUTE = 5
SITE_FEEDBACK_PER_DAY = 30  # per visitor (hashed IP) or account
UNDER_13_MESSAGE = ("Thanks for wanting to help. We can't take feedback from anyone under 13, so nothing was "
                    "sent. A parent or teacher can send it for you.")


class SiteFeedbackRequest(BaseModel):
    kind: Literal["general", "decide"] = "general"
    page: str = Field(default="", max_length=300)
    trying: str | None = Field(default=None, max_length=site_feedback.TEXT_MAX)
    happened: str | None = Field(default=None, max_length=site_feedback.TEXT_MAX)
    rating: int | None = Field(default=None, ge=1, le=5)
    helped: bool | None = None
    email: str | None = Field(default=None, max_length=254)
    age_group: Literal["under_13", "13_17", "18_plus"] | None = None  # asked of visitors who aren't signed in
    log_id: int | None = None  # the answer a "did this help you decide?" reply is about
    vote_token: str = Field(default="", max_length=128)
    website: str = Field(default="", max_length=200)  # honeypot: people never see or fill this field


def _school_from_page(page: str) -> int | None:
    match = re.match(r"^/school/(\d{1,9})(?:[/?#]|$)", page or "")
    return int(match.group(1)) if match else None


@app.post("/api/feedback")
def site_feedback_api(request: SiteFeedbackRequest, http: Request, authorization: str | None = Header(default=None)):
    """Feedback from the Feedback button and the "did this answer help you decide?" question.

    Stored without an account id or IP address (docs/SECURITY.md). Email only from signed-in users or visitors
    who say they are 18+; nothing at all from visitors who say they are under 13.
    """
    if not _same_origin(http):
        raise HTTPException(status_code=403, detail="Feedback must be sent from CollegeCopilot.")
    if not rate_limiter.allow(f"site-feedback:{_ip_key(http)}", SITE_FEEDBACK_PER_MINUTE):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MESSAGE)
    user_id = _optional_user_id(authorization)
    if not user_id and request.age_group == "under_13":
        return {"saved": False, "message": UNDER_13_MESSAGE}
    if request.website.strip():
        return {"saved": True}  # a bot filled the hidden field: say thanks, keep nothing
    trying, happened = site_feedback.clean_text(request.trying), site_feedback.clean_text(request.happened)
    if request.kind == "general":
        if not user_id and request.age_group is None:
            raise HTTPException(status_code=400, detail="Please tell us your age group.")
        if not (trying or happened or request.rating):
            raise HTTPException(status_code=400, detail="Tell us what you were trying to do or what happened.")
    elif request.helped is None:
        raise HTTPException(status_code=400, detail="Choose yes or no.")
    email = (request.email or "").strip() or None
    if email:
        if not (user_id or request.age_group == "18_plus"):
            email = None  # only signed-in users and adults can leave an address
        elif not site_feedback.valid_email(email):
            raise HTTPException(status_code=400,
                                detail="Enter an email address like name@example.com, or leave it empty.")
    log_id = None
    if request.kind == "decide" and request.log_id is not None:
        if not hmac.compare_digest(request.vote_token.encode(), vote_token(request.log_id).encode()):
            raise HTTPException(status_code=403, detail="This answer can't be rated")
        log_id = request.log_id
    allowed, _ = plans.consume_question(f"feedback:{user_id or _ip_key(http)}", SITE_FEEDBACK_PER_DAY)
    if not allowed:
        raise HTTPException(status_code=429, detail="Thanks for all your feedback today. Please send more tomorrow.")
    page = analytics.page_group(request.page)
    try:
        site_feedback.save(
            request.kind, page, school_id=_school_from_page(request.page) if page == "/school" else None,
            trying=trying if request.kind == "general" else None,
            happened=happened if request.kind == "general" else None,
            rating=request.rating if request.kind == "general" else None,
            helped=request.helped if request.kind == "decide" else None,
            email=email if request.kind == "general" else None, signed_in=bool(user_id), query_log_id=log_id)
    except psycopg2.Error as e:
        logger.error("Could not save feedback: %s", type(e).__name__)
        raise HTTPException(status_code=500, detail="We couldn't save your feedback. Please try again.")
    analytics.count("feedback_sent", page)
    return {"saved": True}


class PageViewRequest(BaseModel):
    page: str = Field(default="", max_length=300)


@app.post("/api/pv")
def page_view(request: PageViewRequest, http: Request):
    """Count a page view for its page group (no cookies, ids or IP addresses are kept)."""
    if rate_limiter.allow(f"pv:{_ip_key(http)}", 60):
        analytics.count("page_view", analytics.page_group(request.page))
    return Response(status_code=204)


def _admin_session(http: Request) -> str | None:
    value = http.cookies.get(admin_auth.COOKIE)
    return value if admin_auth.session_valid(value) else None


def _admin_access(http: Request, authorization: str | None) -> tuple[bool, str | None]:
    """(allowed, session cookie). See backend/admin_auth.py. Tokens in the URL are never accepted."""
    if authorization and authorization.startswith("Bearer "):
        return admin_auth.token_matches(authorization.removeprefix("Bearer ").strip()), None
    if admin_auth.admin_token():
        session = _admin_session(http)
        return session is not None, session
    return _is_local_request(http), None  # no ADMIN_TOKEN: only on this computer


def _same_origin(http: Request) -> bool:
    """Browsers send Origin on form posts; a post from another site is refused."""
    origin = http.headers.get("origin")
    if not origin or origin == "null":
        return origin is None
    allowed = {f"{http.url.scheme}://{http.headers.get('host', http.url.netloc)}"}
    if _app_url:
        allowed.add(_app_url)
    return origin.rstrip("/") in allowed


async def _check_admin_post(http: Request, authorization: str | None) -> None:
    """Admin actions: Bearer token, or a browser session plus its CSRF token from the form."""
    allowed, session = _admin_access(http, authorization)
    if not allowed:
        raise HTTPException(status_code=401, detail="Admin sign-in required")
    if authorization and authorization.startswith("Bearer "):
        return
    form = parse_qs((await http.body()).decode("utf-8", "replace"))
    if not _same_origin(http) or not admin_auth.csrf_valid(session, (form.get("csrf") or [None])[0]):
        raise HTTPException(status_code=403, detail="This form expired. Reload the admin page and try again.")


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin", response_class=HTMLResponse)
def admin(http: Request, authorization: str | None = Header(default=None)):
    """Usage dashboard, or the admin sign-in form (see backend/admin_auth.py)."""
    allowed, session = _admin_access(http, authorization)
    if not allowed:
        return _no_store(HTMLResponse(admin_page.login_page(), status_code=401))
    stats = app_logs.admin_stats()
    try:
        stats["reviews"] = user_data.reviews_for_moderation()
        stats["deletion_requests"] = accounts.pending_deletion_requests()
    except psycopg2.Error as e:
        logger.error("Moderation lists unavailable: %s", e)
    stats.update(_admin_feedback(http))
    try:
        stats["plan_interest"] = plans.interest_counts()
        stats["founding"] = {"claimed": plans.founding_claimed(), "limit": plans.FOUNDING_LIMIT}
    except psycopg2.Error as e:
        logger.error("Plan interest counts unavailable: %s", type(e).__name__)
    try:
        stats["costs"] = ai_costs.admin_summary()
        stats["costs"]["cache"] = answer_cache.stats()
        stats["costs"]["cache_enabled"] = answer_cache.enabled()
    except psycopg2.Error as e:
        logger.error("Cost dashboard unavailable: %s", type(e).__name__)
    signed_in = session is not None
    return _no_store(HTMLResponse(admin_page.render(stats, admin_auth.csrf_token(session), signed_in)))


def _admin_feedback(http: Request) -> dict:
    """Product feedback (with the page/kind/date filters from the URL) and usage counts for /admin."""
    filters = site_feedback.filters_from(dict(http.query_params))
    found: dict = {"feedback_filters": filters, "usage": analytics.summary()}
    try:
        found["site_feedback"] = site_feedback.rows(filters)
        found["site_feedback_stats"] = site_feedback.stats(filters)
        found["feedback_pages"] = site_feedback.pages()
    except psycopg2.Error as e:
        logger.error("Feedback list unavailable: %s", type(e).__name__)
    return found


@app.get("/admin/feedback.csv")
def admin_feedback_csv(http: Request, authorization: str | None = Header(default=None)):
    """The feedback list as a spreadsheet, with the same filters as the admin page."""
    allowed, _ = _admin_access(http, authorization)
    if not allowed:
        raise HTTPException(status_code=401, detail="Admin sign-in required")
    found = site_feedback.rows(site_feedback.filters_from(dict(http.query_params)), limit=10_000)
    return _no_store(Response(site_feedback.to_csv(found), media_type="text/csv",
                              headers={"Content-Disposition": 'attachment; filename="collegecopilot-feedback.csv"'}))


@app.post("/admin/login")
async def admin_login(http: Request):
    """Check ADMIN_TOKEN from the sign-in form (request body, never the URL) and start a session."""
    if not admin_auth.admin_token():
        return _no_store(RedirectResponse("/admin", status_code=303))
    if not rate_limiter.allow(f"admin-login:{_ip_key(http)}", admin_auth.LOGIN_ATTEMPTS_PER_MINUTE):
        return _no_store(HTMLResponse(admin_page.login_page(RATE_LIMIT_MESSAGE), status_code=429))
    form = parse_qs((await http.body()).decode("utf-8", "replace"))
    if not _same_origin(http) or not admin_auth.token_matches((form.get("token") or [None])[0]):
        logger.warning("Failed admin sign-in")
        return _no_store(HTMLResponse(admin_page.login_page("That admin token isn't right."), status_code=401))
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(admin_auth.COOKIE, admin_auth.new_session(), max_age=admin_auth.SESSION_SECONDS,
                        path=admin_auth.COOKIE_PATH, httponly=True, samesite="strict", secure=_is_https(http))
    return _no_store(response)


@app.post("/admin/logout")
async def admin_logout(http: Request, authorization: str | None = Header(default=None)):
    await _check_admin_post(http, authorization)
    response = RedirectResponse("/admin", status_code=303)
    response.delete_cookie(admin_auth.COOKIE, path=admin_auth.COOKIE_PATH, httponly=True, samesite="strict",
                           secure=_is_https(http))
    return _no_store(response)


def _is_https(http: Request) -> bool:
    return http.url.scheme == "https" or http.headers.get("x-forwarded-proto") == "https" \
        or _app_url.startswith("https://")


def _back_to_admin() -> RedirectResponse:
    return _no_store(RedirectResponse("/admin", status_code=303))


@app.post("/admin/reviews/{review_id}")
async def moderate_review(review_id: int, http: Request, status: str = Query(...),
                          authorization: str | None = Header(default=None)):
    """Approve (published) or hide a review from the admin page."""
    await _check_admin_post(http, authorization)
    if status not in ("published", "hidden"):
        raise HTTPException(status_code=400, detail="status must be published or hidden")
    if not await run_in_threadpool(user_data.set_review_status, review_id, status):
        raise HTTPException(status_code=404, detail="Review not found")
    return _back_to_admin()


@app.post("/admin/deletion-requests/{user_id}")
async def resolve_deletion_request(user_id: str, http: Request, authorization: str | None = Header(default=None)):
    """Mark a manual account deletion as done (after deleting the user in Supabase)."""
    await _check_admin_post(http, authorization)
    await run_in_threadpool(accounts.resolve_deletion_request, user_id)
    return _back_to_admin()


@app.post("/admin/answer-cache/clear")
async def clear_answer_cache(http: Request, authorization: str | None = Header(default=None)):
    """Forget every cached answer (e.g. after fixing data by hand)."""
    await _check_admin_post(http, authorization)
    cleared = await run_in_threadpool(answer_cache.clear)
    logger.info("Answer cache cleared: %d entries", cleared)
    return _back_to_admin()


def _is_local_request(http: Request) -> bool:
    host = http.client.host if http.client else ""
    proxied = any(h in http.headers for h in ("x-forwarded-for", "cf-connecting-ip", "x-real-ip"))
    return not proxied and host in {"127.0.0.1", "::1", "localhost", "testclient"}


class NoteRequest(BaseModel):
    note_text: str


def _user_id(authorization: str | None, check_age: bool = True) -> str:
    """The signed-in user's id; 401 without a valid session, 403 until the account has confirmed it is 13+."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    try:
        user = user_data.get_user(token)
    except user_data.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))
    confirmed = age_confirmed(user)
    if check_age and not confirmed:
        raise HTTPException(status_code=403, detail={"message": AGE_CHECK_MESSAGE, "age_check": True})
    if confirmed:  # nothing is written about an account before it has answered the age question
        accounts.record_activity(user["id"])
        accounts.note_age_group(user["id"], user.get("user_metadata"))
    return user["id"]


def _note_text(request: NoteRequest) -> str:
    text = request.note_text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write something before saving the note.")
    if len(text) > 5000:
        raise HTTPException(status_code=400, detail="Notes can be up to 5,000 characters.")
    return text


@app.get("/config")
def config():
    """Public Supabase settings for the browser (the anon key is meant to be public), and the bot check's
    public site key when Turnstile is on."""
    return {"supabase": user_data.supabase_config(), "turnstile": bot_check.public_config()}


@app.get("/me/favorites")
def my_favorites(authorization: str | None = Header(default=None)):
    user_id = _user_id(authorization)
    return {"favorites": user_data.list_favorites(user_id)}


@app.get("/me/favorite-ids")
def my_favorite_ids(authorization: str | None = Header(default=None)):
    return {"ids": user_data.list_favorite_ids(_user_id(authorization))}


@app.put("/me/favorites/{unitid}")
def save_favorite(unitid: int, authorization: str | None = Header(default=None)):
    user_id = _user_id(authorization)
    if not execute_sql("SELECT 1 FROM schools WHERE id = %s LIMIT 1", (unitid,)):
        raise HTTPException(status_code=404, detail="School not found")
    saved = user_data.list_favorite_ids(user_id)
    if unitid not in saved and len(saved) >= plans.FREE_SAVED_SCHOOLS and not plans.is_pro(user_id):
        _upgrade_required(f"Free accounts can save up to {plans.FREE_SAVED_SCHOOLS} schools. "
                          "Upgrade to Pro to save as many as you like.")
    user_data.add_favorite(user_id, unitid)
    analytics.count("school_saved")
    return {"saved": True}


@app.delete("/me/favorites/{unitid}")
def unsave_favorite(unitid: int, authorization: str | None = Header(default=None)):
    user_data.remove_favorite(_user_id(authorization), unitid)
    return {"saved": False}


@app.post("/me/favorites/{unitid}/notes")
def create_note(unitid: int, request: NoteRequest, authorization: str | None = Header(default=None)):
    user_id = _user_id(authorization)
    if unitid not in user_data.list_favorite_ids(user_id):
        raise HTTPException(status_code=400, detail="Save the school before adding notes")
    return user_data.add_note(user_id, unitid, _note_text(request))


@app.put("/me/notes/{note_id}")
def edit_note(note_id: int, request: NoteRequest, authorization: str | None = Header(default=None)):
    note = user_data.update_note(_user_id(authorization), note_id, _note_text(request))
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@app.delete("/me/notes/{note_id}")
def remove_note(note_id: int, authorization: str | None = Header(default=None)):
    if not user_data.delete_note(_user_id(authorization), note_id):
        raise HTTPException(status_code=404, detail="Note not found")
    return {"deleted": True}


class ReviewRequest(BaseModel):
    rating: int
    review_text: str = ""


@app.get("/api/school/{unitid}")
def school_api(unitid: int, http: Request, authorization: str | None = Header(default=None)):
    _rate_limit(http, "school")
    pro = plans.is_pro(_optional_user_id(authorization))
    profile = school_profile(unitid, review_limit=50 if pro else plans.FREE_VISIBLE_REVIEWS)
    if not profile:
        raise HTTPException(status_code=404, detail="School not found")
    profile["reviews"]["locked"] = 0 if pro else max(0, profile["reviews"]["count"] - plans.FREE_VISIBLE_REVIEWS)
    scorecard = next((d["year"] for d in profile.get("data_years") or []
                      if d.get("source") == "College Scorecard"), None)
    profile["summary"] = school_seo.summary({**profile, "scorecard_year": scorecard})
    return profile


@app.get("/api/schools/search")
def school_search(http: Request, q: str = Query(default="", max_length=100)):
    _rate_limit(http, "search", scale=3)  # the compare page searches as the visitor types
    return {"schools": search_schools(q)}


@app.get("/api/schools/basic")
def schools_basic(http: Request, ids: str = Query(..., max_length=200)):
    _rate_limit(http, "search", scale=3)
    try:
        school_ids = [int(i) for i in ids.split(",") if i.strip()][:10]
    except ValueError:
        raise HTTPException(status_code=400, detail="ids must be numbers")
    return {"schools": [{k: s[k] for k in ("id", "name", "city", "state", "type", "url")}
                        for s in school_basics(school_ids)]}


@app.get("/api/compare")
def compare_api(http: Request, ids: str = Query(..., description="2-3 comma-separated UNITIDs (up to 10 on Pro)"),
                authorization: str | None = Header(default=None)):
    _rate_limit(http, "compare")
    try:
        school_ids = list(dict.fromkeys(int(i) for i in ids.split(",") if i.strip()))
    except ValueError:
        raise HTTPException(status_code=400, detail="ids must be numbers")
    if len(school_ids) > plans.FREE_COMPARE_SCHOOLS and len(school_ids) <= plans.PRO_COMPARE_SCHOOLS \
            and not plans.is_pro(_optional_user_id(authorization)):
        _upgrade_required(f"Free accounts compare up to {plans.FREE_COMPARE_SCHOOLS} schools. "
                          f"Upgrade to Pro to compare up to {plans.PRO_COMPARE_SCHOOLS}.")
    if not 2 <= len(school_ids) <= plans.PRO_COMPARE_SCHOOLS:
        raise HTTPException(status_code=400, detail=f"Pick 2 to {plans.PRO_COMPARE_SCHOOLS} schools to compare")
    result = compare_schools(school_ids)
    if len(result["schools"]) != len(school_ids):
        raise HTTPException(status_code=404, detail="School not found")
    analytics.count("compare_used", "/compare")
    return result


@app.get("/me/reviews/{unitid}")
def get_my_review(unitid: int, authorization: str | None = Header(default=None)):
    return {"review": user_data.my_review(_user_id(authorization), unitid)}


REVIEWS_PER_DAY = 10  # new or edited reviews per user


@app.put("/me/reviews/{unitid}")
def put_my_review(unitid: int, request: ReviewRequest, http: Request,
                  authorization: str | None = Header(default=None)):
    _rate_limit(http, "reviews")
    user_id = _user_id(authorization)
    if not 1 <= request.rating <= 5:
        raise HTTPException(status_code=400, detail="Choose 1 to 5 stars.")
    text = request.review_text.strip()
    if len(text) > user_data.REVIEW_TEXT_MAX:
        raise HTTPException(status_code=400, detail="Reviews can be up to 2,000 characters.")
    error, status = moderation.check_review(text)
    if error:
        raise HTTPException(status_code=400, detail=error)
    if not school_basics([unitid]):
        raise HTTPException(status_code=404, detail="School not found")
    allowed, _ = plans.consume_question(accounts.review_usage_key(user_id), REVIEWS_PER_DAY)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"You can post or edit up to {REVIEWS_PER_DAY} reviews a day. "
                                                    "Please try again tomorrow.")
    return {"review": user_data.save_review(user_id, unitid, request.rating, text, status)}


@app.post("/api/reviews/{review_id}/report")
def report_review(review_id: int, http: Request, authorization: str | None = Header(default=None)):
    """Flag a review for the admin (one report per user); hidden automatically after 3 reports."""
    _rate_limit(http, "reviews")
    if not user_data.report_review(_user_id(authorization), review_id):
        raise HTTPException(status_code=404, detail="Review not found")
    return {"reported": True}


@app.delete("/me/reviews/{unitid}")
def delete_my_review(unitid: int, http: Request, authorization: str | None = Header(default=None)):
    _rate_limit(http, "reviews")
    if not user_data.delete_review(_user_id(authorization), unitid):
        raise HTTPException(status_code=404, detail="Review not found")
    return {"deleted": True}


# ---------- Plans and billing ----------

def _upgrade_required(message: str):
    raise HTTPException(status_code=402, detail={"message": message, "upgrade": True})


def _require_pro(authorization: str | None) -> str:
    user_id = _user_id(authorization)
    if not plans.is_pro(user_id):
        _upgrade_required("This is a Pro feature. Upgrade to Pro to use it.")
    return user_id


def _origin(http: Request) -> str:
    """Base URL for Stripe redirects: APP_URL, else the browser's Origin, else this request's host."""
    configured = os.getenv("APP_URL")
    if configured:
        return configured.rstrip("/")
    origin = http.headers.get("origin")
    if origin and re.fullmatch(r"https?://[\w.-]+(:\d+)?", origin):
        return origin
    proto = http.headers.get("x-forwarded-proto", http.url.scheme)
    return f"{proto}://{http.headers.get('host', http.url.netloc)}"


def _billing_call(fn, *args):
    try:
        return fn(*args)
    except billing.BillingError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except stripe.StripeError as e:
        logger.error("Stripe error: %s", e)
        raise HTTPException(status_code=502,
                            detail="We couldn't reach our payment provider. Please try again in a moment.")


@app.get("/api/subscription")
def subscription(http: Request, sync: bool = False, authorization: str | None = Header(default=None)):
    """Current plan, limits and today's question count (works signed out too)."""
    user_id = _optional_user_id(authorization)
    if sync and user_id:  # each sync asks Stripe: limit it, so one account can't use up the Stripe rate limit
        _rate_limit(http, "billing")
    plan = _billing_call(billing.sync_from_stripe, user_id) if (sync and user_id) else plans.get_plan(user_id)
    limits = plans.limits_for(user_id)
    key = user_id or plans.visitor_id(_client_ip(http))
    used = plans.questions_today(key)
    month = plans.questions_this_month(key) if user_id else None
    if not user_id:  # visitors see the visitor allowance
        limits = {**limits, "daily_questions": plans.question_limits("visitor")["daily"], "monthly_questions": None}
    plan = _aware_utc(plan)
    return {**plan, "limits": limits, "questions_today": used, "questions_this_month": month,
            "questions_reset_at": plans.next_daily_reset().isoformat(), "signed_in": bool(user_id),
            "payments_enabled": billing.configured(), "plans": plans.plan_catalog(),
            # The prices the pages show: the Stripe prices checkout charges (billing.display_prices).
            "prices": billing.display_prices(), "pro_price": billing.display_price(),
            # Only adults (the sign-up age answer "18 or older") can buy a plan; None for visitors.
            "can_purchase": _can_purchase_display(authorization) if user_id else None,
            "professional_trial": billing.trial_preview(user_id), "workspace": _workspace_summary(user_id),
            "founding": billing.founding_offer(), "notify": _interest_display(user_id)}


def _aware_utc(values: dict) -> dict:
    """Plan and trial times are stored as naive UTC; send them with their offset (ISO 8601 "+00:00") so browsers
    don't read them as local time (docs/INSPECTION.md m17)."""
    return {k: (v.replace(tzinfo=timezone.utc) if isinstance(v, datetime) and v.tzinfo is None else v)
            for k, v in values.items()}


def _interest_display(user_id: str | None) -> dict | None:
    """The account's "Notify me when paid plans open" choice ({'plan': ...}) or None."""
    try:
        return plans.interest_for(user_id)
    except psycopg2.Error as e:  # never break the plan call over this
        logger.error("Plan interest unavailable: %s", type(e).__name__)
        return None


class InterestRequest(BaseModel):
    plan: Literal["pro", "professional"] = "pro"


@app.post("/me/plan-interest")
def note_plan_interest(http: Request, request: InterestRequest | None = None,
                       authorization: str | None = Header(default=None)):
    """"Notify me when paid plans open": a flag and the plan of interest on the account (no email is asked for;
    the account's own sign-in email is used). Adults only, like buying a plan."""
    _rate_limit(http, "billing")
    _check_write_origin(http)
    user_id = _user_id(authorization)
    if not _is_adult(authorization):
        raise HTTPException(status_code=403, detail={"message": MINOR_PURCHASE_MESSAGE, "minor": True})
    return {"notify": plans.note_interest(user_id, (request or InterestRequest()).plan)}


@app.delete("/me/plan-interest")
def forget_plan_interest(http: Request, authorization: str | None = Header(default=None)):
    _rate_limit(http, "billing")
    _check_write_origin(http)
    plans.forget_interest(_user_id(authorization))
    return {"notify": None}


MINOR_PURCHASE_MESSAGE = ("Paid plans can only be bought by an adult. Ask a parent or guardian to sign up with their "
                          "own account and choose a plan; everything on the Free plan keeps working for you.")


def _is_adult(authorization: str | None) -> bool:
    """The account answered the sign-up age question with 18 or older (a record of their answer, not proof),
    and the server never saw it answer "13-17" before.

    The age answer lives in Supabase user metadata, which the user can edit from the browser
    (supabase.auth.updateUser). Without the second check a teen could switch their answer to "18 or older" and buy
    a plan or open the workspace (other children's data). accounts.note_age_group() records the first teen answer
    on the server, where the browser can't change it."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    try:
        user = user_data.get_user(token)
    except user_data.AuthError:
        return False
    meta = user.get("user_metadata") or {}
    return meta.get("age_group") == "18_plus" and not accounts.was_minor(user["id"])


def _can_purchase_display(authorization: str | None) -> bool:
    try:
        return _is_adult(authorization)
    except psycopg2.Error as e:  # the plan call still works; checkout itself checks again
        logger.error("Adult check failed: %s", type(e).__name__)
        return False


class CheckoutRequest(BaseModel):
    plan: Literal["pro", "professional"] = "pro"
    interval: Literal["month", "year", "season"] = "month"  # season: the families' one-time season pass


class PortalRequest(BaseModel):
    """Optional: open the portal on confirming a switch to this plan and interval."""
    plan: Literal["pro", "professional"] | None = None
    interval: Literal["month", "year"] | None = None


def _workspace_summary(user_id: str | None) -> dict | None:
    """For the navigation: whether to show the Students tab (Professional plan or an active trial)."""
    if not user_id:
        return None
    try:
        found = workspace.access(user_id, touch=False)
    except Exception as e:  # never break the plan call over this
        logger.error("Workspace access check failed: %s", type(e).__name__)
        return None
    return {"allowed": found["allowed"], "reason": found["reason"],
            "days_left": (found["trial"] or {}).get("days_left") if found["reason"] == "trial" else None}


@app.post("/api/create-checkout-session")
def create_checkout_session(http: Request, checkout: CheckoutRequest | None = None,
                            authorization: str | None = Header(default=None)):
    """Stripe Checkout for a plan and interval (default Pro monthly). Adults only."""
    _rate_limit(http, "billing")
    token = (authorization or "").removeprefix("Bearer ").strip()
    user_id = _user_id(authorization)
    if not _is_adult(authorization):
        raise HTTPException(status_code=403, detail={"message": MINOR_PURCHASE_MESSAGE, "minor": True})
    checkout = checkout or CheckoutRequest()
    email = user_data.get_user(token).get("email")
    return {"url": _billing_call(billing.create_checkout_session, user_id, email, _origin(http),
                                 checkout.plan, checkout.interval)}


@app.post("/api/billing-portal")
def billing_portal(http: Request, portal: PortalRequest | None = None,
                   authorization: str | None = Header(default=None)):
    """Stripe Customer Portal (card, invoices, switch plan or period, cancel)."""
    _rate_limit(http, "billing")
    portal = portal or PortalRequest()
    return {"url": _billing_call(billing.create_portal_session, _user_id(authorization), _origin(http),
                                 portal.plan, portal.interval)}


@app.delete("/me/account")
def delete_my_account(authorization: str | None = Header(default=None)):
    """Delete the signed-in user's account: cancel Pro and the Stripe customer, all app data, the sign-in.

    Works before the age question is answered too: that is how an under-13 sign-up is removed."""
    user_id = _user_id(authorization, check_age=False)
    if hasattr(billing, "delete_customer_billing"):
        _billing_call(billing.delete_customer_billing, user_id)
    elif plans.is_pro(user_id):
        _billing_call(billing.cancel_subscription, user_id)
    accounts.delete_app_data(user_id)
    auth_deleted = accounts.delete_auth_user(user_id)
    user_data.forget_user(user_id)
    logger.info("Account deleted (sign-in removed: %s)", auth_deleted)
    return {"deleted": True, "sign_in_deleted": auth_deleted}


@app.post("/api/cancel-subscription")
def cancel_subscription(authorization: str | None = Header(default=None)):
    return _billing_call(billing.cancel_subscription, _user_id(authorization))


@app.post("/api/webhook")
@app.post("/stripe/webhook")  # same handler; either URL works as the Stripe webhook endpoint
async def stripe_webhook(http: Request):
    payload = await http.body()
    try:
        result = await run_in_threadpool(billing.handle_webhook, payload, http.headers.get("stripe-signature"))
    except stripe.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except (billing.BillingError, ValueError) as e:  # bad payload or setup: details go to the log only
        logger.warning("Stripe webhook rejected: %s", e)
        raise HTTPException(status_code=400, detail="Webhook rejected")
    except Exception:  # Stripe or database trouble: answer 500 so Stripe retries the event
        logger.exception("Stripe webhook failed")
        raise HTTPException(status_code=500, detail="Webhook processing failed")
    logger.info("Stripe webhook: %s", result)
    return {"received": True}


# ---------- Pro features ----------

class ProfileRequest(BaseModel):
    gpa: float | None = None
    sat: int | None = None
    act: int | None = None
    family_income: int | None = None
    budget: int | None = None
    intended_major: str | None = None
    home_state: str | None = None
    preferred_size: str | None = None


class ChecklistItemRequest(BaseModel):
    item_text: str | None = None
    done: bool | None = None


def _check_profile(p: ProfileRequest) -> dict:
    data = p.model_dump()
    checks = [("gpa", "GPA", 0, 5), ("sat", "SAT score", 400, 1600), ("act", "ACT score", 1, 36),
              ("family_income", "Family income", 0, 10_000_000), ("budget", "Budget", 0, 1_000_000)]
    for field, label, lo, hi in checks:
        if data[field] is not None and not lo <= data[field] <= hi:
            raise HTTPException(status_code=400, detail=f"{label} must be between {lo:,} and {hi:,}.")
    if data["home_state"]:
        data["home_state"] = data["home_state"].strip().upper()[:2]
    if data["preferred_size"] not in (None, "small", "medium", "large", "any"):
        raise HTTPException(status_code=400, detail="preferred_size must be small, medium, large or any")
    if data["intended_major"]:
        data["intended_major"] = data["intended_major"].strip()[:100]
    return data


@app.get("/me/profile")
def my_profile(authorization: str | None = Header(default=None)):
    return {"profile": pro_features.get_profile(_user_id(authorization))}


@app.put("/me/profile")
def save_my_profile(request: ProfileRequest, authorization: str | None = Header(default=None)):
    return {"profile": pro_features.save_profile(_user_id(authorization), _check_profile(request))}


@app.get("/me/fit/{unitid}")
def my_fit(unitid: int, authorization: str | None = Header(default=None)):
    user_id = _require_pro(authorization)
    profile = pro_features.get_profile(user_id)
    with plans.ai_gate.turn(True):
        facts = pro_features.fit_facts(unitid, profile)
        if not facts:
            raise HTTPException(status_code=404, detail="School not found")
        facts["summary"] = None
        # The short AI note counts toward the per-minute AI limit and stops with the daily spend hard stop.
        if _env_int("AI_BURST_PER_MINUTE", 6) <= 0 or rate_limiter.allow(
                f"ai-burst:user:{user_id}", _env_int("AI_BURST_PER_MINUTE", 6)):
            if not ai_costs.spending_paused():
                stats: dict = {}
                try:
                    facts["summary"] = pro_features.fit_summary(facts, _get_client(), stats)
                except Exception as e:  # noqa: BLE001 - the checks below are still worth showing
                    # Any AI failure (API error, timeout, missing key, an unexpected reply) gets a kind note,
                    # never an error page: the checks come from data, not from the AI.
                    logger.error("Fit summary failed: %s", type(e).__name__)
                    facts["summary"] = pro_features.FIT_SUMMARY_FALLBACK
                    facts["summary_fallback"] = True
                ai_costs.record(user_id, plans.plan_name(user_id),
                                ai_costs.cost_usd(stats.get("usage"), stats.get("model")), question=False)
    facts["profile_complete"] = any(profile.get(k) for k in ("sat", "act", "family_income", "intended_major"))
    return facts


class SchoolListRequest(BaseModel):
    """A student profile for the reach / match / likely list (docs/counseling/LIST_METHOD.md). All optional."""
    gpa: float | None = Field(default=None, ge=0, le=5)  # unweighted 0-4; above 4 is read as weighted
    sat: int | None = Field(default=None, ge=400, le=1600)
    act: int | None = Field(default=None, ge=1, le=36)
    intended_major: str | None = Field(default=None, max_length=100)
    home_zip: str | None = Field(default=None, pattern=r"^\d{5}$")
    home_state: str | None = Field(default=None, pattern=r"^([A-Za-z]{2}|INTL|intl)$")  # INTL = outside the U.S.
    states: list[Annotated[str, Field(pattern=r"^[A-Za-z]{2}$")]] = Field(default=[], max_length=15)
    state_mode: Literal["only", "prefer"] = "only"
    max_distance_miles: int | None = Field(default=None, ge=1, le=3000)
    budget: int | None = Field(default=None, ge=0, le=1_000_000)  # yearly amount the family can pay, all costs
    family_income: int | None = Field(default=None, ge=0, le=10_000_000)
    income_bracket: Literal["0_30k", "30_48k", "48_75k", "75_110k", "110_150k", "150_200k", "200k_plus",
                            "full_pay"] | None = None
    full_pay: bool = False
    ownership: Literal["any", "public", "private", "private_nonprofit"] = "any"
    size: Literal["any", "small", "medium", "large"] = "any"   # a preference (fit), not a filter
    setting: Literal["any", "city", "suburb", "town", "rural"] = "any"
    rigor: Literal["most", "very", "rigorous", "standard"] | None = None
    test_optional: bool = False  # the student won't send scores: scores aren't used, test-required schools left out
    ed_willing: bool = False
    per_category: int | None = Field(default=None, ge=1, le=plans.PRO_LIST_PER_CATEGORY_MAX)  # Pro only


@app.post("/me/school-list")
def my_school_list(request: SchoolListRequest, http: Request, authorization: str | None = Header(default=None)):
    """Reach / match / safety schools for a student profile, from data only (no AI, no daily question used).

    Free: plans.FREE_LIST_PER_CATEGORY schools per group; Pro: per_category (default
    plans.PRO_LIST_PER_CATEGORY). The rules are in backend/school_list.py and docs/counseling/LIST_METHOD.md.
    """
    _rate_limit(http, "lists")
    user_id = _user_id(authorization)
    pro = plans.is_pro(user_id)
    per_category = (request.per_category or plans.PRO_LIST_PER_CATEGORY) if pro else plans.FREE_LIST_PER_CATEGORY
    profile = request.model_dump()
    profile["home_state"] = (profile["home_state"] or "").upper() or None
    profile["states"] = [s.upper() for s in profile["states"]]
    profile["intended_major"] = (profile["intended_major"] or "").strip() or None
    # The inputs (scores, ZIP, income, budget, major) are used for this response only: they are not stored,
    # not logged (also not on errors, which log the error type only) and not part of any rate-limit key.
    # Free plans see the first schools of the same balanced list Pro sees; Pro can reveal more per group.
    try:
        if pro:
            result = school_list.build_school_list(
                profile, per_category, more=max(0, plans.PRO_LIST_PER_CATEGORY_MAX - per_category))
        else:
            result = school_list.limit_list(school_list.build_school_list(profile, plans.PRO_LIST_PER_CATEGORY),
                                            per_category)
    except school_list.ListError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("School list failed: %s", type(e).__name__)
        raise HTTPException(status_code=500, detail="Couldn't build the list right now. Please try again.")
    more = any(result.get("hidden", {}).get(c) for c in school_list.CATEGORIES)
    shown = [s for c in school_list.CATEGORIES for s in result[c]]
    try:
        health = list_health.check(shown, profile)
    except Exception as e:  # the list is still useful without the check
        logger.error("List health check failed: %s", type(e).__name__)
        health = None
    analytics.count("list_built", "/lists")
    return {**result, "health": health, "plan": "pro" if pro else "free", "upgrade": bool(more and not pro)}


@app.get("/me/list-health")
def my_list_health(http: Request, authorization: str | None = Header(default=None)):
    """The list health check for the signed-in user's saved schools, priced with their saved profile."""
    _rate_limit(http, "lists")
    user_id = _user_id(authorization)
    ids = user_data.list_favorite_ids(user_id)
    profile = pro_features.get_profile(user_id) or {}
    schools = school_list.schools_for_ids(ids, profile) if ids else []
    health = list_health.check(schools, profile)
    analytics.count("health_checked", "/saved")
    return {"health": health, "schools": [{k: s[k] for k in ("id", "name", "category", "net_price",
                                                             "net_price_basis", "net_price_is_estimate")}
                                          for s in schools],
            "profile_used": {"budget": profile.get("budget") is not None,
                             "family_income": profile.get("family_income") is not None,
                             "scores": bool(profile.get("sat") or profile.get("act"))}}


# ---------- Shareable family reports ----------

class ReportRequest(BaseModel):
    source: Literal["list", "saved"] = "list"
    school_ids: list[int] = Field(default=[], max_length=family_report.MAX_SCHOOLS)
    categories: dict[str, Literal["reach", "match", "safety"]] = Field(default={}, max_length=family_report.MAX_SCHOOLS)
    family_income: int | None = Field(default=None, ge=0, le=10_000_000)
    budget: int | None = Field(default=None, ge=0, le=1_000_000)
    home_state: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    sat: int | None = Field(default=None, ge=400, le=1600)
    act: int | None = Field(default=None, ge=1, le=36)


def _report_view(row: dict, http: Request | None = None) -> dict:
    view = {k: row[k] for k in ("id", "created_at", "expires_at", "school_count") if k in row}
    if row.get("source"):
        view["source"] = row["source"]
    if row.get("token") and http is not None:
        view["url"] = f"{_base_url(http)}/report/{row['token']}"
    return view


@app.post("/me/reports")
def create_report(request: ReportRequest, http: Request, authorization: str | None = Header(default=None)):
    """Make a private, expiring link to a printable family report of a built list or of My Schools."""
    _rate_limit(http, "reports")
    user_id = _user_id(authorization)
    payload = request.model_dump()
    if request.source == "saved":  # My Schools: the saved schools, priced with the saved profile
        profile = pro_features.get_profile(user_id) or {}
        payload = {"source": "saved", "school_ids": user_data.list_favorite_ids(user_id),
                   **{k: profile.get(k) for k in ("family_income", "budget", "home_state", "sat", "act")}}
    if family_report.active_count(user_id) >= family_report.MAX_ACTIVE_REPORTS:
        raise HTTPException(status_code=400, detail=f"You have {family_report.MAX_ACTIVE_REPORTS} shared links. "
                                                    "Turn one off in My Schools to make a new one.")
    try:
        created = family_report.create(user_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    analytics.count("report_shared", "/saved" if request.source == "saved" else "/lists")
    return _report_view(created, http)


@app.get("/me/reports")
def my_reports(authorization: str | None = Header(default=None)):
    return {"reports": [_report_view(r) for r in family_report.list_for_user(_user_id(authorization))]}


@app.delete("/me/reports/{report_id}")
def revoke_report(report_id: int, authorization: str | None = Header(default=None)):
    """Turn a shared link off now (the report is deleted)."""
    if not family_report.revoke(_user_id(authorization), report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    return {"revoked": True}


REPORT_GONE = ("This report link has expired or was turned off. Ask the person who shared it for a new link.")


@app.get("/report/{token}")
def report_page(token: str, http: Request):
    """A shared family report. Never cached or indexed, and sends no referrer to the sites it links to."""
    _rate_limit(http, "report-view", scale=3)
    headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}
    found = family_report.find(token) if re.fullmatch(family_report.TOKEN_PATTERN, token) else None
    if not found:
        body = (f'<div class="report-head"><h1 class="title-1">Report not available</h1>'
                f'<p class="lead">{html.escape(REPORT_GONE)}</p><p class="report-gone-actions">'
                '<a class="btn btn-primary" href="/lists">Build your own list</a> '
                '<a class="btn btn-secondary" href="/">Try CollegeCopilot free</a></p></div>')
        return HTMLResponse(_page_html("report.html").replace("<!--report-->", body), status_code=404,
                            headers=headers)
    data = family_report.build(found["payload"])
    analytics.count("report_viewed", "/report")
    body = family_report.render(data, found["created_at"], found["expires_at"])
    return HTMLResponse(_page_html("report.html").replace("<!--report-->", body), headers=headers)


# ---------- Professional workspace (independent consultants) ----------
# Student folders, per-student lists and notes, a dashboard across students and family reports per student.
# See backend/workspace.py. Every route checks the signed-in user, their Professional plan or trial, and that
# the folder belongs to them (someone else's folder is "not found"). Sign-in is a bearer token, not a cookie,
# so a cross-site form can't act for the user; write routes also refuse requests from another site's Origin.

WORKSPACE_UPGRADE = ("The student workspace is part of the Professional plan. Start a free 14-day trial or "
                     "upgrade to keep using it.")


class StudentRequest(BaseModel):
    """A student folder. Only these fields exist: no email, phone, full name or birthdate fields on purpose."""
    display_name: str = Field(max_length=60)
    grad_year: int | None = None
    sat: int | None = None
    act: int | None = None
    home_state: str | None = Field(default=None, max_length=2)
    home_zip: str | None = Field(default=None, max_length=5)
    income_bracket: str | None = Field(default=None, max_length=20)
    budget: int | None = None
    intended_major: str | None = Field(default=None, max_length=200)


class StudentNoteRequest(BaseModel):
    text: str = Field(max_length=workspace.NOTE_MAX_CHARS + 500)


class SuggestRequest(BaseModel):
    """Filters on top of the student's folder for a suggested list (nothing is stored)."""
    states: list[Annotated[str, Field(pattern=r"^[A-Za-z]{2}$")]] = Field(default=[], max_length=15)
    max_distance_miles: int | None = Field(default=None, ge=1, le=3000)
    ownership: Literal["any", "public", "private", "private_nonprofit"] = "any"
    size: Literal["any", "small", "medium", "large"] = "any"
    test_optional: bool = False
    per_category: int | None = Field(default=None, ge=1, le=plans.PRO_LIST_PER_CATEGORY_MAX)


def _workspace_error(e: workspace.WorkspaceError, status: int = 400):
    raise HTTPException(status_code=status, detail={"message": str(e), "field": e.field})


def _check_write_origin(http: Request) -> None:
    if not _same_origin(http):
        raise HTTPException(status_code=403, detail="This request came from another site.")


def _workspace_user(http: Request, authorization: str | None, write: bool = False) -> str:
    """The signed-in consultant with workspace access (Professional or trial); 402 with an upsell otherwise."""
    _rate_limit(http, "workspace-write" if write else "workspace", scale=2 if write else 4)
    if write:
        _check_write_origin(http)
    user_id = _user_id(authorization)
    if not workspace.access(user_id)["allowed"]:
        raise HTTPException(status_code=402, detail={"message": WORKSPACE_UPGRADE, "upgrade": True, "workspace": True})
    return user_id


def _student(user_id: str, student_id: str) -> dict:
    student = workspace.get_student(user_id, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    return student


@app.get("/me/workspace/access")
def workspace_access(http: Request, authorization: str | None = Header(default=None)):
    """Whether the workspace is open to this user, and their trial state (works on every plan)."""
    _rate_limit(http, "workspace", scale=4)
    return _workspace_times(workspace.access(_user_id(authorization)))


def _workspace_times(found: dict) -> dict:
    """Trial times with their UTC offset (stored as naive UTC), like the plan times (m17)."""
    if found.get("trial"):
        found = {**found, "trial": _aware_utc(found["trial"])}
    return found


@app.post("/me/workspace/trial")
def workspace_trial(http: Request, authorization: str | None = Header(default=None)):
    """Start the one free 14-day workspace trial. Adults only: consultants keep other people's children's data."""
    _rate_limit(http, "workspace-write", scale=2)
    _check_write_origin(http)
    user_id = _user_id(authorization)
    if not _is_adult(authorization):
        raise HTTPException(status_code=403, detail={"message": "The student workspace is for adults (18 or older) "
                                                                 "who advise students.", "field": None})
    try:
        return _workspace_times(workspace.start_trial(user_id))
    except workspace.WorkspaceError as e:
        _workspace_error(e)


@app.get("/me/workspace/dashboard")
def workspace_dashboard(http: Request, include_archived: bool = False,
                        authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization)
    return workspace.dashboard(user_id, include_archived=include_archived)


@app.get("/me/workspace/activity")
def workspace_activity(http: Request, authorization: str | None = Header(default=None)):
    return {"activity": workspace.activity(_workspace_user(http, authorization))}


@app.post("/me/workspace/students")
def create_student(request: StudentRequest, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    try:
        student = workspace.create_student(user_id, request.model_dump())
    except workspace.WorkspaceError as e:
        _workspace_error(e)
    analytics.count("student_added", "/workspace")
    return {"student": workspace.public(student)}


@app.get("/me/workspace/students/{student_id}")
def get_student(student_id: str, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization)
    return workspace.student_detail(user_id, _student(user_id, student_id))


@app.put("/me/workspace/students/{student_id}")
def update_student(student_id: str, request: StudentRequest, http: Request,
                   authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    try:
        student = workspace.update_student(user_id, _student(user_id, student_id), request.model_dump())
    except workspace.WorkspaceError as e:
        _workspace_error(e)
    return {"student": workspace.public(student)}


@app.post("/me/workspace/students/{student_id}/archive")
def archive_student(student_id: str, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    return {"student": workspace.public(workspace.set_archived(user_id, _student(user_id, student_id), True))}


@app.post("/me/workspace/students/{student_id}/restore")
def restore_student(student_id: str, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    return {"student": workspace.public(workspace.set_archived(user_id, _student(user_id, student_id), False))}


@app.delete("/me/workspace/students/{student_id}")
def delete_student(student_id: str, http: Request, authorization: str | None = Header(default=None)):
    """Delete a folder with its list, notes and report links (recorded in the activity log, counts only)."""
    user_id = _workspace_user(http, authorization, write=True)
    return {"deleted": True, **workspace.delete_student(user_id, _student(user_id, student_id))}


@app.put("/me/workspace/students/{student_id}/schools/{unitid}")
def add_student_school(student_id: str, unitid: int, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    try:
        added = workspace.add_school(user_id, _student(user_id, student_id), unitid)
    except workspace.WorkspaceError as e:
        _workspace_error(e)
    return {"added": added}


@app.delete("/me/workspace/students/{student_id}/schools/{unitid}")
def remove_student_school(student_id: str, unitid: int, http: Request,
                          authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    if not workspace.remove_school(user_id, _student(user_id, student_id), unitid):
        raise HTTPException(status_code=404, detail="That school isn't on this student's list")
    return {"removed": True}


@app.post("/me/workspace/students/{student_id}/suggest")
def suggest_for_student(student_id: str, request: SuggestRequest, http: Request,
                        authorization: str | None = Header(default=None)):
    """Reach / match / safety suggestions from the student's folder (the same rules as the list builder)."""
    _rate_limit(http, "lists")
    user_id = _workspace_user(http, authorization)
    student = _student(user_id, student_id)
    filters = request.model_dump()
    per_category = filters.pop("per_category") or plans.PRO_LIST_PER_CATEGORY
    try:
        result = workspace.suggest(student, filters, per_category)
    except school_list.ListError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Workspace suggestions failed: %s", type(e).__name__)
        raise HTTPException(status_code=500, detail="Couldn't build suggestions right now. Please try again.")
    result["on_list"] = workspace.school_ids(user_id, student)
    return result


@app.post("/me/workspace/students/{student_id}/notes")
def add_student_note(student_id: str, request: StudentNoteRequest, http: Request,
                     authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    try:
        return workspace.add_note(user_id, _student(user_id, student_id), request.text)
    except workspace.WorkspaceError as e:
        _workspace_error(e)


@app.put("/me/workspace/students/{student_id}/notes/{note_id}")
def edit_student_note(student_id: str, note_id: int, request: StudentNoteRequest, http: Request,
                      authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    try:
        note = workspace.update_note(user_id, _student(user_id, student_id), note_id, request.text)
    except workspace.WorkspaceError as e:
        _workspace_error(e)
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@app.delete("/me/workspace/students/{student_id}/notes/{note_id}")
def delete_student_note(student_id: str, note_id: int, http: Request, authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    if not workspace.delete_note(user_id, _student(user_id, student_id), note_id):
        raise HTTPException(status_code=404, detail="Note not found")
    return {"deleted": True}


@app.post("/me/workspace/students/{student_id}/reports")
def create_student_report(student_id: str, http: Request, authorization: str | None = Header(default=None)):
    """A private, expiring (30 days), revocable family report link for this student's list."""
    _rate_limit(http, "reports")
    user_id = _workspace_user(http, authorization, write=True)
    try:
        created = workspace.create_report(user_id, _student(user_id, student_id))
    except (workspace.WorkspaceError, ValueError) as e:
        raise HTTPException(status_code=400, detail={"message": str(e), "field": None})
    analytics.count("report_shared", "/workspace")
    return _report_view(created, http)


@app.delete("/me/workspace/students/{student_id}/reports/{report_id}")
def revoke_student_report(student_id: str, report_id: int, http: Request,
                          authorization: str | None = Header(default=None)):
    user_id = _workspace_user(http, authorization, write=True)
    if not workspace.revoke_report(user_id, _student(user_id, student_id), report_id):
        raise HTTPException(status_code=404, detail="Report not found")
    return {"revoked": True}


@app.delete("/me/workspace")
def delete_workspace(http: Request, authorization: str | None = Header(default=None)):
    """Delete every student folder now. Works on any plan, so data can always be removed."""
    _rate_limit(http, "workspace-write", scale=2)
    _check_write_origin(http)
    return {"deleted": True, **workspace.delete_all(_user_id(authorization), log=True)}


@app.get("/me/checklist/{unitid}")
def my_checklist(unitid: int, authorization: str | None = Header(default=None)):
    return {"items": pro_features.get_checklist(_require_pro(authorization), unitid)}


@app.post("/me/checklist/{unitid}")
def add_checklist_item(unitid: int, request: ChecklistItemRequest, authorization: str | None = Header(default=None)):
    user_id = _require_pro(authorization)
    text = (request.item_text or "").strip()
    if not text or len(text) > 300:
        raise HTTPException(status_code=400, detail="Checklist items can be 1 to 300 characters.")
    return pro_features.add_checklist_item(user_id, unitid, text)


@app.put("/me/checklist/items/{item_id}")
def update_checklist_item(item_id: int, request: ChecklistItemRequest, authorization: str | None = Header(default=None)):  # noqa: E501
    user_id = _require_pro(authorization)
    text = request.item_text.strip() if request.item_text is not None else None
    if text is not None and not 1 <= len(text) <= 300:
        raise HTTPException(status_code=400, detail="Checklist items can be 1 to 300 characters.")
    item = pro_features.update_checklist_item(user_id, item_id, text, request.done)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@app.delete("/me/checklist/items/{item_id}")
def delete_checklist_item(item_id: int, authorization: str | None = Header(default=None)):
    if not pro_features.delete_checklist_item(_require_pro(authorization), item_id):
        raise HTTPException(status_code=404, detail="Item not found")
    return {"deleted": True}


@app.get("/me/deadlines.ics")
def my_deadlines_calendar(unitid: int | None = None, authorization: str | None = Header(default=None)):
    user_id = _require_pro(authorization)
    ids = [unitid] if unitid else user_data.list_favorite_ids(user_id)
    return Response(pro_features.deadlines_ics(ids), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="college-deadlines.ics"'})


@app.get("/me/favorites.csv")
def my_favorites_csv(http: Request, authorization: str | None = Header(default=None)):
    user_id = _require_pro(authorization)
    favorites = user_data.list_favorites(user_id)
    ids = [f["school_id"] for f in favorites]
    body = pro_features.favorites_csv(favorites, pro_features._deadlines(ids),
                                      pro_features.checklist_progress(user_id, ids), _origin(http))
    return Response(body, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="my-college-list.csv"'})


DEFAULT_SUPPORT_EMAIL = "support@collegecopilot.com"
# Text a page wraps in <!--support-email-->…<!--/support-email--> is shown only when SUPPORT_EMAIL is set,
# so a page never offers an address nobody reads.
SUPPORT_BLOCK_PATTERN = re.compile(r"<!--support-email-->(.*?)<!--/support-email-->", re.DOTALL)
# Shared page parts: a page writes <!--#include site-footer--> and gets frontend/partials/site-footer.html.
INCLUDE_PATTERN = re.compile(r"<!--#include ([\w-]+)-->")


def _include(match: re.Match) -> str:
    part = FRONTEND_DIR / "partials" / f"{match.group(1)}.html"
    return part.read_text(encoding="utf-8") if part.exists() else ""


STATIC_REF_PATTERN = re.compile(r'\b((?:href|src)=")(/static/[^"?#]+)(")')
_static_versions: dict[tuple[str, int], str] = {}


def _static_version(url_path: str) -> str:
    """A short hash of a /static file's content (recomputed when the file changes), for cache-busting URLs."""
    path = FRONTEND_DIR / url_path.lstrip("/")
    try:
        key = (url_path, path.stat().st_mtime_ns)
    except OSError:
        return ""
    if key not in _static_versions:
        _static_versions[key] = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
    return _static_versions[key]


def _versioned(match: re.Match) -> str:
    version = _static_version(match.group(2))
    return match.group(1) + match.group(2) + (f"?v={version}" if version else "") + match.group(3)


def _page_html(name: str) -> str:
    path = FRONTEND_DIR / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    text = INCLUDE_PATTERN.sub(_include, path.read_text(encoding="utf-8"))
    support = os.getenv("SUPPORT_EMAIL")
    text = SUPPORT_BLOCK_PATTERN.sub(lambda m: m.group(1) if support else "", text)
    if support and DEFAULT_SUPPORT_EMAIL in text:
        text = text.replace(DEFAULT_SUPPORT_EMAIL, html.escape(support))
    if _app_url:  # link previews (iMessage, social sites) need an absolute image URL
        text = text.replace('content="/static/og-image.png"', f'content="{html.escape(_app_url)}/static/og-image.png"')
    return STATIC_REF_PATTERN.sub(_versioned, text)


SOCIAL_PROPERTIES = ("og:title", "og:description", "twitter:title", "twitter:description")


def _seo_head(text: str, http: Request, path: str, extra: str = "") -> str:
    """Canonical URL, og:url, absolute og:image and title/description copies for link previews, for an indexable
    page. Tags the page already has are kept as written."""
    base = _base_url(http)
    title = re.search(r"<title>(.*?)</title>", text, re.S)
    description = re.search(r'<meta name="description" content="([^"]*)"', text)
    tags = school_seo.head_tags(base + path, html.unescape(title.group(1)) if title else school_seo.SITE_NAME,
                                html.unescape(description.group(1)) if description else None)
    tags = "".join(line.strip() + "\n  " for line in tags.splitlines()
                   if not any(f'"{p}"' in line and f'"{p}"' in text for p in SOCIAL_PROPERTIES))
    text = text.replace('content="/static/og-image.png"', f'content="{html.escape(base)}/static/og-image.png"')
    return text.replace("</head>", f"  {tags}{extra}\n</head>", 1)


def _page(name: str, http: Request | None = None, path: str | None = None, extra_head: str = "") -> HTMLResponse:
    """A page from frontend/; indexable pages pass their path to get a canonical URL and link-preview tags."""
    text = _page_html(name)
    if http is not None and path is not None:
        text = _seo_head(text, http, path, extra_head)
    return HTMLResponse(text)


def _pct(rate) -> str | None:
    return f"{float(rate) * 100:.0f}%" if rate is not None else None


def school_meta(school: dict) -> tuple[str, str]:
    """Title and description for a school page, so search results and link previews show the school."""
    place = ", ".join(p for p in (school.get("city"), school.get("state")) if p)
    stats = school.get("stats") or {}
    facts = [f for f in (
        f"graduation rate {_pct(stats['graduation_rate'])}" if stats.get("graduation_rate") is not None else None,
        f"acceptance rate {_pct(stats['acceptance_rate'])}" if stats.get("acceptance_rate") is not None else None,
        f"average net price ${int(stats['net_price']):,}" if stats.get("net_price") else None,
        f"median earnings ${int(stats['median_earnings']):,}" if stats.get("median_earnings") else None,
    ) if f]
    title = f"{school['name']}" + (f" ({place})" if place else "") + " · CollegeCopilot"
    description = (f"{school['name']}" + (f" in {place}" if place else "") + ": "
                   + (", ".join(facts) + ". " if facts else "")
                   + "Costs, admissions, majors, deadlines and outcomes from official data.")
    return title, description


# School pages are the same for every visitor (sign-in state is drawn by the browser), so browsers and a CDN may
# keep them as long as the in-process cache does.
SCHOOL_PAGE_CACHE_CONTROL = f"public, max-age={school_seo.CACHE_SECONDS}"
SCHOOL_PROFILE_PATTERN = re.compile(r"<!--school-profile-->.*?<!--/school-profile-->", re.S)
school_page_cache = school_seo.TTLCache(max_items=school_seo.facts_cache.max_items, ttl=school_seo.CACHE_SECONDS)


def _school_page_html(facts: dict, base: str) -> str:
    path = school_seo.school_path(facts["id"], facts["name"])
    url = base + path
    title, description = school_seo.meta(facts)
    head = (f"<title>{html.escape(title)}</title>\n"
            f'  <meta name="description" content="{html.escape(description)}">\n  '
            + school_seo.head_tags(url, title, description)
            + "  " + school_seo.school_json_ld(facts, url, base, title, description))
    photo = (facts.get("photo") or {}).get("image_url")
    if photo:  # the campus photo is the largest paint: start fetching it with the HTML
        head += f'\n  <link rel="preload" as="image" href="{html.escape(photo)}" fetchpriority="high">'
    page = _page_html("school.html").replace("<title>School profile · CollegeCopilot</title>", head, 1)
    page = page.replace('content="/static/og-image.png"', f'content="{html.escape(base)}/static/og-image.png"')
    page = page.replace('<main class="profile-page" id="profile" tabindex="-1">',
                        '<main class="profile-page" id="profile" tabindex="-1" data-ssr="1">', 1)
    return SCHOOL_PROFILE_PATTERN.sub(lambda _: school_seo.render_profile(facts), page, count=1)


def _school_response(unitid: int, slug: str | None, http: Request) -> Response:
    """The school page at its one canonical URL (/school/{id}/{slug}); any other spelling gets a 301 there."""
    facts = school_seo.public_facts(unitid)
    if not facts:
        raise HTTPException(status_code=404, detail="School not found")
    path = school_seo.school_path(unitid, facts["name"])
    if slug != path.rsplit("/", 1)[1]:
        query = f"?{http.url.query}" if http.url.query else ""
        return RedirectResponse(path + query, status_code=301, headers={"Cache-Control": SCHOOL_PAGE_CACHE_CONTROL})
    base = _base_url(http)
    # Whole pages are cached only when APP_URL fixes the base URL (a request's Host header can't add entries).
    page = school_page_cache.get(unitid) if _app_url else None
    if page is None:
        page = _school_page_html(facts, base)
        if _app_url:
            school_page_cache.set(unitid, page)
    return HTMLResponse(page, headers={"Cache-Control": SCHOOL_PAGE_CACHE_CONTROL})


@app.api_route("/school/{unitid}", methods=["GET", "HEAD"])
def school_page_by_id(unitid: int, http: Request):
    return _school_response(unitid, None, http)


@app.api_route("/school/{unitid}/{slug}", methods=["GET", "HEAD"])
def school_page(unitid: int, slug: str, http: Request):
    return _school_response(unitid, slug, http)


@app.get("/compare")
def compare_page(http: Request):
    return _page("compare.html", http, "/compare")


@app.get("/lists")
def lists_page(http: Request):
    return _page("lists.html", http, "/lists")


HELP_SOURCES_PATTERN = re.compile(r"<!--help-sources-->.*?<!--/help-sources-->", re.S)


@app.get("/help")
def help_center(http: Request):
    """Help and FAQ: data sources with their years (data_sources), plan limits (plans.py), privacy and support."""
    response = _page("help.html", http, "/help")
    text = HELP_SOURCES_PATTERN.sub(lambda _: help_page.sources_table(), response.body.decode("utf-8"), count=1)
    return HTMLResponse(help_page.fill_numbers(text))


@app.get("/for-consultants")
def consultants_page(http: Request):
    """Marketing page for the Professional workspace (independent educational consultants)."""
    response = _page("for-consultants.html", http, "/for-consultants")
    return HTMLResponse(help_page.fill_numbers(response.body.decode("utf-8")))


@app.get("/for-families")
def families_page(http: Request):
    """Marketing page for students and parents: cost at your income, compare, lists, deadlines, warnings."""
    response = _page("for-families.html", http, "/for-families")
    return HTMLResponse(help_page.fill_numbers(response.body.decode("utf-8")))


@app.get("/workspace")
def workspace_page():
    return _page("workspace.html")


@app.get("/pricing")
def pricing_page(http: Request):
    return _page("pricing.html", http, "/pricing")


@app.get("/terms")
def terms_page(http: Request):
    return _page("terms.html", http, "/terms")


@app.get("/privacy")
def privacy_page(http: Request):
    return _page("privacy.html", http, "/privacy")


@app.api_route("/", methods=["GET", "HEAD"])
def home(http: Request):
    """Landing page; it forwards signed-in visitors to /chat in the browser."""
    response = _page("landing.html", http, "/", school_seo.site_json_ld(_base_url(http), os.getenv("SUPPORT_EMAIL")))
    return HTMLResponse(help_page.fill_numbers(response.body.decode("utf-8")))


@app.get("/chat")
def chat_page(http: Request):
    return _page("chat.html", http, "/chat")


def _base_url(http: Request) -> str:
    return _app_url or _origin(http)


ROBOTS_TXT = """User-agent: *
Allow: /api/school/
Allow: /api/stats
Disallow: /api/
Disallow: /admin
Disallow: /me/
Disallow: /workspace
Disallow: /report/
Disallow: /config
Disallow: /chat?
Disallow: /compare?
Sitemap: {base}/sitemap.xml
"""


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots(http: Request):
    """School pages and their read-only data are open to crawlers (the renderer needs /api/school/ to draw the
    page); personal pages, the admin, the workspace app, family report links and the rest of the API are not."""
    return ROBOTS_TXT.format(base=_base_url(http))


SITEMAP_PAGES = ["/", "/chat", "/compare", "/lists", "/pricing", "/for-families", "/for-consultants", "/help",
                 "/privacy", "/terms"]
SITEMAP_SCHOOLS_PER_FILE = 45000  # under the 50,000-URL limit
SITEMAP_HEADERS = {"Cache-Control": "public, max-age=86400"}
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def _xml(body: str) -> Response:
    return Response('<?xml version="1.0" encoding="UTF-8"?>' + body, media_type="application/xml",
                    headers=SITEMAP_HEADERS)


def _data_refreshed() -> str | None:
    """The date of the newest data load (data_sources), for <lastmod>."""
    try:
        rows = execute_sql("SELECT MAX(loaded_at) AS loaded FROM data_sources")
    except Exception as e:  # noqa: BLE001 - no table or no database: leave lastmod out
        logger.warning("Sitemap lastmod unavailable: %s", type(e).__name__)
        return None
    loaded = rows[0]["loaded"] if rows else None
    return loaded.date().isoformat() if hasattr(loaded, "date") else None


def _scored_school_count() -> int:
    try:
        return int(execute_sql("SELECT count(*) AS n FROM copilot_scores")[0]["n"])
    except Exception as e:  # noqa: BLE001
        logger.error("Sitemap school count unavailable: %s", type(e).__name__)
        return 0


@app.get("/sitemap.xml")
def sitemap(http: Request):
    """Sitemap index: the public pages plus the school sitemaps (ranked, degree-granting, open colleges)."""
    base = _base_url(http)
    school_files = max(1, -(-_scored_school_count() // SITEMAP_SCHOOLS_PER_FILE))
    files = ["/sitemaps/pages.xml"] + [f"/sitemaps/schools-{n + 1}.xml" for n in range(school_files)]
    items = "".join(f"<sitemap><loc>{html.escape(base + f)}</loc></sitemap>" for f in files)
    return _xml(f'<sitemapindex xmlns="{SITEMAP_NS}">{items}</sitemapindex>')


@app.get("/sitemaps/pages.xml")
def sitemap_pages(http: Request):
    base = _base_url(http)
    urls = "".join(f"<url><loc>{html.escape(base + p)}</loc></url>" for p in SITEMAP_PAGES)
    return _xml(f'<urlset xmlns="{SITEMAP_NS}">{urls}</urlset>')


@app.get("/sitemaps/schools-{number}.xml")
def sitemap_schools(number: int, http: Request):
    """One school page per ranked college, at its canonical URL, with the date of the last data refresh."""
    if number < 1:
        raise HTTPException(status_code=404, detail="Sitemap not found")
    base = _base_url(http)
    try:
        rows = execute_sql(
            "SELECT cs.school_id, s.name FROM copilot_scores cs JOIN schools s ON s.id = cs.school_id "
            "AND s.year = (SELECT max(year) FROM schools) ORDER BY cs.copilot_rank, cs.school_id LIMIT %s OFFSET %s",
            (SITEMAP_SCHOOLS_PER_FILE, (number - 1) * SITEMAP_SCHOOLS_PER_FILE))
    except psycopg2.Error as e:
        logger.error("Sitemap school list unavailable: %s", e)
        rows = []
    if not rows and number > 1:
        raise HTTPException(status_code=404, detail="Sitemap not found")
    lastmod = _data_refreshed()
    mod = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
    urls = "".join(f"<url><loc>{html.escape(base + school_seo.school_path(r['school_id'], r['name']))}</loc>{mod}"
                   "</url>" for r in rows)
    return _xml(f'<urlset xmlns="{SITEMAP_NS}">{urls}</urlset>')


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(FRONTEND_DIR / "static" / "favicon.svg", media_type="image/svg+xml")


@app.exception_handler(StarletteHTTPException)
async def not_found_page(request: Request, exc: StarletteHTTPException):
    """A friendly page for people who follow a broken link; API callers still get JSON."""
    wants_page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
    if exc.status_code == 404 and wants_page and (FRONTEND_DIR / "404.html").exists():
        return HTMLResponse(_page_html("404.html"), status_code=404)
    return await http_exception_handler(request, exc)


@app.get("/api/stats")
def site_stats():
    """Numbers shown on the landing page."""
    counts = execute_sql(
        "SELECT (SELECT count(*) FROM schools WHERE year = (SELECT max(year) FROM schools)) AS schools, "
        "(SELECT count(*) FROM copilot_scores) AS ranked, "
        "(SELECT count(*) FROM school_deadlines) AS deadlines, "
        "(SELECT count(DISTINCT unitid) FROM school_deadlines) AS deadline_schools"
    )[0]
    try:  # colleges with a checked Common Data Set; left out where that table isn't loaded
        counts["cds_colleges"] = execute_sql("SELECT count(DISTINCT school_id) AS n FROM cds_admissions")[0]["n"]
    except Exception:  # noqa: BLE001
        pass
    return counts
