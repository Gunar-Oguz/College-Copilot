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
  family_income: "Family income", income_bracket: "Family income", ownership: "Type of school", size: "Size",
  setting: "Setting", rigor: "Course load", state_mode: "States", per_category: "List size",
};
const GROUPS = [
  { key: "reach", title: "Reach", desc: "Harder to get into. Worth a shot, but don't count on them." },
  { key: "match", title: "Match", desc: "Your record fits well with students who get in." },
  { key: "safety", title: "Likely", desc: "Very likely to admit you (nothing is guaranteed). Make sure you'd be happy here." },
];
const SORTS = [
  { key: "ease", label: "Easiest first" },
  { key: "fit", label: "Best fit" },
  { key: "price", label: "Lowest price" },
];
let sortBy = "ease";
const expanded = new Set();   // groups where "Show more" was used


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
  const value = id => document.getElementById(id).value;
  const body = { ownership: value("ownership"), size: value("size"), setting: value("setting"),
                 test_optional: document.getElementById("test_optional").checked,
                 ed_willing: document.getElementById("ed_willing").checked,
                 state_mode: form.querySelector('input[name="state_mode"]:checked')?.value || "only" };
  const ranges = { sat: [400, 1600], act: [1, 36], budget: [0, 1000000] };
  for (const [id, [lo, hi]] of Object.entries(ranges)) {
    const n = numberOrNull(id);
    if (n === null) continue;
    if (!Number.isFinite(n) || n < lo || n > hi) errors[id] = `Enter a number from ${lo.toLocaleString()} to ${hi.toLocaleString()}.`;
    else body[id] = Math.round(n);
  }
  const gpa = numberOrNull("gpa");
  if (gpa !== null && (!Number.isFinite(gpa) || gpa < 0 || gpa > 5)) errors.gpa = "Enter a GPA from 0 to 4.0 (unweighted).";
  else if (gpa !== null) body.gpa = Math.round(gpa * 100) / 100;
  if (value("rigor")) body.rigor = value("rigor");
  if (value("income_bracket")) body.income_bracket = value("income_bracket");
  const major = document.getElementById("intended_major").value.trim();
  if (major) body.intended_major = major;
  const zip = document.getElementById("home_zip").value.trim();
  if (zip && !/^\d{5}$/.test(zip)) errors.home_zip = "Enter a 5-digit ZIP code, like 43210.";
  else if (zip) body.home_zip = zip;
  const distance = document.getElementById("max_distance_miles").value;
  if (distance && !zip) errors.max_distance_miles = "Add your ZIP code so we can measure distance, or choose Any distance.";
  else if (distance) body.max_distance_miles = Number(distance);
  const homeState = value("home_state");
  if (homeState) body.home_state = homeState;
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
  set("home_state", (profile.home_state || "").toUpperCase());
  set("budget", profile.budget);
  set("gpa", profile.gpa);
  if (profile.preferred_size && profile.preferred_size !== "any") document.getElementById("size").value = profile.preferred_size;
  if (profile.family_income != null && !document.getElementById("income_bracket").value) {
    const income = Number(profile.family_income);
    document.getElementById("income_bracket").value = income <= 30000 ? "0_30k" : income <= 48000 ? "30_48k"
      : income <= 75000 ? "48_75k" : income <= 110000 ? "75_110k" : income <= 150000 ? "110_150k"
      : income <= 200000 ? "150_200k" : "200k_plus";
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
    expanded.clear();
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

const BASIS_WORDS = {
  "scores": "your test score, the school's middle 50% and its acceptance rate",
  "test-optional": "applying test-optional, with the acceptance rate",
  "acceptance rate and CDS GPA": "your GPA against the college's own average and its acceptance rate",
  "open admission": "open admission (admits nearly everyone who applies)",
};

function basisLine(s) {
  if (s.community_college) return "";
  if (s.basis === "acceptance rate only") {
    return `<p class="callout note">${ICON.info}<span><b>Placed by acceptance rate only.</b> We couldn't compare a test score or GPA here, so this placement is a rough guide.</span></p>`;
  }
  return `<p class="basis">${ICON.info}<span><b>Placed by</b> ${escapeHtml(BASIS_WORDS[s.basis] || s.basis || "")}</span></p>`;
}

const PRICE_TILES = {
  cost_of_attendance: "Full price / year", full_price_no_income: "Full price / year", income: "Net price / year",
  average_fallback: "Net price / year", range: "Price range / year", out_of_state_range: "Out-of-state price range / year",
  exchange: "With exchange rate / year", merit_estimate: "With merit aid / year",
};
const RANGE_BASES = ["range", "out_of_state_range"];

function priceValue(s) {
  if (s.net_price == null) return null;
  if (RANGE_BASES.includes(s.net_price_basis) && s.net_price_low != null) return `${money(s.net_price_low)}–${money(s.net_price_high)}`;
  return money(s.net_price);
}

function netPriceExtra(s) {
  if (s.net_price == null) return "";
  const fit = { fits: ["positive", "Fits budget"], stretch: ["warn", "Stretch"], over: ["negative", "Over budget"] }[s.budget_fit];
  const est = s.net_price_is_estimate && !RANGE_BASES.includes(s.net_price_basis) ? `<span class="badge accent" title="Estimated price">Estimate</span>` : "";
  return est + (fit ? `<span class="badge ${fit[0]}">${fit[1]}</span>` : "");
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
  const tags = [s.financial_safety ? `<span class="badge positive">Financial safety</span>` : "",
    s.forced === "home_state_public" ? `<span class="badge outline">Home-state public</span>` : "",
    s.community_college ? `<span class="badge outline">Community college</span>` : "",
    s.test_policy ? `<span class="badge outline">Tests: ${escapeHtml(s.test_policy)}</span>` : "",
    s.program ? `<span class="badge primary">${escapeHtml(s.program.replace(/\.$/, ""))}${s.program_is_related ? " (related)" : ""}</span>` : ""].join("");
  const label = s.label || group.title;
  const calcUrl = s.net_price_calculator_url ? (/^https?:/i.test(s.net_price_calculator_url) ? s.net_price_calculator_url : "https://" + s.net_price_calculator_url) : "";
  const calc = calcUrl ? `<a class="profile-link" href="${escapeHtml(calcUrl)}" target="_blank" rel="noopener noreferrer">Net price calculator<span class="sr-only"> for ${escapeHtml(s.name)} (opens in a new tab)</span></a>` : "";
  return `<li class="surface-card school-card cat-${group.key}">
    <div class="sc-head">
      <p class="sc-kicker"><span class="cat-dot" aria-hidden="true"></span>${escapeHtml(label)}</p>
      <h4><a href="/school/${s.id}">${escapeHtml(s.name)}</a></h4>
      <p class="sc-place">${escapeHtml(place)}</p>
    </div>
    <dl class="sc-tiles">
      ${tile("Acceptance rate", admissionText(s))}
      ${tile(PRICE_TILES[s.net_price_basis] || "Price / year", priceValue(s), netPriceExtra(s))}
      ${tile("Graduation rate", s.completion_rate == null ? null : pct(s.completion_rate))}
      ${tile("Earnings, 10 yrs", s.earnings_median_10yr == null ? null : money(s.earnings_median_10yr))}
    </dl>
    ${scoreFit(s)}
    ${s.cds_gpa != null ? `<p class="sc-note">Average high school GPA of enrolled first-years: <b>${Number(s.cds_gpa).toFixed(2)}</b> (the college's own Common Data Set${s.cds_year ? " " + escapeHtml(s.cds_year) : ""})</p>` : ""}
    ${basisLine(s)}
    ${(s.reasons || []).length ? `<ul class="reasons">${s.reasons.map(r => `<li>${ICON.check}<span>${escapeHtml(r)}</span></li>`).join("")}</ul>` : ""}
    ${tags ? `<div class="sc-tags">${tags}</div>` : ""}
    <div class="sc-foot">${saveButton(s.id, s.name, true)}${calc}<a class="profile-link" href="/school/${s.id}">Full profile<span class="sr-only"> for ${escapeHtml(s.name)}</span>${ICON.arrow}</a></div>
  </li>`;
}

function emptyGroup(key) {
  const tips = {
    reach: "That can be fine: we never suggest long shots. To see some, widen the distance or states.",
    match: "Try a wider distance, more states, a higher budget or a broader major name.",
    safety: "Every list needs one. Try a wider distance, a higher budget, or leave the major empty.",
  };
  const name = key === "safety" ? "likely" : key;
  return `<div class="empty-panel group-empty"><h4>No ${name} schools fit yet</h4><p>${tips[key]}</p></div>`;
}

function sortItems(items) {
  const list = [...items];
  if (sortBy === "fit") return list.sort((a, b) => (b.fit ?? 0) - (a.fit ?? 0) || a.name.localeCompare(b.name));
  if (sortBy === "price") return list.sort((a, b) => (a.net_price ?? 1e9) - (b.net_price ?? 1e9) || a.name.localeCompare(b.name));
  return list.sort((a, b) => (b.ease ?? 0) - (a.ease ?? 0) || (b.fit ?? 0) - (a.fit ?? 0) || a.name.localeCompare(b.name));
}

function sortControl() {
  const order = sortBy === "ease" ? "Easiest to hardest to get into (estimate)" : sortBy === "fit" ? "Best fit first" : "Lowest price first";
  const options = SORTS.map(o => `<label><input type="radio" name="list-sort" value="${o.key}" ${o.key === sortBy ? "checked" : ""}><span>${o.label}</span></label>`).join("");
  return `<div class="sort-bar"><span class="field-label" id="sort-label">Order in each group</span>
    <div class="segmented" role="radiogroup" aria-labelledby="sort-label">${options}</div>
    <p class="sort-note" id="sort-note">${order}. Never by rankings, and admission chances are never shown as numbers.</p></div>`;
}

function moreLine(data, g) {
  const more = (data.more || {})[g.key] || [];
  const hidden = (data.hidden || {})[g.key] || 0;
  const name = g.title.toLowerCase();
  if (more.length) {
    const open = expanded.has(g.key);
    const text = open ? "Show fewer" : `Show ${more.length} more ${name} school${more.length === 1 ? "" : "s"}`;
    return `<button type="button" class="btn btn-secondary btn-sm show-more" data-more="${g.key}" aria-expanded="${open}">${text}</button>`;
  }
  if (hidden) {
    const total = data.full_list_size || 12;
    return `<p class="hidden-line">${ICON.bolt}<span>${hidden} more ${name} suggestion${hidden === 1 ? "" : "s"} in your full list.
      <a class="upgrade-cta group-upgrade" href="/pricing">See all ${total} suggestions with Pro</a></span></p>`;
  }
  return "";
}

function upgradeBox(data) {
  const extra = GROUPS.reduce((n, g) => n + ((data.hidden || {})[g.key] || 0), 0);
  return `<section class="surface-card upgrade-box" aria-labelledby="upgrade-title">
    <span class="icon-tile accent">${ICON.bolt}</span>
    <div class="upgrade-copy">
      <h3 id="upgrade-title"><span class="pro-badge">PRO</span> See all ${(data.full_list_size || 12).toLocaleString()} schools in your balanced list</h3>
      <p>Free lists show ${data.per_category} schools in each group; ${extra.toLocaleString()} more suggestion${extra === 1 ? " is" : "s are"} waiting.
        Pro shows the full list (3 reach, 5 match, 4 likely) and can reveal more in each group.</p>
      <a class="upgrade-cta" id="list-upgrade-cta" href="/pricing">See what Pro includes</a>
    </div>
  </section>`;
}

const ASK_WORDS = { home_state: "home state", family_income: "family income range (or full pay)", academics: "GPA or a test score" };
const ASK_FIELDS = { home_state: "home_state", family_income: "income_bracket", academics: "gpa" };

function asksBox(data) {
  const asks = (data.asks || []).filter(a => ASK_WORDS[a]);
  if (!asks.length) return "";
  const buttons = asks.map(a => `<button type="button" class="link-btn" data-focus="${ASK_FIELDS[a]}">Add your ${escapeHtml(ASK_WORDS[a])}</button>`).join("");
  return `<div class="callout note asks">${ICON.info}<div><b>Make this list more accurate</b>
    <p>Public universities, prices and some placements depend on these answers.</p><div class="ask-actions">${buttons}</div></div></div>`;
}

function renderGroup(data, g) {
  const list = sortItems([...data[g.key], ...(expanded.has(g.key) ? (data.more || {})[g.key] || [] : [])]);
  const target = (data.targets || {})[g.key];
  const short = target && data[g.key].length < target && !(data.hidden || {})[g.key];
  const count = short ? `${data[g.key].length} of ${target} we aim for` : `${list.length} school${list.length === 1 ? "" : "s"}`;
  const cards = list.length ? `<ul class="cards">${list.map(s => schoolCard(s, g)).join("")}</ul>` : emptyGroup(g.key);
  return `<section class="group cat-${g.key}" aria-labelledby="group-${g.key}">
      <div class="group-head"><span class="cat-dot" aria-hidden="true"></span>
        <div class="group-title"><h3 id="group-${g.key}" tabindex="-1">${g.title}</h3><p>${g.desc}</p></div>
        <span class="badge outline">${count}</span></div>
      ${cards}
      ${moreLine(data, g)}
    </section>`;
}

function stateAidBox(data) {
  const aid = data.state_aid || [];
  if (!aid.length) return "";
  const items = aid.map(a => {
    const link = a.url ? ` <a href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">Source<span class="sr-only"> for ${escapeHtml(a.name)} (opens in a new tab)</span></a>` : "";
    return `<li><b>${escapeHtml(a.name)}</b>${a.award ? ": " + escapeHtml(a.award) : ""}${link}</li>`;
  }).join("");
  return `<div class="surface-card state-aid"><h3>State aid in ${escapeHtml(data.home_state_used || "your state")}</h3><ul>${items}</ul>
    <p class="source-note">From the state agencies. Not subtracted from the prices above.</p></div>`;
}

