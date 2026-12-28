// pricing.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
const params = new URLSearchParams(location.search);
const freeCta = document.getElementById("free-cta");
const LABELS = { pro: "Pro", professional: "Professional" };
let interval = params.get("interval") === "year" ? "year" : "month";
let wantsCheckout = null;  // signed-out visitor chose a plan: continue to checkout after sign-in
let planReady = false;     // buttons stay on "Loading..." until the plan (and payments_enabled) arrives
let confirming = false;    // back from Stripe Checkout, waiting for Stripe to confirm the payment
let busy = false;
// The server puts the configured SUPPORT_EMAIL in the page's support-email meta tag, or leaves it empty when none
// is set (a static script can't be rewritten per server, the HTML page can).
const SUPPORT_EMAIL = (document.querySelector('meta[name="support-email"]')?.content || "").trim();

const el = (attr, name) => document.querySelector(`[${attr}="${name}"]`);

// The Professional price for the chosen period: yearly falls back to monthly while it isn't offered.
function chosenPrice(name) {
  if (name === "pro") return planPrice("pro", "month");
  if (name === "pro-season") return planPrice("pro", "season");
  return planPrice(name, interval) || planPrice(name, "month");
}

function savePercent() {
  const month = planPrice("professional", "month"), year = planPrice("professional", "year");
  if (!month || !year) return 0;
  return Math.round((1 - year.amount_cents / (month.amount_cents * 12)) * 100);
}

function renderPrices() {
  const save = savePercent();
  const pill = document.getElementById("save-pill");
  pill.textContent = save > 0 ? `Save ${save}%` : "";
  pill.hidden = save <= 0;
  document.getElementById("billing-toggle").hidden = !planPrice("professional", "year");
  for (const button of document.querySelectorAll("#billing-toggle [data-interval]")) {
    button.setAttribute("aria-checked", String(button.dataset.interval === interval));
  }
  const month = planPrice("pro", "month");
  if (month) el("data-plan-amount", "pro").textContent = formatMoney(month.amount_cents, month.currency);
  const season = planPrice("pro", "season");
  const proSub = el("data-plan-sub", "pro");
  if (season) {
    proSub.textContent = `or a ${formatMoney(season.amount_cents, season.currency)} season pass: ${season.months || 12} months, one payment, no renewal`;
  } else if (planReady) {
    proSub.textContent = "Billed monthly";
  }
  const price = chosenPrice("professional");
  if (price) {
    el("data-plan-amount", "professional").textContent = formatMoney(price.amount_cents, price.currency);
    el("data-plan-per", "professional").textContent = price.interval === "year" ? "/ year" : "/ month";
    const trial = trialText();
    el("data-plan-sub", "professional").textContent = plan.payments_enabled === false
      ? (plan.source === "app_trial" ? trial : "14 days free, no card. Then billed monthly once paid plans open.")
      : price.interval === "year"
        ? `${formatMoney(Math.floor(price.amount_cents / 12), price.currency)} a month, billed yearly${trial ? ` · ${trial}` : ""}`
        : (trial ? `${trial}, then billed monthly` : "Billed monthly");
  }
  renderFounding();
}

// "Founding price for the first 50 consultants", with the exact places left only when the server knows them.
function renderFounding() {
  const note = document.getElementById("founding-note");
  if (!note || !planReady) return;
  const offer = plan.founding;
  const show = Boolean(offer) && interval === "month" && !(currentPaid() === "professional");
  note.hidden = !show;
  if (!show) return;
  const text = document.getElementById("founding-text");
  const months = offer.months ? ` for ${offer.months} months` : "";
  text.innerHTML = `<b>${formatMoney(offer.amount_cents, offer.currency)} a month</b>${months}. Founding price for the first ${offer.limit} consultants.`
    + (Number.isInteger(offer.remaining) ? ` ${offer.remaining} of ${offer.limit} places left.` : "");
}

// "14 days free" for a new account, "Your trial continues to May 3" for a running trial, "" otherwise.
function trialText() {
  if (plan.source === "app_trial" && plan.trial_end) return `Your free trial runs to ${formatPlanDay(plan.trial_end)}`;
  const trial = plan.professional_trial;
  if (!trial || !trial.days) return plan.professional_trial ? "" : "14 days free";
  if (trial.ends_at) return `Your trial continues to ${formatPlanDay(trial.ends_at)}`;
  return `${trial.days} days free`;
}

