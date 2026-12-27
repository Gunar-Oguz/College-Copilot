# ZIP codes and school coordinates

Table `zip_codes` (ZIP → city, state, population, latitude, longitude) powers distance search,
"near me" filters and the school-list home location. It is loaded by `backend/load_zipcodes.py`
(refresh step `load_zipcodes` in `scripts/refresh_data.py`).

## What was wrong (fixed 2026-12-27)

`data/zipcodes.csv` stores 2,569 ZIP codes without their leading zero (`2771;Seekonk;MA`,
`728;Ponce;PR`). The loader skipped every ZIP shorter than 5 characters, so **MA, CT, RI, NH, VT,
ME, NJ, PR and VI had no ZIP codes at all** (plus one NY ZIP). A student entering 02138 (Cambridge)
got "ZIP code wasn't found", and schools there could only be located by College Scorecard coordinates.

Fix: ZIPs are zero-padded to 5 digits (`zfill`); city and state still come from the CSV.

## Official check: U.S. Census Bureau Gazetteer (ZCTA)

- Source: U.S. Census Bureau, 2026 Gazetteer Files, ZIP Code Tabulation Areas, national file
  <https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2026_Gazetteer/2026_Gaz_zcta_national.zip>
  (33,791 ZCTAs; pipe-delimited `GEOID|...|INTPTLAT|INTPTLONG`). Retrieved 2026-12-27.
  SHA-256 of the zip: `f1e9046b91f6e60686a99343cb2752834c02b0764939403b331c78c017e2c54c`.
- Where it goes: unzip into `data/census_gazetteer/` (ignored by git through `data/*`), or point
  `ZIP_GAZETTEER_FILE` at the `.txt`. Without the file the loader still works, unchecked.
- What the loader does with it:
  1. **Verifies** CSV coordinates against the Gazetteer internal point (INTPTLAT/INTPTLONG) and prints
     ZIPs more than 10 miles apart. 2026 run: 219 of 33,121, nearly all very large rural ZCTAs
     (AK 58, CA 23, TX 19, UT 18, ...; worst 99519 Anchorage AK 114.8 mi). In the fixed states only
     5 ME ZIPs (10.8–16.5 mi) and 00680 PR (15.4 mi). CSV coordinates are kept as they are.
  2. **Adds** Gazetteer ZCTAs missing from the CSV, with Gazetteer coordinates, an empty city and no
     population, only when every CSV ZIP with the same 3-digit prefix is in one state (that state is
     used). 2026 run: 851 added (e.g. 08544 Princeton University, NJ; 02133 Massachusetts State House),
     2 skipped (06338 – prefix 063 is CT and NY; 83438 – prefix 834 is ID and WY).
     Location labels show "08544 (NJ)" for these.
- School coordinates: with `COLLEGE_SCORECARD_API_KEY`, every school gets its ZIP centroid and then
  the Scorecard campus point (unchanged behaviour). **Without the key, only schools with no coordinates
  get a ZIP centroid**, so existing (more precise) coordinates are never overwritten.

## Run locally

```bash
mkdir -p data/census_gazetteer && cd data/census_gazetteer
curl -sSfO https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2026_Gazetteer/2026_Gaz_zcta_national.zip
unzip 2026_Gaz_zcta_national.zip && cd ../../backend
DATABASE_URL=postgresql:///collegecopilot python load_zipcodes.py
# or: python scripts/refresh_data.py --only load_zipcodes   (from the repo root)
```

## Production step (owner / cloud role only — not run by the agent)

Production still has the old, incomplete table. After this change is merged, the owner (or the cloud
role that holds the production credentials) runs, from a checkout of the merged code with the Gazetteer
file downloaded as above:

```bash
cd backend
DATABASE_URL='<production DATABASE_URL>' COLLEGE_SCORECARD_API_KEY='<key>' python load_zipcodes.py
```

or the refresh pipeline step `load_zipcodes` (`scripts/refresh_data.py --only load_zipcodes`) with
the production `DATABASE_URL`. Then check:
`SELECT state, count(*) FROM zip_codes WHERE state IN ('MA','CT','RI','NH','VT','ME','NJ','PR') GROUP BY 1;`
should match the "after" column below, and `SELECT zip, city, state FROM zip_codes WHERE zip = '02138';`
should return Cambridge, MA. If production uses the DuckDB demo export, re-run `scripts/export_duckdb.py`.

## Verification (local database, 2026-12-27)

| State | Before | After | of which Gazetteer-only |
|---|---|---|---|
| MA | 0 | 544 | 7 |
| CT | 0 | 289 | 7 |
| RI | 0 | 81 | 4 |
| NH | 0 | 249 | 1 |
| VT | 0 | 267 | 12 |
| ME | 0 | 434 | 2 |
| NJ | 0 | 600 | 5 |
| PR | 0 | 133 | 2 |
| VI | 0 | 11 | 0 |
| **All** | **30,552 (47 states/territories)** | **33,972 (56)** | **851** |

Spot check against the Gazetteer internal point (distance from the stored coordinates):
02138 Cambridge MA 0.02 mi · 06511 New Haven CT 0.08 · 02912 Providence RI 0.05 · 03755 Hanover NH 2.7 ·
05401 Burlington VT 0.4 · 04101 Portland ME 0.03 · 07102 Newark NJ 0.04 · 08544 Princeton NJ 0.0
(Gazetteer-added) · 00901 San Juan PR 0.19 · 01608 Worcester MA 0.02.

Schools with coordinates (school-year rows), run without the Scorecard key: 62,150 / 62,730 before,
62,610 / 62,730 after (+460; none of the 62,150 existing coordinates changed).

Tests: `tests/test_zipcodes_loader.py` (zero-padding, Gazetteer parsing, disagreement report,
additions, school-coordinate safeguard; no network or database).
