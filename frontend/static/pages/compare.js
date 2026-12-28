// compare.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
let MAX = 3;  // 10 on Pro (set from the user's plan)
const picked = [];          // [{id, name, city, state}]
let savedSchools = [];       // the user's favorites
let searchResults = {};      // id -> school, for the open results list
let lastData = null;         // the last comparison, re-rendered when hearts change
const pickedEl = document.getElementById("picked");
const searchInput = document.getElementById("search");
const resultsEl = document.getElementById("results");
const favoritesBox = document.getElementById("favorites-box");
const comparison = document.getElementById("comparison");
const emptyState = document.getElementById("compare-empty");
const statusEl = document.getElementById("compare-status");

const ICON = {
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  plus: '<svg class="icon icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
  check: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  down: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
  source: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/></svg>',
  info: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>',
};

const FORMAT = {
  score: v => Number(v).toFixed(1),
  percent: v => `${(Number(v) * 100).toFixed(1)}%`,
  money: v => `$${Math.round(Number(v)).toLocaleString()}`,
  net_price: v => (Number(v) < 0 ? "$0 (grants exceed cost)" : `$${Math.round(Number(v)).toLocaleString()}`),
  ratio: v => `${Number(v)}:1`,
  int: v => Math.round(Number(v)).toLocaleString(),
  number: v => Number(v).toFixed(1),
  rating: v => `${Number(v).toFixed(1)} of 5`,
};

// Rows are shown in groups; a measure the page doesn't know yet goes under "More".
const GROUPS = [
  ["Cost", ["net_price", "tuition_in_state", "tuition_out_of_state", "room_board"]],
  ["Admissions", ["acceptance_rate"]],
  ["Outcomes", ["graduation_rate", "retention_rate", "median_earnings"]],
  ["Campus", ["students", "student_faculty_ratio", "crimes_per_1000", "rating"]],
  ["Our score", ["copilot_score"]],
];

function groupRows(rows) {
  const known = new Set(GROUPS.flatMap(([, keys]) => keys));
  const groups = GROUPS.map(([title, keys]) => [title, keys.map(k => rows.find(r => r.key === k)).filter(Boolean)]);
  groups.push(["More", rows.filter(r => !known.has(r.key))]);
  return groups.filter(([, list]) => list.length);
}

function announce(text) {
  statusEl.textContent = "";
  setTimeout(() => { statusEl.textContent = text; }, 50);
}

function syncUrl() {
  const ids = picked.map(s => s.id).join(",");
  history.replaceState(null, "", ids ? `/compare?ids=${ids}` : "/compare");
}

const placeText = s => [s.city, s.state].filter(Boolean).join(", ");

function renderPicked() {
  const slots = picked.map((s, i) => `<li class="slot"><span class="slot-num" aria-hidden="true">${i + 1}</span>
      <span class="slot-text"><span class="slot-name">${escapeHtml(s.name)}</span><span class="slot-place">${escapeHtml(placeText(s))}</span></span>
      <button type="button" class="slot-remove" data-remove="${s.id}" aria-label="Remove ${escapeHtml(s.name)}">${ICON.x}</button></li>`);
  // Empty slots show how many more can be added (up to 3 on screen, so Pro's 10 doesn't fill the page).
  const shown = Math.min(MAX, Math.max(3, picked.length + 1));
  for (let i = picked.length; i < shown; i++) {
    slots.push(`<li class="slot empty" aria-hidden="true"><span class="slot-num">${i + 1}</span>${i < 2 ? "Add a school" : "Optional"}</li>`);
  }
  pickedEl.innerHTML = slots.join("");
  document.getElementById("pick-count").textContent = picked.length > MAX
    ? `${picked.length} picked · ${MAX} at a time` : `${picked.length} of ${MAX}`;
  searchInput.disabled = picked.length >= MAX;
  searchInput.placeholder = picked.length >= MAX ? "Remove a school to add another" : "Search for a school, e.g. UCLA or Ohio State";
  document.getElementById("pro-limit").hidden = isPro() || picked.length < MAX;
  emptyState.hidden = picked.length >= 2;
  renderFavorites();
}

function renderFavorites() {
  if (!session) {
    favoritesBox.innerHTML = `<p><button type="button" class="link-btn" data-auth="signin">Sign in</button> to pick from your saved schools.</p>`;
    return;
  }
  if (!savedSchools.length) {
    favoritesBox.innerHTML = `<p>Save schools with the heart on any school to pick them here.</p>`;
    return;
  }
  const chosen = new Set(picked.map(s => s.id));
  favoritesBox.innerHTML = `<p>From your saved schools</p><div class="favorite-picks">
    ${savedSchools.map(s => `<button type="button" class="chip" data-add="${s.school_id}"
        ${chosen.has(s.school_id) || picked.length >= MAX ? "disabled" : ""}>${ICON.plus}<span class="sr-only">Add </span>${escapeHtml(s.name)}</button>`).join("")}
  </div>`;
}

