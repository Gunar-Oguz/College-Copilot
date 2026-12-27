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

// The price a card shows for the chosen period: yearly Professional falls back to monthly while it isn't offered.
function chosenPrice(name) {
  return planPrice(name, interval) || planPrice(name, "month");
}

function savePercent() {
  const month = planPrice("pro", "month"), year = planPrice("pro", "year");
  if (!month || !year) return 0;
  return Math.round((1 - year.amount_cents / (month.amount_cents * 12)) * 100);
}

function renderPrices() {
  const save = savePercent();
  const pill = document.getElementById("save-pill");
  pill.textContent = save > 0 ? `Save ${save}%` : "";
  pill.hidden = save <= 0;
  document.getElementById("billing-toggle").hidden = !planPrice("pro", "year");
  for (const button of document.querySelectorAll("#billing-toggle [data-interval]")) {
    button.setAttribute("aria-checked", String(button.dataset.interval === interval));
  }
  for (const name of ["pro", "professional"]) {
    const price = chosenPrice(name);
    if (!price) continue;
    el("data-plan-amount", name).textContent = formatMoney(price.amount_cents, price.currency);
    el("data-plan-per", name).textContent = price.interval === "year" ? "/ year" : "/ month";
    const sub = el("data-plan-sub", name);
    const trial = name === "professional" ? trialText() : "";
    if (price.interval === "year") {
      sub.textContent = `${formatMoney(Math.floor(price.amount_cents / 12), price.currency)} a month, billed yearly` +
        (trial ? ` · ${trial}` : "");
    } else if (name === "pro" && planPrice("pro", "year")) {
      const year = planPrice("pro", "year");
      sub.textContent = `or ${formatMoney(year.amount_cents, year.currency)} a year` + (save > 0 ? ` (save ${save}%)` : "");
    } else if (name === "professional") {
      sub.textContent = (trial ? `${trial}, then billed monthly` : "Billed monthly") +
        (interval === "year" ? ". Yearly billing is coming soon." : "");
    } else {
      sub.textContent = "Billed monthly";
    }
  }
}

// "14 days free" for a new account, "Your trial continues to May 3" for a running workspace trial, "" otherwise.
function trialText() {
  const trial = plan.professional_trial;
  if (!trial || !trial.days) return plan.professional_trial ? "" : "14 days free";
  if (trial.ends_at) return `Your trial continues to ${formatPlanDay(trial.ends_at)}`;
  return `${trial.days} days free`;
}

function currentPaid() {
  return isPro() ? plan.plan : null;
}

// What a plan's button says and does: checkout, switch (portal), or nothing.
function ctaState(name) {
  const price = chosenPrice(name);
  const current = currentPaid();
  if (!planReady) return { text: "Loading...", disabled: true };
  if (confirming) return { text: "Confirming your payment...", disabled: true };
  if (current === name && (!plan.interval || !price || plan.interval === price.interval)) {
    return { text: "Your current plan", disabled: true, current: true };
  }
  if (plan.payments_enabled === false) return { text: "Payments coming soon", disabled: true, soon: true };
  if (!price) return { text: "Not available yet", disabled: true };
  if (current) {
    const text = current === name ? `Switch to ${price.interval === "year" ? "yearly" : "monthly"} billing` : `Switch to ${LABELS[name]}`;
    return { text, action: "switch" };
  }
  if (session && plan.can_purchase === false) return { text: "Ask a parent or guardian", disabled: true, minor: true };
  if (name === "professional") {
    const trial = plan.professional_trial;
    if (!session || !trial || trial.days) {
      return { text: trial?.ends_at ? "Keep Professional after your trial" : `Start your ${trial?.days || 14}-day free trial`, action: "checkout" };
    }
    return { text: "Subscribe to Professional", action: "checkout" };
  }
  return { text: price.interval === "year" ? "Get Pro yearly" : "Upgrade to Pro", action: "checkout" };
}

function render() {
  renderPrices();
  const current = currentPaid();
  let minor = false;
  for (const name of ["pro", "professional"]) {
    const state = ctaState(name);
    const button = el("data-plan-cta", name);
    button.textContent = state.text;
    button.disabled = Boolean(state.disabled) || busy;
    button.dataset.action = state.action || "";
    button.classList.toggle("coming-soon", Boolean(state.soon));
    button.classList.toggle("is-current", Boolean(state.current));
    minor = minor || Boolean(state.minor);
    const mine = current === name;
    const status = el("data-plan-status", name);
    status.textContent = mine ? billingStatusText() : "";
    status.hidden = !status.textContent;
    status.classList.toggle("warn", mine && plan.status === "past_due");
    const links = el("data-plan-links", name);
    links.hidden = !mine;
    links.querySelector("[data-cancel]").hidden = plan.cancel_at_period_end;
    el("data-plan-fine", name).hidden = Boolean(state.soon) || mine;
    el("data-plan-fine", name).textContent = name === "professional"
      ? (button.dataset.action === "checkout" && (plan.professional_trial?.days ?? 14)
        ? "Card required for the trial. Cancel before it ends and you pay nothing."
        : "Cancel anytime. Secure payment by Stripe.")
      : "Cancel anytime. Secure payment by Stripe.";
    document.getElementById(name).classList.toggle("is-current", mine);
  }
  document.querySelectorAll("[data-minor-note]").forEach(note => { note.hidden = !minor; });
  if (current) {
    freeCta.textContent = "Included in your plan";
    freeCta.disabled = true;
  } else {
    freeCta.textContent = session ? "Your current plan" : "Start free";
    freeCta.disabled = Boolean(session);
  }
  // Payments off: say so plainly instead of showing buttons that do nothing.
  const soon = planReady && !current && plan.payments_enabled === false;
  for (const id of ["pro-soon-note", "soon-faq"]) document.getElementById(id).hidden = !soon;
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

for (const name of ["pro", "professional"]) {
  el("data-plan-cta", name).addEventListener("click", event => {
    const price = chosenPrice(name);
    const choice = { plan: name, interval: price?.interval || "month" };
    if (event.currentTarget.dataset.action === "switch") return startSwitch(choice);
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
    if (isPro()) break;
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  confirming = false;
  planReady = true;
  updatePlanUI();
  if (isPro()) {
    const label = LABELS[plan.plan] || "Pro";
    banner.className = "callout success";
    banner.textContent = plan.status === "trialing"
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
  if (!intervalPicked && isPro() && plan.interval) { interval = plan.interval; intervalPicked = true; }
  document.body.classList.add("plan-ready");
  render();
};
window.onAuthChanged = () => {
  render();
  if (session && params.get("success") === "true") confirmUpgrade();
  if (session && wantsCheckout && !isPro()) {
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
