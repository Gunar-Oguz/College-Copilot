"""
Find Fall 2027 first-year application deadlines in a college's own admissions web page.

This is the first of two independent extraction passes used by scripts/collect_deadlines.py (the
second is the Claude API reading the same text). Only (deadline type, date) pairs that both passes
agree on are kept. Everything here is plain parsing of downloaded HTML as data: nothing in a page
is ever executed.

    blocks = html_to_blocks(html)          # text lines, table rows keep their cells and header
    found = parse_deadlines(blocks)        # [Found(type, date, year_stated, text)]
    fee = find_fee(blocks)                 # application fee in dollars, or None
"""

import re
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser

CYCLE = "Fall 2027"
FIRST_DAY, LAST_DAY = date(2026, 8, 1), date(2027, 7, 31)
TYPES = ("early_decision", "early_decision_2", "early_action", "restrictive_early_action", "regular",
         "rolling", "priority")

SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head", "iframe", "object", "select", "button"}
BLOCK_TAGS = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table",
              "tbody", "thead", "dt", "dd", "dl", "header", "footer", "main", "aside", "blockquote", "br", "hr",
              "summary", "details", "figcaption", "caption", "form", "nav", "label"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "dt", "summary", "caption", "strong", "b"}

MONTHS = {m: i for i, names in enumerate(
    [("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
     ("july", "jul"), ("august", "aug"), ("september", "sept", "sep"), ("october", "oct"),
     ("november", "nov"), ("december", "dec")], 1) for m in names}
_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_RE = re.compile(
    rf"\b(?P<month>{_MONTH_RE})\.?\s*(?P<day>[0-3]?\d)(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>20\d\d))?"
    r"|\b(?P<nm>1[0-2]|0?[1-9])/(?P<nd>[0-3]?\d)/(?P<ny>20\d\d|\d\d)\b",
    re.IGNORECASE)
DASH = r"[-/\N{EN DASH}\N{EM DASH}]"

# Order matters: the more specific names first.
TYPE_PATTERNS = [
    ("early_decision_2", re.compile(r"early\s+decision\s*(?:ii|2|two)\b|\bED\s*(?:II|2)\b", re.I)),
    ("restrictive_early_action", re.compile(
        r"(?:restrictive|single[-\s]choice)\s+early\s+action|\bREA\b|\bSCEA\b", re.I)),
    ("early_decision", re.compile(r"(?i:early\s+decision(?:\s*(?:i|1|one)\b)?)|\bED\s*I?\b")),
    ("early_action", re.compile(r"(?i:early\s+action(?:\s*(?:ii|2|i|1)\b)?)|\bEA\s*(?:II|I|2|1)?\b")),
    ("regular", re.compile(r"regular\s+(?:decision|admission|deadline|application)|\bRD\b|^\s*regular\s*$", re.I)),
    ("priority", re.compile(r"\bpriority\s+(?:deadline|application|filing|date|admission|consideration)", re.I)),
    ("rolling", re.compile(r"\brolling\s+(?:admission|basis|deadline|decision)", re.I)),
]
# Text near a date that means it is not a first-year application deadline.
EXCLUDE = re.compile(
    r"notif|releas|\bdecisions?\s+(?:available|posted|mailed|by|sent|will)|admission\s+decisions|reply|deposit|"
    r"fafsa|css|financial\s+aid|scholarship|transfer|housing|orientation|interview|international|graduate|"
    r"\bhear\b|\bpost(?:ed|ing)?\b|commit|enrollment\s+confirm|spring\s+20|summer\s+20|winter\s+20|"
    r"\bmba\b|\blaw\b|nursing|honors|portfolio|audition|test\s+scores?\s+(?:due|by)|mid-?year|webinar|"
    r"event|open\s+house|visit|tour|info\s+session|\bfair\b|admitted\s+student|accepted\s+student|grades|"
    r"report|video|supplement|recommend|transcript|agreement|counselor|essay|arts?\s+|music|theat|dance|"
    r"athlet|\bcss\b|profile|verification|appeal|waitlist|wait\s+list",
    re.I)
# Promotional sentences ("Apply Early Decision by December 1 using fee waiver code 1948") give an offer's
# date, not the deadline: a block with one of these is never read for dates (Stonehill College, Data QA
# audit round 2).
PROMO = re.compile(r"fee[-\s]+waiver|waiver\s+code|promo(?:tion(?:al)?)?\s+code|discount\s+code|"
                   r"\bcode\s*[:#]?\s*[A-Z]*\d{2,}", re.I)
DEADLINE_WORDS = re.compile(r"deadline|\bdue\b|apply\s+by|submit|application|postmark|\bby\b|file\s+by", re.I)
CURRENT = re.compile(rf"fall\s+(?:semester\s+)?2027|2026\s*{DASH}\s*(?:20)?27\b|entering\s+(?:in\s+)?2027|"
                     r"class\s+of\s+2031", re.I)
STALE = re.compile(rf"fall\s+(?:semester\s+)?20(?:2[0-6]|28)|20(?:2[0-5])\s*{DASH}\s*(?:20)?2[1-6]\b|"
                   rf"2027\s*{DASH}\s*(?:20)?28\b|class\s+of\s+20(?:2\d|30|32)", re.I)
FEE_RE = re.compile(r"application\s+fee[^$.\n]{0,60}?\$\s?(\d{2,3})(?![\d,])|\$\s?(\d{2,3})(?![\d,])\s*"
                    r"(?:\(?non-?refundable\)?\s*)?(?:application\s+fee|fee\s+to\s+apply)", re.I)


@dataclass
class Block:
    text: str
    cells: list[str] = field(default_factory=list)
    header: list[str] = field(default_factory=list)
    heading: bool = False


@dataclass(frozen=True)
class Found:
    deadline_type: str
    deadline_date: date | None
    year_stated: bool
    text: str
    label: str = ""


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.skip = 0
        self.buf: list[str] = []
        self.heading = 0
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.tables: list[dict] = []

    def _flush(self):
        text = " ".join("".join(self.buf).split())
        self.buf = []
        if text:
            self.blocks.append(Block(text, heading=self.heading > 0))

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "table":
            self._flush()
            self.tables.append({"header": [], "rows": 0})
        elif tag == "tr":
            self._flush()
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag in BLOCK_TAGS and self.cell is None:
            self._flush()
        if tag in HEADING_TAGS and self.cell is None:
            self.heading += 1
        if tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            cells, self.row = self.row, None
            if any(cells):
                table = self.tables[-1] if self.tables else {"header": [], "rows": 0}
                header = table["header"]
                if not header and not any(DATE_RE.search(c) for c in cells):
                    table["header"] = cells
                    self.blocks.append(Block(" | ".join(cells), cells=cells, heading=True))
                else:
                    self.blocks.append(Block(" | ".join(cells), cells=cells, header=list(header)))
                table["rows"] += 1
        elif tag == "table":
            if self.tables:
                self.tables.pop()
            self._flush()
        elif tag in BLOCK_TAGS and self.cell is None:
            self._flush()
        if tag in HEADING_TAGS and self.cell is None:
            self._flush()
            self.heading = max(0, self.heading - 1)

    def handle_data(self, data):
        if self.skip:
            return
        (self.cell if self.cell is not None else self.buf).append(data)


def html_to_blocks(html: str) -> list[Block]:
    parser = _TextParser()
    parser.feed(html)
    parser.close()
    parser._flush()
    return _join_label_lines(parser.blocks)


def _date_only(text: str) -> bool:
    """A short line that is little more than a date or a date range ("January 5", "October 1 - November 30:")."""
    rest = DATE_RE.sub("", text)
    leftover = re.sub(r"[\s:\-\N{EN DASH}\N{EM DASH}☐to]", "", rest)
    return bool(DATE_RE.search(text)) and len(text) <= 50 and len(leftover) <= 6


def _join_label_lines(blocks: list[Block]) -> list[Block]:
    """Join a short label line with the date line next to it ("Application" + "January 5")."""
    out: list[Block] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if nxt and not b.cells and not nxt.cells:
            if (len(b.text) <= 60 and not DATE_RE.search(b.text) and _date_only(nxt.text)
                    and deadline_type(b.text) != "rolling"):
                out.append(Block(f"{b.text.rstrip(':')}: {nxt.text}"))
                i += 2
                continue
            if _date_only(b.text) and len(nxt.text) <= 80 and not DATE_RE.search(nxt.text):
                out.append(Block(f"{b.text.rstrip(':').strip()}: {nxt.text}"))
                i += 2
                continue
        out.append(b)
        i += 1
    return out


def page_text(blocks: list[Block]) -> str:
    return "\n".join(b.text for b in blocks)


def deadline_type(text: str) -> str | None:
    for name, pattern in TYPE_PATTERNS:
        if pattern.search(text):
            return name
    return None


def _type_spans(text: str) -> list[tuple[int, int, str]]:
    spans = []
    for name, pattern in TYPE_PATTERNS:
        for m in pattern.finditer(text):
            if not any(s <= m.start() < e for s, e, _ in spans):
                spans.append((m.start(), m.end(), name))
    return sorted(spans)


def to_date(m: re.Match) -> tuple[date | None, bool]:
    """The date a DATE_RE match names for the Fall 2027 cycle, and whether the page stated the year."""
    if m.group("month"):
        month, day, year = MONTHS[m.group("month").lower().rstrip(".")], int(m.group("day")), m.group("year")
    else:
        month, day, year = int(m.group("nm")), int(m.group("nd")), m.group("ny")
        if year and len(year) == 2:
            year = "20" + year
    stated = bool(year)
    # No year written: September-December means 2026, January-August 2027. An August date without a year
    # ("apply by Aug. 1 for fall") is the coming fall, Aug 2027, which plausible() drops as outside the
    # cycle (Eastern New Mexico, Data QA audit round 2: it was stored as Aug 1, 2026, already passed).
    y = int(year) if year else (2026 if month >= 9 else 2027)
    try:
        return date(y, month, day), stated
    except ValueError:
        return None, stated


def cycle_signals(text: str) -> tuple[int, int]:
    """(mentions of the Fall 2027 cycle, mentions of another cycle) in a page."""
    return len(CURRENT.findall(text)), len(STALE.findall(text))


def _found(kind: str, m: re.Match, text: str, label: str) -> Found | None:
    day, stated = to_date(m)
    if day is None:
        return None
    return Found(kind, day, stated, text, label)


RANGE_RE = re.compile(rf"(?:{DATE_RE.pattern})\s*(?:{DASH}|to|through|until)\s*(?P<end>(?:{_MONTH_RE})\.?\s+[0-3]?\d"
                      r"|[0-3]?\d\b)", re.I)
FILING = re.compile(r"\b(?:submit|file|apply|filing\s+period)\b.{0,60}\bapplication\b|\bapplication\b.{0,40}"
                    r"\b(?:submit|filing\s+period|accepted)\b", re.I)


def _filing_period(text: str) -> Found | None:
    """'Submit your fall 2027 application October 1 - November 30': the last day of the filing period."""
    m = RANGE_RE.search(text)
    if not m or not FILING.search(text) or EXCLUDE.search(text):
        return None
    end = m.group("end")
    if end[0].isdigit():  # "October 1-30": same month as the start
        start = DATE_RE.match(text, m.start())
        month = start.group("month") if start and start.group("month") else None
        if not month:
            return None
        end = f"{month} {end}"
    e = DATE_RE.search(end)
    return _found("regular", e, text, "application filing period") if e else None


def parse_deadlines(blocks: list[Block]) -> list[Found]:
    """Every (type, date) the page gives as a first-year application deadline, before plausibility checks."""
    out: list[Found] = []
    recent_type: tuple[int, str, str] | None = None  # (block index, type, label) of the last type heading
    for i, block in enumerate(blocks):
        text = block.text
        dates = list(DATE_RE.finditer(text))
        if dates and PROMO.search(text):
            continue  # an offer or fee waiver code, not a deadline
        if block.cells:
            out += _parse_row(block)
            kind = deadline_type(block.cells[0]) if block.cells else None
            if kind and not dates:
                recent_type = (i, kind, block.cells[0])
            continue
        spans = _type_spans(text)
        if not spans and (f := _filing_period(text)):
            out.append(f)
            continue
        if spans and not dates:
            kind = spans[0][2]
            if not EXCLUDE.search(text) or block.heading:
                recent_type = (i, kind, text[:80])
            if kind == "rolling" and not EXCLUDE.search(text):
                out.append(Found("rolling", None, False, text, text[:80]))
            continue
        if not dates:
            continue
        for m in dates:
            before = [s for s in spans if s[1] <= m.start()]
            if before:
                start, end, kind = before[-1]
                between = text[end:m.start()]
                if len(between) > 90 or EXCLUDE.search(between) or DATE_RE.search(between):
                    continue
                label = text[start:end]
                prefix = text[max(0, start - 40):start]
                if EXCLUDE.search(prefix):
                    continue
            elif m.start() <= 12 and (after := [s for s in spans if s[0] >= m.end()]):
                # The line starts with the date and names the deadline after it ("Nov. 15: Early action deadline").
                start, end, kind = after[0]
                between, rest = text[m.end():start], text[m.end():]
                if len(between) > 40 or DATE_RE.search(between) or EXCLUDE.search(rest) \
                        or not DEADLINE_WORDS.search(rest):
                    continue
                label = text[start:end]
            elif recent_type and i - recent_type[0] <= 3 and not spans:
                _, kind, label = recent_type
                left = text[:m.start()]
                if not DEADLINE_WORDS.search(left) or EXCLUDE.search(left) or DATE_RE.search(left):
                    continue
            else:
                continue
            if f := _found(kind, m, text, label):
                out.append(f)
        if spans and dates:
            recent_type = None
    return out


def _parse_row(block: Block) -> list[Found]:
    cells, header = block.cells, block.header
    out = []
    row_type = deadline_type(cells[0]) if cells else None
    if row_type:
        if row_type == "rolling" and not any(DATE_RE.search(c) for c in cells):
            return [Found("rolling", None, False, block.text, cells[0])]
        first = True
        for j, cell in enumerate(cells[1:], 1):
            m = DATE_RE.search(cell)
            if not m:
                continue
            head = header[j] if j < len(header) else ""
            was_first, first = first, False
            if head:
                if EXCLUDE.search(head) or (not DEADLINE_WORDS.search(head) and not was_first):
                    continue
            elif not was_first:
                continue
            if EXCLUDE.search(cell):
                continue
            if f := _found(row_type, m, block.text, cells[0]):
                out.append(f)
        return out
    # Transposed table: the header names the types, the row label says what the dates are.
    label = cells[0] if cells else ""
    if header and DEADLINE_WORDS.search(label) and not EXCLUDE.search(label):
        for j, cell in enumerate(cells[1:], 1):
            kind = deadline_type(header[j]) if j < len(header) else None
            m = DATE_RE.search(cell)
            if kind and m and not EXCLUDE.search(cell):
                if f := _found(kind, m, block.text, header[j]):
                    out.append(f)
    return out


def plausible(found: list[Found], cycle_ok: bool) -> tuple[list[Found], list[str]]:
    """Keep deadlines that pass the range and ordering checks; return them and the reasons for drops."""
    kept, dropped = [], []
    for f in found:
        d = f.deadline_date
        if d is None:
            if f.deadline_type == "rolling":
                kept.append(f)
            continue
        if not f.year_stated and not cycle_ok:
            dropped.append(f"{f.deadline_type} {d}: year not stated and page names another cycle")
            continue
        if not FIRST_DAY <= d <= LAST_DAY:
            dropped.append(f"{f.deadline_type} {d}: outside Aug 2026 - Jul 2027")
            continue
        if f.deadline_type in ("early_decision", "early_action", "restrictive_early_action") and not (
                date(2026, 10, 1) <= d <= date(2027, 1, 15)):
            dropped.append(f"{f.deadline_type} {d}: early deadline outside Oct 1 - Jan 15")
            continue
        if f.deadline_type == "early_decision_2" and not date(2026, 12, 1) <= d <= date(2027, 2, 28):
            dropped.append(f"{f.deadline_type} {d}: ED II outside Dec 1 - Feb 28")
            continue
        if f.deadline_type == "regular" and d < date(2026, 11, 1):
            dropped.append(f"{f.deadline_type} {d}: regular deadline before Nov 1")
            continue
        kept.append(f)
    regular = [f.deadline_date for f in kept if f.deadline_type == "regular" and f.deadline_date]
    if regular:
        last_regular = max(regular)
        early = [f for f in kept if f.deadline_type in ("early_decision", "restrictive_early_action")
                 and f.deadline_date and f.deadline_date > last_regular]
        for f in early:
            kept.remove(f)
            dropped.append(f"{f.deadline_type} {f.deadline_date}: after the regular deadline")
    return kept, dropped


def find_fee(blocks: list[Block]) -> int | None:
    """The first-year application fee in whole dollars when one amount is stated, else None."""
    amounts = set()
    for b in blocks:
        if EXCLUDE.search(b.text) and not re.search(r"first[-\s]year|freshm", b.text, re.I):
            continue
        for m in FEE_RE.finditer(b.text):
            value = int(m.group(1) or m.group(2))
            if 10 <= value <= 150:
                amounts.add(value)
    return amounts.pop() if len(amounts) == 1 else None


def mentions_fee_waiver(text: str) -> bool:
    return bool(re.search(r"fee\s+waiver|waive[sd]?\s+(?:the\s+)?(?:application\s+)?fee|no\s+application\s+fee|"
                          r"free\s+to\s+apply", text, re.I))


def relevant_excerpt(blocks: list[Block], limit: int = 6000) -> str:
    """The lines that mention deadlines, dates or fees, with one line of context, for the second pass."""
    keep = set()
    for i, b in enumerate(blocks):
        t = b.text
        if DATE_RE.search(t) or deadline_type(t) or re.search(r"deadline|application fee|fee waiver|waive", t, re.I) \
                or CURRENT.search(t) or STALE.search(t):
            keep.update({i - 1, i, i + 1})
    lines = [blocks[i].text for i in sorted(keep) if 0 <= i < len(blocks) and len(blocks[i].text) < 600]
    out, size = [], 0
    for line in lines:
        if size + len(line) > limit:
            break
        out.append(line)
        size += len(line) + 1
    return "\n".join(out)
