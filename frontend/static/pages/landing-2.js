// landing.html and for-families.html: page script (kept out of the HTML so the CSP needs no 'unsafe-inline').
// Sign-up buttons open the sign-up form; without sign-in configured, go straight to the chat.
const authLoaded = initAuth();
document.querySelectorAll("[data-signup]").forEach(button => button.addEventListener("click", async () => {
  await authLoaded;
  if (authReady) openAuth("signup", "Create a free account to save schools, keep notes and build school lists.");
  else location.href = "/chat";
}));

// An empty question box opens the chat instead of sending nothing.
const askForm = document.querySelector(".hero-ask");
if (askForm) askForm.addEventListener("submit", event => {
  const box = askForm.querySelector("input[name=q]");
  if (!box.value.trim()) { event.preventDefault(); location.href = "/chat"; }
});

// Payments turned off: the Pro card offers "Notify me when paid plans open" instead of linking to checkout.
window.onPlanChanged = () => {
  const fine = document.getElementById("pro-fine");
  if (fine) fine.textContent = proComingSoon()
    ? "Paid plans open soon. Everything on Free works today."
    : "Monthly: cancel anytime. Season pass: one payment. Secure payment by Stripe.";
};

// Anyone who signs in on the home page continues to the chat.
if (location.pathname === "/") window.onAuthChanged = () => { if (session) location.replace("/chat"); };

// Live counts from the database (the page ships with the latest known values).
if (document.querySelector("[data-stat], #stat-deadlines")) {
  fetch("/api/stats").then(r => (r.ok ? r.json() : null)).then(stats => {
    if (!stats) return;
    const set = (el, value) => { if (el && value) el.textContent = Number(value).toLocaleString("en-US"); };
    document.querySelectorAll("[data-stat]").forEach(el => set(el, stats[el.dataset.stat]));
    set(document.getElementById("stat-deadlines"), stats.deadlines);
  }).catch(() => {});
}

// Sections ease in once as they scroll into view (skipped when the visitor prefers less motion).
const revealing = document.querySelectorAll(".reveal");
if (revealing.length && "IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  document.documentElement.classList.add("reveal-on");
  const seen = new IntersectionObserver(entries => entries.forEach(entry => {
    if (entry.isIntersecting) { entry.target.classList.add("is-in"); seen.unobserve(entry.target); }
  }), { rootMargin: "0px 0px -8% 0px" });
  revealing.forEach(el => seen.observe(el));
} else {
  revealing.forEach(el => el.classList.add("is-in"));
}
