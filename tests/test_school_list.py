"""
Tests for the school list builder (backend/school_list.py, the method in docs/counseling/LIST_METHOD.md) and
POST /me/school-list.

Placement, price and major rules are tested as pure functions; the list itself runs on a small synthetic DuckDB
database built in a temporary folder: no PostgreSQL, network or AI.
"""

import time

import pytest
from fastapi.testclient import TestClient

import database
import main
import plans
import school_list
import user_data
from school_list import LONG_SHOT, MATCH, REACH, SAFETY, build_school_list, normalize, place, price_for

YEAR = "2024-25"
HOME_ZIP = "94720"  # Berkeley, CA

# id, name, state, ownership, highest_degree, rate, size, avg net, net 75-110k, net 110k+, grad, lat, lon
SCHOOLS = [
    (1, "Ivy University", "MA", 2, 4, 0.05, 7000, 20000, 18000, 30000, 0.97, 42.37, -71.12),
    (2, "Flagship State University", "CA", 1, 4, 0.45, 30000, 15000, 14000, 20000, 0.90, 37.80, -122.27),
    (3, "Mid College", "CA", 2, 3, 0.55, 3000, 30000, None, 40000, 0.80, 37.90, -122.30),
    (4, "Easy State University", "CA", 1, 3, 0.85, 20000, 12000, 11000, 15000, 0.72, 37.70, -122.10),
    (5, "Test Blind University", "CA", 1, 4, 0.40, 25000, 14000, 13000, 18000, 0.85, 37.75, -122.40),
    (6, "Open Door College", "CA", 1, 3, None, 8000, 8000, 7000, 9000, 0.75, 37.85, -122.25),
    (7, "No Rate College", "CA", 2, 3, None, 1000, 25000, 24000, 30000, 0.80, 37.86, -122.26),
    (8, "Bay Community College", "CA", 1, 2, None, 9000, 4000, 3000, 5000, 0.30, 37.87, -122.27),
    (9, "Far Away University", "NY", 2, 4, 0.60, 10000, 35000, 33000, 40000, 0.85, 40.73, -73.99),
    (10, "Scores Required College", "CA", 2, 3, 0.70, 4000, 28000, 27000, 30000, 0.80, 37.88, -122.28),
    (11, "Nevada State University", "NV", 1, 4, 0.80, 20000, 10000, 9000, 14000, 0.70, 39.50, -119.80),
    (12, "Low Graduation University", "CA", 2, 3, 0.90, 6000, 20000, 19000, 25000, 0.30, 37.89, -122.29),
    (13, "Closed College", "CA", 2, 3, 0.70, 2000, 20000, 19000, 25000, 0.80, 37.88, -122.20),
]
# school_id, admit_rate, sat r25, r75, m25, m75, act25, act75, policy, sat submit rate
ADMISSIONS = [
    (1, 0.05, 740, 790, 760, 790, 34, 36, "Required", 0.9),
    (2, 0.45, 620, 720, 630, 730, 27, 32, "Considered but not required", 0.6),
    (3, 0.55, 570, 650, 580, 650, 24, 29, "Considered but not required", 0.6),
    (4, 0.85, 500, 600, 500, 600, 19, 25, "Considered but not required", 0.6),
    (5, 0.40, 600, 700, 600, 700, 26, 31, "Not considered", None),
    (9, 0.60, 600, 700, 600, 700, None, None, "Considered but not required", 0.7),
    (10, 0.70, 550, 650, 550, 650, 22, 28, "Required", 0.9),
    (11, 0.80, 500, 600, 500, 600, None, None, "Considered but not required", 0.6),
    (12, 0.90, 450, 550, 450, 550, None, None, "Considered but not required", 0.6),
    (13, 0.70, 500, 600, 500, 600, None, None, "Considered but not required", 0.6),
]
# school_id, tuition in-state, tuition out-of-state, cost of attendance in-state, out-of-state
COSTS = [(1, 65000, 65000, 90000, 90000), (2, 14000, 46000, 38000, 70000), (3, 50000, 50000, 70000, 70000),
         (4, 9000, 21000, 30000, 42000), (5, 13000, 44000, 36000, 67000), (6, 3000, 12000, 20000, 29000),
         (8, 1400, 9000, 16000, 24000), (9, 55000, 55000, 80000, 80000), (10, 40000, 40000, 60000, 60000),
         (11, 8000, 25000, 26000, 43000), (12, 30000, 30000, 45000, 45000), (13, 30000, 30000, 45000, 45000)]
