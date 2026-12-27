// school.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
    // /school/{id}/{slug} (the canonical URL) or /school/{id}
    const schoolId = Number((location.pathname.match(/^\/school\/(\d+)/) || [])[1]);
    const root = document.getElementById("profile");
    let profile = null;
    let myReview = null;

    const DEADLINE_LABELS = {
      early_decision: "Early Decision", early_decision_2: "Early Decision II", early_action: "Early Action",
      restrictive_early_action: "Restrictive Early Action", regular: "Regular Decision", rolling: "Rolling admission",
      priority: "Priority deadline",
    };

    const NR = "Not reported";
    const has = v => v != null && v !== "";
    const show = {
      pct: v => (has(v) ? `${(Number(v) * 100).toFixed(1)}%` : NR),
      money: v => (has(v) ? "$" + Math.round(Number(v)).toLocaleString() : NR),
      int: v => (has(v) ? Math.round(Number(v)).toLocaleString() : NR),
      ratio: v => (has(v) ? Number(v) + ":1" : NR),
      day: v => new Date(v + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }),
    };
    // Negative net price: grants are larger than the cost.
    const netPrice = v => (has(v) && Number(v) < 0 ? "$0" : show.money(v));

    const svg = d => '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">' + d + "</svg>";
    const ICON = {
      db: svg('<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>'),
      heart: svg('<path d="M12 20s-7-4.4-8.6-8.7C2.2 8 4 5 7.2 5c2 0 3.4 1.1 4.8 2.7C13.4 6.1 14.8 5 16.8 5 20 5 21.8 8 20.6 11.3 19 15.6 12 20 12 20z"/>'),
      external: svg('<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'),
      compare: svg('<path d="M12 4v16M6 8l-3 6a3 3 0 0 0 6 0zM18 8l-3 6a3 3 0 0 0 6 0zM6 8h12"/>'),
      layers: svg('<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>'),
      chat: svg('<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 19.5l1.4-4.6A7.5 7.5 0 1 1 20 11.5z"/>'),
      calendar: svg('<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>'),
      lock: svg('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'),
      info: svg('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'),
      search: svg('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'),
      close: svg('<path d="M6 6l12 12M18 6 6 18"/>'),
      cap: svg('<path d="M2 9.5 12 5l10 4.5-10 4.5z"/><path d="M6 11.5V16c0 1.5 2.7 3 6 3s6-1.5 6-3v-4.5M22 9.5V15"/>'),
      star: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/></svg>',
    };

    function stars(rating) {
      const full = Math.round(Number(rating) || 0);
      return '<span class="stars" role="img" aria-label="' + full + ' out of 5 stars">'
        + Array.from({ length: 5 }, (_, i) => '<span class="' + (i < full ? "on" : "off") + '">' + ICON.star + "</span>").join("") + "</span>";
    }

    // Years for each source line: "College Scorecard 2024-25", from the API's data_years.
    function yearOf(name) {
      const found = (profile?.data_years || []).find(d => d.source === name);
      return found ? name + " " + found.year : name;
    }
    function source(text) {
      return '<p class="source-note">' + ICON.db + "<span>Source: " + escapeHtml(text) + "</span></p>";
    }

    function tile(label, value, context = "", extraClass = "") {
      const missing = value === NR;
      return '<div class="stat-tile ' + extraClass + '"><span class="stat-label">' + label + '</span><span class="stat-value' + (missing ? " missing" : "") + '">'
        + escapeHtml(value) + "</span>" + (context ? '<span class="stat-context">' + context + "</span>" : "") + "</div>";
    }

    function sectionHead(id, title, sub = "", extra = "") {
      return '<div class="sec-head"><div><h2 class="title-2" id="' + id + '-title">' + title + "</h2>"
        + (sub ? '<p class="sec-sub">' + sub + "</p>" : "") + "</div>" + extra + "</div>";
    }
    const section = (id, html, label) => '<section class="surface-card profile-sec" id="' + id + '" aria-labelledby="' + id + '-title">' + html + "</section>";

    function savePillLabel(saved) {
      return ICON.heart + "<span>" + (saved ? "Saved to My Schools" : "Save to My Schools") + "</span>";
    }

    function notFound(message) {
      return '<div class="container"><div class="empty-panel error-state"><span class="icon-tile">' + ICON.search + "</span>"
        + "<h1 class='title-2'>" + escapeHtml(message) + "</h1><p>Search for another school, or ask a question about any U.S. college.</p>"
        + '<a class="btn btn-primary" href="/chat">Ask a question</a></div></div>';
    }

    // ---------- Hero and summary ----------

    function renderHero(p) {
      const s = p.stats;
      const photo = p.photo
        ? '<img src="' + escapeHtml(p.photo.image_url) + '" alt="Campus of ' + escapeHtml(p.name) + '" fetchpriority="high" decoding="async">'
        : '<svg class="hero-pattern" viewBox="0 0 400 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><path d="M60 200v-50M120 200v-90M180 200v-130M240 200v-70M300 200v-110M360 200v-40" stroke-width="22" stroke-linecap="round" fill="none"/></svg>';
      const place = [p.city, p.state].filter(Boolean).join(", ");
      const meta = [place, p.type, p.locale ? p.locale.replace(":", " ·") : null].filter(Boolean).map(escapeHtml).join('<span aria-hidden="true"> · </span>');
      const credit = p.photo
        ? '<p class="credit">Photo: ' + escapeHtml([p.photo.artist, p.photo.license].filter(Boolean).join(", "))
          + ' · <a href="' + escapeHtml(p.photo.file_page_url || "https://commons.wikimedia.org") + '" target="_blank" rel="noopener">Wikimedia Commons</a></p>'
        : "";
      const saved = favorites.has(p.id);
      const tags = [p.hbcu ? "HBCU" : null, p.religious_affiliation, ...(p.designations || [])].filter(Boolean)
        .map(t => '<span class="badge primary">' + escapeHtml(t) + "</span>").join("")
        + (p.oversight || []).map(b => '<a class="badge oversight-badge" href="#sec-oversight">' + escapeHtml(b.label) + "</a>").join("");
      const score = p.score ? '<span class="hero-score"><b>' + Number(p.score.score).toFixed(1) + "</b> CollegeCopilot Score · #"
        + Number(p.score.rank).toLocaleString() + " of " + Number(p.score.out_of).toLocaleString() + "</span>" : "";
      return '<section class="hero-wrap container" aria-labelledby="school-name">'
        + '<div class="hero' + (p.photo ? " has-photo" : "") + '">' + photo
        + '<div class="hero-text"><p class="hero-eyebrow">' + escapeHtml(p.carnegie || "College profile") + "</p>"
        + '<h1 id="school-name">' + escapeHtml(p.name) + "</h1>"
        + '<p class="hero-meta">' + meta + (s.undergraduates ? '<span aria-hidden="true"> · </span>' + show.int(s.undergraduates) + " undergraduates" : "") + "</p>" + score + "</div></div>"
        + credit
        + '<div class="hero-actions">'
        + '<button type="button" class="save-pill btn btn-secondary btn-sm" data-school-id="' + p.id + '" aria-pressed="' + saved + '">' + savePillLabel(saved) + "</button>"
        + (p.website ? '<a class="btn btn-secondary btn-sm" href="' + escapeHtml(p.website) + '" target="_blank" rel="noopener">' + ICON.external + "Official website<span class='sr-only'> (opens in a new tab)</span></a>" : "")
        + '<a class="btn btn-secondary btn-sm" href="/compare?ids=' + p.id + '">' + ICON.compare + "Compare</a>"
        + '<a class="btn btn-secondary btn-sm" href="/chat?q=' + encodeURIComponent("Find 5 schools similar to " + p.name) + '">' + ICON.layers + "Similar schools</a>"
        + '<a class="btn btn-ghost btn-sm" href="/chat?q=' + encodeURIComponent("Tell me about " + p.name) + '">' + ICON.chat + "Ask about it</a>"
        + "</div>"
        + (tags ? '<div class="hero-tags">' + tags + "</div>" : "")
        + "</section>";
    }

    function renderGlance(p) {
      const s = p.stats;
      const item = (label, value, context) => '<div class="glance-item"><dt>' + label + "</dt><dd class='" + (value === NR ? "missing" : "") + "'>" + escapeHtml(value) + "</dd>"
        + (context ? '<dd class="glance-context">' + context + "</dd>" : "") + "</div>";
      const accept = s.acceptance_rate == null && p.admissions?.applicants_total == null ? NR : show.pct(s.acceptance_rate);
      return '<div class="container"><dl class="glance" aria-label="At a glance">'
        + item("Acceptance rate", accept, p.admissions?.applicants_total ? show.int(p.admissions.applicants_total) + " applied" : "")
        + item("Graduation rate", show.pct(s.graduation_rate), s.graduation_window || "within 150% of normal time")
        + item("Average net price", netPrice(s.net_price), "per year, after grants")
        + item("Median earnings", show.money(s.median_earnings), "10 years after starting")
        + item("Students", show.int(s.students), s.student_faculty_ratio ? show.ratio(s.student_faculty_ratio) + " students per faculty" : "")
        + "</dl></div>";
    }

    const NAV = [["sec-overview", "Overview"], ["sec-cost", "Cost"], ["sec-admissions", "Admissions"], ["sec-cds", "GPA and early rounds"], ["sec-outcomes", "Outcomes"], ["sec-pseo", "Earnings by major"],
      ["sec-majors", "Majors"], ["sec-safety", "Safety"], ["sec-athletics", "Athletics"], ["sec-deadlines", "Deadlines"],
      ["reviews", "Reviews"], ["sec-sources", "Sources"]];
    function renderNav() {
      return '<nav class="sec-nav" aria-label="On this page"><div class="container"><ul>'
        + NAV.map(([id, label]) => '<li><a class="chip" href="#' + id + '">' + label + "</a></li>").join("") + "</ul></div></nav>";
    }

    // ---------- Sections ----------

    // ---------- Closed school, Common Data Set and Census PSEO ----------

    // Federal Student Aid lists the school as closed: a clear banner at the top (the page stays findable).
    function renderClosed(p) {
      const c = p.closed;
      if (!c) return "";
      return '<div class="container"><div class="closed-banner" role="alert"><span class="closed-icon" aria-hidden="true">'
        + svg('<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>') + "</span><div><p class=\"closed-title\"><b>This school is closed.</b></p>"
        + "<p>" + escapeHtml(c.text) + "</p>"
        + '<p class="source-note">' + ICON.db + "<span>Source: " + escapeHtml(c.source) + (c.date_text ? ", closed " + escapeHtml(c.date_text) : "")
        + ' · <a href="' + escapeHtml(c.url) + '" target="_blank" rel="noopener">Official list<span class="sr-only"> (opens in a new tab)</span></a>'
        + ' · <a href="' + escapeHtml(c.discharge_url) + '" target="_blank" rel="noopener">Closed school loan discharge<span class="sr-only"> (opens in a new tab)</span></a></span></p>'
        + "</div></div></div>";
    }

    const pct100 = v => (has(v) ? Number(v).toFixed(1).replace(/\.0$/, "") + "%" : NR);
    function cdsSource(c, url) {
      const link = url || c.source_url;
      return '<p class="source-note">' + ICON.db + "<span>Source: " + escapeHtml(p_name()) + ", Common Data Set " + escapeHtml(c.year || "")
        + (link ? ' · <a href="' + escapeHtml(link) + '" target="_blank" rel="noopener">College\'s own file<span class="sr-only"> (opens in a new tab)</span></a>' : "")
        + (c.retrieved_on ? " · retrieved " + escapeHtml(show.day(String(c.retrieved_on).slice(0, 10))) : "") + "</span></p>";
    }
    const p_name = () => profile?.name || "The college";

    function bandBars(items, label) {
      const vals = items.map(b => (has(b.pct) ? Number(b.pct) : null));
      const max = Math.max(1, ...vals.filter(v => v != null));
      return '<div class="rank-bars" role="group" aria-label="' + label + '">' + items.map((b, i) => '<div class="rank-row"><span class="rank-name">' + escapeHtml(b.label) + "</span>"
        + (vals[i] == null ? '<span class="rank-track"></span><span class="rank-value missing">' + NR + "</span>"
          : '<span class="rank-track"><span class="rank-fill" style="width:' + (vals[i] / max * 100).toFixed(1) + '%"></span></span><span class="rank-value">' + pct100(vals[i]) + "</span>")
        + "</div>").join("") + "</div>";
    }

    // Common Data Set: GPA, early decision/action, waitlist, admission factors, transfers (each college's own file).
    function renderCds(p) {
      const c = p.cds;
      const head = sectionHead("sec-cds", "Admissions detail", "From the college's own Common Data Set" + (c && c.year ? " (" + escapeHtml(c.year) + ")" : "") + ".");
      if (!c || !c.year) {
        return section("sec-cds", head + '<p class="not-reported">Common Data Set detail (GPA, early decision, waitlist, admission factors, transfers): ' + NR
          + ". We only show it when the college's own file passed our checks.</p>");
      }
      const g = c.gpa || {}, ed = c.early_decision || {}, ea = c.early_action || {}, w = c.waitlist || {}, t = c.transfers || {};
      const gpa = (g.bands || []).length ? '<h3 class="block-title">High school GPA of enrolled first-years</h3>' + bandBars(g.bands, "GPA distribution chart")
        : '<p class="not-reported">GPA distribution: ' + NR + ".</p>";
      const factors = (c.factors || []).length
        ? '<h3 class="block-title">What counts in admission</h3><dl class="factor-list">' + c.factors.map(f => '<div><dt>' + escapeHtml(f.label) + "</dt><dd><span class=\"badge"
          + (f.level === "Very important" ? " accent" : f.level === "Not considered" ? " outline" : " primary") + '">' + escapeHtml(f.level || NR) + "</span></dd></div>").join("") + "</dl>"
        : '<p class="not-reported">Admission factors: ' + NR + ".</p>";
      return section("sec-cds", head
        + '<div class="stat-grid cols-4">'
        + tile("Average high school GPA", has(g.average) ? Number(g.average).toFixed(2) : NR, has(g.submitted_pct) ? pct100(g.submitted_pct) + " sent a GPA" : "")
        + tile("Early decision acceptance", show.pct(ed.rate), has(ed.applicants) ? show.int(ed.admits) + " of " + show.int(ed.applicants) + " admitted" : "")
        + tile("Early action acceptance", show.pct(ea.rate), has(ea.applicants) ? show.int(ea.admits) + " of " + show.int(ea.applicants) + " admitted" : "")
        + tile("Admitted from waitlist", show.int(w.admitted), has(w.offered) ? show.int(w.offered) + " offered a spot" + (has(w.accepted) ? ", " + show.int(w.accepted) + " accepted" : "") : "")
        + "</div>"
        + gpa
        + '<div class="stat-grid cols-4">'
        + tile("Top 10% of class", pct100(c.class_rank?.rank_top_tenth_pct), has(c.class_rank?.rank_submitted_pct) ? "of the " + pct100(c.class_rank.rank_submitted_pct) + " who sent a rank" : "")
        + tile("Transfer applicants", show.int(t.applicants))
        + tile("Transfer acceptance", show.pct(t.rate), has(t.admits) ? show.int(t.admits) + " admitted" : "")
        + tile("Transfers enrolled", show.int(t.enrolled))
        + "</div>"
        + factors
        + '<p class="callout note">' + ICON.info + "<span>Common Data Set numbers are the college's own report for the year shown, copied from its file and checked against federal data. Empty means not reported or not confirmed, never zero.</span></p>"
        + cdsSource(c) + (c.transfer_source_url && c.transfer_source_url !== c.source_url ? cdsSource(c, c.transfer_source_url).replace("College's own file", "Transfer section") : ""));
    }

    // Aid generosity from the Common Data Set (section H): share of need met, packages, merit aid.
    function renderAidGenerosity(p) {
      const a = p.cds?.aid;
      const head = sectionHead("sec-aidgen", "How generous is the aid?", "Need met and merit aid, from the college's own Common Data Set" + (a && a.year ? " (" + escapeHtml(a.year) + ")" : "") + ".");
      if (!a) return section("sec-aidgen", head + '<p class="not-reported">Share of need met and merit aid: ' + NR + ". We only show it when the college's own Common Data Set aid section passed our checks.</p>");
      return section("sec-aidgen", head + '<div class="stat-grid">'
        + tile("Average share of need met", pct100(a.pct_need_met_ftfy), "first-years with need")
        + tile("Average aid package", show.money(a.avg_aid_package_ftfy), "first-years with need")
        + tile("Average need-based grant", show.money(a.avg_need_grant_ftfy), "first-years")
        + tile("Need fully met", show.int(a.need_fully_met_ftfy), has(a.with_need_ftfy) ? "of " + show.int(a.with_need_ftfy) + " first-years with need" : "")
        + tile("Merit aid without need", pct100(a.pct_ftfy_merit_aid_no_need), has(a.merit_recipients_ftfy) ? show.int(a.merit_recipients_ftfy) + " first-years" : "")
        + tile("Average merit award", show.money(a.avg_merit_award_ftfy), "first-years without need")
        + "</div>"
        + '<p class="callout note">' + ICON.info + "<span>The aid figures describe the first-year class the college chose to report, usually the fall before the Common Data Set year.</span></p>"
        + cdsSource({ year: a.year, source_url: a.source_url, retrieved_on: p.cds.retrieved_on }));
    }

    // Census PSEO: what graduates earn 1, 5 and 10 years after graduation, by field (2023 dollars).
    function renderPseo(p) {
      const e = p.pseo;
      const head = sectionHead("sec-pseo", "Earnings by major after graduation", e ? escapeHtml(e.degree_level) + " graduates, in 2023 dollars." : "");
      if (!e) return section("sec-pseo", head + '<p class="not-reported">Earnings by major (Census PSEO): ' + NR + ". The Census Bureau covers schools in states that share their records.</p>");
      const o = e.overall;
      const rows = (e.fields || []).map(f => "<tr><th scope=\"row\">" + escapeHtml(f.field) + '</th><td class="num">' + show.money(f.y1) + '</td><td class="num">' + show.money(f.y5)
        + '</td><td class="num">' + show.money(f.y10) + "</td></tr>").join("");
      const cohorts = e.cohorts || {};
      return section("sec-pseo", head
        + (o ? '<div class="stat-grid cols-3">' + tile("1 year after graduation", show.money(o.y1), cohorts.y1 ? "classes of " + escapeHtml(cohorts.y1) : "")
          + tile("5 years after", show.money(o.y5), cohorts.y5 ? "classes of " + escapeHtml(cohorts.y5) : "")
          + tile("10 years after", show.money(o.y10), cohorts.y10 ? "classes of " + escapeHtml(cohorts.y10) : "") + "</div>" : "")
        + (rows ? '<div class="table-scroll"><table class="data-table"><caption class="sr-only">Median earnings by field of study</caption><thead><tr><th scope="col">Field of study</th>'
          + '<th scope="col" class="num">1 year</th><th scope="col" class="num">5 years</th><th scope="col" class="num">10 years</th></tr></thead><tbody>' + rows + "</tbody></table></div>"
          + (e.more_fields ? '<p class="text-small text-muted">' + e.more_fields + " more fields in the Census data. Ask about a specific major in the chat.</p>" : "")
          : '<p class="not-reported">Earnings by field: ' + NR + ".</p>")
        + '<p class="callout note">' + ICON.info + "<span>Median yearly earnings of graduates who worked, measured after graduation and adjusted to 2023 dollars. Small fields are hidden by the Census Bureau.</span></p>"
        + '<p class="source-note">' + ICON.db + "<span>Source: " + escapeHtml(e.source) + ", " + escapeHtml(yearOf("Census PSEO").replace("Census PSEO ", ""))
        + ' · <a href="' + escapeHtml(e.url) + '" target="_blank" rel="noopener">Official page<span class="sr-only"> (opens in a new tab)</span></a></span></p>');
    }

    // Federal Student Aid oversight (cash monitoring, financial responsibility score, closure): only when listed.
    function renderOversight(p) {
      const items = p.oversight || [];
      if (!items.length) return "";
      const alert = svg('<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>');
      return section("sec-oversight", sectionHead("sec-oversight", "Federal financial oversight", "From Federal Student Aid, part of the U.S. Department of Education.")
        + '<div class="oversight">' + items.map(b => '<div class="oversight-item level-' + escapeHtml(b.level) + '">' + alert
          + "<div><p><b>" + escapeHtml(b.label) + ".</b> " + escapeHtml(b.text) + "</p>"
          + '<p class="source-note">' + ICON.db + "<span>Source: " + escapeHtml(b.source) + (b.year ? ", " + escapeHtml(b.year) : "")
          + ' · <a href="' + escapeHtml(b.url) + '" target="_blank" rel="noopener">Official page<span class="sr-only"> (opens in a new tab)</span></a></span></p></div></div>').join("")
        + "</div>");
    }

    function renderOverview(p) {
      const s = p.stats, st = p.students || {};
      const facts = [p.locale ? ["Setting", p.locale] : null, p.carnegie ? ["Kind of school", p.carnegie] : null,
        p.religious_affiliation ? ["Religious affiliation", p.religious_affiliation] : null].filter(Boolean);
      return section("sec-overview", sectionHead("sec-overview", "Overview", "Who studies here and how big it is.")
        + (p.summary ? '<p class="profile-summary">' + escapeHtml(p.summary) + "</p>" : "")
        + '<div class="stat-grid">'
        + tile("Students", show.int(s.students), "all levels")
        + tile("Undergraduates", show.int(s.undergraduates))
        + tile("Student-faculty ratio", show.ratio(s.student_faculty_ratio))
        + tile("First-year retention", show.pct(s.retention_rate), "return for year two")
        + tile("First-generation", show.pct(st.first_gen_rate), "of federal aid applicants, 2015-17")
        + tile("Part-time", show.pct(st.part_time_rate), "of undergraduates")
        + "</div>"
        + (facts.length ? '<dl class="facts-list">' + facts.map(([k, v]) => "<div><dt>" + k + "</dt><dd>" + escapeHtml(v) + "</dd></div>").join("") + "</dl>" : "")
        + source(yearOf("College Scorecard") + "; " + yearOf("IPEDS")));
    }

    function renderCost(p) {
      const s = p.stats, aid = p.aid || {};
      const rows = (p.net_price_by_income || []);
      const values = rows.map(r => (has(r.value) ? Math.max(0, Number(r.value)) : null));
      const max = Math.max(1, ...values.filter(v => v != null));
      const bars = rows.length && values.some(v => v != null)
        ? '<div class="rank-bars income-bars" role="group" aria-label="Net price by family income chart">'
          + rows.map((r, i) => '<div class="rank-row"><span class="rank-name">' + escapeHtml(r.label) + "</span>"
            + (values[i] == null
              ? '<span class="rank-track"></span><span class="rank-value missing">' + NR + "</span>"
              : '<span class="rank-track"><span class="rank-fill" style="width:' + (values[i] / max * 100).toFixed(1) + '%"></span></span><span class="rank-value">' + netPrice(r.value) + "</span>")
            + "</div>").join("") + "</div>"
        : '<p class="not-reported">Net price by family income: ' + NR + ".</p>";
      return section("sec-cost", sectionHead("sec-cost", "Cost and aid", "What families actually pay per year after grants, by income.")
        + '<div class="cost-hero"><div><span class="big-label">Average net price</span><span class="big-num' + (show.money(s.net_price) === NR ? " missing" : "") + '">' + netPrice(s.net_price) + "</span>"
        + '<span class="big-context">per year, after grants and scholarships</span></div>'
        + '<div class="cost-bars"><h3 class="block-title">Net price by family income</h3>' + bars + "</div></div>"
        + '<p class="callout note">' + ICON.info + "<span>Net price is the cost after grants for students who get federal aid. At public schools it is for in-state students.</span></p>"
        + '<h3 class="block-title">Sticker price and aid</h3><div class="stat-grid">'
        + tile("In-state tuition and fees", show.money(s.tuition_in_state), "per year")
        + tile("Out-of-state tuition and fees", show.money(s.tuition_out_of_state), "per year")
        + tile("Room and board", show.money(s.room_board), "on campus, per year")
        + tile("Get Pell grants", show.pct(aid.pell_grant_rate), "of undergraduates")
        + tile("Take federal loans", show.pct(aid.federal_loan_rate), "of undergraduates")
        + tile("Median debt", show.money(aid.median_debt), "for graduates")
        + "</div>"
        + source(yearOf("College Scorecard") + " (net price, aid, debt); " + yearOf("IPEDS") + " (tuition, room and board)"));
    }

    // Middle 50% as a range bar: track for the whole scale, filled segment between the 25th and 75th percentiles.
    function rangeBar(label, range, min, max) {
      if (!Array.isArray(range)) return '<div class="range-row"><span class="range-label">' + label + '</span><span class="not-reported">' + NR + "</span></div>";
      const at = v => ((v - min) / (max - min) * 100).toFixed(1);
      return '<div class="range-row"><span class="range-label">' + label + "</span>"
        + '<div class="range-bar" role="img" aria-label="' + label + ": middle 50% of admitted students scored " + range[0] + " to " + range[1] + '">'
        + '<span class="range-seg" style="left:' + at(range[0]) + "%;width:" + (at(range[1]) - at(range[0])) + '%"></span></div>'
        + '<span class="range-val num">' + range[0] + "–" + range[1] + "</span></div>";
    }

    function renderAdmissions(p) {
      const a = p.admissions, s = p.stats;
      if (!a && s.acceptance_rate == null) {
        return section("sec-admissions", sectionHead("sec-admissions", "Admissions") + '<p class="not-reported">Admissions data: ' + NR + ". Many schools that admit everyone don't report it.</p>"
          + source(yearOf("IPEDS admissions")));
      }
      const policy = v => (v ? '<span class="badge' + (v === "Required" ? " accent" : v === "Not considered" ? " outline" : " primary") + '">' + escapeHtml(v) + "</span>" : '<span class="not-reported">' + NR + "</span>");
      const scores = a && (a.sat_range || a.act_range)
        ? '<div class="ranges"><h3 class="block-title">Middle 50% of admitted students</h3>'
          + rangeBar("SAT total", a.sat_range, 400, 1600) + rangeBar("SAT reading", a.sat_reading_range, 200, 800)
          + rangeBar("SAT math", a.sat_math_range, 200, 800) + rangeBar("ACT composite", a.act_range, 1, 36)
          + '<p class="range-scale"><span>Bars show each test\'s full scale.</span>'
          + (a.sat_submit_rate != null || a.act_submit_rate != null ? "<span>Sent scores: SAT " + show.pct(a.sat_submit_rate) + ", ACT " + show.pct(a.act_submit_rate) + "</span>" : "") + "</p></div>"
        : '<p class="not-reported">SAT and ACT ranges: ' + NR + ".</p>";
      return section("sec-admissions", sectionHead("sec-admissions", "Admissions and test scores", "How selective it is and what applicants send.")
        + '<div class="stat-grid cols-4">'
        + tile("Acceptance rate", show.pct(s.acceptance_rate))
        + tile("Applicants", show.int(a?.applicants_total))
        + tile("Admitted", show.int(a?.admitted_total))
        + tile("Yield", show.pct(a?.yield_rate), "admitted who enrolled")
        + "</div>" + scores
        + (a ? '<dl class="policy-list"><div><dt>SAT/ACT scores</dt><dd>' + policy(a.test_score_policy) + "</dd></div>"
          + "<div><dt>High school GPA</dt><dd>" + policy(a.hs_gpa_policy) + "</dd></div>"
          + "<div><dt>Essay</dt><dd>" + policy(a.essay_policy) + "</dd></div>"
          + "<div><dt>Recommendations</dt><dd>" + policy(a.recommendations_policy) + "</dd></div></dl>" : "")
        + source(yearOf("College Scorecard") + " (acceptance rate); " + yearOf("IPEDS admissions")));
    }

    function renderOutcomes(p) {
      const s = p.stats, o = p.outcomes || {};
      const points = [["6 years", o.earnings_6yr], ["8 years", o.earnings_8yr], ["10 years", s.median_earnings]];
      const max = Math.max(1, ...points.filter(x => has(x[1])).map(x => Number(x[1])));
      const bars = points.some(x => has(x[1]))
        ? '<div class="rank-bars" role="group" aria-label="Median earnings by years after starting college chart">'
          + points.map(([label, v]) => '<div class="rank-row"><span class="rank-name">' + label + "</span>"
            + (has(v) ? '<span class="rank-track"><span class="rank-fill" style="width:' + (Number(v) / max * 100).toFixed(1) + '%"></span></span><span class="rank-value">' + show.money(v) + "</span>"
              : '<span class="rank-track"></span><span class="rank-value missing">' + NR + "</span>") + "</div>").join("") + "</div>"
        : '<p class="not-reported">Earnings: ' + NR + ".</p>";
      return section("sec-outcomes", sectionHead("sec-outcomes", "Outcomes and earnings", "Do students finish, and what do they earn later?")
        + '<div class="stat-grid">'
        + tile("Graduation rate", show.pct(s.graduation_rate), s.graduation_window || "within 150% of normal time")
        + tile("First-year retention", show.pct(s.retention_rate))
        + tile("Transfer out", show.pct(o.transfer_rate), "first-time, full-time students")
        + "</div>"
        + '<h3 class="block-title">Median earnings by years after starting college</h3>' + bars
        + '<p class="callout note">' + ICON.info + "<span>Earnings are for former students who got federal aid, measured after they started college. They are not current salaries.</span></p>"
        + source(yearOf("College Scorecard")));
    }

    function renderMajors(p) {
      if (!p.majors.length) return section("sec-majors", sectionHead("sec-majors", "Majors and programs") + '<p class="not-reported">Program data: ' + NR + ".</p>" + source(yearOf("College Scorecard")));
      const start = p.majors.findIndex(m => m.level === "Bachelor's");
      const levels = p.majors.map((m, i) => '<button type="button" class="chip" data-level="' + i + '" aria-pressed="' + (i === Math.max(0, start)) + '">'
        + escapeHtml(m.level) + ' <span class="chip-count">' + m.programs.length + "</span></button>").join("");
      const total = p.majors.reduce((n, m) => n + m.programs.length, 0);
      return section("sec-majors", sectionHead("sec-majors", "Majors and programs", total.toLocaleString() + " programs across " + p.majors.length + " levels.")
        + '<div class="majors-tools"><label class="sr-only" for="major-search">Search programs</label>'
        + '<div class="search-input">' + ICON.search + '<input class="input" id="major-search" type="search" placeholder="Search programs, like nursing" autocomplete="off"></div>'
        + '<div class="level-chips" role="group" aria-label="Degree level">' + levels + "</div></div>"
        + '<ul class="majors-list" id="majors-list"></ul><p class="text-muted text-small" id="majors-empty" hidden>No programs match that search.</p>'
        + '<p class="sr-only" id="majors-count" role="status"></p>'
        + source(yearOf("College Scorecard") + " (programs)"));
    }

    function renderMajorsList() {
      const list = document.getElementById("majors-list");
      if (!list || !profile.majors.length) return;
      const level = Number(document.querySelector("#sec-majors .level-chips [aria-pressed='true']")?.dataset.level || 0);
      const q = (document.getElementById("major-search").value || "").trim().toLowerCase();
      const names = profile.majors[level].programs.map(n => n.replace(/\.$/, "")).filter(n => !q || n.toLowerCase().includes(q));
      list.innerHTML = names.map(n => "<li>" + escapeHtml(n) + "</li>").join("");
      document.getElementById("majors-empty").hidden = names.length > 0;
      document.getElementById("majors-count").textContent = names.length + " programs shown";
    }

    function renderSafety(p) {
      const s = p.safety;
      if (!s) return section("sec-safety", sectionHead("sec-safety", "Campus safety") + '<p class="not-reported">Clery Act crime data: ' + NR + ".</p>" + source(yearOf("Clery Act")));
      const years = [["2022", s.criminal_offenses_total_2022], ["2023", s.criminal_offenses_total_2023], ["2024", s.criminal_offenses_total]];
      const max = Math.max(1, ...years.filter(y => has(y[1])).map(y => Number(y[1])));
      const trend = '<div class="trend" role="group" aria-label="Reported crimes by year chart">' + years.map(([y, v]) =>
        '<div class="trend-col"><span class="trend-val">' + (has(v) ? show.int(v) : "—") + '</span><span class="trend-bar' + (has(v) ? "" : " gap") + '" style="height:' + (has(v) ? Math.max(3, Number(v) / max * 100) : 0) + '%"></span><span class="trend-year">' + y + (has(v) ? "" : '<span class="sr-only"> not reported</span>') + "</span></div>").join("") + "</div>";
      const rows = [["Criminal offenses", s.criminal_offenses_total], ["Sex offenses", s.sex_offenses_total], ["Robbery", s.robbery_count],
        ["Aggravated assault", s.aggravated_assault_count], ["Burglary", s.burglary_count], ["Vehicle theft", s.motor_vehicle_theft_count],
        ["Stalking", s.stalking_count], ["Dating violence", s.dating_violence_count], ["Hate crimes", s.hate_crimes_count],
        ["Liquor law referrals", s.liquor_referrals_count], ["Drug law referrals", s.drug_referrals_count]];
      return section("sec-safety", sectionHead("sec-safety", "Campus safety", "Crimes reported on campus under the Clery Act.")
        + '<div class="safety-top"><div class="stat-grid">'
        + tile("Reported crimes, 2024", show.int(s.criminal_offenses_total), "on campus")
        + tile("Per 1,000 students", has(s.criminal_offenses_per_1000_students) ? Number(s.criminal_offenses_per_1000_students).toFixed(1) : NR)
        + '</div><div><h3 class="block-title">Reported crimes by year</h3>' + trend + "</div></div>"
        + '<div class="table-scroll"><table class="data-table"><caption class="sr-only">Campus crimes reported in 2024</caption><thead><tr><th scope="col">Type</th><th scope="col" class="num">Reports, 2024</th></tr></thead><tbody>'
        + rows.map(([k, v]) => '<tr><th scope="row">' + k + '</th><td class="num' + (has(v) ? "" : " missing") + '">' + show.int(v) + "</td></tr>").join("")
        + "</tbody></table></div>"
        + '<p class="source-note">' + ICON.info + "<span>Reports are counts, not rates. Bigger campuses and better reporting can mean higher numbers.</span></p>"
        + source(yearOf("Clery Act") + ", U.S. Department of Education"));
    }

    function renderAthletics(p) {
      const a = p.athletics;
      if (!a) return section("sec-athletics", sectionHead("sec-athletics", "Athletics") + '<p class="not-reported">College athletics data: ' + NR + ". Schools without intercollegiate teams don't report it.</p>" + source(yearOf("Equity in Athletics")));
      const sports = p.athletics_sports || [];
      const table = sports.length
        ? '<div class="table-scroll sports-table"><table class="data-table"><caption class="sr-only">Athletes by sport</caption><thead><tr><th scope="col">Sport</th><th scope="col" class="num">Men</th><th scope="col" class="num">Women</th></tr></thead><tbody>'
          + sports.map(x => '<tr><th scope="row">' + escapeHtml(x.sport) + '</th><td class="num">' + (Number(x.men) ? show.int(x.men) : "—") + '</td><td class="num">' + (Number(x.women) ? show.int(x.women) : "—") + "</td></tr>").join("")
          + "</tbody></table></div><p class='source-note'>" + ICON.info + "<span>— means no team for that group.</span></p>" : "";
      return section("sec-athletics", sectionHead("sec-athletics", "Athletics", escapeHtml(a.classification || ""))
        + '<div class="stat-grid cols-4">'
        + tile("Sports", show.int(a.sports_count))
        + tile("Teams", show.int(Number(a.men_teams_count || 0) + Number(a.women_teams_count || 0) || null), (a.men_teams_count ?? "—") + " men's · " + (a.women_teams_count ?? "—") + " women's")
        + tile("Athletes", show.int(a.athletes_total), show.int(a.men_athletes_count) + " men · " + show.int(a.women_athletes_count) + " women")
        + tile("Athletic scholarships", show.money(a.athletic_aid_total_amount), "total per year")
        + "</div>" + table
        + source(yearOf("Equity in Athletics") + ", U.S. Department of Education"));
    }

    function renderDeadlines(p) {
      const cycle = p.deadlines[0]?.cycle;
      const cal = '<button type="button" class="btn btn-secondary btn-sm" id="add-calendar">' + (isPro() ? ICON.calendar : ICON.lock) + "Add to calendar" + (isPro() ? "" : ' <span class="pro-badge">PRO</span>') + "</button>";
      if (!p.deadlines.length) {
        return section("sec-deadlines", sectionHead("sec-deadlines", "Application deadlines")
          + '<p class="not-reported">Deadlines: ' + NR + " in our data yet." + (p.website ? ' Check the <a href="' + escapeHtml(p.website) + '" target="_blank" rel="noopener">school\'s website</a>.' : "") + "</p>");
      }
      const rows = p.deadlines.map(d => '<li class="' + (d.passed ? "passed" : "") + '"><span class="dl-type">' + escapeHtml(DEADLINE_LABELS[d.deadline_type] || d.deadline_type) + "</span>"
        + (d.notes ? '<span class="dl-notes">' + escapeHtml(d.notes) + "</span>" : "")
        + '<span class="dl-when num">' + (d.deadline_date ? escapeHtml(show.day(d.deadline_date)) : "Rolling") + (d.passed ? ' <span class="badge">Passed</span>' : "") + "</span>"
        + (/^https?:\/\//i.test(d.source_url || "") ? '<a class="dl-source" href="' + escapeHtml(d.source_url) + '" target="_blank" rel="noopener">Source<span class="sr-only"> for ' + escapeHtml(DEADLINE_LABELS[d.deadline_type] || d.deadline_type) + " (opens in a new tab)</span></a>" : "")
        + "</li>").join("");
      return section("sec-deadlines", sectionHead("sec-deadlines", "Application deadlines", cycle ? escapeHtml(cycle) : "", cal)
        + '<ul class="deadline-list">' + rows + "</ul>"
        + '<p class="source-note">' + ICON.info + "<span>Always confirm on the school's admissions site before applying.</span></p>"
        + source(yearOf("Application deadlines")));
    }

    function reviewForm() {
      const r = myReview || {};
      const starsInput = [5, 4, 3, 2, 1].map(n => '<input type="radio" name="rating" id="star' + n + '" value="' + n + '" ' + (r.rating === n ? "checked" : "") + ">"
        + '<label for="star' + n + '" title="' + n + " star" + (n > 1 ? "s" : "") + '">' + ICON.star + '<span class="sr-only">' + n + " star" + (n > 1 ? "s" : "") + "</span></label>").join("");
      return '<form class="review-form" id="review-form">'
        + "<p class=\"review-note\">Reviews are public. Don't include names, contact details or anything personal.</p>"
        + '<div class="star-input" role="radiogroup" aria-label="Your rating">' + starsInput + "</div>"
        + '<label class="sr-only" for="review-text">Your review</label><textarea class="textarea" id="review-text" maxlength="2000" placeholder="What should other families know? (optional)">' + escapeHtml(r.review_text || "") + "</textarea>"
        + '<div class="row"><button type="submit" class="btn btn-primary btn-sm">' + (myReview ? "Update review" : "Post review") + "</button>"
        + (myReview ? '<button type="button" class="link-btn danger" id="delete-review">Delete my review</button>' : "")
        + '<button type="button" class="link-btn" id="cancel-review">Cancel</button></div></form>';
    }

    function renderReviews(p) {
      const r = p.reviews;
      const summary = r.count
        ? '<div class="rating-summary"><b class="serif">' + Number(r.average).toFixed(1) + "</b>" + stars(r.average) + '<span class="text-muted">' + r.count + " review" + (r.count === 1 ? "" : "s") + "</span></div>"
        : '<p class="text-muted">No reviews yet. Be the first to share what it\'s like.</p>';
      const report = x => (session && x.id ? '<button type="button" class="link-btn report-review" data-review-id="' + Number(x.id) + '">Report</button>' : "");
      const list = r.recent.map(x => '<div class="review">' + stars(x.rating) + '<span class="when">' + escapeHtml(fmt.date(x.created_at)) + "</span>" + report(x)
        + (x.review_text ? "<p>" + escapeHtml(x.review_text) + "</p>" : "") + "</div>").join("");
      const mine = myReview && myReview.status && myReview.status !== "published"
        ? '<p class="text-muted text-small">' + (myReview.status === "pending" ? "Your review will appear after a quick check." : "Your review isn't shown publicly right now.") + "</p>" : "";
      const locked = r.locked
        ? '<div class="locked-feature">' + ICON.lock + "<span><b>" + r.locked + " more review" + (r.locked === 1 ? "" : "s") + '</b> with Pro</span><a href="/pricing">Upgrade</a></div>' : "";
      return '<section class="surface-card profile-sec" id="reviews" aria-labelledby="reviews-title">'
        + sectionHead("reviews", "Reviews", "From students and families on CollegeCopilot.", '<button type="button" class="btn btn-secondary btn-sm" id="write-review">' + (myReview ? "Edit your review" : "Write a review") + "</button>")
        + summary + mine + '<div id="review-form-slot"></div><div class="review-list">' + list + "</div>" + locked + "</section>";
    }

    function renderSources(p) {
      const years = (p.data_years || []);
      return section("sec-sources", sectionHead("sec-sources", "Sources", "Every number on this page comes from public data.")
        + '<ul class="sources-list">' + (years.length ? years : [{ source: "College Scorecard", year: "", covers: "" }]).map(d =>
          "<li>" + ICON.db + "<div><b>" + escapeHtml(d.source) + " " + escapeHtml(d.year || "") + "</b>" + (d.covers ? "<span>" + escapeHtml(d.covers) + "</span>" : "") + "</div></li>").join("")
        + (p.oversight_checked || []).map(d => "<li>" + ICON.db + "<div><b>" + escapeHtml(d.source) + " " + escapeHtml(d.year || "") + "</b><span>federal oversight status</span></div></li>").join("")
        + "<li>" + ICON.chat + "<div><b>User reviews</b><span>written by CollegeCopilot members</span></div></li></ul>"
        + '<p class="sources-ask"><a class="btn btn-secondary btn-sm" href="/chat?q=' + encodeURIComponent("Tell me about " + p.name) + '">' + ICON.chat + "Ask a question about this school</a></p>");
    }

    // ---------- Side column: score, "Why this school?" (Pro) and checklist ----------

    function renderScore(p) {
      if (!p.score) {
        return '<section class="surface-card side-card score-card" aria-labelledby="score-title"><h2 class="title-3" id="score-title">CollegeCopilot Score</h2>'
          + '<p class="not-reported">Not scored.</p><p class="text-small text-muted">The score covers degree-granting colleges (associate\'s or higher) that report a graduation rate, median earnings 10 years after starting college, a student-faculty ratio, and an acceptance rate (open-admission schools count as admitting everyone). This school is missing at least one.</p></section>';
      }
      const s = p.score;
      const parts = s.components.map(c => '<div class="rank-row"><span class="rank-name">' + c.label + ' <span class="weight">' + c.weight + "%</span></span>"
        + '<span class="rank-track"><span class="rank-fill" style="width:' + Number(c.score) + '%"></span></span><span class="rank-value">' + Number(c.score).toFixed(0) + "</span></div>").join("");
      return '<section class="surface-card side-card score-card" aria-labelledby="score-title"><h2 class="title-3" id="score-title">CollegeCopilot Score</h2>'
        + '<div class="score-top"><div class="score-ring" style="--pct:' + Number(s.score) + '" role="img" aria-label="Score ' + Number(s.score).toFixed(1) + ' out of 100"><div><b>' + Number(s.score).toFixed(1) + "</b><span>of 100</span></div></div>"
        + '<p class="score-rank"><b class="num">#' + Number(s.rank).toLocaleString() + "</b> of " + Number(s.out_of).toLocaleString() + " colleges</p></div>"
        + '<div class="rank-bars" role="group" aria-label="Score parts chart">' + parts + "</div>"
        + '<p class="source-note">' + ICON.info + "<span>Each part is a percentile among " + Number(s.out_of).toLocaleString() + " colleges (100 = best), weighted as shown. Selectivity: a lower acceptance rate scores higher. Our own formula, not an official ranking.</span></p></section>";
    }

    const FIT_STATUS = { good: "✓", okay: "•", concern: "!", unknown: "?" };

    function renderFitPanel() {
      if (!isPro()) {
        return '<section class="surface-card side-card" aria-labelledby="fit-title"><h2 class="title-3" id="fit-title">Why this school? <span class="pro-badge">PRO</span></h2>'
          + '<p class="text-small text-muted">Your admission chances, cost for your family and how your major fits, based on your profile.</p>'
          + '<div class="locked-feature">' + ICON.lock + '<span>Included with Pro</span><a href="/pricing">Upgrade</a></div></section>';
      }
      return '<section class="surface-card side-card" id="fit" aria-labelledby="fit-title"><div class="side-head"><h2 class="title-3" id="fit-title">Why this school? <span class="pro-badge">PRO</span></h2>'
        + '<button type="button" class="link-btn" id="edit-profile">Edit my profile</button></div>'
        + '<div id="fit-body"><p class="text-muted">Analyzing your fit…</p></div></section>';
    }

    function profileForm(p) {
      const v = key => escapeHtml(String(p[key] ?? ""));
      const sizes = ["any", "small", "medium", "large"].map(size =>
        '<option value="' + size + '" ' + (p.preferred_size === size ? "selected" : "") + ">" + (size === "any" ? "No preference" : size[0].toUpperCase() + size.slice(1)) + "</option>").join("");
      const f = (label, html) => '<label class="field"><span class="field-label">' + label + "</span>" + html + "</label>";
      return '<form class="profile-form" id="profile-form"><p class="text-small text-muted">Used only for your fit analysis. All fields are optional.</p><div class="profile-grid">'
        + f("SAT (400-1600)", '<input class="input" name="sat" type="number" min="400" max="1600" value="' + v("sat") + '">')
        + f("ACT (1-36)", '<input class="input" name="act" type="number" min="1" max="36" value="' + v("act") + '">')
        + f("GPA", '<input class="input" name="gpa" type="number" step="0.01" min="0" max="5" value="' + v("gpa") + '">')
        + f("Family income ($/yr)", '<input class="input" name="family_income" type="number" min="0" step="1000" value="' + v("family_income") + '">')
        + f("Budget ($/yr after aid)", '<input class="input" name="budget" type="number" min="0" step="500" value="' + v("budget") + '">')
        + f("Home state", '<input class="input" name="home_state" maxlength="2" placeholder="CA" value="' + v("home_state") + '">')
        + f("Intended major", '<input class="input" name="intended_major" maxlength="100" placeholder="Computer Science" value="' + v("intended_major") + '">')
        + f("Preferred size", '<select class="select" name="preferred_size">' + sizes + "</select>")
        + '</div><button type="submit" class="btn btn-primary btn-block">Save and analyze</button></form>';
    }
let fitCache = null;  // one AI analysis per page view, until the profile changes

    async function loadFit() {
      const body = document.getElementById("fit-body");
      if (!body) return;
      if (fitCache) { body.innerHTML = fitCache; return; }
      try {
        const fit = await api(`/me/fit/${schoolId}`);
        if (!fit.profile_complete) {
          const { profile: p } = await api("/me/profile");
          body.innerHTML = `<p class="text-body">Tell us a bit about you to see how ${escapeHtml(profile.name)} fits.</p>${profileForm(p)}`;
          return;
        }
        const checks = fit.checks.map(c => `<li class="fit-${c.status}"><span class="fit-mark" aria-hidden="true">${FIT_STATUS[c.status]}</span>
            <span><b>${escapeHtml(c.area)}${c.label ? `: ${escapeHtml(c.label)}` : ""}</b> ${escapeHtml(c.detail)}</span></li>`).join("");
        body.innerHTML = `<div class="fit-chance fit-chance-${escapeHtml(fit.chance.toLowerCase())}">${escapeHtml(fit.chance)}</div>
          ${fit.summary ? `<p class="fit-summary">${escapeHtml(fit.summary)}</p>` : ""}
          <ul class="fit-checks">${checks}</ul>
          <p class="source-note">Based on your profile and public data. Admission decisions depend on much more than numbers.</p>`;
        fitCache = body.innerHTML;
      } catch (err) {
        // A kind note instead of a raw server message ("Internal Server Error"): the page itself still works.
        const msg = err && err.status && err.status < 500 && err.message ? err.message
          : "We couldn't load your fit check just now. Please try again in a minute.";
        body.innerHTML = `<p class="text-muted">${escapeHtml(msg)}</p>`;
      }
    }

    function renderChecklistPanel() {
      if (!isPro()) return "";
      return `<section class="surface-card side-card"><details class="checklist" id="checklist">
          <summary><b>My application checklist</b> <span class="progress"></span></summary>
          <div class="checklist-body"><p class="text-muted">Loading...</p></div></details></section>`;
    }

    async function loadChecklist() {
      const details = document.getElementById("checklist");
      if (!details) return;
      try {
        const { items } = await api(`/me/checklist/${schoolId}`);
        const done = items.filter(i => i.done).length;
        details.querySelector(".progress").textContent = `${done}/${items.length} done`;
        details.querySelector(".checklist-body").innerHTML = `<ul class="check-items">${items.map(i => `
            <li data-item-id="${i.id}" class="${i.done ? "done" : ""}"><label><input type="checkbox" class="check-item" ${i.done ? "checked" : ""}>
              <span>${escapeHtml(i.item_text)}</span></label>
              <button type="button" class="link-btn delete-item" aria-label="Delete item">${ICON.close}</button></li>`).join("")}</ul>
          <form class="add-item-form" id="add-item-form"><input class="input" maxlength="300" placeholder="Add a step" aria-label="New checklist item">
            <button type="submit" class="btn btn-secondary btn-sm">Add</button></form>`;
      } catch (err) { handleError(err); }
    }

    // "College Scorecard 2024-25 (graduation, ...); IPEDS 2023-24 (...); ...; user reviews"
    
    function render() {
      if (!root.dataset.ssr) document.title = profile.name + " · CollegeCopilot";  // the server wrote a fuller title
      root.innerHTML = renderClosed(profile) + renderHero(profile) + renderGlance(profile) + renderNav()
        + '<div class="container profile-layout"><div class="profile-main">'
        + renderOversight(profile) + renderOverview(profile) + renderCost(profile) + renderAidGenerosity(profile) + renderAdmissions(profile) + renderCds(profile) + renderOutcomes(profile) + renderPseo(profile)
        + renderMajors(profile) + renderSafety(profile) + renderAthletics(profile) + renderDeadlines(profile)
        + renderReviews(profile) + renderSources(profile)
        + '</div><aside class="profile-side" aria-label="Score and your plan">' + renderScore(profile) + renderFitPanel() + renderChecklistPanel() + "</aside></div>";
      renderMajorsList();
      watchSections();
      loadFit();
    }

    // Highlight the section in view in the in-page navigation.
    let sectionObserver = null;
    function watchSections() {
      sectionObserver?.disconnect();
      const links = new Map([...document.querySelectorAll(".sec-nav a")].map(a => [a.getAttribute("href").slice(1), a]));
      if (!("IntersectionObserver" in window)) return;
      sectionObserver = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (!entry.isIntersecting) return;
          links.forEach(a => { a.removeAttribute("aria-current"); a.classList.remove("is-selected"); });
          const link = links.get(entry.target.id);
          if (!link) return;
          link.setAttribute("aria-current", "true");
          link.classList.add("is-selected");
          link.scrollIntoView({ block: "nearest", inline: "nearest" });
        });
      }, { rootMargin: "-140px 0px -60% 0px" });
      links.forEach((_, id) => { const el = document.getElementById(id); if (el) sectionObserver.observe(el); });
    }

    root.addEventListener("input", event => { if (event.target.id === "major-search") renderMajorsList(); });
    root.addEventListener("click", event => {
      const chip = event.target.closest("#sec-majors .level-chips .chip");
      if (!chip) return;
      chip.parentElement.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-pressed", String(c === chip)));
      renderMajorsList();
    });

    let loadAnnounced = false;
    // Short screen-reader announcements; the page body itself is not a live region.
    function announce(text) {
      const status = document.getElementById("sr-status");
      status.textContent = "";
      setTimeout(() => { status.textContent = text; }, 50);
    }

    async function loadProfile() {
      try {
        const res = await fetch(`/api/school/${schoolId}`, {
          headers: session ? { Authorization: `Bearer ${session.access_token}` } : {},
        });
        if (!res.ok) {
          const err = new Error(res.status === 404 ? "We couldn't find that school." : "Couldn't load this school.");
          err.status = res.status;
          throw err;
        }
        profile = await res.json();
        render();
        if (!loadAnnounced) announce("School loaded");
        loadAnnounced = true;
      } catch (err) {
        // The server already drew the key facts: keep them when only the extra detail failed to load.
        if (root.dataset.ssr && !profile && err.status !== 404) { announce("Some details couldn't load. Try again later."); return; }
        root.innerHTML = notFound(err.message);
        announce(err.message);
      }
    }

    async function loadMyReview() {
      myReview = null;
      if (session) {
        try { myReview = (await api(`/me/reviews/${schoolId}`)).review; } catch { /* handled by api() */ }
      }
      if (profile) render();
    }

    root.addEventListener("click", async event => {
      const save = event.target.closest(".save-pill");
      if (save) {
        await toggleSave(schoolId);
        return;
      }
      if (event.target.closest("#write-review")) {
        if (!session) { openAuth("signin", "Sign in to write a review."); return; }
        document.getElementById("review-form-slot").innerHTML = reviewForm();
        document.querySelector("#review-form input:checked, #review-form input")?.focus();
      }
      if (event.target.closest("#cancel-review")) document.getElementById("review-form-slot").innerHTML = "";
      const reportBtn = event.target.closest(".report-review");
      if (reportBtn) {
        if (!await confirmDialog({ title: "Report this review?", message: "We'll check it and remove it if it breaks our rules.", confirmLabel: "Report review" })) return;
        try {
          await api(`/api/reviews/${reportBtn.dataset.reviewId}/report`, { method: "POST" });
          reportBtn.replaceWith(Object.assign(document.createElement("span"), {
            className: "when", textContent: "Thanks, we'll review it" }));
          showToast("Thanks. We'll take a look.");
        } catch (err) { if (err.message !== "signed out") showToast(err.message); }
        return;
      }
      if (event.target.closest("#delete-review")) {
        if (!await confirmDialog({ title: "Delete your review?", message: "Your review of this school is removed. This can't be undone.", confirmLabel: "Delete review", danger: true })) return;
        try {
          await api(`/me/reviews/${schoolId}`, { method: "DELETE" });
          showToast("Review deleted.");
          myReview = null;
          await loadProfile();
        } catch (err) { if (err.message !== "signed out") showToast(err.message); }
      }
    });

    root.addEventListener("submit", async event => {
      if (event.target.id !== "review-form") return;
      event.preventDefault();
      const rating = Number(event.target.querySelector("input[name=rating]:checked")?.value);
      if (!rating) { showToast("Choose a star rating first."); return; }
      try {
        const saved = await api(`/me/reviews/${schoolId}`, {
          method: "PUT", body: JSON.stringify({ rating, review_text: document.getElementById("review-text").value }),
        });
        myReview = saved.review;
        showToast(myReview.status === "pending" ? "Thanks. Your review will appear after a quick check." : "Thanks for your review.");
        await loadProfile();
      } catch (err) { if (err.message !== "signed out") showToast(err.message); }
    });

    // Keep the Save button in sync with hearts elsewhere.
    const originalRefresh = refreshHearts;
    refreshHearts = () => {
      originalRefresh();
      document.querySelectorAll(".save-pill").forEach(btn => {
        const saved = favorites.has(Number(btn.dataset.schoolId));
        btn.setAttribute("aria-pressed", String(saved));
        btn.innerHTML = savePillLabel(saved);
      });
    };
    // Reload with the user's plan (Pro sees all reviews and the fit analysis).
    window.onAuthChanged = async () => { fitCache = null; await loadProfile(); await loadMyReview(); };

    root.addEventListener("click", event => {
      if (event.target.closest("#add-calendar")) {
        downloadFile(`/me/deadlines.ics?unitid=${schoolId}`, `${profile.name.replace(/[^\w]+/g, "-")}-deadlines.ics`);
      }
      if (event.target.closest("#edit-profile")) {
        api("/me/profile").then(({ profile: p }) => {
          document.getElementById("fit-body").innerHTML = profileForm(p);
        }).catch(handleError);
      }
      const del = event.target.closest(".delete-item");
      if (del) {
        api(`/me/checklist/items/${del.closest("li").dataset.itemId}`, { method: "DELETE" }).then(loadChecklist).catch(handleError);
      }
    });
    root.addEventListener("toggle", event => {
      if (event.target.id === "checklist" && event.target.open) loadChecklist();
    }, true);
    root.addEventListener("change", event => {
      if (!event.target.matches(".check-item")) return;
      api(`/me/checklist/items/${event.target.closest("li").dataset.itemId}`, {
        method: "PUT", body: JSON.stringify({ done: event.target.checked }),
      }).then(loadChecklist).catch(err => { event.target.checked = !event.target.checked; handleError(err); });
    });
    root.addEventListener("submit", async event => {
      if (event.target.id === "add-item-form") {
        event.preventDefault();
        const input = event.target.querySelector("input");
        if (!input.value.trim()) return;
        try {
          await api(`/me/checklist/${schoolId}`, { method: "POST", body: JSON.stringify({ item_text: input.value.trim() }) });
          loadChecklist();
        } catch (err) { handleError(err); }
      }
      if (event.target.id === "profile-form") {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(event.target));
        const body = {};
        for (const [key, value] of Object.entries(data)) {
          if (value === "" || value === "any") continue;
          body[key] = ["sat", "act", "family_income", "budget"].includes(key) ? Number(value)
            : key === "gpa" ? Number(value) : value;
        }
        try {
          await api("/me/profile", { method: "PUT", body: JSON.stringify(body) });
          fitCache = null;
          document.getElementById("fit-body").innerHTML = `<p class="text-muted">Analyzing your fit…</p>`;
          loadFit();
        } catch (err) { handleError(err); }
      }
    });

    if (!Number.isInteger(schoolId)) {
      root.innerHTML = notFound("We couldn't find that school.");
    } else {
      loadProfile();
      initAuth();
    }
