"""
The app's calendar day: U.S. Eastern time, everywhere a date is compared.

Daily question limits reset at midnight Eastern (plans.py), so deadlines ("passed" / "next"), list health checks,
family reports and the consultant dashboard use the same day. The server itself runs in UTC on Render, where
date.today() would flip to tomorrow at 7 pm Eastern (8 pm in summer) and mark a deadline passed hours early.
"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")  # needs tzdata on slim images (in requirements)


def eastern_today(now: datetime | None = None) -> date:
    """Today's date in U.S. Eastern time (now: an aware datetime, for tests)."""
    return (now or datetime.now(timezone.utc)).astimezone(EASTERN).date()
