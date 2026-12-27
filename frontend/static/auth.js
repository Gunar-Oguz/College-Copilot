/*
 * Sign-in and saved schools, shared by every page (chat, school profiles, compare).
 * Supabase Auth runs in the browser; the server verifies the access token on /me/* calls.
 * Pages can define window.onAuthChanged(event) to react to sign-in and sign-out.
 */

// Teens never see Upgrade buttons (see guardUpgrades): these words, as on the pricing page and checkout, instead.
const GUARDIAN_TEXT = "Ask a parent or guardian";
const GUARDIAN_TITLE = "Paid plans are bought by a parent or guardian, with their own account.";
// Upgrade links and buttons anywhere on a page (header, limit messages, locked features, compare, lists).
const UPGRADE_SELECTOR = '#upgrade-btn, .upgrade-cta:not([data-auth]), .locked-feature a[href="/pricing"], '
  + 'a[data-upgrade], button[data-action="upgrade"], #pro-cta, [data-notify]';

document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth" id="auth-dialog" aria-labelledby="auth-title" aria-describedby="auth-reason">
    <div class="auth-body">
      <div class="auth-head">
        <svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect class="logo-bg" width="32" height="32" rx="9"/><path class="logo-bars" d="M9 23v-4.5M14.5 23v-7.5M20 23v-10.5" fill="none" stroke-width="3" stroke-linecap="round"/><circle class="logo-dot" cx="24.25" cy="8.25" r="2.75"/></svg>
        <h2 id="auth-title">Welcome to CollegeCopilot</h2>
        <button type="button" class="auth-close" id="auth-close" aria-label="Close"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
      </div>
      <p class="auth-reason" id="auth-reason">Sign in to save schools and keep notes on them.</p>
      <div class="auth-tabs" role="tablist">
        <button type="button" role="tab" id="tab-signin" aria-selected="true">Sign in</button>
        <button type="button" role="tab" id="tab-signup" aria-selected="false">Create account</button>
      </div>
      <form id="auth-form" novalidate>
        <!-- New accounts answer this first: nothing else is shown (or sent) until they pick 13 or older. -->
        <fieldset class="age-question" id="age-question" aria-describedby="age-error">
          <legend>How old are you?</legend>
          <label class="age-option"><input type="radio" name="age-group" value="under_13"> Under 13</label>
          <label class="age-option"><input type="radio" name="age-group" value="13_17"> 13 to 17</label>
          <label class="age-option"><input type="radio" name="age-group" value="18_plus"> 18 or older</label>
          <p class="field-error" id="age-error" hidden></p>
        </fieldset>
        <div class="age-blocked" id="age-blocked" role="alert" hidden>
          <strong>Sorry, you need to be 13 or older to create a CollegeCopilot account.</strong>
          <p>You can still search colleges, ask questions and compare schools without an account.</p>
        </div>
        <div class="auth-fields" id="auth-fields">
        <div class="field">
          <label for="auth-email">Email</label>
          <input type="email" id="auth-email" autocomplete="email" inputmode="email" spellcheck="false" required aria-describedby="auth-email-error">
          <p class="field-error" id="auth-email-error" hidden></p>
        </div>
        <div class="field">
          <label for="auth-password">Password</label>
          <input type="password" id="auth-password" autocomplete="current-password" minlength="6" required aria-describedby="auth-password-error">
          <p class="field-error" id="auth-password-error" hidden></p>
        </div>
        <p class="auth-forgot" id="auth-forgot"><button type="button" class="link-btn" id="forgot-btn">Forgot password?</button></p>
        <div class="check-field" id="guardian-check" hidden>
          <label class="terms-check">
            <input type="checkbox" id="guardian-agree" aria-describedby="guardian-error">
            <span>A parent or guardian knows I'm using CollegeCopilot</span>
          </label>
          <p class="field-error" id="guardian-error" hidden></p>
        </div>
        <div class="check-field" id="terms-check" hidden>
          <label class="terms-check">
            <input type="checkbox" id="terms-agree" aria-describedby="terms-error">
            <span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a>
              and <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a></span>
          </label>
          <p class="field-error" id="terms-error" hidden></p>
        </div>
        <button type="submit" id="auth-submit">Sign in</button>
        </div>
      </form>
      <div class="auth-alt" id="auth-alt">
      <div class="auth-divider">or</div>
      <button type="button" class="google-btn" id="google-btn">
        <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>
        Continue with Google
      </button>
      <p class="auth-consent" id="auth-consent">By continuing, you agree to our
        <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and
        <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</p>
      </div>
      <div class="auth-message" id="auth-message" role="alert" hidden></div>
    </div>
  </dialog>
`);

document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth upgrade" id="upgrade-dialog" aria-labelledby="upgrade-title" aria-describedby="upgrade-reason">
    <div class="auth-body">
      <div class="auth-head">
        <span class="auth-mark accent" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/></svg></span>
        <h2 id="upgrade-title"><span id="upgrade-title-text">Upgrade to Pro</span></h2>
        <button type="button" class="auth-close" id="upgrade-close" aria-label="Close"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
      </div>
      <p class="auth-reason" id="upgrade-reason"></p>
      <ul class="upgrade-list" id="upgrade-list">
        <li>Up to 60 AI questions a day (800 a month)</li>
        <li>Save unlimited schools and compare more side by side</li>
        <li>Bigger reach, match and safety lists</li>
        <li>Deadline calendar, CSV export and application checklists</li>
        <li>"Why this school?" fit analysis</li>
      </ul>
      <p class="auth-note" id="upgrade-free-note"></p>
      <div class="auth-actions">
        <a class="upgrade-cta" id="upgrade-cta" href="/pricing">See what Pro includes →</a>
        <a class="btn btn-secondary btn-block" id="upgrade-compare" href="/pricing" hidden>Compare Free and Pro</a>
        <button type="button" class="link-btn upgrade-later" id="upgrade-later">Not now</button>
      </div>
    </div>
  </dialog>
`);

// Accounts made with Google from the sign-in tab skip the sign-up questions, so they answer here once.
// Answering "Under 13" deletes the account that Google sign-in just created.
document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth" id="consent-dialog" aria-labelledby="consent-title" aria-describedby="consent-reason">
    <div class="auth-body">
      <div class="auth-head">
        <span class="auth-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 3 5 6v5c0 4.5 3 8.3 7 10 4-1.7 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/></svg></span>
        <h2 id="consent-title">One quick thing</h2>
      </div>
      <div id="consent-body">
      <p class="auth-reason" id="consent-reason">Before you continue, tell us your age group and agree to our terms. We don't ask for or keep your birth date.</p>
      <fieldset class="age-question" id="consent-age-question" aria-describedby="consent-age-error">
          <legend>How old are you?</legend>
          <label class="age-option"><input type="radio" name="consent-age-group" value="under_13"> Under 13</label>
          <label class="age-option"><input type="radio" name="consent-age-group" value="13_17"> 13 to 17</label>
          <label class="age-option"><input type="radio" name="consent-age-group" value="18_plus"> 18 or older</label>
          <p class="field-error" id="consent-age-error" hidden></p>
        </fieldset>
      <div class="check-field" id="consent-guardian-check" hidden>
        <label class="terms-check"><input type="checkbox" id="consent-guardian" aria-describedby="consent-guardian-error">
          <span>A parent or guardian knows I'm using CollegeCopilot</span></label>
        <p class="field-error" id="consent-guardian-error" hidden></p>
      </div>
      <div class="check-field">
        <label class="terms-check"><input type="checkbox" id="consent-terms" aria-describedby="consent-terms-error">
          <span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a>
            and <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a></span></label>
        <p class="field-error" id="consent-terms-error" hidden></p>
      </div>
      </div>
      <div class="auth-message" id="consent-message" role="alert" hidden></div>
      <div class="auth-actions">
        <button type="button" id="consent-save">Continue</button>
        <button type="button" class="link-btn" id="consent-sign-out">Sign out instead</button>
      </div>
    </div>
  </dialog>
