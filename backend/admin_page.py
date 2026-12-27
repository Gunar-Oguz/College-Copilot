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
  .fb-filters {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--sp-3); }}
  .fb-filters .field {{ min-width: 150px; }}
  .fb-filters .actions {{ display: flex; gap: var(--sp-2); flex-wrap: wrap; }}
  .fb-text {{ white-space: pre-wrap; max-width: 52ch; }}
  .fb-text b {{ display: block; font-size: var(--fs-xs); color: var(--text-muted); font-weight: 600; }}
  .usage-pages {{ display: flex; flex-wrap: wrap; gap: var(--sp-2); list-style: none; }}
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
      <li><a class="chip" href="#feedback">Feedback {feedback_count}</a></li>
      <li><a class="chip" href="#plans">Paid plans</a></li>
      <li><a class="chip" href="#costs">AI costs</a></li>
      <li><a class="chip" href="#usage">Usage</a></li>
      <li><a class="chip" href="#reviews">Reviews {review_count}</a></li>
      <li><a class="chip" href="#deletions">Deletions {deletion_count}</a></li>
      <li><a class="chip" href="#thumbs-down">Not helpful</a></li>
      <li><a class="chip" href="#common">Common</a></li>
      <li><a class="chip" href="#recent">Latest</a></li>
    </ul>
  </div>
  <div class="stat-grid" aria-label="Totals">{tiles}</div>
  <section class="surface-card admin-section" id="feedback" aria-labelledby="feedback-title"><div class="admin-section-head"><h2 class="title-3" id="feedback-title">Product feedback</h2>{feedback_count}</div>{feedback}</section>
  <section class="surface-card admin-section" id="plans" aria-labelledby="plans-title"><div class="admin-section-head"><h2 class="title-3" id="plans-title">Paid plans: notify me and founding places</h2></div>{plan_interest}</section>
  <section class="surface-card admin-section" id="costs" aria-labelledby="costs-title"><div class="admin-section-head"><h2 class="title-3" id="costs-title">AI costs</h2>{cost_badge}</div>{costs}</section>
  <section class="surface-card admin-section" id="usage" aria-labelledby="usage-title"><div class="admin-section-head"><h2 class="title-3" id="usage-title">Usage, last 14 days</h2></div>{usage}</section>
  <section class="surface-card admin-section" id="reviews" aria-labelledby="reviews-title"><div class="admin-section-head"><h2 class="title-3" id="reviews-title">Reviews to moderate</h2>{review_count}</div>{reviews}</section>
  <section class="surface-card admin-section" id="deletions" aria-labelledby="deletions-title"><div class="admin-section-head"><h2 class="title-3" id="deletions-title">Account deletions to finish</h2>{deletion_count}</div>{deletions}</section>
  <section class="surface-card admin-section" id="thumbs-down" aria-labelledby="down-title"><div class="admin-section-head"><h2 class="title-3" id="down-title">Not-helpful answers to review (last 30 days)</h2></div>{thumbs_down}</section>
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
    feedback = stats.get("site_feedback", [])
    return PAGE.format(sign_out=sign_out, tiles=tiles, thumbs_down=thumbs_down, common=common, recent=recent,
                       reviews=_reviews(reviews, token), deletions=_deletions(deletions, token),
                       review_count=_count(len(reviews)), deletion_count=_count(len(deletions)),
                       feedback=_feedback(stats), feedback_count=_count(len(feedback)), usage=_usage(stats.get("usage")),  # noqa: E501
                       costs=_costs(stats.get("costs"), token), cost_badge=_cost_badge(stats.get("costs")),
                       plan_interest=_plan_interest(stats.get("plan_interest"), stats.get("founding")))


def _plan_interest(counts: dict | None, founding: dict | None) -> str:
    """Accounts that asked to hear when paid plans open, by plan, and founding Professional places taken."""
    if counts is None:
        return '<p class="empty">Counts unavailable.</p>'
    rows = [f'<tr><td>{escape(label)}</td><td class="num">{counts.get(key, 0):,}</td></tr>'
            for key, label in (("pro", "Pro (families)"), ("professional", "Professional (consultants)"))]
    rows.append(f'<tr><th scope="row">Total</th><td class="num"><b>{sum(counts.values()):,}</b></td></tr>')
    note = ('<p class="help">Signed-in adults who pressed "Notify me when paid plans open". Only a flag and the plan '
            'are stored; use their account email when paid plans open.</p>')
    seats = (f'<p class="help">Founding Professional places taken: <b>{founding["claimed"]:,} of '
             f'{founding["limit"]:,}</b>.</p>' if founding else "")
    return note + _table(["Plan", "Accounts"], rows, num=(1,)) + seats


RATING_WORDS = {1: "Very poor", 2: "Poor", 3: "Okay", 4: "Good", 5: "Great"}


