"""
Server-rendered school pages for search engines and fast first paint (docs/launch/SEO.md, changes 4-5).

/school/{id}/{slug} carries the key facts (location, cost, net price by income, admissions, graduation, earnings,
deadlines, sources and data years, "Not reported" where missing) in the HTML itself, so every crawler and AI
search engine can read the page without running JavaScript. frontend/static/pages/school.js then draws the full
interactive profile over it from /api/school/{id}, with the same markup and design tokens.

Every value is HTML-escaped (JSON-LD has <, > and & written as JSON unicode escapes). The page holds no personal
data: no reviews, no account state, nothing from the visitor. One profile build per school per cache period
(SCHOOL_PAGE_CACHE_SECONDS, default one hour) in a small in-process LRU cache.
"""

import html
import json
import logging
import math
import os
import re
import threading
import time
from collections import OrderedDict

import federal_oversight
from database import execute_sql, get_latest_year, table_exists
from presentation import mark_deadlines
from school_profile import (  # noqa: F401 (slugify and school_path re-exported for main and tests)
    cds_details,
    data_years,
    profile_data_years,
    profile_details,
    school_basics,
    school_path,
    slugify,
)

logger = logging.getLogger(__name__)

NR = "Not reported"
SITE_NAME = "CollegeCopilot"
DEADLINE_LABELS = {
    "early_decision": "Early Decision", "early_decision_2": "Early Decision II", "early_action": "Early Action",
    "restrictive_early_action": "Restrictive Early Action", "regular": "Regular Decision",
    "rolling": "Rolling admission", "priority": "Priority deadline",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
BACKSLASH = chr(92)
e = html.escape


# ---------- Small in-process cache ----------

class TTLCache:
    """At most max_items values, each kept for ttl seconds; least recently used dropped first. Thread-safe."""

    def __init__(self, max_items: int = 2048, ttl: float = 3600.0):
        self.max_items, self.ttl = max_items, ttl
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key, default=None):
        with self._lock:
            found = self._items.get(key)
            if not found or found[0] < time.monotonic():
                self._items.pop(key, None)
                return default
            self._items.move_to_end(key)
            return found[1]

    def set(self, key, value, ttl: float | None = None) -> None:
        with self._lock:
            self._items[key] = (time.monotonic() + (self.ttl if ttl is None else ttl), value)
            self._items.move_to_end(key)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


CACHE_SECONDS = int(os.getenv("SCHOOL_PAGE_CACHE_SECONDS", "3600"))
MISSING = object()
facts_cache = TTLCache(max_items=int(os.getenv("SCHOOL_PAGE_CACHE_SIZE", "2048")), ttl=CACHE_SECONDS)


# ---------- Data ----------