`);

document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth" id="delete-dialog" aria-labelledby="delete-title" aria-describedby="delete-reason">
    <div class="auth-body" id="delete-body">
      <div class="auth-head">
        <span class="auth-mark danger" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg></span>
        <h2 id="delete-title">Delete your account?</h2>
        <button type="button" class="auth-close" id="delete-close" aria-label="Close"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
      </div>
      <p class="auth-reason" id="delete-reason">This permanently deletes, right away:</p>
      <ul class="delete-list">
        <li>Your saved schools, notes and application checklists</li>
        <li>Your reviews and your student profile</li>
        <li>Your sign-in account (email and password or Google link)</li>
        <li>Your Pro subscription, if you have one: it's cancelled and your Stripe billing record is deleted</li>
      </ul>
      <p class="callout danger">This can't be undone.</p>
      <div class="field">
        <label for="delete-confirm">Type DELETE to confirm</label>
        <input type="text" id="delete-confirm" autocomplete="off" autocapitalize="characters" spellcheck="false" aria-describedby="delete-confirm-help">
        <p class="field-help" id="delete-confirm-help">Capital letters, exactly as shown.</p>
      </div>
      <div class="auth-message" id="delete-message" role="alert" hidden></div>
      <div class="auth-actions">
        <button type="button" class="danger-btn" id="delete-account" disabled>Delete my account</button>
        <button type="button" class="link-btn" id="delete-cancel">Keep my account</button>
      </div>
    </div>
  </dialog>
`);

// A yes/no question in the app's own style (replaces the browser's confirm()): await confirmDialog({...}) is true on yes.
document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth" id="confirm-dialog" aria-labelledby="confirm-title" aria-describedby="confirm-text">
    <form class="auth-body" method="dialog">
      <div class="auth-head">
        <span class="auth-mark" id="confirm-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v4.5M12 16h.01"/></svg></span>
        <h2 id="confirm-title"></h2>
      </div>
      <p class="auth-reason" id="confirm-text"></p>
      <div class="auth-actions">
        <button type="submit" class="dialog-primary" id="confirm-yes" value="yes"></button>
        <button type="submit" class="btn btn-secondary btn-block" id="confirm-no" value="no">Cancel</button>
      </div>
    </form>
  </dialog>
`);

function confirmDialog({ title, message = "", confirmLabel = "OK", cancelLabel = "Cancel", danger = false }) {
  const dialog = document.getElementById("confirm-dialog");
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-text").textContent = message;
  document.getElementById("confirm-text").hidden = !message;
  const yes = document.getElementById("confirm-yes");
  yes.textContent = confirmLabel;
  yes.classList.toggle("danger-btn", danger);
  document.getElementById("confirm-no").textContent = cancelLabel;
  document.getElementById("confirm-mark").classList.toggle("danger", danger);
  dialog.returnValue = "";
  showDialog(dialog);
  document.getElementById(danger ? "confirm-no" : "confirm-yes").focus();
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "yes"), { once: true });
  });
}

// Shown after the user follows a password-reset link from their email.
document.body.insertAdjacentHTML("beforeend", `
  <dialog class="auth" id="recovery-dialog" aria-labelledby="recovery-title" aria-describedby="recovery-help">
    <div class="auth-body">
      <div class="auth-head">
        <span class="auth-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg></span>
        <h2 id="recovery-title">Set a new password</h2>
        <button type="button" class="auth-close" id="recovery-close" aria-label="Close"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
      </div>
      <form id="recovery-form" novalidate>
        <div class="field">
          <label for="recovery-password">New password</label>
          <input type="password" id="recovery-password" autocomplete="new-password" minlength="8" required aria-describedby="recovery-help recovery-password-error">
          <p class="field-help" id="recovery-help">Use at least 8 characters.</p>
          <p class="field-error" id="recovery-password-error" hidden></p>
        </div>
        <div class="field">
          <label for="recovery-confirm">Confirm new password</label>
          <input type="password" id="recovery-confirm" autocomplete="new-password" minlength="8" required aria-describedby="recovery-confirm-error">
          <p class="field-error" id="recovery-confirm-error" hidden></p>
        </div>
        <button type="submit" id="recovery-submit">Save new password</button>
      </form>
      <div class="auth-message" id="recovery-message" role="alert" hidden></div>
    </div>
  </dialog>
`);

const authDialog = document.getElementById("auth-dialog");
const authForm = document.getElementById("auth-form");
const authMessage = document.getElementById("auth-message");

// ---------- Dialog helpers ----------
// Focus goes back to whatever opened a dialog when it closes (or to the menu button, if the opener was in a menu
// that has since closed). Field errors are shown in text right under their field and linked with aria-describedby.
const dialogOpeners = new WeakMap();

function showDialog(dialog) {
  if (dialog.open) return;
  const opener = document.activeElement;
  if (opener && opener !== document.body && !dialog.contains(opener)) dialogOpeners.set(dialog, opener);
  dialog.showModal();
}

function focusTarget(el) {
  if (!el || !el.isConnected) return null;
  if (el.getClientRects().length && !el.closest("[hidden]")) return el;
  return el.closest(".user-menu-wrap")?.querySelector(".avatar-btn")
    || (el.closest(".app-nav, .site-nav") ? document.getElementById("nav-toggle") : null);
}

document.addEventListener("close", event => {
  const dialog = event.target;
  if (!(dialog instanceof HTMLDialogElement) || !dialog.classList.contains("auth")) return;
  const opener = dialogOpeners.get(dialog);
  dialogOpeners.delete(dialog);
  if (!document.querySelector("dialog[open]")) focusTarget(opener)?.focus({ preventScroll: true });
}, true);

// Shows (or clears, with "") the error for a field; the error element is the one in its aria-describedby ending in -error.
function fieldError(target, text) {
  if (typeof target === "string") target = document.getElementById(target);
  if (!target) return !text;
  const errorId = (target.getAttribute("aria-describedby") || "").split(/\s+/).find(id => id.endsWith("-error"));
  const box = errorId ? document.getElementById(errorId) : null;
  if (box) { box.textContent = text || ""; box.hidden = !text; }
  if (text) target.setAttribute("aria-invalid", "true");
  else target.removeAttribute("aria-invalid");
  return !text;
}

function clearFieldErrors(root) {
  root.querySelectorAll("[aria-invalid]").forEach(el => fieldError(el, ""));
}

function focusFirstInvalid(root) {
  const el = root.querySelector('[aria-invalid="true"]');
  (el?.tagName === "FIELDSET" ? el.querySelector("input") : el)?.focus();
}

// Typing in a field, or ticking a box, clears its error.
["input", "change"].forEach(type => document.addEventListener(type, event => {
  if (!event.target.closest?.("dialog.auth")) return;
  const field = event.target.closest('[aria-invalid="true"]');
  if (field) fieldError(field, "");
}));

let sb = null;            // Supabase client, once /config says sign-in is set up
let session = null;       // current Supabase session
let authReady = false;    // sign-in is available on this server
let googleEnabled = false;
let authMode = "signin";
const favorites = new Set();

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Heart button for a school; its state comes from the signed-in user's favorites.
// A heart button; `labeled` adds the words ("♡ Save to My Schools").
function saveButton(schoolId, name, labeled = false) {
  if (!schoolId || !authReady) return "";
  const saved = favorites.has(schoolId);
  return `<button type="button" class="save-btn${labeled ? " labeled" : ""}" data-school-id="${schoolId}"
    aria-pressed="${saved}" aria-label="Save ${escapeHtml(name)}" title="Save school">${heartText(saved, labeled)}</button>`;
}

function heartText(saved, labeled) {
  if (!labeled) return saved ? "♥" : "♡";
  return saved ? "♥ Saved to My Schools" : "♡ Save to My Schools";
}

// ---------- Accounts (Supabase Auth) ----------

function showToast(message) {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.setAttribute("role", "status");
  toast.textContent = message;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 2600);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${session?.access_token || ""}`,
      ...(options.headers || {}),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    openAuth("signin", "Your session expired. Please sign in again.");
    throw new Error("signed out");
  }
  if (res.status === 403 && data.detail?.age_check) {  // the account hasn't answered the age question yet
    checkConsent(true);
    throw new Error("signed out");
  }
  if (!res.ok) {
    const detail = typeof data.detail === "object" && data.detail ? data.detail : { message: data.detail };
    const err = new Error(detail.message || "We couldn't finish that. Please try again.");
    err.upgrade = Boolean(detail.upgrade);
    err.status = res.status;  // callers show a kind note instead of a raw server message for 5xx
    err.field = detail.field || null;  // the form field a validation message is about (workspace forms)
    throw err;
  }
  return data;
}

