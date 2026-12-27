"""
Load ZIP code coordinates from data/zipcodes.csv, give every school a latitude and
longitude, and create the miles_between() SQL function.

ZIP codes are zero-padded to 5 digits: the CSV stores some without their leading zero
("2771" for 02771 Seekonk, MA), which used to drop New England, New Jersey and Puerto Rico.

When the U.S. Census Bureau Gazetteer ZCTA file is present (data/census_gazetteer/
*_Gaz_zcta_national.txt, or the path in ZIP_GAZETTEER_FILE), it is the official check:
CSV coordinates far from the Gazetteer internal point are reported, and Gazetteer ZCTAs
missing from the CSV are added (Gazetteer coordinates, no city name) when every CSV ZIP
with the same 3-digit prefix is in one state. See docs/data/ZIP_CODES.md.

School coordinates come from College Scorecard (location.lat/lon) when available,
otherwise from the centroid of the school's ZIP code. Many large universities have
their own ZIP codes that are not in the ZIP file, so the API matters.

Safe to re-run. Run again after reloading schools (load_all_years.py --recreate).

Usage (from backend/):
    python load_zipcodes.py
    ZIP_GAZETTEER_FILE=/path/to/2026_Gaz_zcta_national.txt python load_zipcodes.py
"""

import csv
import math
import os
import time
from collections import defaultdict
from pathlib import Path

import requests
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from database import get_db_connection

ROOT_DIR = Path(__file__).resolve().parent.parent
ZIP_FILE = ROOT_DIR / "data" / "zipcodes.csv"
GAZETTEER_DIR = ROOT_DIR / "data" / "census_gazetteer"
load_dotenv(ROOT_DIR / ".env")

# CSV coordinates farther than this from the Gazetteer internal point are reported.
MAX_DISAGREEMENT_MILES = 10.0

API_URL = "https://api.data.gov/ed/collegescorecard/v1/schools"
PER_PAGE = 100
REQUEST_PAUSE_SEC = 0.25

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS zip_codes (
    zip VARCHAR(5) PRIMARY KEY,
    city TEXT NOT NULL,
    state VARCHAR(2) NOT NULL,
    population INTEGER,
    latitude NUMERIC NOT NULL,
    longitude NUMERIC NOT NULL
);
CREATE INDEX IF NOT EXISTS zip_codes_city_idx ON zip_codes (lower(city), state);

ALTER TABLE schools
    ADD COLUMN IF NOT EXISTS latitude NUMERIC,
    ADD COLUMN IF NOT EXISTS longitude NUMERIC;

-- Great-circle distance in miles (haversine).
CREATE OR REPLACE FUNCTION miles_between(lat1 NUMERIC, lon1 NUMERIC, lat2 NUMERIC, lon2 NUMERIC)
RETURNS NUMERIC LANGUAGE sql IMMUTABLE AS $$
    SELECT round((3958.8 * 2 * asin(sqrt(
        power(sin(radians(lat2 - lat1) / 2), 2)
        + cos(radians(lat1)) * cos(radians(lat2)) * power(sin(radians(lon2 - lon1) / 2), 2)
    )))::numeric, 1)
$$;
"""

UPDATE_SCHOOLS_SQL = """
UPDATE schools s
SET latitude = z.latitude, longitude = z.longitude
FROM zip_codes z
WHERE left(s.zip, 5) = z.zip
"""
# Without the API key, keep the (more precise) coordinates schools already have.
UPDATE_MISSING_SCHOOLS_SQL = UPDATE_SCHOOLS_SQL + "AND s.latitude IS NULL\n"

UPDATE_FROM_API_SQL = """
UPDATE schools s
SET latitude = c.latitude, longitude = c.longitude
FROM (VALUES %s) AS c (id, latitude, longitude)
WHERE s.id = c.id
"""


def read_zip_codes(path: Path = ZIP_FILE) -> list[tuple]:
    """Rows of (zip, city, state, population, latitude, longitude), ZIPs zero-padded to 5 digits."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            zip_code = row["zip_code"].strip().zfill(5)
            point = row["geo_point_2d"].strip()
            if len(zip_code) != 5 or not zip_code.isdigit() or "," not in point:
                continue
            lat, lng = (float(part) for part in point.split(","))
            population = int(float(row["population"])) if row["population"] else None
            rows.append((zip_code, row["usps_city"].strip(), row["stusps_code"].strip(), population, lat, lng))
    return rows


def gazetteer_path() -> Path | None:
    """ZIP_GAZETTEER_FILE, else the latest data/census_gazetteer/*_Gaz_zcta_national.txt, else None."""
    if os.getenv("ZIP_GAZETTEER_FILE"):
        return Path(os.environ["ZIP_GAZETTEER_FILE"])
    files = sorted(GAZETTEER_DIR.glob("*_Gaz_zcta_national.txt"))
    return files[-1] if files else None


