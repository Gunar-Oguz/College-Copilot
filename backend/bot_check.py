"""
Bot protection for signed-out questions: Cloudflare Turnstile, checked on the server, plus a short-lived
"human pass" so a person solves at most one check per HUMAN_PASS_HOURS.

Why Turnstile: the site already runs behind Cloudflare (Render), Turnstile has no image puzzles, sets no
tracking cookies and is free; it needs only https://challenges.cloudflare.com in the page's
script-src and frame-src (added to the CSP only when a site key is set). See docs/LIMITS.md.

Flow:
1. A signed-out visitor asks a question without a valid pass: /ask answers 403 {"detail": "verify_human"}.
2. The chat shows the Turnstile widget (frontend/static/human-check.js), then POSTs its token to
   /api/verify-human. The server checks it with Cloudflare's siteverify API (TURNSTILE_SECRET_KEY).
3. The server returns a pass: an HMAC-signed expiry bound to the visitor's hashed IP. The chat sends it back in
   the X-Human-Pass header. The pass holds no personal data.
Signed-in users are never asked (sign-up itself can use Turnstile through Supabase's CAPTCHA setting).

Off (no checks at all) unless both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY are set. If Cloudflare can't be
reached, the check passes (logged): visitors are never locked out by an outage; their daily limit still applies.
"""

import hashlib
import hmac
import logging
import os
import secrets
import time

import requests

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"
_PROCESS_SECRET = secrets.token_hex(32)


def site_key() -> str:
    return os.getenv("TURNSTILE_SITE_KEY", "").strip()


def enabled() -> bool:
    return bool(site_key() and os.getenv("TURNSTILE_SECRET_KEY", "").strip())


def signup_captcha() -> bool:
    """SUPABASE_CAPTCHA=on: Supabase Auth also requires a Turnstile token at sign-up and sign-in (the owner turns
    it on in Supabase with the same secret key; see docs/LIMITS.md)."""
    return enabled() and os.getenv("SUPABASE_CAPTCHA", "off").strip().lower() in ("1", "on", "true", "yes")


def pass_hours() -> float:
    try:
        return float(os.getenv("HUMAN_PASS_HOURS", "12"))
    except ValueError:
        return 12.0


def public_config() -> dict:
    """For /config: the site key is public by design."""
    if not enabled():
        return {"enabled": False}
    return {"enabled": True, "site_key": site_key(), "signup": signup_captcha()}


def verify_token(token: str) -> bool:
    """Ask Cloudflare whether a widget token is valid. True on Cloudflare outages (see module docstring)."""
    if not token or len(token) > 2048:
        return False
    try:
        reply = requests.post(SITEVERIFY_URL, data={"secret": os.environ["TURNSTILE_SECRET_KEY"], "response": token},
                              timeout=5)
        return bool(reply.json().get("success"))
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.warning("Turnstile check unavailable, letting the visitor through: %s", type(e).__name__)
        return True


def _secret() -> bytes:
    return (os.getenv("USAGE_SALT") or os.getenv("FEEDBACK_SECRET") or _PROCESS_SECRET).encode()


def _sign(visitor_key: str, expires: int) -> str:
    return hmac.new(_secret(), f"human:{visitor_key}:{expires}".encode(), hashlib.sha256).hexdigest()


def make_pass(visitor_key: str, now: float | None = None) -> str:
    expires = int((now or time.time()) + pass_hours() * 3600)
    return f"{expires}.{_sign(visitor_key, expires)}"


def pass_valid(value: str | None, visitor_key: str, now: float | None = None) -> bool:
    try:
        expires_text, signature = (value or "").split(".", 1)
        expires = int(expires_text)
    except ValueError:
        return False
    if expires < (now or time.time()):
        return False
    return hmac.compare_digest(signature.encode(), _sign(visitor_key, expires).encode())
