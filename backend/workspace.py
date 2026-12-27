"""
Professional workspace for independent college consultants: student folders, a school list and notes per
student, a dashboard across all students (deadlines, list health warnings, counts) and a one-click family
report per student. Plain rules on public data: no AI is used anywhere in this module.

Who can use it
  - Professional plan: user_plans.plan = 'professional' with a live status (plans.status_is_pro: active,
    trialing, or past_due within the grace period). The billing code owns that row; this module only reads it.
  - The 14-day workspace trial: one per account, adults only (checked by the endpoint), stored in
    user_workspace.trial_started_at / trial_ends_at. The paid Professional checkout (billing.py) shows up as
    plan 'professional' with status 'trialing' or 'active'. No double trials: a Stripe trial is recorded here too
    (record_stripe_trial), so it uses up the in-app trial, and checkout gives no new Stripe trial to an account
    that already had one (an in-app trial still running carries over to its end date instead).

Minimal data (privacy by design)
  A student folder holds a display name (first name or initials), graduation year and, optionally, SAT/ACT,
  state, ZIP, an income bracket (never an exact income), a yearly budget and an intended major. There are no
  fields for a student's email, phone, full name or birthdate, display names that look like full names are
  refused, and notes that contain email addresses, phone numbers, Social Security numbers or birthdates are
  refused too.

Encryption
  All folder fields are sealed together in user_students.profile_enc and each note in
  user_student_notes.body_enc with field_crypto (AES-256-GCM, key from PROFILE_ENCRYPTION_KEY via HKDF, like
  user_profiles). The associated data binds each value to the consultant's user id and the folder's random
  public id, so a ciphertext copied to another row or account does not decrypt. Without a key (local
  development) the same columns hold plain JSON, and migrate_encryption() seals them once a key is set.

Ownership
  Every query filters on the consultant's user id (and row-level security on app.user_id is a second layer).
  Folders are addressed by a random public id, never the serial id, and a folder that isn't yours is "not
  found", so ids can't be probed.

Retention
  Deleting the account deletes every folder, list, note, report link and activity row (accounts.delete_app_data).
  Folders of accounts that lost workspace access (trial over, subscription ended) are deleted after
  WORKSPACE_GRACE_DAYS (90) without access; the general inactive-account rule (730 days) also applies.
  Activity rows (no names or student data, only actions) are kept AUDIT_DAYS (365).
"""

import json
import logging
import os
import re
import secrets
import threading
from datetime import UTC, date, datetime, timedelta

from psycopg2.extras import RealDictCursor

import family_report
from clock import eastern_today
import federal_oversight
import field_crypto
import list_health
import plans
import school_list
from database import execute_sql, get_db_connection, table_exists
from presentation import DEADLINE_LABELS, mark_deadlines

logger = logging.getLogger(__name__)

PROFESSIONAL_PLAN = "professional"
TRIAL_DAYS = 14
MAX_STUDENTS = 500
MAX_SCHOOLS_PER_STUDENT = family_report.MAX_SCHOOLS  # 30: a family report shows the whole list
MAX_NOTES_PER_STUDENT = 200
NOTE_MAX_CHARS = 4000
MAX_REPORTS_PER_STUDENT = 5
WORKSPACE_GRACE_DAYS = int(os.getenv("WORKSPACE_GRACE_DAYS", "90"))
AUDIT_DAYS = 365
PASSED_DEADLINE_DAYS = 60  # the dashboard shows deadlines that passed in the last 60 days

# Income brackets (the College Scorecard's), stored as a key. Prices use the bracket's net price; a report shows
# the bracket label. The number is only a stand-in inside the bracket, used to pick the bracket's price column.
INCOME_BRACKETS = {
    "0_30k": (30_000, "$0-$30,000"),
    "30_48k": (48_000, "$30,001-$48,000"),
    "48_75k": (75_000, "$48,001-$75,000"),
    "75_110k": (110_000, "$75,001-$110,000"),
    "110k_plus": (150_000, "$110,001 and up"),
}
FIELDS = ("display_name", "grad_year", "sat", "act", "home_state", "home_zip", "income_bracket", "budget",
          "intended_major")
