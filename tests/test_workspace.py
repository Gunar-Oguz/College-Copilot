"""
Professional workspace (backend/workspace.py, /me/workspace/*, frontend/workspace.html): access (plan and trial),
minimal data and validation, encryption of folders and notes, ownership on every route, the dashboard (correct
and fast with 200 students), family reports per student, audit-friendly deletes and retention.

Tests marked needs_db use the local PostgreSQL database (never production); CI has none, so they skip there.
"""

import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import accounts
import database
import family_report
import field_crypto
import list_health
import main
import plans
import school_list
import user_data
import workspace
from database import get_db_connection

ROOT = Path(__file__).resolve().parents[1]
ADULT = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "18_plus"}
TEEN = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}
KEY = "w" * 48


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")


# ---------- Minimal data and validation (no database) ----------

@pytest.mark.parametrize("name", ["Maya", "Maya R.", "M.R.", "MR", "Jean-Luc", "O'Neil", "Zoë", "A. Kim", "José M"])
def test_first_names_and_initials_are_accepted(name):
    assert workspace.clean_display_name(f"  {name} ") == name


@pytest.mark.parametrize("name", ["Maya Rodriguez", "Ann Lee", "Maya R. Lopez", "maya@example.com", "Maya 2",
                                  "555-123-4567", "", "   ", "x" * 31, "Maya_R"])
def test_full_names_contacts_and_junk_are_refused(name):
    with pytest.raises(workspace.WorkspaceError) as err:
        workspace.clean_display_name(name)
    assert err.value.field == "display_name"


def test_only_the_minimal_fields_are_ever_kept():
    cleaned = workspace.clean_student({
        "display_name": "Maya R.", "grad_year": date.today().year + 1, "sat": 1350, "act": "", "home_state": "ca",
        "home_zip": "94110", "income_bracket": "48_75k", "budget": 30000, "intended_major": "  Biology ",
        "email": "maya@example.com", "phone": "415-555-0100", "birthdate": "2009-04-01", "full_name": "Maya Rodriguez",
    }, today=date(2026, 12, 26))
    assert set(cleaned) == set(workspace.FIELDS)
    assert cleaned["home_state"] == "CA" and cleaned["act"] is None and cleaned["intended_major"] == "Biology"
    assert "maya@example.com" not in str(cleaned) and "2009" not in str(cleaned)


@pytest.mark.parametrize("field,value", [("sat", 1700), ("sat", 399), ("act", 37), ("grad_year", 2010),
                                         ("home_state", "California"), ("home_zip", "9411"), ("income_bracket", "rich"),
                                         ("budget", -5), ("sat", "abc"), ("intended_major", "call 415-555-0100")])
def test_bad_values_name_their_field(field, value):
    with pytest.raises(workspace.WorkspaceError) as err:
        workspace.clean_student({"display_name": "Maya", field: value}, today=date(2026, 12, 26))
    assert err.value.field == field


def test_the_api_model_has_no_contact_or_identity_fields():
    fields = set(main.StudentRequest.model_fields)
    assert fields == set(workspace.FIELDS)
    assert not fields & {"email", "phone", "full_name", "last_name", "birthdate", "date_of_birth", "address"}


@pytest.mark.parametrize("text", ["Email maya@example.com", "Call (415) 555-0100", "SSN 123-45-6789", "DOB 4/1/2009",
                                  "Her birthday is in May", "date of birth: 2009"])
def test_notes_with_contact_or_identity_details_are_refused(text):
    with pytest.raises(workspace.WorkspaceError):
        workspace.clean_note(text)


def test_ordinary_notes_with_numbers_and_dates_are_fine():
    note = "Visit on 3/14. SAT retake Oct 4; aim 1450. Budget about $30,000. ED to Rice by Nov 1."
    assert workspace.clean_note(note) == note
    with pytest.raises(workspace.WorkspaceError):
        workspace.clean_note("   ")
    with pytest.raises(workspace.WorkspaceError):
        workspace.clean_note("x" * (workspace.NOTE_MAX_CHARS + 1))


