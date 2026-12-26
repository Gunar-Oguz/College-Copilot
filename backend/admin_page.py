"""Server-rendered /admin page: usage, response times, thumbs-down answers, common questions,
reviews waiting for moderation and account deletions to finish by hand."""

from html import escape
from urllib.parse import quote

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark">
<title>CollegeCopilot Admin</title>
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/common.css">
<style>
  /* Admin dashboard: tokens and components from /static/common.css (docs/design/DESIGN_SYSTEM.md). */
  body {{ min-height: 100vh; background: var(--bg-page); }}
  .admin-bar {{ display: flex; align-items: center; gap: var(--sp-3); }}
  .admin-bar .badge {{ text-transform: uppercase; letter-spacing: 0.08em; }}
  .admin-bar form.signout {{ margin: 0 0 0 auto; }}
  .admin-main {{ padding-block: var(--sp-8) var(--sp-16); display: flex; flex-direction: column; gap: var(--sp-6); }}
  .admin-head {{ display: flex; align-items: flex-end; justify-content: space-between; gap: var(--sp-4); flex-wrap: wrap; }}
  .admin-head h1 {{ font-family: var(--font-serif); font-size: var(--fs-3xl); font-weight: 600; letter-spacing: -0.015em; }}
  .admin-head p {{ color: var(--text-muted); font-size: var(--fs-sm); }}
  .admin-jump {{ display: flex; flex-wrap: wrap; gap: var(--sp-2); list-style: none; }}
  .admin-jump a {{ text-decoration: none; }}
  .stat-tile {{ background: var(--bg-surface); border: 1px solid var(--border); box-shadow: var(--shadow-1); }}
  .stat-tile .stat-value.up {{ color: var(--positive); }}
  .stat-tile .stat-value.down {{ color: var(--negative); }}
  .admin-section {{ display: flex; flex-direction: column; gap: var(--sp-4); scroll-margin-top: var(--sp-6); }}
  .admin-section-head {{ display: flex; align-items: center; gap: var(--sp-3); }}
  .admin-section-head h2 {{ margin: 0; }}
  .admin-section .data-table {{ font-size: var(--fs-sm); min-width: 640px; }}
  .admin-section .table-scroll {{ max-height: 560px; }}
  .data-table td.when {{ white-space: nowrap; color: var(--text-muted); font-variant-numeric: tabular-nums; }}
  .data-table td.actions {{ white-space: nowrap; }}
  .data-table code {{ font-family: var(--font-mono); font-size: var(--fs-xs); }}
  details summary {{ cursor: pointer; color: var(--text-link); font-size: var(--fs-xs); font-weight: 600; margin-top: var(--sp-2); }}
  pre {{ white-space: pre-wrap; font-family: var(--font-mono); font-size: var(--fs-xs); background: var(--bg-sunken); color: var(--text-body);
        padding: var(--sp-3); border-radius: var(--r-sm); margin-top: var(--sp-2); max-height: 240px; overflow: auto; }}
  .empty {{ color: var(--text-muted); font-size: var(--fs-sm); padding: var(--sp-4); border: 1px dashed var(--border-strong); border-radius: var(--r-md); text-align: center; }}
  .help {{ font-size: var(--fs-sm); color: var(--text-muted); max-width: 80ch; }}
  .stars {{ color: var(--accent-text); letter-spacing: 1px; margin-right: 4px; }}
  form.inline {{ display: inline-block; margin: 0 4px 4px 0; }}
  .badge.kind {{ text-transform: none; }}
</style>
</head>
<body class="theme-auto">
<a class="skip-link" href="#main">Skip to main content</a>
<header><div class="header-inner"><div class="admin-bar" style="flex: 1">
  <a href="/" class="brand" aria-label="CollegeCopilot home">
    <svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect class="logo-bg" width="32" height="32" rx="9"/><path class="logo-bars" d="M9 23v-4.5M14.5 23v-7.5M20 23v-10.5" fill="none" stroke-width="3" stroke-linecap="round"/><circle class="logo-dot" cx="24.25" cy="8.25" r="2.75"/></svg>
    <span class="brand-name">College<span class="accent">Copilot</span></span>
  </a>
  <span class="badge accent">Admin</span>
  {sign_out}
