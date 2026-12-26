"""
Sign-in for the /admin pages, without ever putting the admin token in a URL.

- Browser: GET /admin shows a sign-in form; POST /admin/login checks ADMIN_TOKEN (in the form body) and
  sets a short-lived session cookie: HttpOnly (scripts can't read it), SameSite=Strict (other sites can't
  send it), Secure on https, Path=/admin. The cookie holds an expiry and an HMAC keyed from ADMIN_TOKEN, so
  changing ADMIN_TOKEN signs every admin out, and nothing is stored on the server.
- Every admin form also carries a CSRF token derived from the session, checked on each POST.
- Scripts can still send "Authorization: Bearer <ADMIN_TOKEN>" (headers aren't kept in browser history or
  proxy logs the way URLs are).
- ?token= in a URL is no longer accepted anywhere.
- Without ADMIN_TOKEN (local development) the pages only open from this computer, as before.
"""

import hashlib
import hmac
import os
import secrets
import time

COOKIE = "cc_admin"
COOKIE_PATH = "/admin"
SESSION_SECONDS = 8 * 60 * 60
LOGIN_ATTEMPTS_PER_MINUTE = 10


def admin_token() -> str | None:
    return os.getenv("ADMIN_TOKEN") or None


_LOCAL_SECRET = secrets.token_bytes(32)  # local no-token mode: CSRF tokens are only valid in this process


def _key() -> bytes:
    secret = admin_token().encode() if admin_token() else _LOCAL_SECRET
    return hmac.new(secret, b"collegecopilot-admin-session-v1", hashlib.sha256).digest()


def _sign(message: str) -> str:
    return hmac.new(_key(), message.encode(), hashlib.sha256).hexdigest()


def token_matches(candidate: str | None) -> bool:
    # Pasting from a notes app often brings a trailing space or line break; the token itself has none.
    expected = admin_token()
    candidate = candidate.strip() if candidate else candidate
    return bool(expected and candidate) and secrets.compare_digest(candidate.encode(), expected.strip().encode())


def new_session(now: float | None = None) -> str:
    expires = int((time.time() if now is None else now) + SESSION_SECONDS)
    return f"{expires}.{_sign(f'session:{expires}')}"


def session_valid(value: str | None, now: float | None = None) -> bool:
    if not value or not admin_token() or "." not in value:
        return False
    expires, signature = value.split(".", 1)
    if not expires.isdigit() or int(expires) < (time.time() if now is None else now):
        return False
    return secrets.compare_digest(signature, _sign(f"session:{expires}"))


def csrf_token(session: str | None) -> str:
    """The value admin forms send back; tied to this session (or to the local no-token mode)."""
    return _sign(f"csrf:{session or 'local'}")


def csrf_valid(session: str | None, candidate: str | None) -> bool:
    return bool(candidate) and secrets.compare_digest(candidate, csrf_token(session))