def test_folder_values_are_sealed_and_bound_to_user_and_folder(monkeypatch):
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    sealed = workspace._seal({"display_name": "Maya"}, "user-a", workspace._profile_field("folder1"))
    assert sealed.startswith("enc:v1:") and "Maya" not in sealed
    assert workspace._open(sealed, "user-a", workspace._profile_field("folder1")) == {"display_name": "Maya"}
    assert workspace._open(sealed, "user-b", workspace._profile_field("folder1")) is None  # other account
    assert workspace._open(sealed, "user-a", workspace._profile_field("folder2")) is None  # other folder
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY")
    assert workspace._open(sealed, "user-a", workspace._profile_field("folder1")) is None  # key gone: locked


def test_list_profile_uses_the_bracket_never_an_exact_income():
    student = {"sat": 1300, "income_bracket": "30_48k", "budget": 20000, "home_state": "TX"}
    profile = workspace.list_profile(student)
    column, label = school_list.income_column(profile["family_income"])
    assert column == "cost_net_price_income_30_48k" and label == "$30,001-$48,000"
    for key, (stand_in, bracket_label) in workspace.INCOME_BRACKETS.items():
        assert school_list.income_column(stand_in)[1] == bracket_label, key


# ---------- Endpoints without a database: access, CSRF, adults only ----------

@pytest.fixture
def api(monkeypatch):
    users = {"tok-pro": ("consultant-a", ADULT), "tok-teen": ("teen-a", TEEN)}

    def fake_get_user(token):
        if token not in users:
            raise user_data.AuthError("Please sign in")
        user_id, meta = users[token]
        return {"id": user_id, "email": f"{user_id}@example.test", "user_metadata": meta}

    monkeypatch.setattr(user_data, "get_user", fake_get_user)
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    main.rate_limiter.clear()
    yield TestClient(main.app)
    main.rate_limiter.clear()


def test_workspace_routes_need_sign_in_and_the_plan(api, monkeypatch):
    assert api.get("/me/workspace/dashboard").status_code == 401
    monkeypatch.setattr(workspace, "access", lambda user_id, **kw: {"allowed": False, "reason": "no_plan"})
    res = api.get("/me/workspace/dashboard", headers={"Authorization": "Bearer tok-pro"})
    assert res.status_code == 402 and res.json()["detail"]["workspace"] is True
    for method, path in [("post", "/me/workspace/students"), ("get", "/me/workspace/students/abcdefgh12"),
                         ("delete", "/me/workspace/students/abcdefgh12"), ("get", "/me/workspace/activity"),
                         ("put", "/me/workspace/students/abcdefgh12/schools/110662")]:
        kwargs = {"json": {"display_name": "Maya"}} if method == "post" else {}
        res = getattr(api, method)(path, headers={"Authorization": "Bearer tok-pro"}, **kwargs)
        assert res.status_code == 402, path


def test_writes_from_another_site_are_refused(api, monkeypatch):
    monkeypatch.setattr(workspace, "access", lambda user_id, **kw: {"allowed": True, "reason": "professional"})
    called = []
    monkeypatch.setattr(workspace, "create_student", lambda *a: called.append(a))
    res = api.post("/me/workspace/students", json={"display_name": "Maya"},
                   headers={"Authorization": "Bearer tok-pro", "Origin": "https://evil.example"})
    assert res.status_code == 403 and not called
    res = api.delete("/me/workspace", headers={"Authorization": "Bearer tok-pro", "Origin": "https://evil.example"})
    assert res.status_code == 403


def test_only_adults_can_start_a_trial(api, monkeypatch):
    started = []
    monkeypatch.setattr(workspace, "start_trial", lambda user_id: started.append(user_id) or {"allowed": True})
    monkeypatch.setattr(accounts, "note_age_group", lambda user_id, metadata: None)
    monkeypatch.setattr(accounts, "was_minor", lambda user_id: False)
    assert api.post("/me/workspace/trial", headers={"Authorization": "Bearer tok-teen"}).status_code == 403
    assert api.post("/me/workspace/trial", headers={"Authorization": "Bearer tok-pro"}).status_code == 200
    assert started == ["consultant-a"]


