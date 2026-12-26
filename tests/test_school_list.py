"""
Tests for the reach / match / safety school list (backend/school_list.py) and POST /me/school-list.

Runs on a small synthetic DuckDB database built in a temporary folder: no PostgreSQL, network or AI.
"""

import pytest
from fastapi.testclient import TestClient

import database
import main
import plans
import school_list
import user_data
from school_list import MATCH, REACH, SAFETY, build_school_list, classify

YEAR = "2024-25"
HOME_ZIP = "94720"  # Berkeley, CA

# id, name, state, ownership, highest_degree, admission_rate, size, avg net price, net price 75-110k,
# completion, copilot score, lat, lon
SCHOOLS = [
    (1, "Ivy University", "MA", 2, 4, 0.05, 7000, 20000, 18000, 0.97, 99.0, 42.37, -71.12),
    (2, "Selective State University", "CA", 1, 4, 0.25, 30000, 15000, 14000, 0.90, 90.0, 37.80, -122.27),
    (3, "Mid College", "CA", 2, 3, 0.55, 3000, 30000, None, 0.70, 70.0, 37.90, -122.30),
    (4, "Easy State University", "CA", 1, 3, 0.85, 20000, 12000, 11000, 0.55, 50.0, 37.70, -122.10),
    (5, "Test Blind University", "CA", 1, 4, 0.40, 25000, 14000, 13000, 0.85, 85.0, 37.75, -122.40),
    (6, "Open Door College", "CA", 1, 3, None, 8000, 8000, -500, 0.30, None, 37.85, -122.25),
    (7, "No Rate College", "CA", 2, 3, None, 1000, 25000, 24000, 0.60, None, 37.86, -122.26),
    (8, "Associate Only College", "CA", 1, 2, 0.90, 9000, 6000, 5000, 0.20, None, 37.87, -122.27),
    (9, "Far Away University", "NY", 2, 4, 0.60, 10000, 35000, 33000, 0.80, 80.0, 40.73, -73.99),
    (10, "No Scores College", "CA", 2, 3, 0.20, 2000, 28000, 27000, 0.75, 60.0, 37.88, -122.28),
    (11, "Nevada State University", "NV", 1, 4, 0.80, 20000, 10000, 9000, 0.50, 40.0, 39.50, -119.80),
]
# school_id, sat reading 25/75, sat math 25/75, act 25/75, test policy
ADMISSIONS = [
    (1, 740, 790, 760, 790, 34, 36, "Required"),
    (2, 640, 720, 660, 730, 28, 33, "Considered but not required"),
    (3, 570, 650, 580, 650, 24, 29, "Considered but not required"),
    (4, 500, 600, 500, 600, 19, 25, "Required"),
    (5, 600, 700, 600, 700, 26, 31, "Not considered"),
    (9, 600, 700, 600, 700, None, None, "Required"),
    (11, 500, 600, 500, 600, None, None, "Required"),
]
COSTS = [(2, 14000, 46000), (4, 9000, 21000), (5, 13000, 44000), (11, 8000, 25000)]
PROGRAMS = [(2, "Computer Science."), (3, "Computer and Information Sciences, General."),
            (4, "Computer Science."), (5, "Biology, General."), (10, "History.")]


