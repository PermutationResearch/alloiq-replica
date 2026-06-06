/** Keep header/footer branding on Thelma even if an old HTML shell is cached. */
(function applyThelmaBranding() {
  const TAGLINE = "Finance · AI markets intelligence";
  const BRAND = "Thelma";

  function patch() {
    document.querySelectorAll(".brand-mark span").forEach((el, index) => {
      el.textContent = index === 0 ? "T" : "M";
    });
    document.querySelectorAll(".brand-wordmark").forEach((el) => {
      el.textContent = BRAND;
    });
    document.querySelectorAll(".brand-system").forEach((el) => {
      el.textContent = TAGLINE;
    });
    document.querySelectorAll(".brand").forEach((el) => {
      el.setAttribute("aria-label", `${BRAND} home`);
    });
    document.querySelectorAll(".eyebrow").forEach((el) => {
      const text = el.textContent || "";
      if (/alloiq/i.test(text)) {
        el.textContent = text
          .replace(/alloiq\.com/gi, BRAND)
          .replace(/alloiq/gi, BRAND);
      }
    });
    document.querySelectorAll('a[href*="alloiq.com"]').forEach((el) => {
      if (/alloiq\.com/i.test(el.textContent || "")) {
        el.textContent = BRAND;
        el.setAttribute("href", "/");
      }
    });
    document.querySelectorAll(".topbar-brand").forEach((el) => el.remove());
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", patch);
  } else {
    patch();
  }
})();