def test_workspace_routes_are_never_cached(api, monkeypatch):
    monkeypatch.setattr(workspace, "access", lambda user_id, **kw: {"allowed": False, "reason": "no_plan"})
    res = api.get("/me/workspace/access", headers={"Authorization": "Bearer tok-pro"})
    assert res.headers["cache-control"] == "no-store"


def test_workspace_routes_are_rate_limited(api, monkeypatch):
    monkeypatch.setattr(main.rate_limiter, "limit", 2)
    monkeypatch.setattr(workspace, "access", lambda user_id, **kw: {"allowed": False, "reason": "no_plan"})
    codes = [api.get("/me/workspace/access", headers={"Authorization": "Bearer tok-pro"}).status_code
             for _ in range(10)]
    assert 429 in codes


# ---------- Page, navigation and design rules ----------

def test_workspace_page_is_served_with_security_headers(api):
    res = api.get("/workspace")
    assert res.status_code == 200 and "Content-Security-Policy" in res.headers
    page = res.text
    assert '<html lang="en">' in page and 'class="skip-link"' in page and page.count("<h1") >= 1
    assert "theme-auto" in page and "/static/workspace.css" in page and "/static/workspace.js" in page
    assert "first name or initials" in page.lower() and "never a full name" in page.lower()
    form = page[page.index('id="student-form"'):page.index("</form>", page.index('id="student-form"'))]
    for forbidden in ('type="email"', 'type="tel"', 'type="date"', "email", "phone", "birth", "last name"):
        assert forbidden not in re.sub(r'<span class="field-help".*?</span>', "", form, flags=re.S).lower(), forbidden
    fields = set(re.findall(r'<(?:input|select|textarea)[^>]*id="(sd-[\w-]+)"', form))
    assert fields == {"sd-name", "sd-grad", "sd-state", "sd-sat", "sd-act", "sd-zip", "sd-income", "sd-budget",
                      "sd-major"}


def test_workspace_files_use_tokens_and_no_new_external_resources():
    css = (ROOT / "frontend/static/workspace.css").read_text()
    js = (ROOT / "frontend/static/workspace.js").read_text()
    html = (ROOT / "frontend/workspace.html").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)
    for text in (css, js):
        assert "//cdn" not in text and "googleapis" not in text and "http://" not in text and "https://" not in text
    external = set(re.findall(r'(?:src|href)="(https?://[^"]+)"', html))
    assert external == {"https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.49.4/dist/umd/supabase.min.js"}
    assert "@media (min-width: 641px)" in css and "@media (max-width: 640px)" in css
    assert "anthropic" not in js.lower() and "/ask" not in js


def test_navigation_shows_students_to_professional_users_only():
    auth = (ROOT / "frontend/static/auth.js").read_text()
    assert '{ key: "workspace", label: "Students", href: "/workspace", professional: true }' in auth
    assert "plan.workspace?.allowed" in auth and '"/workspace"' in auth


def test_subscription_reports_workspace_access(api, monkeypatch):
    monkeypatch.setattr(workspace, "access", lambda user_id, **kw: {"allowed": True, "reason": "trial",
                                                                    "trial": {"days_left": 9}})
    monkeypatch.setattr(plans, "get_plan", lambda user_id: {"plan": "free", "status": None})
    monkeypatch.setattr(plans, "limits_for", lambda user_id: {})
    monkeypatch.setattr(plans, "questions_today", lambda key: 0)
    monkeypatch.setattr(plans, "questions_this_month", lambda *a, **kw: 0)
    monkeypatch.setattr(accounts, "note_age_group", lambda user_id, metadata: None)
    monkeypatch.setattr(accounts, "was_minor", lambda user_id: False)
    body = api.get("/api/subscription", headers={"Authorization": "Bearer tok-pro"}).json()
    assert body["workspace"] == {"allowed": True, "reason": "trial", "days_left": 9}
    assert api.get("/api/subscription").json()["workspace"] is None


