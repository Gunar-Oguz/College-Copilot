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

    def campus(self, opeid8: str | None) -> int | None:
        """One UNITID for an 8-digit OPEID: the exact match, else the main campus when the OPEID is
        a main-campus one (ends in 00). None when nothing matches or the match is ambiguous."""
        exact = self.exact(opeid8)
        if len(exact) == 1:
            return exact[0]
        if exact:
            return None
        if opeid8 and opeid8.endswith("00"):
            main = self.main_by_opeid6.get(opeid8[:6], [])
            if len(main) == 1:
                return main[0]
        return None


def load_crosswalk() -> Crosswalk:
    return Crosswalk.from_hd_rows(read_csv(download(HD_URL, HD_PATH)))