</div></div></header>
<main id="main" tabindex="-1" class="container admin-main">
  <div class="admin-head">
    <div><h1>Dashboard</h1><p>Usage and answer quality. Times are database server time (UTC on Render).</p></div>
    <ul class="admin-jump" aria-label="Sections">
      <li><a class="chip" href="#reviews">Reviews {review_count}</a></li>
      <li><a class="chip" href="#deletions">Deletions {deletion_count}</a></li>
      <li><a class="chip" href="#thumbs-down">Not helpful</a></li>
      <li><a class="chip" href="#common">Common</a></li>
      <li><a class="chip" href="#recent">Latest</a></li>
    </ul>
  </div>
  <div class="stat-grid" aria-label="Totals">{tiles}</div>
  <section class="surface-card admin-section" id="reviews" aria-labelledby="reviews-title"><div class="admin-section-head"><h2 class="title-3" id="reviews-title">Reviews to moderate</h2>{review_count}</div>{reviews}</section>
  <section class="surface-card admin-section" id="deletions" aria-labelledby="deletions-title"><div class="admin-section-head"><h2 class="title-3" id="deletions-title">Account deletions to finish</h2>{deletion_count}</div>{deletions}</section>
  <section class="surface-card admin-section" id="thumbs-down" aria-labelledby="down-title"><div class="admin-section-head"><h2 class="title-3" id="down-title">Recent 👎 answers to review</h2></div>{thumbs_down}</section>
  <section class="surface-card admin-section" id="common" aria-labelledby="common-title"><div class="admin-section-head"><h2 class="title-3" id="common-title">Most common questions</h2></div>{common}</section>
  <section class="surface-card admin-section" id="recent" aria-labelledby="recent-title"><div class="admin-section-head"><h2 class="title-3" id="recent-title">Latest questions</h2></div>{recent}</section>