def _feedback_filters(stats: dict) -> str:
    f = stats.get("feedback_filters") or {}
    pages = sorted(set(stats.get("feedback_pages") or []) | ({f["page"]} if f.get("page") else set()))
    options = '<option value="">All pages</option>' + "".join(
        f'<option value="{escape(p)}"{" selected" if p == f.get("page") else ""}>{escape(p)}</option>' for p in pages)
    kinds = '<option value="">All kinds</option>' + "".join(
        f'<option value="{k}"{" selected" if k == f.get("kind") else ""}>{label}</option>'
        for k, label in (("general", "Feedback form"), ("decide", "Helped decide?")))
    day = lambda d: d.isoformat() if d else ""  # noqa: E731
    query = "&".join(f"{k}={quote(v)}" for k, v in (("fb_page", f.get("page") or ""), ("fb_kind", f.get("kind") or ""),
                                                     ("fb_from", day(f.get("from"))), ("fb_to", day(f.get("to")))) if v)
    return (f'<form class="fb-filters" method="get" action="/admin#feedback" aria-label="Filter feedback">'
            f'<div class="field"><label for="fb_page">Page</label><select class="select" id="fb_page" name="fb_page">{options}</select></div>'  # noqa: E501
            f'<div class="field"><label for="fb_kind">Kind</label><select class="select" id="fb_kind" name="fb_kind">{kinds}</select></div>'  # noqa: E501
            f'<div class="field"><label for="fb_from">From</label><input class="input" type="date" id="fb_from" name="fb_from" value="{day(f.get("from"))}"></div>'  # noqa: E501
            f'<div class="field"><label for="fb_to">To</label><input class="input" type="date" id="fb_to" name="fb_to" value="{day(f.get("to"))}"></div>'  # noqa: E501
            f'<div class="actions"><button type="submit" class="btn btn-secondary btn-sm">Filter</button>'
            f'<a class="btn btn-ghost btn-sm" href="/admin#feedback">Clear</a>'
            f'<a class="btn btn-secondary btn-sm" href="/admin/feedback.csv{"?" + escape(query) if query else ""}">'
            'Download CSV</a></div></form>')


def _feedback(stats: dict) -> str:
    if "site_feedback" not in stats:
        return '<p class="empty">Feedback isn\'t available (database table missing).</p>'
    s = stats.get("site_feedback_stats") or {}
    decided = (s.get("decided_yes") or 0) + (s.get("decided_no") or 0)
    summary = (f'<p class="help">{s.get("general") or 0:,} form replies'
               + (f', average rating {s["avg_rating"]} of 5' if s.get("avg_rating") is not None else "")
               + (f'. "Did this help you decide?": {s.get("decided_yes") or 0:,} yes, {s.get("decided_no") or 0:,} not yet'  # noqa: E501
                  f' ({(s.get("decided_yes") or 0) / decided:.0%} yes)' if decided else "")
               + '. Kept 90 days, with no account id or IP address.</p>')

    def text(r: dict) -> str:
        if r["kind"] == "decide":
            return "Helped decide: " + ("yes" if r.get("helped") else "not yet")
        parts = [f"<b>Trying to do</b>{escape(r['trying'])}" if r.get("trying") else "",
                 f"<b>What happened</b>{escape(r['happened'])}" if r.get("happened") else ""]
        return "".join(f"<div>{p}</div>" for p in parts if p)

    rows = [
        f'<tr><td class="when">{_when(r["created_at"])}</td>'
        f'<td>{escape(r["page"] or "")}{" #" + str(r["school_id"]) if r.get("school_id") else ""}</td>'
        f'<td class="fb-text">{text(r)}</td>'
        f'<td>{escape(RATING_WORDS.get(r.get("rating"), "")) or "—"}</td>'
        f'<td>{escape(r.get("email") or "")}{"" if r.get("email") else "—"}'
        f'{"<div class=help>signed in</div>" if r.get("signed_in") else ""}</td></tr>'
        for r in stats["site_feedback"]]
    return _feedback_filters(stats) + summary + _table(["When", "Page", "Feedback", "Rating", "Reply to"], rows)


def _usd(value) -> str:
    if value is None:
        return "—"
    return f"${value:,.2f}" if value >= 1 else f"${value:,.4f}".rstrip("0").rstrip(".") if value else "$0"


def _pct_of(value) -> str:
    return "—" if value is None else f"{value:.0%}"


def _cost_badge(costs: dict | None) -> str:
    if not costs:
        return ""
    if costs.get("paused"):
        return '<span class="badge negative">AI paused: daily limit reached</span>'
    if costs.get("budget_warning"):
        return '<span class="badge negative">Near monthly budget</span>'
    return '<span class="badge">Within budget</span>'