// ---------- Plans (Free / Pro) ----------

let plan = { plan: "free", limits: { daily_questions: 10, saved_schools: 3, compare_schools: 3 } };

function isPro() {  // any paid plan (Pro or Professional) unlocks the Pro features
  return plan.plan === "pro" || plan.plan === "professional";
}

// "$14.99", "$79": whole dollars without cents.
function formatMoney(cents, currency = "usd") {
  const amount = cents / 100;
  return amount.toLocaleString("en-US", { style: "currency", currency: (currency || "usd").toUpperCase(),
    minimumFractionDigits: Number.isInteger(amount) ? 0 : 2, maximumFractionDigits: 2 });
}

// A plan's price for "month" or "year" from /api/subscription (the amounts checkout charges), or null.
function planPrice(planName, interval) {
  const price = plan.prices?.[planName]?.[interval];
  if (price && price.amount_cents != null) return price;
  if (planName === "pro" && interval === "month" && plan.pro_price?.amount_cents != null) return plan.pro_price;
  // data-price="professional.founding": the founding offer /api/subscription reports (null when not offered).
  if (planName === "professional" && interval === "founding" && plan.founding?.amount_cents != null) return plan.founding;
  return null;
}

// "$14.99/month" (for buttons), from the price /api/subscription reports; "" until it loads.
function proPriceText() {
  const month = planPrice("pro", "month");
  return month ? `${formatMoney(month.amount_cents, month.currency)}/month` : "";
}

// "$14.99/month or a $79 season pass (12 months, one payment)", for sentences.
function proPricesText() {
  const month = planPrice("pro", "month");
  const season = planPrice("pro", "season");
  const parts = [];
  if (month) parts.push(`${formatMoney(month.amount_cents, month.currency)}/month`);
  if (season) parts.push(`a ${formatMoney(season.amount_cents, season.currency)} season pass (${season.months || 12} months, one payment)`);
  return parts.join(" or ");
}

function proCtaText() {
  const month = planPrice("pro", "month");
  return month ? `See Pro from ${formatMoney(month.amount_cents, month.currency)}/month →` : "See what Pro includes →";
}

function formatPlanDay(value) {
  return value ? new Date(value).toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" }) : "";
}

// One plain line about the subscription for the account menu and the pricing page ("" on Free).
function billingStatusText() {
  const label = (plan.plan === "professional" || plan.subscribed_plan === "professional") ? "Professional" : "Pro";
  if (plan.source === "app_trial" && plan.trial_end) {
    return `Free Professional trial until ${formatPlanDay(plan.trial_end)}. No card on file, so nothing is charged.`;
  }
  if (plan.source === "season_pass") {
    return `Season pass: Pro until ${formatPlanDay(plan.current_period_end)}. It doesn't renew, so nothing more is charged.`;
  }
  if (plan.status === "past_due") {
    return isPro() ? `Your last ${label} payment didn't go through. Update your card in Manage billing to keep ${label}.`
      : `Your ${label} payment didn't go through, so you're on Free. Update your card in Manage billing.`;
  }
  if (plan.status === "unpaid") return "Your last payment couldn't be collected, so you're on Free. Update your card in Manage billing.";
  if (!isPro()) return "";
  const every = plan.interval === "year" ? "Billed yearly" : plan.interval === "month" ? "Billed monthly" : "";
  if (plan.status === "trialing" && plan.trial_end) {
    return `Free trial until ${formatPlanDay(plan.trial_end)}.${plan.cancel_at_period_end ? " It won't renew." : " Your card is charged after that unless you cancel."}`;
  }
  if (plan.cancel_at_period_end) return `${label} ends on ${formatPlanDay(plan.current_period_end)}. Renew any time in Manage billing.`;
  const renews = plan.current_period_end ? formatPlanDay(plan.current_period_end) : "";
  if (every && renews) return `${every}, renews on ${renews}.`;
  if (renews) return `Renews on ${renews}.`;
  return every ? `${every}.` : "";
}

// What each plan includes, from /api/subscription (null = unlimited).
function planLimit(planName, key) {
  const value = plan.plans?.[planName]?.[key];
  return value === undefined ? undefined : value;
}

// Elements marked data-plan-value="free.saved_schools" or data-pro-price show the live values from
// /api/subscription; the HTML keeps today's values as a fallback for search engines and slow loads.
function applyPlanValues() {
  if (plan.plans) {
    document.querySelectorAll("[data-plan-value]").forEach(el => {
      const [name, key] = el.dataset.planValue.split(".");
      const value = planLimit(name, key);
      if (value !== undefined) el.textContent = value == null ? "Unlimited" : Number(value).toLocaleString("en-US");
    });
  }
  // data-price="pro.month": the live amount of that plan and interval (landing page and pricing page).
  document.querySelectorAll("[data-price]").forEach(el => {
    const [name, interval] = el.dataset.price.split(".");
    const price = planPrice(name, interval);
    if (price) el.textContent = formatMoney(price.amount_cents, price.currency);
  });
  const price = planPrice("pro", "month");
  if (price) document.querySelectorAll("[data-pro-price]").forEach(el => { el.textContent = formatMoney(price.amount_cents, price.currency); });
}

function renderUpgradeList() {
  const list = document.getElementById("upgrade-list");
  if (!list || !plan.plans) return;
  const compare = planLimit("pro", "compare_schools");
  const perGroup = planLimit("pro", "school_list_per_category");
  list.innerHTML = [
    `Up to ${plan.plans?.pro?.daily_questions || 60} AI questions a day (${plan.plans?.pro?.monthly_questions || 800} a month)`,
    `Save unlimited schools${compare ? ` and compare up to ${compare} side by side` : ""}`,
    perGroup ? `Reach, match and safety lists with up to ${perGroup} schools per group` : "Bigger reach, match and safety lists",
    "Deadline calendar, CSV export and application checklists",
    '"Why this school?" fit analysis',
  ].map(item => `<li>${escapeHtml(item)}</li>`).join("");
  const free = plan.plans.free || {};
  const note = document.getElementById("upgrade-free-note");
  if (note) {
    note.textContent = free.daily_questions
      ? `Free stays free: ${free.daily_questions} questions a day, ${free.saved_schools} saved schools and school lists with ${free.school_list_per_category} per group.`
      : "";
  }
}

