(function () {
  const endpoint = "/api/pro-access";
  const fallbackEmail = "info@gestionvelora.com";
  const subject = "THELMA Pro access";
  const storageKey = "thelma-pro-access-lead";

  let modal = null;
  let lastTrigger = null;

  function shouldHandle(trigger) {
    if (!trigger) return false;
    if (trigger.closest("[data-demo-login]")) return false;
    if (trigger.closest("#demoAccessDialog")) return false;
    const href = trigger.getAttribute("href") || "";
    const text = (trigger.textContent || "").trim();
    return (
      trigger.hasAttribute("data-pro-access") ||
      trigger.closest(".premium-lock-shell") ||
      /pro access|unlock pro|request pro/i.test(text) ||
      (href.startsWith(`mailto:${fallbackEmail}`) && /pro/i.test(href))
    );
  }

  function getFeature(trigger) {
    const explicit = trigger?.getAttribute("data-pro-feature");
    if (explicit) return explicit;
    const shell = trigger?.closest(".premium-lock-shell");
    const title = shell?.querySelector("h2")?.textContent;
    if (title) return title.replace(/\s+is behind.*$/i, "").trim();
    const pageTitle = document.querySelector("h1")?.textContent;
    return pageTitle || "THELMA Pro";
  }

  function ensureModal() {
    if (modal) return modal;
    document.body.insertAdjacentHTML(
      "beforeend",
      `
        <div class="pro-access-overlay" data-pro-access-modal hidden>
          <section class="pro-access-dialog" role="dialog" aria-modal="true" aria-labelledby="proAccessTitle">
            <button class="pro-access-close" type="button" aria-label="Close Pro access request">×</button>
            <div class="pro-access-copy">
              <span class="pro-access-kicker">THELMA PRO</span>
              <h2 id="proAccessTitle">Request Pro access</h2>
              <p>Tell us where to send access details. We will review the request and follow up with pricing, onboarding, and data coverage.</p>
            </div>
            <form class="pro-access-form">
              <input type="hidden" name="feature" value="THELMA Pro">
              <label>
                Work email
                <input name="email" type="email" autocomplete="email" placeholder="you@company.com" required>
              </label>
              <label>
                Name
                <input name="name" type="text" autocomplete="name" placeholder="Your name">
              </label>
              <label>
                What do you want access to?
                <textarea name="useCase" rows="3" placeholder="Flow, managers, earnings, quant, commodity cycle..."></textarea>
              </label>
              <button class="pro-access-submit" type="submit">Send request</button>
              <p class="pro-access-status" role="status"></p>
              <div class="pro-access-member-login">
                <span>Already a Pro member?</span>
                <button class="pro-access-login-btn" type="button" data-demo-login="true">Log in with email and password</button>
                <small>Use the email and password from your Pro access invite.</small>
              </div>
              <a class="pro-access-email" href="mailto:${fallbackEmail}?subject=${encodeURIComponent(subject)}">Open email instead</a>
            </form>
          </section>
        </div>
      `,
    );
    modal = document.querySelector("[data-pro-access-modal]");
    modal.addEventListener("click", (event) => {
      if (event.target === modal || event.target.closest(".pro-access-close")) closeModal();
    });
    modal.querySelector("form").addEventListener("submit", submitRequest);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !modal.hidden) closeModal();
    });
    return modal;
  }

  function openModal(trigger) {
    const dialog = ensureModal();
    const feature = getFeature(trigger);
    lastTrigger = trigger;
    dialog.querySelector("[name='feature']").value = feature;
    dialog.querySelector("#proAccessTitle").textContent = `Request Pro access`;
    dialog.querySelector(".pro-access-status").textContent = "";
    dialog.hidden = false;
    document.body.classList.add("pro-access-open");
    window.setTimeout(() => dialog.querySelector("[name='email']")?.focus(), 0);
  }

  function closeModal() {
    if (!modal) return;
    modal.hidden = true;
    document.body.classList.remove("pro-access-open");
    lastTrigger?.focus?.();
  }

  async function submitRequest(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const status = form.querySelector(".pro-access-status");
    const button = form.querySelector(".pro-access-submit");
    const data = Object.fromEntries(new FormData(form).entries());
    data.path = window.location.pathname + window.location.hash;
    data.source = "public-paywall";
    data.to = fallbackEmail;
    status.textContent = "Sending request...";
    button.disabled = true;
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      window.localStorage.setItem(storageKey, JSON.stringify({ email: data.email, createdAt: new Date().toISOString() }));
      status.textContent = `Request sent to ${fallbackEmail}. We will follow up with access details.`;
      form.reset();
    } catch (error) {
      const emailHref = `mailto:${fallbackEmail}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(
        `Email: ${data.email || ""}\nName: ${data.name || ""}\nFeature: ${data.feature || ""}\nUse case: ${data.useCase || ""}\nPage: ${data.path || ""}`,
      )}`;
      const emailLink = form.querySelector(".pro-access-email");
      emailLink.href = emailHref;
      emailLink.textContent = `Open email to ${fallbackEmail}`;
      status.textContent = `Opening an email draft to ${fallbackEmail}. Send it from your email app to finish the request.`;
      window.location.href = emailHref;
    } finally {
      button.disabled = false;
    }
  }

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("a, button");
    if (!shouldHandle(trigger)) return;
    event.preventDefault();
    openModal(trigger);
  });

  window.ThelmaProAccess = { open: openModal };
})();