// The paid plan the account pays for (a live subscription or the season pass), not the in-app trial.
function currentPaid() {
  if (!isPro() || plan.source === "app_trial") return plan.subscription_live ? plan.subscribed_plan : null;
  return plan.plan;
}

// The in-app 14-day Professional trial (no card) can still be started: visitors, and accounts that never had one.
function inAppTrialAvailable() {
  if (!session) return true;
  return plan.workspace?.reason === "no_plan" && plan.source !== "app_trial";
}

// What a plan's button says and does: checkout, switch (portal), start the in-app trial, notify me, or nothing.
function ctaState(name) {
  const price = chosenPrice(name);
  const current = currentPaid();
  const season = plan.source === "season_pass";
  const minor = session && plan.can_purchase === false;
  if (!planReady) return { text: "Loading...", disabled: true };
  if (confirming) return { text: "Confirming your payment...", disabled: true };
  if (name === "pro-season" && season) {
    return { text: `Season pass until ${formatPlanDay(plan.current_period_end)}`, disabled: true, current: true };
  }
  if (name === "pro" && season) return { text: "Included in your season pass", disabled: true };
  if (name === "pro-season" && current) return { hidden: true };
  if (name !== "pro-season" && current === name && plan.interval !== "season"
      && (!plan.interval || !price || plan.interval === price.interval)) {
    return { text: "Your current plan", disabled: true, current: true };
  }
  if (name === "professional" && minor) return { text: "For adults (18 or older)", disabled: true, minor: true };
  if (minor) return { text: "Ask a parent or guardian", disabled: true, minor: true };
  if (plan.payments_enabled === false) {
    if (name === "pro-season") return { hidden: true };
    if (name === "professional" && inAppTrialAvailable()) return { text: "Start your 14-day free trial", action: "trial" };
    return { text: notifyLabel(), action: "notify", notified: Boolean(plan.notify) };
  }
  if (!price) return name === "pro-season" ? { hidden: true } : { text: "Not available yet", disabled: true };
  if (current && !season) {
    if (name === "pro-season") return { hidden: true };
    const text = current === name ? `Switch to ${price.interval === "year" ? "yearly" : "monthly"} billing` : `Switch to ${LABELS[name]}`;
    return { text, action: "switch" };
  }
  if (name === "professional") {
    if (plan.source === "app_trial") return { text: "Keep Professional after your trial", action: "checkout" };
    const trial = plan.professional_trial;
    if (!session || !trial || trial.days) {
      return { text: trial?.ends_at ? "Keep Professional after your trial" : `Start your ${trial?.days || 14}-day free trial`, action: "checkout" };
    }
    return { text: "Subscribe to Professional", action: "checkout" };
  }
  if (name === "pro-season") return { text: `Get the season pass · ${formatMoney(price.amount_cents, price.currency)}`, action: "checkout" };
  return { text: `Get Pro monthly · ${formatMoney(price.amount_cents, price.currency)}`, action: "checkout" };
}