def _costs(costs: dict | None, token: str = "") -> str:
    """Estimated AI spend from the tokens of each answer (the Anthropic Console has the real bill)."""
    if not costs:
        return '<p class="empty">No AI cost data yet (the cost tables are created at startup).</p>'
    budget, limit = costs.get("monthly_budget_usd") or 0, costs.get("daily_limit_usd") or 0
    warning = ""
    if costs.get("paused"):
        warning = (f'<p class="callout danger" role="alert">Today\'s estimated AI spend reached the daily hard stop '
                   f'({_usd(limit)}, AI_SPEND_DAILY_LIMIT_USD). New AI answers are paused until midnight Eastern; '
                   'cached answers, school pages, lists and compare still work.</p>')
    elif costs.get("budget_warning"):
        warning = (f'<p class="callout danger" role="alert">This month\'s estimated AI spend '
                   f'({_usd(costs["month_usd"])}) is past {costs["warn_fraction"]:.0%} of the monthly budget '
                   f'({_usd(budget)}, AI_MONTHLY_BUDGET_USD). Check Console → Usage and consider lowering '
                   'FREE_QUESTIONS_DAILY_CAP.</p>')
    tiles = "".join([
        _tile("AI spend today", _usd(costs["today_usd"]), f"hard stop at {_usd(limit)}" if limit else "no hard stop"),
        _tile("AI spend this month", _usd(costs["month_usd"]),
              f"{costs['month_usd'] / budget:.0%} of {_usd(budget)} budget" if budget else "no budget set"),
        _tile("Projected month", _usd(costs["projected_month_usd"]), "at this month's pace"),
        _tile("Cost per AI answer", _usd(costs.get("cost_per_question_month")), "this month"),
        _tile("Cache hit rate", _pct_of(costs.get("cache_hit_rate_today")),
              f"this month {_pct_of(costs.get('cache_hit_rate_month'))}"),
        _tile("AI answers today", f"{costs['today_questions']:,}", f"this month {costs['month_questions']:,}"),
    ])
    by_plan = _table(["Plan", "AI answers", "Cached", "People", "Est. cost", "Per answer"], [
        f'<tr><td>{escape(str(r["plan"]).title())}</td><td class="num">{int(r["questions"] or 0):,}</td>'
        f'<td class="num">{int(r["cached"] or 0):,}</td><td class="num">{int(r["people"] or 0):,}</td>'
        f'<td class="num">{_usd(r["cost_usd"])}</td>'
        f'<td class="num">{_usd(r["cost_usd"] / r["questions"]) if r["questions"] else "—"}</td></tr>'
        for r in costs.get("by_plan") or []], num=(1, 2, 3, 4, 5))
    top = _table(["Account id", "Plan", "AI answers", "Est. cost"], [
        f'<tr><td><code>{escape(str(r["user_key"]))}</code></td><td>{escape(str(r["plan"]).title())}</td>'
        f'<td class="num">{int(r["questions"] or 0):,}</td><td class="num">{_usd(r["cost_usd"])}</td></tr>'
        for r in costs.get("top_users") or []], num=(2, 3))
    days = _table(["Day (Eastern)", "AI answers", "Cached", "Est. cost"], [
        f'<tr><td class="when">{r["day"]:%a %b %d}</td><td class="num">{int(r["questions"] or 0):,}</td>'
        f'<td class="num">{int(r["cached"] or 0):,}</td><td class="num">{_usd(r["cost_usd"])}</td></tr>'
        for r in costs.get("days") or []], num=(1, 2, 3))
    cache = costs.get("cache") or {}
    state = "on" if costs.get("cache_enabled", True) else "off (ANSWER_CACHE)"
    cache_line = (f'<p class="help">Answer cache: {state}, '
                  f'{cache.get("entries", 0):,} answers stored for today, reused {cache.get("hits", 0):,} times. '
                  'Cached answers cost nothing and don\'t count toward anyone\'s limit.</p>'
                  + (_action("/admin/answer-cache/clear", token, "Clear the answer cache") if token else ""))
    return (warning + '<p class="help">Estimated from the tokens of every AI answer at list prices (planner and '
            'summary; the 1-hour cache-write rate). The Anthropic Console has the real bill. Days are U.S. '
            'Eastern. Visitors appear as anon:&lt;hash&gt; (a salted hash of their IP address).</p>'
            f'<div class="stat-grid" aria-label="AI cost totals">{tiles}</div>'
            '<h3 class="title-3">This month by plan</h3>' + by_plan
            + '<h3 class="title-3">Top accounts this month (ids only)</h3>' + top
            + '<h3 class="title-3">Last 14 days</h3>' + days + cache_line)


def _usage(usage: dict | None) -> str:
    if not usage:
        return '<p class="empty">No usage counts yet.</p>'
    labels = usage["labels"]
    events = list(labels)
    head = ["Day", *[labels[e] for e in events]]
    rows = [f'<tr><td class="when">{d["day"]:%a %b %d}</td>'
            + "".join(f'<td class="num">{d[e]:,}</td>' for e in events) + "</tr>" for d in usage["days"]]
    rows.append('<tr><th scope="row">14 days</th>' + "".join(f'<td class="num"><b>{usage["totals"][e]:,}</b></td>'
                                                            for e in events) + "</tr>")
    pages = "".join(f'<li><span class="badge outline">{escape(p)} · {n:,}</span></li>' for p, n in usage["pages"])
    return ('<p class="help">Counts per day only: no cookies, user ids or IP addresses. Page views come from the '
            'pages themselves (people with scripts off or blockers aren\'t counted).</p>'
            + _table(head, rows, num=tuple(range(1, len(head))))
            + (f'<h3 class="title-3">Page views by page</h3><ul class="usage-pages">{pages}</ul>' if pages else ""))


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