def test_copy_script_never_touches_workspace_tables():
    script = (ROOT / "scripts/copy_to_production.sh").read_text()
    for table in workspace.RLS_TABLES:
        assert table in script, table
        assert database.is_app_table(table)


# ---------- With the local database ----------

def sql(statement: str, params: tuple = ()) -> list[tuple]:
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall() if cursor.description else []
    finally:
        conn.close()


def _school_ids(n: int, with_deadlines: bool = False) -> list[int]:
    if with_deadlines:
        rows = database.execute_sql(
            "SELECT DISTINCT d.unitid AS id FROM school_deadlines d JOIN schools s ON s.id = d.unitid "
            "AND s.year = (SELECT max(year) FROM schools) WHERE s.admission_rate IS NOT NULL ORDER BY 1 LIMIT %s", (n,))
    else:
        rows = database.execute_sql("SELECT id FROM schools WHERE year = (SELECT max(year) FROM schools) "
                                    "AND admission_rate IS NOT NULL ORDER BY id LIMIT %s", (n,))
    return [r["id"] for r in rows]


@pytest.fixture
def ws_db(monkeypatch):
    workspace.ensure_tables()
    plans.ensure_plan_tables()
    stamp = str(time.time_ns())
    users = [f"pytest-ws-{stamp}-{i}" for i in range(3)]
    monkeypatch.setattr(workspace, "_touched", set())
    yield users
    for user in users:
        workspace.delete_account_data(user)
        plans.execute_write("DELETE FROM user_plans WHERE user_id = %s", (user,))


def _make_professional(user_id: str, status: str = "active") -> None:
    plans.execute_write("INSERT INTO user_plans (user_id, plan, status, current_period_end) VALUES "
                        "(%s, 'professional', %s, NOW() + INTERVAL '20 days') ON CONFLICT (user_id) DO UPDATE "
                        "SET plan = 'professional', status = EXCLUDED.status", (user_id, status))


@needs_db
def test_access_comes_from_the_professional_plan_or_the_trial(ws_db):
    pro, trial_user, free = ws_db
    _make_professional(pro)
    assert workspace.access(pro)["allowed"] and workspace.access(pro)["reason"] == "professional"
    plans.execute_write("UPDATE user_plans SET plan = 'pro' WHERE user_id = %s", (pro,))
    assert not workspace.access(pro)["allowed"]  # family Pro doesn't include the workspace
    _make_professional(pro, status="canceled")
    assert not workspace.access(pro)["allowed"]

    assert workspace.access(free) == {**workspace.access(free), "allowed": False, "reason": "no_plan",
                                      "trial_available": True}
    started = workspace.start_trial(trial_user)
    assert started["allowed"] and started["reason"] == "trial" and started["trial"]["days_left"] == 14
    with pytest.raises(workspace.WorkspaceError):
        workspace.start_trial(trial_user)  # one trial per account
    later = datetime.now() + timedelta(days=15)
    ended = workspace.access(trial_user, now=later)
    assert not ended["allowed"] and ended["reason"] == "trial_ended" and not ended["trial_available"]
    _make_professional(trial_user)
    with pytest.raises(workspace.WorkspaceError):
        workspace.start_trial(trial_user)  # Professional already includes it
    assert workspace.access(trial_user, now=later)["reason"] == "professional"


@needs_db
def test_folders_and_notes_are_encrypted_in_the_database(ws_db, monkeypatch):
    user, other, _ = ws_db
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    student = workspace.create_student(user, {"display_name": "Maya R.", "sat": 1350, "home_zip": "94110",
                                              "income_bracket": "48_75k", "budget": 30000, "intended_major": "Biology"})
    note = workspace.add_note(user, student, "Loves marine biology; wants a coastal campus.")
    row = sql("SELECT profile_enc FROM user_students WHERE public_id = %s", (student["id"],))[0][0]
    body = sql("SELECT body_enc FROM user_student_notes WHERE id = %s", (note["id"],))[0][0]
    assert row.startswith("enc:v1:") and body.startswith("enc:v1:")
    for secret in ("Maya", "1350", "94110", "48_75k", "30000", "Biology"):
        assert secret not in row
    assert "marine" not in body
    again = workspace.get_student(user, student["id"])
    assert again["display_name"] == "Maya R." and again["sat"] == 1350 and again["income_label"] == "$48,001-$75,000"
    assert workspace.list_notes(user, again)[0]["text"].startswith("Loves marine")
    # A ciphertext moved into another account's folder doesn't open there.
    theirs = workspace.create_student(other, {"display_name": "Sam"})
    sql("UPDATE user_students SET profile_enc = %s WHERE public_id = %s", (row, theirs["id"]))
    moved = workspace.get_student(other, theirs["id"])
    assert moved["locked"] and moved["display_name"] == "Locked folder" and moved["sat"] is None


