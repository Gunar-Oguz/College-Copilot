// landing.html: page script (moved out of the HTML so the CSP needs no 'unsafe-inline').
// Sign-up buttons open the sign-up form; without sign-in configured, go straight to the chat.
const authLoaded = initAuth();
document.querySelectorAll("[data-signup]").forEach(button => button.addEventListener("click", async () => {
  await authLoaded;
  if (authReady) openAuth("signup", "Create a free account to save schools, keep notes and build school lists.");
  else location.href = "/chat";
}));

// An empty question box opens the chat instead of sending nothing.
document.querySelector(".hero-ask").addEventListener("submit", event => {
  const box = document.getElementById("hero-q");
  if (!box.value.trim()) { event.preventDefault(); location.href = "/chat"; }
});

// Payments turned off: the Pro card offers "Notify me when paid plans open" instead of linking to checkout.
window.onPlanChanged = () => {
  setUpgradeCta(document.getElementById("pro-cta"), proPriceText() ? `Upgrade to Pro - ${proPriceText()}` : "Upgrade to Pro");
  document.getElementById("pro-fine").textContent = proComingSoon()
    ? "Paid plans open soon. Everything on Free works today."
    : "Monthly: cancel anytime. Season pass: one payment. Secure payment by Stripe.";
};

// Anyone who signs in here continues to the chat.
window.onAuthChanged = () => { if (session) location.replace("/chat"); };

// Live counts from the database (the page ships with the latest known values).
fetch("/api/stats").then(r => (r.ok ? r.json() : null)).then(stats => {
  if (!stats) return;
  const set = (el, value) => { if (value) el.textContent = Number(value).toLocaleString("en-US"); };
  document.querySelectorAll("[data-stat]").forEach(el => set(el, stats[el.dataset.stat]));
  set(document.getElementById("stat-ranked"), stats.ranked);
  set(document.getElementById("stat-deadlines"), stats.deadlines);
}).catch(() => {});