@pytest.fixture(scope="module")
def list_db_file(tmp_path_factory):
    import duckdb

    path = tmp_path_factory.mktemp("lists") / "lists.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute("""CREATE TABLE schools (id INTEGER, year VARCHAR, name VARCHAR, city VARCHAR, state VARCHAR,
        ownership INTEGER, highest_degree INTEGER, admission_rate DOUBLE, student_size INTEGER,
        cost_avg_net_price DOUBLE, cost_net_price_income_0_30k DOUBLE, cost_net_price_income_30_48k DOUBLE,
        cost_net_price_income_48_75k DOUBLE, cost_net_price_income_75_110k DOUBLE,
        cost_net_price_income_110k_plus DOUBLE, completion_rate DOUBLE, earnings_median_10yr DOUBLE,
        copilot_score DOUBLE, latitude DOUBLE, longitude DOUBLE)""")
    for (sid, name, state, own, deg, rate, size, avg, p75, comp, score, lat, lon) in SCHOOLS:
        for year, r in ((YEAR, rate), ("2015-16", 0.99)):  # an old year that must be ignored
            conn.execute("INSERT INTO schools VALUES (?, ?, ?, 'City', ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, NULL, "
                         "?, 60000, ?, ?, ?)", (sid, year, name, state, own, deg, r, size, avg, p75, comp, score,
                                                lat, lon))
    conn.execute("""CREATE TABLE ipeds_admissions (school_id INTEGER, sat_reading_25th INTEGER,
        sat_reading_75th INTEGER, sat_math_25th INTEGER, sat_math_75th INTEGER, act_composite_25th INTEGER,
        act_composite_75th INTEGER, test_score_policy VARCHAR)""")
    conn.executemany("INSERT INTO ipeds_admissions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ADMISSIONS)
    conn.execute("CREATE TABLE ipeds_costs (school_id INTEGER, tuition_fees_in_state DOUBLE, "
                 "tuition_fees_out_of_state DOUBLE)")
    conn.executemany("INSERT INTO ipeds_costs VALUES (?, ?, ?)", COSTS)
    conn.execute("CREATE TABLE ipeds_profile (school_id INTEGER, open_admission BOOLEAN)")
    conn.executemany("INSERT INTO ipeds_profile VALUES (?, ?)", [(6, True), (7, False), (2, False)])
    conn.execute("CREATE TABLE programs (school_id INTEGER, year VARCHAR, program_name VARCHAR, "
                 "credential_level INTEGER)")
    conn.executemany("INSERT INTO programs VALUES (?, ?, ?, 3)", [(s, YEAR, n) for s, n in PROGRAMS])
    conn.execute("INSERT INTO programs VALUES (5, '2015-16', 'Computer Science.', 3)")  # old year: ignored
    conn.execute("CREATE TABLE zip_codes (zip VARCHAR, city VARCHAR, state VARCHAR, latitude DOUBLE, "
                 "longitude DOUBLE)")
    conn.execute("INSERT INTO zip_codes VALUES ('94720', 'Berkeley', 'CA', 37.8738, -122.2549)")
    conn.execute(database.MILES_BETWEEN_DUCKDB)
    conn.close()
    return path


@pytest.fixture
def list_db(list_db_file, monkeypatch):
    monkeypatch.setenv("DB_BACKEND", "duckdb")
    monkeypatch.setenv("DUCKDB_PATH", str(list_db_file))
    database.use_duckdb(None, None)
    yield
    database.use_duckdb(None, None)


def names(result, category):
    return [s["name"] for s in result[category]]


def all_names(result):
    return {s["name"] for c in (REACH, MATCH, SAFETY) for s in result[c]}


# ---------- Classification rules (no database) ----------

def row(rate, sat=None, act=None, policy="Considered but not required", open_admission=False):
    r = {"admission_rate": rate, "test_score_policy": policy, "open_admission": open_admission}
    if sat:
        r.update(sat_reading_25th=sat[0] // 2, sat_math_25th=sat[0] - sat[0] // 2,
                 sat_reading_75th=sat[1] // 2, sat_math_75th=sat[1] - sat[1] // 2)
    if act:
        r.update(act_composite_25th=act[0], act_composite_75th=act[1])
    return r


@pytest.mark.parametrize("profile, school, expected", [
    ({"sat": 1600}, row(0.05, sat=(1500, 1570)), REACH),            # under 15%: reach for everyone
    ({"sat": 1200}, row(0.60, sat=(1250, 1400)), REACH),            # below the 25th percentile
    ({"sat": 1450}, row(0.60, sat=(1250, 1400)), SAFETY),           # above the 75th, 50%+ admitted
    ({"sat": 1450}, row(0.35, sat=(1250, 1400)), MATCH),            # above the 75th, selective
    ({"sat": 1300}, row(0.25, sat=(1250, 1400)), REACH),            # inside the range, under 30%
    ({"sat": 1300}, row(0.50, sat=(1250, 1400)), MATCH),            # inside, lower half
    ({"sat": 1350}, row(0.80, sat=(1250, 1400)), SAFETY),           # inside, upper half, 75%+ admitted
    ({"sat": 1270}, row(0.80, sat=(1250, 1400)), MATCH),            # inside, lower half, 75%+ admitted
    ({"act": 30}, row(0.55, act=(24, 29)), SAFETY),                 # ACT works the same way
    ({}, row(0.20), REACH),                                         # no score: acceptance rate only
    ({}, row(0.50), MATCH),
    ({}, row(0.90), SAFETY),
    ({"sat": 1000}, row(0.50, sat=(1250, 1400), policy="Not considered"), MATCH),  # test-blind: rate only
    ({"sat": 1500}, row(None, open_admission=True), SAFETY),        # open admission
])
def test_classification_rules(profile, school, expected):
    assert classify(profile, school)[0] == expected


def test_schools_without_an_acceptance_rate_are_left_out():
    assert classify({}, row(None))[0] is None
    assert classify({}, row(0))[0] is None  # 0 is a Scorecard reporting error


def test_basis_says_when_only_the_acceptance_rate_was_used():
    assert classify({"sat": 1300}, row(0.5, sat=(1250, 1400)))[1] == "scores and acceptance rate"
    assert classify({"sat": 1300}, row(0.5))[1] == "acceptance rate only"
    assert classify({}, row(0.5, sat=(1250, 1400)))[1] == "acceptance rate only"
    assert classify({}, row(None, open_admission=True))[1] == "open admission"


def test_sat_is_preferred_and_act_used_when_the_school_has_no_sat_range():
    _, _, pos = classify({"sat": 1300, "act": 30}, row(0.5, sat=(1250, 1400), act=(24, 29)))
    assert pos["test"] == "SAT"
    _, _, pos = classify({"sat": 1300, "act": 30}, row(0.5, act=(24, 29)))
    assert pos["test"] == "ACT" and pos["where"] == "above"


# ---------- The list, from SQL ----------

def test_balanced_list_near_home(list_db):
    result = build_school_list({"sat": 1250, "home_zip": HOME_ZIP, "max_distance_miles": 100}, 5)
    assert names(result, REACH) == ["Selective State University", "No Scores College"]
    assert names(result, MATCH) == ["Test Blind University", "Mid College"]
    assert names(result, SAFETY) == ["Easy State University", "Open Door College"]
    found = all_names(result)
    assert "Ivy University" not in found and "Far Away University" not in found  # too far
    assert "Associate Only College" not in found  # not bachelor's-granting
    assert "No Rate College" not in found  # no acceptance rate: can't be placed honestly
    assert any("no acceptance rate" in n for n in result["notes"])
    assert result["available"] == {REACH: 2, MATCH: 2, SAFETY: 2}


def test_reasons_and_numbers_come_from_the_rows(list_db):
    result = build_school_list({"sat": 1250, "home_zip": HOME_ZIP, "max_distance_miles": 100}, 5)
    mid = next(s for s in result[MATCH] if s["name"] == "Mid College")
    assert mid["sat_range"] == [1150, 1300] and mid["act_range"] == [24, 29]
    assert mid["admission_rate"] == 0.55 and mid["net_price"] == 30000
    assert "Your SAT 1250 is inside the middle 50% of admitted students (1150-1300)" in mid["reasons"][0]
    assert mid["distance_miles"] is not None and mid["distance_miles"] < 10
    blind = next(s for s in result[MATCH] if s["name"] == "Test Blind University")
    assert blind["basis"] == "acceptance rate only" and "doesn't consider test scores" in blind["reasons"][0]
    open_door = next(s for s in result[SAFETY] if s["name"] == "Open Door College")
    assert open_door["open_admission"] and open_door["admission_rate"] is None


def test_per_category_limits_the_list_but_available_counts_everything(list_db):
    result = build_school_list({"sat": 1250}, 1)
    assert all(len(result[c]) <= 1 for c in (REACH, MATCH, SAFETY))
    assert result["available"][REACH] >= 3  # Ivy, Selective State, No Scores College (no distance filter)


def test_major_filter_uses_bachelors_programs_in_the_latest_year(list_db):
    result = build_school_list({"intended_major": "computer science", "home_zip": HOME_ZIP,
                                "max_distance_miles": 100}, 5)
    assert all_names(result) == {"Selective State University", "Mid College", "Easy State University"}
    assert next(s for s in result[MATCH] if s["name"] == "Mid College")["program"] == \
        "Computer and Information Sciences, General"


def test_budget_uses_the_income_bracket_and_falls_back_to_the_average(list_db):
    result = build_school_list({"family_income": 90000, "budget": 14000, "home_zip": HOME_ZIP,
                                "max_distance_miles": 100}, 5)
    found = {s["name"]: s for c in (REACH, MATCH, SAFETY) for s in result[c]}
    assert found["Selective State University"]["net_price"] == 14000
    assert found["Selective State University"]["net_price_basis"] == "income"
    assert found["Open Door College"]["net_price"] == 0  # negative: grants exceed cost
    assert "Mid College" not in found  # no bracket price; average $30,000 is over budget
    result = build_school_list({"family_income": 90000, "budget": 40000, "home_zip": HOME_ZIP,
                                "max_distance_miles": 100}, 5)
    mid = next(s for c in (REACH, MATCH, SAFETY) for s in result[c] if s["name"] == "Mid College")
    assert mid["net_price_basis"] == "average_fallback" and "doesn't report your income bracket" in mid["reasons"][1]


def test_out_of_state_public_price_adds_the_tuition_difference(list_db):
    result = build_school_list({"family_income": 90000, "home_state": "CA", "states": ["NV"]}, 5)
    nevada = result[SAFETY][0]
    assert nevada["name"] == "Nevada State University"
    assert nevada["net_price"] == 9000 + (25000 - 8000) and nevada["net_price_is_estimate"]
    result = build_school_list({"family_income": 90000, "home_state": "NV", "states": ["NV"]}, 5)
    assert result[SAFETY][0]["net_price"] == 9000 and not result[SAFETY][0]["net_price_is_estimate"]


def test_filters_public_private_size_and_test_optional(list_db):
    public = build_school_list({"ownership": "public", "home_zip": HOME_ZIP, "max_distance_miles": 100}, 5)
    assert all(s["ownership"] == "Public" for c in (REACH, MATCH, SAFETY) for s in public[c])
    small = build_school_list({"size": "small", "home_zip": HOME_ZIP, "max_distance_miles": 100}, 5)
    assert all(s["student_size"] < 5000 for c in (REACH, MATCH, SAFETY) for s in small[c])
    optional = build_school_list({"test_optional": True}, 10)
    assert all(s["test_policy"] in ("Considered but not required", "Not considered")
               for c in (REACH, MATCH, SAFETY) for s in optional[c])
    assert "Ivy University" not in all_names(optional)  # requires scores


def test_honest_notes(list_db):
    result = build_school_list({"gpa": 3.9}, 2)
    assert any("GPA isn't used" in n for n in result["notes"])
    assert any("acceptance rate only" in n for n in result["notes"])
    assert result["rules"] == school_list.RULES


def test_unknown_zip_and_distance_without_zip_are_explained(list_db):
    with pytest.raises(school_list.ListError, match="wasn't found"):
        build_school_list({"home_zip": "00000"}, 2)
    with pytest.raises(school_list.ListError, match="ZIP"):
        build_school_list({"max_distance_miles": 50}, 2)


# ---------- Endpoint ----------

@pytest.fixture
def client(list_db, monkeypatch):
    users = {"tok-free": "user-free", "tok-pro": "user-pro"}

    def fake_get_user(token):
        if token not in users:
            raise user_data.AuthError("Please sign in")
        age = {"age_confirmed_at": "2026-12-01T00:00:00Z", "age_group": "18_plus"}  # answered the age question
        return {"id": users[token], "email": "x@example.com", "user_metadata": age}

    monkeypatch.setattr(user_data, "get_user", fake_get_user)
    monkeypatch.setattr(plans, "is_pro", lambda user_id: user_id == "user-pro")
    return TestClient(main.app)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_endpoint_needs_sign_in(client):
    assert client.post("/me/school-list", json={}).status_code == 401


def test_free_users_get_a_short_list_and_an_upgrade_flag(client):
    body = client.post("/me/school-list", json={"sat": 1250, "per_category": 10}, headers=auth("tok-free")).json()
    assert body["plan"] == "free" and body["per_category"] == plans.FREE_LIST_PER_CATEGORY
    assert all(len(body[c]) <= plans.FREE_LIST_PER_CATEGORY for c in (REACH, MATCH, SAFETY))
    assert body["upgrade"] is True  # more reach schools are available


def test_pro_users_get_the_full_list(client):
    body = client.post("/me/school-list", json={"sat": 1250}, headers=auth("tok-pro")).json()
    assert body["plan"] == "pro" and body["per_category"] == plans.PRO_LIST_PER_CATEGORY
    assert body["upgrade"] is False
    body = client.post("/me/school-list", json={"sat": 1250, "per_category": 1}, headers=auth("tok-pro")).json()
    assert body["per_category"] == 1


def test_endpoint_validates_input(client):
    for bad in ({"sat": 2000}, {"act": 40}, {"home_zip": "9472"}, {"ownership": "charter"}, {"size": "huge"},
                {"per_category": 50}, {"states": ["California"]}):
        assert client.post("/me/school-list", json=bad, headers=auth("tok-pro")).status_code == 422, bad
    response = client.post("/me/school-list", json={"home_zip": "00000"}, headers=auth("tok-pro"))
    assert response.status_code == 400 and "wasn't found" in response.json()["detail"]
