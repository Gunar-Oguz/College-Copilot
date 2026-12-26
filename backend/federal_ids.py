"""
IPEDS UNITID <-> OPEID crosswalk shared by the federal loaders (FSA lists, Census PSEO).

Federal Student Aid publishes by OPEID: 8 digits, where the first 6 identify the institution (the
Title IV participation agreement) and the last 2 a location (00 = main campus). IPEDS publishes one
OPEID per UNITID in the HD (directory) file. Rules used here:

- exact: the 8-digit OPEID matches a UNITID's OPEID in HD exactly (a specific campus).
- institution-wide facts (HCM status, composite score) apply to every campus sharing the 6-digit
  OPEID: the main campus gets shared=False, other campuses shared=True.
- a closure of one location (OPEID ending in something other than 00) is matched exactly only, so a
  closed branch never marks its main campus as closed.
- IPEDS administrative units (SECTOR 0: system offices such as "Texas A&M University-System Office")
  are left out. They often share the flagship's OPEID, which made the flagship ambiguous and left
  e.g. Texas A&M, CU Boulder, UT Knoxville, Texas Tech and North Texas without PSEO earnings.
- A few institutions have two real IPEDS units on one 8-digit OPEID (main campus plus an online or
  law unit). The rules above cannot choose, so CAMPUS_OVERRIDES maps them by hand, after checking
  each one against IPEDS HD2024 and the Department of Education's DAPIP database (see the table
  in docs/data/FEDERAL_ADDITIONS.md). An override is used only while IPEDS still gives that UNITID
  this exact OPEID, so a stale entry falls back to "no match" instead of a wrong match.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from source_data import DATA_DIR, download, read_csv

HD_URL = "https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip"
HD_PATH = DATA_DIR / "ipeds" / "HD2024.zip"


def clean_opeid(value) -> str | None:
    """An OPEID as an 8-digit string ('1002' -> '00001002'), or None when it is not numeric."""
    if value is None:
        return None
    text = str(value).strip()
    if text.endswith(".0"):  # Excel numbers
        text = text[:-2]
    if text.startswith("-"):  # IPEDS missing-value codes (-1, -2)
        return None
    text = text.replace("-", "")
    if not text.isdigit() or len(text) > 8 or int(text) == 0:
        return None
    return text.zfill(8)


@dataclass(frozen=True)
class CampusOverride:
    """A hand-checked OPEID -> UNITID choice for an OPEID that IPEDS gives to two real units."""

    unitid: int
    name: str  # IPEDS HD2024 INSTNM of the chosen unit
    other_unitids: tuple[int, ...]  # the other IPEDS units sharing the OPEID (not chosen)
    evidence: str
    # (degree levels, CIP prefixes) -> UNITID: rows of these degree levels whose CIP starts with one
    # of the prefixes belong to another unit (Southern University's law degrees: its Law Center).
    by_field: tuple[tuple[frozenset[str], tuple[str, ...], int], ...] = ()
    # degree levels that mix several units and cannot be split (left unmatched for all fields).
    ambiguous_levels: frozenset[str] = frozenset()


# Checked 2026-12-26 against IPEDS HD2024 (UNITID, OPEID, INSTNM, Carnegie class) and ED's DAPIP
# InstitutionCampus file (institution record and its additional locations).
CAMPUS_OVERRIDES: dict[str, CampusOverride] = {
    "00332900": CampusOverride(
        214777, "Pennsylvania State University-Main Campus", (479956,),
        "HD2024: 214777 Main Campus (University Park) and 479956 World Campus both have OPEID 00332900. "
        "PSEO reports World Campus separately (institution 0033290W), so 00332900 is the residential "
        "campus. DAPIP institution 140711 'Pennsylvania State University', University Park."),
    "00389600": CampusOverride(
        240453, "University of Wisconsin-Milwaukee", (491288,),
        "HD2024: 240453 and 491288 'University of Wisconsin-Milwaukee Flex' (online competency-based "
        "unit) share OPEID 00389600. DAPIP institution 150598 for OPEID 00389600 lists only UNITID 240453."),
    "00501500": CampusOverride(
        240374, "University of Wisconsin-Parkside", (491297,),
        "HD2024: 240374 and 491297 'University of Wisconsin-Parkside Flex' share OPEID 00501500. DAPIP "
        "institution 150534 for OPEID 00501500 lists only UNITID 240374."),
    "00202500": CampusOverride(
        160621, "Southern University and A & M College", (440916,),
        "HD2024: 160621 (Baton Rouge) and 440916 'Southern University Law Center' share OPEID 00202500. "
        "DAPIP: institution 119243 lists UNITID 160621; the Law Center is its additional location "
        "(UNITID 440916). Law degrees (CIP 22) go to the Law Center; the all-fields professional "
        "doctorate row mixes law and nursing graduates, so it stays unmatched.",
        by_field=((frozenset({"18"}), ("22",), 440916),),
        ambiguous_levels=frozenset({"18"})),
    "00180500": CampusOverride(
        151290, "Indiana Institute of Technology", (492962,),
        "HD2024: 151290 (Fort Wayne) and 492962 'Indiana Institute of Technology-College of Professional "
        "Studies' (its adult and online division, same address) share OPEID 00180500. DAPIP institution "
        "115074 for OPEID 00180500 lists both UNITIDs under one institution. PSEO publishes one figure "
        "for the whole OPEID, so it includes College of Professional Studies graduates."),
}


@dataclass
class Crosswalk:
    by_opeid8: dict[str, list[int]] = field(default_factory=dict)
    main_by_opeid6: dict[str, list[int]] = field(default_factory=dict)
    branches_by_opeid6: dict[str, list[int]] = field(default_factory=dict)

    @classmethod
    def from_hd_rows(cls, rows) -> "Crosswalk":
        by8, main, branches = defaultdict(list), defaultdict(list), defaultdict(list)
        for row in rows:
            opeid = clean_opeid(row.get("OPEID"))
            unitid = str(row.get("UNITID", "")).strip()
            if not opeid or not unitid.isdigit():
                continue
            if str(row.get("SECTOR", "")).strip() == "0":  # administrative unit (system office), not a campus
                continue
            by8[opeid].append(int(unitid))
            (main if opeid.endswith("00") else branches)[opeid[:6]].append(int(unitid))
        return cls(dict(by8), dict(main), dict(branches))

    def exact(self, opeid8: str | None) -> list[int]:
        """UNITIDs whose IPEDS OPEID is exactly this 8-digit OPEID."""
        return sorted(self.by_opeid8.get(opeid8, [])) if opeid8 else []

    def institution(self, opeid8: str | None) -> list[tuple[int, bool]]:
        """(UNITID, shared_with_main_campus) for every campus of the institution (6-digit OPEID).

        The main campus (OPEID ending in 00) comes first with shared=False; when IPEDS has no main
        campus for the OPEID, the exact match (or every campus) is treated as the main one.
        """
        if not opeid8:
            return []
        opeid6 = opeid8[:6]
        main = sorted(self.main_by_opeid6.get(opeid6, []))
        branches = sorted(self.branches_by_opeid6.get(opeid6, []))
        if not main:
            main = self.exact(opeid8) or branches
        main_set = set(main)
        return [(u, False) for u in main] + [(u, True) for u in branches if u not in main_set]

    def campus(self, opeid8: str | None, degree_level: str | None = None, cip: str | None = None) -> int | None:
        """One UNITID for an 8-digit OPEID: the exact match, else the main campus when the OPEID is
        a main-campus one (ends in 00). None when nothing matches or the match is ambiguous, unless
        CAMPUS_OVERRIDES settles it (degree_level and cip, PSEO codes, pick the unit for a field)."""
        exact = self.exact(opeid8)
        if len(exact) == 1:
            return exact[0]
        if exact:
            return self.override(opeid8, exact, degree_level, cip)
        if opeid8 and opeid8.endswith("00"):
            main = self.main_by_opeid6.get(opeid8[:6], [])
            if len(main) == 1:
                return main[0]
        return None


    @staticmethod
    def override(opeid8: str, exact: list[int], degree_level: str | None, cip: str | None) -> int | None:
        rule = CAMPUS_OVERRIDES.get(opeid8)
        if rule is None:
            return None
        for levels, prefixes, unitid in rule.by_field:
            if degree_level in levels and cip and cip != "00" and cip.startswith(prefixes):
                return unitid if unitid in exact else None
        if degree_level in rule.ambiguous_levels and (not cip or cip == "00"):
            return None  # all-fields row of a level that mixes units
        return rule.unitid if rule.unitid in exact else None


def load_crosswalk() -> Crosswalk:
    return Crosswalk.from_hd_rows(read_csv(download(HD_URL, HD_PATH)))