function render() {
  renderPrices();
  const current = currentPaid();
  let minor = false;
  for (const name of ["pro", "pro-season", "professional"]) {
    const state = ctaState(name);
    const button = el("data-plan-cta", name);
    button.hidden = Boolean(state.hidden);
    if (state.hidden) continue;
    button.textContent = state.text;
    button.disabled = Boolean(state.disabled) || busy;
    button.dataset.action = state.action || "";
    if (state.action === "notify") button.setAttribute("aria-pressed", String(Boolean(state.notified)));
    else button.removeAttribute("aria-pressed");
    button.classList.toggle("is-current", Boolean(state.current));
    minor = minor || Boolean(state.minor);
  }
  // Payments off and the trial on offer: a second, quieter "Notify me" under the Professional trial button.
  const notify = el("data-plan-cta", "professional-notify");
  const soon = planReady && plan.payments_enabled === false;
  notify.hidden = !(soon && el("data-plan-cta", "professional").dataset.action === "trial"
    && !(session && plan.can_purchase === false));
  notify.textContent = notifyLabel();
  for (const name of ["pro", "professional"]) {
    const mine = current === name || (name === "professional" && plan.source === "app_trial");
    const status = el("data-plan-status", name);
    status.textContent = mine ? billingStatusText() : "";
    status.hidden = !status.textContent;
    status.classList.toggle("warn", mine && plan.status === "past_due");
    const links = el("data-plan-links", name);
    links.hidden = !(current === name && plan.has_billing && plan.source === "subscription");
    links.querySelector("[data-cancel]").hidden = plan.cancel_at_period_end;
    const fine = el("data-plan-fine", name);
    const action = el("data-plan-cta", name).dataset.action;
    fine.hidden = mine || action === "notify" || (soon && name === "pro");
    if (name === "professional") {
      fine.textContent = action === "trial"
        ? "The trial runs in the app with no card. For adults (18 or older) who advise students."
        : action === "checkout" && (plan.professional_trial?.days ?? 14)
          ? "Card required for the trial. Cancel before it ends and you pay nothing."
          : "Cancel anytime. Secure payment by Stripe.";
    }
    document.getElementById(name).classList.toggle("is-current", mine);
  }
  document.querySelectorAll("[data-minor-note]").forEach(note => { note.hidden = !minor; });
  if (current) {
    freeCta.textContent = "Included in your plan";
    freeCta.disabled = true;
  } else {
    freeCta.textContent = session ? (isPro() ? "Included in your trial" : "Your current plan") : "Start free";
    freeCta.disabled = Boolean(session);
  }
  // Payments off: say so plainly, with "Notify me" instead of buttons that do nothing.
  for (const id of ["pro-soon-note", "soon-faq"]) document.getElementById(id).hidden = !(soon && !current);
}

// Start the in-app 14-day Professional trial (no card), then open the workspace.
let wantsTrial = false;
async function startInAppTrial() {
  if (!session) {
    wantsTrial = true;
    openAuth("signup", "Create a free account (18 or older), then your 14-day Professional trial starts. No card needed.");
    return;
  }
  busy = true;
  render();
  try {
    await api("/me/workspace/trial", { method: "POST" });
    location.href = "/workspace";
  } catch (err) {
    busy = false;
    handleError(err);
    await loadPlan();
  }
}

async function startCheckout(choice) {
  busy = true;
  render();
  el("data-plan-cta", choice.plan).textContent = "Opening secure checkout...";
  try {
    const { url } = await api("/api/create-checkout-session", { method: "POST", body: JSON.stringify(choice) });
    location.href = url;
  } catch (err) {
    busy = false;
    handleError(err);
    render();
  }
}

async function startSwitch(choice) {
  busy = true;
  render();
  try {
    const { url } = await api("/api/billing-portal", { method: "POST", body: JSON.stringify(choice) });
    location.href = url;
  } catch (err) {
    busy = false;
    handleError(err);
    render();
  }
}

for (const name of ["pro", "pro-season", "professional"]) {
  el("data-plan-cta", name).addEventListener("click", event => {
    const action = event.currentTarget.dataset.action;
    const planName = name === "pro-season" ? "pro" : name;
    if (action === "notify") return notifyMe(planName);
    if (action === "trial") return startInAppTrial();
    const price = chosenPrice(name);
    const choice = { plan: planName, interval: name === "pro-season" ? "season" : (price?.interval || "month") };
    if (action === "switch") return startSwitch(choice);
    if (!session) {
      wantsCheckout = choice;
      openAuth("signup", "Create a free account first (adults only for paid plans), then you'll continue to secure checkout.");
      return;
    }
    startCheckout(choice);
  });
}
for (const button of document.querySelectorAll("#billing-toggle [data-interval]")) {
  button.addEventListener("click", () => {
    interval = button.dataset.interval;
    intervalPicked = true;
    history.replaceState(null, "", interval === "year" ? "/pricing?interval=year" : "/pricing");
    render();
  });
}
document.getElementById("billing-toggle").addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  interval = interval === "month" ? "year" : "month";
  render();
  document.querySelector(`#billing-toggle [data-interval="${interval}"]`).focus();
});
freeCta.addEventListener("click", () => {
  if (!session) openAuth("signup", "Create your free account.");
});
el("data-plan-cta", "professional-notify").addEventListener("click", () => notifyMe("professional"));
document.querySelectorAll("[data-manage]").forEach(b => b.addEventListener("click", openBillingPortal));
document.querySelectorAll("[data-cancel]").forEach(b => b.addEventListener("click", async () => {
  const label = LABELS[plan.plan] || "Pro";
  if (!await confirmDialog({ title: `Cancel ${label}?`, message: `You'll keep ${label} until the end of your current billing period. Nothing more is charged.`, confirmLabel: `Cancel ${label}`, cancelLabel: `Keep ${label}`, danger: true })) return;
  try {
    plan = { ...plan, ...(await api("/api/cancel-subscription", { method: "POST" })) };
    showToast("Your subscription will end at the end of this billing period.");
    updatePlanUI();
    render();
  } catch (err) { handleError(err); }
}));