@needs_db
def test_plain_folders_are_sealed_when_a_key_is_set(ws_db, monkeypatch):
    user = ws_db[0]
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    student = workspace.create_student(user, {"display_name": "Eli", "sat": 1200})
    workspace.add_note(user, student, "Plain note before the key.")
    assert '"Eli"' in sql("SELECT profile_enc FROM user_students WHERE public_id = %s", (student["id"],))[0][0]
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    assert workspace.migrate_encryption(only_user=user) == 2
    assert sql("SELECT profile_enc FROM user_students WHERE public_id = %s", (student["id"],))[0][0].startswith("enc:")
    assert workspace.get_student(user, student["id"])["display_name"] == "Eli"
    assert workspace.list_notes(user, student)[0]["text"] == "Plain note before the key."
    assert workspace.migrate_encryption(only_user=user) == 0  # idempotent


@needs_db
def test_a_consultant_only_ever_sees_their_own_students(ws_db, monkeypatch):
    owner, intruder, _ = ws_db
    for user in (owner, intruder):
        _make_professional(user)
    student = workspace.create_student(owner, {"display_name": "Maya"})
    ids = _school_ids(2)
    workspace.add_school(owner, student, ids[0])
    note = workspace.add_note(owner, student, "Owner's note")
    assert workspace.get_student(intruder, student["id"]) is None
    assert workspace.list_students(intruder) == []
    assert workspace.get_student(owner, "short") is None and workspace.get_student(owner, "x' OR '1'='1") is None

    tokens = {"tok-owner": owner, "tok-intruder": intruder}
    monkeypatch.setattr(user_data, "get_user", lambda t: {"id": tokens[t], "user_metadata": ADULT})
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    main.rate_limiter.clear()
    client = TestClient(main.app)
    bad = {"Authorization": "Bearer tok-intruder"}
    sid = student["id"]
    for method, path, body in [
        ("get", f"/me/workspace/students/{sid}", None),
        ("put", f"/me/workspace/students/{sid}", {"display_name": "Hacked"}),
        ("post", f"/me/workspace/students/{sid}/archive", None),
        ("delete", f"/me/workspace/students/{sid}", None),
        ("put", f"/me/workspace/students/{sid}/schools/{ids[1]}", None),
        ("delete", f"/me/workspace/students/{sid}/schools/{ids[0]}", None),
        ("post", f"/me/workspace/students/{sid}/notes", {"text": "x"}),
        ("put", f"/me/workspace/students/{sid}/notes/{note['id']}", {"text": "x"}),
        ("delete", f"/me/workspace/students/{sid}/notes/{note['id']}", None),
        ("post", f"/me/workspace/students/{sid}/reports", None),
        ("post", f"/me/workspace/students/{sid}/suggest", {}),
    ]:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(client, method)(path, headers=bad, **kwargs).status_code == 404, (method, path)
    assert client.get("/me/workspace/dashboard", headers=bad).json()["students"] == []
    # Nothing changed for the owner.
    assert workspace.school_ids(owner, student) == [ids[0]]
    assert workspace.get_student(owner, sid)["display_name"] == "Maya"
    assert len(workspace.list_notes(owner, student)) == 1
    # Another consultant's note id can't be edited through your own folder either.
    mine = workspace.create_student(intruder, {"display_name": "Sam"})
    assert client.put(f"/me/workspace/students/{mine['id']}/notes/{note['id']}", json={"text": "x"},
                      headers=bad).status_code == 404


