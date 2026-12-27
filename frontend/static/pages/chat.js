// chat.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
const API_URL = "/ask";
const chat = document.getElementById("chat");
const messages = document.getElementById("messages");
const emptyState = document.getElementById("empty-state");
const questionInput = document.getElementById("question");
const sendBtn = document.getElementById("send-btn");
const newChatBtn = document.getElementById("new-chat");
const footer = document.querySelector("footer");
const savedView = document.getElementById("saved-view");
// Inline icons (24px grid, 1.75 stroke: docs/design/DESIGN_SYSTEM.md, Iconography). Decorative: aria-hidden.
const ICONS = {
  "arrowUp": "<path d=\"M12 19V5M6 11l6-6 6 6\"/>",
  "arrow": "<path d=\"M5 12h14M13 6l6 6-6 6\"/>",
  "check": "<path d=\"m5 12.5 4.5 4.5L19 7.5\"/>",
  "database": "<path d=\"M4 6c0-1.1 3.6-2 8-2s8 .9 8 2-3.6 2-8 2-8-.9-8-2z\"/><path d=\"M4 6v6c0 1.1 3.6 2 8 2s8-.9 8-2V6\"/><path d=\"M4 12v6c0 1.1 3.6 2 8 2s8-.9 8-2v-6\"/>",
  "info": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 11v5M12 8h.01\"/>",
  "alert": "<path d=\"M10.3 4.6 2.9 17.5A2 2 0 0 0 4.6 20.5h14.8a2 2 0 0 0 1.7-3L13.7 4.6a2 2 0 0 0-3.4 0z\"/><path d=\"M12 9.5v4M12 17h.01\"/>",
  "thumbUp": "<path d=\"M7 11v9H4v-9zM7 11l4-7a2 2 0 0 1 3 2l-1 4h5.5a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 17.3 20H7\"/>",
  "thumbDown": "<path d=\"M7 13V4H4v9zM7 13l4 7a2 2 0 0 0 3-2l-1-4h5.5a2 2 0 0 0 2-2.3l-1.2-6A2 2 0 0 0 17.3 4H7\"/>",
  "heart": "<path d=\"M12 20s-7-4.4-8.6-8.7C2.2 8 4 5 7.2 5c2 0 3.4 1.1 4.8 2.7C13.4 6.1 14.8 5 16.8 5 20 5 21.8 8 20.6 11.3 19 15.6 12 20 12 20z\"/>",
  "external": "<path d=\"M14 4h6v6M20 4l-9 9\"/><path d=\"M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5\"/>",
  "moon": "<path d=\"M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z\"/>",
  "hourglass": "<path d=\"M6 3h12M6 21h12\"/><path d=\"M7.5 3v3a4.5 4.5 0 0 0 9 0V3M7.5 21v-3a4.5 4.5 0 0 1 9 0v3\"/>",
  "lock": "<rect x=\"5\" y=\"11\" width=\"14\" height=\"9\" rx=\"2\"/><path d=\"M8 11V8a4 4 0 0 1 8 0v3\"/>",
  "list": "<path d=\"M9 6h11M9 12h11M9 18h11\"/><path d=\"M4.5 6h.01M4.5 12h.01M4.5 18h.01\"/>",
  "cap": "<path d=\"M2.5 9 12 4.5 21.5 9 12 13.5z\"/><path d=\"M6.5 11v4.5c0 1.4 2.5 3 5.5 3s5.5-1.6 5.5-3V11\"/><path d=\"M21.5 9v5\"/>",
  "house": "<path d=\"M3 11.5 12 4l9 7.5\"/><path d=\"M5.5 9.5V20h13V9.5\"/><path d=\"M10 20v-5h4v5\"/>",
  "clipboard": "<rect x=\"4\" y=\"4\" width=\"16\" height=\"17\" rx=\"2\"/><path d=\"M9 4V3h6v1M8 10h8M8 14h8M8 18h5\"/>",
  "chart": "<path d=\"M4 20V10M10 20V4M16 20v-7M21 20H3\"/>",
  "scale": "<path d=\"M12 4v16M6 8l-3 6a3 3 0 0 0 6 0zM18 8l-3 6a3 3 0 0 0 6 0zM6 8h12M8 20h8\"/>",
  "tag": "<path d=\"M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z\"/><path d=\"M8 8h.01\"/>",
  "shield": "<path d=\"M12 3 4.5 6v5.5c0 4.6 3.2 8.4 7.5 9.5 4.3-1.1 7.5-4.9 7.5-9.5V6z\"/><path d=\"m9 12 2 2 4-4\"/>",
  "search": "<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"m20 20-3.5-3.5\"/>",
  "calendar": "<rect x=\"3.5\" y=\"5\" width=\"17\" height=\"15.5\" rx=\"2\"/><path d=\"M3.5 10h17M8 3v4M16 3v4\"/>",
  "briefcase": "<rect x=\"3\" y=\"7\" width=\"18\" height=\"13\" rx=\"2\"/><path d=\"M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M3 13h18\"/>",
  "trend": "<path d=\"M3 17l6-6 4 4 8-8\"/><path d=\"M15 7h6v6\"/>",
  "target": "<circle cx=\"12\" cy=\"12\" r=\"8\"/><circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 12h.01\"/>",
  "pencil": "<path d=\"M4 20h4L19 9l-4-4L4 16z\"/><path d=\"m13.5 6.5 4 4\"/>",
  "download": "<path d=\"M12 4v11M7 10l5 5 5-5M5 20h14\"/>",
  "plus": "<path d=\"M12 5v14M5 12h14\"/>",
  "back": "<path d=\"M19 12H5M11 6l-6 6 6 6\"/>",
  "refresh": "<path d=\"M20 11a8 8 0 1 0-2.3 5.7\"/><path d=\"M20 5v6h-6\"/>",
  "chevron": "<path d=\"m9 6 6 6-6 6\"/>",
  "swipe": "<path d=\"M5 12h14M15 8l4 4-4 4M9 8l-4 4 4 4\"/>"
};
function icon(name, cls = "icon") {
  return `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}
const LOGO_MARK = document.querySelector("header .logo").outerHTML;
// "CollegeCopilot" above each reply, so a long thread is easy to scan.
const aiLabel = () => `<div class="ai-label">${LOGO_MARK}<span>CollegeCopilot</span></div>`;
const isMissing = text => text === "Not reported" || text === "Not available for this year";

// A school's name, linked to its profile page when we know which school it is.
function schoolName(schoolId, name) {
  return schoolId ? `<a class="school-link" href="/school/${schoolId}">${escapeHtml(name)}</a>` : escapeHtml(name);
}

function statTile(label, value) {
  return `<div class="stat-tile">
      <div class="stat-label">${escapeHtml(label)}</div>
      <div class="stat-value${isMissing(value) ? " missing" : ""}">${escapeHtml(value)}</div>
    </div>`;
}

// One or two numbers are set large, like a headline figure; more become a grid of tiles.
function renderStats(block) {
  const tiles = block.items.map(item => statTile(item.label, item.display)).join("");
  const title = block.title
    ? `<h2 class="school-title stats-title">${saveButton(block.school_id, block.title)}${schoolName(block.school_id, block.title)}</h2>`
    : "";
  const n = block.items.length;
  const layout = n <= 2 ? " is-hero" : n <= 4 ? ` cols-${n}` : "";
  return `<section class="answer-block">${title}<div class="stat-grid${layout}">${tiles}</div></section>`;
}

// Ranked bars: one series from zero, the value printed at the end of every bar.
function renderBars(block) {
  const rows = block.items.map((item, i) => {
    const pct = block.max ? Math.max(0, (item.value / block.max) * 100) : 0;
    const tip = `${item.label}: ${item.display}`;
    return `<div class="rank-row" title="${escapeHtml(tip)}">
      <span class="rank-name">${saveButton(item.school_id, item.label)}${schoolName(item.school_id, item.label)}</span>
      <span class="rank-track" aria-hidden="true"><span class="rank-fill" style="width:${pct.toFixed(1)}%;--i:${i}"></span></span>
      <span class="rank-value">${escapeHtml(item.display)}</span>
    </div>`;
  }).join("");
  return `<section class="answer-block" aria-label="${escapeHtml(block.title)} chart">
    <h2 class="block-title">${escapeHtml(block.title)}</h2>
    <div class="rank-bars">${rows}</div>
  </section>`;
}

const scrollHint = columns => columns > 3
  ? `<p class="scroll-hint">${icon("swipe")}Scroll sideways to see every column</p>` : "";

// Side by side: measures down the left, one column per school, the better value marked "Best".
function renderCompare(block) {
  const ids = block.school_ids || [];
  const head = `<tr><th scope="col"><span class="sr-only">Measure</span></th>${block.schools.map((s, i) =>
    `<th scope="col" class="num">${saveButton(ids[i], s)}${schoolName(ids[i], s)}</th>`).join("")}</tr>`;
  let anyBest = false;
  const body = block.rows.map(row => `<tr>
    <th scope="row">${escapeHtml(row.label)}</th>
    ${row.cells.map(cell => {
      anyBest = anyBest || cell.best;
      const cls = ["num", cell.best ? "best" : "", isMissing(cell.display) ? "missing" : ""].join(" ").trim();
      const tag = cell.best ? `<span class="badge positive best-badge">${icon("check")}Best</span>` : "";
      return `<td class="${cls}">${tag}${escapeHtml(cell.display)}</td>`;
    }).join("")}
  </tr>`).join("");
  const legend = anyBest
    ? `<p class="source-note">${icon("check")}<span>&ldquo;Best&rdquo; marks the better value where higher or lower is clearly better.</span></p>`
    : "";
  return `<section class="answer-block">
    ${scrollHint(block.schools.length + 1)}
    <div class="table-scroll compare-scroll"><table class="data-table compare-table sticky-first${block.schools.length <= 2 ? " is-pair" : ""}">
      <caption class="sr-only">${escapeHtml(block.schools.join(" compared with "))}</caption>
      <thead>${head}</thead><tbody>${body}</tbody></table></div>
    ${legend}
  </section>`;
}

function renderTable(block) {
  const head = `<tr>${block.columns.map(c =>
    `<th scope="col" class="${c.numeric ? "num" : ""}"${c.full_label && c.full_label !== c.label ? ` title="${escapeHtml(c.full_label)}"` : ""}>${escapeHtml(c.label)}</th>`).join("")}</tr>`;
  const firstIsSchool = block.first_is_school !== false;
  const body = block.rows.map(row => `<tr class="${row.reference ? "is-reference" : ""} ${row.passed ? "is-passed" : ""}">
    ${row.cells.map((cell, i) => {
      const col = block.columns[i];
      let text = String(cell);
      let tag = "";
      if (row.passed && text.endsWith(" (Passed)")) {  // the server adds this to passed dates
        text = text.slice(0, -" (Passed)".length);
        tag = `<span class="badge">Passed</span>`;
      }
      if (row.reference && i === 0) tag = `<span class="badge accent">Your school</span>`;
      const heart = i === 0 && firstIsSchool ? saveButton(row.school_id, text) : "";
      const shown = i === 0 && firstIsSchool ? schoolName(row.school_id, text) : escapeHtml(text);
      const cls = [col.numeric ? "num" : "", isMissing(text) ? "missing" : "",
        !col.numeric && i > 0 && text.length > 40 ? "wrap" : ""].join(" ").trim();
      return `<td class="${cls}" data-label="${escapeHtml(col.label)}">${heart}${shown}${tag}</td>`;
    }).join("")}
  </tr>`).join("");
  const note = block.note
    ? `<p class="source-note">${icon("info")}<span>${block.cycle ? `${escapeHtml(block.cycle)} deadlines. ` : ""}${escapeHtml(block.note)}.</span></p>`
    : "";
  // Up to 6 columns: on a phone each row becomes a small card (label: value), so nothing scrolls sideways.
  const stack = block.columns.length <= 6;
  const title = block.title
    ? `<h3 class="block-title table-title">${block.title_school_id ? saveButton(block.title_school_id, block.title) : ""}${schoolName(block.title_school_id, block.title)}</h3>` : "";
  return `<section class="answer-block">
    ${title}
    ${stack ? "" : scrollHint(block.columns.length)}
    <div class="table-scroll${stack ? " stack-sm" : ""}"><table class="data-table${block.columns.length > 3 ? " sticky-first" : ""}"><thead>${head}</thead><tbody>${body}</tbody></table></div>
    ${note}
  </section>`;
}

// Application deadlines for one school. The API lists upcoming dates first, then passed ones.
function renderDeadlines(block) {
  let nextMarked = false;
  const rows = block.rows.map(row => {
    const next = !row.passed && !nextMarked && !isMissing(row.date) && row.date !== "Rolling";
    if (next) nextMarked = true;
    const badge = row.passed ? `<span class="badge">Passed</span>` : next ? `<span class="badge primary">Next</span>` : "";
    return `<li class="deadline${row.passed ? " is-passed" : ""}${next ? " is-next" : ""}">
      <span class="deadline-type">${escapeHtml(row.type)}${badge}</span>
      <span class="deadline-date${isMissing(row.date) ? " missing" : ""}">${escapeHtml(row.date)}</span>
    </li>`;
  }).join("");
  const title = block.title ? `<h2 class="school-title">${schoolName(block.school_id, block.title)}</h2>` : "";
  const cycle = block.cycle ? `<span class="badge outline">${icon("calendar", "icon icon-sm")}${escapeHtml(block.cycle)}</span>` : "";
  return `<section class="answer-block">
    <div class="block-head">${title}${cycle}</div>
    <ol class="deadline-list" aria-label="Application deadlines${block.cycle ? `, ${escapeHtml(block.cycle)}` : ""}">${rows}</ol>
    <div class="deadline-foot">
      ${block.note ? `<p class="source-note">${icon("info")}<span>${escapeHtml(block.note)}.</span></p>` : "<span></span>"}
      ${saveButton(block.school_id, block.title, true)}
    </div>
  </section>`;
}

const RENDERERS = { stats: renderStats, bars: renderBars, compare: renderCompare, table: renderTable,
  deadlines: renderDeadlines };

function renderAnswer(data) {
  // With a bar chart, the matching table (extra columns) waits behind "Show the full table".
  const hasBars = (data.blocks || []).some(b => b.type === "bars");
  const blocks = (data.blocks || []).map(b => {
    const html = (RENDERERS[b.type] || (() => ""))(b);
    if (!(hasBars && b.type === "table")) return html;
    return `<details class="more-data"><summary>${icon("chevron")}<span>Show the full table</span>
      <span class="more-count">${b.rows.length} ${b.rows.length === 1 ? "result" : "results"} · ${b.columns.length} columns</span></summary>${html}</details>`;
  }).join("");
  const links = (data.source_links || []).filter(l => /^https?:\/\//.test(l.url || ""));
  const source = (data.source
    ? `<p class="source-note">${icon("database")}<span>Source: ${escapeHtml(data.source)}</span></p>` : "")
    + (links.length
      ? `<p class="source-note source-links">${icon("external")}<span>Official sources: ${links.map(l =>
        `<a href="${escapeHtml(l.url)}" target="_blank" rel="noopener">${escapeHtml(l.label)}<span class="sr-only"> (opens in a new tab)</span></a>`).join(" · ")}</span></p>`
      : "");
  const hasSchools = blocks.includes("save-btn");
  const hint = hasSchools && authReady
    ? `<p class="sign-in-hint">${icon("heart", "icon icon-sm")}<span><button type="button" class="link-btn" data-auth="signin">Sign in</button> to save schools to your list</span></p>`
    : "";
  const notes = (data.notes || []).length
    ? `<div class="answer-notes">${data.notes.map(n => `<p class="callout note">${icon("info")}<span>${escapeHtml(n)}</span></p>`).join("")}</div>`
    : "";
  return `<article class="surface-card answer-card" aria-label="Answer">
    <p class="summary">${escapeHtml(data.response)}</p>
    ${notes}
    ${blocks}
    ${hint}
    <div class="answer-foot">
      <div class="answer-meta">
        ${source}
        <p class="answer-disclaimer">AI-written summary of public data. Check important details with each school.</p>
      </div>
      ${feedbackButtons(data.log_id, data.vote_token)}
    </div>
    ${window.decidePrompt ? decidePrompt(data.log_id, data.vote_token) : ""}
  </article>`;
}

// "Can't answer": what we do know about the school, and questions we can answer.
function renderFallback(fallback) {
  const s = fallback.school;
  let school = "";
  if (s) {
    const st = s.stats;
    const pct = v => (v == null ? "Not reported" : `${(Number(v) * 100).toFixed(1)}%`);
    const money = v => (v == null ? "Not reported" : `$${Math.round(Number(v)).toLocaleString("en-US")}`);
    const tiles = [["Graduation rate", pct(st.graduation_rate)], ["Acceptance rate", pct(st.acceptance_rate)],
      ["Average net price", money(st.net_price)], ["Median earnings", money(st.median_earnings)]]
      .map(([label, value]) => statTile(label, value)).join("");
    const place = [[s.city, s.state].filter(Boolean).join(", "), s.type].filter(Boolean).join(" · ");
    school = `<div class="fallback-school">
      <div class="fallback-head">
        <h2 class="school-title stats-title">${saveButton(s.id, s.name)}${schoolName(s.id, s.name)}</h2>
        ${place ? `<p class="place">${escapeHtml(place)}</p>` : ""}
      </div>
      <div class="stat-grid cols-4">${tiles}</div>
      <div class="fallback-links">
        <a class="btn btn-secondary btn-sm" href="${escapeHtml(s.url)}">Full profile ${icon("arrow")}</a>
        ${s.website ? `<a class="btn btn-ghost btn-sm" href="${escapeHtml(s.website)}" target="_blank" rel="noopener">Official website ${icon("external")}<span class="sr-only"> (opens in a new tab)</span></a>` : ""}
      </div>
    </div>`;
  }
  const suggestions = fallback.suggestions.map(q =>
    `<button type="button" class="suggestion chip">${escapeHtml(q)}</button>`).join("");
  return `<div class="surface-card fallback-card">${school}
    <div class="answer-block"><h2 class="block-title">Questions I can answer</h2><div class="suggestions">${suggestions}</div></div></div>`;
}

// Questions left today: "7 of 10 free questions left today · Upgrade". Paid plans see it only near the limit.
let resetsAt = null;  // the next daily reset (midnight Eastern), from the server
function updateUsage(used, limit, planName) {
  const line = document.getElementById("usage-line");
  const paid = planName === "pro" || planName === "professional" || (!planName && isPro());
  const left = Math.max(0, (limit || 0) - used);
  if (!limit || (paid && left > 3)) { line.hidden = true; return; }
  line.hidden = false;
  if (paid) {
    line.textContent = `${left} of ${limit} questions left today (fair-use limit)`;
  } else if (planName === "visitor") {
    line.innerHTML = `${left} of ${limit} questions left today ·
      <button type="button" class="link-btn" data-auth="signup">Create a free account for more</button>`;
  } else {
    line.innerHTML = proComingSoon()
      ? `${left} of ${limit} free questions left today · ${notifyButtonHtml("pro", "link-btn")}`
      : `${left} of ${limit} free questions left today ·
      <a href="/pricing">See Pro: up to ${plan.plans?.pro?.daily_questions || 60} a day</a>`;
  }
  line.classList.toggle("empty", left === 0);
}

// Daily limits reset at midnight U.S. Eastern; say when that is in the user's own time zone.
function limitResetTime() {
  let reset = resetsAt ? new Date(resetsAt) : null;
  if (!reset || isNaN(reset)) {  // fallback: about midnight Eastern
    reset = new Date();
    reset.setUTCHours(29, 0, 0, 0);
    if (reset - Date.now() > 86400000) reset.setUTCDate(reset.getUTCDate() - 1);
  }
  const time = reset.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return reset.toDateString() === new Date().toDateString() ? `today at ${time}` : `tomorrow at ${time}`;
}

function renderLimit(data) {
  resetsAt = data.usage?.resets_at || resetsAt;
  const reason = data.usage?.reason;
  if (reason === "burst" || reason === "paused") {  // site-wide or too fast: nothing to upgrade
    return `<div class="surface-card limit-card">
      <span class="icon-tile accent limit-icon" aria-hidden="true">${icon("hourglass", "icon icon-lg")}</span>
      <h2 class="title-2">${reason === "burst" ? "One moment, please" : "AI answers are paused for now"}</h2>
      <p>${escapeHtml(data.response)}</p>
      <p class="limit-still">You can still <a href="/lists">build a school list</a>, <a href="/compare">compare schools</a> and browse school profiles.</p>
    </div>`;
  }
  const usagePlan = data.usage?.plan;
  if (usagePlan === "pro" || usagePlan === "professional" || data.usage?.reason === "monthly") {
    return `<div class="surface-card limit-card">
      <span class="icon-tile accent limit-icon" aria-hidden="true">${icon("moon", "icon icon-lg")}</span>
      <h2 class="title-2">${data.usage?.reason === "monthly" ? "That's this month's questions" : "That's today's questions"}</h2>
      <p>${escapeHtml(data.response)}</p>
      <p class="limit-still">Still available right now, no questions needed:
        <a href="/lists">build a school list</a>, <a href="/compare">compare schools</a> and browse school profiles.</p>
      ${usagePlan === "free" && !proComingSoon() ? `<div class="limit-actions"><a class="upgrade-cta" href="/pricing">See Pro</a></div>` : ""}
    </div>`;
  }
  if (data.usage?.reason === "busy") {  // a site-wide pool is full, not this person's own limit
    return `<div class="surface-card limit-card">
      <span class="icon-tile accent limit-icon" aria-hidden="true">${icon("hourglass", "icon icon-lg")}</span>
      <h2 class="title-2">${session ? "Free questions are paused for today" : "Sign in to keep asking"}</h2>
      <p>${escapeHtml(data.response)}</p>
      <p class="limit-still">This isn't about anything you did. You can still
        ${session ? `<a href="/lists">build a school list</a>, ` : ""}<a href="/compare">compare schools</a> and browse school profiles.</p>
      ${session ? "" : `<div class="limit-actions"><button type="button" class="upgrade-cta btn-block" data-auth="signup">Create a free account</button></div>`}
      <p class="plan-hint">Free questions come back ${limitResetTime()}.</p>
    </div>`;
  }
  const limit = data.usage?.limit || plan.plans?.free?.daily_questions;
  if (usagePlan === "visitor") {  // signed out: a free account is the next step
    return `<div class="surface-card limit-card">
      <span class="icon-tile accent limit-icon" aria-hidden="true">${icon("moon", "icon icon-lg")}</span>
      <h2 class="title-2">Keep going with a free account</h2>
      <p>${escapeHtml(data.response)}</p>
      <div class="limit-actions"><button type="button" class="upgrade-cta btn-block" data-auth="signup">Create a free account</button></div>
      <p class="plan-hint">Free accounts get ${plan.plans?.free?.daily_questions || 10} questions a day. Visitor questions come back ${limitResetTime()}.</p>
    </div>`;
  }
  const signup = session ? "" : `<button type="button" class="link-btn" data-auth="signup">Create a free account</button> to save schools and build school lists. `;
  const price = proPriceText();
  return `<div class="surface-card limit-card">
    <span class="icon-tile accent limit-icon" aria-hidden="true">${icon("moon", "icon icon-lg")}</span>
    <h2 class="title-2">That's today's free questions</h2>
    <p>${limit ? `The Free plan includes ${limit} AI questions a day (${plan.plans?.free?.monthly_questions || 150} a month), and you've used today's.` : escapeHtml(data.response)}
      They come back <b>${limitResetTime()}</b>.</p>
    <p class="limit-still">Still free right now, no questions needed:
      <a href="/lists">build a school list</a>${session ? "" : " (with a free account)"}, <a href="/compare">compare schools</a> and browse school profiles.</p>
    ${planCompareTable()}
    <div class="limit-actions">
      ${proComingSoon()
        ? notifyButtonHtml("pro")
        : `<a class="upgrade-cta" href="/pricing">${price ? `See Pro: ${price}` : "See what Pro includes"}</a>`}
    </div>
    <p class="plan-hint">${signup}${proComingSoon() ? "Paid plans aren't open yet. Everything on the Free plan keeps working." : "Free stays free. Pro is optional and you can cancel any time."}</p>
  </div>`;
}

// Free vs Pro, from /api/subscription (null means unlimited).
function planCompareTable() {
  const free = plan.plans?.free;
  const pro = plan.plans?.pro;
  if (!free || !pro) return "";
  const show = (v, unit = "") => (v == null ? "Unlimited" : `${v}${unit}`);
  const rows = [
    ["AI questions", show(free.daily_questions, " a day"), show(pro.daily_questions, " a day")],
    ["AI questions per month", show(free.monthly_questions), show(pro.monthly_questions)],
    ["Saved schools", show(free.saved_schools), show(pro.saved_schools)],
    ["Compare side by side", show(free.compare_schools, " schools"), show(pro.compare_schools, " schools")],
    ["School list (per group)", show(free.school_list_per_category), `Up to ${show(pro.school_list_per_category)}`],
  ];
  return `<div class="table-scroll plan-table"><table class="data-table">
    <caption class="sr-only">What Free and Pro include</caption>
    <thead><tr><th scope="col">Feature</th><th scope="col">Free</th><th scope="col">Pro <span class="pro-badge">PRO</span></th></tr></thead>
    <tbody>${rows.map(([label, f, p]) => `<tr><th scope="row">${label}</th><td>${f}</td><td class="pro-col">${p}</td></tr>`).join("")}</tbody>
  </table></div>`;
}

// Crisis resources for messages about self-harm or not being safe (kind "support").
function renderSupport(data) {
  return `<div class="surface-card support-card" role="note">
    <div class="support-head"><span class="icon-tile" aria-hidden="true">${icon("heart", "icon icon-lg")}</span><h2 class="title-3">You're not alone</h2></div>
    <p>${escapeHtml(data.response)}</p>
    <ul class="support-list">
      <li><span class="support-what"><b>988 Suicide and Crisis Lifeline</b><span>Call or text 988 (US, free, 24/7)</span></span>
        <span class="support-actions"><a class="btn btn-secondary btn-sm" href="tel:988">Call 988</a><a class="btn btn-secondary btn-sm" href="sms:988">Text 988</a></span></li>
      <li><span class="support-what"><b>Crisis Text Line</b><span>Text HOME to 741741</span></span>
        <span class="support-actions"><a class="btn btn-secondary btn-sm" href="sms:741741?&body=HOME">Text 741741</a></span></li>
      <li><span class="support-what"><b>Emergency</b><span>If you are in danger right now</span></span>
        <span class="support-actions"><a class="btn btn-secondary btn-sm" href="tel:911">Call 911</a></span></li>
    </ul>
  </div>`;
}

function feedbackButtons(logId, voteToken) {
  if (!logId || !voteToken) return "";
  return `<div class="feedback" data-log-id="${logId}" data-vote-token="${escapeHtml(voteToken)}">
    <span>Was this helpful?</span>
    <button type="button" data-rating="up" aria-label="Helpful" title="Helpful">${icon("thumbUp")}</button>
    <button type="button" data-rating="down" aria-label="Not helpful" title="Not helpful">${icon("thumbDown")}</button>
  </div>`;
}

async function sendFeedback(button) {
  const box = button.closest(".feedback");
  box.querySelectorAll("button").forEach(b => { b.disabled = true; });
  try {
    const res = await fetch("/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ log_id: Number(box.dataset.logId), rating: button.dataset.rating,
                             vote_token: box.dataset.voteToken }),
    });
    if (!res.ok) throw new Error();
    box.innerHTML = `<span class="thanks" role="status">${icon("check", "icon icon-sm")}Thanks for your feedback</span>`;
  } catch {
    box.querySelectorAll("button").forEach(b => { b.disabled = false; });
    showToast("Couldn't send feedback. Please try again.");
  }
}

function calmMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function scrollToBottom(smooth = true) {
  chat.scrollTo({ top: chat.scrollHeight, behavior: smooth && !calmMotion() ? "smooth" : "instant" });
}

// A long answer scrolls to its question instead of jumping past the summary.
function revealMessage(wrap) {
  if (wrap.classList.contains("user") || wrap.offsetHeight < chat.clientHeight * 0.7) { scrollToBottom(); return; }
  const prev = wrap.previousElementSibling;
  const anchor = prev?.classList.contains("user") ? prev : wrap;
  chat.scrollTo({ top: Math.max(0, anchor.offsetTop - 16), behavior: calmMotion() ? "instant" : "smooth" });
}

function addMessage(className, html) {
  emptyState?.remove();
  const wrap = document.createElement("div");
  wrap.className = `message ${className}`;
  wrap.innerHTML = className === "user" ? html : aiLabel() + html;
  messages.appendChild(wrap);
  requestAnimationFrame(() => revealMessage(wrap));
  return wrap;
}

const LOADING_STEPS = [
  "Understanding your question…",
  "Searching college data…",
  "Crunching the numbers…",
  "Writing a summary…",
];
let loadingTimer = null;

function showLoading() {
  const el = addMessage("loading", `
    <div class="loading-bubble" role="status">
      <span class="dots" aria-hidden="true"><span></span><span></span><span></span></span>
      <span class="loading-status">${LOADING_STEPS[0]}</span>
    </div>
    <div class="surface-card skeleton-card" aria-hidden="true">
      <span class="skeleton-block w-90"></span>
      <span class="skeleton-block w-60"></span>
      <div class="skeleton-tiles"><span class="skeleton-block"></span><span class="skeleton-block"></span><span class="skeleton-block"></span></div>
      <span class="skeleton-block w-40"></span>
    </div>`);
  el.id = "loading-msg";
  const status = el.querySelector(".loading-status");
  let step = 0;
  loadingTimer = setInterval(() => {
    if (step >= LOADING_STEPS.length - 1) return;
    step += 1;
    status.style.opacity = 0;
    setTimeout(() => { status.textContent = LOADING_STEPS[step]; status.style.opacity = 1; }, 200);
  }, 2500);
}

function removeLoading() {
  clearInterval(loadingTimer);
  document.getElementById("loading-msg")?.remove();
}

// Short announcements for screen readers ("Answer ready"); the chat area itself is not a live region.
function announce(text) {
  const status = document.getElementById("sr-status");
  status.textContent = "";
  setTimeout(() => { status.textContent = text; }, 50);
}

// retryQuestion: adds a "Try again" button that sends the same question again.
function showError(message, retryQuestion) {
  removeLoading();
  const retry = retryQuestion
    ? `<div class="error-actions"><button type="button" class="suggestion chip" data-question="${escapeHtml(retryQuestion)}">${icon("refresh")}Try again</button></div>`
    : "";
  addMessage("ai", `<div class="callout danger error-callout">${icon("alert")}<span>${escapeHtml(message)}</span></div>${retry}`);
  announce(message);
}

// Plain-language text for a failed /ask call; never shows raw error data.
function friendlyError(status, detail, question) {
  if (status === 422 && question.length > 500) return "Please shorten your question to 500 characters or fewer.";
  if (status === 429) return "You're going a little fast. Wait a moment and try again.";
  if (status >= 500) return "We couldn't get an answer just now. Please try again in a moment.";
  if (typeof detail === "string" && detail && status !== 422) return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  return "We couldn't get an answer. Please try again.";
}

let busy = false;
// This chat's recent questions with short summaries of their answers, so follow-ups work.
const HISTORY_TURNS = 3;
let chatHistory = [];

function rememberTurn(question, data) {
  if (!data.memory) return;
  chatHistory = [...chatHistory, { question, answer: data.memory }].slice(-HISTORY_TURNS);
}

function quickReplies(data) {
  if (!(data.quick_replies || []).length) return "";
  return `<div class="suggestions quick-replies">${data.quick_replies.map(r =>
    `<button type="button" class="suggestion chip" data-question="${escapeHtml(r.question)}">${escapeHtml(r.label)}</button>`
  ).join("")}</div>`;
}

// After a failed send, put a typed question back in the box so it isn't lost.
function restoreQuestion(question, text) {
  if (text != null || questionInput.value) return;
  questionInput.value = question;
  updateCharCount();
}

function updateCharCount() {
  const counter = document.getElementById("char-count");
  const length = questionInput.value.length;
  counter.hidden = length <= 400;
  counter.textContent = `${length}/500 characters`;
  counter.classList.toggle("full", length >= 500);
}

async function sendQuestion(text) {
  const question = (text ?? questionInput.value).trim();
  if (busy) return;
  if (!question) { questionInput.focus(); return; }

  busy = true;
  if (location.hash === "#saved") location.hash = "";
  newChatBtn.hidden = false;
  addMessage("user", `<div class="bubble">${escapeHtml(question)}</div>`);
  questionInput.value = "";
  questionInput.style.height = "auto";
  updateCharCount();
  sendBtn.disabled = true;
  showLoading();

  try {
    const send = () => {
      const pass = !session && window.humanCheck ? window.humanCheck.storedPass() : null;
      return fetch(API_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(session ? { Authorization: `Bearer ${session.access_token}` } : {}),
          ...(pass ? { "X-Human-Pass": pass } : {}),
        },
        body: JSON.stringify({ question, history: chatHistory }),
      });
    };
    let res = await send();
    let data = await res.json().catch(() => ({}));
    // Signed-out visitors confirm once that they're a person (only when the bot check is on).
    if (res.status === 403 && data.detail === "verify_human" && window.humanCheck) {
      window.humanCheck.clear();
      try {
        await window.humanCheck.getPass();
      } catch (err) {
        removeLoading();
        showError(err.message === "cancelled" ? "Please complete the quick check to ask a question, or sign in."
          : (err.message || "The check didn't work. Please try again."), question);
        restoreQuestion(question, text);
        return;
      }
      res = await send();
      data = await res.json().catch(() => ({}));
    }
    removeLoading();

    if (!res.ok) {
      const tooLong = res.status === 422 && question.length > 500;
      showError(friendlyError(res.status, data.detail, question), tooLong ? null : question);
      restoreQuestion(question, text);
      return;
    }

    if (data.usage) updateUsage(data.usage.used, data.usage.limit, data.usage.plan);
    rememberTurn(question, data);
    if (data.kind === "limit") {
      addMessage("answer", renderLimit(data));
    } else if (data.kind === "support") {
      addMessage("answer", renderSupport(data));
    } else if (data.kind === "result") {
      addMessage("answer", renderAnswer(data));
    } else {
      const extra = (data.fallback ? renderFallback(data.fallback) : "") + (/^\/(?!\/)/.test(data.link?.url || "")
        ? `<p class="answer-link"><a class="btn btn-primary btn-sm" href="${escapeHtml(data.link.url)}">${escapeHtml(data.link.label || "Open")}</a></p>` : "");
      addMessage(extra ? "answer" : "ai",
        `<div class="bubble">${escapeHtml(data.response)}</div>${quickReplies(data)}${extra}${feedbackButtons(data.log_id, data.vote_token)}`);
    }
    announce("Answer ready");
  } catch {
    showError("We couldn't connect. Check your internet connection and try again.", question);
    restoreQuestion(question, text);
  } finally {
    busy = false;
    sendBtn.disabled = false;
    // Refocusing on phones would pop the keyboard over the answer.
    if (window.matchMedia("(hover: hover)").matches) questionInput.focus();
  }
}

// ---------- My Saved Schools ----------

function renderNote(note) {
  return `<div class="note" data-note-id="${note.id}">
    <div class="note-text">${escapeHtml(note.note_text)}</div>
    <div class="note-meta">
      <span>${fmt.date(note.created_at)}</span>
      <button type="button" class="link-btn" data-action="edit-note">Edit</button>
      <button type="button" class="link-btn danger" data-action="delete-note">Delete</button>
    </div>
  </div>`;
}

function renderSavedCard(school) {
  const chips = [
    ["Acceptance rate", fmt.pct(school.admission_rate)],
    ["Average net price", fmt.money(school.cost_avg_net_price)],
    ["Graduation rate", fmt.pct(school.completion_rate)],
    ["Median earnings", fmt.money(school.earnings_median_10yr)],
    ["Students", fmt.int(school.student_size)],
  ].map(([label, value]) => statTile(label, value)).join("");
  const place = [school.city, school.state].filter(Boolean).join(", ");
  return `<article class="surface-card saved-card" data-school-id="${school.school_id}">
    <div class="saved-card-head">
      <div>
        <h3 class="title-3"><a class="school-link" href="/school/${school.school_id}">${escapeHtml(school.name || `School ${school.school_id}`)}</a></h3>
        <div class="place">${escapeHtml(place)}</div>
      </div>
      <button type="button" class="btn btn-secondary btn-sm remove-btn" data-action="remove">${icon("heart")}Remove</button>
    </div>
    <div class="stat-grid">${chips}</div>
    ${isPro()
      ? `<details class="checklist" data-school-id="${school.school_id}">
           <summary>Application checklist <span class="progress"></span></summary>
           <div class="checklist-body"><p class="place">Loading…</p></div>
         </details>`
      : `<div class="locked-feature"><span class="lock">${icon("lock", "icon icon-sm")}</span><span><b>Application checklist</b> for this school</span>
           <button type="button" class="link-btn" data-action="upgrade">Upgrade to Pro</button></div>`}
    <div class="notes">
      <h4 class="block-title notes-title">My notes</h4>
      ${school.notes.map(renderNote).join("")}
      <form class="note-form" data-action="add-note">
        <textarea class="textarea" placeholder="Add a note, e.g. visit in April, ask about scholarships…" aria-label="New note" maxlength="5000"></textarea>
        <button type="submit" class="btn btn-secondary btn-sm">Add note</button>
      </form>
    </div>
  </article>`;
}

async function showSaved() {
  if (!session) {
    openAuth("signin", "Sign in to see your saved schools.");
    location.hash = "";
    return;
  }
  messages.hidden = true;
  savedView.hidden = false;
  document.body.classList.add("saved-page");
  setPageTitle(true);
  newChatBtn.hidden = true;
  savedView.innerHTML = `<div class="saved-head"><div><h2 class="title-1" id="saved-title" tabindex="-1">My Schools</h2>
      <p>Saved schools, your notes and application steps.</p></div>
    <div class="saved-actions"><a class="btn btn-secondary btn-sm" href="/compare">${icon("scale")}Compare schools</a>
    <button type="button" class="btn btn-ghost btn-sm" data-action="back">${icon("back")}Back to questions</button></div></div>
    <div class="loading-bubble" role="status"><span class="dots" aria-hidden="true"><span></span><span></span><span></span></span> Loading your schools…</div>`;
  chat.scrollTo({ top: 0 });
  try {
    const { favorites: list } = await api("/me/favorites");
    favorites.clear();
    list.forEach(s => favorites.add(s.school_id));
    refreshHearts();
    const body = list.length
      ? list.map(renderSavedCard).join("")
      : `<div class="empty-panel"><span class="icon-tile" aria-hidden="true">${icon("heart", "icon icon-lg")}</span><h3>No saved schools yet</h3>
        <p>Tap the heart next to any school in an answer to save it here.</p>
        <button type="button" class="btn btn-primary" data-action="back">Ask a question</button></div>`;
    const limit = plan.limits?.saved_schools;
    const lock = isPro() ? "" : icon("lock");
    const tools = `<div class="pro-tools">
        ${limit ? `<span class="plan-hint">${list.length} of ${limit} saved on Free · <a href="/pricing" data-upgrade>Save unlimited with Pro</a></span>`
                : `<span class="plan-hint"><span class="pro-badge">PRO</span> Unlimited saved schools</span>`}
        <div class="tool-with-help">
          <button type="button" class="btn btn-secondary btn-sm" data-action="ics">${lock || icon("calendar")}Deadline calendar</button>
          <span class="tool-help">Export deadlines to your calendar app</span>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" data-action="csv">${lock || icon("download")}Export CSV</button>
      </div>`;
    const report = list.length ? `<div class="saved-health" id="saved-health" aria-live="polite"></div>
      <div class="surface-card share-bar"><p><b>Share with your family or counselor.</b> One click makes a printable report
        with costs, deadlines, the health check and a source for every number. The private link expires in 30 days.</p>
        <button type="button" class="btn btn-primary btn-sm" data-action="share-report">Share family report</button></div>
      <div class="shared-links-box" id="shared-links" hidden></div>` : "";
    savedView.innerHTML = savedView.querySelector(".saved-head").outerHTML + tools + report + body;
    document.getElementById("saved-title")?.focus({ preventScroll: true });
    if (list.length) { loadSavedHealth(); window.renderSharedLinks?.(document.getElementById("shared-links")); }
  } catch (err) {
    if (err.message !== "signed out") savedView.querySelector(".loading-bubble").textContent = err.message;
  }
}

// The list health check for saved schools, priced with the saved profile (GET /me/list-health).
async function loadSavedHealth() {
  const box = document.getElementById("saved-health");
  if (!box || !window.renderHealthCheck) return;
  box.innerHTML = '<div class="skeleton-block" style="height:96px" aria-hidden="true"></div>';
  try {
    const data = await api("/me/list-health");
    const hint = data.profile_used && !data.profile_used.budget
      ? '<p class="health-skipped">Add your budget and family income in your profile (on any school page) to check costs too.</p>' : "";
    box.innerHTML = renderHealthCheck(data.health, { title: "Health check for your schools" }) + hint;
  } catch {
    box.innerHTML = "";
  }
}
window.onReportsChanged = () => window.renderSharedLinks?.(document.getElementById("shared-links"));

// The document title and the page's h1 follow the view (My Schools or questions), for tabs and screen readers.
const CHAT_TITLE = document.title;
function setPageTitle(saved) {
  document.title = saved ? "My Schools · CollegeCopilot" : CHAT_TITLE;
  const h1 = document.querySelector("#chat > h1");
  if (h1) h1.textContent = saved ? "My Schools" : "Ask CollegeCopilot";
}

function showChat() {
  messages.hidden = false;
  savedView.hidden = true;
  document.body.classList.remove("saved-page");
  setPageTitle(false);
  newChatBtn.hidden = !messages.querySelector(".message");
}

function route() {
  if (location.hash === "#saved") showSaved();
  else showChat();
}

// ---------- Application checklists (Pro) ----------

function renderChecklist(details, items) {
  const done = items.filter(i => i.done).length;
  details.querySelector(".progress").textContent = `${done}/${items.length} done`;
  details.querySelector(".checklist-body").innerHTML = `<ul class="check-items">
      ${items.map(i => `<li data-item-id="${i.id}" class="${i.done ? "done" : ""}">
        <label><input type="checkbox" class="check-item" ${i.done ? "checked" : ""}>
          <span>${escapeHtml(i.item_text)}</span></label>
        <button type="button" class="link-btn" data-action="delete-item" aria-label="Delete item">×</button>
      </li>`).join("")}
    </ul>
    <form class="note-form" data-action="add-item">
      <textarea class="textarea" placeholder="Add a step, e.g. schedule an interview" aria-label="New checklist item" maxlength="300"></textarea>
      <button type="submit" class="btn btn-secondary btn-sm">Add</button>
    </form>`;
}

async function loadChecklist(details) {
  try {
    const { items } = await api(`/me/checklist/${details.dataset.schoolId}`);
    renderChecklist(details, items);
  } catch (err) { handleError(err); }
}

savedView.addEventListener("toggle", event => {
  if (event.target.matches?.("details.checklist") && event.target.open) loadChecklist(event.target);
}, true);

savedView.addEventListener("change", async event => {
  if (!event.target.matches(".check-item")) return;
  const li = event.target.closest("li");
  try {
    await api(`/me/checklist/items/${li.dataset.itemId}`, { method: "PUT", body: JSON.stringify({ done: event.target.checked }) });
    loadChecklist(event.target.closest("details"));
  } catch (err) { event.target.checked = !event.target.checked; handleError(err); }
});

async function handleSavedClick(event) {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  if (button.dataset.action === "upgrade") { showUpgrade("Track every application step with checklists on Pro."); return; }
  if (button.dataset.action === "ics") { downloadFile("/me/deadlines.ics", "college-deadlines.ics"); return; }
  if (button.dataset.action === "csv") { downloadFile("/me/favorites.csv", "my-college-list.csv"); return; }
  if (button.dataset.action === "share-report") { window.shareReport?.({ source: "saved" }, button); return; }
  if (button.dataset.action === "delete-item") {
    const li = button.closest("li");
    try {
      await api(`/me/checklist/items/${li.dataset.itemId}`, { method: "DELETE" });
      loadChecklist(button.closest("details"));
    } catch (err) { handleError(err); }
    return;
  }
  const card = button.closest(".saved-card");
  const noteEl = button.closest(".note");
  const action = button.dataset.action;
  try {
    if (action === "back") {
      location.hash = "";
    } else if (action === "remove") {
      const name = card.querySelector("h3")?.textContent.trim() || "this school";
      if (!await confirmDialog({ title: `Remove ${name} from My Schools?`, message: "You can save it again any time.", confirmLabel: "Remove", danger: true })) return;
      const id = Number(card.dataset.schoolId);
      await api(`/me/favorites/${id}`, { method: "DELETE" });
      favorites.delete(id);
      refreshHearts();
      card.remove();
      if (!savedView.querySelector(".saved-card")) showSaved();
    } else if (action === "edit-note") {
      const text = noteEl.querySelector(".note-text").textContent;
      noteEl.innerHTML = `<textarea class="textarea" aria-label="Edit note" maxlength="5000">${escapeHtml(text)}</textarea>
        <div class="note-edit-actions"><button type="button" class="btn btn-primary btn-sm" data-action="save-note">Save</button>
        <button type="button" class="btn btn-ghost btn-sm" data-action="cancel-note">Cancel</button></div>`;
      noteEl.dataset.original = text;
      noteEl.querySelector("textarea").focus();
    } else if (action === "save-note") {
      const text = noteEl.querySelector("textarea").value.trim();
      if (!text) { showToast("Write something before saving the note."); return; }
      const note = await api(`/me/notes/${noteEl.dataset.noteId}`, {
        method: "PUT", body: JSON.stringify({ note_text: text }),
      });
      noteEl.outerHTML = renderNote(note);
    } else if (action === "cancel-note") {
      showSaved();
    } else if (action === "delete-note") {
      if (!await confirmDialog({ title: "Delete this note?", message: "This can't be undone.", confirmLabel: "Delete note", danger: true })) return;
      await api(`/me/notes/${noteEl.dataset.noteId}`, { method: "DELETE" });
      noteEl.remove();
    }
  } catch (err) {
    if (err.message !== "signed out") showToast(err.message);
  }
}

async function handleAddNote(event) {
  const itemForm = event.target.closest("form[data-action='add-item']");
  if (itemForm) {
    event.preventDefault();
    const text = itemForm.querySelector("textarea").value.trim();
    if (!text) return;
    const details = itemForm.closest("details");
    try {
      await api(`/me/checklist/${details.dataset.schoolId}`, { method: "POST", body: JSON.stringify({ item_text: text }) });
      loadChecklist(details);
    } catch (err) { handleError(err); }
    return;
  }
  const form = event.target.closest("form[data-action='add-note']");
  if (!form) return;
  event.preventDefault();
  const textarea = form.querySelector("textarea");
  const text = textarea.value.trim();
  if (!text) { textarea.focus(); return; }
  const id = form.closest(".saved-card").dataset.schoolId;
  try {
    const note = await api(`/me/favorites/${id}/notes`, { method: "POST", body: JSON.stringify({ note_text: text }) });
    form.insertAdjacentHTML("beforebegin", renderNote(note));
    textarea.value = "";
  } catch (err) {
    if (err.message !== "signed out") showToast(err.message);
  }
}

savedView.addEventListener("click", handleSavedClick);
savedView.addEventListener("submit", handleAddNote);
messages.addEventListener("click", event => {
  const heart = event.target.closest(".save-btn");
  if (heart) toggleSave(Number(heart.dataset.schoolId));
  const vote = event.target.closest(".feedback button[data-rating]");
  if (vote) sendFeedback(vote);
  const suggestion = event.target.closest(".suggestion");
  if (suggestion) sendQuestion(suggestion.dataset.question || suggestion.textContent);
});
window.addEventListener("hashchange", route);
window.onSavedClick = showSaved;
window.onAuthChanged = () => {
  if (!session && location.hash === "#saved") location.hash = "";
  route();
};
window.onPlanChanged = p => {
  resetsAt = p.questions_reset_at || resetsAt;
  updateUsage(p.questions_today || 0, p.limits?.daily_questions, p.signed_in ? p.plan : "visitor");
};

sendBtn.addEventListener("click", () => sendQuestion());

document.getElementById("examples").addEventListener("click", event => {
  const btn = event.target.closest("button");
  if (btn) sendQuestion(btn.querySelector(".example-text").textContent);
});

// ---------- First visit: who is this for? (kept on this device only) ----------

const ROLE_KEY = "cc-role";
const ROLES = {
  student: {
    noun: "students",
    title: "Find colleges that fit <span>you</span>",
    text: "Ask about admissions, costs, majors and careers. Every number comes from official public data.",
    examples: [
      ["target", "What SAT scores do students admitted to University of Michigan have?"],
      ["briefcase", "What jobs can a computer science major get?"],
      ["chart", "Top 10 universities in California by graduation rate"],
      ["search", "Schools like University of Michigan"],
      ["pencil", "Test-optional colleges in Ohio"],
      ["shield", "Show me campus crime at UC Berkeley"],
    ],
  },
  parent: {
    noun: "parents",
    title: "Understand cost and outcomes, <span>with real data</span>",
    text: "See what families actually pay after grants, how many students graduate and what they earn later.",
    examples: [
      ["tag", "Which public universities in Virginia have the lowest net price?"],
      ["scale", "Compare Harvard and Yale on cost and outcomes"],
      ["cap", "What is the graduation rate at UCLA?"],
      ["trend", "Which colleges have the highest economic mobility?"],
      ["shield", "Show me campus crime at UC Berkeley"],
      ["briefcase", "Median earnings 10 years after enrolling at Ohio State"],
    ],
  },
  counselor: {
    noun: "counselors",
    title: "Fast answers for every student, <span>backed by public data</span>",
    text: "Look up admissions, net price and outcomes in seconds, and build balanced lists for each student.",
    examples: [
      ["pencil", "Test-optional colleges in Texas with graduation rate above 60%"],
      ["trend", "Which colleges have the highest economic mobility?"],
      ["scale", "Compare UCLA and UC Berkeley on cost and outcomes"],
      ["target", "What SAT scores do students admitted to University of Michigan have?"],
      ["tag", "Which public universities in Virginia have the lowest net price?"],
      ["search", "Schools like Purdue University"],
    ],
  },
};
const DEFAULT_WELCOME = {
  title: document.getElementById("welcome-title").innerHTML,
  text: document.getElementById("welcome-text").textContent,
  examples: document.getElementById("examples").innerHTML,
};

function exampleButton(key, question) {
  return `<button type="button" class="example surface-card interactive"><span class="icon-tile" aria-hidden="true">${icon(key)}</span><span class="example-text">${escapeHtml(question)}</span></button>`;
}

function storedRole() {
  try { return localStorage.getItem(ROLE_KEY); } catch { return "skip"; }  // storage blocked: don't ask every time
}

function renderWelcome() {
  const role = storedRole();
  const info = ROLES[role];
  document.getElementById("onboarding").hidden = Boolean(role);
  document.getElementById("welcome-title").innerHTML = info ? info.title : DEFAULT_WELCOME.title;
  document.getElementById("welcome-text").textContent = info ? info.text : DEFAULT_WELCOME.text;
  document.getElementById("examples").innerHTML = info
    ? info.examples.map(([key, q]) => exampleButton(key, q)).join("")
    : DEFAULT_WELCOME.examples;
  const line = document.getElementById("role-line");
  line.hidden = !role;
  line.innerHTML = info
    ? `Suggestions for ${info.noun}. <button type="button" class="link-btn" id="change-role">Change</button>`
    : `<button type="button" class="link-btn" id="change-role">Tailor these suggestions</button>`;
}

document.getElementById("empty-state").addEventListener("click", event => {
  const choice = event.target.closest("[data-role]");
  if (choice) {
    try { localStorage.setItem(ROLE_KEY, choice.dataset.role); } catch { /* still works for this visit */ }
    renderWelcome();
    announce(choice.dataset.role === "skip" ? "Showing general suggestions" : `Showing suggestions for ${ROLES[choice.dataset.role].noun}`);
    document.querySelector("#examples button")?.focus();
  }
  if (event.target.closest("#change-role")) {
    try { localStorage.removeItem(ROLE_KEY); } catch { /* ignore */ }
    renderWelcome();
    document.querySelector("#onboarding button")?.focus();
  }
});
renderWelcome();

newChatBtn.addEventListener("click", () => {
  if (busy) return;
  messages.replaceChildren(emptyState);
  chatHistory = [];
  newChatBtn.hidden = true;
  history.replaceState(null, "", location.pathname);
  chat.scrollTo({ top: 0 });
});

questionInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendQuestion();
  }
});

// Wait for sign-in setup so a shared question's results get Save buttons.
const sharedQuestion = new URLSearchParams(location.search).get("q");
initAuth().finally(() => { if (sharedQuestion) sendQuestion(sharedQuestion); });

questionInput.addEventListener("input", () => {
  updateCharCount();
  questionInput.style.height = "auto";
  questionInput.style.height = Math.min(questionInput.scrollHeight, 160) + "px";
});
