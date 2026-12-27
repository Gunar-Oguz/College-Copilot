"""Majors: what a student types (or asks about) -> the 4-digit CIP families the federal data uses.

One shared map for every feature that works with majors:
- the Ask planner (guardrails.major_hint adds the CIP codes to a question that names a major, and the system
  prompt lists every family, so "neuroscience under 30k" filters schools that award the degree, and a school
  that reports computer science under 11.01 instead of 11.07 isn't called "not reported");
- the school list builder (docs/counseling/LIST_METHOD.md section 4.1; the list-v2 branch keeps the same table in
  school_list.MAJOR_CIPS and should import it from here when it merges).

Each entry: (key, label, pattern, primary CIPs, related CIPs, last-resort CIPs, competitive, note).
- pattern matches a major typed in a form field ("neuro", "comp sci"); first match wins, so specific entries
  come before general ones.
- primary: the CIP families of the major itself. Colleges report the same major under different codes (computer
  science is 11.07 at some schools and 11.01 at others), so all of them count.
- related: close fields to try (and label as related) before saying a school has no figures for the major.
- last: a last resort (e.g. general biology for neuroscience).
- "14.*" means every engineering CIP.
QUESTION_PATTERNS holds a stricter pattern per key for free-text questions, where loose words would misfire
("financial aid" is not finance, "economic mobility" is not economics, "it" is not information technology).
"""

import re

MAJOR_CIPS = [
    ("neuroscience", "Neuroscience", r"neuro", ["26.15"], ["30.10", "30.25", "42.27"], ["26.01"], False, None),
    ("nursing", "Nursing", r"nurs|\bbsn\b|registered nurse|\brn\b", ["51.38"], [], [], True, None),
    ("premed", "Pre-med", r"pre-?med|pre-?health|medicine|doctor", ["26.01", "26.02"], ["26.15", "40.05"], [],
     False, "Pre-med is a path, not a major: we look for biology programs."),
    ("biomedical_engineering", "Biomedical engineering", r"biomedical eng|bioengineer|\bbme\b", ["14.05"],
     ["14.01"], [], True, None),
    ("computer_engineering", "Computer engineering", r"computer eng", ["14.09"], ["11.07", "14.10"], [], True, None),
    ("mechanical_engineering", "Mechanical engineering", r"mechanical", ["14.19"], ["14.01"], [], True, None),
    ("electrical_engineering", "Electrical engineering", r"electrical|electronics|\bece\b", ["14.10"],
     ["14.01", "14.09"], [], True, None),
    ("civil_engineering", "Civil engineering", r"civil eng", ["14.08"], ["14.01"], [], True, None),
    ("chemical_engineering", "Chemical engineering", r"chemical eng", ["14.07"], ["14.01"], [], True, None),
    ("aerospace_engineering", "Aerospace engineering", r"aerospace|aeronautic|astronautic", ["14.02"], ["14.01"],
     [], True, None),
    ("industrial_engineering", "Industrial engineering", r"industrial eng", ["14.35"], ["14.01"], [], True, None),
    ("engineering", "Engineering", r"engineer", ["14.*"], [], [], True, None),
    ("data_science", "Data science", r"data sci|analytics", ["30.70"], ["11.07", "27.05"], [], True, None),
    ("computer_science", "Computer science", r"computer|\bcs\b|software|programming|coding|comp sci",
     ["11.07", "11.01"], ["14.09", "11.04"], [], True, None),
    ("information_technology", "Information technology", r"information tech|\bit\b|cyber", ["11.10", "11.01"],
     ["11.07"], [], False, None),
    ("finance", "Finance", r"financ", ["52.08"], ["52.02"], [], True, None),
    ("accounting", "Accounting", r"account", ["52.03"], ["52.02"], [], True, None),
    ("marketing", "Marketing", r"marketing", ["52.14"], ["52.02"], [], True, None),
    ("economics", "Economics", r"econom", ["45.06"], ["52.06", "52.01"], [], False, None),
    ("business", "Business", r"business|management|commerce|entrepreneur", ["52.02", "52.01"],
     ["52.03", "52.08", "52.14", "45.06"], [], True, None),
    ("education", "Education", r"educat|teach", ["13.12", "13.13", "13.10", "13.01"], [], [], False, None),
    ("graphic_design", "Design", r"design", ["50.04"], ["50.07"], [], False, None),
    ("art", "Studio art", r"studio art|fine art|\bart\b|\barts\b|painting|drawing|sculpt", ["50.07"], ["50.04"], [],
     False, None),
    ("music", "Music", r"music", ["50.09"], [], [], False, None),
    ("theatre", "Theatre", r"theat|drama|acting", ["50.05"], [], [], False, None),
    ("film", "Film", r"\bfilm|cinema", ["50.06"], ["09.07"], [], False, None),
    ("psychology", "Psychology", r"psych", ["42.01"], ["42.27"], [], False, None),
    ("biology", "Biology", r"biolog|life sci", ["26.01", "26.02"], ["26.15", "26.13"], [], False, None),
    ("environmental", "Environmental science", r"environment|sustainab|ecolog|conservation", ["03.01", "26.13"],
     ["03.02", "40.06"], [], False, None),
    ("chemistry", "Chemistry", r"chemist", ["40.05"], [], [], False, None),
    ("physics", "Physics", r"physics", ["40.08"], [], [], False, None),
    ("math", "Mathematics", r"\bmath", ["27.01"], ["27.05"], [], False, None),
    ("statistics", "Statistics", r"statistic", ["27.05"], ["27.01"], [], False, None),
    ("political_science", "Political science", r"politic|government|pre-?law", ["45.10"], ["45.09"], [], False,
     None),
    ("international_relations", "International relations", r"international", ["45.09"], ["45.10"], [], False, None),
    ("history", "History", r"histor", ["54.01"], [], [], False, None),
    ("english", "English", r"english|literature|creative writing|writing", ["23.01", "23.13"], [], [], False, None),
    ("communications", "Communication", r"communicat|media|journalis|public relations", ["09.01", "09.04", "09.09"],
     [], [], False, None),
    ("sociology", "Sociology", r"sociolog", ["45.11"], [], [], False, None),
    ("anthropology", "Anthropology", r"anthropolog", ["45.02"], [], [], False, None),
    ("philosophy", "Philosophy", r"philosoph", ["38.01"], [], [], False, None),
    ("criminal_justice", "Criminal justice", r"criminal|criminolog|forensic|law enforcement", ["43.01"], ["45.04"],
     [], False, None),
    ("kinesiology", "Kinesiology", r"kinesiolog|exercise|sports? sci", ["31.05"], [], [], False, None),
    ("public_health", "Public health", r"public health", ["51.22"], [], [], False, None),
    ("social_work", "Social work", r"social work", ["44.07"], [], [], False, None),
    ("architecture", "Architecture", r"architect", ["04.02"], ["04.09"], [], False, None),
    ("pharmacy", "Pharmacy", r"pharma", ["51.20"], [], [], True, None),
]
UNDECIDED = r"undecided|undeclared|exploring|not sure|unsure|don.?t know|no idea|open|general studies|any"
STOP_WORDS = {"and", "the", "studies", "general", "major", "degree", "bachelor", "bachelors", "science", "sciences",
              "in", "of"}