@needs_db
def test_endpoints_end_to_end(ws_db, monkeypatch):
    user = ws_db[0]
    _make_professional(user)
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    monkeypatch.setattr(user_data, "get_user", lambda t: {"id": user, "user_metadata": ADULT})
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    main.rate_limiter.clear()
    client = TestClient(main.app)
    auth = {"Authorization": "Bearer t"}
    res = client.post("/me/workspace/students", json={"display_name": "Maya Rodriguez"}, headers=auth)
    assert res.status_code == 400 and res.json()["detail"]["field"] == "display_name"
    made = client.post("/me/workspace/students", json={"display_name": "Maya R.", "sat": 1300, "home_state": "CA",
                                                       "income_bracket": "75_110k", "budget": 25000}, headers=auth)
    sid = made.json()["student"]["id"]
    assert made.status_code == 200 and "_pk" not in made.json()["student"] and len(sid) >= 16
    ids = _school_ids(3, with_deadlines=True)
    for school_id in ids:
        assert client.put(f"/me/workspace/students/{sid}/schools/{school_id}", headers=auth).json() == {"added": True}
    assert client.put(f"/me/workspace/students/{sid}/schools/{ids[0]}", headers=auth).json() == {"added": False}
    assert client.put(f"/me/workspace/students/{sid}/schools/999999999", headers=auth).status_code == 400
    detail = client.get(f"/me/workspace/students/{sid}", headers=auth).json()
    assert [s["id"] for s in detail["schools"]] == ids and detail["bracket"] == "$75,001-$110,000"
    assert detail["health"]["school_count"] == 3 and all("deadlines" in s for s in detail["schools"])
    note = client.post(f"/me/workspace/students/{sid}/notes", json={"text": "Wants a big campus."}, headers=auth).json()
    assert client.post(f"/me/workspace/students/{sid}/notes", json={"text": "maya@example.com"},
                       headers=auth).status_code == 400
    assert client.put(f"/me/workspace/students/{sid}/notes/{note['id']}", json={"text": "Wants a mid-size campus."},
                      headers=auth).json()["text"] == "Wants a mid-size campus."
    suggested = client.post(f"/me/workspace/students/{sid}/suggest", json={"ownership": "public"}, headers=auth).json()
    assert set(suggested["on_list"]) == set(ids) and "reach" in suggested and "health" in suggested

    report = client.post(f"/me/workspace/students/{sid}/reports", headers=auth).json()
    token = report["url"].rsplit("/report/", 1)[1]
    page = client.get(f"/report/{token}")
    assert page.status_code == 200 and "$75,001-$110,000" in page.text and "Maya" not in page.text
    stored = family_report.find(token)["payload"]
    assert stored["source"] == "student" and stored["school_ids"] == ids and "display_name" not in stored
    listed = client.get(f"/me/workspace/students/{sid}", headers=auth).json()["reports"]
    assert [r["id"] for r in listed] == [report["id"]]
    revoked = client.delete(f"/me/workspace/students/{sid}/reports/{report['id']}", headers=auth).json()
    assert revoked == {"revoked": True}
    assert client.get(f"/report/{token}").status_code == 404

    board = client.get("/me/workspace/dashboard", headers=auth).json()
    row = board["students"][0]
    assert row["id"] == sid and row["school_count"] == 3 and row["note_count"] == 1
    assert board["counts"]["students"] == 1 and board["counts"]["schools"] == 3
    assert all(d["student_id"] == sid for d in board["deadlines"])

    assert client.post(f"/me/workspace/students/{sid}/archive", headers=auth).json()["student"]["archived"]
    assert client.get("/me/workspace/dashboard", headers=auth).json()["counts"]["students"] == 0
    assert client.get("/me/workspace/dashboard?include_archived=true", headers=auth).json()["students"][0]["archived"]
    assert not client.post(f"/me/workspace/students/{sid}/restore", headers=auth).json()["student"]["archived"]

    report2 = client.post(f"/me/workspace/students/{sid}/reports", headers=auth).json()
    gone = client.delete(f"/me/workspace/students/{sid}", headers=auth).json()
    assert gone == {"deleted": True, "schools": 3, "notes": 1, "reports": 1}
    assert family_report.find(report2["url"].rsplit("/report/", 1)[1]) is None
    assert client.get(f"/me/workspace/students/{sid}", headers=auth).status_code == 404
    log = client.get("/me/workspace/activity", headers=auth).json()["activity"]
    actions = [a["action"] for a in log]
    assert actions[0] == "student_deleted" and "report_revoked" in actions and "student_created" in actions
    assert log[0]["detail"] == "3 schools, 1 notes, 1 report links" and log[0]["student_ref"] == sid
    assert "Maya" not in str(log)