async function loadPlan() {
  try {
    const res = await fetch("/api/subscription", {
      headers: session ? { Authorization: `Bearer ${session.access_token}` } : {},
    });
    if (res.ok) plan = await res.json();
  } catch { /* keep the free defaults */ }
  updatePlanUI();
  window.onPlanChanged?.(plan);
  return plan;
}

// Payments are turned off on this server: upgrade buttons offer "Notify me when paid plans open" instead of checkout.
function proComingSoon() {
  return plan.payments_enabled === false;
}

// ---------- "Notify me when paid plans open" (payments off) ----------
// One tap stores a flag and the plan on the account (POST /me/plan-interest); no email is asked for, the account
// already has one. Visitors are asked to create a free account first; teens see "Ask a parent or guardian".
const NOTIFY_TEXT = "Notify me when paid plans open";
const NOTIFIED_TEXT = "You're on the list";

function notifyLabel() {
  return plan.notify ? NOTIFIED_TEXT : NOTIFY_TEXT;
}

// A notify button for rendered HTML (limit cards, locked tools); the click is handled below for every page.
function notifyButtonHtml(planName = "pro", cls = "upgrade-cta") {
  return `<button type="button" class="${cls}" data-notify="${planName === "professional" ? "professional" : "pro"}"${plan.notify ? " aria-pressed=\"true\"" : ""}>${notifyLabel()}</button>`;
}

function refreshNotifyButtons() {
  document.querySelectorAll("[data-notify]").forEach(el => {
    el.textContent = notifyLabel();
    if (plan.notify) el.setAttribute("aria-pressed", "true");
    else el.removeAttribute("aria-pressed");
  });
}

async function notifyMe(planName = "pro") {
  if (!session) {
    openAuth("signup", "Create a free account (adults only for paid plans), then tap Notify me. We'll tell you at your account email when paid plans open.");
    return;
  }
  if (isMinorAccount()) { showToast(`${GUARDIAN_TEXT}: ${GUARDIAN_TITLE}`); return; }
  if (plan.notify) { showToast("You're already on the list. We'll email you at your account address when paid plans open."); return; }
  try {
    const { notify } = await api("/me/plan-interest", { method: "POST", body: JSON.stringify({ plan: planName }) });
    plan = { ...plan, notify };
    refreshNotifyButtons();
    window.onPlanChanged?.(plan);
    showToast("Thanks! We'll email you at your account address when paid plans open. Nothing else is shared.");
  } catch (err) { handleError(err); }
}

document.addEventListener("click", event => {
  const button = event.target.closest?.("[data-notify]");
  if (!button) return;
  event.preventDefault();
  notifyMe(button.dataset.notify);
});

// An upgrade link opens Pricing while payments are on; while they are off it becomes a "Notify me" button.
function setUpgradeCta(link, normalText, planName = "pro") {
  if (!link) return;
  if (!link.dataset.href) link.dataset.href = link.getAttribute("href") || "/pricing";
  const soon = proComingSoon();
  link.setAttribute("href", soon ? "#notify" : link.dataset.href);
  if (soon) {
    link.dataset.notify = planName;
    link.setAttribute("role", "button");
  } else {
    delete link.dataset.notify;
    link.removeAttribute("role");
  }
  link.classList.remove("coming-soon");
  link.removeAttribute("aria-disabled");
  link.textContent = soon ? notifyLabel() : normalText;
}

// While payments are off the dialog says so in its title and offers "Notify me" plus the plan comparison.
function syncUpgradeDialog() {
  const soon = proComingSoon();
  const minor = isMinorAccount();
  const title = document.getElementById("upgrade-title-text");
  if (title) title.textContent = minor ? "Pro is for adults" : soon ? "Paid plans open soon" : "Upgrade to Pro";
  const cta = document.getElementById("upgrade-cta");
  setUpgradeCta(cta, proCtaText());
  if (cta) cta.hidden = minor;
  const compare = document.getElementById("upgrade-compare");
  if (compare) compare.hidden = !soon;
  const later = document.getElementById("upgrade-later");
  if (later) later.textContent = soon ? "Close" : "Not now";
}

function showUpgrade(message) {
  document.getElementById("upgrade-reason").textContent =
    (message || "Get more questions and every tool for building your college list.")
    + (proPricesText() && !proComingSoon() && !isMinorAccount() ? ` Pro is ${proPricesText()}.` : "")
    + (proComingSoon() ? " Paid plans aren't open yet. Tap Notify me and we'll tell you at your account email; everything on Free keeps working."
      : plan.can_purchase === false ? ` ${GUARDIAN_TEXT}: ${GUARDIAN_TITLE.charAt(0).toLowerCase()}${GUARDIAN_TITLE.slice(1)}` : "");
  renderUpgradeList();
  syncUpgradeDialog();
  showDialog(document.getElementById("upgrade-dialog"));
}

// Error from api(): show the upgrade prompt for Pro-only actions, otherwise a toast.
function handleError(err) {
  if (err.message === "signed out") return;
  if (err.upgrade) showUpgrade(err.message);
  else showToast(err.message);
}

async function openBillingPortal() {
  try {
    const { url } = await api("/api/billing-portal", { method: "POST" });
    location.href = url;
  } catch (err) { handleError(err); }
}