_AS_MAJOR = r"(?:majors?|degrees?|programs?|departments?|students|graduates|grads)"
# Strict patterns for questions (a whole sentence, not a form field). Keys without one are matched only in forms.
QUESTION_PATTERNS = {
    "neuroscience": r"\bneuro(?:science|biology|logy)?s?\b",
    "nursing": r"\bnursing\b|\bbsn\b|\bregistered nurs",
    "premed": r"\bpre-?med\b|\bpre-?health\b",
    "biomedical_engineering": r"\bbiomedical engineering\b|\bbioengineering\b|\bbme\b",
    "computer_engineering": r"\bcomputer engineering\b",
    "mechanical_engineering": r"\bmechanical engineering\b",
    "electrical_engineering": r"\belectrical (?:and computer )?engineering\b|\bece\b",
    "civil_engineering": r"\bcivil engineering\b",
    "chemical_engineering": r"\bchemical engineering\b",
    "aerospace_engineering": r"\baerospace\b|\baeronautic|\bastronautic",
    "industrial_engineering": r"\bindustrial engineering\b",
    "engineering": r"\bengineering\b|\bengineers?\b",
    "data_science": r"\bdata science\b|\bdata analytics\b",
    "computer_science": r"\bcomputer science\b|\bcs\b|\bcomp ?sci\b|\bsoftware engineering\b|\bcomputing\b",
    "information_technology": r"\binformation technology\b|\bcyber ?security\b|\binformation systems\b",
    "finance": r"\bfinance\b(?!\s+(?:my|our|college|school|it|a|the|your)\b)",
    "accounting": r"\baccounting\b",
    "marketing": r"\bmarketing\b",
    "economics": r"\beconomics\b",
    "business": r"\bbusiness\b(?!\s+office)",
    "education": rf"\b(?:elementary|secondary|early childhood|special) education\b|\beducation {_AS_MAJOR}"
                 r"|\bbecome a teacher\b|\bteaching (?:majors?|degrees?|programs?)\b",
    "graphic_design": rf"\bgraphic design\b|\bdesign {_AS_MAJOR}",
    "art": rf"\bstudio arts?\b|\bfine arts?\b|\bart {_AS_MAJOR}",
    "music": r"\bmusic\b",
    "theatre": r"\btheat(?:er|re)\b|\bdrama\b",
    "film": r"\bfilm\b|\bcinema\b",
    "psychology": r"\bpsycholog",
    "biology": r"\bbiology\b|\blife sciences?\b",
    "environmental": r"\benvironmental (?:science|studies)\b|\bsustainability\b|\becology\b",
    "chemistry": r"\bchemistry\b",
    "physics": r"\bphysics\b",
    "math": r"\bmath(?:ematics)?\b",
    "statistics": rf"\bstatistics {_AS_MAJOR}|\b(?:major|degree) in statistics\b",
    "political_science": r"\bpolitical science\b|\bpoli ?sci\b|\bpre-?law\b",
    "international_relations": r"\binternational (?:relations|affairs|studies)\b",
    "history": rf"\bhistory {_AS_MAJOR}|\b(?:major|degree) in history\b",
    "english": rf"\benglish {_AS_MAJOR}|\benglish literature\b|\bcreative writing\b",
    "communications": rf"\bcommunications? {_AS_MAJOR}|\bcommunication studies\b|\bjournalism\b"
                      r"|\bpublic relations\b",
    "sociology": r"\bsociology\b",
    "anthropology": r"\banthropology\b",
    "philosophy": r"\bphilosophy\b",
    "criminal_justice": r"\bcriminal justice\b|\bcriminology\b|\bforensic science\b",
    "kinesiology": r"\bkinesiology\b|\bexercise science\b|\bsports? science\b",
    "public_health": r"\bpublic health\b",
    "social_work": r"\bsocial work\b",
    "architecture": r"\barchitecture\b",
    "pharmacy": r"\bpharmacy (?:majors?|degrees?|programs?|students)\b|\bpharmd\b|\bpharmaceutical sciences?\b",
}