function renderList(data) {
  const total = GROUPS.reduce((n, g) => n + data[g.key].length, 0);
  const notes = (data.notes || []).length
    ? `<div class="callout note notes-callout">${ICON.info}<div><b>Good to know</b><ul>${data.notes.map(n => `<li>${escapeHtml(n)}</li>`).join("")}</ul></div></div>` : "";
  if (!total) {
    results.innerHTML = `<div class="report-head"><p class="eyebrow">Your school list</p>
        <h2 id="results-title" tabindex="-1">No schools matched yet</h2></div>
      ${asksBox(data)}${notes}
      <div class="empty-panel"><span class="icon-tile">${ICON.search}</span><h3>Nothing fit every answer</h3>
        <p>Try a wider distance, more states, a higher budget, or leave the major empty, then build your list again.</p></div>`;
    return;
  }
  const shown = GROUPS.filter(g => data[g.key].length);
  const bar = shown.map(g => `<span class="cat-${g.key}" style="flex:${data[g.key].length}"></span>`).join("");
  const key = GROUPS.map(g => `<li class="cat-${g.key}"><span class="cat-dot" aria-hidden="true"></span>
      <a href="#group-${g.key}"><b>${data[g.key].length}</b> ${g.title.toLowerCase()}</a></li>`).join("");
  const major = data.major && data.major.summary ? `<p class="major-line">${ICON.check}<span>${escapeHtml(data.major.summary)}</span></p>` : "";
  const rules = (data.rules || []).length
    ? `<details class="surface-card rules"><summary>How we chose and placed these schools ${ICON.chev}</summary><div class="rules-body">
        <ul>${data.rules.map(r => `<li>${escapeHtml(r)}</li>`).join("")}</ul>
        <p class="source-note">Rules designed by college counselors, from public data. Admission data covers all applicants; always check with each school.</p></div></details>` : "";
  results.innerHTML = `<div class="report-head">
      <p class="eyebrow">Your school list</p>
      <h2 id="results-title" tabindex="-1">${total} school${total === 1 ? "" : "s"} to research</h2>
      <p class="report-sub"><span class="badge">Beta</span> A researched starting list, not a final list: public data and counselor-designed rules, not a prediction. Check each college's current test policy, major admission rules and scholarships before you apply; a counselor can adjust this list.</p>
      ${major}
      <div class="balance"><div class="balance-bar" aria-hidden="true">${bar}</div>
        <ul class="balance-key" aria-label="Schools in each group">${key}</ul></div>
    </div>
    ${asksBox(data)}
    ${window.renderHealthCheck ? renderHealthCheck(data.health) : ""}
    <div class="surface-card share-bar"><p><b>Share this list.</b> Make a printable family report with costs for your
      income, deadlines, the health check and a source for every number. Private link, expires in 30 days.</p>
      <button type="button" class="btn btn-primary btn-sm" id="share-list">Share family report</button></div>
    ${notes}${sortControl()}${GROUPS.map(g => renderGroup(data, g)).join("")}${data.upgrade ? upgradeBox(data) : ""}${stateAidBox(data)}${rules}
    <p class="source-note"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/></svg>
      Sources: U.S. Department of Education (College Scorecard, IPEDS), the colleges' Common Data Sets, state aid agencies.</p>`;
  if (typeof setUpgradeCta === "function") {
    setUpgradeCta(document.getElementById("list-upgrade-cta"), "See what Pro includes");
    document.querySelectorAll(".group-upgrade").forEach(a => setUpgradeCta(a, a.textContent));
  }
}