@needs_db
def test_limits_on_students_schools_notes_and_reports(ws_db, monkeypatch):
    user = ws_db[0]
    student = workspace.create_student(user, {"display_name": "Ava"})
    monkeypatch.setattr(workspace, "MAX_SCHOOLS_PER_STUDENT", 2)
    ids = _school_ids(3)
    workspace.add_school(user, student, ids[0])
    workspace.add_school(user, student, ids[1])
    with pytest.raises(workspace.WorkspaceError):
        workspace.add_school(user, student, ids[2])
    monkeypatch.setattr(workspace, "MAX_NOTES_PER_STUDENT", 1)
    workspace.add_note(user, student, "one")
    with pytest.raises(workspace.WorkspaceError):
        workspace.add_note(user, student, "two")
    monkeypatch.setattr(workspace, "MAX_REPORTS_PER_STUDENT", 1)
    workspace.create_report(user, student)
    with pytest.raises(workspace.WorkspaceError):
        workspace.create_report(user, student)
    empty = workspace.create_student(user, {"display_name": "Bo"})
    with pytest.raises(workspace.WorkspaceError):
        workspace.create_report(user, empty)
    monkeypatch.setattr(workspace, "MAX_STUDENTS", 2)
    with pytest.raises(workspace.WorkspaceError):
        workspace.create_student(user, {"display_name": "Cy"})


@needs_db
def test_schools_for_many_matches_one_list_at_a_time(ws_db):
    ids = _school_ids(12)
    profiles = [{"sat": 1450, "family_income": 40000, "home_state": "CA"}, {"act": 22, "budget": 15000},
                {"family_income": 150000, "home_state": "NY"}, {}]
    requests = [(i, ids[i:i + 6], p) for i, p in enumerate(profiles)]
    together = school_list.schools_for_many(requests)
    for key, chosen, profile in requests:
        assert together[key] == school_list.schools_for_ids(chosen, profile)


@needs_db
def test_shared_health_context_gives_the_same_flags(ws_db):
    ids = _school_ids(8, with_deadlines=True)
    profile = {"budget": 10000, "family_income": 40000}
    schools = school_list.schools_for_ids(ids, profile)
    today = date(2026, 12, 20)
    alone = list_health.check(schools, profile, today=today)
    shared = list_health.check(schools, profile, today=today, context=list_health.shared_context(ids + [1], today))
    assert shared == alone


@needs_db
def test_dashboard_with_200_students_is_fast_and_uses_few_queries(ws_db, monkeypatch):
    user = ws_db[0]
    _make_professional(user)
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    pool = _school_ids(40, with_deadlines=True)
    brackets = list(workspace.INCOME_BRACKETS) + [None]
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cursor:
            for i in range(200):
                public_id = f"perf{i:04d}{user[-8:]}"
                profile = workspace.clean_student({"display_name": f"S{chr(65 + i % 26)}",
                                                   "sat": 1000 + (i % 60) * 10, "income_bracket": brackets[i % 6],
                                                   "budget": 30000 if i % 3 else None})
                cursor.execute("INSERT INTO user_students (public_id, user_id, profile_enc) VALUES (%s, %s, %s) "
                               "RETURNING id", (public_id, user,
                                                workspace._seal(profile, user, workspace._profile_field(public_id))))
                pk = cursor.fetchone()[0]
                for j in range(8):
                    cursor.execute("INSERT INTO user_student_schools (student_id, user_id, unitid) VALUES (%s, %s, %s)",
                                   (pk, user, pool[(i * 3 + j) % len(pool)]))
    finally:
        conn.close()
    calls = []
    real = database.execute_sql
    monkeypatch.setattr(school_list, "execute_sql", lambda *a, **k: calls.append(1) or real(*a, **k))
    started = time.perf_counter()
    board = workspace.dashboard(user)
    elapsed = time.perf_counter() - started
    assert len(board["students"]) == 200 and board["counts"]["schools"] == 1600
    assert len(calls) <= 8, len(calls)  # one placement query per income bracket, not per student
    assert elapsed < 5, elapsed
    assert sum(1 for s in board["students"] if s["next_deadline"]) > 0


