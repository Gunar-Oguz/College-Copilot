// Bot check for signed-out questions and (when the owner turns it on in Supabase) sign-up, using Cloudflare
// Turnstile. Off unless the server has TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY (see backend/bot_check.py):
// then getPass() resolves null and nothing is loaded. The check runs at most once per HUMAN_PASS_HOURS per tab.
(function () {
  const PASS_KEY = "cc-human-pass";
  const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
  let configPromise = null;
  let scriptPromise = null;

  function getConfig() {
    if (!configPromise) {
      configPromise = fetch("/config").then(r => r.json()).then(c => c.turnstile || { enabled: false })
        .catch(() => ({ enabled: false }));
    }
    return configPromise;
  }

  function loadScript() {
    if (window.turnstile) return Promise.resolve();
    if (!scriptPromise) {
      scriptPromise = new Promise((resolve, reject) => {
        const s = document.createElement("script");
        s.src = SCRIPT;
        s.async = true;
        s.onload = resolve;
        s.onerror = () => { scriptPromise = null; reject(new Error("The check couldn't load.")); };
        document.head.appendChild(s);
      });
    }
    return scriptPromise;
  }

  // Shows the check in a small dialog; resolves with a one-time token, or null when checks are off.
  async function getToken(reason) {
    const config = await getConfig();
    if (!config.enabled) return null;
    await loadScript();
    return new Promise((resolve, reject) => {
      const dialog = document.createElement("dialog");
      dialog.className = "auth human-check";
      dialog.setAttribute("aria-labelledby", "human-check-title");
      dialog.innerHTML = `<form class="auth-body" method="dialog">
          <div class="auth-head"><h2 id="human-check-title">Quick check</h2></div>
          <p class="auth-reason"></p>
          <div class="human-check-widget"></div>
          <div class="auth-actions"><button type="submit" class="btn btn-secondary btn-block" value="cancel">Cancel</button></div>
        </form>`;
      dialog.querySelector(".auth-reason").textContent = reason;
      document.body.appendChild(dialog);
      let done = false;
      const finish = (fn, value) => {
        if (done) return;
        done = true;
        if (dialog.open) dialog.close();
        dialog.remove();
        fn(value);
      };
      dialog.addEventListener("close", () => finish(reject, new Error("cancelled")));
      dialog.showModal();
      window.turnstile.render(dialog.querySelector(".human-check-widget"), {
        sitekey: config.site_key,
        callback: token => finish(resolve, token),
        "error-callback": () => finish(reject, new Error("The check didn't work. Please try again.")),
      });
    });
  }

  function storedPass() {
    const value = sessionStorage.getItem(PASS_KEY) || "";
    const expires = Number(value.split(".")[0]) * 1000;
    return expires > Date.now() + 60000 ? value : null;
  }

  // A server-signed pass for signed-out questions (sent as the X-Human-Pass header).
  async function getPass() {
    const saved = storedPass();
    if (saved) return saved;
    const token = await getToken("Before your first question, please confirm you're a person. It keeps free " +
      "questions available for everyone. Signed-in members skip this.");
    if (!token) return null;
    const res = await fetch("/api/verify-human", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.pass) throw new Error(data.detail || "We couldn't confirm the check. Please try again.");
    sessionStorage.setItem(PASS_KEY, data.pass);
    return data.pass;
  }

  window.humanCheck = {
    getConfig, getToken, getPass, storedPass,
    clear: () => sessionStorage.removeItem(PASS_KEY),
  };
})();