# school_id, cip, program name, credential level, awards latest, awards prior
AWARDS = [(2, "26.15", "Neurobiology and Neurosciences.", 3, 150, 140),
          (3, "26.15", "Neurobiology and Neurosciences.", 3, 20, 18),
          (9, "26.15", "Neurobiology and Neurosciences.", 3, 60, 55),
          (1, "26.15", "Neurobiology and Neurosciences.", 3, 40, 40),
          (4, "26.01", "Biology, General.", 3, 200, 190), (11, "26.01", "Biology, General.", 3, 90, 80),
          (6, "26.01", "Biology, General.", 3, 30, 30), (5, "26.01", "Biology, General.", 3, 120, 110),
          (4, "51.38", "Registered Nursing.", 3, 300, 280), (2, "51.38", "Registered Nursing.", 3, 400, 380),
          (12, "51.38", "Registered Nursing.", 3, 50, 50), (10, "26.01", "Biology, General.", 3, 40, 40),
          (12, "26.01", "Biology, General.", 3, 40, 40), (13, "26.15", "Neurobiology and Neurosciences.", 3, 10, 10),
          (8, "24.01", "Liberal Arts and Sciences.", 2, 300, 300), (8, "51.38", "Registered Nursing.", 2, 80, 80)]


@pytest.fixture(scope="module")
def list_db_file(tmp_path_factory):
    import duckdb

    path = tmp_path_factory.mktemp("lists") / "lists.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute("""CREATE TABLE schools (id INTEGER, year VARCHAR, name VARCHAR, city VARCHAR, state VARCHAR,
        ownership INTEGER, highest_degree INTEGER, admission_rate DOUBLE, student_size INTEGER,
        cost_avg_net_price DOUBLE, cost_net_price_income_0_30k DOUBLE, cost_net_price_income_30_48k DOUBLE,
        cost_net_price_income_48_75k DOUBLE, cost_net_price_income_75_110k DOUBLE,
        cost_net_price_income_110k_plus DOUBLE, completion_rate DOUBLE, retention_rate DOUBLE,
        earnings_median_10yr DOUBLE, copilot_score DOUBLE, latitude DOUBLE, longitude DOUBLE, online_only BOOLEAN)""")
    for (sid, name, state, own, deg, rate, size, avg, p75, p110, grad, lat, lon) in SCHOOLS:
        for year, r in ((YEAR, rate), ("2015-16", 0.99)):  # an old year that must be ignored
            conn.execute("INSERT INTO schools VALUES (?, ?, ?, 'City', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.85, "
                         "60000, 99, ?, ?, false)",
                         (sid, year, name, state, own, deg, r, size, avg, avg, avg, avg, p75, p110, grad, lat, lon))
    conn.execute("""CREATE TABLE ipeds_admissions (school_id INTEGER, admit_rate DOUBLE, sat_reading_25th INTEGER,
        sat_reading_75th INTEGER, sat_math_25th INTEGER, sat_math_75th INTEGER, act_composite_25th INTEGER,
        act_composite_75th INTEGER, test_score_policy VARCHAR, sat_submit_rate DOUBLE, act_submit_rate DOUBLE)""")
    conn.executemany("INSERT INTO ipeds_admissions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)", ADMISSIONS)
    conn.execute("CREATE TABLE ipeds_costs (school_id INTEGER, tuition_fees_in_state DOUBLE, "
                 "tuition_fees_out_of_state DOUBLE, total_price_in_state_on_campus DOUBLE, "
                 "total_price_out_of_state_on_campus DOUBLE)")
    conn.executemany("INSERT INTO ipeds_costs VALUES (?, ?, ?, ?, ?)", COSTS)
    conn.execute("CREATE TABLE ipeds_profile (school_id INTEGER, open_admission BOOLEAN, locale VARCHAR, "
                 "net_price_calculator_url VARCHAR)")
    conn.executemany("INSERT INTO ipeds_profile VALUES (?, ?, ?, ?)",
                     [(6, True, "City: Large", None), (8, True, "City: Large", None), (7, False, None, None),
                      (2, False, "City: Midsize", "npc.example.edu"), (12, False, "Rural: Fringe", None)])
    conn.execute("CREATE TABLE ipeds_enrollment (school_id INTEGER, first_year_in_state_share DOUBLE)")
    conn.executemany("INSERT INTO ipeds_enrollment VALUES (?, ?)", [(2, 0.85), (4, 0.9), (11, 0.6)])
    conn.execute("CREATE TABLE program_awards (school_id INTEGER, cip_code VARCHAR, program_name VARCHAR, "
                 "credential_level INTEGER, awards_latest INTEGER, awards_prior INTEGER)")
    conn.executemany("INSERT INTO program_awards VALUES (?, ?, ?, ?, ?, ?)", AWARDS)
    conn.execute("CREATE TABLE program_accreditation (school_id INTEGER, accreditor VARCHAR, program_name VARCHAR)")
    ccne = "Commission on Collegiate Nursing Education"
    conn.executemany("INSERT INTO program_accreditation VALUES (?, ?, 'Nursing')", [(4, ccne), (2, ccne)])
    conn.execute("CREATE TABLE closed_schools (school_id INTEGER)")
    conn.execute("INSERT INTO closed_schools VALUES (13)")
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
    school_list.clear_cache()
    yield
    school_list.clear_cache()
    database.use_duckdb(None, None)


def shown(result):
    return [s for c in (REACH, MATCH, SAFETY) for s in result[c]]


def names(result, category):
    return {s["name"] for s in result[category]}


# ---------- Majors ----------

@pytest.mark.parametrize("text, key, cips", [
    ("neuroscience", "neuroscience", ["26.15"]), ("Behavioral Neuroscience", "neuroscience", ["26.15"]),
    ("nursing (BSN)", "nursing", ["51.38"]), ("computer science", "computer_science", ["11.07", "11.01"]),
    ("Mechanical Engineering", "mechanical_engineering", ["14.19"]), ("engineering", "engineering", ["14.*"]),
    ("pre-med", "premed", ["26.01", "26.02"]), ("studio art", "art", ["50.07"]), ("graphic design", "graphic_design",
                                                                                 ["50.04"]),
    ("elementary education", "education", ["13.12", "13.13", "13.10", "13.01"]), ("finance", "finance", ["52.08"]),
])
def test_majors_map_to_cip_codes_with_synonyms(text, key, cips):
    major = school_list.resolve_major(text)
    assert major["key"] == key and major["primary"] == cips


def test_neuroscience_has_related_fields_and_undecided_has_no_filter():
    major = school_list.resolve_major("neuroscience")
    assert "30.25" in major["related"] and major["last"] == ["26.01"] and not major["competitive"]
    assert school_list.resolve_major("Undecided")["undecided"] and school_list.resolve_major("") is None
    assert school_list.resolve_major("pre-med")["note"].startswith("Pre-med is a path")
    assert school_list.resolve_major("nursing")["competitive"]


# ---------- Placement (pure) ----------

def row(rate, sat=None, act=None, policy="Considered but not required", **extra):
    r = {"admission_rate": rate, "test_score_policy": policy, "name": "Test U", "state": "CA", "ownership": 2,
         "student_size": 3000}
    if sat:
        r.update(sat_reading_25th=sat[0] // 2, sat_math_25th=sat[0] - sat[0] // 2,
                 sat_reading_75th=sat[1] // 2, sat_math_75th=sat[1] - sat[1] // 2)
    if act:
        r.update(act_composite_25th=act[0], act_composite_75th=act[1])
    r.update(extra)
    return r


def cat(profile, school, major=None, awards=None):
    return place(normalize(profile), school, major, awards)["category"]


@pytest.mark.parametrize("profile, school, expected", [
    ({"sat": 1600}, row(0.05, sat=(1500, 1570)), REACH),             # band A: reach even above the range
    ({"sat": 1430}, row(0.07, sat=(1510, 1570)), LONG_SHOT),         # Duke for a 1430: never suggested
    ({"sat": 1380}, row(0.25, sat=(1300, 1500)), REACH),             # band B, lower half
    ({"sat": 1460}, row(0.25, sat=(1300, 1500)), MATCH),             # band B, upper half
    ({"sat": 1450}, row(0.55, sat=(1250, 1400)), SAFETY),            # band C above the range, 50%+ admitted
    ({"sat": 1450}, row(0.40, sat=(1250, 1400)), MATCH),             # band C above the range, under 50%
    ({"sat": 1300}, row(0.50, sat=(1250, 1400)), MATCH),             # band C, inside
    ({"sat": 1230}, row(0.70, sat=(1250, 1400)), MATCH),             # band D, just below
    ({"sat": 1270}, row(0.85, sat=(1250, 1400)), SAFETY),            # band E, lower half
    ({"act": 30}, row(0.55, act=(24, 29)), SAFETY),                  # ACT works the same way
    ({}, row(0.25), REACH),                                          # no score: acceptance rate only
    ({}, row(0.70), MATCH),
    ({}, row(0.90), SAFETY),
    ({"sat": 1000}, row(0.50, sat=(1250, 1400), policy="Not considered"), REACH),  # test-blind: rate only
    ({"sat": 1500}, row(None, open_admission=True), SAFETY),         # open admission
])
def test_placement_grid(profile, school, expected):
    assert cat(profile, school) == expected


def test_unplaceable_and_test_required_schools():
    assert cat({}, row(None)) is None and cat({}, row(0)) is None    # 0 is a Scorecard reporting error
    placed = place(normalize({"test_optional": True}), row(0.6, sat=(1100, 1300), policy="Required"))
    assert placed["category"] is None and placed["reason"] == "requires scores"


def test_ipeds_rate_is_used_before_the_scorecard_rate():
    assert school_list.admit_rate({"ipeds_admit_rate": 0.3, "admission_rate": 0.5}) == 0.3
    assert school_list.admit_rate({"ipeds_admit_rate": 0, "admission_rate": 0.5}) == 0.5


def test_concordance_and_best_test():
    assert school_list.act_to_sat(32) == 1430 and school_list.sat_to_act(1430) == 32
    assert school_list.sat_to_act(1600) == 36 and school_list.sat_to_act(500) == 9
    pos = school_list.best_position({"act": 30}, row(0.5, sat=(1250, 1400)))
    assert pos["test"] == "SAT" and pos["score"] == 1370 and pos["converted"]
    pos = school_list.best_position({"sat": 1300, "act": 33}, row(0.5, sat=(1250, 1400), act=(27, 32)))
    assert pos["test"] == "ACT" and pos["score"] == 33  # the stronger test counts


def test_test_optional_student_and_low_scores_at_test_optional_schools():
    # A student who won't send scores is placed by acceptance rate (and GPA where the college reports it).
    assert place(normalize({"sat": 1500, "test_optional": True}), row(0.5, sat=(1250, 1400)))["position"] is None
    # A low score at a test-optional band C-E school: placed as a test-optional applicant when that is better.
    placed = place(normalize({"sat": 1000, "gpa": 3.8}), row(0.85, sat=(1150, 1300)))
    assert placed["category"] == SAFETY and "test_optional" in placed["adjustments"]
    # ...but never in band A or B: a long shot stays a long shot.
    assert cat({"sat": 1300}, row(0.08, sat=(1480, 1560))) == LONG_SHOT


def test_gpa_rigor_and_cds_rules():
    cds = {"gpa_average": 3.9, "cds_year": "2025-26"}
    placed = place(normalize({"sat": 1450, "gpa": 3.5}), row(0.55, sat=(1250, 1400), **cds))
    assert placed["category"] == MATCH and "cds_gpa" in placed["adjustments"]
    assert any("Common Data Set" in line for line in placed["lines"])
    assert cat({"sat": 1450, "gpa": 3.2}, row(0.55, sat=(1250, 1400))) == MATCH        # GPA under 3.3 caps band C
    assert cat({"sat": 1450, "gpa": 2.9}, row(0.45, sat=(1250, 1400))) == LONG_SHOT    # GPA under 3.0 at band C
    assert cat({"sat": 1450, "gpa": 2.9}, row(0.70, sat=(1250, 1400))) == MATCH        # ...and caps band D
    assert cat({"sat": 1580, "rigor": "standard"}, row(0.10, sat=(1450, 1550))) == LONG_SHOT
    assert cat({"gpa": 3.95}, row(0.10)) == REACH                                       # no comparison, strong GPA
    assert cat({"gpa": 3.5}, row(0.10)) == LONG_SHOT                                    # below the selective bar
    assert cat({"gpa": 3.0}, row(0.70)) == SAFETY                                       # band D with a GPA
    assert cat({"gpa": 3.85, "sat": 1600}, row(0.04, sat=(1500, 1570))) == REACH       # band A never better


def test_residency_moves_selective_publics_one_step():
    public = row(0.45, sat=(1250, 1450), ownership=1, state="NC", first_year_in_state_share=0.8, student_size=20000)
    assert cat({"sat": 1400, "home_state": "NC"}, public) == SAFETY
    assert cat({"sat": 1400, "home_state": "OH"}, public) == REACH
    no_state = place(normalize({"sat": 1400}), public)
    assert no_state["category"] == MATCH and any("add your home state" in line for line in no_state["lines"])


def test_competitive_majors_are_a_cautious_step():
    nursing = school_list.resolve_major("nursing")
    big_public = row(0.85, sat=(1000, 1200), ownership=1, student_size=30000)
    placed = place(normalize({"sat": 1150}), big_public, nursing, 300)
    assert placed["category"] == MATCH and placed["competitive_fired"]
    assert any("admits directly to the major" in line for line in placed["lines"])
    assert place(normalize({"sat": 1150}), big_public, nursing, 40)["category"] == SAFETY   # small program
    cs = school_list.resolve_major("computer science")
    assert cat({"sat": 1460}, row(0.25, sat=(1300, 1500)), cs, 500) == REACH                # very selective
    assert cat({"sat": 1450}, row(0.55, sat=(1250, 1400)), cs, 500) == SAFETY               # not in band C


def test_ease_orders_without_percentages():
    easy = place(normalize({"sat": 1450}), row(0.9, sat=(1100, 1300)))
    hard = place(normalize({"sat": 1450}), row(0.6, sat=(1350, 1500)))
    assert school_list.ease(easy, row(0.9, sat=(1100, 1300))) > school_list.ease(hard, row(0.6, sat=(1350, 1500)))


# ---------- Price (pure) ----------

PRICED = {"ownership": 1, "state": "CA", "cost_net_price_income_48_75k": 9000, "cost_net_price_income_110k_plus": 20000,
          "cost_avg_net_price": 12000, "tuition_fees_in_state": 14000, "tuition_fees_out_of_state": 46000,
          "total_price_in_state_on_campus": 38000, "total_price_out_of_state_on_campus": 70000}


def test_price_without_income_is_the_full_cost_and_never_within_budget():
    price = price_for(normalize({"budget": 80000}), PRICED)
    assert price["basis"] == "full_price_no_income" and price["value"] == 70000 and not price["certain"]
    line = school_list.price_line(price, school_list.budget_fit(price, 80000))
    assert "Within your budget" not in line and "Fits your budget at full price" in line
    assert "average net price for aided students $12,000" in line


def test_price_with_income_bracket_out_of_state_and_ranges():
    p = price_for(normalize({"family_income": 60000, "home_state": "CA"}), PRICED)
    assert (p["value"], p["basis"], p["certain"]) == (9000, "income", True)
    p = price_for(normalize({"family_income": 60000, "home_state": "OR"}), PRICED)
    # out of state: from the in-state figure plus the tuition difference up to the out-of-state cost (5.1b)
    assert p["basis"] == "out_of_state_range" and (p["low"], p["high"]) == (9000 + 32000, 70000)
    assert p["value"] == (41000 + 70000) / 2 and p["estimate"] and not p["certain"]
    line = school_list.price_line(p, school_list.budget_fit(p, 60000))
    assert "Within your budget" not in line and "May fit your budget" in line
    p = price_for(normalize({"income_bracket": "150_200k", "home_state": "CA"}), PRICED)
    assert p["basis"] == "range" and (p["low"], p["high"], p["value"]) == (20000, 38000, 29000)
    assert price_for(normalize({"income_bracket": "200k_plus", "home_state": "CA"}), PRICED)["value"] == 38000
    full = price_for(normalize({"full_pay": True, "home_state": "CA"}), PRICED)
    assert (full["value"], full["basis"], full["certain"]) == (38000, "cost_of_attendance", True)
    missing = price_for(normalize({"family_income": 90000, "home_state": "CA"}), PRICED)
    assert missing["basis"] == "average_fallback" and missing["value"] == 12000


def test_budget_fit_labels():
    fit = school_list.budget_fit
    assert fit({"value": 20000}, 20000) == "fits" and fit({"value": 22000}, 20000) == "stretch"
    assert fit({"value": 40000}, 20000) == "over" and fit({"value": None}, 20000) == "unknown"
    assert fit({"value": 1}, None) is None


# ---------- The list, from SQL ----------

def test_default_list_is_balanced_and_never_has_long_shots(list_db):
    result = build_school_list({"sat": 1300, "home_state": "CA"}, 5)
    assert result["targets"] == {REACH: 3, MATCH: 5, SAFETY: 4}
    items = shown(result)
    assert items and not any(s["long_shot"] for s in items)
    assert "Ivy University" not in {s["name"] for s in items}          # band A, far below: a long shot
    assert result["left_out"]["long_shot"] >= 1
    assert {"Closed College", "No Rate College", "Bay Community College"}.isdisjoint({s["name"] for s in items})
    for s in items:
        assert s["category"] in (REACH, MATCH, SAFETY) and s["label"] in ("Reach", "Match", "Likely")
        assert s["reasons"][0].split(":")[0].split(" (")[0] in ("Reach", "Match", "Likely")


def test_groups_are_ordered_easiest_first_with_an_estimate_not_a_percentage(list_db):
    result = build_school_list({"sat": 1300, "home_state": "CA"}, 5)
    assert result["order"] == "Easiest to hardest to get into (estimate)"
    for c in (REACH, MATCH, SAFETY):
        eases = [s["ease"] for s in result[c]]
        assert eases == sorted(eases, reverse=True)
    text = " ".join(r for s in shown(result) for r in s["reasons"])
    assert "chance" not in text.lower() and "guarantee" not in text.lower()


def test_major_filter_uses_cip_codes_and_labels_related_programs(list_db):
    result = build_school_list({"sat": 1300, "intended_major": "neuroscience", "home_state": "CA"}, 5)
    assert result["major"]["cips"] == ["26.15"]
    for s in shown(result):
        assert s["program"] and (s["program"].startswith("Neurobiology") or s["program_is_related"]), s
    assert any(s["program_awards"] == 150 for s in shown(result))       # program size from program_awards


def test_nursing_needs_an_accredited_program(list_db):
    result = build_school_list({"sat": 1100, "intended_major": "nursing", "home_state": "CA"}, 5)
    assert "Low Graduation University" not in {s["name"] for s in shown(result)}
    assert result["left_out"]["not_accredited"] >= 1


def test_budget_rules_and_financial_safety(list_db):
    result = build_school_list({"sat": 1300, "family_income": 95000, "budget": 20000, "home_state": "CA"}, 5)
    for s in shown(result):
        assert s["budget_fit"] != "over" or s["net_price_basis"] == "average_fallback" and s["category"] == REACH
    assert any(s["financial_safety"] for s in result[SAFETY])
    assert any(s["state"] == "CA" and s["ownership"] == "Public" for s in shown(result))   # home-state public


def test_no_income_allows_full_price_overages_only_as_reach_or_match(list_db):
    result = build_school_list({"sat": 1350, "budget": 30000}, 5)
    assert "home_state" in result["asks"] and "family_income" in result["asks"]
    for s in shown(result):
        assert s["net_price_basis"] in ("full_price_no_income", None)
        assert not (s["budget_fit"] == "over" and s["category"] == SAFETY)
        assert not any("Within your budget" in r for r in s["reasons"])
    over = [s for s in shown(result) if s["budget_fit"] == "over"]
    assert len(over) <= sum(result["targets"].values()) // 2      # at most half the list (LIST_METHOD.md 5.2)


def test_community_college_when_no_four_year_school_fits(list_db):
    result = build_school_list({"sat": 1000, "family_income": 20000, "budget": 4500, "home_zip": HOME_ZIP}, 5)
    likely = result[SAFETY]
    assert likely and likely[0]["community_college"] and likely[0]["financial_safety"]
    assert any("community colleges" in n for n in result["notes"])


def test_quality_floor_keeps_low_graduation_schools_out(list_db):
    result = build_school_list({"sat": 1100, "home_state": "CA"}, 5)
    assert "Low Graduation University" not in {s["name"] for s in shown(result)}


def test_preferences_rank_but_filters_filter(list_db):
    public = build_school_list({"ownership": "public", "sat": 1300, "home_state": "CA"}, 5)
    assert all(s["ownership"] == "Public" for s in shown(public))
    only = build_school_list({"states": ["NV"], "sat": 1100, "home_state": "CA"}, 5)
    assert {s["state"] for s in shown(only)} <= {"NV"}
    prefer = build_school_list({"states": ["NV"], "state_mode": "prefer", "sat": 1100, "home_state": "CA"}, 5)
    assert {s["state"] for s in shown(prefer)} - {"NV"}                    # a preference, not a filter
    near = build_school_list({"sat": 1300, "home_zip": HOME_ZIP, "max_distance_miles": 100}, 5)
    assert all(s["distance_miles"] <= 100 for s in shown(near)) and near["home_state_used"] == "CA"


def test_test_optional_students_skip_test_required_schools(list_db):
    result = build_school_list({"test_optional": True, "gpa": 3.6, "home_state": "CA"}, 5)
    assert "Scores Required College" not in {s["name"] for s in shown(result)}
    assert result["left_out"]["requires_scores"] >= 1
    assert any("test-optional" in n for n in result["notes"])


def test_free_plan_cut_and_pro_show_more(list_db):
    full = build_school_list({"sat": 1250, "home_state": "CA"}, 5, more=5)
    cut = school_list.limit_list(full, 2)
    assert all(len(cut[c]) <= 2 for c in (REACH, MATCH, SAFETY)) and cut["more"] == {c: [] for c in (REACH, MATCH,
                                                                                                    SAFETY)}
    assert sum(cut["hidden"].values()) == cut["full_list_size"] - len(shown(cut))
    core = {s["id"] for s in shown(full)}
    extra = [s for c in (REACH, MATCH, SAFETY) for s in full["more"][c]]
    assert not core & {s["id"] for s in extra} and not any(s["long_shot"] for s in extra)


def test_schools_for_ids_flags_long_shots_and_unplaceable_schools(list_db):
    items = {s["id"]: s for s in school_list.schools_for_ids([1, 7, 2], {"sat": 1250, "home_state": "CA"})}
    assert items[1]["category"] == REACH and items[1]["long_shot"] and items[1]["label"] == "Long shot"
    assert items[7]["category"] is None and "can't place" in items[7]["reasons"][0]
    assert items[2]["category"] in (REACH, MATCH, SAFETY)


def test_unknown_zip_and_distance_without_zip_are_explained(list_db):
    with pytest.raises(school_list.ListError, match="wasn't found"):
        build_school_list({"home_zip": "00000"}, 2)
    with pytest.raises(school_list.ListError, match="ZIP"):
        build_school_list({"max_distance_miles": 50}, 2)


def test_a_list_is_fast(list_db):
    build_school_list({"sat": 1300}, 5)
    started = time.perf_counter()
    for _ in range(5):
        build_school_list({"sat": 1300, "intended_major": "biology", "home_state": "CA", "budget": 30000}, 5)
    assert (time.perf_counter() - started) / 5 < 1.0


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


def test_free_users_see_part_of_the_balanced_list_and_an_upgrade_line(client):
    body = client.post("/me/school-list", json={"sat": 1250, "home_state": "CA", "per_category": 10},
                       headers=auth("tok-free")).json()
    assert body["plan"] == "free" and body["per_category"] == plans.FREE_LIST_PER_CATEGORY
    assert all(len(body[c]) <= plans.FREE_LIST_PER_CATEGORY for c in (REACH, MATCH, SAFETY))
    assert body["upgrade"] is (sum(body["hidden"].values()) > 0)
    assert body["full_list_size"] >= len(shown(body))


def test_pro_users_get_the_full_list_and_more_on_request(client):
    body = client.post("/me/school-list", json={"sat": 1250, "home_state": "CA"}, headers=auth("tok-pro")).json()
    assert body["plan"] == "pro" and body["per_category"] == plans.PRO_LIST_PER_CATEGORY
    assert body["upgrade"] is False and set(body["more"]) == {REACH, MATCH, SAFETY}
    body = client.post("/me/school-list", json={"sat": 1250, "per_category": 1}, headers=auth("tok-pro")).json()
    assert body["per_category"] == 1


def test_endpoint_accepts_the_new_inputs_and_validates(client):
    ok = {"sat": 1300, "gpa": 3.7, "income_bracket": "150_200k", "home_state": "INTL", "rigor": "very",
          "setting": "city", "state_mode": "prefer", "states": ["CA"], "ed_willing": True, "test_optional": False}
    assert client.post("/me/school-list", json=ok, headers=auth("tok-pro")).status_code == 200
    assert client.post("/me/school-list", json={"income_bracket": "full_pay"}, headers=auth("tok-pro")).status_code \
        == 200
    for bad in ({"sat": 2000}, {"act": 40}, {"home_zip": "9472"}, {"ownership": "charter"}, {"size": "huge"},
                {"per_category": 50}, {"states": ["California"]}, {"income_bracket": "lots"}, {"rigor": "max"},
                {"home_state": "Ohio"}, {"gpa": 6}):
        assert client.post("/me/school-list", json=bad, headers=auth("tok-pro")).status_code == 422, bad
    response = client.post("/me/school-list", json={"home_zip": "00000"}, headers=auth("tok-pro"))
    assert response.status_code == 400 and "wasn't found" in response.json()["detail"]


def test_the_page_keeps_the_beta_note_until_the_benchmark_bar_is_met():
    from pathlib import Path

    page = (Path(__file__).resolve().parents[1] / "frontend" / "lists.html").read_text()
    results = (Path(__file__).resolve().parents[1] / "docs" / "counseling" / "BENCHMARK_RESULTS.md").read_text()
    if "Release bar met: no" in results:
        assert "beta-note" in page
    else:
        assert "Based on public data and counselor-designed rules; not a prediction" in page


# ---------- list-v3: where a list looks, exchanges, merit, shape ----------

def test_out_of_state_publics_need_a_national_draw_a_border_or_a_tuition_deal():
    ok = school_list.out_of_state_public_ok
    tx = normalize({"home_state": "TX"})
    regional = {"ownership": 1, "state": "CA", "carnegie_basic": "Master's Colleges & Universities: Larger Programs"}
    assert not ok(tx, regional, None, None)
    assert ok(tx, {**regional, "carnegie_basic": "Doctoral Universities: Highest Research Activity"}, None, None)
    assert ok(tx, {**regional, "state": "OK"}, None, None)                         # neighboring state
    assert ok(tx, regional, None, {"program": "WUE"})                               # tuition exchange
    assert ok(normalize({"home_state": "TX", "states": ["CA"]}), regional, None, None)   # the student asked
    assert ok(normalize({"home_state": "TX", "max_distance_miles": 300}), regional, 250, None)
    assert ok(tx, {**regional, "ownership": 2}, None, None)                         # privates: no such rule
    assert ok(tx, {**regional, "state": "TX"}, None, None)


def test_service_academies_seminaries_and_tiny_schools_are_not_suggested():
    assert not school_list.suggestible({"name": "United States Naval Academy", "student_size": 4400})
    assert not school_list.suggestible({"name": "Some Seminary", "student_size": 900,
                                        "carnegie_basic": "Special Focus Four-Year: Faith-Related Institutions"})
    assert not school_list.suggestible({"name": "Tiny College", "student_size": 150})
    assert school_list.suggestible({"name": "Maine Maritime Academy", "student_size": 942})
    assert school_list.suggestible({"name": "Unknown Size College", "student_size": None})


EXCHANGE_ROW = {**PRICED, "id": 99, "state": "ID"}


def test_regional_exchange_prices_are_estimates_with_the_program_named(monkeypatch):
    monkeypatch.setattr(school_list, "_exchanges",
                        lambda: {99: [("WUE", {"WA", "OR"}, 1.5, "https://www.wiche.edu/x")]})
    full = price_for(normalize({"full_pay": True, "home_state": "WA"}), EXCHANGE_ROW)
    assert full["basis"] == "exchange" and not full["certain"] and full["estimate"]
    assert full["value"] == 38000 + 7000 and full["coa"] == 70000            # in-state cost + half the tuition
    line = school_list.price_line(full, school_list.budget_fit(full, 50000))
    assert "Western Undergraduate Exchange (WUE)" in line and "Within your budget" not in line
    assert "if you get the exchange rate" in line
    aided = price_for(normalize({"family_income": 60000, "home_state": "WA"}), EXCHANGE_ROW)
    assert aided["basis"] == "exchange" and aided["value"] == 9000 + 7000
    assert price_for(normalize({"full_pay": True, "home_state": "TX"}), EXCHANGE_ROW)["basis"] == "cost_of_attendance"
    c = {"price": full, "placed": {"category": SAFETY}}
    assert not school_list._financial_safety(c, 60000)                     # never the financial safety


def test_merit_price_needs_the_colleges_own_cds_and_a_strong_applicant():
    row = {**PRICED, "pct_ftfy_merit_aid_no_need": 40.0, "avg_merit_award_ftfy": 15000, "aid_year": "2025-26"}
    profile = normalize({"sat": 1450, "home_state": "OR"})
    strong = {"position": {"where": "above"}}
    price = price_for(normalize({"budget": 50000, "home_state": "OR"}), row)
    with_merit = school_list.merit_price(profile, row, strong, price)
    assert with_merit["basis"] == "merit_estimate" and with_merit["value"] == price["value"] - 15000
    assert not with_merit["certain"]
    line = school_list.price_line(with_merit, school_list.budget_fit(with_merit, 56000))
    assert "isn't guaranteed" in line and "only with merit aid" in line and "Within your budget" not in line
    assert school_list.merit_price(profile, row, {"position": {"where": "low"}}, price) is None
    assert school_list.merit_price(profile, {**row, "pct_ftfy_merit_aid_no_need": 10.0}, strong, price) is None


def test_list_shape_follows_the_student_within_bounds():
    low, high = school_list.flex_bounds(school_list.targets_for(5))
    assert low == {REACH: 1, MATCH: 3, SAFETY: 3} and high == {REACH: 4, MATCH: 7, SAFETY: 7}
    assert school_list.flex_bounds(school_list.targets_for(2)) == ({REACH: 2, MATCH: 2, SAFETY: 2},) * 2


def test_regional_tuition_csv_comes_from_official_pages():
    import load_regional_tuition as loader

    rows = loader.read_rows()
    assert len(rows) >= 250
    assert {r[1] for r in rows} == {"WUE", "MSEP", "MN_RECIPROCITY"}
    for school_id, program, host, _, _, homes, share, _, url, _ in rows:
        assert url.startswith("https://") and host not in homes.split() and 1.0 <= share <= 1.5
    assert any(r[1] == "WUE" and r[3] == "University of Idaho" and "WA" in r[5].split() for r in rows)
    assert not any(r[1] == "MN_RECIPROCITY" and "SD" in r[5].split() for r in rows)   # ended after 2023-24


def test_regional_tuition_csv_rejects_bad_rows(tmp_path):
    import load_regional_tuition as loader

    head = ("program,host_state,institution_name,school_id,two_year,home_states,max_tuition_share_of_in_state,rule,"
            "source_url,checked_on,note\n")
    bad = tmp_path / "bad.csv"
    bad.write_text(head + "WUE,ID,X,1,no,WA,1.5,r,http://example.org,2026-12-27,\n")
    with pytest.raises(ValueError):
        loader.read_rows(bad)
    skipped = tmp_path / "skip.csv"
    skipped.write_text(head + "WUE,WY,New College,,yes,WA,1.5,r,https://www.wiche.edu/x,2026-12-27,\n")
    assert loader.read_rows(skipped) == []


def test_far_away_regional_publics_are_left_out(list_db):
    result = build_school_list({"sat": 1300, "home_state": "TX"}, 5)
    assert not any(s["ownership"] == "Public" for s in shown(result))       # CA/NV publics: no reason to go
    assert result["left_out"]["out_of_state_public"] >= 1
