// lists.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
const form = document.getElementById("list-form");
const results = document.getElementById("results");
const buildBtn = document.getElementById("build-btn");
const formError = document.getElementById("form-error");
let lastList = null;   // the latest response, re-rendered when saved hearts change
let building = false;
let lastBody = null;  // the answers behind the list on screen (never stored)

const LABELS = {
  sat: "SAT total", act: "ACT composite", gpa: "GPA", intended_major: "Intended major", home_zip: "Home ZIP code",
  home_state: "Home state", states: "States", max_distance_miles: "Distance", budget: "Most you can pay",
  family_income: "Family income", ownership: "Type of school", size: "Size", per_category: "Schools per group",
};
const GROUPS = [
  { key: "reach", title: "Reach", desc: "Harder to get into. Worth a shot, but don't count on them." },
  { key: "match", title: "Match", desc: "Your scores fit well with students who get in." },
  { key: "safety", title: "Safety", desc: "Very likely to admit you. Make sure you'd be happy here." },
];


const ICON = {
  check: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  info: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>',
  arrow: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  bolt: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 3 5 14h6l-1 7 8-11h-6z"/></svg>',
  chev: '<svg class="icon chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
  search: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  alert: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/></svg>',
};

const money = v => `$${Math.max(0, Math.round(Number(v))).toLocaleString()}`;
const pct = v => `${(Number(v) * 100).toFixed(1)}%`;

// ---------- Form ----------

function setFieldError(name, message) {
  const input = document.getElementById(name);
  const box = document.getElementById(`${name}-error`);
  if (input) {
    if (message) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }
  if (box) box.textContent = message || "";
}

function clearErrors() {
  form.querySelectorAll("[aria-invalid]").forEach(el => el.removeAttribute("aria-invalid"));
  form.querySelectorAll(".field-error").forEach(el => { el.textContent = ""; });
  formError.hidden = true;
  formError.textContent = "";
}

function showFormError(message, fields = []) {
  formError.textContent = message;
  formError.hidden = false;
  const first = fields.map(f => document.getElementById(f)).find(Boolean);
  if (first) {
    if (first.closest("details")) first.closest("details").open = true;
    first.focus();
  } else {
    formError.focus?.();
  }
}

const numberOrNull = id => {
  const raw = document.getElementById(id).value.trim().replace(/[$,\s]/g, "");
  return raw === "" ? null : Number(raw);
};

// Check on the device first, with the same ranges as the server, so mistakes are explained right away.
function readForm() {
  const errors = {};
  const body = { ownership: document.getElementById("ownership").value, size: document.getElementById("size").value,
                 test_optional: document.getElementById("test_optional").checked };
  const ranges = { sat: [400, 1600], act: [1, 36], budget: [0, 1000000] };
  for (const [id, [lo, hi]] of Object.entries(ranges)) {
    const value = numberOrNull(id);
    if (value === null) continue;
    if (!Number.isFinite(value) || value < lo || value > hi) errors[id] = `Enter a number from ${lo.toLocaleString()} to ${hi.toLocaleString()}.`;
    else body[id] = Math.round(value);
  }
  const major = document.getElementById("intended_major").value.trim();
  if (major) body.intended_major = major;
  const zip = document.getElementById("home_zip").value.trim();
  if (zip && !/^\d{5}$/.test(zip)) errors.home_zip = "Enter a 5-digit ZIP code, like 43210.";
  else if (zip) body.home_zip = zip;
  const distance = document.getElementById("max_distance_miles").value;
  if (distance && !zip) errors.max_distance_miles = "Add your ZIP code so we can measure distance, or choose Any distance.";
  else if (distance) body.max_distance_miles = Number(distance);
  const income = document.getElementById("family_income").value;
  if (income) body.family_income = Number(income);
  const homeState = document.getElementById("home_state").value.trim();
  if (homeState && !/^[A-Za-z]{2}$/.test(homeState)) errors.home_state = "Use the two-letter code, like OH.";
  else if (homeState) body.home_state = homeState.toUpperCase();
  const states = document.getElementById("states").value.split(/[\s,;]+/).filter(Boolean);
  const badState = states.find(s => !/^[A-Za-z]{2}$/.test(s));
  if (badState) errors.states = `"${badState}" isn't a two-letter state code, like OH.`;
  else if (states.length > 15) errors.states = "Pick up to 15 states.";
  else if (states.length) body.states = states.map(s => s.toUpperCase());
  const perCategory = document.getElementById("per_category").value;
  if (isPro() && perCategory) body.per_category = Number(perCategory);
  return { body, errors };
}