ACTIONS = {
    "trial_started": "Started the 14-day trial",
    "student_created": "Added a student",
    "student_updated": "Edited a student's details",
    "student_archived": "Archived a student",
    "student_restored": "Restored a student",
    "student_deleted": "Deleted a student folder",
    "note_deleted": "Deleted a note",
    "report_created": "Made a family report link",
    "report_revoked": "Turned off a family report link",
    "workspace_deleted": "Deleted every student folder",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_workspace (
    user_id TEXT PRIMARY KEY,
    trial_started_at TIMESTAMP,
    trial_ends_at TIMESTAMP,
    last_access_on DATE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS user_students (
    id SERIAL PRIMARY KEY,
    public_id TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    profile_enc TEXT NOT NULL,
    archived_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS user_students_user_idx ON user_students (user_id);
CREATE TABLE IF NOT EXISTS user_student_schools (
    student_id INTEGER NOT NULL REFERENCES user_students (id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    unitid INTEGER NOT NULL,
    added_at TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (student_id, unitid)
);
CREATE INDEX IF NOT EXISTS user_student_schools_user_idx ON user_student_schools (user_id);
CREATE TABLE IF NOT EXISTS user_student_notes (
    id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES user_students (id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    body_enc TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS user_student_notes_student_idx ON user_student_notes (student_id);
CREATE INDEX IF NOT EXISTS user_student_notes_user_idx ON user_student_notes (user_id);
-- What happened in a workspace (no names, notes or student details: an action, a folder reference, counts).
CREATE TABLE IF NOT EXISTS user_workspace_audit (
    id SERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    student_ref TEXT,
    detail TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS user_workspace_audit_user_idx ON user_workspace_audit (user_id, created_at);
"""

RLS_TABLES = ("user_workspace", "user_students", "user_student_schools", "user_student_notes",
              "user_workspace_audit")
RLS_SQL = "".join(f"""
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_rows ON {t};
CREATE POLICY own_rows ON {t}
    USING (user_id = current_setting('app.user_id', true))
    WITH CHECK (user_id = current_setting('app.user_id', true));
DROP POLICY IF EXISTS maintenance ON {t};
CREATE POLICY maintenance ON {t}
    USING (current_setting('app.maintenance', true) = 'on')
    WITH CHECK (current_setting('app.maintenance', true) = 'on');
""" for t in RLS_TABLES)

# Family report links made from a folder carry the folder's public id, so deleting the folder turns them off.
REPORTS_SQL = """
ALTER TABLE shared_reports ADD COLUMN IF NOT EXISTS student_ref TEXT;
CREATE INDEX IF NOT EXISTS shared_reports_student_idx ON shared_reports (user_id, student_ref);
"""


class WorkspaceError(ValueError):
    """A request the workspace refuses; the message is safe to show. field names the form field, if any."""

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.field = field


def ensure_tables() -> None:
    family_report.ensure_tables()
    with get_db_connection() as conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA_SQL)
        cursor.execute(RLS_SQL)
        cursor.execute(REPORTS_SQL)


def _run(user_id: str, sql: str, params: tuple = ()) -> list[dict]:
    """Run SQL as one consultant (row-level security sees only their rows)."""
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
            cursor.execute(sql, params)
            return [dict(r) for r in cursor.fetchall()] if cursor.description else []
    finally:
        conn.close()


def _maintenance(sql: str, params: tuple = ()) -> list[dict]:
    """Server-side jobs over every account (retention, encryption migration)."""
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT set_config('app.maintenance', 'on', true)")
            cursor.execute(sql, params)
            return [dict(r) for r in cursor.fetchall()] if cursor.description else []
    finally:
        conn.close()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


# ---------- Access: Professional plan or trial ----------

def professional_plan(user_id: str) -> bool:
    """True when the user has a live Professional subscription (the row the billing code writes)."""
    rows = execute_sql("SELECT plan, status, current_period_end, current_period_start FROM user_plans "
                       "WHERE user_id = %s", (user_id,))
    if not rows or rows[0]["plan"] != PROFESSIONAL_PLAN:
        return False
    row = rows[0]
    return plans.status_is_pro(row["status"], row["current_period_end"], row.get("current_period_start"))


def _workspace_row(user_id: str) -> dict | None:
    rows = _run(user_id, "SELECT trial_started_at, trial_ends_at, last_access_on FROM user_workspace "
                         "WHERE user_id = %s", (user_id,))
    return rows[0] if rows else None


_touched: set[tuple[str, date]] = set()
_touched_lock = threading.Lock()


def _touch(user_id: str) -> None:
    """Remember the last day the workspace was used (for the grace-period retention), once a day per process."""
    key = (user_id, eastern_today())
    with _touched_lock:
        if key in _touched:
            return
        if len(_touched) > 10000:
            _touched.clear()
        _touched.add(key)
    _run(user_id, "INSERT INTO user_workspace (user_id, last_access_on) VALUES (%s, CURRENT_DATE) "
                  "ON CONFLICT (user_id) DO UPDATE SET last_access_on = CURRENT_DATE", (user_id,))


def access(user_id: str, now: datetime | None = None, touch: bool = True) -> dict:
    """{allowed, reason, trial: {...}, trial_available, kept_until, student_count}.

    reason: "professional", "trial", "trial_ended" or "no_plan".
    """
    now = now or _now()
    row = _workspace_row(user_id)
    trial = None
    if row and row["trial_started_at"]:
        ends = row["trial_ends_at"]
        left = (ends - now).total_seconds()
        trial = {"started_at": row["trial_started_at"], "ends_at": ends, "active": left > 0,
                 "days_left": max(0, -(-int(left) // 86400)) if left > 0 else 0}
    if professional_plan(user_id):
        reason = "professional"
    elif trial and trial["active"]:
        reason = "trial"
    else:
        reason = "trial_ended" if trial else "no_plan"
    allowed = reason in ("professional", "trial")
    if allowed and touch:
        _touch(user_id)
    count = _run(user_id, "SELECT count(*) AS n FROM user_students WHERE user_id = %s", (user_id,))[0]["n"]
    kept_until = None
    if not allowed and count:
        last = (row or {}).get("last_access_on") or (trial["ends_at"].date() if trial else eastern_today())
        kept_until = last + timedelta(days=WORKSPACE_GRACE_DAYS)
    return {"allowed": allowed, "reason": reason, "trial": trial, "trial_available": trial is None and not allowed,
            "trial_days": TRIAL_DAYS, "student_count": int(count), "kept_until": kept_until,
            "max_students": MAX_STUDENTS}


def start_trial(user_id: str, now: datetime | None = None) -> dict:
    """Start the one 14-day trial this account gets. WorkspaceError if it already has access or used it."""
    now = now or _now()
    if professional_plan(user_id):
        raise WorkspaceError("Your Professional plan already includes the workspace.")
    row = _workspace_row(user_id)
    if row and row["trial_started_at"]:
        raise WorkspaceError("This account has already used its free trial.")
    _run(user_id, """
        INSERT INTO user_workspace (user_id, trial_started_at, trial_ends_at, last_access_on)
        VALUES (%s, %s, %s, CURRENT_DATE)
        ON CONFLICT (user_id) DO UPDATE SET trial_started_at = EXCLUDED.trial_started_at,
            trial_ends_at = EXCLUDED.trial_ends_at, last_access_on = CURRENT_DATE
        WHERE user_workspace.trial_started_at IS NULL
    """, (user_id, now, now + timedelta(days=TRIAL_DAYS)))
    audit(user_id, "trial_started")
    return access(user_id, now)


def trial_state(user_id: str, now: datetime | None = None) -> dict:
    """The account's free trial, for billing (no Stripe call): {"used": bool, "active": bool, "ends_at": datetime|None}.

    One free trial per account, whether it started here (no card) or in Stripe Checkout (record_stripe_trial)."""
    now = now or _now()
    row = _workspace_row(user_id)
    if not row or not row["trial_started_at"]:
        return {"used": False, "active": False, "ends_at": None}
    ends = row["trial_ends_at"]
    return {"used": True, "active": bool(ends and ends > now), "ends_at": ends}


def record_stripe_trial(user_id: str, started_at: datetime, ends_at: datetime | None) -> None:
    """A Stripe subscription with a free trial counts as this account's one trial (written by billing webhooks).

    Only fills an empty trial record: an earlier in-app trial keeps its own dates. Billing passes ends_at equal to
    started_at, so the record only marks the trial as used (access during a Stripe trial comes from the plan)."""
    _run(user_id, """
        INSERT INTO user_workspace (user_id, trial_started_at, trial_ends_at, last_access_on)
        VALUES (%s, %s, %s, CURRENT_DATE)
        ON CONFLICT (user_id) DO UPDATE SET trial_started_at = EXCLUDED.trial_started_at,
            trial_ends_at = EXCLUDED.trial_ends_at
        WHERE user_workspace.trial_started_at IS NULL
    """, (user_id, started_at, ends_at or started_at))


# ---------- Validation (minimal data) ----------

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
SSN_RE = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
BIRTH_RE = re.compile(r"\b(?:dob|d\.o\.b|date of birth|birth ?date|birthday|born on)\b", re.IGNORECASE)
NAME_TOKEN = re.compile(r"^[^\W\d_](?:[^\W\d_]|['.\-])*$")
CONTACT_MESSAGE = ("Leave out email addresses, phone numbers, Social Security numbers and birthdates. Keep "
                   "contact details in your own records.")
NAME_MESSAGE = 'Use a first name or initials, like "Maya", "Maya R." or "M.R.", never a full name.'


def contact_details(text: str) -> bool:
    """True when text looks like it holds contact or identity details the workspace must not store."""
    return bool(EMAIL_RE.search(text) or PHONE_RE.search(text) or SSN_RE.search(text) or BIRTH_RE.search(text))


def clean_display_name(value) -> str:
    name = " ".join(str(value or "").split())
    if not name:
        raise WorkspaceError("Add a first name or initials.", "display_name")
    if len(name) > 30 or "@" in name or any(c.isdigit() for c in name):
        raise WorkspaceError(NAME_MESSAGE, "display_name")
    tokens = name.split(" ")
    if len(tokens) > 2 or not all(NAME_TOKEN.match(t) for t in tokens):
        raise WorkspaceError(NAME_MESSAGE, "display_name")
    letters = [sum(c.isalpha() for c in t) for t in tokens]
    if len(tokens) == 2 and min(letters) > 2:  # "Maya Rodriguez": a full name
        raise WorkspaceError(NAME_MESSAGE, "display_name")
    return name


def _int_in(data: dict, field: str, lo: int, hi: int, label: str) -> int | None:
    value = data.get(field)
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise WorkspaceError(f"{label} must be a whole number from {lo:,} to {hi:,}.", field) from None
    if not lo <= number <= hi or (isinstance(value, float) and not value.is_integer()):
        raise WorkspaceError(f"{label} must be a whole number from {lo:,} to {hi:,}.", field)
    return number


def clean_student(data: dict, today: date | None = None) -> dict:
    """The stored folder fields, checked. Unknown keys (email, phone, birthdate...) are dropped, never stored."""
    year = (today or eastern_today()).year
    major = " ".join(str(data.get("intended_major") or "").split())[:100] or None
    if major and contact_details(major):
        raise WorkspaceError(CONTACT_MESSAGE, "intended_major")
    state = (data.get("home_state") or "").strip().upper() or None
    if state and not re.fullmatch(r"[A-Z]{2}", state):
        raise WorkspaceError("Use the two-letter state code, like CA.", "home_state")
    zip_code = (str(data.get("home_zip") or "")).strip() or None
    if zip_code and not re.fullmatch(r"\d{5}", zip_code):
        raise WorkspaceError("Enter a 5-digit ZIP code.", "home_zip")
    bracket = data.get("income_bracket") or None
    if bracket and bracket not in INCOME_BRACKETS:
        raise WorkspaceError("Choose an income range from the list.", "income_bracket")
    return {
        "display_name": clean_display_name(data.get("display_name")),
        "grad_year": _int_in(data, "grad_year", year - 1, year + 8, "Graduation year"),
        "sat": _int_in(data, "sat", 400, 1600, "SAT total"),
        "act": _int_in(data, "act", 1, 36, "ACT composite"),
        "home_state": state, "home_zip": zip_code, "income_bracket": bracket,
        "budget": _int_in(data, "budget", 0, 1_000_000, "Budget"),
        "intended_major": major,
    }


def clean_note(text) -> str:
    body = str(text or "").strip()
    if not body:
        raise WorkspaceError("Write something first.", "note")
    if len(body) > NOTE_MAX_CHARS:
        raise WorkspaceError(f"Notes can be up to {NOTE_MAX_CHARS:,} characters.", "note")
    if contact_details(body):
        raise WorkspaceError(CONTACT_MESSAGE, "note")
    return body


# ---------- Sealing ----------

def _profile_field(public_id: str) -> str:
    return f"user_students.profile:{public_id}"


def _note_field(public_id: str) -> str:
    return f"user_student_notes.body:{public_id}"


def _seal(value, user_id: str, field: str) -> str:
    if field_crypto.enabled():
        return field_crypto.encrypt_json(value, user_id, field)
    return json.dumps(value, separators=(",", ":"))


def _open(value: str, user_id: str, field: str):
    """The sealed value, or None when it can't be read (wrong or missing key). Never logs the value."""
    try:
        if field_crypto.is_encrypted(value):
            return field_crypto.decrypt_json(value, user_id, field)
        return json.loads(value)
    except (field_crypto.DecryptError, ValueError) as e:
        logger.error("Workspace value can't be opened (%s)", type(e).__name__)
        return None


def _view(user_id: str, row: dict) -> dict:
    """A folder as the API shows it (public id only; the serial id stays in _pk for internal queries)."""
    opened = _open(row["profile_enc"], user_id, _profile_field(row["public_id"]))
    profile = {f: (opened or {}).get(f) for f in FIELDS}
    if opened is None:
        profile["display_name"] = "Locked folder"
    bracket = INCOME_BRACKETS.get(profile.get("income_bracket") or "")
    return {"id": row["public_id"], "_pk": row["id"], **profile,
            "income_label": bracket[1] if bracket else None, "locked": opened is None,
            "archived": row["archived_at"] is not None, "archived_at": row["archived_at"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def public(student: dict) -> dict:
    return {k: v for k, v in student.items() if not k.startswith("_")}


def list_profile(student: dict) -> dict:
    """The folder as a list-builder profile: scores, the bracket's stand-in income, budget, state, ZIP, major."""
    bracket = INCOME_BRACKETS.get(student.get("income_bracket") or "")
    return {"sat": student.get("sat"), "act": student.get("act"),
            "family_income": bracket[0] if bracket else None, "budget": student.get("budget"),
            "home_state": student.get("home_state"), "home_zip": student.get("home_zip"),
            "intended_major": student.get("intended_major")}


# ---------- Activity (audit) ----------

def audit(user_id: str, action: str, student_ref: str | None = None, detail: str | None = None) -> None:
    """Record an action. Never pass names, notes or student details: only counts and the folder reference."""
    try:
        _run(user_id, "INSERT INTO user_workspace_audit (user_id, action, student_ref, detail) VALUES (%s, %s, %s, %s)",
             (user_id, action, student_ref, detail))
    except Exception as e:  # never fail the action itself over its log line
        logger.error("Workspace activity not recorded: %s", type(e).__name__)


def activity(user_id: str, limit: int = 100) -> list[dict]:
    rows = _run(user_id, "SELECT action, student_ref, detail, created_at FROM user_workspace_audit "
                         "WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT %s", (user_id, limit))
    for row in rows:
        row["label"] = ACTIONS.get(row["action"], row["action"])
    return rows


# ---------- Student folders ----------

_SELECT = "SELECT id, public_id, profile_enc, archived_at, created_at, updated_at FROM user_students"


def list_students(user_id: str, include_archived: bool = True) -> list[dict]:
    where = "" if include_archived else " AND archived_at IS NULL"
    rows = _run(user_id, f"{_SELECT} WHERE user_id = %s{where} ORDER BY created_at", (user_id,))
    return [_view(user_id, r) for r in rows]


def get_student(user_id: str, public_id: str) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,40}", public_id or ""):
        return None
    rows = _run(user_id, f"{_SELECT} WHERE public_id = %s AND user_id = %s", (public_id, user_id))
    return _view(user_id, rows[0]) if rows else None


def create_student(user_id: str, data: dict) -> dict:
    profile = clean_student(data)
    count = _run(user_id, "SELECT count(*) AS n FROM user_students WHERE user_id = %s", (user_id,))[0]["n"]
    if count >= MAX_STUDENTS:
        raise WorkspaceError(f"A workspace holds up to {MAX_STUDENTS} students. Delete folders you no longer need.")
    public_id = secrets.token_urlsafe(12)
    rows = _run(user_id, "INSERT INTO user_students (public_id, user_id, profile_enc) VALUES (%s, %s, %s) "
                         "RETURNING id, public_id, profile_enc, archived_at, created_at, updated_at",
                (public_id, user_id, _seal(profile, user_id, _profile_field(public_id))))
    audit(user_id, "student_created", public_id)
    return _view(user_id, rows[0])


def update_student(user_id: str, student: dict, data: dict) -> dict:
    profile = clean_student(data)
    rows = _run(user_id, "UPDATE user_students SET profile_enc = %s, updated_at = NOW() WHERE id = %s AND user_id = %s "
                         "RETURNING id, public_id, profile_enc, archived_at, created_at, updated_at",
                (_seal(profile, user_id, _profile_field(student["id"])), student["_pk"], user_id))
    audit(user_id, "student_updated", student["id"])
    return _view(user_id, rows[0])


def set_archived(user_id: str, student: dict, archived: bool) -> dict:
    rows = _run(user_id, "UPDATE user_students SET archived_at = CASE WHEN %s THEN COALESCE(archived_at, NOW()) END, "
                         "updated_at = NOW() WHERE id = %s AND user_id = %s "
                         "RETURNING id, public_id, profile_enc, archived_at, created_at, updated_at",
                (archived, student["_pk"], user_id))
    audit(user_id, "student_archived" if archived else "student_restored", student["id"])
    return _view(user_id, rows[0])


def delete_student(user_id: str, student: dict) -> dict:
    """Delete a folder with its list, notes and report links. Returns what was deleted (counts only)."""
    pk = student["_pk"]
    schools = _run(user_id, "DELETE FROM user_student_schools WHERE student_id = %s AND user_id = %s RETURNING unitid",
                   (pk, user_id))
    notes = _run(user_id, "DELETE FROM user_student_notes WHERE student_id = %s AND user_id = %s RETURNING id",
                 (pk, user_id))
    reports = family_report._run("DELETE FROM shared_reports WHERE user_id = %s AND student_ref = %s RETURNING id",
                                 (user_id, student["id"]))
    _run(user_id, "DELETE FROM user_students WHERE id = %s AND user_id = %s", (pk, user_id))
    counts = {"schools": len(schools), "notes": len(notes), "reports": len(reports)}
    audit(user_id, "student_deleted", student["id"],
          f"{counts['schools']} schools, {counts['notes']} notes, {counts['reports']} report links")
    return counts


# ---------- Each student's school list ----------

def school_ids(user_id: str, student: dict) -> list[int]:
    rows = _run(user_id, "SELECT unitid FROM user_student_schools WHERE student_id = %s AND user_id = %s "
                         "ORDER BY added_at, unitid", (student["_pk"], user_id))
    return [r["unitid"] for r in rows]


def add_school(user_id: str, student: dict, unitid: int) -> bool:
    """Add a school to the student's list (True), or False when it was already there."""
    if not execute_sql("SELECT 1 FROM schools WHERE id = %s LIMIT 1", (unitid,)):
        raise WorkspaceError("School not found.")
    ids = school_ids(user_id, student)
    if unitid in ids:
        return False
    if len(ids) >= MAX_SCHOOLS_PER_STUDENT:
        raise WorkspaceError(f"A student's list holds up to {MAX_SCHOOLS_PER_STUDENT} schools.")
    _run(user_id, "INSERT INTO user_student_schools (student_id, user_id, unitid) VALUES (%s, %s, %s) "
                  "ON CONFLICT DO NOTHING", (student["_pk"], user_id, unitid))
    _run(user_id, "UPDATE user_students SET updated_at = NOW() WHERE id = %s AND user_id = %s",
         (student["_pk"], user_id))
    return True


def remove_school(user_id: str, student: dict, unitid: int) -> bool:
    removed = _run(user_id, "DELETE FROM user_student_schools WHERE student_id = %s AND user_id = %s AND unitid = %s "
                            "RETURNING unitid", (student["_pk"], user_id, unitid))
    if removed:
        _run(user_id, "UPDATE user_students SET updated_at = NOW() WHERE id = %s AND user_id = %s",
             (student["_pk"], user_id))
    return bool(removed)


def suggest(student: dict, filters: dict, per_category: int) -> dict:
    """A reach / match / safety list from the student's folder plus the filters given (nothing is stored)."""
    profile = {**list_profile(student), **filters}
    profile["states"] = [s.upper() for s in profile.get("states") or []]
    result = school_list.build_school_list(profile, per_category)
    shown = [s for c in school_list.CATEGORIES for s in result[c]]
    try:
        result["health"] = list_health.check(shown, profile)
    except Exception as e:  # the list is still useful without the check
        logger.error("Workspace health check failed: %s", type(e).__name__)
        result["health"] = None
    return result


# ---------- Notes ----------

def list_notes(user_id: str, student: dict) -> list[dict]:
    rows = _run(user_id, "SELECT id, body_enc, created_at, updated_at FROM user_student_notes "
                         "WHERE student_id = %s AND user_id = %s ORDER BY created_at DESC, id DESC",
                (student["_pk"], user_id))
    field = _note_field(student["id"])
    notes = []
    for row in rows:
        body = _open(row["body_enc"], user_id, field)
        notes.append({"id": row["id"], "text": body if isinstance(body, str) else None, "locked": body is None,
                      "created_at": row["created_at"], "updated_at": row["updated_at"]})
    return notes


def add_note(user_id: str, student: dict, text) -> dict:
    body = clean_note(text)
    count = _run(user_id, "SELECT count(*) AS n FROM user_student_notes WHERE student_id = %s AND user_id = %s",
                 (student["_pk"], user_id))[0]["n"]
    if count >= MAX_NOTES_PER_STUDENT:
        raise WorkspaceError(f"A student folder holds up to {MAX_NOTES_PER_STUDENT} notes.")
    row = _run(user_id, "INSERT INTO user_student_notes (student_id, user_id, body_enc) VALUES (%s, %s, %s) "
                        "RETURNING id, created_at, updated_at",
               (student["_pk"], user_id, _seal(body, user_id, _note_field(student["id"]))))[0]
    _run(user_id, "UPDATE user_students SET updated_at = NOW() WHERE id = %s AND user_id = %s",
         (student["_pk"], user_id))
    return {"id": row["id"], "text": body, "locked": False, "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


def update_note(user_id: str, student: dict, note_id: int, text) -> dict | None:
    body = clean_note(text)
    rows = _run(user_id, "UPDATE user_student_notes SET body_enc = %s, updated_at = NOW() "
                         "WHERE id = %s AND student_id = %s AND user_id = %s RETURNING id, created_at, updated_at",
                (_seal(body, user_id, _note_field(student["id"])), note_id, student["_pk"], user_id))
    if not rows:
        return None
    return {"id": rows[0]["id"], "text": body, "locked": False, "created_at": rows[0]["created_at"],
            "updated_at": rows[0]["updated_at"]}


def delete_note(user_id: str, student: dict, note_id: int) -> bool:
    deleted = bool(_run(user_id, "DELETE FROM user_student_notes WHERE id = %s AND student_id = %s AND user_id = %s "
                                 "RETURNING id", (note_id, student["_pk"], user_id)))
    if deleted:
        audit(user_id, "note_deleted", student["id"])
    return deleted


# ---------- Family reports ----------

def list_reports(user_id: str, student: dict) -> list[dict]:
    return family_report._run(
        "SELECT id, created_at, expires_at, school_count FROM shared_reports "
        "WHERE user_id = %s AND student_ref = %s AND expires_at > NOW() ORDER BY created_at DESC",
        (user_id, student["id"]))


def create_report(user_id: str, student: dict) -> dict:
    """An expiring, revocable family report link for the student's list (shows the income bracket, no name)."""
    if len(list_reports(user_id, student)) >= MAX_REPORTS_PER_STUDENT:
        raise WorkspaceError(f"This student has {MAX_REPORTS_PER_STUDENT} active report links. Turn one off first.")
    ids = school_ids(user_id, student)
    if not ids:
        raise WorkspaceError("Add at least one school to this student's list first.")
    profile = list_profile(student)
    items = school_list.schools_for_ids(ids, profile)
    payload = {"source": "student", "school_ids": ids,
               "categories": {str(s["id"]): s["category"] for s in items if s.get("category")},
               **{k: profile.get(k) for k in ("family_income", "budget", "home_state", "sat", "act")}}
    created = family_report.create(user_id, payload)
    family_report._run("UPDATE shared_reports SET student_ref = %s WHERE id = %s AND user_id = %s",
                       (student["id"], created["id"], user_id))
    audit(user_id, "report_created", student["id"], f"{created['school_count']} schools")
    return created


def revoke_report(user_id: str, student: dict, report_id: int) -> bool:
    revoked = bool(family_report._run(
        "DELETE FROM shared_reports WHERE id = %s AND user_id = %s AND student_ref = %s RETURNING id",
        (report_id, user_id, student["id"])))
    if revoked:
        audit(user_id, "report_revoked", student["id"])
    return revoked


# ---------- One student's folder ----------

def _deadline_rows(ids: list[int]) -> list[dict]:
    try:
        if not ids or not table_exists("school_deadlines"):
            return []
        return mark_deadlines(execute_sql(
            "SELECT unitid, deadline_type, deadline_date, notes, cycle FROM school_deadlines WHERE unitid = ANY(%s)",
            (ids,)))
    except Exception as e:  # noqa: BLE001 - no deadlines: the rest still works
        logger.error("Workspace deadlines failed: %s", type(e).__name__)
        return []


def _deadline_view(row: dict) -> dict:
    notes = str(row.get("notes") or "").lower()
    label = DEADLINE_LABELS.get(row["deadline_type"], str(row["deadline_type"] or "Deadline").replace("_", " ").title())
    if "binding" in notes and "non-binding" not in notes:
        label += " (binding)"
    return {"type": row["deadline_type"], "label": label, "date": row.get("deadline_date"),
            "passed": bool(row.get("passed")), "cycle": row.get("cycle")}


def student_detail(user_id: str, student: dict, today: date | None = None) -> dict:
    today = today or eastern_today()
    ids = school_ids(user_id, student)
    profile = list_profile(student)
    schools = school_list.schools_for_ids(ids, profile) if ids else []
    badges = federal_oversight.oversight(ids) if ids else {}
    by_school: dict[int, list[dict]] = {}
    for row in _deadline_rows(ids):
        by_school.setdefault(row["unitid"], []).append(_deadline_view(row))
    for school in schools:
        school["oversight"] = badges.get(school["id"], [])
        school["deadlines"] = by_school.get(school["id"], [])
    health = list_health.check(schools, profile, today=today, badges=badges)
    _, bracket = school_list.income_column(profile.get("family_income"))
    return {"student": public(student), "schools": schools, "health": health, "bracket": bracket,
            "notes": list_notes(user_id, student), "reports": list_reports(user_id, student),
            "limits": {"schools": MAX_SCHOOLS_PER_STUDENT, "notes": MAX_NOTES_PER_STUDENT,
                       "reports": MAX_REPORTS_PER_STUDENT}}


# ---------- Dashboard across students ----------

def dashboard(user_id: str, include_archived: bool = False, today: date | None = None) -> dict:
    """Every student with list counts, health warnings and next deadline, plus all deadlines across students.

    Built with a fixed number of queries whatever the number of students (one per income bracket for the
    schools, one for deadlines, one for federal oversight, a few for the health check's shared lookups).
    """
    today = today or eastern_today()
    students = list_students(user_id, include_archived=True)
    ids_by_pk: dict[int, list[int]] = {}
    for row in _run(user_id, "SELECT student_id, unitid FROM user_student_schools WHERE user_id = %s "
                             "ORDER BY added_at, unitid", (user_id,)):
        ids_by_pk.setdefault(row["student_id"], []).append(row["unitid"])
    notes = {r["student_id"]: r["n"] for r in _run(
        user_id, "SELECT student_id, count(*) AS n FROM user_student_notes WHERE user_id = %s GROUP BY student_id",
        (user_id,))}
    shown = [s for s in students if include_archived or not s["archived"]]
    active_ids = sorted({i for s in shown for i in ids_by_pk.get(s["_pk"], [])})
    items = school_list.schools_for_many([(s["_pk"], ids_by_pk.get(s["_pk"], []), list_profile(s)) for s in shown])
    badges = federal_oversight.oversight(active_ids) if active_ids else {}
    context = list_health.shared_context(active_ids, today) if active_ids else None
    deadline_rows = _deadline_rows(active_ids)
    deadlines_by_school: dict[int, list[dict]] = {}
    for row in deadline_rows:
        deadlines_by_school.setdefault(row["unitid"], []).append(row)

    rows, deadlines = [], []
    for student in shown:
        schools = items.get(student["_pk"], [])
        names = {s["id"]: s["name"] for s in schools}
        health = list_health.check(schools, list_profile(student), today=today, badges=badges, context=context) \
            if schools else None
        flags = health["flags"] if health else []
        upcoming = []
        for school_id in names:
            for row in deadlines_by_school.get(school_id, []):
                day = row.get("deadline_date")
                if day is None or (row["passed"] and (today - day).days > PASSED_DEADLINE_DAYS):
                    continue
                entry = {"student_id": student["id"], "student": student["display_name"], "school_id": school_id,
                         "school": names[school_id], **_deadline_view(row)}
                if not student["archived"]:
                    deadlines.append(entry)
                if not row["passed"]:
                    upcoming.append(entry)
        upcoming.sort(key=lambda d: d["date"])
        categories = {c: sum(1 for s in schools if s.get("category") == c) for c in school_list.CATEGORIES}
        rows.append({
            **{k: v for k, v in public(student).items() if k in ("id", "display_name", "grad_year", "archived",
                                                                  "locked", "updated_at", "created_at")},
            "school_count": len(ids_by_pk.get(student["_pk"], [])), "note_count": notes.get(student["_pk"], 0),
            "categories": categories,
            "warnings": sum(1 for f in flags if f["level"] == "warning"),
            "cautions": sum(1 for f in flags if f["level"] == "caution"),
            "flags": [{"level": f["level"], "title": f["title"], "code": f["code"]} for f in flags[:4]],
            "flag_count": len(flags),
            "next_deadline": ({k: upcoming[0][k] for k in ("school", "label", "date")} if upcoming else None),
        })
    deadlines.sort(key=lambda d: (d["passed"], d["date"] if not d["passed"] else date.max - d["date"]))
    active = [r for r in rows if not r["archived"]]
    soon = today + timedelta(days=30)
    counts = {
        "students": len(active), "archived": sum(1 for s in students if s["archived"]),
        "schools": sum(r["school_count"] for r in active),
        "deadlines_30_days": sum(1 for d in deadlines if not d["passed"] and d["date"] <= soon),
        "students_with_warnings": sum(1 for r in active if r["warnings"]),
    }
    years = (context or {}).get("years") or {}
    return {"students": rows, "deadlines": deadlines, "counts": counts, "checked_on": today,
            "deadline_source": {"source": "Colleges' own admissions pages, checked by CollegeCopilot",
                                "year": years.get("school_deadlines")},
            "max_students": MAX_STUDENTS}


# ---------- Deleting and retention ----------

def delete_all(user_id: str, log: bool = False) -> dict:
    """Delete every folder, list, note, report link made from a folder and (unless log) the activity rows."""
    counts = {"students": len(_run(user_id, "SELECT id FROM user_students WHERE user_id = %s", (user_id,)))}
    try:
        family_report._run("DELETE FROM shared_reports WHERE user_id = %s AND student_ref IS NOT NULL", (user_id,))
    except Exception as e:  # noqa: BLE001 - table or column missing: nothing to delete
        logger.error("Workspace report cleanup skipped: %s", type(e).__name__)
    _run(user_id, "DELETE FROM user_student_notes WHERE user_id = %s", (user_id,))
    _run(user_id, "DELETE FROM user_student_schools WHERE user_id = %s", (user_id,))
    _run(user_id, "DELETE FROM user_students WHERE user_id = %s", (user_id,))
    if log:
        audit(user_id, "workspace_deleted", None, f"{counts['students']} folders")
    return counts


def delete_account_data(user_id: str) -> None:
    """Account deletion: everything, including the trial record and the activity log."""
    try:
        delete_all(user_id)
        _run(user_id, "DELETE FROM user_workspace_audit WHERE user_id = %s", (user_id,))
        _run(user_id, "DELETE FROM user_workspace WHERE user_id = %s", (user_id,))
    except Exception as e:
        import psycopg2

        if isinstance(e, psycopg2.errors.UndefinedTable):  # never created on this database
            return
        raise


def delete_lapsed(days: int | None = None) -> int:
    """Delete the folders of accounts without workspace access for `days` (trial over, subscription ended)."""
    days = WORKSPACE_GRACE_DAYS if days is None else days
    if days <= 0:
        return 0
    rows = _maintenance("""
        SELECT DISTINCT s.user_id FROM user_students s LEFT JOIN user_workspace w ON w.user_id = s.user_id
        WHERE COALESCE(w.last_access_on, w.trial_ends_at::date,
                       (SELECT max(updated_at)::date FROM user_students x WHERE x.user_id = s.user_id))
              < CURRENT_DATE - %s
    """, (days,))
    removed = 0
    for row in rows:
        if access(row["user_id"], touch=False)["allowed"]:
            continue  # a paying Professional who just hasn't opened the workspace lately
        delete_all(row["user_id"])
        audit(row["user_id"], "workspace_deleted", None, "access ended more than %s days ago" % days)
        removed += 1
    return removed


def delete_old_activity(days: int = AUDIT_DAYS) -> int:
    return len(_maintenance("DELETE FROM user_workspace_audit WHERE created_at < NOW() - make_interval(days => %s) "
                            "RETURNING id", (days,)))


def migrate_encryption(only_user: str | None = None) -> int:
    """With a key set: seal folders and notes still stored as plain JSON, and re-seal ones on an old key.

    Runs at startup over every account (only_user limits it to one account, for tests)."""
    key_id = field_crypto.current_key_id()
    if not key_id:
        return 0
    current = f"{field_crypto.PREFIX}{key_id}:%"
    scope, params = (" AND {t}user_id = %s", (only_user,)) if only_user else ("", ())
    done = 0
    for row in _maintenance("SELECT id, user_id, public_id, profile_enc FROM user_students "
                            "WHERE profile_enc NOT LIKE %s" + scope.format(t=""), (current, *params)):
        value = _open(row["profile_enc"], row["user_id"], _profile_field(row["public_id"]))
        if value is None:
            continue
        _run(row["user_id"], "UPDATE user_students SET profile_enc = %s WHERE id = %s AND user_id = %s",
             (_seal(value, row["user_id"], _profile_field(row["public_id"])), row["id"], row["user_id"]))
        done += 1
    for row in _maintenance("SELECT n.id, n.user_id, s.public_id, n.body_enc FROM user_student_notes n "
                            "JOIN user_students s ON s.id = n.student_id WHERE n.body_enc NOT LIKE %s"
                            + scope.format(t="n."), (current, *params)):
        value = _open(row["body_enc"], row["user_id"], _note_field(row["public_id"]))
        if value is None:
            continue
        _run(row["user_id"], "UPDATE user_student_notes SET body_enc = %s WHERE id = %s AND user_id = %s",
             (_seal(value, row["user_id"], _note_field(row["public_id"])), row["id"], row["user_id"]))
        done += 1
    if done:
        logger.info("Workspace encryption: sealed %s value(s) with key %s", done, key_id)
    return done
