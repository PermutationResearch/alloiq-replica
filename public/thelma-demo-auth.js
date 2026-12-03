(function () {
  const sessionKey = "thelma.demo.pro.session";
  const loginRefreshKey = "thelma.demo.pro.login-refresh";

  function readSession() {
    try {
      return JSON.parse(window.localStorage.getItem(sessionKey) || "null");
    } catch {
      return null;
    }
  }

  function sessionIsFresh(session) {
    if (!session?.token || session?.tier !== "pro") return false;
    if (!session.expiresAt) return true;
    return Date.parse(session.expiresAt) > Date.now();
  }

  function hasPremiumAccess() {
    return sessionIsFresh(readSession());
  }

  function authHeaders() {
    const session = readSession();
    return sessionIsFresh(session) ? { Authorization: `Bearer ${session.token}` } : {};
  }

  function dispatchAccessChange() {
    window.dispatchEvent(new CustomEvent("thelma:pro-access-change", {
      detail: { tier: hasPremiumAccess() ? "pro" : "free" },
    }));
  }

  function lockedPremiumViewVisible() {
    return Boolean(document.querySelector(".view.active .premium-lock-shell, .premium-lock-shell"));
  }

  function ensureUnlockedAfterLogin() {
    window.setTimeout(() => {
      window.dispatchEvent(new CustomEvent("thelma:pro-access-ready", {
        detail: { tier: "pro" },
      }));
    }, 0);
    window.setTimeout(() => {
      if (!hasPremiumAccess() || !lockedPremiumViewVisible()) return;
      if (window.sessionStorage.getItem(loginRefreshKey) === "1") return;
      window.sessionStorage.setItem(loginRefreshKey, "1");
      window.location.reload();
    }, 900);
  }

  function tokenExpiry(token) {
    try {
      const bodyPart = String(token).split(".")[0].replace(/-/g, "+").replace(/_/g, "/");
      const padded = bodyPart.padEnd(bodyPart.length + ((4 - (bodyPart.length % 4)) % 4), "=");
      const body = JSON.parse(atob(padded));
      return body.exp ? new Date(Number(body.exp) * 1000).toISOString() : null;
    } catch {
      return null;
    }
  }

  function setSession({ email, token }) {
    window.localStorage.setItem(
      sessionKey,
      JSON.stringify({
        email,
        token,
        tier: "pro",
        createdAt: new Date().toISOString(),
        expiresAt: tokenExpiry(token),
      }),
    );
    dispatchAccessChange();
  }

  function logout() {
    window.localStorage.removeItem(sessionKey);
    dispatchAccessChange();
    window.location.reload();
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
    const button = form.querySelector(".demo-access-submit");
    const email = String(new FormData(form).get("email") || "").trim().toLowerCase();
    const password = String(new FormData(form).get("password") || "");
    status.textContent = "Checking access...";
    button.disabled = true;
    try {
      const response = await fetch("/api/demo-pro-login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload.token) {
        // Only a genuine 401 means the credentials were wrong. Any other status
        // (404 when the API isn't deployed, 5xx, a non-JSON body) is a service
        // problem, and blaming the password would send the user chasing the
        // wrong thing.
        const message = response.status === 401
          ? (payload.error || "Email or password did not match a Pro account.")
          : `Pro login service is unavailable (HTTP ${response.status}). Please try again shortly.`;
        throw new Error(message);
      }
      setSession({ email: payload.email || email, token: payload.token });
      status.textContent = "Pro access unlocked. Loading data...";
      closeLogin();
      closeProAccessModal();
      decorate();
      ensureUnlockedAfterLogin();
    } catch (error) {
      status.textContent = error.message || "Pro login failed.";
    } finally {
      button.disabled = false;
    }
  }

  function openLogin() {
    const dialog = ensureLoginDialog();
    closeProAccessModal();
    dialog.hidden = false;
    document.body.classList.add("demo-access-open");
    dialog.querySelector("input[name='email']")?.focus();
  }

  function decorate() {
    if (!lockedPremiumViewVisible()) {
      window.sessionStorage.removeItem(loginRefreshKey);
    }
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
    authHeaders,
    hasPremiumAccess,
    openLogin,
    logout,
    decorate,
  };
})();