function addSchool(school) {
  if (!school || picked.length >= MAX || picked.some(s => s.id === school.id)) return;
  picked.push(school);
  searchInput.value = "";
  resultsEl.hidden = true;
  announce(`Added ${school.name}. ${picked.length} of ${MAX} schools picked.`);
  update();
  if (!searchInput.disabled) searchInput.focus();
}

function update() {
  renderPicked();
  syncUrl();
  loadComparison();
}

function cellText(cell, format) {
  if (cell.value == null) return format === "score" ? "Not scored" : "Not reported";
  return FORMAT[format](cell.value);
}

// Best and weakest cells get a word, not only a color.
function cellTag(cell) {
  if (cell.best) return `<span class="badge positive">${ICON.check}Best</span>`;
  if (cell.worst) return `<span class="worst-word">${ICON.down}Weakest</span>`;
  return "";
}

// A thin bar from zero, so the size of each value can be compared at a glance (not shown for counts).
function cellBar(row, cell) {
  if (cell.value == null || row.format === "int") return "";
  const max = Math.max(...row.cells.map(c => Math.max(0, Number(c.value) || 0)));
  if (!max) return "";
  const share = Math.max(0, Number(cell.value)) / max;
  return `<span class="cell-bar" aria-hidden="true"><i style="transform: scaleX(${share.toFixed(3)})"></i></span>`;
}

function measureLabel(row, tag = "span") {
  return `<span class="measure-label">${escapeHtml(row.label)}</span>`
    + (row.better ? `<span class="measure-hint">${row.better === "lower" ? "Lower" : "Higher"} is better</span>` : "")
    + (row.note ? `<${tag} class="measure-note">${escapeHtml(row.note)}</${tag}>` : "");
}

// Federal Student Aid oversight for the compared schools (cash monitoring, financial score, closure).
function oversightNotes(data) {
  const listed = data.schools.filter(s => (s.oversight || []).length);
  if (!listed.length) {
    const checked = (data.oversight_checked || []).map(c => c.source.replace("Federal Student Aid, ", "")).join(", ");
    return checked ? `<p class="oversight-clear" id="oversight-notes">None of these schools is on the federal lists we check (${escapeHtml(checked)}).</p>` : "";
  }
  return `<div class="oversight" id="oversight-notes" tabindex="-1"><h3 class="title-3">Federal financial oversight</h3>${listed.map(s => s.oversight.map(b =>
    `<div class="oversight-item level-${escapeHtml(b.level)}">${ICON.source}<div><p><b>${escapeHtml(s.name)}: ${escapeHtml(b.label)}.</b> ${escapeHtml(b.text)}</p>
      <p class="source-note"><span>Source: ${escapeHtml(b.source)}${b.year ? ", " + escapeHtml(b.year) : ""} · <a href="${escapeHtml(b.url)}" target="_blank" rel="noopener">Official page<span class="sr-only"> (opens in a new tab)</span></a></span></p></div></div>`).join("")).join("")}</div>`;
}

