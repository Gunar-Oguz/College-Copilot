/*
 * Product feedback, list health checks and shared family reports, on every page.
 * - "Feedback" buttons ([data-feedback]) open an accessible dialog; answers go to POST /api/feedback.
 * - "Did this answer help you decide?" buttons ([data-decide]) after chat answers.
 * - renderHealthCheck(health) and shareReport(payload) for the lists page and My Schools.
 * - One page-view count per page load (POST /api/pv, page group only: no cookies or ids).
 * Works with or without auth.js (privacy, terms and 404 pages don't load it).
 */
(() => {
  if (window.ccProduct) return;
  window.ccProduct = true;

  if (!document.querySelector('link[href="/static/product.css"]')) {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "/static/product.css";
    document.head.appendChild(link);
  }

  const esc = text => String(text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const currentSession = () => { try { return typeof session !== "undefined" ? session : null; } catch { return null; } };
  const authHeader = () => { const s = currentSession(); return s?.access_token ? { Authorization: `Bearer ${s.access_token}` } : {}; };
  const svg = path => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
  const ICONS = {
    chat: '<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 19.5l1.4-4.6A7.5 7.5 0 1 1 20 11.5z"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    shield: '<path d="M12 3 5 6v5c0 4.5 3 8.3 7 10 4-1.7 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    db: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  };
  const toast = text => (typeof showToast === "function" ? showToast(text) : null);

  // A page group, never ids or tokens: "/school/123" -> "/school", "/report/<link>" -> "/report".
  function pageGroup() {
    const first = "/" + (location.pathname.split("/")[1] || "");
    if (first === "/chat" && location.hash === "#saved") return "/saved";
    return first;
  }
  const pagePath = () => (pageGroup() === "/school" ? location.pathname : pageGroup());

  // Dialogs: use auth.js's showDialog (focus returns to the opener) when it's there.
  const openers = new WeakMap();
  function openDialog(dialog) {
    if (dialog.open) return;
    if (typeof showDialog === "function") { showDialog(dialog); return; }
    openers.set(dialog, document.activeElement);
    dialog.showModal();
    dialog.addEventListener("close", () => openers.get(dialog)?.focus?.({ preventScroll: true }), { once: true });
  }
  function setError(id, text) {
    const el = document.getElementById(id);
    const box = document.getElementById(`${id}-error`);
    if (box) { box.textContent = text || ""; box.hidden = !text; }
    if (el) { if (text) el.setAttribute("aria-invalid", "true"); else el.removeAttribute("aria-invalid"); }
  }
  async function postJson(path, body, method = "POST") {
    const res = await fetch(path, { method, headers: { "Content-Type": "application/json", ...authHeader() },
                                    body: body == null ? undefined : JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = typeof data.detail === "string" ? data.detail : data.detail?.message;
      const err = new Error(res.status === 429 ? (detail || "Please wait a minute and try again.")
        : detail || "We couldn't finish that. Please try again in a moment.");
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // ---------- Feedback dialog ----------

  const RATINGS = [[1, "Very poor"], [2, "Poor"], [3, "Okay"], [4, "Good"], [5, "Great"]];
  document.body.insertAdjacentHTML("beforeend", `
    <dialog class="auth feedback-dialog" id="feedback-dialog" aria-labelledby="fb-title" aria-describedby="fb-reason">
      <div class="auth-body">
        <div class="auth-head">
          <span class="auth-mark" aria-hidden="true">${svg(ICONS.chat)}</span>
          <h2 id="fb-title">Send feedback</h2>
          <button type="button" class="auth-close" id="fb-close" aria-label="Close">${svg(ICONS.close)}</button>
        </div>
        <p class="auth-reason" id="fb-reason">Tell us what worked and what didn't. A person reads every note.</p>
        <form id="fb-form" novalidate>
          <fieldset class="age-question" id="fb-age" aria-describedby="fb-age-help fb-age-error">
            <legend>How old are you?</legend>
            <label class="age-option"><input type="radio" name="fb-age" value="under_13"> Under 13</label>
            <label class="age-option"><input type="radio" name="fb-age" value="13_17"> 13 to 17</label>
            <label class="age-option"><input type="radio" name="fb-age" value="18_plus"> 18 or older</label>
            <p class="field-help" id="fb-age-help">We ask so we never keep anything sent by children under 13.</p>
            <p class="field-error" id="fb-age-error" hidden></p>
          </fieldset>
          <div class="callout info fb-under13" id="fb-under13" role="status" hidden>${svg(ICONS.info)}
            <span>Thanks for wanting to help. We can't take feedback from anyone under 13, so nothing will be sent. A parent or teacher can send it for you.</span></div>
          <div class="fb-fields" id="fb-fields">
            <div class="field">
              <label for="fb-trying">What were you trying to do?</label>
              <textarea class="textarea" id="fb-trying" rows="2" maxlength="2000" aria-describedby="fb-trying-error"></textarea>
              <p class="field-error" id="fb-trying-error" hidden></p>
            </div>
            <div class="field">
              <label for="fb-happened">What happened?</label>
              <textarea class="textarea" id="fb-happened" rows="3" maxlength="2000" aria-describedby="fb-happened-help"></textarea>
              <p class="field-help" id="fb-happened-help">Please leave out personal details like your full name, school or phone number.</p>
            </div>
            <fieldset class="fb-rating">
              <legend>How was it? <span class="optional">(optional)</span></legend>
              <div class="fb-rates">${RATINGS.map(([n, label]) => `<label class="fb-rate"><input type="radio" name="fb-rating" value="${n}"><span>${label}</span></label>`).join("")}</div>
            </fieldset>
            <div class="field" id="fb-email-field" hidden>
              <label for="fb-email">Email <span class="optional">(optional)</span></label>
              <input class="input" type="email" id="fb-email" autocomplete="email" inputmode="email" spellcheck="false" maxlength="254" aria-describedby="fb-email-help fb-email-error">
              <p class="field-help" id="fb-email-help">Only if you'd like a reply. We use it for this feedback only and delete it after 90 days.</p>
              <p class="field-error" id="fb-email-error" hidden></p>
            </div>
            <div class="fb-hp" aria-hidden="true"><label for="fb-website">Leave this empty</label><input type="text" id="fb-website" tabindex="-1" autocomplete="off"></div>
            <button type="submit" class="btn btn-primary btn-block" id="fb-submit">Send feedback</button>
          </div>
        </form>
        <div class="auth-message" id="fb-message" role="alert" hidden></div>
        <div class="fb-done" id="fb-done" hidden>
          <span class="icon-tile">${svg(ICONS.check)}</span>
          <h3 tabindex="-1" id="fb-done-title">Thanks, we got it</h3>
          <p>Your note goes straight to the people building CollegeCopilot.</p>
          <button type="button" class="btn btn-secondary btn-block" id="fb-done-close">Close</button>
        </div>
      </div>
    </dialog>`);

  const fb = id => document.getElementById(id);
  const dialog = fb("feedback-dialog");
  const chosenAge = () => dialog.querySelector('input[name="fb-age"]:checked')?.value || null;

  function updateFeedbackForm() {
    const signedIn = Boolean(currentSession());
    const age = chosenAge();
    fb("fb-age").hidden = signedIn;
    const under13 = !signedIn && age === "under_13";
    fb("fb-under13").hidden = !under13;
    fb("fb-fields").hidden = under13;
    fb("fb-email-field").hidden = !(signedIn || age === "18_plus");
  }

  function openFeedback({ happened = "" } = {}) {
    fb("fb-form").hidden = false;
    fb("fb-done").hidden = true;
    fb("fb-message").hidden = true;
    ["fb-trying", "fb-email", "fb-age"].forEach(id => setError(id, ""));
    if (happened && !fb("fb-happened").value) fb("fb-happened").value = happened;
    const email = currentSession()?.user?.email;
    if (email && !fb("fb-email").value) fb("fb-email").value = email;
    updateFeedbackForm();
    openDialog(dialog);
    (fb("fb-age").hidden ? fb("fb-trying") : dialog.querySelector('input[name="fb-age"]')).focus();
  }
  window.openFeedback = openFeedback;

  async function submitFeedback(event) {
    event.preventDefault();
    const signedIn = Boolean(currentSession());
    const age = chosenAge();
    fb("fb-message").hidden = true;
    if (!signedIn && !age) { setError("fb-age", "Choose your age group."); dialog.querySelector('input[name="fb-age"]').focus(); return; }
    if (!signedIn && age === "under_13") return;  // nothing is sent
    const trying = fb("fb-trying").value.trim();
    const happened = fb("fb-happened").value.trim();
    const rating = Number(dialog.querySelector('input[name="fb-rating"]:checked')?.value) || null;
    if (!trying && !happened && !rating) { setError("fb-trying", "Tell us what you were trying to do or what happened."); fb("fb-trying").focus(); return; }
    const email = fb("fb-email-field").hidden ? "" : fb("fb-email").value.trim();
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { setError("fb-email", "Enter an email address like name@example.com, or leave it empty."); fb("fb-email").focus(); return; }
    const button = fb("fb-submit");
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = "Sending…";
    try {
      await postJson("/api/feedback", { kind: "general", page: pagePath(), trying: trying || null, happened: happened || null,
        rating, email: email || null, age_group: signedIn ? null : age, website: fb("fb-website").value });
      fb("fb-form").reset();
      fb("fb-form").hidden = true;
      fb("fb-done").hidden = false;
      fb("fb-done-title").focus();
    } catch (err) {
      fb("fb-message").textContent = err.message === "Failed to fetch"
        ? "We couldn't connect. Check your internet connection and try again." : err.message;
      fb("fb-message").hidden = false;
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.textContent = "Send feedback";
    }
  }

  fb("fb-form").addEventListener("submit", submitFeedback);
  fb("fb-form").addEventListener("change", event => {
    if (event.target.name === "fb-age") { setError("fb-age", ""); updateFeedbackForm(); }
  });
  fb("fb-form").addEventListener("input", event => { if (event.target.id) setError(event.target.id, ""); });
  fb("fb-close").addEventListener("click", () => dialog.close());
  fb("fb-done-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });

  // ---------- "Did this answer help you decide?" ----------

  window.decidePrompt = (logId, voteToken) => (logId && voteToken
    ? `<div class="decide" data-log-id="${Number(logId)}" data-vote-token="${esc(voteToken)}" role="group" aria-label="Did this answer help you decide?">
        <span>Did this answer help you decide?</span>
        <button type="button" class="chip" data-decide="yes">Yes</button>
        <button type="button" class="chip" data-decide="no">Not yet</button>
      </div>` : "");

  async function sendDecide(button) {
    const box = button.closest(".decide");
    box.querySelectorAll("button").forEach(b => { b.disabled = true; });
    const helped = button.dataset.decide === "yes";
    try {
      await postJson("/api/feedback", { kind: "decide", helped, page: pagePath(),
        log_id: Number(box.dataset.logId) || null, vote_token: box.dataset.voteToken || "" });
      box.innerHTML = helped
        ? `<span class="thanks" role="status">${svg(ICONS.check)}Thanks, that helps us.</span>`
        : `<span class="thanks" role="status">${svg(ICONS.check)}Thanks.</span>
           <button type="button" class="link-btn" data-feedback data-feedback-happened="This answer didn't help me decide.">Tell us what was missing</button>`;
    } catch (err) {
      box.querySelectorAll("button").forEach(b => { b.disabled = false; });
      toast(err.message || "Couldn't send. Please try again.");
    }
  }

  document.addEventListener("click", event => {
    const trigger = event.target.closest("[data-feedback]");
    if (trigger) { event.preventDefault(); openFeedback({ happened: trigger.dataset.feedbackHappened || "" }); return; }
    const decide = event.target.closest("[data-decide]");
    if (decide) sendDecide(decide);
  });

  // ---------- List health check ----------

  const LEVELS = { warning: ["negative", "Important"], caution: ["accent", "Check"], info: ["outline", "Note"] };
  let healthCount = 0;
  window.renderHealthCheck = (health, { title = "List health check" } = {}) => {
    if (!health) return "";
    const id = `health-${++healthCount}`;
    const flags = (health.flags || []).map(f => {
      const [badge, word] = LEVELS[f.level] || LEVELS.info;
      const source = `Source: ${esc(f.source)}${f.year ? `, ${esc(f.year)}` : ""}`;
      return `<li class="health-flag level-${esc(f.level)}"><span class="badge ${badge}">${word}</span>
        <div><p class="health-title">${esc(f.title)}</p><p class="health-detail">${esc(f.detail)}</p>
        <p class="source-note">${svg(ICONS.db)}<span>${source}${f.url ? ` · <a href="${esc(f.url)}" target="_blank" rel="noopener">Official page<span class="sr-only"> (opens in a new tab)</span></a>` : ""}</span></p></div></li>`;
    }).join("");
    const ok = !(health.flags || []).length;
    return `<section class="surface-card health-check${ok ? " is-ok" : ""}" aria-labelledby="${id}">
      <div class="health-head"><span class="icon-tile${ok ? "" : " accent"}">${svg(ok ? ICONS.check : ICONS.shield)}</span>
        <div><h3 class="title-3" id="${id}">${esc(title)}</h3><p class="health-summary">${esc(health.summary)}</p></div></div>
      ${flags ? `<ul class="health-flags">${flags}</ul>` : ""}
      <details class="health-checked"><summary>What we checked</summary>
        <ul>${(health.checked || []).map(c => `<li>${svg(ICONS.check)}<span>${esc(c.charAt(0).toUpperCase() + c.slice(1))}</span></li>`).join("")}</ul>
        ${(health.skipped || []).length ? `<p class="health-skipped">Not checked: ${(health.skipped || []).map(esc).join(" ")}</p>` : ""}
        <p class="health-skipped">Fixed rules on public data, no AI. Always confirm with each school.</p>
      </details>
    </section>`;
  };

  // ---------- Shared family reports ----------

  document.body.insertAdjacentHTML("beforeend", `
    <dialog class="auth share-dialog" id="share-dialog" aria-labelledby="share-title" aria-describedby="share-help">
      <div class="auth-body">
        <div class="auth-head">
          <span class="auth-mark" aria-hidden="true">${svg(ICONS.link)}</span>
          <h2 id="share-title">Your family report is ready</h2>
          <button type="button" class="auth-close" id="share-close" aria-label="Close">${svg(ICONS.close)}</button>
        </div>
        <p class="auth-reason" id="share-help"></p>
        <div class="field">
          <label for="share-url">Private link</label>
          <div class="share-row"><input class="input" id="share-url" readonly spellcheck="false">
            <button type="button" class="btn btn-secondary" id="share-copy">Copy link</button></div>
        </div>
        <div class="auth-actions">
          <a class="btn btn-primary btn-block" id="share-open" href="#" target="_blank" rel="noopener">Open the report<span class="sr-only"> (opens in a new tab)</span></a>
          <button type="button" class="btn btn-secondary btn-block" id="share-revoke">Turn off this link</button>
        </div>
        <p class="auth-message" id="share-message" role="status" hidden></p>
      </div>
    </dialog>`);
  const share = document.getElementById("share-dialog");
  let shared = null;
  const longDate = iso => new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
    .toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

  window.shareReport = async (payload, button) => {
    if (!currentSession()) {
      if (typeof openAuth === "function") openAuth("signin", "Sign in to share a family report.");
      return;
    }
    const label = button?.innerHTML;
    if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); button.textContent = "Making your report…"; }
    try {
      shared = await postJson("/me/reports", payload);
      document.getElementById("share-url").value = shared.url;
      document.getElementById("share-open").href = shared.url;
      document.getElementById("share-help").textContent = `Anyone with this link can open the report until ${longDate(shared.expires_at)}. `
        + "It shows the schools, costs for your income range, deadlines and sources. It never shows your name or email.";
      document.getElementById("share-message").hidden = true;
      document.getElementById("share-revoke").disabled = false;
      openDialog(share);
      document.getElementById("share-copy").focus();
      window.onReportsChanged?.();
    } catch (err) {
      toast(err.message || "Couldn't make the report. Please try again.");
    } finally {
      if (button) { button.disabled = false; button.removeAttribute("aria-busy"); button.innerHTML = label; }
    }
  };

  async function copyLink() {
    const input = document.getElementById("share-url");
    const msg = document.getElementById("share-message");
    try { await navigator.clipboard.writeText(input.value); msg.textContent = "Link copied."; }
    catch { input.select(); msg.textContent = "Select the link and copy it."; }
    msg.hidden = false;
  }

  async function revokeReport(id) {
    await postJson(`/me/reports/${Number(id)}`, null, "DELETE");
    window.onReportsChanged?.();
  }

  document.getElementById("share-copy").addEventListener("click", copyLink);
  document.getElementById("share-close").addEventListener("click", () => share.close());
  share.addEventListener("click", event => { if (event.target === share) share.close(); });
  document.getElementById("share-revoke").addEventListener("click", async event => {
    if (!shared) return;
    try {
      await revokeReport(shared.id);
      event.target.disabled = true;
      const msg = document.getElementById("share-message");
      msg.textContent = "Link turned off. Nobody can open it now.";
      msg.hidden = false;
    } catch (err) { toast(err.message); }
  });

  // My Schools: the links this account has shared, each with "Turn off".
  window.renderSharedLinks = async container => {
    if (!container || !currentSession()) return;
    try {
      const { reports } = await postJson("/me/reports", null, "GET");
      container.hidden = !reports.length;
      container.innerHTML = reports.length ? `<details class="shared-links"><summary>Shared report links <span class="badge outline">${reports.length}</span></summary>
        <ul>${reports.map(r => `<li><span>${r.school_count} school${r.school_count === 1 ? "" : "s"} · made ${longDate(r.created_at)} · works until ${longDate(r.expires_at)}</span>
          <button type="button" class="btn btn-secondary btn-sm" data-revoke-report="${Number(r.id)}">Turn off</button></li>`).join("")}</ul>
        <p class="health-skipped">For your privacy, a link is shown only once, when you make it.</p></details>` : "";
    } catch { container.hidden = true; }
  };
  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-revoke-report]");
    if (!button) return;
    button.disabled = true;
    try { await revokeReport(button.dataset.revokeReport); toast("Link turned off"); }
    catch (err) { button.disabled = false; toast(err.message); }
  });

  // ---------- Page views (aggregate counts only) ----------

  const optedOut = navigator.globalPrivacyControl === true || navigator.doNotTrack === "1";
  if (!optedOut) {
    fetch("/api/pv", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
                       body: JSON.stringify({ page: pageGroup() }) }).catch(() => {});
  }
})();
