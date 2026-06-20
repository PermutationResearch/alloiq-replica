(function () {
  const sessionKey = "thelma.demo.pro.session";
  const demoEmail = "demo@thelmafinance.com";
  const demoPassword = "Password123!";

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

  function setSession(email) {
    window.localStorage.setItem(
      sessionKey,
      JSON.stringify({
        email,
        tier: "pro",
        createdAt: new Date().toISOString(),
      }),
    );
  }

  function logout() {
    window.localStorage.removeItem(sessionKey);
    window.location.reload();
  }

  function closeProAccessModal() {
    const modal = document.querySelector("[data-pro-access-modal]");
    if (modal) modal.hidden = true;
    document.body.classList.remove("pro-access-open");
  }

  function ensureLoginDialog() {
    let dialog = document.getElementById("demoAccessDialog");
    if (dialog) return dialog;
    document.body.insertAdjacentHTML("beforeend", `
      <div id="demoAccessDialog" class="demo-access-dialog" hidden>
        <div class="demo-access-card" role="dialog" aria-modal="true" aria-labelledby="demoAccessTitle">
          <button class="demo-access-close" type="button" aria-label="Close">&times;</button>
          <span class="demo-access-kicker">THELMA PRO</span>
          <h2 id="demoAccessTitle">Unlock Pro Access</h2>
          <div class="demo-access-price-row">
            <strong>$149</strong>
            <span>/mo</span>
          </div>
          <span class="demo-access-price-note">Early access pricing. Cancel anytime.</span>
          <form class="demo-access-form">
            <label>
              Email
              <input name="email" type="email" autocomplete="email" value="${demoEmail}" required>
            </label>
            <label>
              Password
              <input name="password" type="password" autocomplete="current-password" required>
            </label>
            <button class="demo-access-submit" type="submit">Unlock Pro Access <span aria-hidden="true">-&gt;</span></button>
            <span class="demo-access-status" role="status"></span>
          </form>
          <div class="demo-access-benefits">
            <span>Live Flow Intelligence</span>
            <span>Flow Portfolio comparison</span>
            <span>13F manager filings</span>
            <span>Earnings intelligence</span>
            <span>Quant Analysis</span>
            <span>Commodity Cycle</span>
          </div>
        </div>
      </div>
    `);
    dialog = document.getElementById("demoAccessDialog");
    dialog.querySelector(".demo-access-close")?.addEventListener("click", closeLogin);
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) closeLogin();
    });
    const submitLogin = (event) => {
      event.preventDefault();
      const form = dialog.querySelector("form");
      const email = String(new FormData(form).get("email") || "").trim().toLowerCase();
      const password = String(new FormData(form).get("password") || "");
      const status = form.querySelector(".demo-access-status");
      if (email !== demoEmail || password !== demoPassword) {
        status.textContent = "Email or password is incorrect.";
        return;
      }
      setSession(email);
      status.textContent = "Pro access unlocked. Reloading...";
      window.setTimeout(() => window.location.reload(), 300);
    };
    dialog.querySelector("form")?.addEventListener("submit", submitLogin);
    return dialog;
  }

  function openLogin() {
    const dialog = ensureLoginDialog();
    closeProAccessModal();
    dialog.hidden = false;
    document.body.classList.add("demo-access-open");
    dialog.querySelector("input[name='password']")?.focus();
  }

  function closeLogin() {
    const dialog = document.getElementById("demoAccessDialog");
    if (dialog) dialog.hidden = true;
    document.body.classList.remove("demo-access-open");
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

    if (hasPremiumAccess()) {
      document.body.classList.add("demo-pro-active");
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
