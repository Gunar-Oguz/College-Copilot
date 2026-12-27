"""
Security and privacy (step 5): admin sign-in without tokens in URLs, least use of the Supabase service-role
key, school-list inputs never kept, profile encryption at rest, retention, the under-13 block, headers and
error messages.

Runs without PostgreSQL except the tests marked needs_db (CI has no Postgres; they skip there).
"""

import base64
import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import accounts
import admin_auth
import app_logs
import counters
import field_crypto
import main
import plans
import pro_features
import school_list
import user_data
from database import get_db_connection
from test_school_list import list_db, list_db_file  # noqa: F401 (fixtures)
from pages import page_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KEY = "k" * 40
OTHER_KEY = "z" * 40
CONFIRMED = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "13_17"}


def _db_available() -> bool:
    try:
        get_db_connection().close()
        return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not _db_available(), reason="Postgres not reachable")


# ---------- 1. Admin: no token in URLs ----------

STATS = {"totals": {"today": 0, "all_time": 0, "avg_ms": None, "avg_ms_today": None, "unanswered": 0, "errors": 0},
         "votes": {"up": 0, "down": 0}, "thumbs_down": [], "common": [], "recent": []}


@pytest.fixture
def admin_client(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "pytest-admin-secret")
    monkeypatch.setattr(app_logs, "admin_stats", lambda: dict(STATS))
    monkeypatch.setattr(user_data, "reviews_for_moderation", lambda: [])
    monkeypatch.setattr(accounts, "pending_deletion_requests", lambda: [{"user_id": "u-1", "requested_at": None}])
    resolved = []
    monkeypatch.setattr(accounts, "resolve_deletion_request", resolved.append)
    main.rate_limiter.clear()
    client = TestClient(main.app, base_url="https://testserver")
    client.resolved = resolved
    yield client
    main.rate_limiter.clear()


def _login(client, token="pytest-admin-secret", **headers):
    return client.post("/admin/login", data={"token": token}, headers=headers, follow_redirects=False)


def test_admin_shows_a_sign_in_form_and_ignores_tokens_in_the_url(admin_client):
    page = admin_client.get("/admin?token=pytest-admin-secret")
    assert page.status_code == 401
    assert '<form method="post" action="/admin/login"' in page.text and 'type="password"' in page.text
    assert "pytest-admin-secret" not in page.text
    assert page.headers["cache-control"] == "no-store"


def test_admin_login_sets_a_strict_http_only_cookie(admin_client):
    assert _login(admin_client, "wrong").status_code == 401
    done = _login(admin_client)
    assert done.status_code == 303 and done.headers["location"] == "/admin"
    cookie = done.headers["set-cookie"]
    for part in ("cc_admin=", "HttpOnly", "Path=/admin", "SameSite=strict", "Secure", "Max-Age=28800"):
        assert part.lower() in cookie.lower(), part
    assert "pytest-admin-secret" not in cookie
    page = admin_client.get("/admin")
    assert page.status_code == 200 and "Account deletions to finish" in page.text
    assert "pytest-admin-secret" not in page.text and "token=" not in page.text
    assert "Sign out" in page.text


