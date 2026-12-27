/*
 * Professional workspace (frontend/workspace.html): student folders, per-student lists and notes, the dashboard
 * across students and family reports. Talks to /me/workspace/* (backend/workspace.py). No AI is used here.
 * Uses auth.js globals: session, authReady, api(), openAuth(), showDialog(), confirmDialog(), showToast(),
 * fieldError(), clearFieldErrors(), escapeHtml(); and product.js's renderHealthCheck().
 */
(() => {
  const $ = id => document.getElementById(id);
  const esc = text => escapeHtml(String(text ?? ""));
  const svg = path => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
  const ICON = {
    alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    db: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  };
  const GROUPS = { reach: "Reach", match: "Match", safety: "Safety" };
  const LEVEL = { warning: ["negative", "Important"], caution: ["accent", "Check"], info: ["outline", "Note"] };
  const money = v => `$${Math.max(0, Math.round(Number(v))).toLocaleString("en-US")}`;
  const pct = v => `${(Number(v) * 100).toFixed(1)}%`;
  const asDate = v => { const [y, m, d] = String(v).slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };
  const shortDate = v => asDate(v).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const stamp = v => new Date(/Z|[+-]\d\d:?\d\d$/.test(v) ? v : `${v}Z`);
  const daysFromToday = v => Math.round((asDate(v) - new Date(new Date().toDateString())) / 86400000);
  const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

  let accessInfo = null;
  let dash = null;
  let current = null;          // the open student's detail
  let sortKey = "name";
  let sortDir = 1;
  let range = "30";
  let deadlineLimit = 40;

  // ---------- Loading the right view ----------

  function show(view) {
    $("ws-loading").hidden = view !== "loading";
    $("ws-upsell").hidden = view !== "upsell";
    $("ws-app").hidden = view !== "app";
  }

  async function load() {
    if (typeof authReady !== "undefined" && !authReady) { showUpsell(null); return; }
    if (!session) { showUpsell(null); return; }
    try {
      accessInfo = await api("/me/workspace/access");
    } catch (err) {
      if (err.message !== "signed out") showUpsell(null, err.message);
      return;
    }
    if (!accessInfo.allowed) { showUpsell(accessInfo); return; }
    show("app");
    renderTrialBanner();
    route();
  }

  function showUpsell(info, error) {
    show("upsell");
    const status = $("upsell-status");
    const signedIn = Boolean(session);
    $("upsell-signin").hidden = signedIn;
    $("start-trial").hidden = !(signedIn && info?.trial_available);
    $("delete-all-lapsed").hidden = !(signedIn && info?.student_count);
    status.hidden = true;
    if (info?.reason === "trial_ended") {
      status.hidden = false;
      const kept = info.student_count
        ? ` Your ${plural(info.student_count, "student folder")} ${info.student_count === 1 ? "is" : "are"} kept until ${shortDate(info.kept_until)}, then deleted. You can delete ${info.student_count === 1 ? "it" : "them"} sooner below.`
        : "";
      status.textContent = `Your free trial ended on ${stamp(info.trial.ends_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}. Upgrade to Professional to keep using the workspace.${kept}`;
    }
    if (error) { status.hidden = false; status.textContent = error; }
  }

  $("start-trial").addEventListener("click", async event => {
    const button = event.currentTarget;
    const label = button.textContent;
    button.disabled = true; button.setAttribute("aria-busy", "true"); button.textContent = "Starting your trial…";
    $("trial-error").hidden = true;
    try {
      accessInfo = await api("/me/workspace/trial", { method: "POST" });
      showToast("Your 14-day trial has started.");
      load();
    } catch (err) {
      $("trial-error").textContent = err.message; $("trial-error").hidden = false;
    } finally {
      button.disabled = false; button.removeAttribute("aria-busy"); button.textContent = label;
    }
  });

  $("delete-all-lapsed").addEventListener("click", deleteEverything);

  async function deleteEverything() {
    const ok = await confirmDialog({ title: "Delete every student folder?", danger: true, confirmLabel: "Delete all folders",
      message: "This deletes every folder, school list, note and family report link in your workspace. It can't be undone." });
    if (!ok) return;
    try {
      const result = await api("/me/workspace", { method: "DELETE" });
      showToast(`Deleted ${plural(result.students, "student folder")}.`);
      load();
    } catch (err) { showToast(err.message); }
  }

  function renderTrialBanner() {
    const banner = $("trial-banner");
    if (accessInfo?.reason !== "trial") { banner.hidden = true; return; }
    const days = accessInfo.trial.days_left;
    banner.hidden = false;
    banner.innerHTML = `${svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>')}<span><b>Free trial: ${plural(days, "day")} left.</b>
      It ends on ${stamp(accessInfo.trial.ends_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}. Your folders stay
      for 90 days after that, so nothing is lost if you upgrade later. <a href="/pricing">See Professional</a></span>`;
  }

  function route() {
    const match = location.hash.match(/^#student\/([A-Za-z0-9_-]{8,40})$/);
    if (match) openStudent(match[1]);
    else openDashboard();
  }
  window.addEventListener("hashchange", () => { if (accessInfo?.allowed) route(); });

  // ---------- Dashboard ----------

  async function openDashboard() {
    $("view-student").hidden = true;
    $("view-dashboard").hidden = false;
    document.title = "Professional workspace · CollegeCopilot";
    try {
      dash = await api(`/me/workspace/dashboard?include_archived=${$("student-show").value === "archived" || $("student-show").value === "all"}`);
    } catch (err) {
      if (err.upgrade) { load(); return; }
      if (err.message !== "signed out") showToast(err.message);
      return;
    }
    renderCounts();
    renderStudents();
    renderDeadlines();
    if ($("ws-activity").open) loadActivity();
  }

  function renderCounts() {
    const c = dash.counts;
    const tile = (label, value, context) => `<div class="stat-tile"><dt class="stat-label">${label}</dt>
      <dd class="stat-value num">${value.toLocaleString("en-US")}</dd><dd class="stat-context">${context}</dd></div>`;
    $("ws-counts").innerHTML = [
      tile("Active students", c.students, c.archived ? `${c.archived.toLocaleString("en-US")} archived` : `Up to ${dash.max_students}`),
      tile("Schools on lists", c.schools, "Across active students"),
      tile("Deadlines in 30 days", c.deadlines_30_days, "On students' lists"),
      tile("Need a look", c.students_with_warnings, "Lists with an important warning"),
    ].join("");
  }

  function healthCell(s) {
    if (!s.school_count) return '<span class="muted-text">No schools yet</span>';
    if (!s.flag_count) return `<span class="badge positive">${svg(ICON.check)}No problems</span>`;
    const first = s.flags[0];
    const [cls, word] = LEVEL[first.level] || LEVEL.info;
    const more = s.flag_count > 1 ? ` <span class="muted-text">+${s.flag_count - 1} more</span>` : "";
    return `<span class="badge ${cls}">${word}</span> <span class="flag-title">${esc(first.title)}</span>${more}`;
  }

  function listCell(s) {
    if (!s.school_count) return '<span class="muted-text">Empty</span>';
    const dots = ["reach", "match", "safety"].map(c => s.categories[c]
      ? `<span class="cat-count cat-${c}"><span class="cat-dot" aria-hidden="true"></span>${s.categories[c]}<span class="sr-only"> ${GROUPS[c].toLowerCase()}</span></span>` : "").join("");
    return `<span class="num">${s.school_count}</span> <span class="cat-counts">${dots}</span>`;
  }

  function deadlineCell(d) {
    if (!d) return '<span class="muted-text">None upcoming</span>';
    const days = daysFromToday(d.date);
    const when = days === 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
    return `<span class="num">${shortDate(d.date)}</span><span class="cell-sub">${when} · ${esc(d.school)}</span>`;
  }

  function filteredStudents() {
    const query = $("student-search").value.trim().toLowerCase();
    const showWhich = $("student-show").value;
    let rows = dash.students.filter(s => {
      if (showWhich === "active" && s.archived) return false;
      if (showWhich === "archived" && !s.archived) return false;
      if (showWhich === "attention" && (s.archived || !s.warnings)) return false;
      if (!query) return true;
      return s.display_name.toLowerCase().includes(query) || String(s.grad_year || "").includes(query);
    });
    const key = {
      name: s => s.display_name.toLowerCase(),
      grad: s => s.grad_year || 9999,
      schools: s => s.school_count,
      health: s => -(s.warnings * 100 + s.cautions * 10 + s.flag_count),
      deadline: s => s.next_deadline ? s.next_deadline.date : "9999",
    }[sortKey];
    rows = rows.slice().sort((a, b) => {
      const x = key(a), y = key(b);
      return (x < y ? -1 : x > y ? 1 : a.display_name.localeCompare(b.display_name)) * sortDir;
    });
    return rows;
  }

  function renderStudents() {
    const rows = filteredStudents();
    const total = dash.students.filter(s => !s.archived).length;
    $("students-sub").textContent = total ? `${plural(total, "active student")}` : "";
    const empty = $("students-empty");
    const table = $("student-table").closest(".table-scroll");
    if (!dash.students.length) {
      table.hidden = true; empty.hidden = false;
      empty.innerHTML = `<span class="icon-tile">${svg(ICON.folder)}</span><h3>No students yet</h3>
        <p>Add your first student with a first name or initials. You can add scores, income range and a school list after.</p>
        <button type="button" class="btn btn-primary" data-add-student>${svg(ICON.plus)}Add a student</button>`;
      $("student-count").textContent = "No students yet.";
      return;
    }
    if (!rows.length) {
      table.hidden = true; empty.hidden = false;
      empty.innerHTML = `<h3>No matching students</h3><p>Try another name or show all students.</p>`;
      $("student-count").textContent = "No matching students.";
      return;
    }
    table.hidden = false; empty.hidden = true;
    $("student-rows").innerHTML = rows.map(s => `<tr${s.archived ? ' class="is-archived"' : ""}>
      <th scope="row"><a class="student-link" href="#student/${esc(s.id)}">${esc(s.display_name)}</a>${s.archived ? ' <span class="badge outline">Archived</span>' : ""}
        ${s.note_count ? `<span class="cell-sub">${plural(s.note_count, "note")}</span>` : ""}</th>
      <td class="num" data-label="Class">${s.grad_year || '<span class="muted-text">—</span>'}</td>
      <td data-label="List">${listCell(s)}</td>
      <td class="health-cell" data-label="Health check">${healthCell(s)}</td>
      <td data-label="Next deadline">${deadlineCell(s.next_deadline)}</td>
    </tr>`).join("");
    $("student-count").textContent = `Showing ${plural(rows.length, "student")}.`;
  }

  function renderDeadlines() {
    const list = $("deadline-list");
    const soon = new Date(new Date().toDateString()); soon.setDate(soon.getDate() + 30);
    let rows = dash.deadlines.filter(d => range === "passed" ? d.passed : !d.passed);
    if (range === "30") rows = rows.filter(d => asDate(d.date) <= soon);
    const shown = rows.slice(0, deadlineLimit);
    $("deadlines-more").hidden = rows.length <= deadlineLimit;
    $("deadlines-more").textContent = `Show more (${(rows.length - deadlineLimit).toLocaleString("en-US")} left)`;
    if (!rows.length) {
      const msg = range === "passed" ? "No deadlines passed in the last 60 days."
        : dash.counts.schools ? (range === "30" ? "Nothing due in the next 30 days." : "No upcoming deadlines in our data for these schools.")
        : "Deadlines appear here once students have schools on their lists.";
      list.innerHTML = `<li class="deadline-empty">${msg}</li>`;
    } else {
      list.innerHTML = shown.map(d => {
        const date = asDate(d.date);
        const days = daysFromToday(d.date);
        const when = d.passed ? "Passed" : days === 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
        return `<li class="deadline${d.passed ? " passed" : ""}${!d.passed && days <= 7 ? " soon" : ""}">
          <span class="dl-date" aria-hidden="true"><b>${date.toLocaleDateString("en-US", { month: "short" })}</b><span class="num">${date.getDate()}</span></span>
          <div class="dl-copy"><a href="#student/${esc(d.student_id)}">${esc(d.student)}</a>
            <span class="dl-school">${esc(d.school)}</span>
            <span class="dl-meta"><span class="sr-only">${shortDate(d.date)}, </span>${esc(d.label)} · ${when}</span></div>
          ${d.passed ? '<span class="badge outline">Passed</span>' : days <= 7 ? '<span class="badge accent">This week</span>' : ""}
        </li>`;
      }).join("");
    }
    const src = dash.deadline_source;
    $("deadline-source").innerHTML = `${svg(ICON.db)}<span>Source: ${esc(src.source)}${src.year ? `, ${esc(src.year)}` : ""}. Confirm dates with each school before applying.</span>`;
  }

  document.querySelectorAll(".sort-btn").forEach(btn => btn.addEventListener("click", () => {
    const key = btn.dataset.sort;
    sortDir = key === sortKey ? -sortDir : 1;
    sortKey = key;
    document.querySelectorAll("#student-table th").forEach(th => th.removeAttribute("aria-sort"));
    btn.closest("th").setAttribute("aria-sort", sortDir === 1 ? "ascending" : "descending");
    renderStudents();
  }));
  let searchTimer;
  $("student-search").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(renderStudents, 120); });
  $("student-show").addEventListener("change", () => {
    const needArchived = ["archived", "all"].includes($("student-show").value);
    if (needArchived && !dash.students.some(s => s.archived) && dash.counts.archived) openDashboard();
    else renderStudents();
  });
  document.querySelectorAll("[data-range]").forEach(chip => chip.addEventListener("click", () => {
    range = chip.dataset.range;
    deadlineLimit = 40;
    document.querySelectorAll("[data-range]").forEach(c => c.setAttribute("aria-pressed", String(c === chip)));
    renderDeadlines();
  }));
  $("deadlines-more").addEventListener("click", () => { deadlineLimit += 60; renderDeadlines(); });

  $("ws-activity").addEventListener("toggle", () => { if ($("ws-activity").open) loadActivity(); });
  async function loadActivity() {
    try {
      const { activity } = await api("/me/workspace/activity");
      const names = Object.fromEntries((dash?.students || []).map(s => [s.id, s.display_name]));
      $("activity-list").innerHTML = activity.length ? activity.map(a => `<li><span>${esc(a.label)}${
        a.student_ref ? `: ${names[a.student_ref] ? esc(names[a.student_ref]) : "a deleted folder"}` : ""}${a.detail ? ` <span class="muted-text">(${esc(a.detail)})</span>` : ""}</span>
        <time class="muted-text" datetime="${esc(a.created_at)}">${stamp(a.created_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</time></li>`).join("")
        : '<li class="muted-text">Nothing yet. Adding students, schools and reports shows here.</li>';
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
  }

  // ---------- Add or edit a student ----------

  const dialog = $("student-dialog");
  const form = $("student-form");
  let editing = null;
  const FIELD_IDS = { display_name: "sd-name", grad_year: "sd-grad", sat: "sd-sat", act: "sd-act", home_state: "sd-state",
                      home_zip: "sd-zip", income_bracket: "sd-income", budget: "sd-budget", intended_major: "sd-major" };

  (function fillYears() {
    // Seniors graduate next June once this school year has started (July on).
    const now = new Date();
    const first = now.getFullYear() + (now.getMonth() >= 6 ? 1 : 0);
    $("sd-grad").innerHTML = '<option value="">Not set</option>' +
      Array.from({ length: 6 }, (_, i) => first + i).map(y => `<option value="${y}">Class of ${y}</option>`).join("");
  })();

  function openStudentDialog(student = null) {
    editing = student;
    clearFieldErrors(form);
    $("sd-message").hidden = true;
    $("sd-title").textContent = student ? `Edit ${student.display_name}` : "Add a student";
    $("sd-submit").textContent = student ? "Save changes" : "Add student";
    for (const [field, id] of Object.entries(FIELD_IDS)) {
      const value = student ? student[field] : null;
      if (field === "grad_year" && value && ![...$(id).options].some(o => o.value === String(value))) {
        $(id).insertAdjacentHTML("beforeend", `<option value="${value}">Class of ${value}</option>`);
      }
      if (field === "budget" && value && ![...$(id).options].some(o => o.value === String(value))) {
        $(id).insertAdjacentHTML("beforeend", `<option value="${value}">Up to ${money(value)}</option>`);
      }
      $(id).value = value ?? "";
    }
    showDialog(dialog);
    $("sd-name").focus();
  }

  function readStudentForm() {
    const value = id => $(id).value.trim();
    const num = id => (value(id) === "" ? null : Number(value(id)));
    const body = {
      display_name: value("sd-name").replace(/\s+/g, " "), grad_year: num("sd-grad"), sat: num("sd-sat"), act: num("sd-act"),
      home_state: value("sd-state").toUpperCase() || null, home_zip: value("sd-zip") || null,
      income_bracket: value("sd-income") || null, budget: num("sd-budget"), intended_major: value("sd-major") || null,
    };
    const errors = {};
    const name = body.display_name;
    const tokens = name.split(" ").filter(Boolean);
    if (!name) errors.display_name = "Add a first name or initials.";
    else if (/[@\d]/.test(name) || tokens.length > 2 || (tokens.length === 2 && Math.min(...tokens.map(t => t.replace(/[^\p{L}]/gu, "").length)) > 2)) {
      errors.display_name = 'Use a first name or initials, like "Maya", "Maya R." or "M.R.", never a full name.';
    }
    if (body.sat !== null && !(Number.isInteger(body.sat) && body.sat >= 400 && body.sat <= 1600)) errors.sat = "Enter a whole number from 400 to 1,600.";
    if (body.act !== null && !(Number.isInteger(body.act) && body.act >= 1 && body.act <= 36)) errors.act = "Enter a whole number from 1 to 36.";
    if (body.home_state && !/^[A-Z]{2}$/.test(body.home_state)) errors.home_state = "Use the two-letter state code, like CA.";
    if (body.home_zip && !/^\d{5}$/.test(body.home_zip)) errors.home_zip = "Enter a 5-digit ZIP code.";
    return { body, errors };
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    clearFieldErrors(form);
    $("sd-message").hidden = true;
    const { body, errors } = readStudentForm();
    if (Object.keys(errors).length) {
      for (const [field, text] of Object.entries(errors)) fieldError($(FIELD_IDS[field]), text);
      $(FIELD_IDS[Object.keys(errors)[0]]).focus();
      return;
    }
    const button = $("sd-submit");
    const label = button.textContent;
    button.disabled = true; button.setAttribute("aria-busy", "true"); button.textContent = "Saving…";
    try {
      const path = editing ? `/me/workspace/students/${encodeURIComponent(editing.id)}` : "/me/workspace/students";
      const { student } = await api(path, { method: editing ? "PUT" : "POST", body: JSON.stringify(body) });
      dialog.close();
      showToast(editing ? "Saved." : `Added ${student.display_name}.`);
      if (editing) openStudent(student.id);
      else location.hash = `student/${student.id}`;
    } catch (err) {
      const match = Object.entries(FIELD_IDS).find(([field]) => err.field === field);
      if (match) { fieldError($(match[1]), err.message); $(match[1]).focus(); }
      else { $("sd-message").textContent = err.message; $("sd-message").hidden = false; }
    } finally {
      button.disabled = false; button.removeAttribute("aria-busy"); button.textContent = label;
    }
  });
  $("sd-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  $("add-student").addEventListener("click", () => openStudentDialog());
  document.addEventListener("click", event => { if (event.target.closest("[data-add-student]")) openStudentDialog(); });

  // ---------- One student's folder ----------

  async function openStudent(id, { focus = true } = {}) {
    $("view-dashboard").hidden = true;
    $("view-student").hidden = false;
    try {
      current = await api(`/me/workspace/students/${encodeURIComponent(id)}`);
    } catch (err) {
      if (err.upgrade) { load(); return; }
      if (err.message !== "signed out") { showToast(err.message === "Student not found" ? "That student folder wasn't found." : err.message); location.hash = ""; }
      return;
    }
    renderStudent();
    if (focus) { $("student-title").focus({ preventScroll: true }); window.scrollTo({ top: 0 }); }
  }

  function renderStudent() {
    const s = current.student;
    document.title = `${s.display_name} · Professional workspace · CollegeCopilot`;
    $("student-title").textContent = s.display_name;
    $("student-eyebrow").textContent = s.grad_year ? `Class of ${s.grad_year}` : "Student folder";
    const facts = [
      s.sat ? ["SAT", s.sat] : null, s.act ? ["ACT", s.act] : null,
      s.home_state || s.home_zip ? ["Home", [s.home_state, s.home_zip].filter(Boolean).join(" ")] : null,
      s.income_label ? ["Income", s.income_label] : null, s.budget != null ? ["Budget", `up to ${money(s.budget)}/yr`] : null,
      s.intended_major ? ["Major", s.intended_major] : null,
    ].filter(Boolean);
    $("student-facts").innerHTML = facts.length ? facts.map(([k, v]) => `<li><span>${k}</span> ${esc(v)}</li>`).join("")
      : '<li class="muted">No details yet. Add scores, an income range or a budget to price and place schools.</li>';
    $("archive-student").textContent = s.archived ? "Restore" : "Archive";
    $("archived-note").hidden = !s.archived;
    $("archived-note").textContent = s.archived ? "This student is archived: hidden from the dashboard and its deadlines. Restore to bring it back." : "";
    renderSchools();
    $("student-health").innerHTML = current.schools.length ? renderHealthCheck(current.health, { title: "List health check" }) : "";
    renderNotes();
    renderReports();
  }

  function renderSchools() {
    const box = $("school-list");
    const n = current.schools.length;
    const counts = ["reach", "match", "safety"].map(c => [c, current.schools.filter(s => s.category === c).length]).filter(([, k]) => k);
    $("list-sub").textContent = n ? `${plural(n, "school")} of ${current.limits.schools}${counts.length ? " · " + counts.map(([c, k]) => `${k} ${c}`).join(", ") : ""}${current.bracket ? ` · prices for income ${current.bracket}` : ""}` : "";
    if (!n) {
      box.innerHTML = `<div class="empty-panel"><h3>No schools yet</h3><p>Search for a college above, or let us suggest reach, match and safety schools from this student's details.</p></div>`;
      return;
    }
    const priceLabel = current.bracket ? "Net price/yr" : "Avg. net price/yr";
    const order = { reach: 0, match: 1, safety: 2 };
    const rows = current.schools.slice().sort((a, b) => (order[a.category] ?? 3) - (order[b.category] ?? 3));
    box.innerHTML = `<div class="table-scroll school-list-wrap"><table class="data-table school-table">
      <caption class="sr-only">${esc(current.student.display_name)}'s schools</caption>
      <thead><tr><th scope="col">School</th><th scope="col">Group and admit rate</th><th scope="col" class="num">${priceLabel}</th>
        <th scope="col">Next deadline</th><th scope="col"><span class="sr-only">Remove</span></th></tr></thead>
      <tbody>${rows.map(schoolRow).join("")}</tbody></table></div>
      <p class="source-note">${svg(ICON.db)}<span>Source: U.S. Department of Education, College Scorecard and IPEDS; deadlines from colleges' own admissions pages. Net price is after grants for students who get federal aid.</span></p>`;
  }

  function schoolRow(s) {
    const group = s.category ? `<span class="badge outline cat cat-${s.category}"><span class="cat-dot" aria-hidden="true"></span>${GROUPS[s.category]}</span>` : '<span class="muted-text">Not placed</span>';
    const price = s.net_price != null ? `${money(s.net_price)}${s.net_price_is_estimate ? ' <span class="badge accent">Estimate</span>' : ""}${current.student.budget != null && s.net_price > current.student.budget ? '<span class="cell-sub over">Over budget</span>' : ""}` : '<span class="missing">Not reported</span>';
    const admit = s.open_admission ? "Open admission" : s.admission_rate != null ? `Admits ${pct(s.admission_rate)}` : "Admission rate not reported";
    const next = (s.deadlines || []).find(d => !d.passed && d.date);
    const deadline = next ? `<span class="num">${shortDate(next.date)}</span><span class="cell-sub">${esc(next.label)}</span>`
      : (s.deadlines || []).length ? '<span class="muted-text">Passed</span>' : '<span class="muted-text">Not in our data</span>';
    const badges = (s.oversight || []).map(b => `<span class="badge ${b.level === "warning" ? "negative" : "outline"}" title="${esc(b.text)}">${esc(b.label)}</span>`).join(" ");
    return `<tr><th scope="row"><a href="/school/${s.id}">${esc(s.name)}</a><span class="cell-sub">${esc([s.city, s.state].filter(Boolean).join(", "))}${s.ownership ? " · " + esc(s.ownership) : ""}</span>${badges ? `<span class="cell-badges">${badges}</span>` : ""}</th>
      <td data-label="Group">${group}<span class="cell-sub">${admit}</span></td><td class="num" data-label="Net price/yr">${price}</td><td data-label="Next deadline">${deadline}</td>
      <td class="remove-cell"><button type="button" class="icon-btn remove-school" data-remove="${s.id}" aria-label="Remove ${esc(s.name)}">${svg(ICON.trash)}</button></td></tr>`;
  }

  async function addSchool(id, button) {
    try {
      if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); }
      const { added } = await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/schools/${Number(id)}`, { method: "PUT" });
      showToast(added ? "Added to the list." : "Already on the list.");
      await openStudent(current.student.id, { focus: false });
      return true;
    } catch (err) { if (err.message !== "signed out") showToast(err.message); return false; }
    finally { if (button) { button.disabled = false; button.removeAttribute("aria-busy"); } }
  }

  $("school-list").addEventListener("click", async event => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;
    try {
      await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/schools/${Number(button.dataset.remove)}`, { method: "DELETE" });
      showToast("Removed from the list.");
      await openStudent(current.student.id, { focus: false });
      $("school-search").focus();
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
  });

  // School search (combobox)
  const search = $("school-search");
  const results = $("school-results");
  let searchSeq = 0;
  let active = -1;
  function closeResults() { results.hidden = true; search.setAttribute("aria-expanded", "false"); search.removeAttribute("aria-activedescendant"); active = -1; }
  let schoolTimer;
  search.addEventListener("input", () => {
    clearTimeout(schoolTimer);
    const q = search.value.trim();
    if (q.length < 2) { closeResults(); return; }
    schoolTimer = setTimeout(async () => {
      const seq = ++searchSeq;
      const res = await fetch(`/api/schools/search?q=${encodeURIComponent(q)}`).then(r => r.json()).catch(() => ({}));
      if (seq !== searchSeq) return;
      const found = res.schools || res.results || [];
      const onList = new Set(current.schools.map(s => s.id));
      results.innerHTML = found.length ? found.map((s, i) => `<li role="option" id="opt-${i}" data-id="${s.id}" aria-selected="false"${onList.has(s.id) ? ' aria-disabled="true"' : ""}>
          <b>${esc(s.name)}</b><span>${esc([s.city, s.state].filter(Boolean).join(", "))}${onList.has(s.id) ? " · on the list" : ""}</span></li>`).join("")
        : '<li class="combo-empty" role="option" aria-disabled="true">No matching colleges</li>';
      results.hidden = false; search.setAttribute("aria-expanded", "true"); active = -1;
    }, 180);
  });
  search.addEventListener("keydown", event => {
    const options = [...results.querySelectorAll('[role="option"]:not([aria-disabled="true"])')];
    if (event.key === "Escape") { closeResults(); return; }
    if (!options.length || results.hidden) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      active = (active + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
      options.forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
      search.setAttribute("aria-activedescendant", options[active].id);
      options[active].scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      pick(options[active]);
    }
  });
  results.addEventListener("click", event => { const o = event.target.closest('[role="option"]'); if (o && o.getAttribute("aria-disabled") !== "true") pick(o); });
  document.addEventListener("click", event => { if (!event.target.closest(".combo")) closeResults(); });
  async function pick(option) {
    closeResults();
    search.value = "";
    if (await addSchool(option.dataset.id)) search.focus();
  }

  // Suggestions from the list builder
  $("suggest-btn").addEventListener("click", () => {
    const panel = $("suggest-panel");
    panel.hidden = !panel.hidden;
    $("suggest-btn").setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) $("sg-ownership").focus();
  });
  $("suggest-form").addEventListener("submit", async event => {
    event.preventDefault();
    const out = $("suggest-results");
    const button = $("suggest-go");
    const distance = $("sg-distance").value;
    if (distance && !current.student.home_zip) { out.innerHTML = '<p class="callout note">Add a home ZIP to this student to filter by distance.</p>'; return; }
    button.disabled = true; button.setAttribute("aria-busy", "true");
    out.innerHTML = '<p class="muted-text">Finding schools…</p>';
    try {
      const body = { ownership: $("sg-ownership").value, size: $("sg-size").value, test_optional: $("sg-testopt").checked,
                     max_distance_miles: distance ? Number(distance) : null };
      const res = await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/suggest`, { method: "POST", body: JSON.stringify(body) });
      const onList = new Set(res.on_list);
      out.innerHTML = ["reach", "match", "safety"].map(c => `<div class="sg-group"><h3 class="sg-title"><span class="cat cat-${c}"><span class="cat-dot" aria-hidden="true"></span></span>${GROUPS[c]} <span class="muted-text">(${res[c].length})</span></h3>
        ${res[c].length ? `<ul class="sg-list">${res[c].map(s => `<li><div><a href="/school/${s.id}">${esc(s.name)}</a><span class="cell-sub">${esc(s.state || "")}${s.net_price != null ? " · " + money(s.net_price) + "/yr" : ""}${s.admission_rate != null ? " · admits " + pct(s.admission_rate) : ""}</span></div>
          <button type="button" class="btn btn-secondary btn-sm" data-add="${s.id}"${onList.has(s.id) ? " disabled" : ""}>${onList.has(s.id) ? "On the list" : `Add<span class="sr-only"> ${esc(s.name)}</span>`}</button></li>`).join("")}</ul>` : '<p class="muted-text">None match these filters.</p>'}</div>`).join("")
        + (res.notes?.length ? `<ul class="sg-notes">${res.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : "");
    } catch (err) {
      out.innerHTML = `<p class="callout danger">${esc(err.message)}</p>`;
    } finally { button.disabled = false; button.removeAttribute("aria-busy"); }
  });
  $("suggest-results").addEventListener("click", async event => {
    const button = event.target.closest("[data-add]");
    if (!button) return;
    const name = button.closest("li").querySelector("a").textContent;
    if (await addSchool(button.dataset.add, button)) {
      const again = [...$("suggest-results").querySelectorAll("[data-add]")].find(b => b.dataset.add === button.dataset.add);
      if (again) { again.disabled = true; again.textContent = "On the list"; again.focus(); }
      $("student-count").textContent = `${name} added.`;
    }
  });

  // Notes
  function renderNotes() {
    $("note-list").innerHTML = current.notes.length ? current.notes.map(n => `<li class="note" data-note="${n.id}">
      <p class="note-text">${n.locked ? '<span class="muted-text">This note can\'t be read with the current encryption key.</span>' : esc(n.text)}</p>
      <div class="note-foot"><time class="muted-text" datetime="${esc(n.updated_at)}">${stamp(n.updated_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}</time>
        ${n.locked ? "" : `<button type="button" class="link-btn" data-edit-note="${n.id}">Edit</button>`}
        <button type="button" class="link-btn danger" data-delete-note="${n.id}">Delete</button></div></li>`).join("")
      : '<li class="muted-text note-empty">No notes yet.</li>';
  }

  $("note-form").addEventListener("submit", async event => {
    event.preventDefault();
    const box = $("note-text");
    clearFieldErrors($("note-form"));
    if (!box.value.trim()) { fieldError(box, "Write something first."); box.focus(); return; }
    try {
      await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/notes`, { method: "POST", body: JSON.stringify({ text: box.value }) });
      box.value = "";
      await openStudent(current.student.id, { focus: false });
      showToast("Note saved.");
      box.focus();
    } catch (err) { if (err.message !== "signed out") { fieldError(box, err.message); box.focus(); } }
  });

  $("note-list").addEventListener("click", async event => {
    const del = event.target.closest("[data-delete-note]");
    const ed = event.target.closest("[data-edit-note]");
    if (del) {
      const ok = await confirmDialog({ title: "Delete this note?", message: "It can't be undone.", confirmLabel: "Delete note", danger: true });
      if (!ok) return;
      try {
        await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/notes/${Number(del.dataset.deleteNote)}`, { method: "DELETE" });
        await openStudent(current.student.id, { focus: false });
        showToast("Note deleted.");
        $("note-text").focus();
      } catch (err) { if (err.message !== "signed out") showToast(err.message); }
    } else if (ed) {
      const item = ed.closest(".note");
      const note = current.notes.find(n => String(n.id) === ed.dataset.editNote);
      item.innerHTML = `<form class="note-edit" novalidate><label class="sr-only" for="edit-${note.id}">Edit note</label>
        <textarea class="textarea input" id="edit-${note.id}" rows="3" maxlength="4000" aria-describedby="edit-${note.id}-error">${esc(note.text)}</textarea>
        <span class="field-error" id="edit-${note.id}-error" hidden></span>
        <div class="note-foot"><button type="submit" class="btn btn-secondary btn-sm">Save</button><button type="button" class="link-btn" data-cancel>Cancel</button></div></form>`;
      const area = item.querySelector("textarea");
      area.focus();
      item.querySelector("[data-cancel]").addEventListener("click", () => renderNotes());
      item.querySelector("form").addEventListener("submit", async e => {
        e.preventDefault();
        try {
          await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/notes/${note.id}`, { method: "PUT", body: JSON.stringify({ text: area.value }) });
          await openStudent(current.student.id, { focus: false });
          showToast("Note saved.");
        } catch (err) { if (err.message !== "signed out") { fieldError(area, err.message); area.focus(); } }
      });
    }
  });

  // Family reports
  function renderReports() {
    const list = $("report-links");
    list.innerHTML = current.reports.length ? current.reports.map(r => `<li><div><b>${plural(r.school_count, "school")}</b>
      <span class="cell-sub">Made ${stamp(r.created_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })} · works until ${stamp(r.expires_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}</span></div>
      <button type="button" class="btn btn-ghost btn-sm" data-revoke="${r.id}">Turn off</button></li>`).join("")
      : '<li class="muted-text">No active links. Use "Family report" to make one.</li>';
  }

  $("make-report").addEventListener("click", async event => {
    const button = event.currentTarget;
    const label = button.innerHTML;
    button.disabled = true; button.setAttribute("aria-busy", "true"); button.textContent = "Making the report…";
    try {
      const created = await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/reports`, { method: "POST" });
      $("rd-url").value = created.url;
      $("rd-open").href = created.url;
      $("rd-help").textContent = `Anyone with this link can open the report until ${stamp(created.expires_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}. It shows the schools, costs for the income range, deadlines and sources, never the student's name. You can turn it off anytime in this folder.`;
      $("rd-message").hidden = true;
      showDialog($("report-dialog"));
      $("rd-copy").focus();
      await openStudent(current.student.id, { focus: false });
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
    finally { button.disabled = false; button.removeAttribute("aria-busy"); button.innerHTML = label; }
  });
  $("rd-copy").addEventListener("click", async () => {
    const msg = $("rd-message");
    try { await navigator.clipboard.writeText($("rd-url").value); msg.textContent = "Link copied."; }
    catch { $("rd-url").select(); msg.textContent = "Select the link and copy it."; }
    msg.hidden = false;
  });
  $("rd-close").addEventListener("click", () => $("report-dialog").close());
  $("report-links").addEventListener("click", async event => {
    const button = event.target.closest("[data-revoke]");
    if (!button) return;
    const ok = await confirmDialog({ title: "Turn off this link?", message: "Anyone who has it will see that the report is no longer available.", confirmLabel: "Turn off", danger: true });
    if (!ok) return;
    try {
      await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/reports/${Number(button.dataset.revoke)}`, { method: "DELETE" });
      await openStudent(current.student.id, { focus: false });
      showToast("Link turned off.");
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
  });

  // Edit, archive, delete
  $("edit-student").addEventListener("click", () => openStudentDialog(current.student));
  const menuBtn = $("student-menu-btn");
  const menu = $("student-menu");
  const setMenu = open => { menu.hidden = !open; menuBtn.setAttribute("aria-expanded", String(open)); if (open) menu.querySelector("button").focus(); };
  menuBtn.addEventListener("click", () => setMenu(menu.hidden));
  document.addEventListener("click", event => { if (!event.target.closest(".menu-wrap")) menu.hidden = true; });
  menu.addEventListener("keydown", event => { if (event.key === "Escape") { setMenu(false); menuBtn.focus(); } });
  $("archive-student").addEventListener("click", async () => {
    setMenu(false);
    const archived = current.student.archived;
    try {
      await api(`/me/workspace/students/${encodeURIComponent(current.student.id)}/${archived ? "restore" : "archive"}`, { method: "POST" });
      showToast(archived ? "Restored." : "Archived. It's hidden from the dashboard.");
      await openStudent(current.student.id, { focus: false });
      menuBtn.focus();
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
  });
  $("delete-student").addEventListener("click", async () => {
    setMenu(false);
    const s = current.student;
    const ok = await confirmDialog({ title: `Delete ${s.display_name}'s folder?`, danger: true, confirmLabel: "Delete folder",
      message: `This deletes the folder, its school list (${plural(current.schools.length, "school")}), ${plural(current.notes.length, "note")} and any family report links. It can't be undone. Archive it instead to keep it out of the way.` });
    if (!ok) { menuBtn.focus(); return; }
    try {
      await api(`/me/workspace/students/${encodeURIComponent(s.id)}`, { method: "DELETE" });
      showToast("Folder deleted.");
      location.hash = "";
    } catch (err) { if (err.message !== "signed out") showToast(err.message); }
  });
  $("back-link").addEventListener("click", event => { event.preventDefault(); location.hash = ""; });

  // ---------- Start ----------

  show("loading");
  // auth.js calls onAuthChanged once Supabase has restored the session, and again on sign-in and sign-out.
  window.onAuthChanged = event => { if (event !== "TOKEN_REFRESHED" && event !== "USER_UPDATED") load(); };
  initAuth().then(() => { if (!authReady) load(); });  // sign-in not set up on this server: show the overview
})();