function fillFromProfile(profile) {
  if (!profile) return;
  const set = (id, value) => {
    const el = document.getElementById(id);
    if (value != null && value !== "" && !el.value) el.value = value;
  };
  set("sat", profile.sat);
  set("act", profile.act);
  set("intended_major", profile.intended_major);
  set("home_state", profile.home_state);
  set("budget", profile.budget);
  if (profile.preferred_size && profile.preferred_size !== "any") document.getElementById("size").value = profile.preferred_size;
  if (profile.family_income != null && !document.getElementById("family_income").value) {
    const income = Number(profile.family_income);
    document.getElementById("family_income").value =
      income <= 30000 ? "20000" : income <= 48000 ? "40000" : income <= 75000 ? "60000" : income <= 110000 ? "90000" : "150000";
  }
}

// FastAPI's 422 detail: [{loc: ["body", "sat"], msg: "..."}]
function explain422(detail) {
  const fields = [];
  const lines = (Array.isArray(detail) ? detail : []).map(item => {
    const field = (item.loc || []).filter(p => typeof p === "string" && p !== "body")[0];
    if (field) fields.push(field);
    const label = LABELS[field] || "One of your answers";
    const message = `${label}: ${String(item.msg || "isn't valid").replace(/^Value error, /, "")}`;
    if (field) setFieldError(field, message);
    return message;
  });
  showFormError(lines.length ? `Please check: ${lines.join(" · ")}` : "Please check your answers and try again.", fields);
}