def _optional(label: str, fn, default):
    """A section that can't be read (older or demo database) is left out, never a broken page."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        logger.warning("School page section %s unavailable: %s", label, type(exc).__name__)
        return default


def _cached_photo(unitid: int) -> dict | None:
    """The campus photo only when it is already stored (no network fetch while serving a page)."""
    if not table_exists("school_photos"):
        return None
    rows = execute_sql("SELECT image_url, file_page_url, artist, license FROM school_photos WHERE school_id = %s",
                       (unitid,))
    return rows[0] if rows and rows[0]["image_url"] else None


def _deadlines(unitid: int) -> list[dict]:
    if not table_exists("school_deadlines"):
        return []
    return mark_deadlines(execute_sql(
        "SELECT deadline_type, deadline_date, notes, source_url, cycle FROM school_deadlines "
        "WHERE unitid = %s ORDER BY deadline_date NULLS LAST", (unitid,)))


def build_facts(unitid: int) -> dict | None:
    """The public facts a school page shows before JavaScript runs: same data as /api/school, minus reviews."""
    found = school_basics([unitid])
    if not found:
        return None
    p = found[0]
    p.update(_optional("details", lambda: profile_details(unitid), {}))
    p["deadlines"] = _optional("deadlines", lambda: _deadlines(unitid), [])
    p["data_years"] = _optional("years", lambda: data_years(deadlines=bool(p["deadlines"])) + profile_data_years(), [])
    p["scorecard_year"] = _optional("latest year", get_latest_year, None)
    p["photo"] = _optional("photo", lambda: _cached_photo(unitid), None)
    p["oversight"] = _optional("oversight", lambda: federal_oversight.oversight([unitid]).get(unitid, []), [])
    closed = _optional("closed", lambda: federal_oversight.closed_schools([unitid]).get(unitid), None)
    p["closed"] = federal_oversight.closed_banner(closed, p["name"]) if closed else None
    cds = _optional("cds", lambda: cds_details(unitid), None)
    p["cds"] = {k: cds.get(k) for k in ("year", "source_url")} if cds else None
    p["summary"] = summary(p)
    return p


def public_facts(unitid: int) -> dict | None:
    """build_facts through the cache (a missing school is remembered for 10 minutes)."""
    hit = facts_cache.get(unitid, MISSING)
    if hit is not MISSING:
        return hit
    facts = build_facts(unitid)
    facts_cache.set(unitid, facts, ttl=None if facts else min(600, CACHE_SECONDS))
    return facts


# ---------- Formatting (same output as school.js) ----------

def _has(v) -> bool:
    return v is not None and v != ""


def _round(v) -> int:
    return int(math.floor(float(v) + 0.5))


def pct(v) -> str:
    return f"{float(v) * 100:.1f}%" if _has(v) else NR


def money(v) -> str:
    return "$" + format(_round(v), ",") if _has(v) else NR


def net_price(v) -> str:
    return "$0" if _has(v) and float(v) < 0 else money(v)


def integer(v) -> str:
    return format(_round(v), ",") if _has(v) else NR


def ratio(v) -> str:
    return f"{float(v):g}:1" if _has(v) else NR


def day(v) -> str:
    return f"{MONTHS[v.month - 1]} {v.day}, {v.year}" if hasattr(v, "month") else str(v)


def summary(p: dict) -> str:
    """One to three plain sentences written by code from the data (never by AI), for the top of the page."""
    s = p.get("stats") or {}
    place = ", ".join(x for x in (p.get("city"), p.get("state")) if x)
    kind = (p.get("type") or "").lower()
    first = f"{p['name']} is a {kind} college" if kind else f"{p['name']} is a college"
    parts = [first + (f" in {place}." if place else ".")]
    middle = next((r for r in (p.get("net_price_by_income") or []) if r.get("label") == "$48k–75k"), None)
    year = p.get("scorecard_year")
    if middle and _has(middle.get("value")):
        lead = f"In {year} data, families" if year else "Families"
        parts.append(f"{lead} earning $48,000 to $75,000 paid an average of {net_price(middle['value'])} a year "
                     "after grants.")
    elif _has(s.get("net_price")):
        parts.append(f"The average net price after grants is {net_price(s['net_price'])} a year.")
    facts = []
    if _has(s.get("acceptance_rate")):
        facts.append(f"admits {pct(s['acceptance_rate'])} of applicants")
    if _has(s.get("graduation_rate")):
        window = s.get("graduation_window") or "within 150% of normal time"
        facts.append(f"graduates {pct(s['graduation_rate'])} of first-time, full-time students {window}")
    if facts:
        parts.append("It " + " and ".join(facts) + ".")
    return " ".join(parts)


# ---------- HTML (markup and classes match school.js) ----------

def _svg(d: str) -> str:
    return f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">{d}</svg>'


ICON_DB = _svg('<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 '
               '3 7 3s7-1.3 7-3"/>')
ICON_INFO = _svg('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>')
ICON_EXTERNAL = _svg('<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>')
ICON_COMPARE = _svg('<path d="M12 4v16M6 8l-3 6a3 3 0 0 0 6 0zM18 8l-3 6a3 3 0 0 0 6 0zM6 8h12"/>')
ICON_CHAT = _svg('<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 19.5l1.4-4.6A7.5 7.5 0 1 1 20 11.5z"/>')


def _year_of(p: dict, name: str) -> str:
    found = next((d for d in p.get("data_years") or [] if d.get("source") == name), None)
    return f"{name} {found['year']}" if found else name


def _source(text: str) -> str:
    return f'<p class="source-note">{ICON_DB}<span>Source: {e(text)}</span></p>'


def _tile(label: str, value: str, context: str = "") -> str:
    missing = " missing" if value == NR else ""
    ctx = f'<span class="stat-context">{e(context)}</span>' if context else ""
    return (f'<div class="stat-tile"><span class="stat-label">{e(label)}</span>'
            f'<span class="stat-value{missing}">{e(value)}</span>{ctx}</div>')


def _section(sid: str, title: str, sub: str, body: str) -> str:
    sub_html = f'<p class="sec-sub">{e(sub)}</p>' if sub else ""
    return (f'<section class="surface-card profile-sec" id="{sid}" aria-labelledby="{sid}-title">'
            f'<div class="sec-head"><div><h2 class="title-2" id="{sid}-title">{e(title)}</h2>{sub_html}</div></div>'
            f"{body}</section>")


def _bars(rows: list[tuple[str, object]], label: str, fmt, extra_class: str = "") -> str:
    values = [max(0.0, float(v)) if _has(v) else None for _, v in rows]
    top = max([1.0] + [v for v in values if v is not None])
    out = [f'<div class="rank-bars{extra_class}" role="group" aria-label="{e(label)}">']
    for (name, raw), v in zip(rows, values):
        out.append(f'<div class="rank-row"><span class="rank-name">{e(name)}</span>')
        if v is None:
            out.append(f'<span class="rank-track"></span><span class="rank-value missing">{NR}</span>')
        else:
            out.append(f'<span class="rank-track"><span class="rank-fill" style="width:{v / top * 100:.1f}%">'
                       f'</span></span><span class="rank-value">{e(fmt(raw))}</span>')
        out.append("</div>")
    return "".join(out) + "</div>"


def _closed(p: dict) -> str:
    c = p.get("closed")
    if not c:
        return ""
    when = f", closed {e(c['date_text'])}" if c.get("date_text") else ""
    return ('<div class="container"><div class="closed-banner" role="alert"><div>'
            '<p class="closed-title"><b>This school is closed.</b></p>'
            f"<p>{e(c['text'])}</p>"
            f'<p class="source-note">{ICON_DB}<span>Source: {e(c.get("source") or "")}{when} · '
            f'<a href="{e(c.get("url") or "")}" target="_blank" rel="noopener">Official list</a></span></p>'
            "</div></div></div>")


def _hero(p: dict) -> str:
    s, photo = p["stats"], p.get("photo")
    place = ", ".join(x for x in (p.get("city"), p.get("state")) if x)
    meta_bits = (place, p.get("type"), (p.get("locale") or "").replace(":", " ·") or None)
    meta_html = '<span aria-hidden="true"> · </span>'.join(e(x) for x in meta_bits if x)
    if s.get("undergraduates"):
        meta_html += f'<span aria-hidden="true"> · </span>{integer(s["undergraduates"])} undergraduates'
    if photo:
        media = (f'<img src="{e(photo["image_url"])}" alt="Campus of {e(p["name"])}" fetchpriority="high" '
                 'decoding="async">')
        who = ", ".join(x for x in (photo.get("artist"), photo.get("license")) if x)
        credit = (f'<p class="credit">Photo: {e(who)} · <a href="'
                  f'{e(photo.get("file_page_url") or "https://commons.wikimedia.org")}" target="_blank" '
                  'rel="noopener">Wikimedia Commons</a></p>')
    else:
        media = ('<svg class="hero-pattern" viewBox="0 0 400 200" preserveAspectRatio="xMidYMid slice" '
                 'aria-hidden="true"><path d="M60 200v-50M120 200v-90M180 200v-130M240 200v-70M300 200v-110M360 '
                 '200v-40" stroke-width="22" stroke-linecap="round" fill="none"/></svg>')
        credit = ""
    score = p.get("score")
    score_html = (f'<span class="hero-score"><b>{float(score["score"]):.1f}</b> CollegeCopilot Score · '
                  f'#{int(score["rank"]):,} of {int(score["out_of"]):,}</span>') if score else ""
    website = (f'<a class="btn btn-secondary btn-sm" href="{e(p["website"])}" target="_blank" rel="noopener">'
               f"{ICON_EXTERNAL}Official website<span class='sr-only'> (opens in a new tab)</span></a>"
               if p.get("website") else "")
    tags = "".join(f'<span class="badge primary">{e(t)}</span>'
                   for t in ("HBCU" if p.get("hbcu") else None, p.get("religious_affiliation")) if t)
    tags += "".join(f'<span class="badge oversight-badge">{e(b["label"])}</span>' for b in p.get("oversight") or [])
    return (f'<section class="hero-wrap container" aria-labelledby="school-name">'
            f'<div class="hero{" has-photo" if photo else ""}">{media}'
            f'<div class="hero-text"><p class="hero-eyebrow">{e(p.get("carnegie") or "College profile")}</p>'
            f'<h1 id="school-name">{e(p["name"])}</h1><p class="hero-meta">{meta_html}</p>{score_html}</div></div>'
            f"{credit}"
            f'<div class="hero-actions">{website}'
            f'<a class="btn btn-secondary btn-sm" href="/compare?ids={int(p["id"])}">{ICON_COMPARE}Compare</a>'
            f'<a class="btn btn-ghost btn-sm" href="/chat">{ICON_CHAT}Ask about it</a></div>'
            + (f'<div class="hero-tags">{tags}</div>' if tags else "") + "</section>")


def _glance(p: dict) -> str:
    s, adm = p["stats"], p.get("admissions") or {}

    def item(label, value, context=""):
        ctx = f'<dd class="glance-context">{e(context)}</dd>' if context else ""
        return (f'<div class="glance-item"><dt>{e(label)}</dt><dd class="{"missing" if value == NR else ""}">'
                f"{e(value)}</dd>{ctx}</div>")

    applied = f"{integer(adm['applicants_total'])} applied" if adm.get("applicants_total") else ""
    ratio_ctx = f"{ratio(s['student_faculty_ratio'])} students per faculty" if s.get("student_faculty_ratio") else ""
    return ('<div class="container"><dl class="glance" aria-label="At a glance">'
            + item("Acceptance rate", pct(s.get("acceptance_rate")), applied)
            + item("Graduation rate", pct(s.get("graduation_rate")),
                   s.get("graduation_window") or "within 150% of normal time")
            + item("Average net price", net_price(s.get("net_price")), "per year, after grants")
            + item("Median earnings", money(s.get("median_earnings")), "10 years after starting")
            + item("Students", integer(s.get("students")), ratio_ctx)
            + "</dl></div>")


NAV = [("sec-overview", "Overview"), ("sec-cost", "Cost"), ("sec-admissions", "Admissions"),
       ("sec-outcomes", "Outcomes"), ("sec-deadlines", "Deadlines"), ("sec-sources", "Sources")]


def _nav() -> str:
    return ('<nav class="sec-nav" aria-label="On this page"><div class="container"><ul>'
            + "".join(f'<li><a class="chip" href="#{i}">{label}</a></li>' for i, label in NAV)
            + "</ul></div></nav>")


def _overview(p: dict) -> str:
    s, st = p["stats"], p.get("students") or {}
    facts = [(k, v) for k, v in (("Setting", p.get("locale")), ("Kind of school", p.get("carnegie")),
                                 ("Religious affiliation", p.get("religious_affiliation"))) if v]
    facts_html = ('<dl class="facts-list">' + "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in facts)
                  + "</dl>") if facts else ""
    body = (f'<p class="profile-summary">{e(p.get("summary") or summary(p))}</p><div class="stat-grid">'
            + _tile("Students", integer(s.get("students")), "all levels")
            + _tile("Undergraduates", integer(s.get("undergraduates")))
            + _tile("Student-faculty ratio", ratio(s.get("student_faculty_ratio")))
            + _tile("First-year retention", pct(s.get("retention_rate")), "return for year two")
            + _tile("First-generation", pct(st.get("first_gen_rate")), "of federal aid applicants, 2015-17")
            + _tile("Part-time", pct(st.get("part_time_rate")), "of undergraduates")
            + "</div>" + facts_html
            + _source(_year_of(p, "College Scorecard") + "; " + _year_of(p, "IPEDS")))
    return _section("sec-overview", "Overview", "Who studies here and how big it is.", body)


def _cost(p: dict) -> str:
    s, aid = p["stats"], p.get("aid") or {}
    rows = [(r["label"], r.get("value")) for r in p.get("net_price_by_income") or []]
    bars = (_bars(rows, "Net price by family income chart", net_price, " income-bars")
            if any(_has(v) for _, v in rows) else f'<p class="not-reported">Net price by family income: {NR}.</p>')
    big = net_price(s.get("net_price"))
    body = ('<div class="cost-hero"><div><span class="big-label">Average net price</span>'
            f'<span class="big-num{" missing" if big == NR else ""}">{e(big)}</span>'
            '<span class="big-context">per year, after grants and scholarships</span></div>'
            f'<div class="cost-bars"><h3 class="block-title">Net price by family income</h3>{bars}</div></div>'
            f'<p class="callout note">{ICON_INFO}<span>Net price is the cost after grants for students who get federal '
            "aid. At public schools it is for in-state students.</span></p>"
            '<h3 class="block-title">Sticker price and aid</h3><div class="stat-grid">'
            + _tile("In-state tuition and fees", money(s.get("tuition_in_state")), "per year")
            + _tile("Out-of-state tuition and fees", money(s.get("tuition_out_of_state")), "per year")
            + _tile("Room and board", money(s.get("room_board")), "on campus, per year")
            + _tile("Get Pell grants", pct(aid.get("pell_grant_rate")), "of undergraduates")
            + _tile("Take federal loans", pct(aid.get("federal_loan_rate")), "of undergraduates")
            + _tile("Median debt", money(aid.get("median_debt")), "for graduates")
            + "</div>"
            + _source(_year_of(p, "College Scorecard") + " (net price, aid, debt); " + _year_of(p, "IPEDS")
                      + " (tuition, room and board)"))
    return _section("sec-cost", "Cost and aid", "What families actually pay per year after grants, by income.", body)


def _range(label: str, rng) -> str:
    if not isinstance(rng, list | tuple) or len(rng) != 2:
        return (f'<div class="range-row"><span class="range-label">{e(label)}</span>'
                f'<span class="not-reported">{NR}</span></div>')
    return (f'<div class="range-row"><span class="range-label">{e(label)}</span>'
            f'<span class="range-val num">{int(rng[0])}–{int(rng[1])}</span></div>')


def _admissions(p: dict) -> str:
    a, s = p.get("admissions"), p["stats"]
    src = _source(_year_of(p, "College Scorecard") + " (acceptance rate); " + _year_of(p, "IPEDS admissions"))
    if not a and s.get("acceptance_rate") is None:
        return _section("sec-admissions", "Admissions", "",
                        f'<p class="not-reported">Admissions data: {NR}. Many schools that admit everyone don\'t '
                        f"report it.</p>{src}")
    a = a or {}
    scores = ('<div class="ranges"><h3 class="block-title">Middle 50% of admitted students</h3>'
              + _range("SAT total", a.get("sat_range")) + _range("SAT reading", a.get("sat_reading_range"))
              + _range("SAT math", a.get("sat_math_range")) + _range("ACT composite", a.get("act_range")) + "</div>"
              if a.get("sat_range") or a.get("act_range") else f'<p class="not-reported">SAT and ACT ranges: {NR}.</p>')
    policies = [("SAT/ACT scores", a.get("test_score_policy")), ("High school GPA", a.get("hs_gpa_policy")),
                ("Essay", a.get("essay_policy")), ("Recommendations", a.get("recommendations_policy"))]
    policy_html = ('<dl class="policy-list">' + "".join(
        f"<div><dt>{e(k)}</dt><dd>" + (f'<span class="badge primary">{e(v)}</span>' if v
                                      else f'<span class="not-reported">{NR}</span>') + "</dd></div>"
        for k, v in policies) + "</dl>") if p.get("admissions") else ""
    cds = p.get("cds")
    cds_link = (f' · <a href="{e(cds["source_url"])}" target="_blank" rel="noopener">College\'s own file</a>'
                if cds and str(cds.get("source_url") or "").startswith("https://") else "")
    cds_note = (f'<p class="source-note">{ICON_DB}<span>More detail (GPA, early rounds) from the college\'s own '
                f'Common Data Set {e(str(cds.get("year") or ""))}{cds_link}</span></p>') if cds else ""
    body = ('<div class="stat-grid cols-4">'
            + _tile("Acceptance rate", pct(s.get("acceptance_rate")))
            + _tile("Applicants", integer(a.get("applicants_total")))
            + _tile("Admitted", integer(a.get("admitted_total")))
            + _tile("Yield", pct(a.get("yield_rate")), "admitted who enrolled")
            + "</div>" + scores + policy_html + cds_note + src)
    return _section("sec-admissions", "Admissions and test scores", "How selective it is and what applicants send.",
                    body)


def _outcomes(p: dict) -> str:
    s, o = p["stats"], p.get("outcomes") or {}
    points = [("6 years", o.get("earnings_6yr")), ("8 years", o.get("earnings_8yr")),
              ("10 years", s.get("median_earnings"))]
    bars = (_bars(points, "Median earnings by years after starting college chart", money)
            if any(_has(v) for _, v in points) else f'<p class="not-reported">Earnings: {NR}.</p>')
    body = ('<div class="stat-grid">'
            + _tile("Graduation rate", pct(s.get("graduation_rate")),
                    s.get("graduation_window") or "within 150% of normal time")
            + _tile("First-year retention", pct(s.get("retention_rate")))
            + _tile("Transfer out", pct(o.get("transfer_rate")), "first-time, full-time students")
            + "</div>"
            + f'<h3 class="block-title">Median earnings by years after starting college</h3>{bars}'
            + f'<p class="callout note">{ICON_INFO}<span>Earnings are for former students who got federal aid, '
              "measured after they started college. They are not current salaries.</span></p>"
            + _source(_year_of(p, "College Scorecard")))
    return _section("sec-outcomes", "Outcomes and earnings", "Do students finish, and what do they earn later?", body)


def _deadlines_html(p: dict) -> str:
    rows = p.get("deadlines") or []
    if not rows:
        site = (f' Check the <a href="{e(p["website"])}" target="_blank" rel="noopener">school\'s website</a>.'
                if p.get("website") else "")
        return _section("sec-deadlines", "Application deadlines", "",
                        f'<p class="not-reported">Deadlines: {NR} in our data yet.{site}</p>')
    items = []
    for d in rows:
        label = DEADLINE_LABELS.get(d.get("deadline_type"), d.get("deadline_type") or "")
        when = day(d["deadline_date"]) if d.get("deadline_date") else "Rolling"
        passed = ' <span class="badge">Passed</span>' if d.get("passed") else ""
        notes = f'<span class="dl-notes">{e(d["notes"])}</span>' if d.get("notes") else ""
        link = (f'<a class="dl-source" href="{e(d["source_url"])}" target="_blank" rel="noopener">Source'
                f'<span class="sr-only"> for {e(label)} (opens in a new tab)</span></a>'
                if re.match(r"^https?://", d.get("source_url") or "", re.I) else "")
        items.append(f'<li class="{"passed" if d.get("passed") else ""}"><span class="dl-type">{e(label)}</span>'
                     f'{notes}<span class="dl-when num">{e(when)}{passed}</span>{link}</li>')
    body = (f'<ul class="deadline-list">{"".join(items)}</ul>'
            f'<p class="source-note">{ICON_INFO}<span>Always confirm on the school\'s admissions site before applying.'
            "</span></p>" + _source(_year_of(p, "Application deadlines")))
    return _section("sec-deadlines", "Application deadlines", rows[0].get("cycle") or "", body)


def _sources(p: dict) -> str:
    years = p.get("data_years") or [{"source": "College Scorecard", "year": "", "covers": ""}]
    items = "".join(f'<li>{ICON_DB}<div><b>{e(d["source"])} {e(str(d.get("year") or ""))}</b>'
                    + (f'<span>{e(d["covers"])}</span>' if d.get("covers") else "") + "</div></li>" for d in years)
    return _section("sec-sources", "Sources", "Every number on this page comes from public data.",
                    f'<ul class="sources-list">{items}</ul>')


def _score(p: dict) -> str:
    s = p.get("score")
    head = ('<section class="surface-card side-card score-card" aria-labelledby="score-title">'
            '<h2 class="title-3" id="score-title">CollegeCopilot Score</h2>')
    if not s:
        return head + '<p class="not-reported">Not scored.</p></section>'
    value = float(s["score"])
    return (head + f'<div class="score-top"><div class="score-ring" style="--pct:{value:g}" role="img" '
            f'aria-label="Score {value:.1f} out of 100"><div><b>{value:.1f}</b><span>of 100</span></div></div>'
            f'<p class="score-rank"><b class="num">#{int(s["rank"]):,}</b> of {int(s["out_of"]):,} colleges</p></div>'
            f'<p class="source-note">{ICON_INFO}<span>Our own formula from graduation rate, earnings, selectivity and '
            "student-faculty ratio, not an official ranking.</span></p></section>")


def render_profile(p: dict) -> str:
    """The <main> content: hero, at a glance, the key sections and the score, ready before any script runs."""
    return (_closed(p) + _hero(p) + _glance(p) + _nav()
            + '<div class="container profile-layout"><div class="profile-main">'
            + _overview(p) + _cost(p) + _admissions(p) + _outcomes(p) + _deadlines_html(p) + _sources(p)
            + '</div><aside class="profile-side" aria-label="Score">' + _score(p) + "</aside></div>")


# ---------- Head: title, description, canonical, Open Graph, JSON-LD ----------

def meta(p: dict) -> tuple[str, str]:
    """Title (about 65 characters at most when the name allows) and description for search results."""
    name = p["name"]
    title = f"{name}: cost, net price by income, admissions · {SITE_NAME}"
    if len(title) > 70:
        title = name + (f" ({p['state']})" if p.get("state") else "") + f" · {SITE_NAME}"
    s = p.get("stats") or {}
    place = ", ".join(x for x in (p.get("city"), p.get("state")) if x)
    facts = [f for f in (
        f"graduation rate {pct(s['graduation_rate'])}" if _has(s.get("graduation_rate")) else None,
        f"acceptance rate {pct(s['acceptance_rate'])}" if _has(s.get("acceptance_rate")) else None,
        f"average net price {net_price(s['net_price'])}" if _has(s.get("net_price")) else None,
    ) if f]
    year = p.get("scorecard_year")
    description = (name + (f" in {place}" if place else "") + ": " + (", ".join(facts) + ". " if facts else "")
                   + "Cost by family income, admissions and outcomes from official data"
                   + (f" (U.S. Dept. of Education, {year})." if year else "."))
    return title, description


def json_ld(data: dict) -> str:
    """A JSON-LD block that can't end the <script> early or break out of it."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for char, code in (("<", "u003c"), (">", "u003e"), ("&", "u0026")):
        text = text.replace(char, BACKSLASH + code)
    return f'<script type="application/ld+json">{text}</script>'