function renderComparison(data) {
  const schools = data.schools;
  // A measure with no value for any of these schools is a row of "Not reported": leave it out (m10).
  const rows = data.rows.filter(r => r.cells.some(c => c.value != null));
  const groups = groupRows(rows);
  const fits = schools.length <= 4;
  const head = `<tr><th scope="col">Measure</th>${schools.map((s, i) => `<th scope="col">
      <div class="school-head"><div class="school-head-top"><span class="slot-num" aria-hidden="true">${i + 1}</span>
        <a href="${s.url}">${escapeHtml(s.name)}</a>${saveButton(s.id, s.name)}</div>
        <span class="place">${escapeHtml([placeText(s), s.type].filter(Boolean).join(" · "))}</span>
        ${(s.oversight || []).map(b => `<a class="badge oversight-badge" href="#oversight-notes">${escapeHtml(b.label)}</a>`).join("")}</div>
    </th>`).join("")}</tr>`;
  const body = groups.map(([title, rows]) => `<tr class="group-row"><th colspan="${schools.length + 1}" scope="colgroup"><span class="group-label">${title}</span></th></tr>`
    + rows.map(row => `<tr><th scope="row">${measureLabel(row)}</th>
      ${row.cells.map(c => `<td class="${c.best ? "best" : ""} ${c.worst ? "worst" : ""} ${c.value == null ? "missing" : ""}"><div class="cell">
        <div class="cell-top"><span class="cell-value">${escapeHtml(cellText(c, row.format))}</span>${cellTag(c)}</div>${cellBar(row, c)}</div></td>`).join("")}
    </tr>`).join("")).join("");
  const cards = groups.map(([title, rows]) => `<li class="measure-group-title" aria-hidden="true">${title}</li>`
    + rows.map(row => `<li class="surface-card measure-card"><h3>${escapeHtml(row.label)}</h3>
      ${row.better || row.note ? `<div>${row.better ? `<span class="measure-hint">${row.better === "lower" ? "Lower" : "Higher"} is better</span>` : ""}${row.note ? `<p class="measure-note">${escapeHtml(row.note)}</p>` : ""}</div>` : ""}
      <ul class="measure-rows">${row.cells.map((c, i) => `<li class="measure-row ${c.best ? "best" : ""} ${c.value == null ? "missing" : ""}">
        <span class="slot-num" aria-hidden="true">${i + 1}</span><span class="row-name">${escapeHtml(schools[i].name)}</span>
        <span class="row-value"><span class="cell-value">${escapeHtml(cellText(c, row.format))}</span>${cellTag(c)}</span>${cellBar(row, c)}</li>`).join("")}</ul>
    </li>`).join("")).join("");
  const sources = (data.data_years || []).map(d => d.text)
    .concat(rows.some(r => r.key === "rating") ? ["user reviews"] : []).join("; ");
  comparison.innerHTML = `<div class="comparison-head"><div><h2 class="title-2" id="comparison-title" tabindex="-1">Side by side</h2>
        <p>${schools.length} schools, ${rows.length} measures</p></div>${overLimitNote()}
      <ul class="legend" aria-label="How to read the table"><li><span class="badge positive">${ICON.check}Best</span> strongest on that measure</li>
        <li><span class="worst-word">${ICON.down}Weakest</span> weakest on that measure</li>
        <li>Bars start at zero</li></ul></div>
    <div class="table-scroll compare-scroll${fits ? " fits" : ""}" tabindex="0" role="region" aria-labelledby="comparison-title">
      <table class="data-table compare-table"><colgroup><col class="measure-col">${schools.map(() => "<col>").join("")}</colgroup>
        <thead>${head}</thead><tbody>${body}</tbody></table></div>
    <ul class="measure-cards">${cards}</ul>
    <div class="compare-notes">
      ${oversightNotes(data)}
      <p class="source-note">${ICON.source}<span>Sources: ${escapeHtml(sources)}. Confirm costs and deadlines with each school.</span></p>
    </div>`;
}

// Shown above the table when more schools are picked than the plan compares at once.
function overLimitNote() {
  if (picked.length <= MAX) return "";
  const extra = picked.slice(MAX).map(s => escapeHtml(s.name)).join(", ");
  const button = proComingSoon() ? notifyButtonHtml("pro", "link-btn") : `<a href="/pricing" data-upgrade>Compare up to 10 with Pro</a>`;
  return `<p class="callout info over-limit" role="status">Free compares ${MAX} schools at a time, so this shows the first ${MAX}. Remove one to see ${extra}. ${button}</p>`;
}

let compareDeferred = false;
async function loadComparison() {
  if (picked.length < 2) {
    comparison.hidden = true;
    lastData = null;
    return;
  }
  comparison.hidden = false;
  comparison.setAttribute("aria-busy", "true");
  comparison.innerHTML = `<div class="table-scroll compare-skeleton" aria-hidden="true">${'<span class="skeleton-block"></span>'.repeat(7)}</div>`;
  try {
    // More picked than the plan compares (a shared link with 4 on Free): compare the first MAX, keep every chip.
    const res = await fetch(`/api/compare?ids=${picked.slice(0, MAX).map(s => s.id).join(",")}`, {
      headers: session ? { Authorization: `Bearer ${session.access_token}` } : {},
    });
    const data = await res.json();
    if (!res.ok) {
      const detail = typeof data.detail === "object" && data.detail ? data.detail : { message: data.detail };
      throw Object.assign(new Error(detail.message || "Couldn't compare these schools."), { upgrade: detail.upgrade });
    }
    lastData = data;
    renderComparison(data);
    announce(`Comparison ready: ${data.schools.length} schools.`);
  } catch (err) {
    lastData = null;
    comparison.innerHTML = `<div class="callout danger compare-error" role="alert"><span>${escapeHtml(err.message)}</span>`
      + (err.upgrade ? `<a class="upgrade-cta" id="compare-upgrade" href="/pricing">Upgrade to Pro</a>` : "") + `</div>`;
    setUpgradeCta(document.getElementById("compare-upgrade"), "Upgrade to Pro");
  } finally {
    comparison.removeAttribute("aria-busy");
  }
}