def _entry(row: tuple, text: str) -> dict:
    key, label, _pattern, primary, related, last, competitive, note = row
    return {"key": key, "label": label, "text": text, "primary": primary, "related": related, "last": last,
            "competitive": competitive, "note": note, "undecided": False}


def resolve_major(text: str | None) -> dict | None:
    """The CIP groups for a major text typed in a form, or None when no major was given. See MAJOR_CIPS."""
    text = (text or "").strip()
    if not text:
        return None
    low = text.lower()
    if re.fullmatch(rf"\s*({UNDECIDED})\s*", low):
        return {"key": "undecided", "label": "Undecided", "text": text, "primary": [], "related": [], "last": [],
                "competitive": False, "note": None, "undecided": True}
    for row in MAJOR_CIPS:
        if re.search(row[2], low):
            return _entry(row, text)
    words = [w for w in re.findall(r"[a-z]{3,}", low) if w not in STOP_WORDS][:4]
    return {"key": "search", "label": text, "text": text, "primary": [], "related": [], "last": [],
            "competitive": False, "note": None, "undecided": False, "words": words}


def majors_in_question(question: str) -> list[dict]:
    """Majors named in a free-text question, most specific first (at most 2), e.g. "neuroscience under 30k"."""
    found, spans = [], []
    for row in MAJOR_CIPS:
        pattern = QUESTION_PATTERNS.get(row[0])
        match = pattern and re.search(pattern, question, re.IGNORECASE)
        if not match or any(s <= match.start() < e or match.start() <= s < match.end() for s, e in spans):
            continue  # a more specific major already covers these words ("computer engineering" vs "engineering")
        spans.append(match.span())
        found.append(_entry(row, match.group(0)))
        if len(found) == 2:
            break
    return found


def all_cips(major: dict) -> list[str]:
    """Primary, then related, then last-resort CIP families (each once)."""
    return list(dict.fromkeys(major["primary"] + major["related"] + major["last"]))


def cip_sql(cips: list[str], column: str = "cip_code") -> str:
    """An SQL condition on a CIP column with the codes written out (they come from MAJOR_CIPS, never user text)."""
    exact = [c for c in cips if not c.endswith(".*")]
    parts = [f"{column} IN ({', '.join(repr(c) for c in exact)})"] if exact else []
    parts += [f"{column} LIKE '{c[:-1]}%'" for c in cips if c.endswith(".*")]
    return parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"


def prompt_table() -> str:
    """The map in a compact form for the planner's system prompt (cached with the rest of it)."""
    lines = []
    for key, label, _p, primary, related, _last, _c, _n in MAJOR_CIPS:
        if key == "premed":
            continue
        rel = f"; related {', '.join(related)}" if related else ""
        lines.append(f"{label.lower()} {', '.join(primary)}{rel}")
    return "; ".join(lines).replace("14.*", "14.xx (all engineering)")