def school_json_ld(p: dict, url: str, base: str, title: str, description: str) -> str:
    """CollegeOrUniversity (the college itself, its own website as url) described by our WebPage, plus a breadcrumb.
    No review or rating markup."""
    college = {"@type": "CollegeOrUniversity", "@id": url + "#college", "name": p["name"]}
    if p.get("website"):
        college["url"] = p["website"]
    college["address"] = {k: v for k, v in (("@type", "PostalAddress"), ("addressLocality", p.get("city")),
                                            ("addressRegion", p.get("state")), ("addressCountry", "US")) if v}
    page = {"@type": "WebPage", "@id": url, "url": url, "name": title, "description": description,
            "about": {"@id": url + "#college"}, "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": base + "/"}}
    crumbs = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": SITE_NAME, "item": base + "/"},
        {"@type": "ListItem", "position": 2, "name": p["name"], "item": url}]}
    return json_ld({"@context": "https://schema.org", "@graph": [college, page, crumbs]})


def site_json_ld(base: str, support_email: str | None = None) -> str:
    """Organization and WebSite for the landing page."""
    org = {"@type": "Organization", "@id": base + "/#organization", "name": SITE_NAME, "url": base + "/",
           "logo": base + "/static/og-image.png",
           "description": "College answers you can check: official U.S. college data with the source and year on "
                          "every number."}
    if support_email:
        org["email"] = support_email
    site = {"@type": "WebSite", "@id": base + "/#website", "name": SITE_NAME, "url": base + "/",
            "publisher": {"@id": base + "/#organization"}}
    return json_ld({"@context": "https://schema.org", "@graph": [org, site]})


def head_tags(url: str, title: str, description: str | None) -> str:
    """Canonical, Open Graph and Twitter tags for an indexable page (values escaped)."""
    tags = (f'<link rel="canonical" href="{e(url)}">\n'
            f'  <meta property="og:url" content="{e(url)}">\n'
            f'  <meta property="og:site_name" content="{SITE_NAME}">\n'
            f'  <meta property="og:title" content="{e(title)}">\n'
            f'  <meta name="twitter:title" content="{e(title)}">\n')
    if description:
        tags += (f'  <meta property="og:description" content="{e(description)}">\n'
                 f'  <meta name="twitter:description" content="{e(description)}">\n')
    return tags