async function submit(event) {
  event.preventDefault();
  if (building) return;
  clearErrors();
  const { body, errors } = readForm();
  if (Object.keys(errors).length) {
    Object.entries(errors).forEach(([field, message]) => setFieldError(field, message));
    showFormError("Please fix the highlighted answers.", Object.keys(errors));
    return;
  }
  if (!authReady) { document.getElementById("no-auth").hidden = false; return; }
  if (!session) { openAuth("signup", "Create a free account (or sign in) to build your school list."); return; }

  building = true;
  buildBtn.disabled = true;
  buildBtn.setAttribute("aria-busy", "true");
  buildBtn.innerHTML = `<span class="spinner" aria-hidden="true"></span>Building your list…`;
        results.setAttribute("aria-busy", "true");
  results.innerHTML = skeleton();
  if (window.matchMedia("(max-width: 1079px)").matches) results.scrollIntoView({ block: "start" });
  try {
    const res = await fetch("/me/school-list", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${session.access_token}` },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) {
      showPlaceholder();
      openAuth("signin", "Your session expired. Please sign in again, then build your list.");
      return;
    }
    if (res.status === 403 && data.detail?.age_check) { showPlaceholder(); checkConsent(true); return; }
    if (res.status === 422) { showPlaceholder(); explain422(data.detail); return; }
    if (res.status === 400) {
      showPlaceholder();
      const message = typeof data.detail === "string" ? data.detail : "Please check your answers.";
      const field = /zip/i.test(message) ? (/distance/i.test(message) ? "max_distance_miles" : "home_zip") : null;
      if (field) setFieldError(field, message);
      showFormError(message, field ? [field] : []);
      return;
    }
    if (res.status === 429) throw new Error("You're building lists quickly. Please wait a minute and try again.");
    if (!res.ok) throw new Error("We couldn't build your list just now. Please try again in a moment.");
    lastList = data;
    lastBody = body;
    renderList(data);
    document.getElementById("results-title")?.focus();
  } catch (err) {
    results.innerHTML = errorBox(err.message === "Failed to fetch"
      ? "We couldn't connect. Check your internet connection and try again." : err.message);
  } finally {
    building = false;
    buildBtn.disabled = false;
    buildBtn.removeAttribute("aria-busy");
    buildBtn.innerHTML = BUILD_LABEL;
    results.setAttribute("aria-busy", "false");
  }
}

// ---------- Results ----------

const BUILD_LABEL = `Build my list ${ICON.arrow}`;
const placeholderHtml = document.getElementById("results").innerHTML;
function showPlaceholder() {
  if (lastList) { renderList(lastList); return; }
  results.innerHTML = placeholderHtml;
}

function skeleton() {
  const card = `<div class="surface-card"><span class="skeleton-block" style="width:40%"></span>
    <span class="skeleton-block" style="width:80%;height:18px"></span><span class="skeleton-block" style="width:55%"></span>
    <div class="sk-tiles"><span class="skeleton-block" style="height:58px"></span><span class="skeleton-block" style="height:58px"></span>
    <span class="skeleton-block" style="height:58px"></span><span class="skeleton-block" style="height:58px"></span></div>
    <span class="skeleton-block" style="width:90%"></span><span class="skeleton-block" style="width:70%"></span></div>`;
  return `<p class="loading-status" role="status"><span class="spinner" aria-hidden="true"></span>Finding schools that fit your answers…</p>
    <div class="skeleton-report" aria-hidden="true">
      <div class="sk-head"><span class="skeleton-block" style="width:30%"></span><span class="skeleton-block" style="width:60%;height:28px"></span>
        <span class="skeleton-block" style="height:10px"></span></div>
      <span class="skeleton-block" style="width:35%;height:24px"></span><div class="sk-cards">${card}${card}</div>
      <span class="skeleton-block" style="width:35%;height:24px"></span><div class="sk-cards">${card}${card}</div>
    </div>`;
}

function errorBox(message) {
  return `<div class="callout danger error-box" role="alert">${ICON.alert}<div class="error-box">
      <p>${escapeHtml(message)}</p>
      <button type="button" class="btn btn-secondary btn-sm" data-retry>Try again</button></div></div>`;
}

function tile(label, value, extra = "", context = "") {
  const missing = value == null;
  return `<div class="stat-tile"><dt class="stat-label">${label}</dt>
    <dd class="stat-value ${missing ? "missing" : ""}">${missing ? "Not reported" : escapeHtml(value)}${extra}</dd>
    ${context ? `<dd class="stat-context">${escapeHtml(context)}</dd>` : ""}</div>`;
}

function admissionText(s) {
  if (s.open_admission) return "Open";
  return s.admission_rate == null ? null : pct(s.admission_rate);
}

function basisLine(s) {
  if (s.basis === "acceptance rate only") {
    return `<p class="callout note">${ICON.info}<span><b>Placed by acceptance rate only.</b> We couldn't compare test scores here, so this placement is a rough guide.</span></p>`;
  }
  const words = {
    "open admission": "open admission (admits nearly everyone who applies)",
    "acceptance rate": "acceptance rate under 15%",
    "scores and acceptance rate": "your test score and the acceptance rate",
  };
  return `<p class="basis">${ICON.info}<span><b>Placed by</b> ${escapeHtml(words[s.basis] || s.basis || "")}</span></p>`;
}

function netPriceExtra(s) {
  if (s.net_price == null) return "";
  return s.net_price_is_estimate ? `<span class="badge accent" title="Estimated out-of-state price">Estimate</span>` : "";
}

function netPriceNote(s) {
  if (s.net_price == null) return "";
  if (s.net_price_is_estimate) return "Net price is an estimate for out-of-state students: the in-state net price plus the extra out-of-state tuition.";
  if (s.net_price_basis === "income") return "Net price: what families in your income range paid after grants.";
  if (s.net_price_basis === "average_fallback") return "Net price: average for all aided students (the school doesn't report your income range).";
  return "Net price: average after grants for students who get federal aid.";
}

// The student's score against the middle 50% of admitted students (both from the request and the data).
function scoreFit(s) {
  const body = lastBody || {};
  const pick = body.sat != null && Array.isArray(s.sat_range) ? ["SAT", body.sat, s.sat_range, 400, 1600]
    : body.act != null && Array.isArray(s.act_range) ? ["ACT", body.act, s.act_range, 1, 36]
    : Array.isArray(s.sat_range) ? ["SAT", null, s.sat_range, 400, 1600]
    : Array.isArray(s.act_range) ? ["ACT", null, s.act_range, 1, 36] : null;
  if (!pick) return "";
  const [test, you, [lo, hi], min, max] = pick;
  const pad = (max - min) * 0.08;
  const from = Math.max(min, Math.min(lo, you ?? lo) - pad);
  const to = Math.min(max, Math.max(hi, you ?? hi) + pad);
  const at = v => ((v - from) / (to - from)) * 100;
  const label = you != null ? `Your ${test} <b>${you}</b> · middle 50% <b>${lo}–${hi}</b>` : `${test} middle 50% <b>${lo}–${hi}</b>`;
  const sr = you != null ? `Your ${test} score ${you}; middle half of admitted students scored ${lo} to ${hi}.`
    : `Middle half of admitted students scored ${lo} to ${hi} on the ${test}.`;
  return `<div class="score-fit"><p class="fit-label"><span>${label}</span></p>
    <div class="range-track" role="img" aria-label="${sr}">
      <span class="range-fill" style="left:${at(lo)}%;width:${at(hi) - at(lo)}%"></span>
      ${you != null ? `<span class="range-you" style="left:${at(you)}%"></span>` : ""}
    </div></div>`;
}

function schoolCard(s, group) {
  const place = [[s.city, s.state].filter(Boolean).join(", "), s.ownership,
    s.student_size ? `${Math.round(s.student_size).toLocaleString()} undergrads` : null,
    s.distance_miles != null ? `${Math.round(s.distance_miles).toLocaleString()} miles away` : null].filter(Boolean).join(" · ");
  const priceNote = netPriceNote(s);
  const tags = [s.test_policy ? `<span class="badge outline">Tests: ${escapeHtml(s.test_policy)}</span>` : "",
    s.program ? `<span class="badge primary">${escapeHtml(s.program.replace(/\.$/, ""))}</span>` : ""].join("");
  return `<li class="surface-card school-card cat-${group.key}">
    <div class="sc-head">
      <p class="sc-kicker"><span class="cat-dot" aria-hidden="true"></span>${group.title}</p>
      <h4><a href="/school/${s.id}">${escapeHtml(s.name)}</a></h4>
      <p class="sc-place">${escapeHtml(place)}</p>
    </div>
    <dl class="sc-tiles">
      ${tile("Acceptance rate", admissionText(s))}
      ${tile("Net price / year", s.net_price == null ? null : money(s.net_price), netPriceExtra(s))}
      ${tile("Graduation rate", s.completion_rate == null ? null : pct(s.completion_rate))}
      ${tile("Earnings, 10 yrs", s.earnings_median_10yr == null ? null : money(s.earnings_median_10yr))}
    </dl>
    ${priceNote ? `<p class="sc-note">${escapeHtml(priceNote)}</p>` : ""}
    ${scoreFit(s)}
    ${s.cds_gpa != null ? `<p class="sc-note">Average high school GPA of enrolled first-years: <b>${Number(s.cds_gpa).toFixed(2)}</b> (the college's own Common Data Set${s.cds_year ? " " + escapeHtml(s.cds_year) : ""})</p>` : ""}
    ${basisLine(s)}
    ${(s.reasons || []).length ? `<ul class="reasons">${s.reasons.map(r => `<li>${ICON.check}<span>${escapeHtml(r)}</span></li>`).join("")}</ul>` : ""}
    ${tags ? `<div class="sc-tags">${tags}</div>` : ""}
    <div class="sc-foot">${saveButton(s.id, s.name, true)}<a class="profile-link" href="/school/${s.id}">Full profile<span class="sr-only"> for ${escapeHtml(s.name)}</span>${ICON.arrow}</a></div>
  </li>`;
}

function emptyGroup(key) {
  const tips = {
    reach: "That's often fine. To see some, widen the distance or states, or raise your budget.",
    match: "Try a wider distance, more states, a higher budget or a broader major name.",
    safety: "Every list needs one. Try a wider distance, a higher budget, or leave the major empty.",
  };
  return `<div class="empty-panel group-empty"><h4>No ${key} schools matched</h4><p>${tips[key]}</p></div>`;
}

function upgradeBox(data) {
  const extra = GROUPS.reduce((n, g) => n + Math.max(0, (data.available[g.key] || 0) - data[g.key].length), 0);
  const proMax = plan.plans?.pro?.school_list_per_category;
  return `<section class="surface-card upgrade-box" aria-labelledby="upgrade-title">
    <span class="icon-tile accent">${ICON.bolt}</span>
    <div class="upgrade-copy">
      <h3 id="upgrade-title"><span class="pro-badge">PRO</span> ${extra.toLocaleString()} more school${extra === 1 ? "" : "s"} fit your answers</h3>
      <p>Free lists show ${data.per_category} schools in each group. ${proMax ? `Pro shows up to ${proMax} per group` : "Pro shows more per group"},
        so you have more good options to research.</p>
      <a class="upgrade-cta" id="list-upgrade-cta" href="/pricing">See what Pro includes</a>
    </div>
  </section>`;
}

function renderList(data) {
  const total = GROUPS.reduce((n, g) => n + data[g.key].length, 0);
  const notes = (data.notes || []).length
    ? `<div class="callout note notes-callout">${ICON.info}<div><b>Good to know</b><ul>${data.notes.map(n => `<li>${escapeHtml(n)}</li>`).join("")}</ul></div></div>` : "";
  if (!total) {
    results.innerHTML = `<div class="report-head"><p class="eyebrow">Your school list</p>
        <h2 id="results-title" tabindex="-1">No schools matched yet</h2></div>
      ${notes}
      <div class="empty-panel"><span class="icon-tile">${ICON.search}</span><h3>Nothing fit every answer</h3>
        <p>Try a wider distance, more states, a higher budget, or leave the major empty, then build your list again.</p></div>`;
    return;
  }
  const shown = GROUPS.filter(g => data[g.key].length);
  const bar = shown.map(g => `<span class="cat-${g.key}" style="flex:${data[g.key].length}"></span>`).join("");
  const key = GROUPS.map(g => `<li class="cat-${g.key}"><span class="cat-dot" aria-hidden="true"></span>
      <a href="#group-${g.key}"><b>${data[g.key].length}</b> ${g.title.toLowerCase()}</a></li>`).join("");
  const groups = GROUPS.map(g => {
    const list = data[g.key];
    const available = data.available[g.key] || 0;
    const count = available > list.length ? `Showing ${list.length} of ${available.toLocaleString()}` : `${list.length} school${list.length === 1 ? "" : "s"}`;
    return `<section class="group cat-${g.key}" aria-labelledby="group-${g.key}">
      <div class="group-head"><span class="cat-dot" aria-hidden="true"></span>
        <div class="group-title"><h3 id="group-${g.key}" tabindex="-1">${g.title}</h3><p>${g.desc}</p></div>
        <span class="badge outline">${count}</span></div>
      ${list.length ? `<ul class="cards">${list.map(s => schoolCard(s, g)).join("")}</ul>` : emptyGroup(g.key)}
    </section>`;
  }).join("");
  const rules = (data.rules || []).length
    ? `<details class="surface-card rules"><summary>How we placed these schools ${ICON.chev}</summary><div class="rules-body">
        <ul>${data.rules.map(r => `<li>${escapeHtml(r)}</li>`).join("")}</ul>
        <p class="source-note">Admission data covers all applicants, not your major or residency. Always check with each school.</p></div></details>` : "";
  results.innerHTML = `<div class="report-head">
      <p class="eyebrow">Your school list</p>
      <h2 id="results-title" tabindex="-1">${total} school${total === 1 ? "" : "s"} to research</h2>
      <p class="report-sub">Built from official public data with fixed rules. No AI, and it doesn't use your daily questions.</p>
      <div class="balance"><div class="balance-bar" aria-hidden="true">${bar}</div>
        <ul class="balance-key" aria-label="Schools in each group">${key}</ul></div>
    </div>
    ${window.renderHealthCheck ? renderHealthCheck(data.health) : ""}
    <div class="surface-card share-bar"><p><b>Share this list.</b> Make a printable family report with costs for your
      income, deadlines, the health check and a source for every number. Private link, expires in 30 days.</p>
      <button type="button" class="btn btn-primary btn-sm" id="share-list">Share family report</button></div>
    ${notes}${groups}${data.upgrade ? upgradeBox(data) : ""}${rules}
    <p class="source-note"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></svg>
      Sources: U.S. Department of Education, College Scorecard and IPEDS.</p>`;
  setUpgradeCta(document.getElementById("list-upgrade-cta"), "See what Pro includes");
}

// The shown schools and their groups, plus the answers that set the prices (never the ZIP or major).
function listReportPayload() {
  const ids = [], categories = {};
  GROUPS.forEach(g => (lastList[g.key] || []).forEach(s => { ids.push(s.id); categories[s.id] = g.key; }));
  const body = lastBody || {};
  const payload = { source: "list", school_ids: ids, categories };
  ["family_income", "budget", "home_state", "sat", "act"].forEach(k => { if (body[k] != null) payload[k] = body[k]; });
  if (!payload.home_state && lastList.home_state_used) payload.home_state = lastList.home_state_used;  // from the ZIP code
  return payload;
}

// ---------- Page state ----------

function updatePlanLine() {
  const per = plan.limits?.school_list_per_category;
  const line = document.getElementById("plan-line");
  const proField = document.getElementById("per-category-field");
  proField.hidden = !isPro();
  if (isPro()) {
    const select = document.getElementById("per_category");
    if (!select.options.length) {
      const max = per || 10;
      for (let n = 3; n <= max; n++) select.add(new Option(`${n} per group`, String(n), false, n === 5));
    }
    line.innerHTML = `<span class="pro-badge">PRO</span> Up to ${per || 10} schools per group.`;
  } else {
    line.textContent = session
      ? `Free plan: ${per || 2} schools per group. Doesn't use your daily questions.`
      : "Free with an account. Doesn't use your daily questions.";
  }
}

function updateSignedIn() {
  document.getElementById("signin-card").hidden = !authReady || Boolean(session);
  document.getElementById("no-auth").hidden = authReady;
}

// Distance needs a ZIP code: say so next to the choice as soon as it matters.
function updateDistanceHelp() {
  const zip = document.getElementById("home_zip").value.trim();
  document.getElementById("distance-help").textContent = zip ? "Measured from your ZIP code." : "Needs a ZIP code.";
}
document.getElementById("home_zip").addEventListener("input", updateDistanceHelp);
form.addEventListener("submit", submit);
form.addEventListener("input", event => {
  if (event.target.id) setFieldError(event.target.id, "");
});
results.addEventListener("click", event => {
  if (event.target.closest("[data-retry]")) { form.requestSubmit(); return; }
  const shareBtn = event.target.closest("#share-list");
  if (shareBtn && lastList) { window.shareReport?.(listReportPayload(), shareBtn); return; }
  const heart = event.target.closest(".save-btn");
  if (heart) toggleSave(Number(heart.dataset.schoolId));
});

window.onPlanChanged = updatePlanLine;
window.onAuthChanged = async () => {
  updateSignedIn();
  if (!session) return;
  try { fillFromProfile((await api("/me/profile")).profile); } catch { /* the form works without it */ }
  if (lastList) renderList(lastList);
};
initAuth().then(() => { updateSignedIn(); updatePlanLine(); });