// Download a Pro file (.ics, .csv) with the sign-in token, which a plain link can't send.
async function downloadFile(path, filename) {
  if (!session) { openAuth("signin", "Sign in to download."); return; }
  const res = await fetch(path, { headers: { Authorization: `Bearer ${session.access_token}` } });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = typeof data.detail === "object" && data.detail ? data.detail : { message: data.detail };
    handleError(Object.assign(new Error(detail.message || "Download failed"), { upgrade: Boolean(detail.upgrade) }));
    return;
  }
  const url = URL.createObjectURL(await res.blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// The Workspace tab (Professional workspace) is shown when the plan or trial includes it, and on its own page.
function updateWorkspaceTab() {
  const tab = document.querySelector('#app-nav a[data-tab="workspace"]');
  if (tab) tab.hidden = !(plan.workspace?.allowed || location.pathname === "/workspace");
}

// Teens (the server's can_purchase false, which also covers an account that once answered "13-17") never see an
// Upgrade button: the same words as the pricing page and checkout, "Ask a parent or guardian", stand in its place.
function isMinorAccount() {
  return Boolean(session) && plan.can_purchase === false && !isPro();
}

function guardUpgrades(root = document) {
  if (!isMinorAccount() || !root.querySelectorAll) return;
  const found = [...(root.matches?.(UPGRADE_SELECTOR) ? [root] : []), ...root.querySelectorAll(UPGRADE_SELECTOR)];
  for (const el of found) {
    if (el.id === "upgrade-btn") { el.hidden = true; continue; }  // no room in the header: just no button
    if (el.closest("#upgrade-dialog")) continue;  // the dialog has its own minor wording (syncUpgradeDialog)
    const note = document.createElement("span");
    note.className = "guardian-note";
    note.textContent = GUARDIAN_TEXT;
    note.title = GUARDIAN_TITLE;
    el.replaceWith(note);
  }
}

let upgradeObserver = null;
function watchUpgrades() {
  guardUpgrades();
  if (upgradeObserver || !isMinorAccount() || typeof MutationObserver === "undefined") return;
  // Answers, limit messages and locked sections are drawn after the plan loads: check what each one adds.
  upgradeObserver = new MutationObserver(records => {
    for (const record of records) record.addedNodes.forEach(node => { if (node.nodeType === 1) guardUpgrades(node); });
  });
  upgradeObserver.observe(document.body, { childList: true, subtree: true });
}

function updatePlanUI() {
  updateWorkspaceTab();
  document.body.classList.toggle("is-pro", isPro());
  // "Upgrade" button in the header (not on the landing or pricing pages).
  const account = document.querySelector("header .header-inner > .account");
  const skip = ["/", "/pricing", "/for-consultants", "/for-families"].includes(location.pathname);
  if (account && !skip && !document.getElementById("upgrade-btn")) {
    account.insertAdjacentHTML("afterbegin",
      `<a class="header-btn upgrade-btn" id="upgrade-btn" href="/pricing" aria-label="Upgrade to Pro"><svg class="icon icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/></svg><span class="btn-label">Upgrade</span></a>`);
  }
  const upgrade = document.getElementById("upgrade-btn");
  // Visitors get Sign up only (no Upgrade next to it); paid plans and trials, and teens, get none.
  if (upgrade) upgrade.hidden = !session || isPro() || isMinorAccount();
  refreshNotifyButtons();
  watchUpgrades();
  syncUpgradeDialog();
  renderUpgradeList();
  applyPlanValues();
  const avatar = document.getElementById("avatar-btn");
  if (avatar) avatar.classList.toggle("pro", isPro());
  const badge = document.getElementById("menu-plan");
  if (badge) {
    const every = isPro() && plan.interval ? ` · ${plan.interval === "year" ? "yearly" : "monthly"}` : "";
    const trial = isPro() && plan.status === "trialing" ? " · trial" : "";
    const season = plan.source === "season_pass" ? " · season pass" : "";
    badge.innerHTML = isPro()
      ? `<span class="pro-badge">PRO</span> ${plan.plan === "professional" ? "Professional" : "Pro"} plan${plan.interval === "season" ? "" : every}${trial}${season}` : "Free plan";
  }
  const status = document.getElementById("menu-billing-status");
  if (status) {
    status.textContent = billingStatusText();
    status.hidden = !status.textContent;
    status.classList.toggle("warn", ["past_due", "unpaid"].includes(plan.status));
  }
  const billing = document.getElementById("menu-billing");
  if (billing) billing.textContent = plan.has_billing ? "Manage billing" : "See plans and pricing";
  const plans = document.getElementById("menu-plans");
  if (plans) plans.hidden = !plan.has_billing;
}

function setAuthMode(mode) {
  authMode = mode;
  const signup = mode === "signup";
  document.getElementById("tab-signin").setAttribute("aria-selected", String(!signup));
  document.getElementById("tab-signup").setAttribute("aria-selected", String(signup));
  document.getElementById("auth-submit").textContent = signup ? "Create account" : "Sign in";
  document.getElementById("auth-password").autocomplete = signup ? "new-password" : "current-password";
  // New accounts tick the box; the sign-in tab notes that continuing with Google means agreeing.
  document.getElementById("terms-check").hidden = !signup;
  document.getElementById("auth-consent").hidden = signup;
  document.getElementById("auth-forgot").hidden = signup;
  setAuthMessage("");
  clearFieldErrors(authDialog);
  updateAgeGate();
}

// ---------- Age question (sign-up) ----------
// Nothing about the person is asked for, or sent anywhere, until they say they are 13 or older. No birth date
// is asked or stored: only the age group ("13_17" or "18_plus") and when they answered, in their account.
// After "Under 13", this browser tab won't offer sign-up again (sessionStorage), so the answer can't just be
// changed on the spot.
const AGE_BLOCK_KEY = "cc-age-blocked";

function ageBlocked() {
  try { return sessionStorage.getItem(AGE_BLOCK_KEY) === "1"; } catch { return false; }
}

function blockAge() {
  try { sessionStorage.setItem(AGE_BLOCK_KEY, "1"); } catch { /* private mode: the form still blocks */ }
}

function chosenAge(prefix = "") {
  return document.querySelector(`input[name="${prefix}age-group"]:checked`)?.value || null;
}

function updateAgeGate() {
  const signup = authMode === "signup";
  const group = chosenAge();
  if (signup && group === "under_13") blockAge();
  const blocked = signup && (ageBlocked() || group === "under_13");
  const open = !signup || (!blocked && Boolean(group));
  document.getElementById("age-question").hidden = !signup || blocked;
  document.getElementById("age-blocked").hidden = !blocked;
  document.getElementById("auth-fields").hidden = !open;
  document.getElementById("auth-alt").hidden = !open;
  document.getElementById("guardian-check").hidden = !(signup && group === "13_17");
  if (blocked) {
    document.getElementById("auth-email").value = "";
    document.getElementById("auth-password").value = "";
  }
}

function setAuthMessage(text, kind = "error") {
  authMessage.hidden = !text;
  authMessage.textContent = text;
  authMessage.className = `auth-message ${kind}`;
}

function openAuth(mode = "signin", reason = "Sign in to save schools and keep notes on them.") {
  if (!authReady) return;
  setAuthMode(mode);
  document.getElementById("auth-reason").textContent = reason;
  showDialog(authDialog);
  const first = mode === "signup" ? document.querySelector('input[name="age-group"]') : null;
  (first && !document.getElementById("age-question").hidden ? first : document.getElementById("auth-email")).focus();
}

// Account button in the header: the user's Google photo (or their initial) opens a small menu.
function ensureAccountMenu(box) {
  if (document.getElementById("avatar-btn")) return;
  box.insertAdjacentHTML("beforeend", `
    <div class="user-menu-wrap">
      <button type="button" class="avatar-btn" id="avatar-btn" aria-haspopup="menu" aria-expanded="false"
              aria-controls="user-menu" aria-label="Account menu"></button>
      <div class="user-menu" id="user-menu" role="menu" hidden>
        <div class="user-menu-name" id="user-menu-name"></div>
        <div class="user-menu-email" id="user-menu-email"></div>
        <div class="user-menu-billing" aria-label="Billing">
          <div class="user-menu-label">Billing</div>
          <div class="user-menu-plan" id="menu-plan">Free plan</div>
          <div class="user-menu-status" id="menu-billing-status" hidden></div>
        </div>
        <button type="button" role="menuitem" id="menu-billing">See plans and pricing</button>
        <a role="menuitem" class="user-menu-link" id="menu-plans" href="/pricing" hidden>Compare plans</a>
        <button type="button" role="menuitem" id="menu-sign-out">Sign out</button>
        <button type="button" role="menuitem" id="menu-delete">Delete my account</button>
      </div>
    </div>`);
  const button = document.getElementById("avatar-btn");
  const menu = document.getElementById("user-menu");
  const setOpen = open => { menu.hidden = !open; button.setAttribute("aria-expanded", String(open)); };
  button.addEventListener("click", () => setOpen(menu.hidden));
  document.addEventListener("click", event => { if (!event.target.closest(".user-menu-wrap")) setOpen(false); });
  document.addEventListener("keydown", event => { if (event.key === "Escape") setOpen(false); });
  document.getElementById("menu-sign-out").addEventListener("click", () => { setOpen(false); sb?.auth.signOut(); });
  // Open the dialog first, so focus can return to the account button when it closes.
  document.getElementById("menu-delete").addEventListener("click", () => { openDeleteAccount(); setOpen(false); });
  document.getElementById("menu-billing").addEventListener("click", () => {
    setOpen(false);
    if (plan.has_billing) openBillingPortal();  // card, invoices, switch plan or period, cancel (Stripe portal)
    else location.href = "/pricing";
  });
  updatePlanUI();
}

function profileOf(user) {
  const meta = user?.user_metadata || {};
  const picture = meta.avatar_url || meta.picture || "";
  return {
    name: meta.full_name || meta.name || "",
    email: user?.email || "",
    picture: /^https:\/\//.test(picture) ? picture : "",
  };
}

function updateAuthUI() {
  const signedIn = Boolean(session);
  document.body.classList.toggle("signed-in", signedIn);
  const signedOut = document.getElementById("signed-out");
  const signedInBox = document.getElementById("signed-in");
  if (signedOut) signedOut.hidden = !authReady || signedIn;
  if (!signedInBox) return;
  signedInBox.hidden = !signedIn;
  if (!signedIn) return;
  ensureAccountMenu(signedInBox);
  const user = profileOf(session.user);
  const initial = (user.name || user.email || "?").trim().charAt(0).toUpperCase();
  const avatar = document.getElementById("avatar-btn");
  avatar.innerHTML = user.picture
    ? `<img src="${escapeHtml(user.picture)}" alt="" referrerpolicy="no-referrer">`
    : `<span>${escapeHtml(initial)}</span>`;
  avatar.querySelector("img")?.addEventListener("error", () => {
    avatar.innerHTML = `<span>${escapeHtml(initial)}</span>`;  // photo failed to load
  });
  avatar.classList.toggle("pro", isPro());
  document.getElementById("user-menu-name").textContent = user.name;
  document.getElementById("user-menu-email").textContent = user.email;
}

function refreshHearts() {
  document.querySelectorAll(".save-btn").forEach(btn => {
    const saved = favorites.has(Number(btn.dataset.schoolId));
    btn.setAttribute("aria-pressed", String(saved));
    btn.textContent = heartText(saved, btn.classList.contains("labeled"));
  });
  const count = document.getElementById("saved-count");
  if (count) {
    count.textContent = favorites.size;
    count.hidden = !session || favorites.size === 0;
  }
}

async function loadFavoriteIds() {
  try {
    const data = await api("/me/favorite-ids");
    favorites.clear();
    data.ids.forEach(id => favorites.add(id));
  } catch { /* api() already asked the user to sign in again */ }
  refreshHearts();
}

async function toggleSave(schoolId) {
  if (!session) {
    openAuth("signin", "Sign in to save schools.");
    return;
  }
  const wasSaved = favorites.has(schoolId);
  wasSaved ? favorites.delete(schoolId) : favorites.add(schoolId);
  refreshHearts();
  try {
    await api(`/me/favorites/${schoolId}`, { method: wasSaved ? "DELETE" : "PUT" });
    showToast(wasSaved ? "Removed from your schools." : "Saved to your schools.");
  } catch (err) {
    wasSaved ? favorites.add(schoolId) : favorites.delete(schoolId);
    refreshHearts();
    handleError(err);
  }
}

async function submitAuth(event) {
  event.preventDefault();
  const email = document.getElementById("auth-email").value.trim();
  const password = document.getElementById("auth-password").value;
  const signup = authMode === "signup";
  setAuthMessage("");
  let fieldsOk = fieldError("auth-email", !email ? "Enter your email address."
    : !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? "Enter an email address like name@example.com." : "");
  fieldsOk = fieldError("auth-password", password.length >= 6 ? ""
    : signup ? "Choose a password with at least 6 characters."
    : password ? "Passwords have at least 6 characters. Check for a typo." : "Enter your password.") && fieldsOk;
  if (signup && !termsAccepted()) fieldsOk = false;
  if (!fieldsOk) { focusFirstInvalid(authDialog); return; }
  const submit = document.getElementById("auth-submit");
  submit.disabled = true;
  try {
    const captchaToken = await signupCaptcha();
    if (signup) {
      const { data, error } = await sb.auth.signUp({
        email,
        password,
        options: {
          emailRedirectTo: location.origin + location.pathname,
          data: consentData(chosenAge()),
          ...(captchaToken ? { captchaToken } : {}),
        },
      });
      if (error) throw error;
      if (!data.session) {
        setAuthMessage(`Check ${email} for a link to confirm your account, then sign in.`, "info");
      }
    } else {
      const { error } = await sb.auth.signInWithPassword({ email, password, options: captchaToken ? { captchaToken } : {} });
      if (error) throw error;
    }
  } catch (err) {
    setAuthMessage(err.message || "Could not sign in.");
  } finally {
    submit.disabled = false;
  }
}

const TERMS_VERSION = "2026-12";

// When the owner turns on Supabase's CAPTCHA (Turnstile) setting, sign-up, sign-in and password resets need a
// token (SUPABASE_CAPTCHA=on on the server). Otherwise this resolves null and nothing is loaded.
async function signupCaptcha() {
  if (!window.humanCheck) return null;
  const config = await window.humanCheck.getConfig();
  if (!config.enabled || !config.signup) return null;
  return window.humanCheck.getToken("Please confirm you're a person to continue. It keeps fake accounts out.");
}

// "Forgot password?": Supabase emails a link back to /chat, which fires PASSWORD_RECOVERY.
async function sendPasswordReset() {
  const email = document.getElementById("auth-email").value.trim();
  if (!email) {
    fieldError("auth-email", "Enter your email here, then choose Forgot password? again.");
    document.getElementById("auth-email").focus();
    return;
  }
  const button = document.getElementById("forgot-btn");
  button.disabled = true;
  try {
    const captchaToken = await signupCaptcha();
    const { error } = await sb.auth.resetPasswordForEmail(email, { redirectTo: location.origin + "/chat",
      ...(captchaToken ? { captchaToken } : {}) });
    if (error) throw error;
    setAuthMessage("Check your email for a reset link.", "info");
  } catch (err) {
    setAuthMessage(err.message || "Couldn't send a reset link. Please try again.");
  } finally {
    button.disabled = false;
  }
}

function setRecoveryMessage(text, kind = "error") {
  const box = document.getElementById("recovery-message");
  box.hidden = !text;
  box.textContent = text;
  box.className = `auth-message ${kind}`;
}

function openRecovery() {
  const dialog = document.getElementById("recovery-dialog");
  if (authDialog.open) authDialog.close();
  document.getElementById("recovery-form").hidden = false;
  setRecoveryMessage("");
  clearFieldErrors(dialog);
  showDialog(dialog);
  document.getElementById("recovery-password").focus();
}

async function submitRecovery(event) {
  event.preventDefault();
  const password = document.getElementById("recovery-password").value;
  const confirmPassword = document.getElementById("recovery-confirm").value;
  const lengthOk = fieldError("recovery-password", password.length < 8 ? "That's too short for a new password." : "");
  const matchOk = fieldError("recovery-confirm", lengthOk && password !== confirmPassword ? "The two passwords don't match." : "");
  if (!lengthOk || !matchOk) { focusFirstInvalid(document.getElementById("recovery-dialog")); return; }
  setRecoveryMessage("");
  const submit = document.getElementById("recovery-submit");
  submit.disabled = true;
  try {
    const { error } = await sb.auth.updateUser({ password });
    if (error) throw error;
    document.getElementById("recovery-form").reset();
    document.getElementById("recovery-form").hidden = true;
    setRecoveryMessage("Your password has been updated. You're signed in.", "info");
  } catch (err) {
    setRecoveryMessage(err.message || "Couldn't update your password. Please try again.");
  } finally {
    submit.disabled = false;
  }
}

function termsAccepted() {
  const group = chosenAge();
  if (!group || group === "under_13" || ageBlocked()) {
    updateAgeGate();
    if (!group) fieldError("age-question", "Please tell us how old you are.");
    return false;
  }
  const guardianOk = group !== "13_17" || fieldError("guardian-agree", document.getElementById("guardian-agree").checked
    ? "" : "Please confirm that a parent or guardian knows you're using CollegeCopilot.");
  const termsOk = fieldError("terms-agree", document.getElementById("terms-agree").checked
    ? "" : "Please agree to the Terms of Service and Privacy Policy to create an account.");
  if (!guardianOk || !termsOk) {
    focusFirstInvalid(authDialog);
    return false;
  }
  return true;
}

// Stored in the Supabase user's metadata when they agree (the server checks age_confirmed_at and age_group).
function consentData(group) {
  const now = new Date().toISOString();
  return { terms_accepted_at: now, terms_version: TERMS_VERSION, age_confirmed_at: now, age_group: group };
}

// ---------- Consent for accounts made without the sign-up form (Google) ----------

const consentDialog = document.getElementById("consent-dialog");

function needsConsent(user) {
  const meta = user?.user_metadata || {};
  return Boolean(user) && (!meta.terms_accepted_at || !meta.age_confirmed_at || meta.age_group === "under_13");
}

function checkConsent(force = false) {
  if (!force && !needsConsent(session?.user)) {
    if (consentDialog.open) consentDialog.close();
    return;
  }
  showDialog(consentDialog);
}

function consentError(text) {
  const message = document.getElementById("consent-message");
  message.hidden = !text;
  message.className = "auth-message error";
  message.textContent = text;
}

// Under 13: the account Google sign-in just made is deleted at once (app data and the sign-in itself).
async function removeUnderageAccount() {
  blockAge();
  const button = document.getElementById("consent-save");
  button.disabled = true;
  try {
    await api("/me/account", { method: "DELETE" });
  } catch { /* signed out already, or a server problem: sign out below either way */ }
  await sb?.auth.signOut().catch(() => {});
  document.getElementById("consent-body").innerHTML = `
    <p class="auth-reason"><strong>Sorry, you need to be 13 or older to have a CollegeCopilot account.</strong>
      We've deleted the account that was just created. You can still search colleges, ask questions and compare
      schools without an account.</p>`;
  consentError("");
  button.textContent = "OK";
  button.disabled = false;
  button.onclick = () => { consentDialog.close(); location.href = "/"; };
  document.getElementById("consent-sign-out").hidden = true;
}

document.addEventListener("change", event => {
  if (event.target.name === "age-group") { setAuthMessage(""); updateAgeGate(); }
  if (event.target.name === "consent-age-group") {
    document.getElementById("consent-guardian-check").hidden = event.target.value !== "13_17";
  }
});

async function saveConsent() {
  if (document.getElementById("consent-save").textContent === "OK") return;  // after an under-13 answer
  const group = chosenAge("consent-");
  consentError("");
  if (!group) {
    fieldError("consent-age-question", "Please tell us how old you are.");
    focusFirstInvalid(consentDialog);
    return;
  }
  if (group === "under_13" || ageBlocked()) { await removeUnderageAccount(); return; }
  if (group === "13_17" && !document.getElementById("consent-guardian").checked) {
    fieldError("consent-guardian", "Please confirm that a parent or guardian knows you're using CollegeCopilot.");
    focusFirstInvalid(consentDialog);
    return;
  }
  if (!document.getElementById("consent-terms").checked) {
    fieldError("consent-terms", "Please agree to the Terms of Service and Privacy Policy to continue.");
    focusFirstInvalid(consentDialog);
    return;
  }
  const message = document.getElementById("consent-message");
  const button = document.getElementById("consent-save");
  button.disabled = true;
  const { data, error } = await sb.auth.updateUser({ data: consentData(group) });
  button.disabled = false;
  if (error) {
    message.hidden = false;
    message.className = "auth-message error";
    message.textContent = error.message || "Could not save. Please try again.";
    return;
  }
  if (data?.user && session) session = { ...session, user: data.user };
  // A fresh token carries the new answer, so nothing that saw the old one keeps asking.
  const refreshed = await sb.auth.refreshSession().catch(() => null);
  if (refreshed?.data?.session) session = refreshed.data.session;
  consentDialog.close();
}

consentDialog.addEventListener("cancel", event => event.preventDefault());  // stays until accepted
document.getElementById("consent-save").addEventListener("click", saveConsent);
document.getElementById("consent-sign-out").addEventListener("click", () => { consentDialog.close(); sb?.auth.signOut(); });

// ---------- Delete my account ----------

const deleteDialog = document.getElementById("delete-dialog");

function openDeleteAccount() {
  if (!session) return;
  document.getElementById("delete-confirm").value = "";
  document.getElementById("delete-account").disabled = true;
  document.getElementById("delete-message").hidden = true;
  showDialog(deleteDialog);
  document.getElementById("delete-confirm").focus();
}

async function deleteAccount() {
  const button = document.getElementById("delete-account");
  const message = document.getElementById("delete-message");
  button.disabled = true;
  button.textContent = "Deleting...";
  let result;
  try {
    result = await api("/me/account", { method: "DELETE" });
  } catch (err) {
    button.disabled = false;
    button.textContent = "Delete my account";
    if (err.message === "signed out") { deleteDialog.close(); return; }
    message.hidden = false;
    message.className = "auth-message error";
    message.textContent = `${err.message} Nothing was deleted. Please try again.`;
    return;
  }
  await sb?.auth.signOut().catch(() => {});
  document.getElementById("delete-body").innerHTML = `
    <div class="auth-head"><span class="auth-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg></span><h2 id="delete-title">Your account is deleted</h2></div>
    <p class="auth-reason">${result?.sign_in_deleted === false
      ? "Your saved schools, notes, reviews and profile are deleted. Your sign-in will be fully removed within a few days."
      : "Everything we kept for your account has been removed."} Thanks for using CollegeCopilot,
      and good luck with your college search!</p>
    <button type="button" class="dialog-primary" id="delete-done">Done</button>`;
  document.getElementById("delete-done").addEventListener("click", () => { location.href = "/"; });
  document.getElementById("delete-done").focus();
}

document.getElementById("delete-confirm").addEventListener("input", event => {
  document.getElementById("delete-account").disabled = event.target.value.trim() !== "DELETE";
});
document.getElementById("delete-account").addEventListener("click", deleteAccount);
document.getElementById("delete-close").addEventListener("click", () => deleteDialog.close());
document.getElementById("delete-cancel").addEventListener("click", () => deleteDialog.close());

async function signInWithGoogle() {
  if (authMode === "signup" && !termsAccepted()) return;
  await authSettings;  // whether Google is turned on in Supabase
  if (!googleEnabled) {
    setAuthMessage("Google sign-in isn't turned on yet. Please use email for now.");
    return;
  }
  const button = document.getElementById("google-btn");
  button.disabled = true;
  const { error } = await sb.auth.signInWithOAuth({
    provider: "google", options: { redirectTo: `${location.origin}/` },  // homepage; it forwards signed-in users to /chat
  });
  if (error) {
    button.disabled = false;
    setAuthMessage(error.message);
  }
}

// A failed or cancelled Google sign-in comes back with ?error_description=... in the URL.
function takeAuthErrorFromUrl() {
  const query = new URLSearchParams(location.search);
  const hash = new URLSearchParams(location.hash.slice(1));
  const message = query.get("error_description") || hash.get("error_description");
  if (!message) return null;
  for (const key of ["error", "error_code", "error_description"]) query.delete(key);
  const rest = query.toString();
  history.replaceState(history.state, "", location.pathname + (rest ? `?${rest}` : ""));
  return message;
}

let authSettings = Promise.resolve();

async function initAuth() {
  const authError = takeAuthErrorFromUrl();
  if (authError) setTimeout(() => showToast(`Sign-in didn't finish: ${authError}`), 300);
  try {
    const config = (await (await fetch("/config")).json()).supabase || {};
    if (!config.url || !config.anon_key || !window.supabase) { await loadPlan(); return; }
    sb = window.supabase.createClient(config.url, config.anon_key, {
      auth: { flowType: "pkce", persistSession: true, detectSessionInUrl: true },
    });
    authReady = true;
    authSettings = fetch(`${config.url}/auth/v1/settings`, { headers: { apikey: config.anon_key } })
      .then(r => r.json()).then(s => { googleEnabled = Boolean(s.external?.google); }).catch(() => {});
    sb.auth.onAuthStateChange((event, newSession) => {
      session = newSession;
      updateAuthUI();
      // Supabase advises not to await other calls inside this callback.
      setTimeout(() => {
        if (event === "PASSWORD_RECOVERY") openRecovery();
        if (session) {
          loadFavoriteIds();
          checkConsent();
          if (event === "SIGNED_IN" && authDialog.open) authDialog.close();
        } else {
          favorites.clear();
          refreshHearts();
        }
        loadPlan().finally(() => window.onAuthChanged?.(event));
      }, 0);
    });
  } catch {
    authReady = false;
  }
  updateAuthUI();
}

const fmt = {
  pct: v => (v == null ? "—" : `${(Number(v) * 100).toFixed(1)}%`),
  money: v => (v == null ? "—" : `$${Math.round(Number(v)).toLocaleString()}`),
  int: v => (v == null ? "—" : Math.round(Number(v)).toLocaleString()),
  date: v => new Date(v).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }),
};