// Back from Stripe Checkout. The URL alone proves nothing, so ask the server (which asks Stripe)
// until the plan is paid; the webhook may lag a few seconds.
let confirmStarted = false;
async function confirmUpgrade() {
  if (confirmStarted) return;
  confirmStarted = confirming = true;
  const banner = document.getElementById("success-banner");
  banner.className = "callout info";
  banner.hidden = false;
  banner.textContent = "Confirming your payment with Stripe...";
  render();
  for (let attempt = 0; attempt < 10 && session; attempt++) {
    try {
      const res = await fetch("/api/subscription?sync=true", { headers: { Authorization: `Bearer ${session.access_token}` } });
      if (res.ok) plan = await res.json();
    } catch { /* try again */ }
    if (isPro() && plan.source !== "app_trial") break;
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  confirming = false;
  planReady = true;
  updatePlanUI();
  if (isPro() && plan.source !== "app_trial") {
    const label = LABELS[plan.plan] || "Pro";
    banner.className = "callout success";
    banner.textContent = plan.source === "season_pass"
      ? `Payment confirmed. Your season pass gives you Pro until ${formatPlanDay(plan.current_period_end)}. It never renews. Stripe has emailed your receipt.`
      : plan.status === "trialing"
      ? `Your free trial has started. Welcome to ${label}: everything is unlocked${plan.trial_end ? ` until ${formatPlanDay(plan.trial_end)}, and nothing is charged before then` : ""}.`
      : `Payment confirmed. Welcome to ${label}: more questions and every ${label} tool are now unlocked. Stripe has emailed your receipt.`;
  } else {
    const link = document.createElement("a");
    link.href = `mailto:${SUPPORT_EMAIL}`;
    link.textContent = SUPPORT_EMAIL;
    banner.className = "callout info";
    const waiting = "We haven't confirmed your payment yet. You won't be charged twice. Check your email for a receipt " +
      "from Stripe, and refresh this page in a minute.";
    if (SUPPORT_EMAIL) banner.replaceChildren(waiting + " Still not upgraded? Write to ", link, ".");
    else banner.textContent = waiting;
  }
  history.replaceState(null, "", "/pricing");
  render();
}

let intervalPicked = params.has("interval");
window.onPlanChanged = () => {
  planReady = true;
  // Subscribers see their own billing period first.
  if (!intervalPicked && currentPaid() === "professional" && plan.interval === "year") { interval = "year"; intervalPicked = true; }
  document.body.classList.add("plan-ready");
  render();
};
window.onAuthChanged = () => {
  render();
  if (session && params.get("success") === "true") confirmUpgrade();
  if (session && wantsTrial) {
    wantsTrial = false;
    loadPlan().then(() => { if (inAppTrialAvailable() && plan.can_purchase !== false) startInAppTrial(); else render(); });
  }
  if (session && wantsCheckout && !currentPaid()) {
    const choice = wantsCheckout;
    wantsCheckout = null;
    startCheckout(choice);
  }
};
if (params.get("cancelled") === "true") {
  document.getElementById("cancel-banner").hidden = false;
  history.replaceState(null, "", "/pricing");
}
if (params.get("switched") === "true") {
  document.getElementById("switch-banner").hidden = false;
  history.replaceState(null, "", "/pricing");
}
initAuth().then(render);