// The shown schools and their groups, plus the answers that set the prices (never the ZIP or major).
function listReportPayload() {
  const ids = [], categories = {};
  GROUPS.forEach(g => (lastList[g.key] || []).forEach(s => { ids.push(s.id); categories[s.id] = g.key; }));
  const body = lastBody || {};
  const payload = { source: "list", school_ids: ids, categories };
  ["budget", "sat", "act"].forEach(k => { if (body[k] != null) payload[k] = body[k]; });
  const incomes = { "0_30k": 20000, "30_48k": 40000, "48_75k": 62000, "75_110k": 95000, "110_150k": 130000,
                    "150_200k": 175000, "200k_plus": 250000 };
  if (incomes[body.income_bracket]) payload.family_income = incomes[body.income_bracket];
  if (/^[A-Z]{2}$/.test(body.home_state || "")) payload.home_state = body.home_state;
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
      for (let n = 5; n <= max; n++) select.add(new Option(n === 5 ? "12 schools (3 reach, 5 match, 4 likely)" : `About ${Math.round(n * 12 / 5)} schools`, String(n), false, n === 5));
    }
    line.innerHTML = `<span class="pro-badge">PRO</span> A full balanced list, with more in each group on request.`;
  } else {
    line.textContent = session
      ? `Free plan: ${per || 2} schools per group from your balanced list. Doesn't use your daily questions.`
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
  if (heart) { toggleSave(Number(heart.dataset.schoolId)); return; }
  const more = event.target.closest("[data-more]");
  if (more && lastList) {
    const key = more.dataset.more;
    if (expanded.has(key)) expanded.delete(key); else expanded.add(key);
    renderList(lastList);
    document.querySelector(`[data-more="${key}"]`)?.focus();
    return;
  }
  const ask = event.target.closest("[data-focus]");
  if (ask) {
    const field = document.getElementById(ask.dataset.focus);
    if (field) { field.closest("details")?.setAttribute("open", ""); field.focus(); field.scrollIntoView({ block: "center" }); }
  }
});
results.addEventListener("change", event => {
  if (event.target.name !== "list-sort" || !lastList) return;
  sortBy = event.target.value;
  renderList(lastList);
  document.querySelector(`input[name="list-sort"][value="${sortBy}"]`)?.focus();
});

window.onPlanChanged = updatePlanLine;
window.onAuthChanged = async () => {
  updateSignedIn();
  if (!session) return;
  try { fillFromProfile((await api("/me/profile")).profile); } catch { /* the form works without it */ }
  if (lastList) renderList(lastList);
};
initAuth().then(() => { updateSignedIn(); updatePlanLine(); });
