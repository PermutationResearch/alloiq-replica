(function () {
  const sessionKey = "thelma.demo.pro.session";
  const demoEmail = "demo@thelmafinance.com";
  const demoPasswordHash = "a109e36947ad56de1dca1cc49f0ef8ac9ad9a7b1aa0df41fb3c4cb73c1ff01ea";

  function readSession() {
    try {
      return JSON.parse(window.localStorage.getItem(sessionKey) || "null");
    } catch {
      return null;
    }
  }

  function hasPremiumAccess() {
    const session = readSession();
    return Boolean(session?.email === demoEmail && session?.tier === "pro");
  }

  function dispatchAccessChange() {
    window.dispatchEvent(new CustomEvent("thelma:pro-access-change", {
      detail: { tier: hasPremiumAccess() ? "pro" : "free" },
    }));
  }

  function setSession(email) {
    window.localStorage.setItem(
      sessionKey,
      JSON.stringify({
        email,
        tier: "pro",
        createdAt: new Date().toISOString(),
      }),
    );
    dispatchAccessChange();
  }

  function logout() {
    window.localStorage.removeItem(sessionKey);
    dispatchAccessChange();
    window.location.reload();
  }

  async function sha256Hex(value) {
    const bytes = new TextEncoder().encode(value);
    const digest = await window.crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
  }

  async function passwordMatches(value) {
    if (!window.crypto?.subtle) return false;
    return (await sha256Hex(value)) === demoPasswordHash;
  }

  function closeProAccessModal() {
    const modal = document.querySelector("[data-pro-access-modal]");
    if (modal) modal.hidden = true;
    document.body.classList.remove("pro-access-open");
  }

  function closeLogin() {
    const dialog = document.getElementById("demoAccessDialog");
    if (dialog) dialog.hidden = true;
    document.body.classList.remove("demo-access-open");
  }

  function ensureLoginDialog() {
    let dialog = document.getElementById("demoAccessDialog");
    if (dialog) return dialog;
    document.body.insertAdjacentHTML("beforeend", `
      <div id="demoAccessDialog" class="demo-access-dialog" hidden>
        <section class="demo-access-card" role="dialog" aria-modal="true" aria-labelledby="demoAccessTitle">
          <button class="demo-access-close" type="button" aria-label="Close login">&times;</button>
          <span class="demo-access-kicker">THELMA PRO</span>
          <h2 id="demoAccessTitle">Log in to Pro</h2>
          <p>Use your Pro account email and password to unlock the live premium workspaces.</p>
          <form class="demo-access-form">
            <label>
              Email
              <input name="email" type="email" autocomplete="email" required>
            </label>
            <label>
              Password
              <input name="password" type="password" autocomplete="current-password" required>
            </label>
            <button class="demo-access-submit" type="submit">Log in</button>
            <span class="demo-access-status" role="status" aria-live="polite"></span>
          </form>
          <div class="demo-access-benefits" aria-label="Included Pro workspaces">
            <span>Flow Intelligence</span>
            <span>Flow Portfolio</span>
            <span>Managers</span>
            <span>Quant</span>
          </div>
        </section>
      </div>
    `);
    dialog = document.getElementById("demoAccessDialog");
    dialog.querySelector(".demo-access-close")?.addEventListener("click", closeLogin);
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeLogin();
    });
    dialog.querySelector("form")?.addEventListener("submit", submitLogin);
    return dialog;
  }

  async function submitLogin(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const status = form.querySelector(".demo-access-status");
    const email = String(new FormData(form).get("email") || "").trim().toLowerCase();
    const password = String(new FormData(form).get("password") || "");
    status.textContent = "Checking access...";
    const ok = email === demoEmail && await passwordMatches(password);
    if (!ok) {
      status.textContent = "Email or password did not match a Pro account.";
      return;
    }
    setSession(email);
    status.textContent = "Pro access unlocked. Loading data...";
    closeLogin();
    closeProAccessModal();
    decorate();
  }

  function openLogin() {
    const dialog = ensureLoginDialog();
    closeProAccessModal();
    dialog.hidden = false;
    document.body.classList.add("demo-access-open");
    dialog.querySelector("input[name='email']")?.focus();
  }

  function decorate() {
    document.querySelectorAll(".premium-lock-modal, .premium-offer-card").forEach((container) => {
      if (container.querySelector("[data-demo-login]")) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "demo-login-button";
      button.dataset.demoLogin = "true";
      button.textContent = "I already have Pro access";
      container.appendChild(button);
    });

    document.body.classList.toggle("demo-pro-active", hasPremiumAccess());
    if (!hasPremiumAccess()) return;
    document.querySelectorAll(".topbar-meta").forEach((container) => {
      if (container.querySelector("[data-demo-logout]")) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "topbar-link demo-logout-button";
      button.dataset.demoLogout = "true";
      button.textContent = "Pro active";
      button.title = "Click to log out of demo Pro access";
      const isHome = document.body.classList.contains("home-frontpage");
      if (isHome) {
        button.style.cssText = "border:1px solid rgba(255,253,246,0.28);background:rgba(255,255,255,0.08);color:#fff;border-radius:7px;padding:0 12px;min-height:26px;font-size:0.74rem;line-height:1;";
      } else {
        button.style.cssText = "border:1px solid rgba(0,0,0,0.12);background:#fff;color:#0f172a;border-radius:8px;padding:0 14px;min-height:34px;font-size:0.82rem;font-weight:560;";
      }
      container.prepend(button);
    });
  }

  document.addEventListener("click", (event) => {
    const loginTrigger = event.target.closest("[data-demo-login]");
    if (loginTrigger) {
      event.preventDefault();
      openLogin();
      return;
    }

    const logoutTrigger = event.target.closest("[data-demo-logout]");
    if (logoutTrigger) {
      event.preventDefault();
      logout();
    }
  });

  window.addEventListener("DOMContentLoaded", decorate);
  window.ThelmaAuth = {
    hasPremiumAccess,
    openLogin,
    logout,
    decorate,
  };
})();
