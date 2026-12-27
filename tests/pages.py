"""Read a page the way a browser gets it: the HTML plus its own page scripts (frontend/static/pages/*.js).

Page scripts moved out of the HTML so the Content-Security-Policy needs no 'unsafe-inline'; tests that check a
page's wording or behaviour read both together, as the original inline <script> blocks.
"""

import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
PAGE_SCRIPT_RE = re.compile(r'<script src="/static/pages/([\w-]+\.js)"></script>')


def page_source(name: str) -> str:
    html = (FRONTEND / name).read_text(encoding="utf-8")
    return PAGE_SCRIPT_RE.sub(
        lambda m: "<script>\n" + (FRONTEND / "static" / "pages" / m.group(1)).read_text(encoding="utf-8")
        + "</script>", html)
