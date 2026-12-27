"""
Error alerts with Sentry (optional): on when SENTRY_DSN is set, off otherwise.

Privacy rules (no student data in error reports):
- send_default_pii off, no local variables, no request bodies, no performance traces.
- before_send drops the request's body, cookies, query string and environment, keeps only harmless headers,
  removes the user block and breadcrumbs (log lines can quote errors that mention a question), and runs every
  remaining message and exception text through the same scrubber as the query log (emails, phone numbers,
  addresses, SSNs), capped in length.
Set SENTRY_ENVIRONMENT (default "production") to tell staging from production.
"""

import logging
import os
import re

from app_logs import scrub_personal

logger = logging.getLogger(__name__)

SAFE_HEADERS = {"user-agent", "content-type", "content-length", "accept", "host", "x-forwarded-proto"}
MAX_TEXT = 500
# A family report link is a secret bearer link (/report/<token>): anyone holding it sees the family's school list
# and income bracket. It never goes to Sentry (security review 2026-12-27).
_REPORT_TOKEN = re.compile(r"(/report/)[A-Za-z0-9_-]+")


def _strip_tokens(text):
    return _REPORT_TOKEN.sub(r"\1[token]", text) if isinstance(text, str) else text


def _clean(text):
    return _strip_tokens(scrub_personal(text))[:MAX_TEXT] if isinstance(text, str) else text


def scrub_event(event: dict, _hint=None) -> dict:
    """Keep the code location and error type; drop anything a person typed or could be identified by."""
    request = event.get("request")
    if isinstance(request, dict):
        for key in ("data", "cookies", "query_string", "env"):
            request.pop(key, None)
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {k: v for k, v in headers.items() if k.lower() in SAFE_HEADERS}
        if isinstance(request.get("url"), str):
            request["url"] = _strip_tokens(request["url"].split("?", 1)[0])
    if isinstance(event.get("transaction"), str):
        event["transaction"] = _strip_tokens(event["transaction"])
    event.pop("user", None)
    event.pop("breadcrumbs", None)
    event.pop("extra", None)
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        logentry["message"] = _clean(logentry.get("message"))
        logentry.pop("params", None)
        logentry.pop("formatted", None)
    if isinstance(event.get("message"), str):
        event["message"] = _clean(event["message"])
    for exc in (event.get("exception") or {}).get("values") or []:
        if isinstance(exc, dict):
            exc["value"] = _clean(exc.get("value"))
            for frame in (exc.get("stacktrace") or {}).get("frames") or []:
                if isinstance(frame, dict):
                    frame.pop("vars", None)
    return event


def init_sentry() -> bool:
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(dsn=dsn, send_default_pii=False, traces_sample_rate=0.0, include_local_variables=False,
                    max_request_body_size="never", before_send=scrub_event, max_breadcrumbs=0,
                    environment=os.getenv("SENTRY_ENVIRONMENT", "production"))
    logger.info("Sentry error alerts: on")
    return True