document.addEventListener("click", event => {
  const trigger = event.target.closest("[data-auth]");
  if (trigger) openAuth(trigger.dataset.auth === "signup" ? "signup" : "signin",
    trigger.closest(".sign-in-hint") ? "Sign in to save schools." : undefined);
});
document.getElementById("tab-signin").addEventListener("click", () => setAuthMode("signin"));
document.getElementById("tab-signup").addEventListener("click", () => setAuthMode("signup"));
document.getElementById("auth-close").addEventListener("click", () => authDialog.close());
authDialog.addEventListener("click", event => { if (event.target === authDialog) authDialog.close(); });
authForm.addEventListener("submit", submitAuth);
document.getElementById("google-btn").addEventListener("click", signInWithGoogle);
document.getElementById("forgot-btn").addEventListener("click", sendPasswordReset);
document.getElementById("recovery-form").addEventListener("submit", submitRecovery);
document.getElementById("recovery-close").addEventListener("click", () => document.getElementById("recovery-dialog").close());

// ---------- App navigation (chat, school profiles, compare, pricing) ----------

const NAV_TABS = [
  { key: "ask", label: "Ask", href: "/chat" },
  { key: "lists", label: "Lists", href: "/lists" },
  { key: "compare", label: "Compare", href: "/compare" },
  { key: "saved", label: "My Schools", href: "/chat#saved" },
  { key: "pricing", label: "Pricing", href: "/pricing" },
  // Professional workspace: shown to Professional users and during the trial (see updateWorkspaceTab).
  { key: "workspace", label: "Workspace", href: "/workspace", professional: true },
];

