# Personalized school lists (reach / match / safety)

`POST /me/school-list` builds a balanced college list for one student from public data only. No AI is
involved: every number is read from the database, and the rules below place each school. Code:
[backend/school_list.py](../backend/school_list.py); tests: [tests/test_school_list.py](../tests/test_school_list.py).

## Web page

[/lists](../frontend/lists.html) ("Lists" in the main navigation) is the form and results page for this API:
three groups with each school's facts, reasons, placement basis (it says plainly when a school is placed by
acceptance rate only), net price with an "Estimate" tag, the notes, Save buttons and an upgrade prompt when
`upgrade` is true. Signed-in users' saved profile (`GET /me/profile`) pre-fills the form; the page itself
stores nothing.

## Who can use it

Signed-in users (401 otherwise). Free users get 2 schools per group (6 in all) and `upgrade: true` when
more qualify; Pro users get 5 per group by default and can ask for up to 10 (`per_category`). The limits
are in [backend/plans.py](../backend/plans.py) (`FREE_LIST_PER_CATEGORY`, `PRO_LIST_PER_CATEGORY`,
`PRO_LIST_PER_CATEGORY_MAX`). A list does not use a daily AI question. Requests are rate-limited per IP.

## Request

Every field is optional (JSON body):

| Field | Type | Meaning |
|---|---|---|
| `sat` | 400-1600 | Total SAT score |
| `act` | 1-36 | ACT composite |
| `gpa` | 0-5 | Accepted but **not used** to place schools: federal data doesn't report admitted students' GPAs (the answer says so). Each school item carries `cds_gpa`/`cds_year` when the college's own Common Data Set reports an average GPA |
| `intended_major` | text | Keeps schools with a bachelor's program whose name contains every word (latest programs year) |
| `home_zip` | 5 digits | Home ZIP code (distance, and the home state if `home_state` is empty) |
| `home_state` | 2 letters | For out-of-state price estimates at public schools |
| `states` | list of 2-letter codes | Only schools in these states |
| `max_distance_miles` | 1-3000 | Needs `home_zip` |
| `budget` | dollars per year | Leaves out schools whose net price is higher (or unknown) |
| `family_income` | dollars per year | Picks the net-price income bracket |
| `ownership` | `any` \| `public` \| `private` \| `private_nonprofit` | |
| `size` | `any` \| `small` (<5,000) \| `medium` (5,000-14,999) \| `large` (15,000+) | Undergraduates |
| `test_optional` | bool | Only schools that don't require SAT/ACT scores |
| `per_category` | 1-10 | Pro only; ignored on Free |

Errors: 422 for values outside these ranges (FastAPI's standard `detail` list), 400 with a plain
`detail` message for an unknown ZIP code or a distance without a ZIP code.

## Response

Shape (the counts and notes here are illustrative):

```json
{
  "reach": [School], "match": [School], "safety": [School],
  "available": {"reach": 12, "match": 30, "safety": 41},
  "per_category": 2,
  "plan": "free",
  "upgrade": true,
  "notes": ["Your GPA isn't used ...", "Only 1 reach school matches your filters ..."],
  "rules": ["Open admission schools are safeties.", "..."]
}
```

`available` counts every school that qualified, before the list was cut to `per_category`.

Each `School` (a real result for SAT 1350, computer science, ZIP 94720, 150 miles, income $90,000, budget $30,000):

```json
{
  "id": 110635, "name": "University of California-Berkeley", "city": "Berkeley", "state": "CA",
  "ownership": "Public", "category": "reach",
  "basis": "acceptance rate",
  "reasons": ["Admits 11% of applicants, so it's a reach for everyone.",
              "Net price for your income ($75,001-$110,000): $15,074 a year, within your budget.",
              "Offers a bachelor's in Computer Science.", "Less than 1 mile from home."],
  "admission_rate": 0.1098, "open_admission": false,
  "sat_range": null, "act_range": null, "test_policy": "Not considered",
  "net_price": 15074, "net_price_is_estimate": false, "net_price_basis": "income",
  "distance_miles": 0.3, "student_size": 33068, "completion_rate": 0.9286,
  "earnings_median_10yr": 92446, "program": "Computer Science", "copilot_score": 91.5
}
```

- `basis`: `open admission`, `acceptance rate` (under 15%), `scores and acceptance rate`, or
  `acceptance rate only` (no score comparison was possible; show this so users know the placement is rough).
- `sat_range` / `act_range`: the middle 50% of admitted students, `[25th, 75th]` (SAT = reading + math).
- `net_price_basis`: `income` (the bracket for `family_income`), `average` (no income given) or
  `average_fallback` (the school doesn't report that bracket, so its average is shown).
- `net_price_is_estimate`: a public school outside the home state (see below).

## Rules

Candidates: bachelor's-granting schools (`highest_degree >= 3`) in the latest College Scorecard year that
pass the filters. Then, in this order:

1. **Open admission** (IPEDS `ipeds_profile.open_admission`): safety.
2. **No acceptance rate** (and not open admission): left out, counted in `notes`. We can't place it honestly.
3. **Acceptance rate under 15%**: reach for everyone, whatever the scores.
4. **Score comparison**, when the student gave a score the school reports a range for (IPEDS
   `ipeds_admissions` 25th/75th percentiles) and the school considers scores (test policy is not
   "Not considered"). SAT is used when both are possible.
   - below the 25th percentile: reach
   - above the 75th percentile: safety if 50%+ are admitted, else match
   - inside the middle 50%: reach if under 30% are admitted; safety if the score is at or above the middle of
     the range and 75%+ are admitted; otherwise match
5. **Acceptance rate only** (no score given, no range reported, or a test-blind school):
   under 30% reach, 30-74% match, 75%+ safety.

Within each group: CollegeCopilot Score, then graduation rate, highest first.

**Net price** is what students receiving federal aid paid after grants (College Scorecard), for the family's
income bracket when an income is given, else the average; negative values (grants above cost) show as $0.
At a public school outside the student's home state the Scorecard figure is for in-state students, so the
price is estimated as net price + (IPEDS out-of-state tuition - in-state tuition) and marked as an estimate.

**Known limits:** SAT composite ranges add the two section percentiles, which is close to but not exactly
the composite percentile. Admission data is for all applicants, not by major or residency (public
universities often admit in-state students at higher rates). No GPA data exists in these sources.

## Privacy

The request's scores, ZIP code, states, distance, income, budget and major are used for that one response only:
the endpoint doesn't store them, log them (errors log the exception type only) or use them in rate-limit keys
(`tests/test_security_privacy.py` checks all three). See docs/SECURITY.md.