@needs_db
def test_account_deletion_removes_every_folder(ws_db):
    user, other, _ = ws_db
    student = workspace.create_student(user, {"display_name": "Maya"})
    workspace.add_school(user, student, _school_ids(1)[0])
    workspace.add_note(user, student, "note")
    made = workspace.create_report(user, student)
    keep = workspace.create_student(other, {"display_name": "Sam"})
    accounts.delete_app_data(user)
    for table in ("user_students", "user_student_schools", "user_student_notes", "user_workspace_audit",
                  "user_workspace"):
        assert sql(f"SELECT count(*) FROM {table} WHERE user_id = %s", (user,))[0][0] == 0, table
    assert family_report.find(made["token"]) is None
    assert workspace.get_student(other, keep["id"]) is not None


@needs_db
def test_folders_are_deleted_after_access_has_been_gone_for_the_grace_period(ws_db):
    lapsed, paying, recent = ws_db
    for user in ws_db:
        workspace.create_student(user, {"display_name": "Kim"})
    long_ago = datetime.now() - timedelta(days=200)
    for user in (lapsed, paying):
        sql("INSERT INTO user_workspace (user_id, trial_started_at, trial_ends_at, last_access_on) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (user_id) DO UPDATE SET trial_started_at = EXCLUDED.trial_started_at, "
            "trial_ends_at = EXCLUDED.trial_ends_at, last_access_on = EXCLUDED.last_access_on",
            (user, long_ago, long_ago + timedelta(days=14), (long_ago + timedelta(days=14)).date()))
    _make_professional(paying)
    workspace.start_trial(recent)
    workspace.delete_lapsed(90)
    assert workspace.list_students(lapsed) == []
    assert len(workspace.list_students(paying)) == 1 and len(workspace.list_students(recent)) == 1
    assert workspace.activity(lapsed)[0]["action"] == "workspace_deleted"
    info = workspace.access(recent)
    assert info["kept_until"] is None
    ended = workspace.access(recent, now=datetime.now() + timedelta(days=20))
    assert ended["kept_until"] is not None and ended["student_count"] == 1


@needs_db
def test_old_activity_rows_are_deleted(ws_db):
    user = ws_db[0]
    workspace.audit(user, "student_created", "ref")
    sql("UPDATE user_workspace_audit SET created_at = NOW() - INTERVAL '400 days' WHERE user_id = %s", (user,))
    workspace.audit(user, "student_archived", "ref")
    workspace.delete_old_activity()
    assert [a["action"] for a in workspace.activity(user)] == ["student_archived"]


@needs_db
def test_workspace_tables_are_hidden_from_the_ai_planner():
    for table in workspace.RLS_TABLES:
        assert database.execute_sql("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s",
                                    (table,))[0] == {"relrowsecurity": True, "relforcerowsecurity": True}
    from database import validate_select  # the planner's SQL check refuses app tables
    for table in workspace.RLS_TABLES:
        with pytest.raises(ValueError):
            validate_select(f"SELECT * FROM {table}")


def test_no_ai_in_the_workspace_module():
    source = (ROOT / "backend/workspace.py").read_text()
    assert "anthropic" not in source and "claude" not in source.lower().replace("claude_models", "")
    assert field_crypto.PREFIX == "enc:v1:"