function currentTab() {
  if (location.pathname === "/chat") return location.hash === "#saved" ? "saved" : "ask";
  if (location.pathname === "/lists") return "lists";
  if (location.pathname === "/compare") return "compare";
  if (location.pathname === "/pricing") return "pricing";
  if (location.pathname === "/workspace") return "workspace";
  return null;  // school profiles: no tab is current
}

// Icons for the mobile menu (24px grid, 1.75 stroke: see docs/design/DESIGN_SYSTEM.md, Iconography).
const NAV_ICONS = {
  ask: '<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 19.5l1.4-4.6A7.5 7.5 0 1 1 20 11.5z"/>',
  lists: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>',
  compare: '<path d="M12 4v16M6 8l-3 6a3 3 0 0 0 6 0zM18 8l-3 6a3 3 0 0 0 6 0zM6 8h12"/>',
  saved: '<path d="M12 20s-7-4.4-8.6-8.7C2.2 8 4 5 7.2 5c2 0 3.4 1.1 4.8 2.7C13.4 6.1 14.8 5 16.8 5 20 5 21.8 8 20.6 11.3 19 15.6 12 20 12 20z"/>',
  pricing: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><path d="M8 8h.01"/>',
  workspace: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M17.5 14.6A6.5 6.5 0 0 1 21.5 20"/>',
};
const navIcon = key => NAV_ICONS[key]
  ? `<svg class="nav-icon icon" viewBox="0 0 24 24" aria-hidden="true">${NAV_ICONS[key]}</svg>` : "";