def read_gazetteer(path: Path) -> dict[str, tuple[float, float]]:
    """ZCTA -> (INTPTLAT, INTPTLONG) from a Census Gazetteer file (pipe- or tab-delimited)."""
    coords = {}
    with open(path, encoding="utf-8-sig") as f:
        header = f.readline()
        delimiter = "|" if "|" in header else "\t"
        names = [name.strip() for name in header.split(delimiter)]
        geoid, lat_col, lng_col = names.index("GEOID"), names.index("INTPTLAT"), names.index("INTPTLONG")
        for line in f:
            parts = [part.strip() for part in line.split(delimiter)]
            if len(parts) < len(names) or not (len(parts[geoid]) == 5 and parts[geoid].isdigit()):
                continue
            try:
                coords[parts[geoid]] = (float(parts[lat_col]), float(parts[lng_col]))
            except ValueError:
                continue
    return coords


def miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in miles (same formula as miles_between())."""
    dlat, dlng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


def coordinate_disagreements(zip_rows: list[tuple], gazetteer: dict, max_miles: float = MAX_DISAGREEMENT_MILES):
    """(zip, state, miles) for CSV ZIPs farther than max_miles from their Gazetteer point, worst first."""
    found = []
    for zip_code, _city, state, _pop, lat, lng in zip_rows:
        if zip_code in gazetteer:
            distance = miles(lat, lng, *gazetteer[zip_code])
            if distance > max_miles:
                found.append((zip_code, state, round(distance, 1)))
    return sorted(found, key=lambda item: -item[2])


def gazetteer_additions(zip_rows: list[tuple], gazetteer: dict) -> tuple[list[tuple], list[str]]:
    """Rows for Gazetteer ZCTAs missing from the CSV, and the ZCTAs skipped.

    The state comes from the CSV ZIPs with the same 3-digit prefix and only when they all
    share one state; city is left empty and population unknown.
    """
    prefix_states = defaultdict(set)
    for row in zip_rows:
        prefix_states[row[0][:3]].add(row[2])
    known = {row[0] for row in zip_rows}
    added, skipped = [], []
    for zcta in sorted(set(gazetteer) - known):
        states = prefix_states.get(zcta[:3], set())
        if len(states) == 1:
            added.append((zcta, "", next(iter(states)), None, *gazetteer[zcta]))
        else:
            skipped.append(zcta)
    return added, skipped


def merge_gazetteer(zip_rows: list[tuple], path: Path | None) -> list[tuple]:
    """Check zip_rows against the Gazetteer file, print the findings and return rows plus additions."""
    if not path or not path.exists():
        print("No Census Gazetteer file: ZIP coordinates not cross-checked")
        return zip_rows
    gazetteer = read_gazetteer(path)
    print(f"Read {len(gazetteer)} ZCTAs from {path.name}")
    far = coordinate_disagreements(zip_rows, gazetteer)
    print(f"{len(far)} CSV ZIPs are more than {MAX_DISAGREEMENT_MILES:g} miles from the Gazetteer point"
          + (f"; worst: {', '.join(f'{z} {s} {d} mi' for z, s, d in far[:10])}" if far else ""))
    added, skipped = gazetteer_additions(zip_rows, gazetteer)
    print(f"Added {len(added)} Gazetteer ZCTAs missing from the CSV; skipped {len(skipped)} with no single state"
          + (f" ({', '.join(skipped[:20])})" if skipped else ""))
    return zip_rows + added


def fetch_school_coordinates(api_key: str) -> list[tuple[int, float, float]]:
    coords = []
    page = 0
    while True:
        response = requests.get(
            API_URL,
            params={
                "api_key": api_key, "fields": "id,location.lat,location.lon",
                "per_page": PER_PAGE, "page": page,
            },
            timeout=60,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
        coords.extend(
            (school["id"], school["location.lat"], school["location.lon"])
            for school in results
            if school.get("location.lat") is not None and school.get("location.lon") is not None
        )
        if len(results) < PER_PAGE:
            return coords
        page += 1
        time.sleep(REQUEST_PAUSE_SEC)


def main():
    zip_rows = read_zip_codes()
    print(f"Read {len(zip_rows)} ZIP codes")
    zip_rows = merge_gazetteer(zip_rows, gazetteer_path())
    api_key = os.getenv("COLLEGE_SCORECARD_API_KEY")
    school_coords = fetch_school_coordinates(api_key) if api_key else []
    print(f"Fetched coordinates for {len(school_coords)} schools from College Scorecard")

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(SCHEMA_SQL)
            cursor.execute("TRUNCATE zip_codes")
            execute_values(
                cursor,
                "INSERT INTO zip_codes (zip, city, state, population, latitude, longitude) VALUES %s",
                zip_rows,
            )
            cursor.execute(UPDATE_SCHOOLS_SQL if school_coords else UPDATE_MISSING_SCHOOLS_SQL)
            print(f"Located {cursor.rowcount} school rows by ZIP"
                  + ("" if school_coords else " (only those without coordinates: no College Scorecard data)"))
            if school_coords:
                execute_values(cursor, UPDATE_FROM_API_SQL, school_coords, page_size=len(school_coords))
                print(f"Located {cursor.rowcount} school rows from College Scorecard")
            cursor.execute("SELECT count(latitude), count(*) FROM schools")
            located, total = cursor.fetchone()
        conn.commit()
    finally:
        conn.close()
    print(f"Schools with coordinates: {located} / {total} ({100 * located / total:.1f}%)")


if __name__ == "__main__":
    main()