</main>
</body>
</html>"""  # noqa: E501


def _tile(label: str, value, sub: str = "", cls: str = "") -> str:
    return (f'<div class="stat-tile"><div class="stat-label">{escape(label)}</div>'
            f'<div class="stat-value {cls}">{escape(str(value))}</div>'
            f'<div class="stat-context">{escape(sub)}</div></div>')


def _ms(value) -> str:
    return "—" if value is None else f"{int(value) / 1000:.1f}s"


def _when(value) -> str:
    return value.strftime("%b %d, %H:%M") if value else ""


BAD_KINDS = {"error", "cannot_answer", "no_results", "hidden"}


def _kind(kind) -> str:
    tone = " negative" if kind in BAD_KINDS else " accent" if kind == "pending" else ""
    return f'<span class="badge kind{tone} {escape(kind or "")}">{escape((kind or "").replace("_", " "))}</span>'


def _count(n: int) -> str:
    return f'<span class="badge{" accent" if n else ""}">{n:,}</span>'


def _table(headers: list[str], rows: list[str], num: tuple[int, ...] = ()) -> str:
    if not rows:
        return '<p class="empty">Nothing yet.</p>'
    num_class = ' class="num"'
    head = "".join(f'<th scope="col"{num_class if i in num else ""}>{escape(h)}</th>' for i, h in enumerate(headers))
    return (f'<div class="table-scroll"><table class="data-table"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _action(path: str, csrf: str, label: str, danger: bool = False, **params) -> str:
    """A POST button. The CSRF token goes in the form body; no secret is ever put in the URL."""
    query = "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    style = "btn-danger" if danger else "btn-secondary"
    return (f'<form class="inline" method="post" action="{escape(path)}{"?" + escape(query) if query else ""}">'
            f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
            f'<button type="submit" class="btn btn-sm {style}">{escape(label)}</button></form>')


def _review_row(r: dict, token: str) -> str:
    path = f"/admin/reviews/{r['id']}"
    reports = f"{r['report_count']} report{'' if r['report_count'] == 1 else 's'}"
    stars = int(r["rating"])
    return (f'<tr><td class="when">{_when(r["created_at"])}</td><td>{escape(r["school"] or str(r["unitid"]))}</td>'
            f'<td><span class="stars" aria-label="{stars} out of 5 stars">{"★" * stars}</span>'
            f'{escape(r["review_text"] or "")}</td>'
            f'<td>{_kind(r["status"])}<div class="help">{reports}</div></td>'
            f'<td class="actions">{_action(path, token, "Approve", status="published")}'
            f'{_action(path, token, "Hide", danger=True, status="hidden")}</td></tr>')


def _reviews(rows: list[dict], token: str) -> str:
    return _table(["When", "School", "Review", "Status", "Actions"], [_review_row(r, token) for r in rows])


def _deletions(rows: list[dict], token: str) -> str:
    if not rows:
        return '<p class="empty">Nothing to do.</p>'
    help_text = ('<p class="help">These users deleted their account, and all their app data is gone, but the sign-in '
                 'account could not be removed automatically (SUPABASE_SERVICE_ROLE_KEY is unset or Supabase failed). '
                 'Delete each one in Supabase → Authentication → Users, then mark it done.</p>')
    return help_text + _table(["Requested", "User id", "Action"], [
        f'<tr><td class="when">{_when(r["requested_at"])}</td><td><code>{escape(r["user_id"])}</code></td>'
        f'<td class="actions">'
        f'{_action("/admin/deletion-requests/" + quote(r["user_id"], safe=""), token, "Mark done")}</td></tr>'
        for r in rows
    ])


def render(stats: dict, csrf: str = "", signed_in: bool = False) -> str:
    """The dashboard. csrf: admin_auth.csrf_token() for this session; signed_in shows the Sign out button."""
    token = csrf
    t, v = stats["totals"], stats["votes"]
    rated = (v["up"] or 0) + (v["down"] or 0)
    tiles = "".join([
        _tile("Questions today", f"{t['today']:,}"),
        _tile("Questions all time", f"{t['all_time']:,}"),
        _tile("Avg response time", _ms(t["avg_ms"]), f"today {_ms(t['avg_ms_today'])}"),
        _tile("Helpful votes", f"{v['up']:,}", f"{v['up'] / rated:.0%} of votes" if rated else "no votes yet", "up"),
        _tile("Not helpful votes", f"{v['down']:,}", f"{v['down'] / rated:.0%} of votes" if rated else "", "down"),
        _tile("Couldn't answer", f"{t['unanswered']:,}", f"{t['errors']:,} errors"),
    ])
    thumbs_down = _table(["When", "Question", "Answer"], [
        f'<tr><td class="when">{_when(r["created_at"])}</td><td>{escape(r["question"] or "")} {_kind(r["kind"])}</td>'
        f'<td>{escape(r["answer"] or "")}'
        + (f'<details><summary>SQL / tool call</summary><pre>{escape(r["sql_generated"])}</pre></details>'
           if r["sql_generated"] else "")
        + "</td></tr>"
        for r in stats["thumbs_down"]
    ])
    common = _table(["Question", "Times asked", "Avg time"], [
        f'<tr><td>{escape(r["question"] or "")}</td><td class="num">{r["times"]:,}</td>'
        f'<td class="num">{_ms(r["avg_ms"])}</td></tr>'
        for r in stats["common"]
    ], num=(1, 2))
    recent = _table(["When", "Question", "Result", "Time"], [
        f'<tr><td class="when">{_when(r["created_at"])}</td><td>{escape(r["question"] or "")}</td>'
        f'<td>{_kind(r["kind"])}</td><td class="num">{_ms(r["response_time_ms"])}</td></tr>'
        for r in stats["recent"]
    ], num=(3,))
    sign_out = (f'<form method="post" action="/admin/logout" class="inline signout">'
                f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
                '<button type="submit" class="btn btn-secondary btn-sm">Sign out</button></form>'
                if signed_in else "")
    reviews = stats.get("reviews", [])
    deletions = stats.get("deletion_requests", [])
    return PAGE.format(sign_out=sign_out, tiles=tiles, thumbs_down=thumbs_down, common=common, recent=recent,
                       reviews=_reviews(reviews, token), deletions=_deletions(deletions, token),
                       review_count=_count(len(reviews)), deletion_count=_count(len(deletions)))


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark">
<title>CollegeCopilot Admin sign-in</title>
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/common.css">
<style>
  body {{ display: grid; place-items: center; min-height: 100vh; padding: var(--sp-4); background: var(--bg-page); }}
  body > main {{ width: 100%; display: grid; place-items: center; }}
  .login {{ width: min(400px, 100%); display: flex; flex-direction: column; gap: var(--sp-5); padding: var(--sp-8); box-shadow: var(--shadow-3); }}
  .login-brand {{ display: flex; align-items: center; gap: var(--sp-3); }}
  .login h1 {{ font-family: var(--font-serif); font-size: var(--fs-2xl); font-weight: 600; }}
  .login .callout {{ margin: 0; }}
  .help {{ color: var(--text-muted); font-size: var(--fs-xs); line-height: 1.5; }}
</style>
</head>
<body class="theme-auto">
<main>
<form method="post" action="/admin/login" autocomplete="off" class="surface-card login">
  <div class="login-brand">
    <svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect class="logo-bg" width="32" height="32" rx="9"/><path class="logo-bars" d="M9 23v-4.5M14.5 23v-7.5M20 23v-10.5" fill="none" stroke-width="3" stroke-linecap="round"/><circle class="logo-dot" cx="24.25" cy="8.25" r="2.75"/></svg>
    <span class="badge accent">Admin</span>
  </div>
  <h1>CollegeCopilot Admin</h1>
  {error}
  <div class="field">
    <label for="token">Admin token</label>
    <input class="input" type="password" id="token" name="token" required autofocus>
  </div>
  <button type="submit" class="btn btn-primary btn-block">Sign in</button>
  <p class="help">The token is ADMIN_TOKEN in the server's environment. You stay signed in for 8 hours on this
    browser.</p>
</form>
</main>
</body>
</html>"""  # noqa: E501


def login_page(error: str = "") -> str:
    return LOGIN_PAGE.format(error=f'<p class="callout danger" role="alert">{escape(error)}</p>' if error else "")