def test_admin_actions_need_the_csrf_token_and_same_origin(admin_client):
    _login(admin_client)
    session = admin_client.cookies.get("cc_admin")
    csrf = admin_auth.csrf_token(session)
    assert admin_client.post("/admin/deletion-requests/u-1", follow_redirects=False).status_code == 403
    assert admin_client.post("/admin/deletion-requests/u-1", data={"csrf": "nope"},
                             follow_redirects=False).status_code == 403
    evil = admin_client.post("/admin/deletion-requests/u-1", data={"csrf": csrf},
                             headers={"Origin": "https://evil.example"}, follow_redirects=False)
    assert evil.status_code == 403
    done = admin_client.post("/admin/deletion-requests/u-1", data={"csrf": csrf},
                             headers={"Origin": "https://testserver"}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"] == "/admin"
    assert admin_client.resolved == ["u-1"]


def test_admin_session_is_signed_expires_and_follows_the_token(admin_client, monkeypatch):
    _login(admin_client)
    assert admin_client.get("/admin").status_code == 200
    monkeypatch.setenv("ADMIN_TOKEN", "a-new-token")  # changing ADMIN_TOKEN signs every admin out
    assert admin_client.get("/admin").status_code == 401
    monkeypatch.setenv("ADMIN_TOKEN", "pytest-admin-secret")
    forged = f"{10**12}.{'0' * 64}"
    assert not admin_auth.session_valid(forged)
    assert not admin_auth.session_valid(admin_auth.new_session(now=0))  # expired long ago
    assert admin_auth.session_valid(admin_auth.new_session())


def test_admin_logout_clears_the_cookie(admin_client):
    _login(admin_client)
    csrf = admin_auth.csrf_token(admin_client.cookies.get("cc_admin"))
    done = admin_client.post("/admin/logout", data={"csrf": csrf}, follow_redirects=False)
    assert done.status_code == 303 and 'cc_admin=""' in done.headers["set-cookie"]


def test_admin_login_is_rate_limited(admin_client):
    for _ in range(admin_auth.LOGIN_ATTEMPTS_PER_MINUTE):
        assert _login(admin_client, "wrong").status_code == 401
    assert _login(admin_client).status_code == 429


def test_admin_bearer_header_still_works_for_scripts(admin_client):
    bearer = {"Authorization": "Bearer pytest-admin-secret"}
    assert admin_client.get("/admin", headers=bearer).status_code == 200
    assert admin_client.post("/admin/deletion-requests/u-1", headers=bearer, follow_redirects=False).status_code == 303


# ---------- 1. Service-role key: one reader, never public ----------

def test_only_accounts_reads_the_service_role_key():
    readers = [p.name for p in (ROOT / "backend").glob("*.py")
               if re.search(r"(getenv|environ)[(\[.get(]*\s*[\"']SUPABASE_SERVICE_ROLE_KEY", p.read_text())]
    assert readers == ["accounts.py"]
    for page in (ROOT / "frontend").rglob("*.*"):
        if page.suffix in (".html", ".js"):
            assert "service_role" not in page.read_text().lower(), page.name


def _jwt(claims: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{body}.sig"


@pytest.mark.parametrize("anon", [_jwt({"role": "service_role"}), "sb_secret_abc123"])
def test_config_never_publishes_a_secret_key(monkeypatch, anon):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", anon)
    body = TestClient(main.app).get("/config").json()
    assert body["supabase"]["anon_key"] is None and anon not in json.dumps(body)
    monkeypatch.setenv("SUPABASE_ANON_KEY", _jwt({"role": "anon"}))
    assert TestClient(main.app).get("/config").json()["supabase"]["anon_key"] == _jwt({"role": "anon"})


# ---------- 2. School-list inputs are not kept ----------

class RecordingStore:
    def __init__(self):
        self.keys = []

    def allow(self, key, limit, window):
        self.keys.append(key)
        return True

    def clear(self):
        pass


SECRET_INPUTS = {"sat": 1371, "act": 29, "home_zip": "94720", "family_income": 123457, "budget": 23457,
                 "intended_major": "Marinebiologyzz", "states": ["CA"], "max_distance_miles": 777}


@pytest.fixture
def list_client(list_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(user_data, "get_user", lambda token: {"id": "pytest-list-user", "user_metadata": CONFIRMED})
    monkeypatch.setattr(plans, "is_pro", lambda user_id: False)
    monkeypatch.setattr(accounts, "record_activity", lambda user_id: None)
    store = RecordingStore()
    counters.set_store(store)
    yield TestClient(main.app), store
    counters.set_store(None)


def _leaks(text: str) -> list:
    return [str(v) for v in (1371, 123457, 23457, "Marinebiologyzz", 777) if str(v) in text]


def test_school_list_inputs_are_not_logged_stored_or_used_as_keys(list_client, monkeypatch, caplog):
    client, store = list_client
    statements = []
    real = school_list.execute_sql
    monkeypatch.setattr(school_list, "execute_sql",
                        lambda sql, params=None: statements.append(sql) or real(sql, params))
    monkeypatch.setattr(pro_features, "save_profile", lambda *a: pytest.fail("the list must not save a profile"))
    caplog.set_level(logging.DEBUG)
    response = client.post("/me/school-list", json=SECRET_INPUTS, headers={"Authorization": "Bearer t"})
    assert response.status_code == 200
    assert statements and all(s.lstrip().upper().startswith("SELECT") for s in statements)  # reads only
    assert _leaks(caplog.text) == []
    assert store.keys and all(_leaks(k) == [] and "94720" not in k for k in store.keys)
    assert all(k.startswith("w60:lists:") for k in store.keys)


def test_school_list_errors_log_the_error_type_only(list_client, monkeypatch, caplog):
    client, _ = list_client

    def broken(profile, per_category):
        raise RuntimeError(f"boom with {profile['sat']} and {profile['family_income']}")

    monkeypatch.setattr(school_list, "build_school_list", broken)
    caplog.set_level(logging.DEBUG)
    response = client.post("/me/school-list", json=SECRET_INPUTS, headers={"Authorization": "Bearer t"})
    assert response.status_code == 500 and _leaks(response.text) == []
    assert "RuntimeError" in caplog.text and _leaks(caplog.text) == []


def test_rate_limit_keys_hash_the_ip():
    class Req:
        headers = {"x-forwarded-for": "203.0.113.9"}
        client = None
    key = main._ip_key(Req())
    assert "203.0.113.9" not in key and len(key) == 32


# ---------- 2. Encryption at rest ----------

def test_field_crypto_round_trip_and_binding(monkeypatch):
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    sealed = field_crypto.encrypt_json({"sat": 1500, "gpa": 3.9}, "user-a", "sensitive_enc")
    assert sealed.startswith("enc:v1:") and "1500" not in sealed
    assert field_crypto.decrypt_json(sealed, "user-a", "sensitive_enc") == {"sat": 1500, "gpa": 3.9}
    assert sealed != field_crypto.encrypt_json({"sat": 1500, "gpa": 3.9}, "user-a", "sensitive_enc")  # fresh nonce
    with pytest.raises(field_crypto.DecryptError):
        field_crypto.decrypt_json(sealed, "user-b", "sensitive_enc")  # copied to another user's row
    tampered = sealed[:-2] + ("A" if sealed[-2] != "A" else "B") + sealed[-1]
    with pytest.raises(field_crypto.DecryptError):
        field_crypto.decrypt_json(tampered, "user-a", "sensitive_enc")


def test_field_crypto_rotation_and_bad_keys(monkeypatch):
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    sealed = field_crypto.encrypt_json({"act": 30}, "u", "f")
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", OTHER_KEY)
    with pytest.raises(field_crypto.DecryptError):
        field_crypto.decrypt_json(sealed, "u", "f")
    monkeypatch.setenv("PROFILE_ENCRYPTION_OLD_KEYS", KEY)
    assert field_crypto.decrypt_json(sealed, "u", "f") == {"act": 30}
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", "too-short")
    with pytest.raises(ValueError):
        field_crypto.check_config(production=True)


def test_no_key_is_plain_locally_and_loud_in_production(monkeypatch, caplog):
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    assert not field_crypto.enabled()
    values, sealed = pro_features._stored_values("u", {"sat": 1400, "gpa": 3.5, "home_state": "CA"})
    assert sealed is None and 1400 in values
    caplog.set_level(logging.INFO)
    field_crypto.check_config(production=False)
    assert "PROFILE_ENCRYPTION_KEY" not in caplog.text
    field_crypto.check_config(production=True)
    assert "PROFILE_ENCRYPTION_KEY is not set" in caplog.text


def test_profile_values_are_sealed_and_opened(monkeypatch, caplog):
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    profile = {"gpa": 3.75, "sat": 1450, "act": None, "family_income": 85000, "budget": 30000,
               "intended_major": "Biology", "home_state": "CA", "preferred_size": "any"}
    values, sealed = pro_features._stored_values("user-a", profile)
    stored = dict(zip(pro_features.PROFILE_FIELDS, values))
    assert all(stored[f] is None for f in pro_features.SENSITIVE_FIELDS) and stored["intended_major"] == "Biology"
    assert pro_features._open_row("user-a", {**stored, "sensitive_enc": sealed}) == profile
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", OTHER_KEY)  # lost key: empty fields, no crash, no values logged
    opened = pro_features._open_row("user-a", {**stored, "sensitive_enc": sealed})
    assert opened["sat"] is None and opened["intended_major"] == "Biology"
    assert "1450" not in caplog.text


PRIV_A, PRIV_B = "pytest-privacy-a", "pytest-privacy-b"


@pytest.fixture
def privacy_db():
    plans.ensure_plan_tables()
    pro_features.ensure_pro_tables()
    accounts.ensure_account_tables()

    def clean():
        for user in (PRIV_A, PRIV_B):
            pro_features._run(user, "DELETE FROM user_profiles WHERE user_id = %s", (user,))
            accounts._write("DELETE FROM user_activity WHERE user_id = %s", (user,))
            user_data._run(user, "DELETE FROM user_favorites WHERE user_id = %s", (user,))
    clean()
    yield
    clean()


def _raw_profile(user: str) -> dict:
    return pro_features._run(user, "SELECT * FROM user_profiles WHERE user_id = %s", (user,))[0]


@needs_db
def test_saved_profile_is_encrypted_in_the_database(privacy_db, monkeypatch):
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    saved = pro_features.save_profile(PRIV_A, {"gpa": 3.8, "sat": 1490, "act": 33, "family_income": 64000,
                                               "budget": 21000, "intended_major": "History"})
    assert saved["sat"] == 1490 and saved["gpa"] == 3.8
    raw = _raw_profile(PRIV_A)
    assert all(raw[f] is None for f in pro_features.SENSITIVE_FIELDS)
    assert raw["sensitive_enc"].startswith("enc:v1:") and "1490" not in raw["sensitive_enc"]


@needs_db
def test_migration_encrypts_old_rows_and_rotates_keys(privacy_db, monkeypatch):
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    pro_features.save_profile(PRIV_A, {"sat": 1310, "budget": 15000})  # stored plain, as before this change
    assert _raw_profile(PRIV_A)["sat"] == 1310
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", KEY)
    assert pro_features.migrate_profile_encryption() >= 1
    raw = _raw_profile(PRIV_A)
    assert raw["sat"] is None and raw["sensitive_enc"].startswith("enc:v1:")
    assert pro_features.get_profile(PRIV_A)["sat"] == 1310
    monkeypatch.setenv("PROFILE_ENCRYPTION_KEY", OTHER_KEY)
    monkeypatch.setenv("PROFILE_ENCRYPTION_OLD_KEYS", KEY)
    old = raw["sensitive_enc"]
    assert pro_features.migrate_profile_encryption() >= 1
    assert _raw_profile(PRIV_A)["sensitive_enc"] != old
    monkeypatch.delenv("PROFILE_ENCRYPTION_OLD_KEYS")
    assert pro_features.get_profile(PRIV_A)["budget"] == 15000  # readable with the new key alone


# ---------- 2. Retention ----------

@needs_db
def test_stale_profiles_and_inactive_accounts_are_deleted(privacy_db, monkeypatch):
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    for user in (PRIV_A, PRIV_B):
        pro_features.save_profile(user, {"sat": 1200})
        pro_features._run(user, "UPDATE user_profiles SET updated_at = NOW() - INTERVAL '50 years' "
                                "WHERE user_id = %s", (user,))
    accounts._write("INSERT INTO user_activity (user_id, last_seen) VALUES (%s, CURRENT_DATE)", (PRIV_B,))
    forty_years = 365 * 40  # only these test rows are that old, so a developer's own local data is left alone
    assert accounts.delete_stale_profiles(forty_years) >= 1
    assert pro_features._run(PRIV_A, "SELECT 1 FROM user_profiles WHERE user_id = %s", (PRIV_A,)) == []
    assert pro_features.get_profile(PRIV_B)["sat"] == 1200  # signed in recently: kept

    user_data.add_favorite(PRIV_B, 166027)
    accounts._write("UPDATE user_activity SET last_seen = CURRENT_DATE - 365 * 50 WHERE user_id = %s", (PRIV_B,))
    assert accounts.delete_inactive_accounts(forty_years) >= 1
    assert user_data.list_favorite_ids(PRIV_B) == []
    assert pro_features._run(PRIV_B, "SELECT 1 FROM user_profiles WHERE user_id = %s", (PRIV_B,)) == []
    assert accounts._write("DELETE FROM user_activity WHERE user_id = %s", (PRIV_B,)) == 0  # removed too


@needs_db
def test_activity_is_recorded_once_a_day_and_removed_with_the_account(privacy_db):
    accounts._seen.discard(PRIV_A)
    accounts.record_activity(PRIV_A)
    accounts.record_activity(PRIV_A)
    from database import execute_sql
    rows = execute_sql("SELECT last_seen FROM user_activity WHERE user_id = %s", (PRIV_A,))
    assert len(rows) == 1
    accounts.delete_app_data(PRIV_A)
    assert execute_sql("SELECT 1 FROM user_activity WHERE user_id = %s", (PRIV_A,)) == []


# ---------- 3. Under 13 ----------

@pytest.mark.parametrize("meta, ok", [
    ({}, False),
    ({"age_confirmed_at": "2026-12-01", "age_group": "under_13"}, False),
    ({"age_confirmed_at": "2026-12-01"}, True),  # accounts from before the age question (13+ checkbox)
    (CONFIRMED, True),
])
def test_age_confirmation(meta, ok):
    assert main.age_confirmed({"id": "u", "user_metadata": meta}) is ok


def test_accounts_without_the_age_answer_can_only_delete_themselves(monkeypatch):
    monkeypatch.setattr(user_data, "get_user", lambda token: {"id": "pytest-kid", "user_metadata": {}})
    deleted = []
    monkeypatch.setattr(main.billing, "delete_customer_billing", lambda uid: None)
    monkeypatch.setattr(accounts, "delete_app_data", deleted.append)
    monkeypatch.setattr(accounts, "delete_auth_user", lambda uid: True)
    monkeypatch.setattr(accounts, "record_activity", lambda uid: pytest.fail("no data before the age answer"))
    client = TestClient(main.app)
    headers = {"Authorization": "Bearer t"}
    for method, path in (("get", "/me/profile"), ("put", "/me/favorites/1"), ("post", "/me/school-list")):
        response = getattr(client, method)(path, headers=headers, **({"json": {}} if method == "post" else {}))
        assert response.status_code == 403 and response.json()["detail"]["age_check"] is True, path
    assert main._optional_user_id("Bearer t") is None
    assert client.delete("/me/account", headers=headers).json()["deleted"] is True
    assert deleted == ["pytest-kid"]


def test_sign_up_asks_age_first_and_stores_no_birth_date():
    auth_js = (ROOT / "frontend" / "static" / "auth.js").read_text()
    form = auth_js[auth_js.index('<form id="auth-form"'):auth_js.index("</form>")]
    assert form.index("How old are you?") < form.index('id="auth-email"')
    assert 'value="under_13"' in form and 'value="13_17"' in form and 'value="18_plus"' in form
    assert 'type="date"' not in auth_js and "birth_date" not in auth_js and "birthdate" not in auth_js.lower()
    assert "cc-age-blocked" in auth_js and "removeUnderageAccount" in auth_js
    assert "age_check" in auth_js and "age_check" in page_source("lists.html")


def test_privacy_policy_names_every_service_and_makes_no_legal_claims():
    page = (ROOT / "frontend" / "privacy.html").read_text()
    for needed in ("Supabase", "Stripe", "Anthropic", "Render", "Sentry", "Upstash", "Google", "jsDelivr",
                   "12 months", "2 years", "90 days", "Under 13", "birth date", "encrypted", "School list answers"):
        assert needed in page, needed
    lowered = page.lower()
    for claim in ("coppa", "ferpa", "compliant", "complies", "in compliance"):
        assert claim not in lowered, claim


# ---------- 4. Headers, CORS, error messages ----------

def test_personal_responses_are_not_cached_and_coop_is_set():
    client = TestClient(main.app)
    response = client.get("/me/profile")  # 401, still never cached
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/terms").headers["cross-origin-opener-policy"] == "same-origin"


def test_cors_allows_only_the_headers_the_app_uses():
    response = TestClient(main.app).options("/me/profile", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-Evil"})
    assert response.status_code == 400


def test_webhook_errors_do_not_echo_internals(monkeypatch):
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    response = TestClient(main.app).post("/api/webhook", content=b"{}", headers={"stripe-signature": "x"})
    assert response.status_code == 400 and response.json() == {"detail": "Webhook rejected"}