function renderAppNav() {
  const inner = document.querySelector("header .header-inner");
  const appPage = ["/chat", "/lists", "/compare", "/pricing", "/workspace", "/help"].includes(location.pathname)
    || location.pathname.startsWith("/school/");
  if (!inner || !appPage || document.getElementById("app-nav")) return;
  const tabs = NAV_TABS.map(tab => `<a href="${tab.href}" data-tab="${tab.key}"${
    tab.professional && location.pathname !== tab.href ? " hidden" : ""}>${navIcon(tab.key)}<span>${tab.label}</span>${
    tab.key === "saved" ? `<span class="saved-count" id="saved-count" hidden>0</span>` : ""}</a>`).join("");
  const brand = inner.querySelector(".brand") || inner.querySelector("div");
  brand.insertAdjacentHTML("afterend", `<nav class="app-nav" id="app-nav" aria-label="Main">${tabs}</nav>`);
  document.body.classList.add("has-app-nav");
  updateNavActive();
}

// Phones and small tablets: the main navigation opens from a menu button as a sheet under the header.
function renderNavToggle() {
  const inner = document.querySelector("header .header-inner");
  const nav = inner?.querySelector(".app-nav, .site-nav");
  if (!nav || document.getElementById("nav-toggle")) return;
  if (!nav.id) nav.id = "site-nav";
  inner.insertAdjacentHTML("beforeend", `<button type="button" class="nav-toggle" id="nav-toggle" aria-expanded="false"
      aria-controls="${nav.id}" aria-label="Menu">
      <svg class="icon when-closed" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      <svg class="icon when-open" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
    </button>`);
  const toggle = document.getElementById("nav-toggle");
  const setOpen = open => {
    document.body.classList.toggle("nav-open", open);
    toggle.setAttribute("aria-expanded", String(open));
  };
  toggle.addEventListener("click", () => {
    const open = !document.body.classList.contains("nav-open");
    setOpen(open);
    if (open) nav.querySelector("a")?.focus();
  });
  nav.addEventListener("click", event => { if (event.target.closest("a")) setOpen(false); });
  document.addEventListener("click", event => {
    if (document.body.classList.contains("nav-open") && !event.target.closest("header")) setOpen(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && document.body.classList.contains("nav-open")) { setOpen(false); toggle.focus(); }
  });
  window.matchMedia("(min-width: 861px)").addEventListener("change", event => { if (event.matches) setOpen(false); });
}

function updateNavActive() {
  const active = currentTab();
  document.querySelectorAll("#app-nav a").forEach(link => {
    const on = link.dataset.tab === active;
    link.classList.toggle("active", on);
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

document.addEventListener("click", event => {
  const tab = event.target.closest('#app-nav a[data-tab="saved"]');
  if (!tab || location.pathname !== "/chat") return;
  event.preventDefault();  // on the chat page, switch views without reloading
  if (location.hash === "#saved") window.onSavedClick?.();
  else location.hash = "saved";
});
window.addEventListener("hashchange", updateNavActive);
renderAppNav();
renderNavToggle();

document.getElementById("upgrade-close").addEventListener("click", () => document.getElementById("upgrade-dialog").close());
document.getElementById("upgrade-later").addEventListener("click", () => document.getElementById("upgrade-dialog").close());
document.getElementById("upgrade-dialog").addEventListener("click", event => {
  if (event.target.id === "upgrade-dialog") event.target.close();
});