let searchTimer = null;
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  const q = searchInput.value.trim();
  if (q.length < 2) { resultsEl.hidden = true; return; }
  searchTimer = setTimeout(async () => {
    let schools = [];
    try {
      ({ schools } = await (await fetch(`/api/schools/search?q=${encodeURIComponent(q)}`)).json());
    } catch {
      resultsEl.innerHTML = `<div class="no-results">We couldn't search right now. Check your connection and try again.</div>`;
      resultsEl.hidden = false;
      return;
    }
    const options = (schools || []).filter(s => !picked.some(p => p.id === s.id));
    searchResults = Object.fromEntries(options.map(s => [s.id, s]));
    resultsEl.innerHTML = options.length
      ? options.map(s => `<button type="button" role="option" aria-selected="false" data-pick="${s.id}">
          ${escapeHtml(s.name)}<span class="place">${escapeHtml(placeText(s))}</span></button>`).join("")
      : `<div class="no-results">No schools found. Try the official name, like "University of Michigan".</div>`;
    resultsEl.hidden = false;
  }, 200);
});
searchInput.addEventListener("keydown", event => {
  if (event.key === "Escape") resultsEl.hidden = true;
  if (event.key === "Enter") resultsEl.querySelector("button")?.click();
  if (event.key === "ArrowDown" && !resultsEl.hidden) {
    event.preventDefault();
    resultsEl.querySelector("button")?.focus();
  }
});
// Arrow keys move through the matches; Escape goes back to the search box.
resultsEl.addEventListener("keydown", event => {
  const options = [...resultsEl.querySelectorAll("button")];
  const at = options.indexOf(document.activeElement);
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const next = at + (event.key === "ArrowDown" ? 1 : -1);
    if (next < 0) searchInput.focus();
    else options[Math.min(next, options.length - 1)].focus();
  }
  if (event.key === "Escape") {
    resultsEl.hidden = true;
    searchInput.focus();
  }
});
document.addEventListener("click", event => {
  const option = event.target.closest("[data-pick]");
  if (option) addSchool(searchResults[option.dataset.pick]);
  const remove = event.target.closest("[data-remove]");
  if (remove) {
    const index = picked.findIndex(s => s.id === Number(remove.dataset.remove));
    const [gone] = picked.splice(index, 1);
    announce(`Removed ${gone.name}.`);
    update();
    (pickedEl.querySelector("[data-remove]") || searchInput).focus();
  }
  const add = event.target.closest("[data-add]");
  if (add) {
    const s = savedSchools.find(x => x.school_id === Number(add.dataset.add));
    addSchool({ id: s.school_id, name: s.name, city: s.city, state: s.state });
  }
  const heart = event.target.closest("#comparison .save-btn");
  if (heart) toggleSave(Number(heart.dataset.schoolId));
  if (!event.target.closest(".search")) resultsEl.hidden = true;
});

window.onPlanChanged = p => {
  MAX = p.limits?.compare_schools || 3;
  document.getElementById("pick-title").textContent = MAX > 3 ? `Pick 2 to ${MAX} schools` : "Pick 2 or 3 schools";
  renderPicked();
  if (compareDeferred && !authReady) { compareDeferred = false; loadComparison(); }  // no sign-in on this server
};

window.onAuthChanged = async () => {
  compareDeferred = false;
  loadComparison();
  savedSchools = [];
  if (session) {
    try { savedSchools = (await api("/me/favorites")).favorites; } catch { /* handled by api() */ }
  }
  renderFavorites();
};

async function start() {
  const ids = (new URLSearchParams(location.search).get("ids") || "").split(",").map(Number).filter(Boolean).slice(0, 10);
  if (ids.length) {
    const res = await fetch(`/api/schools/basic?ids=${ids.join(",")}`);
    if (res.ok) picked.push(...(await res.json()).schools);
  }
  // More schools than the free limit: wait for sign-in to finish so a Pro member's first request carries their
  // session (otherwise it is refused with 402 and the page flashes the upgrade message).
  if (picked.length > 3) { compareDeferred = true; renderPicked(); syncUrl(); } else update();
  initAuth();
}
start();
