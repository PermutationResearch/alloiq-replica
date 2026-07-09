import {
  bucketDisplayColor,
  bucketDisplayLabel,
  normalizeBucketId,
  THESIS_BUCKET_COLORS,
} from "./thesis-buckets.js?v=thelma-20260611-extend-ui-pass";

const state = {
  payload: null,
  brief: null,
  manifest: null,
  flowPayload: null,
  flowLoadPromise: null,
  latestLoadPromise: null,
  demoProPayloads: {},
  demoProLoadPromises: {},
  premiumViewTemplates: {},
  manifestLoadPromise: null,
  viewLoadPromises: {},
  loadedViewPayloads: new Set(),
  fullPayloadLoaded: false,
  query: "",
  signalPoints: [],
  signalHoverSymbol: "",
  signalSelectedSymbol: "",
  loadedAt: null,
  refreshError: "",
  hidePennyStocksFlow: true,
  flowSignalMode: "squeeze_metrics",
  flowDecisionSort: "all",
  researchAlphaSymbol: "",
  riskModelSymbol: "",
  evidenceRecords: new Map(),
  evidenceCounter: 0,
  activeRenderToken: 0,
  resizeRenderToken: 0,
};

const ACCESS_TIERS = {
  FREE: "free",
  PRO: "pro",
  INTERNAL: "internal",
};
const PREMIUM_VIEWS = {
  flow: {
    label: "Flow Intelligence",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "FINRA TRF/DPI flow, buy/sell pressure, and thematic off-exchange signals.",
    bullets: ["Market-wide pressure tape", "Symbol-level buy/sell diagnostics", "Theme and watchlist flow reads"],
  },
  "flow-portfolio": {
    label: "Flow Portfolio",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "Flow-built allocation, pressure horizons, and comparison versus the current book.",
    bullets: ["Flow-selected position stack", "Current book comparison", "Pressure horizon attribution"],
  },
  managers: {
    label: "13F Manager Radar",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "Full focus-manager filings, consensus ownership, and 13F filing calendar.",
    bullets: ["Focus-manager holdings", "Consensus ownership ranks", "Filing status and deadlines"],
  },
  earnings: {
    label: "Earnings Intelligence",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "Upcoming earnings markers and portfolio-specific event context.",
    bullets: ["Portfolio earnings queue", "Confirmed/estimated event tags", "Catalyst context"],
  },
  quant: {
    label: "Quant Analysis",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "Portfolio factor quality, residual return diagnostics, and quantitative signal attribution.",
    bullets: ["Factor quality diagnostics", "Residual return attribution", "Carver sizing context"],
  },
  "commodity-cycle": {
    label: "Commodity Cycle",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "Commodity cycle regime, energy/materials screens, and macro-linked portfolio timing context.",
    bullets: ["Cycle regime dashboard", "Energy and materials screens", "Macro timing overlays"],
  },
  "research-alpha": {
    label: "Research Alpha",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "3-12m company-first scenarios from live prices, quant, 13F, and macro.",
    bullets: ["Company-first scenario ranks", "Sizing targets and flow overlay", "Deep dive scenarios and risk adjustment"],
  },
  calendar: {
    label: "Filing & Earnings Calendar",
    requiredTier: ACCESS_TIERS.PRO,
    deck: "13F filing deadlines and earnings markers in one operating calendar.",
    bullets: ["13F manager filing status", "Upcoming earnings dates", "Research calendar overlays"],
  },
};
const PAID_TIERS = new Set([ACCESS_TIERS.PRO, ACCESS_TIERS.INTERNAL]);

const REFRESH_INTERVAL_MS = 5 * 60 * 1000;
const FLOW_PENNY_MAX_PRICE = 5;
const FLOW_MAJOR_MIN_VOLUME = 10_000_000;
const FLOW_HIDE_PENNY_KEY = "thelma.flow.hidePenny";
const FLOW_SIGNAL_MODE_KEY = "thelma.flow.signalMode";
const FLOW_DECISION_SORT_KEY = "thelma.flow.decisionSort";
const SIDEBAR_COLLAPSED_KEY = "thelma.sidebar.collapsed";
const VIEW_DATA_PATHS = {
  "model-targets": "/data/model-targets.json",
  "research-alpha": "/data/research-alpha.json",
  market: "/data/market.json",
  macro: "/data/macro.json",
  quant: "/data/quant.json",
  "commodity-cycle": "/data/commodity-cycle.json",
  "risk-model": "/data/risk-model.json",
  engine: "/data/engine.json",
  audit: "/data/audit.json",
  method: "/data/method.json",
  managers: "/data/managers.json",
  insiders: "/data/insiders.json",
  moves: "/data/moves.json",
  calendar: "/data/calendar.json",
  earnings: "/data/earnings.json",
  research: "/data/research.json",
  news: "/data/news.json",
};

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const number = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 2,
});

const compactNumber = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 2,
});

const moneyCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

const brandColors = {
  ink: "#0b1117",
  muted: "#5a6673",
  surface: "#fffffb",
  surfaceAlt: "#f8faf3",
  line: "#d8dfd2",
  blue: "#64748b",
  green: "#08745f",
  red: "#b04449",
  amber: "#b5681e",
  plum: "#66518d",
  olive: "#69752d",
  teal: "#0f7580",
  yellow: "#c9a227",
  terminal: "#0e151b",
};

const MARKET_GW_STRATEGY = "Geoffrey Woo Portfolio";
const MARKET_FLOW_STRATEGY = "Flow + Signals Portfolio";
const MARKET_PORTFOLIO_II_STRATEGY = "Portfolio II";
const CURRENT_PORTFOLIO_LABEL = "Current Portfolio";
const CURRENT_PORTFOLIO_II_LABEL = "Current Portfolio II";

const bucketColors = {
  frontier_ai_platforms: brandColors.blue,
  semis_networking_hbm: brandColors.green,
  neocloud_datacenters: brandColors.amber,
  power_grid_gas_nuclear: brandColors.teal,
  ai_software_winners: brandColors.plum,
  ai_enabled_financials: brandColors.olive,
  disrupted_incumbents: brandColors.red,
  precious_metals: brandColors.amber,
  uranium_energy: brandColors.teal,
  real_estate: brandColors.plum,
  sector_financials: brandColors.olive,
  sector_energy: brandColors.red,
  sector_healthcare: brandColors.plum,
  sector_industrials: brandColors.muted,
  sector_materials: brandColors.muted,
  sector_consumer_discretionary: brandColors.blue,
  sector_consumer_staples: brandColors.green,
  sector_utilities: brandColors.teal,
  sector_technology: brandColors.blue,
  fixed_income: brandColors.teal,
  broad_equity: brandColors.green,
  factor_equity: brandColors.blue,
  unmapped: brandColors.muted,
};

function normalizeDisplayColor(color) {
  const value = String(color || "").trim().toLowerCase();
  if (value === ["#25", "58d5"].join("")) return "#64748b";
  return color;
}

function normalizePayloadColors(payload) {
  if (!payload || typeof payload !== "object") return payload;
  [payload.thesis_buckets, payload.research_alpha?.thesis_buckets].forEach((taxonomy) => {
    if (!taxonomy || typeof taxonomy !== "object") return;
    const buckets = Array.isArray(taxonomy.buckets) ? taxonomy.buckets : [];
    buckets.forEach((bucket) => {
      if (bucket && typeof bucket === "object") bucket.color = normalizeDisplayColor(bucket.color);
    });
    if (taxonomy.by_id && typeof taxonomy.by_id === "object") {
      Object.values(taxonomy.by_id).forEach((bucket) => {
        if (bucket && typeof bucket === "object") bucket.color = normalizeDisplayColor(bucket.color);
      });
    }
  });
  return payload;
}

function resolveBucketColor(bucket) {
  const id = normalizeBucketId(bucket);
  if (THESIS_BUCKET_COLORS[id] || state.payload?.thesis_buckets?.by_id?.[id]) {
    return bucketDisplayColor(bucket, state.payload);
  }
  return bucketColors[id] || brandColors.muted;
}

function resolveBucketLabel(bucket, row = null) {
  if (row?.bucket_label) return row.bucket_label;
  return bucketDisplayLabel(bucket, state.payload);
}

const aiThesisCoreBenchmarkNames = new Set(["AI Thesis Core median proxy", "Tier 1 median proxy"]);

async function init() {
  wireSidebarToggle();
  wireModelTargetsScrollCue();
  wireSearch();
  wireSignalCanvas();
  wireOverviewGradientBackground();
  wireEvidenceDrawer();
  wirePremiumDataRetry();
  wireInfoTooltips();
  hydrateFlowStateFromUrl();
  wireFlowPennyFilter();
  wireFlowSignalModeToggle();
  wireFlowDecisionSort();
  await Promise.all([
    loadManifestData({ silent: true }),
    loadBriefData({ silent: true }),
  ]);
  await ensureLatestData({ silent: true });
  await hydratePremiumData({ silent: true });
  wirePremiumAccessHydration();
  wireNavigation();
  if (window.ThelmaAuth?.hasPremiumAccess?.() && PREMIUM_VIEWS[activeViewId()]) {
    hydratePremiumData({ silent: true, renderAfter: true }).catch((error) => {
      state.refreshError = error.message || "Pro data failed";
      updateRefreshStatus();
    });
  }
  document.documentElement.dataset.flowSignalMode = state.flowSignalMode;
  syncFlowPennyButton();
  syncFlowSignalModeButton();
  syncFlowDecisionSortButtons();
  window.setInterval(() => refreshActiveViewData({ silent: true }), REFRESH_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshActiveViewData({ silent: true });
  });
  window.addEventListener("resize", () => {
    const token = ++state.resizeRenderToken;
    window.requestAnimationFrame(() => {
      if (token !== state.resizeRenderToken) return;
      drawSignalCanvas(filteredCards());
      if (activeViewId() === "market") renderMarketOverview();
    });
  });
}

function wireOverviewGradientBackground() {
  const canvas = document.getElementById("overviewShaderBg");
  const hero = canvas?.closest(".dashboard-command-bar") || document.querySelector(".dashboard-command-bar");
  if (!hero) return;
  if (canvas) canvas.hidden = false;
  hero.addEventListener("mouseenter", () => {
    hero.dataset.shaderActive = "true";
  });
  hero.addEventListener("mouseleave", () => {
    hero.dataset.shaderActive = "false";
  });
  if (!canvas) return;
  const gl = canvas.getContext("webgl", { alpha: false, antialias: true });
  if (!gl) return;

  const vertexSource = `
    attribute vec2 aPosition;
    varying vec2 vUv;

    void main() {
      vUv = aPosition * 0.5 + 0.5;
      gl_Position = vec4(aPosition, 0.0, 1.0);
    }
  `;
  const fragmentSource = `
    precision mediump float;

    uniform float time;
    uniform vec2 resolution;
    varying vec2 vUv;

    float blob(vec2 uv, vec2 center, float radius, float softness) {
      float d = length(uv - center);
      return 1.0 - smoothstep(radius, radius + softness, d);
    }

    void main() {
      vec2 uv = vUv;
      float aspect = resolution.x / max(resolution.y, 1.0);
      vec2 space = vec2((uv.x - 0.5) * aspect + 0.5, uv.y);

      vec3 black = vec3(0.0, 0.0, 0.0);
      vec3 saddle = vec3(0.545, 0.271, 0.075);
      vec3 white = vec3(1.0, 1.0, 1.0);
      vec3 espresso = vec3(0.243, 0.153, 0.137);
      vec3 walnut = vec3(0.365, 0.251, 0.216);

      float t = time * 0.46;
      vec3 color = black;
      color = mix(color, espresso, 0.38);
      color += white * blob(space, vec2(0.88 + sin(t * 0.9) * 0.05, 0.2 + cos(t * 0.7) * 0.04), 0.065, 0.18) * 0.2;
      color += saddle * blob(space, vec2(0.96 + sin(t * 0.55) * 0.04, 0.3 + cos(t * 0.85) * 0.07), 0.17, 0.34) * 0.7;
      color += walnut * blob(space, vec2(0.84 + cos(t * 0.72) * 0.09, 0.74 + sin(t * 0.64) * 0.08), 0.26, 0.38) * 0.86;
      color += espresso * blob(space, vec2(0.46 + sin(t * 0.65) * 0.08, 0.76 + cos(t * 0.45) * 0.08), 0.28, 0.36) * 1.16;
      color += white * blob(space, vec2(0.72 + sin(t * 0.8) * 0.06, 0.52 + cos(t * 0.5) * 0.05), 0.04, 0.19) * 0.06;

      float centerScrim = blob(space, vec2(0.64, 0.52), 0.2, 0.34);
      color = mix(color, black, centerScrim * 0.18);

      float leftScrim = smoothstep(0.8, 0.06, uv.x);
      color = mix(color, black, leftScrim * 0.76);

      float vignette = smoothstep(0.92, 0.16, length(uv - vec2(0.52, 0.48)));
      color *= 0.62 + vignette * 0.5;
      color = pow(max(color, 0.0), vec3(0.92));

      gl_FragColor = vec4(color, 1.0);
    }
  `;

  const compileShader = (type, source) => {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.error("Overview shader failed", gl.getShaderInfoLog(shader));
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  };
  const vertexShader = compileShader(gl.VERTEX_SHADER, vertexSource);
  const fragmentShader = compileShader(gl.FRAGMENT_SHADER, fragmentSource);
  if (!vertexShader || !fragmentShader) return;
  const program = gl.createProgram();
  if (!program) return;
  gl.attachShader(program, vertexShader);
  gl.attachShader(program, fragmentShader);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error("Overview shader program failed", gl.getProgramInfoLog(program));
    return;
  }

  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "aPosition");
  const timeLocation = gl.getUniformLocation(program, "time");
  const resolutionLocation = gl.getUniformLocation(program, "resolution");
  const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  let animationFrame = 0;
  const startedAt = performance.now();

  const render = (now = startedAt) => {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.min(window.devicePixelRatio || 1, 1.35);
    const width = Math.max(1, Math.round(rect.width * ratio));
    const height = Math.max(1, Math.round(rect.height * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    gl.viewport(0, 0, width, height);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    gl.uniform1f(timeLocation, reducedMotion ? 0.7 : (now - startedAt) / 1000);
    gl.uniform2f(resolutionLocation, width, height);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    if (!reducedMotion) animationFrame = window.requestAnimationFrame(render);
  };

  render();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && animationFrame) {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = 0;
    } else if (!document.hidden && !animationFrame && !reducedMotion) {
      animationFrame = window.requestAnimationFrame(render);
    }
  });
}

function wireSidebarToggle() {
  const button = document.getElementById("sidebarToggle");
  const rail = document.getElementById("primaryRail");
  if (!button || !rail) return;
  const mobileQuery = window.matchMedia?.("(max-width: 860px)");
  const isMobile = () => Boolean(mobileQuery?.matches);
  const stored = safeStorageGet(SIDEBAR_COLLAPSED_KEY);
  applySidebarCollapsed(isMobile() ? true : stored === "1");
  button.addEventListener("click", () => {
    const next = !document.body.classList.contains("rail-collapsed");
    if (!isMobile()) {
      safeStorageSet(SIDEBAR_COLLAPSED_KEY, next ? "1" : "0");
    }
    applySidebarCollapsed(next);
  });
  document.addEventListener("click", (event) => {
    if (!isMobile() || document.body.classList.contains("rail-collapsed")) return;
    if (button.contains(event.target) || rail.contains(event.target)) return;
    applySidebarCollapsed(true);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !isMobile()) return;
    if (document.body.classList.contains("rail-collapsed")) return;
    applySidebarCollapsed(true);
    button.focus({ preventScroll: true });
  });
  mobileQuery?.addEventListener?.("change", (event) => {
    if (event.matches) applySidebarCollapsed(true);
    else applySidebarCollapsed(safeStorageGet(SIDEBAR_COLLAPSED_KEY) === "1");
  });
}

function wireModelTargetsScrollCue() {
  const rows = document.getElementById("modelTargetsRows");
  updateModelTargetsScrollCue();
  window.setTimeout(updateModelTargetsScrollCue, 250);
  rows?.addEventListener("scroll", updateModelTargetsScrollCue, { passive: true });
  window.addEventListener("scroll", updateModelTargetsScrollCue, { passive: true });
  window.addEventListener("resize", updateModelTargetsScrollCue);
}

function updateModelTargetsScrollCue() {
  const cue = document.getElementById("modelTargetsScrollCue");
  const rows = document.getElementById("modelTargetsRows");
  if (!cue || !rows) return;
  const cardCount = rows.querySelectorAll(".decision-card").length;
  const rowsRect = rows.getBoundingClientRect();
  const hasScrollableRows = rows.scrollHeight > rows.clientHeight + 24;
  const rowsAreInView = rowsRect.top < window.innerHeight - 96;
  const moreRowsBelow = rows.scrollTop + rows.clientHeight < rows.scrollHeight - 96;
  const shouldShow = activeViewId() === "model-targets" && cardCount > 2 && hasScrollableRows && rowsAreInView && moreRowsBelow;
  cue.hidden = !shouldShow;
  cue.setAttribute("aria-hidden", shouldShow ? "false" : "true");
}

function safeStorageGet(key) {
  try {
    return window.localStorage?.getItem(key);
  } catch {
    return null;
  }
}

function drawCanvasEmptyState(canvas, message) {
  if (!canvas) return;
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(canvas.offsetWidth || 640, 320);
  const height = Math.max(280, Math.round(width * 0.42));
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  canvas.style.height = `${height}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = brandColors.surfaceAlt;
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = brandColors.muted;
  ctx.font = "650 14px Geist, system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(message, width / 2, height / 2);
}

function safeStorageSet(key, value) {
  try {
    window.localStorage?.setItem(key, value);
  } catch {
    // Storage can be unavailable in embedded/private contexts; the toggle still works for this page.
  }
}

function applySidebarCollapsed(collapsed) {
  const button = document.getElementById("sidebarToggle");
  const rail = document.getElementById("primaryRail");
  document.body.classList.toggle("rail-collapsed", collapsed);
  if (button) {
    button.setAttribute("aria-expanded", collapsed ? "false" : "true");
    button.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
  }
  if (rail) {
    rail.inert = collapsed;
  }
}

function ensureLatestData({ silent = false } = {}) {
  if (state.fullPayloadLoaded && state.payload) return Promise.resolve(state.payload);
  if (state.latestLoadPromise) return state.latestLoadPromise;
  state.latestLoadPromise = loadLatestData({ silent })
    .then(() => state.payload)
    .finally(() => {
      state.latestLoadPromise = null;
    });
  return state.latestLoadPromise;
}

function isFlowView(viewId) {
  return viewId === "flow" || viewId === "flow-portfolio";
}

function accessTier() {
  if (window.ThelmaAuth?.hasPremiumAccess?.()) return ACCESS_TIERS.PRO;
  return String(
    state.manifest?.access?.tier
    || state.payload?.access?.tier
    || state.flowPayload?.access?.tier
    || ACCESS_TIERS.FREE
  ).toLowerCase();
}

function hasPremiumAccess(viewId) {
  if (!PREMIUM_VIEWS[viewId]) return true;
  return PAID_TIERS.has(accessTier());
}

const PREMIUM_VIEW_DATA_KEYS = {
  flow: ["institutional_flow"],
  "flow-portfolio": ["flow_signal_portfolio"],
  managers: ["manager_radar"],
  earnings: ["earnings_events"],
  quant: ["quant"],
  "commodity-cycle": ["commodity_cycle"],
  "research-alpha": ["research_alpha"],
};

const DEMO_PRO_DATA_FILES = {
  flow: "demo-pro-flow.json",
  "flow-portfolio": "demo-pro-flow.json",
  managers: "demo-pro-managers.json",
  earnings: "demo-pro-earnings.json",
  quant: "demo-pro-quant.json",
  "commodity-cycle": "demo-pro-commodity-cycle.json",
  "research-alpha": "demo-pro-research-alpha.json",
};

function isLockedPremiumBlock(block) {
  return Boolean(block && typeof block === "object" && block.status === "locked");
}

function hasQuantPortfolioIIData(quant = {}) {
  const holdings = Array.isArray(quant.portfolio_ii?.holdings) ? quant.portfolio_ii.holdings : [];
  if (holdings.some((row) => Number(row.weight || row.Portfolio_II_Weight || 0) > 0)) return true;
  const rankings = Array.isArray(quant.rankings) ? quant.rankings : [];
  return rankings.some((row) => Number(row.Portfolio_II_Weight || 0) > 0);
}

function payloadHasCompleteQuantData(payload) {
  const quant = payload?.quant;
  return Boolean(
    quant &&
      !isLockedPremiumBlock(quant) &&
      quant.status === "ok" &&
      Array.isArray(quant.rankings) &&
      quant.rankings.length > 0 &&
      hasQuantPortfolioIIData(quant)
  );
}

function hasHydratedPremiumData(viewId) {
  if (isFlowView(viewId) || viewId === "flow-portfolio") forceMergeFlowProData();
  if (viewId === "quant") return payloadHasCompleteQuantData(state.payload);
  const keys = PREMIUM_VIEW_DATA_KEYS[viewId];
  if (!keys) return true;
  const source = viewId === "flow" || viewId === "flow-portfolio" ? flowPayloadSource() : state.payload || {};
  return keys.every((key) => source[key] && !isLockedPremiumBlock(source[key]));
}

function payloadHasPremiumData(payload, viewId) {
  if (viewId === "quant") return payloadHasCompleteQuantData(payload);
  const keys = PREMIUM_VIEW_DATA_KEYS[viewId];
  if (!keys) return true;
  return keys.every((key) => payload?.[key] && !isLockedPremiumBlock(payload[key]));
}

function isPremiumLockedView(viewId) {
  return Boolean(PREMIUM_VIEWS[viewId] && !hasPremiumAccess(viewId));
}

function rememberPremiumViewTemplate(viewId) {
  const view = document.getElementById(viewId);
  if (!view || state.premiumViewTemplates[viewId]) return;
  state.premiumViewTemplates[viewId] = view.innerHTML;
}

function restorePremiumViewTemplate(viewId) {
  const view = document.getElementById(viewId);
  const template = state.premiumViewTemplates[viewId];
  if (!view || !template) return;
  if (view.querySelector(".premium-lock-shell, .premium-data-loading")) {
    view.innerHTML = template;
  }
}

function canRenderView(viewId) {
  return Boolean(isPremiumLockedView(viewId) || state.payload || (isFlowView(viewId) && state.flowPayload));
}

function flowPayloadSource() {
  if (state.flowPayload?.institutional_flow && !isLockedPremiumBlock(state.flowPayload.institutional_flow)) return state.flowPayload;
  if (state.payload?.institutional_flow && !isLockedPremiumBlock(state.payload.institutional_flow)) return state.payload;
  if (state.flowPayload?.institutional_flow) return state.flowPayload;
  if (state.payload?.institutional_flow) return state.payload;
  return state.payload || state.flowPayload || {};
}

function forceMergeFlowProData() {
  if (!window.ThelmaAuth?.hasPremiumAccess?.()) return;
  const cached = state.demoProPayloads["demo-pro-flow"];
  if (!cached) return;
  const needsFlowMerge = !state.flowPayload?.institutional_flow || isLockedPremiumBlock(state.flowPayload.institutional_flow);
  const needsPayloadMerge = !state.payload?.institutional_flow || isLockedPremiumBlock(state.payload.institutional_flow);
  if (needsFlowMerge) {
    state.flowPayload = normalizePayloadColors({ ...(state.flowPayload || {}), ...cached });
  }
  if (needsPayloadMerge) {
    state.payload = normalizePayloadColors({ ...(state.payload || {}), ...cached, access: cached.access || state.payload?.access || { tier: "pro" } });
  }
}

function ensureFlowData({ silent = false } = {}) {
  if (window.ThelmaAuth?.hasPremiumAccess?.()) {
    forceMergeFlowProData();
    if (state.flowPayload?.institutional_flow && !isLockedPremiumBlock(state.flowPayload.institutional_flow)) {
      return Promise.resolve(flowPayloadSource());
    }
    return ensureDemoProData("flow", { silent: true }).then(() => {
      forceMergeFlowProData();
      if (state.flowPayload?.institutional_flow && !isLockedPremiumBlock(state.flowPayload.institutional_flow)) {
        return flowPayloadSource();
      }
      state.refreshError = "";
      updateRefreshStatus();
      return loadFlowData({ silent }).then(() => flowPayloadSource());
    }).catch(() => {
      state.refreshError = "";
      updateRefreshStatus();
      return loadFlowData({ silent }).then(() => flowPayloadSource());
    }).then(() => {
      forceMergeFlowProData();
      return flowPayloadSource();
    });
  }
  if (state.payload?.institutional_flow || state.flowPayload) {
    return Promise.resolve(flowPayloadSource());
  }
  if (state.flowLoadPromise) return state.flowLoadPromise;
  state.flowLoadPromise = loadFlowData({ silent })
    .then(() => flowPayloadSource())
    .finally(() => {
      state.flowLoadPromise = null;
    });
  return state.flowLoadPromise;
}

function mergeDemoProPayload(payload, key) {
  if (!payload || typeof payload !== "object") return;
  const normalized = normalizePayloadColors(payload);
  if (key) state.demoProPayloads[key] = normalized;
  state.payload = normalizePayloadColors({
    ...(state.payload || {}),
    ...normalized,
    access: normalized.access || state.payload?.access || { tier: ACCESS_TIERS.PRO },
  });
  state.flowPayload = normalizePayloadColors({
    ...(state.flowPayload || {}),
    ...normalized,
  });
  state.fullPayloadLoaded = true;
  state.loadedAt = new Date();
  state.refreshError = "";
}

function ensureDemoProData(viewId, { silent = false } = {}) {
  const file = DEMO_PRO_DATA_FILES[viewId];
  if (!file) return Promise.resolve(null);
  const key = file.replace(/\.json$/, "");
  if (state.demoProPayloads[key] && payloadHasPremiumData(state.demoProPayloads[key], viewId)) {
    mergeDemoProPayload(state.demoProPayloads[key], key);
    return Promise.resolve(state.demoProPayloads[key]);
  }
  if (state.demoProPayloads[key]) {
    state.demoProPayloads[key] = null;
  }
  if (state.demoProLoadPromises[key]) return state.demoProLoadPromises[key];
  state.demoProLoadPromises[key] = fetch(`/data/${file}?ts=${Date.now()}`, { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((payload) => {
      mergeDemoProPayload(payload, key);
      if (!payloadHasPremiumData(state.demoProPayloads[key], viewId)) {
        return state.demoProPayloads[key];
      }
      return state.demoProPayloads[key];
    })
    .catch((error) => {
      state.refreshError = error.message || "demo Pro data failed";
      updateRefreshStatus();
      if (!silent) throw error;
      return null;
    })
    .finally(() => {
      state.demoProLoadPromises[key] = null;
    });
  return state.demoProLoadPromises[key];
}

async function hydratePremiumData({ silent = false, renderAfter = false } = {}) {
  if (!window.ThelmaAuth?.hasPremiumAccess?.()) return null;
  const activePremiumView = PREMIUM_VIEWS[activeViewId()] ? activeViewId() : "";
  let activePayload = null;
  if (activePremiumView) {
    activePayload = await ensureDemoProData(activePremiumView, { silent });
  }
  if (renderAfter) {
    const viewId = activeViewId();
    await ensureViewData(viewId, { silent: true });
    scheduleActiveViewRender(viewId);
    window.ThelmaAuth?.decorate?.();
  }
  const viewIds = Object.keys(DEMO_PRO_DATA_FILES).filter((viewId) => viewId !== activePremiumView);
  const payloads = await Promise.allSettled(viewIds.map((viewId) => ensureDemoProData(viewId, { silent: true })));
  state.fullPayloadLoaded = true;
  state.loadedAt = new Date();
  state.refreshError = "";
  updateRefreshStatus();
  return [activePayload, ...payloads.map((result) => result.value || null)];
}

function wirePremiumAccessHydration() {
  const handleProAccess = (event) => {
    if (event.detail?.tier !== "pro") return;
    const viewId = activeViewId();
    window.ThelmaAuth?.decorate?.();
    if (PREMIUM_VIEWS[viewId]) {
      restorePremiumViewTemplate(viewId);
    }
    scheduleActiveViewRender(viewId);
    hydratePremiumData({ silent: false, renderAfter: true }).catch((error) => {
      if (!hasHydratedPremiumData(activeViewId())) {
        state.refreshError = error.message || "Pro data failed";
        updateRefreshStatus();
      }
    });
  };
  window.addEventListener("thelma:pro-access-change", handleProAccess);
  window.addEventListener("thelma:pro-access-ready", handleProAccess);
}

async function loadFlowData({ silent = false } = {}) {
  try {
    const response = await fetch(`/data/flow.json?ts=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.flowPayload = normalizePayloadColors(await response.json());
    state.refreshError = "";
    updateRefreshStatus();
    if (isFlowView(activeViewId())) {
      scheduleActiveViewRender(activeViewId());
    }
  } catch (error) {
    if (!silent) throw error;
  }
  return state.flowPayload;
}

async function loadLatestData({ silent = false, force = false } = {}) {
  if (!force && state.fullPayloadLoaded && state.payload) return state.payload;
  if (!force && state.latestLoadPromise) return state.latestLoadPromise;
  try {
    const response = await fetch(`/data/latest.json?ts=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.payload = normalizePayloadColors(await response.json());
    state.fullPayloadLoaded = true;
    state.loadedAt = new Date();
    state.refreshError = "";
    render();
  } catch (error) {
    state.refreshError = error.message || "refresh failed";
    updateRefreshStatus();
    if (!silent) throw error;
  }
  return state.payload;
}

async function loadManifestData({ silent = false } = {}) {
  if (state.manifest) return state.manifest;
  if (state.manifestLoadPromise) return state.manifestLoadPromise;
  state.manifestLoadPromise = fetch(`/data/manifest.json?ts=${Date.now()}`, { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((manifest) => {
      state.manifest = manifest;
      return manifest;
    })
    .catch((error) => {
      if (!silent) throw error;
      return null;
    })
    .finally(() => {
      state.manifestLoadPromise = null;
    });
  return state.manifestLoadPromise;
}

async function loadBriefData({ silent = false } = {}) {
  try {
    const response = await fetch(`/data/brief.json?ts=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.brief = await response.json();
    if (!state.payload) {
      state.payload = normalizePayloadColors(payloadShellFromBrief());
    }
    renderBriefSnapshot(state.brief);
  } catch (error) {
    if (!silent) throw error;
  }
}

async function refreshActiveViewData({ silent = false } = {}) {
  state.manifest = null;
  await loadManifestData({ silent: true });
  const viewId = activeViewId();
  if (isFlowView(viewId)) {
    state.flowPayload = null;
  } else {
    state.loadedViewPayloads.delete(viewId);
  }
  return ensureViewData(viewId, { silent });
}

function payloadShellFromBrief() {
  const brief = state.brief || {};
  const stack = brief.decision_stack || {};
  return {
    status: brief.status || "partial",
    as_of: brief.as_of,
    session: brief.session,
    site: brief.site || {},
    macro: brief.macro || {},
    product: { name: "THELMA" },
    portfolio_benchmark: {
      action_queue: stack.lead_trade ? [stack.lead_trade] : [],
      horizon_returns: stack.horizon_returns || [],
      benchmarks: stack.benchmarks || [],
    },
  };
}

function mergePayloadChunk(chunk) {
  state.payload = normalizePayloadColors(deepMerge(state.payload || payloadShellFromBrief(), chunk || {}));
  state.loadedAt = new Date();
  state.refreshError = "";
  render();
  return state.payload;
}

function deepMerge(base, patch) {
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return patch;
  const out = { ...(base && typeof base === "object" && !Array.isArray(base) ? base : {}) };
  Object.entries(patch).forEach(([key, value]) => {
    if (value && typeof value === "object" && !Array.isArray(value) && out[key] && typeof out[key] === "object" && !Array.isArray(out[key])) {
      out[key] = deepMerge(out[key], value);
    } else {
      out[key] = value;
    }
  });
  return out;
}

function viewDataPath(viewId) {
  return state.manifest?.views?.[viewId]?.href || VIEW_DATA_PATHS[viewId] || "";
}

const VIEW_REQUIRED_DATA = {
  moves: (payload) => Array.isArray(payload?.recommended_moves),
  research: (payload) => Array.isArray(payload?.weekly_research?.ideas) || Array.isArray(payload?.ideas),
  macro: (payload) => macroTapeRows(payload?.macro).length > 0,
  method: (payload) => Boolean(payload?.methodology?.pipeline || payload?.methodology?.current_run || payload?.data_health),
  audit: (payload) => Boolean(payload?.audit?.engine_health || Array.isArray(payload?.audit?.source_freshness) || payload?.freshness?.source_health),
  insiders: (payload) => Array.isArray(payload?.insider_trading?.transactions) || Array.isArray(payload?.transactions),
};

function viewHasRequiredData(viewId, payload) {
  const check = VIEW_REQUIRED_DATA[viewId];
  return !check || check(payload);
}

async function ensureViewData(viewId, { silent = false } = {}) {
  if (isPremiumLockedView(viewId)) return Promise.resolve(state.payload || payloadShellFromBrief());
  if (isFlowView(viewId)) return ensureFlowData({ silent });
  if (state.fullPayloadLoaded) return state.payload;
  const path = viewDataPath(viewId);
  if (!path) return ensureLatestData({ silent });
  if (state.loadedViewPayloads.has(viewId) && state.payload) return state.payload;
  if (state.viewLoadPromises[viewId]) return state.viewLoadPromises[viewId];
  state.viewLoadPromises[viewId] = fetch(`${path}?ts=${Date.now()}`, { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((chunk) => {
      state.loadedViewPayloads.add(viewId);
      const payload = mergePayloadChunk(chunk);
      if (!viewHasRequiredData(viewId, payload)) {
        return ensureLatestData({ silent, force: true });
      }
      return payload;
    })
    .catch((error) => {
      if (silent) return null;
      return ensureLatestData({ silent: false }).catch(() => {
        throw error;
      });
    })
    .finally(() => {
      delete state.viewLoadPromises[viewId];
    });
  return state.viewLoadPromises[viewId];
}

function wireNavigation() {
  document.querySelectorAll(".rail-button[data-view]").forEach((button) => {
    button.addEventListener("click", () => {
      const scrollTarget = button.dataset.scrollTarget || "";
      activateView(button.dataset.view, { updateHash: !scrollTarget });
      if (scrollTarget) {
        updateLocationHash(scrollTarget === "carverPanel" ? "carver" : scrollTarget);
        markScrollTargetButton(scrollTarget);
        window.setTimeout(() => scrollToDashboardPanel(scrollTarget), 80);
      }
      if (window.matchMedia?.("(max-width: 860px)")?.matches) {
        applySidebarCollapsed(true);
      }
    });
  });
  window.addEventListener("hashchange", () => {
    hydrateFlowStateFromUrl();
    syncFlowPennyButton();
    syncFlowSignalModeButton();
    syncFlowDecisionSortButtons();
    activateView(viewFromHash() || "dashboard");
    const scrollTarget = scrollTargetFromHash();
    if (scrollTarget) {
      markScrollTargetButton(scrollTarget);
      window.setTimeout(() => scrollToDashboardPanel(scrollTarget), 80);
    }
  });
  activateView(viewFromHash() || "dashboard");
  const scrollTarget = scrollTargetFromHash();
  if (scrollTarget) {
    markScrollTargetButton(scrollTarget);
    window.setTimeout(() => scrollToDashboardPanel(scrollTarget), 160);
  }
}

function viewFromHash() {
  const view = window.location.hash.replace(/^#/, "");
  if (view === "carver" || view === "carverPanel") return "dashboard";
  if (!view && window.location.pathname.replace(/\/$/, "") === "/model-targets") {
    return "model-targets";
  }
  if (!view && window.location.pathname.replace(/\/$/, "") === "/risk-model") {
    return "risk-model";
  }
  return document.getElementById(view)?.classList.contains("view") ? view : "";
}

function scrollTargetFromHash() {
  const view = window.location.hash.replace(/^#/, "");
  return view === "carver" || view === "carverPanel" ? "carverPanel" : "";
}

function updateLocationHash(hash) {
  const query = window.location.search || "";
  window.history.replaceState(null, "", `${window.location.pathname}${query}#${hash}`);
}

function markScrollTargetButton(targetId) {
  document.querySelectorAll(".rail-button").forEach((item) => {
    item.classList.remove("active");
    item.removeAttribute("aria-current");
  });
  const button = document.querySelector(`.rail-button[data-scroll-target="${CSS.escape(targetId)}"]`);
  button?.classList.add("active");
  button?.setAttribute("aria-current", "page");
}

function scrollToDashboardPanel(targetId) {
  const panel = document.getElementById(targetId);
  if (!panel) return;
  panel.focus?.({ preventScroll: true });
  const behavior = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ? "auto" : "smooth";
  panel.scrollIntoView({ behavior, block: "start" });
}

function activateView(viewId, { updateHash = false } = {}) {
  const target = document.getElementById(viewId);
  if (!target?.classList.contains("view")) return;
  const applyView = () => {
    document.querySelectorAll(".rail-button").forEach((item) => {
      item.classList.remove("active");
      item.removeAttribute("aria-current");
    });
    document.querySelectorAll(".view").forEach((item) => item.classList.remove("active"));
    const button = document.querySelector(`.rail-button[data-view="${CSS.escape(viewId)}"]`);
    button?.classList.add("active");
    button?.setAttribute("aria-current", "page");
    target.classList.add("active");
    document.body.dataset.view = viewId;
    window.requestAnimationFrame(updateModelTargetsScrollCue);
    window.setTimeout(updateModelTargetsScrollCue, 250);
  };
  applyView();
  if (updateHash) {
    const query = window.location.search || "";
    window.history.replaceState(null, "", `${window.location.pathname}${query}#${viewId}`);
  }
  if (isPremiumLockedView(viewId)) {
    scheduleActiveViewRender(viewId);
    return;
  }
  if (!state.payload) {
    if (isFlowView(viewId)) {
      ensureFlowData({ silent: false })
        .then(() => {
          scheduleActiveViewRender(viewId);
        })
        .catch((error) => {
          console.error("Flow payload load failed", error);
          ensureLatestData({ silent: false }).catch((latestError) => {
            console.error("Full payload load failed", latestError);
          });
        });
    } else if (viewId !== "dashboard") {
      ensureViewData(viewId, { silent: false }).then(() => {
        scheduleActiveViewRender(viewId);
      }).catch((error) => {
        console.error("View payload load failed", error);
      });
    } else {
      scheduleActiveViewRender(viewId);
    }
    return;
  }
  ensureViewData(viewId, { silent: true }).finally(() => {
    scheduleActiveViewRender(viewId);
  });
}

function scheduleActiveViewRender(viewId = activeViewId()) {
  if (!canRenderView(viewId)) return;
  const token = ++state.activeRenderToken;
  const run = () => {
    if (token !== state.activeRenderToken) return;
    renderActiveView(viewId);
    if (viewId === "dashboard") {
      drawSignalCanvas(filteredCards());
    }
  };
  window.requestAnimationFrame(run);
}

function wireSearch() {
  const input = document.getElementById("searchInput");
  input.addEventListener("input", () => {
    state.query = input.value.trim().toLowerCase();
    renderContent();
  });
}

function wireInfoTooltips() {
  let activeButton = null;
  const tooltip = document.createElement("div");
  tooltip.className = "info-tooltip-layer";
  tooltip.id = "infoTooltipLayer";
  tooltip.setAttribute("role", "tooltip");
  tooltip.hidden = true;
  document.body.appendChild(tooltip);

  const infoButtonFromEvent = (event) => event.target?.closest?.(".info-button");
  const hide = () => {
    activeButton?.removeAttribute("aria-describedby");
    activeButton = null;
    tooltip.hidden = true;
  };
  const position = (button) => {
    if (!button || tooltip.hidden) return;
    const rect = button.getBoundingClientRect();
    const gap = 10;
    const margin = 12;
    const tooltipRect = tooltip.getBoundingClientRect();
    const width = tooltipRect.width || 320;
    const height = tooltipRect.height || 120;
    const preferredTop = rect.top - height - gap;
    const top = preferredTop >= margin ? preferredTop : Math.min(window.innerHeight - height - margin, rect.bottom + gap);
    const left = Math.min(
      window.innerWidth - width - margin,
      Math.max(margin, rect.left + rect.width / 2 - width / 2)
    );
    tooltip.dataset.placement = preferredTop >= margin ? "top" : "bottom";
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.max(margin, top)}px`;
  };
  const show = (button) => {
    if (!button) return;
    const legacyPopover = button.querySelector(".info-popover");
    const title = button.dataset.infoTitle
      || legacyPopover?.querySelector("strong")?.textContent?.trim()
      || String(button.getAttribute("aria-label") || "Info").replace(/^More info:\s*/i, "");
    const body = button.dataset.infoBody
      || legacyPopover?.querySelector("small")?.textContent?.trim()
      || "";
    activeButton?.removeAttribute("aria-describedby");
    activeButton = button;
    button.setAttribute("aria-describedby", tooltip.id);
    tooltip.innerHTML = `
      <strong>${escapeHtml(title)}</strong>
      <small>${escapeHtml(body)}</small>
    `;
    tooltip.hidden = false;
    position(button);
  };

  document.addEventListener("pointerover", (event) => {
    const button = infoButtonFromEvent(event);
    if (button) show(button);
  });
  document.addEventListener("pointermove", (event) => {
    const button = infoButtonFromEvent(event);
    if (button === activeButton) position(button);
  });
  document.addEventListener("pointerout", (event) => {
    const button = infoButtonFromEvent(event);
    if (button && !button.contains(event.relatedTarget)) hide();
  });
  document.addEventListener("focusin", (event) => {
    const button = infoButtonFromEvent(event);
    if (button) show(button);
  });
  document.addEventListener("focusout", (event) => {
    const button = infoButtonFromEvent(event);
    if (button && !button.contains(event.relatedTarget)) hide();
  });
  document.addEventListener("click", (event) => {
    const button = infoButtonFromEvent(event);
    if (button) {
      event.preventDefault();
      show(button);
      return;
    }
    hide();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hide();
  });
  window.addEventListener("scroll", () => activeButton && position(activeButton), true);
  window.addEventListener("resize", () => activeButton && position(activeButton));
}

function wireSignalCanvas() {
  const canvas = document.getElementById("signalCanvas");
  const tooltip = document.getElementById("signalTooltip");
  if (!canvas || !tooltip) return;
  canvas.addEventListener("mousemove", (event) => {
    const rect = canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    const point = nearestSignalPoint(x, y);
    state.signalHoverSymbol = point?.card?.symbol || "";
    if (point) {
      tooltip.hidden = false;
      tooltip.style.left = `${Math.min(rect.width - 168, Math.max(8, x + 12))}px`;
      tooltip.style.top = `${Math.max(8, y - 12)}px`;
      tooltip.innerHTML = `
        <strong>${escapeHtml(point.card.symbol)}</strong>
        <span>Signal score ${escapeHtml(number.format(point.card.score || 0))}</span>
        <span>${escapeHtml(point.card.consensus_manager_count || 0)} managers | ${escapeHtml(point.card.news_count || 0)} news hits</span>
      `;
    } else {
      tooltip.hidden = true;
    }
    drawSignalCanvas(filteredCards());
  });
  canvas.addEventListener("mouseleave", () => {
    state.signalHoverSymbol = "";
    tooltip.hidden = true;
    drawSignalCanvas(filteredCards());
  });
  canvas.addEventListener("click", () => {
    state.signalSelectedSymbol = state.signalHoverSymbol || "";
    drawSignalCanvas(filteredCards());
  });
}

function queryParams() {
  return new URLSearchParams(window.location.search);
}

function hydrateFlowStateFromUrl() {
  const params = queryParams();
  const hideParam = params.get("hidePenny");
  const storedHide = sessionStorage.getItem(FLOW_HIDE_PENNY_KEY);
  state.hidePennyStocksFlow = hideParam == null
    ? storedHide !== "0"
    : hideParam !== "0";

  const modeParam = params.get("flowMode");
  const storedMode = sessionStorage.getItem(FLOW_SIGNAL_MODE_KEY);
  const mode = modeParam || storedMode;
  state.flowSignalMode = mode === "legacy" ? "legacy" : "squeeze_metrics";

  const sortParam = params.get("flowSort");
  const storedFlowSort = sessionStorage.getItem(FLOW_DECISION_SORT_KEY);
  const sort = sortParam || storedFlowSort;
  state.flowDecisionSort = ["all", "buy", "sell"].includes(sort) ? sort : "all";
}

function syncFlowUrlState() {
  const params = queryParams();
  if (state.hidePennyStocksFlow) params.delete("hidePenny");
  else params.set("hidePenny", "0");
  if (state.flowSignalMode === "squeeze_metrics") params.delete("flowMode");
  else params.set("flowMode", state.flowSignalMode);
  if (state.flowDecisionSort === "all") params.delete("flowSort");
  else params.set("flowSort", state.flowDecisionSort);
  const query = params.toString();
  const hash = window.location.hash || `#${activeViewId()}`;
  const next = `${window.location.pathname}${query ? `?${query}` : ""}${hash}`;
  window.history.replaceState(null, "", next);
}

function resetEvidenceRecords() {
  state.evidenceRecords.clear();
  state.evidenceCounter = 0;
}

function registerEvidenceRecord(record) {
  const id = `ev-${++state.evidenceCounter}`;
  state.evidenceRecords.set(id, record || {});
  return id;
}

function evidenceButtonTemplate(record, label = "Evidence") {
  const id = registerEvidenceRecord(record);
  return `<button type="button" class="evidence-trigger" data-evidence-id="${escapeAttribute(id)}">${escapeHtml(label)}</button>`;
}

function reviewSurfaceClass(extra = "") {
  return `review-surface${extra ? ` ${extra}` : ""}`;
}

function reviewRowClass(extra = "") {
  return `review-row${extra ? ` ${extra}` : ""}`;
}

function dataToolbarTemplate({ meta = "", controls = "" } = {}) {
  return `
    <div class="data-toolbar">
      <span>${escapeHtml(meta)}</span>
      <div class="data-toolbar-controls">${controls}</div>
    </div>
  `;
}

function dataTableTemplate({ columns = [], rows = [], className = "", caption = "" } = {}) {
  const captionHtml = caption ? `<caption>${escapeHtml(caption)}</caption>` : "";
  return `
    <table class="data-table ${escapeAttribute(className)}">
      ${captionHtml}
      <thead>
        <tr>${columns.map((column) => `<th scope="col">${escapeHtml(column)}</th>`).join("")}</tr>
      </thead>
      <tbody>${rows.join("")}</tbody>
    </table>
  `;
}

function evidenceRecordHtml(record) {
  const rows = [
    ["Object", record.symbol || record.title || "Selected row"],
    ["Decision", record.decision || ""],
    ["Sources", Array.isArray(record.sources) ? record.sources.map(labelize).join(" · ") : record.sources || ""],
    ["Freshness", record.freshness ? labelize(record.freshness) : ""],
    ["Method", record.method || ""],
    ["Why", record.why || ""],
    ["Disagreement", record.disagreement || ""],
  ].filter(([, value]) => value != null && String(value).trim());
  const metrics = Object.entries(record.metrics || {}).filter(([, value]) => value != null && String(value).trim());
  const notes = (record.notes || []).filter(Boolean);
  return `
    <header class="evidence-drawer-head">
      <div>
        <span>Evidence</span>
        <h3>${escapeHtml(record.title || record.symbol || "Source context")}</h3>
      </div>
      <button type="button" class="evidence-drawer-close" data-evidence-close aria-label="Close evidence drawer">Close</button>
    </header>
    <div class="evidence-drawer-body">
      ${rows.length ? `<dl class="evidence-fields">${rows.map(([key, value]) => `
        <div>
          <dt>${escapeHtml(key)}</dt>
          <dd>${escapeHtml(String(value))}</dd>
        </div>
      `).join("")}</dl>` : ""}
      ${metrics.length ? `<div class="evidence-metrics">${metrics.map(([key, value]) => `
        <div>
          <span>${escapeHtml(labelize(key))}</span>
          <strong>${escapeHtml(String(value))}</strong>
        </div>
      `).join("")}</div>` : ""}
      ${notes.length ? `<div class="evidence-notes">${notes.map((note) => `<p>${escapeHtml(String(note))}</p>`).join("")}</div>` : ""}
    </div>
  `;
}

function openEvidenceDrawer(id) {
  const record = state.evidenceRecords.get(id);
  if (!record) return;
  let drawer = document.getElementById("evidenceDrawer");
  if (!drawer) {
    drawer = document.createElement("aside");
    drawer.id = "evidenceDrawer";
    drawer.className = "evidence-drawer";
    drawer.setAttribute("aria-label", "Evidence drawer");
    drawer.setAttribute("aria-hidden", "true");
    document.body.appendChild(drawer);
  }
  drawer.innerHTML = evidenceRecordHtml(record);
  drawer.setAttribute("aria-hidden", "false");
  document.body.classList.add("evidence-drawer-open");
  drawer.querySelector("[data-evidence-close]")?.focus();
}

function closeEvidenceDrawer() {
  const drawer = document.getElementById("evidenceDrawer");
  if (!drawer) return;
  drawer.setAttribute("aria-hidden", "true");
  document.body.classList.remove("evidence-drawer-open");
}

function wireEvidenceDrawer() {
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-evidence-id]");
    if (trigger) {
      event.preventDefault();
      event.stopPropagation();
      openEvidenceDrawer(trigger.getAttribute("data-evidence-id"));
      return;
    }
    if (event.target.closest("[data-evidence-close]")) {
      event.preventDefault();
      closeEvidenceDrawer();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeEvidenceDrawer();
  });
}

function wirePremiumDataRetry() {
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-retry-premium-view]");
    if (!trigger) return;
    event.preventDefault();
    const viewId = trigger.getAttribute("data-retry-premium-view") || activeViewId();
    if (isFlowView(viewId)) {
      ensureFlowData({ silent: false }).then(() => {
        scheduleActiveViewRender(viewId);
      }).catch((error) => {
        renderPremiumDataError(viewId, error.message || "Flow data failed to load.");
      });
      return;
    }
    renderPremiumDataLoading(viewId);
    const retry$ = ensureDemoProData(viewId, { silent: false }).then(() => ensureViewData(viewId, { silent: false }));
    retry$.then(() => {
      if (hasHydratedPremiumData(viewId)) {
        scheduleActiveViewRender(viewId);
        return;
      }
      renderPremiumDataError(viewId, `${PREMIUM_VIEWS[viewId]?.label || "Premium data"} is temporarily unavailable. Retry.`);
    }).catch((error) => {
      renderPremiumDataError(viewId, error.message || "Premium data failed to load.");
    });
  });
}

function nearestSignalPoint(x, y) {
  let best = null;
  let bestDistance = Infinity;
  state.signalPoints.forEach((point) => {
    const distance = Math.hypot(point.x - x, point.y - y);
    if (distance <= point.radius + 8 && distance < bestDistance) {
      best = point;
      bestDistance = distance;
    }
  });
  return best;
}

function render() {
  const payload = state.payload;
  document.title = "THELMA Trade OS - " + (payload.as_of || "Markets");
  const runKind = payload.site?.last_run_kind || payload.session || "report";
  document.getElementById("reportDate").textContent = `${labelize(runKind)} report ${payload.as_of || ""}`;
  document.getElementById("regimeBadge").textContent = payload.macro?.regime || "Mixed macro tape";
  updateRefreshStatus();
  renderStaleBanner();
  renderContent();
}

function renderContent() {
  if (!state.payload) return;
  if (state.payload.portfolio_benchmark) {
    renderKpis();
  }
  scheduleActiveViewRender(activeViewId());
}

function markAppReady() {
  document.body.classList.remove("app-booting");
}

function activeViewId() {
  return document.querySelector(".view.active")?.id || viewFromHash() || "dashboard";
}

function renderActiveView(viewId = activeViewId()) {
  if (!canRenderView(viewId)) return;
  resetEvidenceRecords();
  if (isPremiumLockedView(viewId)) {
    renderPremiumLockedView(viewId);
    markAppReady();
    return;
  }
  if (PREMIUM_VIEWS[viewId] && window.ThelmaAuth?.hasPremiumAccess?.()) {
    restorePremiumViewTemplate(viewId);
  }
  if (isFlowView(viewId) && window.ThelmaAuth?.hasPremiumAccess?.() && !hasHydratedPremiumData(viewId)) {
    ensureFlowData({ silent: false }).then(() => {
      restorePremiumViewTemplate(viewId);
      scheduleActiveViewRender(viewId);
    }).catch((error) => {
      renderPremiumDataError(viewId, error.message || "Flow data failed to load.");
    });
    markAppReady();
    return;
  }
  if (PREMIUM_VIEWS[viewId] && window.ThelmaAuth?.hasPremiumAccess?.() && !hasHydratedPremiumData(viewId)) {
    const premiumLoad$ = ensureDemoProData(viewId, { silent: false }).then(() => ensureViewData(viewId, { silent: false }));
    premiumLoad$.then(() => {
      if (hasHydratedPremiumData(viewId)) {
        restorePremiumViewTemplate(viewId);
        scheduleActiveViewRender(viewId);
        return;
      }
      renderPremiumDataError(viewId, `${PREMIUM_VIEWS[viewId]?.label || "Premium data"} is temporarily unavailable. Retry.`);
    }).catch((error) => {
      renderPremiumDataError(viewId, error.message || "Premium data failed to load.");
    });
    markAppReady();
    return;
  }
  const renderers = {
    dashboard: renderDashboard,
    moves: renderMoves,
    research: renderResearch,
    earnings: renderEarnings,
    managers: renderManagers,
    insiders: renderInsiders,
    macro: renderMacro,
    quant: renderQuant,
    "commodity-cycle": renderCommodityCycle,
    news: renderNews,
    flow: renderFlow,
    "flow-portfolio": renderFlowPortfolio,
    market: renderMarketOverview,
    method: renderMethodology,
    audit: renderAudit,
    calendar: renderCalendar,
    engine: renderEngine,
    "risk-model": renderRiskModel,
    "model-targets": renderModelTargets,
    "research-alpha": renderResearchAlpha,
  };
  if (viewId === "dashboard") {
    renderDashboard();
    renderPortfolioContext();
    markAppReady();
    return;
  }
  (renderers[viewId] || renderDashboard)();
  markAppReady();
}

function renderPremiumDataLoading(viewId) {
  const view = document.getElementById(viewId);
  const feature = PREMIUM_VIEWS[viewId];
  if (!view) return;
  view.innerHTML = `
    <section class="empty-state premium-data-loading">
      <strong>Loading ${escapeHtml(feature?.label || "Pro data")}...</strong>
      <span>Preparing your Pro view.</span>
    </section>
  `;
}

function renderPremiumDataError(viewId, message) {
  const view = document.getElementById(viewId);
  const feature = PREMIUM_VIEWS[viewId];
  if (!view) return;
  view.innerHTML = `
    <section class="empty-state premium-data-loading">
      <strong>${escapeHtml(feature?.label || "Pro data")} could not load.</strong>
      <span>${escapeHtml(message)}</span>
      <button type="button" class="premium-demo-login-button" data-retry-premium-view="${escapeAttribute(viewId)}">Retry</button>
    </section>
  `;
}

function renderPremiumLockedView(viewId) {
  const view = document.getElementById(viewId);
  const feature = PREMIUM_VIEWS[viewId];
  if (!view || !feature) return;
  rememberPremiumViewTemplate(viewId);
  view.innerHTML = `
    <section class="premium-lock-shell" aria-labelledby="${escapeAttribute(viewId)}PremiumTitle">
      <div class="premium-lock-stage">
        <div class="premium-preview" aria-hidden="true">
          <div class="premium-preview-toolbar">
            <span>Preview locked</span>
            <strong>${escapeHtml(feature.label)}</strong>
            <em>Demo data</em>
          </div>
          <div class="premium-preview-hero">
            <div>
              <strong>${escapeHtml(feature.label)}</strong>
              <span>Demo workspace / delayed public shell</span>
              <div class="premium-preview-pills">
                <i>12 symbols</i><i>4 signals</i><i>sample mode</i>
              </div>
            </div>
            <b>73</b>
          </div>
          <div class="premium-preview-metrics">
            <div><strong>17</strong><span>Signals</span><i></i></div>
            <div><strong>100</strong><span>Coverage</span><i></i></div>
            <div><strong>80</strong><span>Quality</span><i></i></div>
            <div><strong>88</strong><span>Timing</span><i></i></div>
          </div>
          <div class="premium-preview-grid">
            <div class="premium-preview-card">
              <strong>Top priority</strong>
              <span>Demo signal requires review before sizing.</span>
              <i></i>
            </div>
            <div class="premium-preview-card">
              <strong>Risk marker</strong>
              <span>Sample catalyst window and exposure cap.</span>
              <i></i>
            </div>
          </div>
          <div class="premium-preview-table">
            <div><b>Symbol</b><b>Signal</b><b>Status</b><b>Weight</b></div>
            <div><span>AAAA</span><span>Demo flow</span><span>Locked</span><span>0.0%</span></div>
            <div><span>BBBB</span><span>Demo filing</span><span>Locked</span><span>0.0%</span></div>
            <div><span>CCCC</span><span>Demo catalyst</span><span>Locked</span><span>0.0%</span></div>
          </div>
        </div>

        <div class="premium-lock-modal">
          <div class="premium-lock-label">
            <span class="premium-lock-icon" aria-hidden="true"></span>
            <span>PRO ACCESS REQUIRED</span>
          </div>
          <h2 id="${escapeAttribute(viewId)}PremiumTitle">${escapeHtml(feature.label)} is behind THELMA Pro.</h2>
          <p>DUE TO DATA LICENSING AND SIGNAL-ABUSE PREVENTION, FULL ${escapeHtml(feature.label).toUpperCase()} CONTEXT IS FOR PRO USERS ONLY.</p>
          <div class="premium-lock-list">
            ${feature.bullets.map((item) => `<span>${escapeHtml(item)}</span>`).join("")}
          </div>
          <a class="premium-lock-button" href="mailto:info@gestionvelora.com?subject=THELMA%20Pro%20access">
            Request Pro Access
            <span aria-hidden="true">-&gt;</span>
          </a>
          <button class="premium-demo-login-button demo-login-button" type="button" data-demo-login="true">
            I already have Pro access
          </button>
        </div>
      </div>

      <aside class="premium-offer-card" aria-label="THELMA Pro offer">
        <span class="premium-offer-kicker">THELMA PRO</span>
        <p class="premium-offer-copy">Unlock live premium intelligence across flow, managers, earnings, quant, and commodity cycle workspaces.</p>
        <div class="premium-price-row">
          <strong>$149</strong>
          <span>/mo</span>
        </div>
        <span class="premium-price-note">Early access pricing. Cancel anytime.</span>
        <a class="premium-offer-button" href="mailto:info@gestionvelora.com?subject=THELMA%20Pro%20access">
          Unlock Pro Access
          <span aria-hidden="true">-&gt;</span>
        </a>
        <button class="premium-demo-login-button demo-login-button" type="button" data-demo-login="true">
          I already have Pro access
        </button>
        <div class="premium-benefits">
          <span>Live Flow Intelligence</span>
          <span>Flow Portfolio comparison</span>
          <span>13F manager filings</span>
          <span>Earnings intelligence</span>
          <span>Quant Analysis</span>
          <span>Commodity Cycle</span>
        </div>
      </aside>
    </section>
  `;
  window.ThelmaAuth?.decorate?.();
}

function updateRefreshStatus() {
  const element = document.getElementById("refreshStatus");
  if (!element) return;
  if (state.refreshError) {
    element.textContent = `Refresh failed: ${state.refreshError}`;
    element.classList.add("refresh-error");
    return;
  }
  element.classList.remove("refresh-error");
  const freshness = payloadFreshness(state.payload);
  const builtAt = freshness.builtAt || state.payload?.site?.built_at;
  const loaded = state.loadedAt ? timeOnly(state.loadedAt) : "loading";
  const status = freshness.status ? `${labelize(freshness.status)} · ${labelize(freshness.confidence || "unknown")} confidence` : "";
  element.textContent = builtAt
    ? `${status ? `${status} | ` : ""}Built ${dateTimeShort(builtAt)} | loaded ${loaded}`
    : `Loaded ${loaded}`;
}

function renderStaleBanner() {
  const banner = document.getElementById("staleBanner");
  if (!banner) return;
  const freshness = payloadFreshness(state.payload);
  const benchmark = state.payload?.portfolio_benchmark || {};
  const priceCov = Number(benchmark.primary_price_coverage_pct ?? benchmark.price_coverage_pct ?? 0);
  const flow = state.payload?.institutional_flow || {};
  const flowVol = Number(flow.market_summary?.total_volume || 0);
  const loadIssues = [];
  (freshness.missingInputs || []).slice(0, 3).forEach((row) => {
    const source = labelize(row.source || "source");
    loadIssues.push(`${source} is using cached or limited data`);
  });
  if (priceCov <= 0) {
    loadIssues.push("market price coverage is limited");
  }
  if (flow.status === "error" || (flow.status === "ok" && flowVol <= 0)) {
    loadIssues.push("flow data is limited");
  }
  if (!freshness.isStale && freshness.status === "ok" && !loadIssues.length) {
    banner.hidden = true;
    banner.textContent = "";
    return;
  }
  banner.hidden = false;
  const parts = [];
  if (freshness.isStale) {
    parts.push("Some data may be behind the latest refresh.");
  } else if (freshness.status && freshness.status !== "ok") {
    parts.push("Some feeds are still refreshing.");
  }
  if (loadIssues.length) {
    parts.push([...new Set(loadIssues)].join("; ") + ".");
  }
  parts.push("The dashboard is using the latest available cached snapshot.");
  banner.textContent = parts.join(" ");
}

function payloadFreshness(payload) {
  const contract = payload?.freshness;
  if (contract && typeof contract === "object") {
    const status = String(contract.status || "failed").toLowerCase();
    return {
      status,
      confidence: contract.confidence || "low",
      isStale: status === "stale" || status === "failed",
      reason: publicFreshnessReason(contract.summary || status, status),
      builtAt: contract.built_at,
      missingInputs: Array.isArray(contract.missing_inputs) ? contract.missing_inputs : [],
      actionability: contract.actionability || "verify_before_action",
    };
  }
  const site = payload?.site || {};
  const status = site.stale_status || {};
  const maxAgeHours = Number(status.max_age_hours || (site.last_run_kind === "weekly" ? 192 : 20));
  const builtAt = Date.parse(site.built_at || "");
  if (!builtAt) return { status: "failed", confidence: "low", isStale: true, reason: "missing build timestamp" };
  const ageHours = (Date.now() - builtAt) / 36e5;
  if (status.is_stale_at_build) return { status: "stale", confidence: "medium", isStale: true, reason: "build marked stale", builtAt: site.built_at };
  if (ageHours > maxAgeHours) {
    return { status: "stale", confidence: "medium", isStale: true, reason: `last build is ${number.format(ageHours)} hours old`, builtAt: site.built_at };
  }
  return { status: "ok", confidence: "high", isStale: false, reason: "fresh", builtAt: site.built_at };
}

function publicFreshnessReason(reason, status = "") {
  const text = String(reason || "").trim();
  if (!text) return status && status !== "ok" ? "Some data feeds are still refreshing." : "Fresh.";
  if (/urlopen|errno|nodename|servname|traceback|run \.\/scripts|alpha vantage refresh limited/i.test(text)) {
    return status === "partial"
      ? "Some external feeds are using cached or limited data."
      : "Some data feeds are still refreshing.";
  }
  return text.length > 140 ? `${text.slice(0, 137)}...` : text;
}

function displayStrategyName(name) {
  if (name === MARKET_GW_STRATEGY) return CURRENT_PORTFOLIO_LABEL;
  if (name === MARKET_PORTFOLIO_II_STRATEGY) return CURRENT_PORTFOLIO_II_LABEL;
  return name || "";
}

function marketOverviewPortfolioNames(block) {
  const rawNames = block.portfolio_names || Object.keys(block.strategies || {});
  const names = [];
  const seen = new Set();
  const hasStrategy = (name) =>
    name === "Best Performing" ? Boolean(block.best_performing_strategy) : Boolean(block.strategies?.[name]);
  const add = (name) => {
    if (!name || seen.has(name) || !hasStrategy(name)) return;
    seen.add(name);
    names.push(name);
  };
  add(MARKET_GW_STRATEGY);
  add(MARKET_PORTFOLIO_II_STRATEGY);
  add(MARKET_FLOW_STRATEGY);
  rawNames.forEach(add);
  add("Best Performing");
  return names;
}

function cleanGwCopy(value = "") {
  return String(value || "")
    .replaceAll("Geoffrey Woo Portfolio", CURRENT_PORTFOLIO_LABEL)
    .replaceAll("Geoffrey Woo portfolio", "current portfolio")
    .replaceAll("GW Portfolio", CURRENT_PORTFOLIO_LABEL)
    .replaceAll("GW portfolio", "current portfolio")
    .replaceAll("GW weights", "current weights")
    .replaceAll("GW weight", "current weight")
    .replaceAll("GW book", "current book")
    .replaceAll("GW", "current portfolio");
}

function renderKpis() {
  const payload = state.payload;
  const radar = payload.manager_radar || {};
  const macro = payload.macro || {};
  const portfolio = payload.portfolio || {};
  const benchmark = payload.portfolio_benchmark || {};
  const portfolioName = cleanGwCopy(portfolio.display_name || CURRENT_PORTFOLIO_LABEL);
  const primaryLabel = benchmark.primary_label || "3M";
  const primaryReturn = benchmark.primary_portfolio_return ?? benchmark.portfolio_return_5d;
  const returnStack = timeAdjustedReturnDetail(benchmark);
  const medianPeer = (benchmark.benchmarks || []).find((row) => aiThesisCoreBenchmarkNames.has(row.name))
    || (benchmark.benchmarks || []).find((row) => row.name === "Focus-manager median proxy");
  const nasdaq = (benchmark.benchmarks || []).find((row) => row.name === "Nasdaq 100");
  const actions = benchmark.action_queue || [];
  const kpis = [
    {
      label: `${portfolioName} ${primaryLabel} return proxy`,
      value: formatPct(primaryReturn),
      detail: returnStack || `Current weights priced for ${formatPlainPct(benchmark.primary_price_coverage_pct ?? benchmark.price_coverage_pct)} of the portfolio`,
    },
    {
      label: "Active vs Nasdaq 100",
      value: nasdaq ? formatPp(nasdaq.portfolio_vs_benchmark) : "n/a",
      detail: nasdaq ? `QQQ 5D return ${formatPct(nasdaq.return_5d)}` : "Benchmark unavailable",
    },
    {
      label: medianPeer && aiThesisCoreBenchmarkNames.has(medianPeer.name) ? "Active vs AI Thesis Core" : "Active vs focus peers",
      value: medianPeer ? formatPp(medianPeer.portfolio_vs_benchmark) : "n/a",
      detail: medianPeer ? `Peer median 13F proxy ${formatPct(medianPeer.return_5d)}` : "13F proxy unavailable",
    },
    {
      label: "Today's trades",
      value: String(actions.length || 0),
      detail: actions[0] ? `Top trade: ${actions[0].symbol} ${displayActionText(actions[0].action)}` : "No urgent portfolio-weight changes",
    },
    {
      label: "Macro risk gate",
      value: macro.regime || "Mixed",
      detail: scoreDetail(macro.scores),
    },
  ];
  document.getElementById("kpiGrid").innerHTML = kpis.map(kpiTemplate).join("");
}

function scoreDetail(scores = {}) {
  const ai = formatPct(scores.ai_momentum);
  const risk = formatPct(scores.risk_momentum);
  return `AI ${ai}, risk ${risk}`;
}

function timeAdjustedReturnDetail(benchmark) {
  const windows = ["3M", "YTD", "1Y"]
    .map((label) => {
      const row = benchmarkReturnWindow(benchmark, label);
      return row ? `${row.label || label} ${formatPct(row.portfolio_return)}` : "";
    })
    .filter(Boolean);
  return windows.length ? `${windows.join("; ")}. Current-weight proxy.` : "";
}

function benchmarkReturnWindow(benchmark, label) {
  const target = String(label || "").toLowerCase();
  return (benchmark.horizon_returns || []).find((row) => (
    String(row.label || "").toLowerCase() === target || String(row.key || "").toLowerCase() === target
  ));
}

function kpiTemplate(item) {
  const labelHtml = item.labelHtml || escapeHtml(item.label);
  const detailHtml = item.detailHtml || escapeHtml(item.detail || "");
  return `
    <article class="kpi">
      <span>${labelHtml}</span>
      <strong>${escapeHtml(item.value)}</strong>
      <small>${detailHtml}</small>
    </article>
  `;
}

function infoButtonTemplate(title, body) {
  return `
    <button class="info-button" type="button" aria-label="${escapeAttribute(`More info: ${title}`)}" data-info-title="${escapeAttribute(title)}" data-info-body="${escapeAttribute(body)}">
      <span aria-hidden="true">?</span>
    </button>
  `;
}

function infoLabelTemplate(label, title, body) {
  return `<span class="label-with-info">${escapeHtml(label)} ${infoButtonTemplate(title, body)}</span>`;
}

function renderDashboard() {
  const benchmark = state.payload.portfolio_benchmark || {};
  const actions = filterItems(benchmark.action_queue || []);
  const gaps = filterItems(benchmark.exposure_gaps || []);
  const studies = filterItems(benchmark.study_queue || []);
  const benchmarkRows = filterItems(benchmark.benchmarks || []);
  const horizons = benchmark.horizon_returns || [];
  const macro = state.payload.macro || {};
  const actionCount = document.getElementById("actionCount");
  const blotterCount = document.getElementById("blotterCount");
  const benchmarkHorizon = document.getElementById("benchmarkHorizon");
  const blotterActions = selectBlotterActions(actions);
  if (actionCount) actionCount.textContent = `${actions.length} trades`;
  if (blotterCount) blotterCount.textContent = `${blotterActions.length} positions`;
  if (benchmarkHorizon) benchmarkHorizon.textContent = timeAdjustedReturnDetail(benchmark) || `${benchmark.primary_label || "3M"} current-weight horizon`;
  renderInvestorBrief(actions, benchmark, macro);
  renderDashboardHero(actions, benchmark, macro);
  renderCarverBrief();
  const decisionStack = document.getElementById("decisionStack");
  if (decisionStack) {
    decisionStack.innerHTML = decisionStackTemplate(benchmark, actions, macro);
  }
  renderActionCockpit(blotterActions);
  renderCarver();
  document.getElementById("horizonList").innerHTML =
    horizons.length === 0 ? empty("No return windows in this public snapshot.") : horizons.map(horizonTemplate).join("");
  const returnCurve = document.getElementById("returnCurve");
  if (returnCurve) {
    returnCurve.innerHTML = returnCurveTemplate(horizons);
  }
  document.getElementById("benchmarkList").innerHTML =
    benchmarkRows.length === 0 ? empty("No benchmark comparison in this public snapshot.") : benchmarkRows.slice(0, 7).map(benchmarkTemplate).join("");
  document.getElementById("portfolioActionList").innerHTML =
    actions.length === 0 ? empty("No add/trim trades match this search.") : actions.slice(0, 7).map(actionTemplate).join("");
  const attribution = document.getElementById("attributionWaterfall");
  if (attribution) {
    attribution.innerHTML = attributionWaterfallTemplate(benchmark);
  }
  const peerGap = document.getElementById("peerGapChart");
  if (peerGap) {
    peerGap.innerHTML = peerGapTemplate(actions.length ? actions : gaps);
  }
  document.getElementById("exposureGapList").innerHTML =
    gaps.length === 0 ? empty("No underweight or overweight gaps match this search.") : gaps.slice(0, 7).map(exposureGapTemplate).join("");
  document.getElementById("studyList").innerHTML =
    studies.length === 0 ? empty("No underwriting questions match this search.") : studies.slice(0, 8).map(studyTemplate).join("");
  renderDataHealth();
  renderRiskControls(actions);
}

function renderDashboardHero(actions, benchmark, macro) {
  const heroDeck = document.getElementById("heroDeck");
  const heroMeta = document.getElementById("heroMeta");
  const dashboardDeck = document.getElementById("dashboardDeck");
  const dashboardFlowMeter = document.getElementById("dashboardFlowMeter");
  const dashboardHeroStats = document.getElementById("dashboardHeroStats");
  const primary = actions[0] || {};
  const peer = preferredBenchmark(benchmark.benchmarks || []);
  const horizons = benchmark.horizon_returns || [];
  const threeMonth = benchmarkReturnWindow(benchmark, "3M") || horizons[0] || null;
  const activeTrades = actions.filter((row) => Math.abs(Number(row.recommended_delta_weight || 0)) >= 0.0005);
  const primaryText = primary.symbol
    ? `${primary.symbol} ${actionSizeLabel(Number(primary.recommended_delta_weight || 0))}`
    : "No active add or trim";
  const evidenceText = primary.symbol
    ? `${primary.signal_family_count || 0} signal families and ${primary.manager_count || 0} managers behind the lead trade`
    : "No ranked trade crossed the sizing threshold in this snapshot.";
  const deck = primary.symbol
    ? `${primaryText} leads the book right now. Macro sits in ${macro.regime || "a mixed"} regime, while the current proxy tape is ${threeMonth ? formatPct(threeMonth.portfolio_return) : "n/a"} over ${threeMonth?.label || "the visible window"}.`
    : `No add or trim clears the current thresholds. Macro sits in ${macro.regime || "a mixed"} regime, and Trade OS is serving a monitoring snapshot rather than a fresh sizing push.`;

  if (heroDeck) heroDeck.textContent = deck;
  if (dashboardDeck) {
    dashboardDeck.textContent = primary.symbol
      ? `${displayActionText(primary.action) || "Manual review required."} ${evidenceText}`
      : "Use the cards below to decide whether the tape warrants patience, research work, or a manual override.";
  }
  if (dashboardFlowMeter) {
    dashboardFlowMeter.innerHTML = dashboardFlowMeterTemplate(state.payload.institutional_flow || {});
  }
  if (heroMeta) {
    heroMeta.innerHTML = [
      heroPillTemplate("Snapshot", `${state.payload.as_of || "Latest"} · ${macro.regime || "Mixed"}`),
      heroPillTemplate("Lead trade", primaryText),
      heroPillTemplate("Peer spread", peer ? `${peer.name} ${formatPp(peer.portfolio_vs_benchmark)}` : "Peer proxy unavailable"),
    ].join("");
  }
  if (dashboardHeroStats) {
    dashboardHeroStats.innerHTML = [
      briefStatTemplate("Primary trade", primaryText, primary.symbol ? evidenceText : "Thresholds, caps, and blockers still apply."),
      briefStatTemplate("3M proxy", threeMonth ? formatPct(threeMonth.portfolio_return) : "n/a", threeMonth ? `${formatPlainPct(threeMonth.price_coverage_pct)} priced · current-weight proxy` : "Return window unavailable"),
      briefStatTemplate("Active trades", String(activeTrades.length), activeTrades.length ? `${actions.length} total queue items in approval flow` : "Nothing currently forces a rebalance."),
      briefStatTemplate("Macro gate", macro.regime || "Mixed", scoreDetail(macro.scores || {})),
    ].join("");
  }
}

function renderBriefSnapshot(brief) {
  if (!brief) return;
  const macro = brief.macro || {};
  const stack = brief.decision_stack || {};
  const primary = stack.lead_trade || {};
  const horizons = stack.horizon_returns || [];
  const benchmarks = stack.benchmarks || [];
  const peer = preferredBenchmark(benchmarks || []);
  const threeMonth = benchmarkReturnWindow({ horizon_returns: horizons }, "3M") || horizons[0] || null;
  const primaryText = primary.symbol
    ? `${primary.symbol} ${actionSizeLabel(Number(primary.recommended_delta_weight || 0))}`
    : "No active add or trim";
  const evidenceText = primary.symbol
    ? `${primary.signal_family_count || 0} signal families and ${primary.manager_count || 0} managers behind the lead trade`
    : "No ranked trade crossed the sizing threshold in this snapshot.";
  const heroDeck = document.getElementById("heroDeck");
  const heroMeta = document.getElementById("heroMeta");
  const dashboardDeck = document.getElementById("dashboardDeck");
  const dashboardFlowMeter = document.getElementById("dashboardFlowMeter");
  const dashboardHeroStats = document.getElementById("dashboardHeroStats");
  const regimeBadge = document.getElementById("regimeBadge");
  const reportDate = document.getElementById("reportDate");
  if (regimeBadge) regimeBadge.textContent = macro.regime || "Mixed macro tape";
  if (reportDate) {
    const runKind = brief.site?.last_run_kind || brief.session || "report";
    reportDate.textContent = `${labelize(runKind)} report ${brief.as_of || ""}`;
  }
  if (heroDeck) {
    heroDeck.textContent = primary.symbol
      ? `${primaryText} leads the book right now. Macro sits in ${macro.regime || "a mixed"} regime, while the current proxy tape is ${threeMonth ? formatPct(threeMonth.portfolio_return) : "n/a"} over ${threeMonth?.label || "the visible window"}.`
      : `No add or trim clears the current thresholds. Macro sits in ${macro.regime || "a mixed"} regime, and Trade OS is serving a monitoring snapshot rather than a fresh sizing push.`;
  }
  if (dashboardDeck) {
    dashboardDeck.textContent = primary.symbol
      ? `${displayActionText(primary.action) || "Manual review required."} ${evidenceText}`
      : "Use the cards below to decide whether the tape warrants patience, research work, or a manual override.";
  }
  if (dashboardFlowMeter) {
    dashboardFlowMeter.innerHTML = dashboardFlowMeterFromBriefTemplate(brief.flow_meter || {});
  }
  if (heroMeta) {
    heroMeta.innerHTML = [
      heroPillTemplate("Snapshot", `${brief.as_of || "Latest"} · ${macro.regime || "Mixed"}`),
      heroPillTemplate("Lead trade", primaryText),
      heroPillTemplate("Peer spread", peer ? `${peer.name} ${formatPp(peer.portfolio_vs_benchmark)}` : "Peer proxy unavailable"),
    ].join("");
  }
  if (dashboardHeroStats) {
    dashboardHeroStats.innerHTML = [
      briefStatTemplate("Primary trade", primaryText, primary.symbol ? evidenceText : "Thresholds, caps, and blockers still apply."),
      briefStatTemplate("3M proxy", threeMonth ? formatPct(threeMonth.portfolio_return) : "n/a", threeMonth ? `${formatPlainPct(threeMonth.price_coverage_pct)} priced · current-weight proxy` : "Return window unavailable"),
      briefStatTemplate("Active trades", String(stack.active_trade_count ?? 0), stack.action_count ? `${stack.action_count} total queue items in approval flow` : "Nothing currently forces a rebalance."),
      briefStatTemplate("Macro gate", macro.regime || "Mixed", scoreDetail(macro.scores || {})),
    ].join("");
  }
}

function dashboardFlowMeterFromBriefTemplate(meter) {
  const raw = meter.raw || {};
  const adjusted = meter.adjusted || {};
  const band = meter.band || {};
  if (raw.buy_pct == null && adjusted.buy_pct == null) {
    return `<p class="decision-flow-empty">Flow totals unavailable in this snapshot.</p>`;
  }
  return `
    ${dashboardFlowMeterRowTemplate({
      label: "Total flow signal",
      signal: raw.signal || flowSignalLabelFromPct(raw.buy_pct),
      buyPct: raw.buy_pct,
      detail: [
        ["Buy", `${Number(raw.buy_pct || 0).toFixed(1)}%`],
        ["Sell", `${Number(raw.sell_pct ?? (100 - Number(raw.buy_pct || 0))).toFixed(1)}%`],
        ["Net", compactNumber.format(Number(raw.net || 0))],
      ],
    })}
    ${dashboardFlowMeterRowTemplate({
      label: "Investor-wise flow signal",
      signal: adjusted.signal || flowSignalLabelFromPct(adjusted.buy_pct),
      buyPct: adjusted.buy_pct,
      detail: [
        ["Adjusted", `${Number(adjusted.buy_pct || 0).toFixed(1)}% buy`],
        ["Market", `${Number(raw.buy_pct || 0).toFixed(1)}% buy`],
        ["Stock bands", `${Number(band.buy_pct || 0).toFixed(1)}% buy`],
      ],
    })}
  `;
}

function dashboardFlowMeterTemplate(flow) {
  const market = flow.market_summary || {};
  const buy = Number(market.investor_buying_proxy || 0);
  const sell = Number(market.investor_selling_proxy || 0);
  const total = buy + sell;
  const dpi = Number(market.dpi_share_pct ?? market.dix_like_ratio_pct);
  const rawBuyPct = total > 0 ? (buy / total) * 100 : (Number.isFinite(dpi) ? dpi : 50);
  const bandRows = collectFlowDecisionRows(flow);
  const bandStats = computeFlowBandPressureStats(bandRows);
  const bandTotal = bandStats.buy.total + bandStats.sell.total;
  const bandBuyPct = bandTotal > 0 ? (bandStats.buy.total / bandTotal) * 100 : rawBuyPct;
  const blendedBuyPct = (rawBuyPct * 0.6) + (bandBuyPct * 0.4);
  const net = Number(market.net_buying_proxy || buy - sell || 0);
  if (!total && !Number.isFinite(dpi)) {
    return `<p class="decision-flow-empty">Flow totals unavailable in this snapshot.</p>`;
  }
  return `
    ${dashboardFlowMeterRowTemplate({
      label: "Total flow signal",
      signal: market.signal_squeeze_metrics || market.signal || flowSignalLabelFromPct(rawBuyPct),
      buyPct: rawBuyPct,
      detail: [
        ["Buy", `${rawBuyPct.toFixed(1)}%`],
        ["Sell", `${(100 - rawBuyPct).toFixed(1)}%`],
        ["Net", compactNumber.format(net)],
      ],
    })}
    ${dashboardFlowMeterRowTemplate({
      label: "Investor-wise flow signal",
      signal: flowSignalLabelFromPct(blendedBuyPct),
      buyPct: blendedBuyPct,
      detail: [
        ["Adjusted", `${blendedBuyPct.toFixed(1)}% buy`],
        ["Market", `${rawBuyPct.toFixed(1)}% buy`],
        ["Stock bands", `${bandBuyPct.toFixed(1)}% buy`],
      ],
    })}
  `;
}

function flowSignalLabelFromPct(value) {
  const pct = Number(value);
  if (!Number.isFinite(pct)) return "Mixed";
  if (pct >= 55) return "Buy tilt";
  if (pct <= 45) return "Sell tilt";
  return "Mixed";
}

function dashboardFlowMeterRowTemplate({ label, signal, buyPct, detail }) {
  const clampedBuy = Math.max(0, Math.min(100, Number(buyPct) || 0));
  const sellPct = Math.max(0, Math.min(100, 100 - clampedBuy));
  const signalClass = clampedBuy >= 55 ? "positive" : clampedBuy <= 45 ? "negative" : "";
  return `
    <section class="decision-flow-row">
      <div class="decision-flow-head">
        <span>${escapeHtml(label)}</span>
        <strong class="${signalClass}">${escapeHtml(signal || "Mixed")}</strong>
      </div>
      <div class="decision-flow-track" role="img" aria-label="${escapeAttribute(label)} buy ${clampedBuy.toFixed(1)} percent, sell ${sellPct.toFixed(1)} percent">
        <span class="decision-flow-buy" style="width:${clampedBuy.toFixed(2)}%"></span>
        <span class="decision-flow-sell" style="width:${sellPct.toFixed(2)}%"></span>
      </div>
      <div class="decision-flow-labels">
        ${(detail || []).map(([key, value]) => `<span><strong>${escapeHtml(key)}</strong> ${escapeHtml(value)}</span>`).join("")}
      </div>
    </section>
  `;
}

function heroPillTemplate(label, value) {
  return `<span class="hero-pill"><strong>${escapeHtml(label)}</strong>${escapeHtml(value)}</span>`;
}

function briefStatTemplate(label, value, detail) {
  return `
    <article class="brief-stat">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
      <small>${escapeHtml(detail || "")}</small>
    </article>
  `;
}

function renderInvestorBrief(actions, benchmark, macro) {
  const meta = document.getElementById("investorBriefMeta");
  const list = document.getElementById("investorBriefList");
  if (!list) return;
  const modelTargets = modelTargetsBlock();
  const targetRows = modelTargets.rows || [];
  const severityCounts = modelTargets.constraint_severity_counts || {};
  const activeTrades = actions.filter((row) => Math.abs(Number(row.recommended_delta_weight || 0)) >= 0.0005);
  const primary = activeTrades[0] || actions[0] || {};
  const primaryTarget = primary.symbol ? modelTargetForSymbol(primary.symbol) : null;
  const largestFloorRisk = targetRows
    .filter((row) => Number(row.current_weight || 0) > 0 && row.investor_risk?.portfolio_impact_to_floor_pct != null)
    .sort((a, b) => Number(a.investor_risk.portfolio_impact_to_floor_pct || 0) - Number(b.investor_risk.portfolio_impact_to_floor_pct || 0))[0];
  const hardStops = Number(severityCounts.hard_stop || 0);
  const sizeCaps = Number(severityCounts.size_cap || 0);
  const reviewRequired = Number(severityCounts.review_required || 0);
  const peer = preferredBenchmark(benchmark.benchmarks || []);
  const dataHealth = state.payload?.data_health || {};
  const sourceStatuses = dataHealth.sources || [];
  const okSources = sourceStatuses.filter((row) => String(row.status || "").toLowerCase() === "ok").length;
  const riskModel = state.payload?.risk_model || {};
  const topBreach = (riskModel.portfolio?.limit_breaches || [])[0];
  const topFactor = (riskModel.portfolio?.factor_exposures || [])[0];
  const cards = [];

  if (primary.symbol) {
    const delta = Number(primary.recommended_delta_weight || 0);
    const actionWord = delta < 0 ? "Trim" : delta > 0 ? "Add" : "Hold";
    cards.push({
      tone: delta < 0 ? "warning" : delta > 0 ? "constructive" : "neutral",
      label: "Consider",
      headline: `${primary.symbol}`,
      metric: delta ? `${actionWord} ${formatAbsWeight(delta)}` : `Hold ${formatWeight(primary.portfolio_weight)}`,
      summary: displayActionText(primary.action) || primary.why || "Top ranked trade from the current action queue.",
      watch: primaryTarget?.investor_risk?.why_not_larger || "Recheck if the model target or constraint severity changes.",
      info: {
        title: "Lead idea",
        body: "This is the highest-priority add, trim, or hold from the current action queue after signal ranking and portfolio limits.",
      },
    });
  }

  cards.push({
    tone: hardStops ? "danger" : sizeCaps ? "warning" : "neutral",
    label: "Constraints",
    headline: `${hardStops} hard stops, ${sizeCaps} caps, ${reviewRequired} reviews`,
    metric: hardStops ? `${hardStops} blockers` : sizeCaps ? `${sizeCaps} limits` : `${reviewRequired} reviews`,
    summary: "These are the current trade blockers or limits the model wants you to respect before sizing.",
    watch: "Prioritize hard stops first; size caps can clear without a full thesis reset.",
    info: {
      title: "Constraint Heat",
      body: "Hard stops are direct blockers. Size caps limit position size. Reviews mean the system wants a human check before acting.",
    },
  });

  if (topBreach || topFactor) {
    cards.push({
      tone: topBreach?.severity === "hard_stop" ? "danger" : "warning",
      label: "Factor Risk",
      headline: topBreach ? `${labelize(topBreach.factor)} outside budget` : `${topFactor.label || labelize(topFactor.factor)} dominates risk`,
      metric: topFactor?.exposure != null ? `${number.format(topFactor.exposure)} exposure` : "Over budget",
      summary: topBreach?.note || `The portfolio is leaning heavily into ${topFactor?.label || "this factor"} right now.`,
      watch: "A trade is less attractive if it only increases a crowded factor instead of stock-specific alpha.",
      info: {
        title: "Hidden factor bet",
        body: "This flags cases where a stock idea may secretly add more theme, sector, or style exposure than stock-specific upside.",
      },
    });
  }

  if (largestFloorRisk) {
    const risk = largestFloorRisk.investor_risk || {};
    cards.push({
      tone: "risk",
      label: "Downside Check",
      headline: `${largestFloorRisk.symbol} downside to floor`,
      metric: `${formatPp(risk.portfolio_impact_to_floor_pct)} hit`,
      summary: floorCeilingCompact(largestFloorRisk.price_structure) || "Floor/ceiling structure is available for this holding.",
      watch: "If price closes below the floor, treat the regime as broken and revisit size.",
      info: {
        title: "Floor risk",
        body: "Floor impact estimates how much the whole portfolio would be hurt if this holding fell back to its modeled support floor.",
      },
    });
  }

  cards.push({
    tone: "data",
    label: "Snapshot",
    headline: macro.regime || "Mixed macro tape",
    metric: `${okSources}/${sourceStatuses.length || okSources} sources`,
    summary: peer ? `Current return spread is ${formatPp(peer.portfolio_vs_benchmark)} versus ${peer.name}. This is a proxy comparison, not account P&L.` : "Targets use research-alpha, Carver sizing, quant, 13F, and portfolio context.",
    watch: dataHealth.weak_source_count ? "Refresh weak sources before acting." : "Still confirm price, liquidity, and taxes before any manual trade.",
    info: {
      title: "Provenance",
      body: "This tells you whether the source feeds loaded cleanly and which benchmark or market regime context the snapshot is using. The return spread compares this portfolio's proxy return with the selected benchmark proxy.",
    },
  });

  if (meta) meta.textContent = `${cards.length} priorities · ${state.payload.as_of || "latest"} snapshot`;
  list.innerHTML = cards.slice(0, 5).map(investorBriefCardTemplate).join("");
}

function investorBriefCardTemplate(card) {
  return `
    <article class="investor-brief-card investor-brief-${escapeAttribute(card.tone || "neutral")}">
      <div class="investor-brief-card-head">
        <span class="investor-brief-label">${escapeHtml(card.label)}${card.info ? ` ${infoButtonTemplate(card.info.title, card.info.body)}` : ""}</span>
        ${card.metric ? `<strong class="investor-brief-metric">${escapeHtml(card.metric)}</strong>` : ""}
      </div>
      <h4 class="investor-brief-headline">${escapeHtml(card.headline || card.title || "")}</h4>
      <p class="investor-brief-summary">${escapeHtml(card.summary || card.body || "")}</p>
      <div class="investor-brief-foot">
        <span class="investor-brief-watch-label">Watch</span>
        <small>${escapeHtml(card.watch || card.wrong || "")}</small>
      </div>
    </article>
  `;
}

function decisionStackTemplate(benchmark, actions, macro) {
  const primary = actions[0] || {};
  const peer = preferredBenchmark(benchmark.benchmarks || []);
  const delta = Number(primary.recommended_delta_weight || 0);
  const confidence = primary.symbol
    ? Math.min(99, Math.round((Number(primary.signal_family_count || 0) * 17) + Math.min(Number(primary.priority || 0), 80) / 2))
    : 0;
  const actionText = primary.symbol ? decisionActionLabel(primary, delta) : "No weight change";
  return `
    <article class="decision-card decision-primary">
      <span>Primary trade</span>
      <strong class="${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(actionText)}</strong>
      <small>${escapeHtml(displayActionText(primary.action) || "No portfolio-weight changes triggered in this report.")}</small>
    </article>
    <article class="decision-card">
      <span>Peer spread</span>
      <strong class="${Number(peer?.portfolio_vs_benchmark || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(peer ? formatPp(peer.portfolio_vs_benchmark) : "n/a")}</strong>
      <small>${escapeHtml(peer ? `Portfolio return proxy vs ${peer.name}` : "Benchmark unavailable")}</small>
    </article>
    <article class="decision-card">
      <span>Macro risk gate</span>
      <strong>${escapeHtml(macro.regime || "Mixed")}</strong>
      <small>${escapeHtml(scoreDetail(macro.scores || {}))}</small>
    </article>
    <article class="decision-card">
      <span>Evidence confidence</span>
      <strong>${escapeHtml(confidence ? `${confidence}/100` : "n/a")}</strong>
      <small>${escapeHtml(primary.symbol ? `${primary.signal_family_count || 0} signal families, priority ${number.format(primary.priority || 0)}` : "No ranked trade")}</small>
    </article>
  `;
}

function decisionActionLabel(primary, delta) {
  if (delta > 0) return `${primary.symbol} Add ${formatAbsWeight(delta)}`;
  if (delta < 0) return `${primary.symbol} Trim ${formatAbsWeight(delta)}`;
  return `${primary.symbol} Hold`;
}

function actionSizeLabel(delta) {
  if (delta > 0) return `Add ${formatAbsWeight(delta)}`;
  if (delta < 0) return `Trim ${formatAbsWeight(delta)}`;
  return "Hold";
}

function preferredBenchmark(rows) {
  return rows.find((row) => aiThesisCoreBenchmarkNames.has(row.name))
    || rows.find((row) => row.name === "Nasdaq 100")
    || rows[0];
}

function returnCurveTemplate(horizons) {
  const rows = (horizons || []).filter((row) => row.portfolio_return != null && !Number.isNaN(Number(row.portfolio_return)));
  if (rows.length < 2) return empty("Not enough return windows to draw a curve yet.");
  const width = 680;
  const height = 280;
  const padLeft = 70;
  const padRight = 34;
  const padTop = 38;
  const padBottom = 54;
  const values = rows.map((row) => Number(row.portfolio_return));
  const rawMin = Math.min(0, ...values);
  const rawMax = Math.max(0, ...values);
  const rawSpan = Math.max(1, rawMax - rawMin);
  const min = Math.floor((rawMin - Math.max(rawSpan * 0.12, 6)) / 10) * 10;
  const max = Math.ceil((rawMax + Math.max(rawSpan * 0.12, 6)) / 10) * 10;
  const span = Math.max(1, max - min);
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;
  const xFor = (index) => rows.length === 1 ? padLeft + plotWidth / 2 : padLeft + (index / (rows.length - 1)) * plotWidth;
  const yFor = (value) => padTop + (1 - ((Number(value) - min) / span)) * plotHeight;
  const points = rows.map((row, index) => {
    const x = xFor(index);
    const y = yFor(row.portfolio_return);
    return { x, y, row };
  });
  const zeroY = yFor(0);
  const yTicks = [0, 0.5, 1].map((part) => min + span * part);
  const pointString = points.map((point) => `${point.x},${point.y}`).join(" ");
  const lastPoint = points[points.length - 1];
  return `
    <div class="return-chart" aria-label="Portfolio return curve">
      <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-hidden="true">
        <text x="${padLeft}" y="22" class="curve-axis-title">Return proxy</text>
        ${yTicks.map((tick) => {
          const y = yFor(tick);
          return `
            <g class="curve-y-tick">
              <line x1="${padLeft}" y1="${y}" x2="${width - padRight}" y2="${y}" class="curve-grid"></line>
              <text x="${padLeft - 10}" y="${y + 4}" text-anchor="end">${escapeHtml(formatPct(tick))}</text>
            </g>
          `;
        }).join("")}
        <line x1="${padLeft}" y1="${padTop}" x2="${padLeft}" y2="${height - padBottom}" class="curve-axis"></line>
        <line x1="${padLeft}" y1="${height - padBottom}" x2="${width - padRight}" y2="${height - padBottom}" class="curve-axis"></line>
        <line x1="${padLeft}" y1="${zeroY}" x2="${width - padRight}" y2="${zeroY}" class="curve-zero"></line>
        <polyline points="${pointString}" class="curve-line"></polyline>
        ${points.map((point) => `
          <g class="curve-point-group">
            <circle cx="${point.x}" cy="${point.y}" r="6" class="curve-point"></circle>
            <text x="${point.x}" y="${height - 16}" text-anchor="middle">${escapeHtml(point.row.label || point.row.key)}</text>
          </g>
        `).join("")}
        <circle cx="${lastPoint.x}" cy="${lastPoint.y}" r="13" class="curve-active-halo"></circle>
        <circle cx="${lastPoint.x}" cy="${lastPoint.y}" r="6" class="curve-point curve-point-active"></circle>
      </svg>
      <div class="curve-labels">
        ${rows.map((row) => `
          <span>
            <b>${escapeHtml(row.label || row.key)}</b>
            <em>${escapeHtml(formatPct(row.portfolio_return))}</em>
          </span>
        `).join("")}
      </div>
      <p class="curve-note">Current public weights repriced over each window. Share counts and account values stay private.</p>
    </div>
  `;
}

function horizonTemplate(row) {
  return `
    <article class="horizon-tile searchable" data-search="${searchAttribute(row)}">
      <span>${escapeHtml(row.label || row.key || "Window")}</span>
      <strong>${escapeHtml(formatPct(row.portfolio_return))}</strong>
      <small>${escapeHtml(formatPlainPct(row.price_coverage_pct))} priced | current-weight proxy</small>
    </article>
  `;
}

function benchmarkTemplate(row) {
  const active = Number(row.portfolio_vs_benchmark || row.active_vs_portfolio || 0);
  const activeClass = active >= 0 ? "positive" : "negative";
  return `
    <article class="benchmark-row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div>
          <strong>${escapeHtml(row.name || row.symbol || "Benchmark")}</strong>
          <p>${escapeHtml(row.symbol ? `${row.symbol} benchmark` : "benchmark proxy")}</p>
        </div>
        <div class="benchmark-numbers">
          <span>Return ${escapeHtml(formatPct(row.return_pct ?? row.return_5d))}</span>
          <strong class="${activeClass}">Spread ${escapeHtml(formatPp(active))}</strong>
        </div>
      </div>
    </article>
  `;
}

function actionTemplate(item) {
  const delta = Number(item.recommended_delta_weight || 0);
  const deltaClass = delta > 0 ? "positive" : delta < 0 ? "negative" : "";
  const targetRow = modelTargetForSymbol(item.symbol);
  const risk = targetRow?.investor_risk || {};
  const provenance = targetRow?.recommendation_provenance || {};
  const targetText = item.target_weight == null || item.target_weight === item.post_action_weight
    ? ""
    : ` | Target ${formatWeight(item.target_weight)}`;
  const timestamp = state.payload.as_of || state.payload.site?.built_at || "";
  const tradeLabel = item.trade_action ? labelize(item.trade_action).replace("Hold Hedge", "Hold") : "Trade";
  const sourceText = `${item.signal_family_count || 0} signals${item.manager_count ? `, ${item.manager_count} managers` : ""}`;
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(item.symbol)}</div>
        <div class="action-size">
          <strong class="${deltaClass}">${escapeHtml(actionSizeLabel(delta))}</strong>
          <span>After move ${escapeHtml(formatWeight(item.post_action_weight ?? item.portfolio_weight))}${escapeHtml(targetText)}</span>
        </div>
      </div>
      <p><strong>${escapeHtml(tradeLabel)}:</strong> ${escapeHtml(displayActionText(item.action) || "")}</p>
      <p>${escapeHtml(item.why || "")}</p>
      <div class="tags">
        <span class="tag">Current weight ${escapeHtml(formatWeight(item.portfolio_weight))}</span>
        <span class="tag">Target ${escapeHtml(formatWeight(item.target_weight ?? item.post_action_weight ?? item.portfolio_weight))}</span>
        <span class="tag">Peer avg ${escapeHtml(formatWeight(item.peer_avg_weight))}</span>
        <span class="tag">5D price ${escapeHtml(fiveDayPriceLabel(item, targetRow))}</span>
        <span class="tag">Return contribution ${escapeHtml(formatPp(item.contribution_pct))}</span>
        <span class="tag">Priority score ${escapeHtml(number.format(item.priority || 0))}</span>
        ${provenance.confidence_score != null ? `<span class="tag">Confidence ${escapeHtml(provenance.confidence_score)}/100</span>` : item.confidence ? `<span class="tag">Confidence ${escapeHtml(item.confidence)}/100</span>` : ""}
        <span class="tag">${escapeHtml(sourceText)}</span>
        ${provenance.sources?.length ? `<span class="tag">Sources ${escapeHtml(provenance.sources.map(labelize).join(" · "))}</span>` : ""}
        ${provenance.price_coverage ? `<span class="tag">Price ${escapeHtml(labelize(provenance.price_coverage))}</span>` : ""}
        ${provenance.model_version ? `<span class="tag">${escapeHtml(provenance.model_version)}</span>` : ""}
        ${risk.portfolio_impact_to_floor_pct != null ? `<span class="tag">Floor impact ${escapeHtml(formatPp(risk.portfolio_impact_to_floor_pct))}</span>` : ""}
        ${risk.why_not_larger ? `<span class="tag">Cap: ${escapeHtml(risk.why_not_larger)}</span>` : ""}
        ${timestamp ? `<span class="tag">As of ${escapeHtml(dateOnly(timestamp))}</span>` : ""}
        ${(item.risk_flags || []).slice(0, 3).map((flag) => `<span class="tag">${escapeHtml(labelize(flag))}</span>`).join("")}
      </div>
    </article>
  `;
}

const ACTION_BLOCKER_LABELS = {
  daily_turnover_cap: "Daily turnover cap",
  put_heavy_13f: "Put-heavy 13F",
  bucket_cap: "Bucket cap",
  position_cap: "Position cap",
  approval_required: "Approval required",
};

function selectBlotterActions(actions) {
  const rows = filterItems(actions || []);
  if (!rows.length) return [];
  const ranked = [...rows].sort((a, b) => {
    const deltaA = Math.abs(Number(a.recommended_delta_weight || 0));
    const deltaB = Math.abs(Number(b.recommended_delta_weight || 0));
    if (deltaB !== deltaA) return deltaB - deltaA;
    return Number(b.priority || 0) - Number(a.priority || 0);
  });
  const holds = ranked.filter((row) => Math.abs(Number(row.recommended_delta_weight || 0)) < 0.0005);
  const trades = ranked.filter((row) => Math.abs(Number(row.recommended_delta_weight || 0)) >= 0.0005);
  return [...trades, ...holds].slice(0, 8);
}

function renderActionCockpit(actions) {
  const blotter = document.getElementById("actionBlotter");
  const trimPanel = document.getElementById("actionTrimPanel");
  const trimMeta = document.getElementById("trimPanelMeta");
  const cashReserve = portfolioCashReservePct();
  if (trimMeta) {
    const base = cashReserve > 0
      ? `Ex-cash weight · ${formatPlainPct(cashReserve)} cash reserve`
      : "Portfolio weight · current → after move";
    trimMeta.textContent = `${base} · Carver vol-targeted sizing`;
  }
  if (blotter) {
    blotter.innerHTML = actions.length === 0
      ? empty("No blotter positions match this search.")
      : actions.map((item) => actionBlotterTemplate(item, cashReserve)).join("");
  }
  if (trimPanel) {
    trimPanel.innerHTML = actions.length === 0
      ? empty("No add/trim sizing to show.")
      : actions.map((item) => actionTrimRowTemplate(item, cashReserve)).join("");
  }
}

function portfolioCashReservePct() {
  const explicit = Number(state.payload?.portfolio_benchmark?.cash_reserve_pct);
  if (explicit > 0 && explicit < 1) return explicit;
  const rows = state.payload?.portfolio?.by_symbol || [];
  const invested = rows.reduce((sum, row) => sum + Number(row.weight || 0), 0);
  const reserve = 1 - invested;
  return reserve > 0.001 ? reserve : 0;
}

function exCashWeight(weight, cashReservePct) {
  const w = Number(weight);
  if (!w || Number.isNaN(w)) return null;
  const reserve = Number(cashReservePct || 0);
  if (reserve <= 0 || reserve >= 1) return w;
  return w / (1 - reserve);
}

function engineAllocation(symbol) {
  const engine = state.payload?.engine || {};
  const allocations = engine.optimizer?.allocations || [];
  const fromAlloc = allocations.find((row) => row.symbol === symbol);
  if (fromAlloc) return fromAlloc;
  const ranked = engine.ranked_candidates || [];
  return ranked.find((row) => row.symbol === symbol) || null;
}

function researchAlphaRow(symbol) {
  const block = state.payload?.research_alpha;
  if (!block?.ranks?.length) return null;
  return (block.deep_dives || {})[symbol]
    || block.ranks.find((row) => row.symbol === symbol)
    || null;
}

function signalRankFor(symbol, item = null) {
  const alpha = researchAlphaRow(symbol);
  const riskAdj = Number(alpha?.risk_adjusted_return_pct);
  if (!Number.isNaN(riskAdj)) return riskAdj;
  const direct = Number(item?.expected_return_rank_score ?? item?.expected_return_score);
  if (!Number.isNaN(direct) && direct > 0) return direct;
  const engine = engineAllocation(symbol);
  const score = Number(engine?.expected_return_rank_score ?? engine?.expected_return_score);
  return Number.isNaN(score) ? null : score;
}

function decisionCardFor(symbol) {
  const rows = state.payload?.decision_cards || [];
  return rows.find((row) => row.symbol === symbol) || null;
}

function catalystDaysFor(symbol) {
  const events = state.payload?.calendars?.earnings?.events || [];
  const matches = events
    .filter((row) => row.symbol === symbol && row.days_until != null)
    .map((row) => Number(row.days_until))
    .filter((days) => !Number.isNaN(days) && days >= 0);
  if (!matches.length) return null;
  return Math.min(...matches);
}

function sectorScoreFromCard(card) {
  if (!card?.score_components) return null;
  const parts = ["manager", "catalyst", "catalyst_rss", "portfolio_fit", "option_tilt"]
    .map((key) => Number(card.score_components[key]))
    .filter((value) => !Number.isNaN(value));
  if (!parts.length) return null;
  return Math.min(100, parts.reduce((sum, value) => sum + value, 0));
}

function actionBlockers(item) {
  const blockers = [];
  const seen = new Set();
  const add = (label) => {
    const key = String(label || "").toLowerCase();
    if (!key || seen.has(key)) return;
    seen.add(key);
    blockers.push(label);
  };
  for (const note of item.constraint_notes || []) {
    add(ACTION_BLOCKER_LABELS[note] || labelize(note));
  }
  for (const flag of item.risk_flags || []) {
    add(ACTION_BLOCKER_LABELS[flag] || labelize(flag));
  }
  if (item.trade_action === "watch") add("Company review required");
  if ((item.event_types || []).includes("valuation_reset")) add("Valuation support");
  if (item.approval_required && !blockers.length) add("Approval required");
  return blockers;
}

function blotterTradeLabel(item, delta) {
  if (delta > 0) return "Add";
  if (delta < 0) return "Trim";
  if (item.trade_action === "watch") return "Hold";
  return labelize(item.trade_action || "hold").replace("Hold Hedge", "Hold");
}

function actionBlotterTemplate(item, cashReservePct) {
  const delta = Number(item.recommended_delta_weight || 0);
  const deltaClass = delta > 0 ? "positive" : delta < 0 ? "negative" : "";
  const tradeLabel = blotterTradeLabel(item, delta);
  const engine = engineAllocation(item.symbol);
  const card = decisionCardFor(item.symbol);
  const blockers = actionBlockers(item);
  const currentEx = exCashWeight(item.portfolio_weight ?? item.current_weight, cashReservePct);
  const modelTarget = engine?.target_weight ?? item.target_weight ?? item.post_action_weight;
  const companyScore = item.score ?? card?.score;
  const sectorScore = sectorScoreFromCard(card);
  const signalRank = signalRankFor(item.symbol, item);
  const catalystDays = catalystDaysFor(item.symbol);
  const evidenceScore = item.score ?? card?.score;
  const targetRow = modelTargetForSymbol(item.symbol);
  const risk = targetRow?.investor_risk || {};
  const provenance = targetRow?.recommendation_provenance || {};
  const detail = item.sizing_summary || displayActionText(item.action) || item.why || "";
  const addHint = delta <= 0 && (item.trade_action === "watch" || item.trade_action === "add")
    ? "Enough evidence for an add if sizing and timing constraints permit."
    : "";
  return `
    <article class="blotter-card searchable" data-search="${searchAttribute(item)}">
      <div class="blotter-head">
        <div class="blotter-symbol">
          <strong>${escapeHtml(item.symbol)}</strong>
          <span class="blotter-action ${deltaClass}">${escapeHtml(tradeLabel)}</span>
        </div>
        <div class="blotter-metrics">
          <span><em>Current</em> ${escapeHtml(formatWeight(item.portfolio_weight))}</span>
          <span><em>Target</em> ${escapeHtml(formatWeight(item.target_weight ?? item.post_action_weight ?? item.portfolio_weight))}</span>
          <span><em>3-12m risk-adj</em> ${escapeHtml(signalRank == null ? "n/a" : formatPct(signalRank))}</span>
          <span><em>Evidence</em> ${escapeHtml(evidenceScore == null ? "n/a" : `${number.format(evidenceScore)}/100`)}</span>
        </div>
      </div>
      ${blockers.length ? `
        <div class="blotter-blockers">
          <span class="blotter-blockers-label">Blockers</span>
          ${blockers.map((label) => `<span class="tag tag-blocker">${escapeHtml(label)}</span>`).join("")}
        </div>
      ` : ""}
      <p class="blotter-detail"><strong>${escapeHtml(tradeLabel)}:</strong> ${escapeHtml(detail)}</p>
      ${addHint ? `<p class="blotter-hint">${escapeHtml(addHint)}</p>` : ""}
      <div class="tags blotter-tags">
        <span class="tag">Model target ${escapeHtml(formatWeight(modelTarget))}</span>
        ${companyScore != null ? `<span class="tag">Company score ${escapeHtml(number.format(companyScore))}/100</span>` : ""}
        ${sectorScore != null ? `<span class="tag">Sector score ${escapeHtml(number.format(sectorScore))}/100</span>` : ""}
        <span class="tag">5D price ${escapeHtml(fiveDayPriceLabel(item, targetRow))}</span>
        ${provenance.confidence_score != null ? `<span class="tag">Confidence ${escapeHtml(provenance.confidence_score)}/100</span>` : item.confidence ? `<span class="tag">Confidence ${escapeHtml(item.confidence)}/100</span>` : ""}
        ${provenance.sources?.length ? `<span class="tag">Sources ${escapeHtml(provenance.sources.map(labelize).join(" · "))}</span>` : ""}
        ${provenance.price_coverage ? `<span class="tag">Price ${escapeHtml(labelize(provenance.price_coverage))}</span>` : ""}
        ${provenance.source_freshness ? `<span class="tag">Freshness ${escapeHtml(labelize(provenance.source_freshness))}</span>` : ""}
        ${risk.portfolio_impact_to_floor_pct != null ? `<span class="tag">Floor impact ${escapeHtml(formatPp(risk.portfolio_impact_to_floor_pct))}</span>` : ""}
        ${risk.max_add_weight != null ? `<span class="tag">Max add ${escapeHtml(formatWeight(risk.max_add_weight))}</span>` : ""}
        <span class="tag">${escapeHtml(item.signal_family_count || 0)} signals</span>
        ${item.carver_forecast != null ? `<span class="tag">Carver forecast ${escapeHtml(item.carver_forecast > 0 ? `+${Number(item.carver_forecast).toFixed(1)}` : Number(item.carver_forecast).toFixed(1))}</span>` : ""}
        ${item.instrument_vol != null ? `<span class="tag">Vol ${escapeHtml((Number(item.instrument_vol) * 100).toFixed(0))}%</span>` : ""}
        ${currentEx != null && cashReservePct > 0 ? `<span class="tag">Ex-cash ${escapeHtml(formatWeight(currentEx))}</span>` : ""}
      </div>
      ${risk.why_not_larger ? `<p class="blotter-risk-note">${escapeHtml(risk.why_not_larger)}</p>` : ""}
      ${catalystDays != null ? `<p class="blotter-catalyst">${escapeHtml(catalystDays)} days to estimated earnings or filing catalyst</p>` : ""}
    </article>
  `;
}

function actionTrimRowTemplate(item, cashReservePct) {
  const delta = Number(item.recommended_delta_weight || 0);
  const status = blotterTradeLabel(item, delta);
  const current = exCashWeight(item.portfolio_weight ?? item.current_weight, cashReservePct) ?? item.portfolio_weight;
  const after = exCashWeight(item.post_action_weight ?? item.target_weight ?? item.portfolio_weight, cashReservePct)
    ?? item.post_action_weight
    ?? item.portfolio_weight;
  const weightLabel = cashReservePct > 0 ? "Ex-cash weight" : "Weight";
  return `
    <article class="trim-row searchable" data-search="${searchAttribute(item)}">
      <div class="trim-head">
        <strong>${escapeHtml(item.symbol)}</strong>
        <span class="trim-status ${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(status)}</span>
      </div>
      <div class="trim-flow" aria-label="${escapeAttribute(`${item.symbol} ${status}`)}">
        <span class="trim-weight">${escapeHtml(formatWeight(current))}</span>
        <span class="trim-arrow" aria-hidden="true">→</span>
        <span class="trim-weight trim-after">${escapeHtml(formatWeight(after))}</span>
      </div>
      <div class="trim-meta">
        <span>${escapeHtml(weightLabel)}</span>
        ${delta ? `<span class="${delta > 0 ? "positive" : "negative"}">${escapeHtml(actionSizeLabel(delta))}</span>` : `<span>${escapeHtml(status)}</span>`}
      </div>
      ${carverSizingMeta(item)}
    </article>
  `;
}

function carverSizingMeta(item) {
  if (item.carver_forecast == null && item.carver_target_weight == null) return "";
  const fc = Number(item.carver_forecast || 0);
  const vol = item.instrument_vol == null ? null : Number(item.instrument_vol);
  const tgt = item.carver_target_weight;
  return `
    <div class="trim-carver">
      <span class="trim-carver-tag">Carver</span>
      <span>Forecast ${escapeHtml(fc > 0 ? `+${fc.toFixed(1)}` : fc.toFixed(1))}</span>
      ${vol != null ? `<span>Vol ${escapeHtml((vol * 100).toFixed(0))}%</span>` : ""}
      ${tgt != null ? `<span>Target ${escapeHtml(formatWeight(tgt))}</span>` : ""}
    </div>
  `;
}

function carverPercentLabel(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(Number(value))}%`;
}

function renderCarverBrief() {
  const carver = state.payload?.carver || null;
  const meta = document.getElementById("carverBriefMeta");
  const body = document.getElementById("carverBriefBody");
  if (!body) return;
  const badStatus = ["error", "skipped", "unavailable", "cached_missing"];
  if (!carver || badStatus.includes(carver.status) || !carver.market_read) {
    if (meta) meta.textContent = "Carver positions unavailable";
    body.innerHTML = empty("Carver live futures positioning is not available in this snapshot.");
    return;
  }
  const read = carver.market_read || {};
  const totals = carver.totals || {};
  const positions = [...(carver.positions || [])]
    .sort((a, b) => Math.abs(Number(b.annual_risk_perc_capital) || 0) - Math.abs(Number(a.annual_risk_perc_capital) || 0))
    .slice(0, 5);
  if (meta) {
    const report = formatCarverReportTime(carver.as_of);
    const fetched = carver.fetched_at ? ` · fetched ${dateTimeShort(carver.fetched_at)}` : "";
    meta.textContent = `${report}${fetched}`;
  }
  const stats = [
    { label: "Total risk", value: carverPercentLabel(totals.total_risk_pct) },
    { label: "Net risk", value: carverPercentLabel(totals.net_risk_pct) },
    { label: "Equity beta", value: read.equity_beta == null ? "n/a" : signedNum(read.equity_beta) },
    { label: "Open positions", value: String(totals.position_count ?? (carver.positions || []).length ?? 0) },
  ];
  body.innerHTML = `
    <div class="carver-brief-copy">
      <strong>${escapeHtml(read.headline || "Carver market read")}</strong>
      <p>${escapeHtml(read.summary || "Rob Carver live futures positioning is loaded for this snapshot.")}</p>
    </div>
    <div class="carver-brief-stats">
      ${stats.map((item) => `
        <article>
          <span>${escapeHtml(item.label)}</span>
          <strong>${escapeHtml(item.value)}</strong>
        </article>
      `).join("")}
    </div>
    <div class="carver-brief-positions" aria-label="Largest Rob Carver futures positions by risk">
      ${positions.map((p) => `
        <span class="carver-brief-position ${p.direction === "long" ? "positive" : p.direction === "short" ? "negative" : ""}" title="${escapeAttribute(p.description || p.code || "")}">
          <strong>${escapeHtml(p.code || "")}</strong>
          <small>${escapeHtml(labelize(p.direction || "flat"))} · ${escapeHtml(carverPercentLabel(p.annual_risk_perc_capital))} risk</small>
        </span>
      `).join("") || `<span class="empty-inline">No open futures positions.</span>`}
    </div>
    <a class="panel-link carver-brief-link" href="#carver">Full positioning</a>
  `;
}

function signedNum(value) {
  const n = Number(value);
  if (Number.isNaN(n)) return "n/a";
  return n > 0 ? `+${n.toFixed(2)}` : n.toFixed(2);
}

function renderCarver() {
  const carver = state.payload?.carver || null;
  const meta = document.getElementById("carverMeta");
  const body = document.getElementById("carverBody");
  if (!body) return;
  const badStatus = ["error", "skipped", "unavailable", "cached_missing"];
  if (!carver || badStatus.includes(carver.status) || !carver.market_read) {
    if (meta) meta.textContent = "Carver positions unavailable";
    body.innerHTML = empty("Carver live positions are not available in this snapshot.");
    return;
  }
  const read = carver.market_read || {};
  const totals = carver.totals || {};
  const cmeta = carver.meta || {};
  const riskCommit = carver.commits?.risk_report || null;
  if (meta) {
    const stale = carver.status === "cached" ? " · cached" : "";
    const report = formatCarverReportTime(carver.as_of);
    const fetched = carver.fetched_at ? ` · fetched ${dateTimeShort(carver.fetched_at)}` : "";
    meta.textContent = `${read.headline || "Market read"} · latest evening report ${report}${fetched} · expected after ~6:30 PM ET${stale}`;
  }
  const kpis = [
    { label: "Stance", value: read.headline || "n/a", detail: cmeta.strategy || "trend + carry" },
    { label: "Total risk", value: totals.total_risk_pct == null ? "n/a" : `${totals.total_risk_pct}%`, detail: "annualised, all strategies" },
    { label: "Net risk", value: totals.net_risk_pct == null ? "n/a" : `${totals.net_risk_pct}%`, detail: `gross ${totals.gross_risk_pct ?? "n/a"}%` },
    { label: "Equity beta", value: read.equity_beta == null ? "n/a" : signedNum(read.equity_beta), detail: "net equity-index loading" },
    { label: "Bond beta", value: read.bond_beta == null ? "n/a" : signedNum(read.bond_beta), detail: "net duration loading" },
    { label: "Positions", value: String(totals.position_count ?? 0), detail: `margin ${totals.margin_pct ?? "n/a"}%` },
  ];
  body.innerHTML = `
    <div class="kpi-grid">${kpis.map(kpiTemplate).join("")}</div>
    <p class="carver-summary">${escapeHtml(read.summary || "")}</p>
    ${carverImplicationsTemplate(read.implications || [])}
    ${carverSectorTiltsTemplate(read.sector_tilts || [])}
    <div class="carver-tables">
      <div class="carver-section">
        <h4>Net stance by asset class</h4>
        ${carverAssetClassTable(carver.by_asset_class || [])}
      </div>
      <div class="carver-section">
        <h4>Top positions by risk</h4>
        ${carverPositionsTable(carver.positions || [])}
      </div>
    </div>
    <p class="notice carver-note">${escapeHtml(cmeta.note || "")}
      ${cmeta.reports_url ? ` <a href="${escapeAttribute(cmeta.reports_url)}" target="_blank" rel="noopener">Reports</a>` : ""}
      ${cmeta.commits_url ? ` · <a href="${escapeAttribute(cmeta.commits_url)}" target="_blank" rel="noopener">History</a>` : ""}
      ${riskCommit?.tree_url ? ` · <a href="${escapeAttribute(riskCommit.tree_url)}" target="_blank" rel="noopener">Browse ${escapeHtml(riskCommit.short_sha || "commit")}</a>` : ""}
      ${riskCommit?.blob_url ? ` · <a href="${escapeAttribute(riskCommit.blob_url)}" target="_blank" rel="noopener">Risk report</a>` : ""}
      ${cmeta.engine_url ? ` · <a href="${escapeAttribute(cmeta.engine_url)}" target="_blank" rel="noopener">pysystemtrade</a>` : ""}
    </p>
  `;
}

function carverImplicationsTemplate(items) {
  if (!items.length) return "";
  return `
    <div class="carver-implications">
      ${items.map((it) => `
        <article class="carver-implication">
          <div class="carver-implication-head">
            <strong>${escapeHtml(it.label || "")}</strong>
            <span class="tag">${escapeHtml(it.lean || "")}</span>
          </div>
          <p>${escapeHtml(it.detail || "")}</p>
          <small>${escapeHtml(it.driver || "")}</small>
        </article>
      `).join("")}
    </div>
  `;
}

function carverSectorTiltsTemplate(tilts) {
  if (!tilts.length) return "";
  return `
    <div class="carver-tilts">
      <span class="carver-tilts-label">Equity tilts</span>
      ${tilts.map((t) => `
        <span class="carver-tilt carver-tilt-${escapeAttribute(t.stance || "neutral")}" title="${escapeAttribute(t.detail || "")}">
          ${t.stance === "favor" ? "▲" : t.stance === "caution" ? "▼" : "•"} ${escapeHtml(t.sector || "")}
        </span>
      `).join("")}
    </div>
  `;
}

function carverAssetClassTable(rows) {
  if (!rows.length) return empty("No asset-class data.");
  return `
    <table class="core-position-table">
      <thead>
        <tr><th>Asset class</th><th>Net beta</th><th>Risk %</th><th>Stance</th><th>L / S</th></tr>
      </thead>
      <tbody>
        ${rows.map((row) => `
          <tr>
            <td><strong>${escapeHtml(row.label || row.asset_class || "")}</strong></td>
            <td class="${Number(row.beta) > 0 ? "positive" : Number(row.beta) < 0 ? "negative" : ""}">${row.beta == null ? "n/a" : signedNum(row.beta)}</td>
            <td>${row.risk_pct == null ? "n/a" : `${row.risk_pct}%`}</td>
            <td>${escapeHtml(labelize(row.stance || "flat"))}</td>
            <td>${escapeHtml(`${row.long_count || 0} / ${row.short_count || 0}`)}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function carverPositionsTable(positions) {
  if (!positions.length) return empty("No open positions in this snapshot.");
  const rows = positions.slice(0, 18);
  return `
    <table class="core-position-table">
      <thead>
        <tr><th>Instrument</th><th>Class</th><th>Region</th><th>Dir</th><th>Contracts</th><th>Risk %</th></tr>
      </thead>
      <tbody>
        ${rows.map((p) => `
          <tr title="${escapeAttribute(p.description || p.code || "")}">
            <td><strong>${escapeHtml(p.code || "")}</strong>${p.changed ? ` <span class="tag">changed</span>` : ""}</td>
            <td>${escapeHtml(p.asset_class || "")}</td>
            <td>${escapeHtml(p.region || "")}</td>
            <td class="${p.direction === "long" ? "positive" : p.direction === "short" ? "negative" : ""}">${escapeHtml(labelize(p.direction || ""))}</td>
            <td>${p.contracts == null ? "n/a" : Number(p.contracts).toLocaleString()}</td>
            <td>${p.annual_risk_perc_capital == null ? "n/a" : `${p.annual_risk_perc_capital}%`}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function actionSizingVisualTemplate(actions) {
  const maxAbs = Math.max(...actions.map((item) => Math.abs(Number(item.recommended_delta_weight || 0))), 0.01);
  return actions.map((item) => {
    const delta = Number(item.recommended_delta_weight || 0);
    const width = Math.max(2, Math.min(100, (Math.abs(delta) / maxAbs) * 100));
    const direction = delta > 0 ? "add" : delta < 0 ? "trim" : "hold";
    const size = actionSizeLabel(delta);
    return `
      <article class="delta-row searchable" data-search="${searchAttribute(item)}">
        <div class="delta-head">
          <strong>${escapeHtml(item.symbol)}</strong>
          <span class="${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(size)}</span>
        </div>
        <div class="delta-bar delta-bar-strong" aria-label="${escapeAttribute(`${item.symbol} ${size}`)}">
          <div class="delta-half delta-negative">
            ${delta < 0 ? `<span class="delta-fill ${direction}" style="width:${width}%"></span>` : ""}
          </div>
          <div class="delta-axis"></div>
          <div class="delta-half delta-positive">
            ${delta > 0 ? `<span class="delta-fill ${direction}" style="width:${width}%"></span>` : ""}
          </div>
        </div>
        <div class="delta-meta">
          <span>Current weight ${escapeHtml(formatWeight(item.portfolio_weight))}</span>
          <span>After move ${escapeHtml(formatWeight(item.post_action_weight ?? item.portfolio_weight))}</span>
        </div>
      </article>
    `;
  }).join("");
}

function attributionWaterfallTemplate(benchmark) {
  const rows = [
    ...(benchmark.top_contributors || []),
    ...(benchmark.top_detractors || []),
  ]
    .filter((row) => row.contribution_pct != null)
    .sort((a, b) => Math.abs(Number(b.contribution_pct || 0)) - Math.abs(Number(a.contribution_pct || 0)))
    .slice(0, 10);
  if (!rows.length) return empty("No 5-day return driver data in this public snapshot.");
  const maxAbs = Math.max(...rows.map((row) => Math.abs(Number(row.contribution_pct || 0))), 0.1);
  return rows.map((row) => {
    const contribution = Number(row.contribution_pct || 0);
    const width = Math.max(3, Math.min(100, (Math.abs(contribution) / maxAbs) * 100));
    return `
      <article class="waterfall-row searchable" data-search="${searchAttribute(row)}">
        <div class="waterfall-head">
          <strong>${escapeHtml(row.symbol)}</strong>
          <span class="${contribution >= 0 ? "positive" : "negative"}">${escapeHtml(formatPp(contribution))}</span>
        </div>
        <div class="waterfall-track" aria-label="${escapeAttribute(`${row.symbol} ${formatPp(contribution)}`)}">
          <div class="waterfall-half waterfall-negative">
            ${contribution < 0 ? `<span class="waterfall-fill drag" style="width:${width}%"></span>` : ""}
          </div>
          <div class="waterfall-axis"></div>
          <div class="waterfall-half waterfall-positive">
            ${contribution >= 0 ? `<span class="waterfall-fill lift" style="width:${width}%"></span>` : ""}
          </div>
        </div>
        <div class="waterfall-meta">
          <span>${escapeHtml(resolveBucketLabel(row.bucket || "portfolio", row))}</span>
          <span>5D price move ${escapeHtml(fiveDayPriceLabel(row))}</span>
          <span>Portfolio weight ${escapeHtml(formatWeight(row.weight))}</span>
        </div>
      </article>
    `;
  }).join("");
}

function peerGapTemplate(items) {
  const rows = (items || [])
    .filter((row) => row.symbol && (row.peer_avg_weight != null || row.target_weight != null))
    .slice(0, 8);
  if (!rows.length) return empty("No peer weight comparison available for these symbols.");
  const maxWeight = Math.max(
    ...rows.flatMap((row) => [
      Number(row.portfolio_weight || 0),
      Number(row.peer_avg_weight || 0),
      Number(row.target_weight || row.post_action_weight || 0),
    ]),
    0.05,
  );
  return rows.map((row) => {
    const current = Number(row.portfolio_weight || 0);
    const peer = Number(row.peer_avg_weight || 0);
    const target = Number(row.target_weight ?? row.post_action_weight ?? current);
    const currentWidth = Math.min(100, (current / maxWeight) * 100);
    const peerWidth = Math.min(100, (peer / maxWeight) * 100);
    const targetLeft = Math.min(100, (target / maxWeight) * 100);
    return `
      <article class="peer-gap-row searchable" data-search="${searchAttribute(row)}">
        <div class="peer-gap-head">
          <strong>${escapeHtml(row.symbol)}</strong>
          <span>Your weight ${escapeHtml(formatWeight(current))} | peer avg ${escapeHtml(formatWeight(peer))}</span>
        </div>
        <div class="peer-gap-track" aria-label="${escapeAttribute(`${row.symbol} current ${formatWeight(current)} peer ${formatWeight(peer)}`)}">
          <span class="peer-gap-current" style="width:${currentWidth}%"></span>
          <span class="peer-gap-peer" style="width:${peerWidth}%"></span>
          <span class="peer-gap-target" style="left:${targetLeft}%"></span>
        </div>
        <div class="peer-gap-legend">
          <span><i class="legend-current"></i>Your weight</span>
          <span><i class="legend-peer"></i>Peer avg</span>
          <span><i class="legend-target"></i>Target / after move</span>
        </div>
      </article>
    `;
  }).join("");
}

function exposureGapTemplate(gap) {
  return `
    <article class="row searchable" data-search="${searchAttribute(gap)}">
      <div class="row-main">
        <div class="symbol"><span class="dot" style="background:${resolveBucketColor(gap.bucket)}"></span>${escapeHtml(gap.symbol)}</div>
        <div class="metric">${escapeHtml(labelize(gap.type || "gap"))}</div>
      </div>
      <p>${escapeHtml(gap.reason || "")}</p>
      <div class="tags">
        <span class="tag">Your weight ${escapeHtml(formatWeight(gap.portfolio_weight))}</span>
        <span class="tag">Peer avg ${escapeHtml(formatWeight(gap.peer_avg_weight))}</span>
        <span class="tag">Score ${escapeHtml(gap.score || 0)}</span>
        <span class="tag">${escapeHtml(gap.signal_family_count || 0)} signals</span>
      </div>
    </article>
  `;
}

function studyTemplate(item) {
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(item.symbol)}</div>
        <div class="metric">${escapeHtml(labelize(item.signal || "study"))}</div>
      </div>
      <p>${escapeHtml(item.question || "")}</p>
      <div class="tags">
        <span class="tag">Portfolio weight ${escapeHtml(formatWeight(item.portfolio_weight))}</span>
        <span class="tag">5D price ${escapeHtml(fiveDayPriceLabel(item))}</span>
        ${item.contribution_pct == null ? "" : `<span class="tag">Return contribution ${escapeHtml(formatPp(item.contribution_pct))}</span>`}
        ${item.peer_avg_weight == null ? "" : `<span class="tag">Peer avg ${escapeHtml(formatWeight(item.peer_avg_weight))}</span>`}
      </div>
    </article>
  `;
}

function decisionTemplate(card) {
  const color = resolveBucketColor(card.bucket);
  const price = card.last_price == null ? "n/a" : money.format(card.last_price);
  const consensus = `${card.consensus_manager_count || 0} funds`;
  return `
    <article class="row searchable" data-search="${searchAttribute(card)}">
      <div class="row-main">
        <div class="symbol"><span class="dot" style="background:${color}"></span>${escapeHtml(card.symbol)}</div>
        <div class="metric">Signal score ${number.format(card.score || 0)} | last price ${price} | 5D ${formatPct(card.five_day_pct)}</div>
      </div>
      <p>${escapeHtml(card.counterargument || "")}</p>
      <div class="tags">
        <span class="tag">${escapeHtml(resolveBucketLabel(card.bucket, card))}</span>
        <span class="tag">${escapeHtml(consensus)}</span>
        <span class="tag">${escapeHtml(displayStudyLabel(card.candidate || "study"))}</span>
      </div>
    </article>
  `;
}

function renderPortfolioContext() {
  const symbols = riskModelPortfolioRows()
    .filter((row) => Number(row.model_target_weight || 0) > 0.0005)
    .map((row) => ({ ...row, weight: Number(row.model_target_weight || 0) }));
  const bucketMap = new Map();
  symbols.forEach((row) => {
    const bucket = row.bucket || "unmapped";
    bucketMap.set(bucket, (bucketMap.get(bucket) || 0) + Number(row.weight || 0));
  });
  const buckets = [...bucketMap.entries()]
    .map(([bucket, weight]) => ({ bucket, weight }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
  const container = document.getElementById("portfolioContext");
  if (!container) return;
  if (!buckets.length && !symbols.length) {
    container.innerHTML = empty("No model portfolio weights available.");
    return;
  }
  const bucketHtml = `
    <div>
      <h4>Model Bucket Weights</h4>
      <div class="bar-list">
        ${buckets.slice(0, 8).map((row) => weightBarTemplate(resolveBucketLabel(row.bucket, row), row.weight, row.bucket)).join("")}
      </div>
    </div>
  `;
  const symbolHtml = `
    <div>
      <h4>Top Model Weights</h4>
      <div class="bar-list">
        ${symbols.slice(0, 10).map((row) => weightBarTemplate(row.symbol, row.weight, row.bucket)).join("")}
      </div>
    </div>
  `;
  container.innerHTML = bucketHtml + symbolHtml;
}

function weightBarTemplate(label, weight, bucket) {
  const width = Math.max(2, Math.min(100, Number(weight || 0) * 100));
  const color = resolveBucketColor(bucket);
  return `
    <div class="bar-row">
      <strong>${escapeHtml(label)}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${width}%;background:${color}"></div></div>
      <div class="metric">${escapeHtml(formatWeight(weight))}</div>
    </div>
  `;
}

function renderMoves() {
  const moves = filterItems(state.payload.recommended_moves || []);
  document.getElementById("moveList").innerHTML =
    moves.length === 0 ? empty("No trade ideas match this search.") : moves.slice(0, 12).map(moveTemplate).join("");
}

function renderResearch() {
  const weekly = state.payload.weekly_research || {};
  const ideas = filterItems(weekly.ideas || state.payload.ideas || []);
  const summary = document.getElementById("researchSummary");
  if (summary) {
    summary.textContent = weekly.as_of
      ? `Weekly study queue as of ${weekly.as_of}`
      : "Thesis, trigger, and risk";
  }
  const container = document.getElementById("weeklyResearchList");
  if (!container) return;
  container.innerHTML =
    ideas.length === 0 ? empty("No weekly thesis studies in this snapshot.") : ideas.slice(0, 15).map(researchTemplate).join("");
}

function researchTemplate(idea) {
  const questions = idea.research_questions || [];
  return `
    <article class="idea research-card searchable" data-search="${searchAttribute(idea)}">
      <h3>
        <span>${escapeHtml(idea.symbol || "Idea")}</span>
        <span class="tag">${escapeHtml(idea.trade_action ? labelize(idea.trade_action) : displayStudyLabel(idea.type || "Study"))}</span>
      </h3>
      <p>${escapeHtml(idea.setup || "")}</p>
      <p><strong>Target action:</strong> ${escapeHtml(idea.recommended_action || "Refresh thesis and catalyst path.")}</p>
      <p><strong>Evidence base:</strong> ${escapeHtml(idea.evidence || "")}</p>
      <p><strong>Trigger to watch:</strong> ${escapeHtml(idea.trigger || "")}</p>
      <p><strong>Main risk:</strong> ${escapeHtml(idea.risk || "")}</p>
      <div class="tags">
        <span class="tag">Rank ${escapeHtml(idea.rank || "n/a")}</span>
        <span class="tag">Score ${escapeHtml(idea.score || 0)}</span>
        <span class="tag">Current weight ${escapeHtml(formatWeight(idea.portfolio_weight))}</span>
        <span class="tag">Suggested delta ${escapeHtml(formatSignedWeight(idea.recommended_delta_weight))}</span>
        ${(idea.signal_families || []).slice(0, 3).map((family) => `<span class="tag">${escapeHtml(labelize(family))}</span>`).join("")}
      </div>
      ${questions.length ? `<ul class="research-questions">${questions.slice(0, 4).map((question) => `<li>${escapeHtml(question)}</li>`).join("")}</ul>` : ""}
    </article>
  `;
}

function moveTemplate(move) {
  return `
    <article class="idea searchable" data-search="${searchAttribute(move)}">
      <h3>
        <span>${escapeHtml(move.symbol || "Move")}</span>
        <span class="tag">${escapeHtml(displayActionText(move.action || "Study"))}</span>
      </h3>
      <p><strong>Why this move:</strong> ${escapeHtml(move.rationale || "")}</p>
      <p><strong>Evidence base:</strong> ${escapeHtml(move.manager_count || 0)} tracked funds, ${escapeHtml(move.signal_family_count || 0)} signal families, ${escapeHtml(move.news_count || 0)} news hits, catalyst score ${escapeHtml(move.event_score || 0)}${move.alpha_news_sentiment == null ? "" : `, AV sentiment ${escapeHtml(number.format(move.alpha_news_sentiment))}`}, signal score ${escapeHtml(move.signal_score || 0)}, 5D price ${escapeHtml(fiveDayPriceLabel(move))}, current weight ${escapeHtml(formatWeight(move.portfolio_weight))}.</p>
      <p><strong>Trigger to watch:</strong> ${escapeHtml(move.trigger || "")}</p>
      <p><strong>Main risk:</strong> ${escapeHtml(move.risk || "")}</p>
      <div class="tags">
        <span class="tag">${escapeHtml(displayStudyLabel(move.posture || "Study"))}</span>
        <span class="tag">Bucket weight ${escapeHtml(formatWeight(move.bucket_weight))}</span>
        ${(move.signal_families || []).slice(0, 3).map((family) => `<span class="tag">${escapeHtml(labelize(family))}</span>`).join("")}
        ${(move.event_types || []).slice(0, 2).map((event) => `<span class="tag">${escapeHtml(labelize(event))}</span>`).join("")}
        <span class="tag">Conviction ${escapeHtml(move.conviction || 0)}</span>
        <span class="tag">${escapeHtml(resolveBucketLabel(move.bucket || ""))}</span>
      </div>
    </article>
  `;
}

function renderDataHealth() {
  const health = state.payload.data_health || {};
  const freshness = state.payload.freshness || {};
  const container = document.getElementById("dataHealthList");
  if (!container) return;
  const sources = filterItems(health.sources || []);
  const summary = freshness.status
    ? [freshnessSummaryTemplate(freshness)]
    : [];
  container.innerHTML = sources.length === 0 && !summary.length
    ? empty("No source-health summary in this snapshot.")
    : [...summary, ...sources.map(dataHealthTemplate)].join("");
}

function freshnessSummaryTemplate(freshness) {
  const status = freshness.status || "unknown";
  const statusClass = status === "ok" ? "positive" : status === "failed" || status === "stale" ? "negative" : "";
  const sourceHealth = freshness.source_health || {};
  return `
    <article class="row searchable" data-search="${searchAttribute(freshness)}">
      <div class="row-main">
        <div class="symbol">Freshness Contract</div>
        <div class="metric ${statusClass}">${escapeHtml(labelize(status))} · ${escapeHtml(labelize(freshness.confidence || "unknown"))}</div>
      </div>
      <p>${escapeHtml(freshness.summary || "No freshness summary.")}</p>
      <div class="tags">
        <span class="tag">Actionability ${escapeHtml(labelize(freshness.actionability || "verify_before_action"))}</span>
        <span class="tag">Sources ${escapeHtml(`${sourceHealth.ok || 0}/${sourceHealth.total || 0} ok`)}</span>
        ${freshness.built_at ? `<span class="tag">Built ${escapeHtml(dateTimeShort(freshness.built_at))}</span>` : ""}
      </div>
    </article>
  `;
}

function dataHealthTemplate(source) {
  const status = source.status || "unknown";
  const statusClass = status === "ok" ? "positive" : status === "missing" || status === "stale" ? "negative" : "";
  return `
    <article class="row searchable" data-search="${searchAttribute(source)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(source.label || source.source || "Source")}</div>
        <div class="metric ${statusClass}">${escapeHtml(labelize(status))}</div>
      </div>
      <p>${escapeHtml(source.detail || "")}</p>
    </article>
  `;
}

function renderRiskControls(actions = []) {
  const container = document.getElementById("riskControlList");
  if (!container) return;
  const controlled = filterItems(actions.filter((item) => (item.risk_flags || []).length || (item.constraint_notes || []).length));
  container.innerHTML = controlled.length === 0
    ? empty("No risk-control caps were applied to the current trade set.")
    : controlled.slice(0, 8).map(riskControlTemplate).join("");
}

function riskControlTemplate(item) {
  const flags = item.risk_flags || [];
  const notes = item.constraint_notes || [];
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(item.symbol || "Trade")}</div>
        <div class="metric">Confidence ${escapeHtml(item.confidence || 0)}/100</div>
      </div>
      <p>${escapeHtml(displayActionText(notes[0] || item.sizing_basis || "Use the target weight before changing size."))}</p>
      <div class="tags">
        ${flags.slice(0, 5).map((flag) => `<span class="tag">${escapeHtml(labelize(flag))}</span>`).join("")}
        <span class="tag">Delta ${escapeHtml(formatSignedWeight(item.recommended_delta_weight))}</span>
        <span class="tag">Target ${escapeHtml(formatWeight(item.target_weight))}</span>
      </div>
    </article>
  `;
}

function renderEarnings() {
  const events = filterItems(state.payload.earnings_events || []);
  const container = document.getElementById("earningsList");
  if (!container) return;
  container.innerHTML = events.length === 0
    ? empty("No earnings dates or result markers in this public snapshot.")
    : events.slice(0, 24).map(earningsTemplate).join("");
}

function earningsTemplate(event) {
  const days = event.days_until;
  const timing = days === 0
    ? "Today"
    : days == null
      ? "Timing unknown"
      : `${Number(days) > 0 ? "+" : ""}${days} days`;
  return `
    <article class="idea searchable" data-search="${searchAttribute(event)}">
      <h3>
        <span>${escapeHtml(event.symbol || "Event")}</span>
        <span class="tag">${escapeHtml(labelize(event.event_type || "earnings"))}</span>
      </h3>
      <p><strong>Date:</strong> ${escapeHtml(event.event_date || "n/a")} | ${escapeHtml(timing)}</p>
      <p>${escapeHtml(event.title || "")}</p>
      <div class="tags">
        <span class="tag">${escapeHtml(labelize(event.status || "scheduled"))}</span>
        <span class="tag">${escapeHtml(labelize(event.source || "source"))}</span>
        ${(event.catalyst_types || []).slice(0, 4).map((type) => `<span class="tag">${escapeHtml(labelize(type))}</span>`).join("")}
      </div>
    </article>
  `;
}

function renderManagers() {
  const radar = state.payload.manager_radar || {};
  document.getElementById("managerSummary").textContent =
    `${radar.stored_latest_count || 0} of ${radar.manager_count || 0} managers have current filings`;
  const focusGroups = buildVisibleFocusGroups(radar);
  const focusGrid = document.getElementById("focusManagerGrid");
  if (focusGrid) {
    focusGrid.innerHTML =
      focusGroups.length === 0
        ? empty("No focus manager coverage in this public snapshot.")
        : focusGroups.map(focusManagerGroupTemplate).join("");
  }
  const consensus = filterItems(radar.top_consensus || []);
  const maxValue = Math.max(...consensus.map((row) => row.common_value || 0), 1);
  document.getElementById("consensusList").innerHTML =
    consensus.length === 0
      ? empty("No crowded focus positions match this search.")
      : consensus.slice(0, 15).map((row) => consensusTemplate(row, maxValue)).join("");
  const managers = filterItems(radar.manager_status || []);
  document.getElementById("managerList").innerHTML =
    managers.length === 0 ? empty("No manager filing rows match this search.") : managers.map(managerTemplate).join("");
}

function renderInsiders() {
  const block = state.payload.insider_trading || {};
  if (!Array.isArray(block.transactions) && requestViewDataIfMissing("insiders", "Loading SEC Form 4 data...")) return;
  const transactionRows = block.transactions || [];
  const symbolRows = block.by_symbol || [];
  const filingRows = block.filings || [];
  const filteredTransactions = filterItems(transactionRows);
  const filteredSymbols = filterItems(symbolRows);
  const filteredFilings = filterItems(filingRows);
  const transactions = filteredTransactions.length > 0 || !state.query ? filteredTransactions : transactionRows;
  const symbols = filteredSymbols.length > 0 || !state.query ? filteredSymbols : symbolRows;
  const filings = filteredFilings.length > 0 || !state.query ? filteredFilings : filingRows;
  const summary = document.getElementById("insiderSummary");
  if (summary) {
    summary.textContent = block.summary || "Public SEC Form 4 transactions";
  }
  const kpis = [
    {
      label: "Symbols checked",
      value: `${block.checked_symbol_count || 0}/${block.requested_symbol_count || 0}`,
      detail: `${block.filing_count || 0} recent filings`,
    },
    {
      label: "Transactions",
      value: formatQuantNumber(block.transaction_count || 0, 0),
      detail: `${block.open_market_transaction_count || 0} open-market`,
    },
    {
      label: "Top buy value",
      value: formatMoneyCompact(maxTransactionValue(block.top_buys || [])),
      detail: firstSymbol(block.top_buys || []),
    },
    {
      label: "Top sale value",
      value: formatMoneyCompact(maxTransactionValue(block.top_sells || [])),
      detail: firstSymbol(block.top_sells || []),
    },
  ];
  const kpiNode = document.getElementById("insiderKpis");
  if (kpiNode) kpiNode.innerHTML = kpis.map(kpiTemplate).join("");
  document.getElementById("insiderTradeList").innerHTML =
    transactions.length === 0
      ? empty("No SEC Form 4 transactions match this search.")
      : transactions.slice(0, 30).map(insiderTradeTemplate).join("");
  document.getElementById("insiderSymbolList").innerHTML =
    symbols.length === 0
      ? empty("No insider symbol rollups match this search.")
      : symbols.slice(0, 24).map(insiderSymbolTemplate).join("");
  document.getElementById("insiderFilingList").innerHTML =
    filings.length === 0
      ? empty("No recent Form 4 filing rows match this search.")
      : filings.slice(0, 30).map(insiderFilingTemplate).join("");
}

function maxTransactionValue(rows) {
  return Math.max(0, ...rows.map((row) => Math.abs(Number(row.dollar_value || 0))));
}

function firstSymbol(rows) {
  const row = rows.find((item) => item?.symbol);
  return row ? `${row.symbol} · ${row.reporting_owner || "insider"}` : "No current row";
}

function formatMoneyCompact(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n) || n === 0) return "$0";
  return moneyCompact.format(n);
}

function formatMoneySignedCompact(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n) || n === 0) return "$0";
  const prefix = n > 0 ? "+" : "-";
  return `${prefix}${formatMoneyCompact(Math.abs(n))}`;
}

function insiderDirectionLabel(row) {
  if (row.direction === "buy") return "Buy";
  if (row.direction === "sell") return "Sale";
  return row.transaction_code || "Info";
}

function insiderDirectionText(row) {
  if (row.direction === "buy") return "Open-market buy";
  if (row.direction === "sell") return "Open-market sale";
  return row.transaction_label || "Context";
}

function insiderVerb(row) {
  if (row.direction === "buy") return "Bought";
  if (row.direction === "sell") return "Sold";
  return "Reported";
}

function insiderRole(row) {
  return row.officer_title || (row.owner_roles || [])[0] || "Reporting owner";
}

function insiderTradeLine(row) {
  const shares = `${formatQuantNumber(row.shares, 0)} sh`;
  const price = row.price_per_share != null ? `@ ${money.format(Number(row.price_per_share))}` : "price n/a";
  return `${insiderVerb(row)} ${shares} ${price}`;
}

function insiderTradeMeta(row) {
  const bits = [
    row.reporting_owner || "Unknown insider",
    insiderRole(row),
    row.filing_date ? `filed ${dateOnly(row.filing_date)}` : null,
  ];
  return bits.filter(Boolean).join(" · ");
}

function insiderPriceRead(row) {
  if (row.trade_vs_last_price_pct == null) return "";
  return `${formatPp(row.trade_vs_last_price_pct / 100)} vs latest`;
}

function insiderTradeTemplate(row) {
  const direction = row.direction === "buy" ? "buy" : row.direction === "sell" ? "sell" : "hold";
  const priceRead = insiderPriceRead(row);
  return `
    <article class="insider-row insider-row-${direction} searchable" data-search="${searchAttribute(row)}">
      <div class="insider-row-action">
        <span class="decision-action ${direction}">${escapeHtml(insiderDirectionLabel(row))}</span>
      </div>
      <div class="insider-row-main">
        <div class="insider-row-title">
          <strong>${escapeHtml(row.symbol || "")}</strong>
          <span>${escapeHtml(insiderDirectionText(row))}</span>
        </div>
        <p>${escapeHtml(insiderTradeLine(row))}${priceRead ? ` · ${escapeHtml(priceRead)}` : ""}</p>
        <small>${escapeHtml(insiderTradeMeta(row))}</small>
      </div>
      <div class="insider-row-value">
        <strong>${escapeHtml(formatMoneyCompact(row.dollar_value))}</strong>
        <span>${escapeHtml(dateOnly(row.transaction_date))}</span>
      </div>
      <div class="insider-row-link">
        ${row.filing_url ? `<a class="panel-link" href="${escapeHtml(row.filing_url)}" target="_blank" rel="noreferrer">SEC</a>` : ""}
      </div>
    </article>
  `;
}

function insiderSymbolTemplate(row) {
  const net = Number(row.net_buy_value || 0);
  const direction = net >= 0 ? "buy" : "sell";
  const buyValue = Number(row.buy_value || 0);
  const sellValue = Number(row.sell_value || 0);
  return `
    <article class="insider-net-row insider-row-${direction} searchable" data-search="${searchAttribute(row)}">
      <div class="insider-net-head">
        <div>
          <strong>${escapeHtml(row.symbol || "")}</strong>
          <span class="tag ${direction === "buy" ? "positive" : "negative"}">${escapeHtml(direction === "buy" ? "net buy" : "net sale")}</span>
        </div>
        <strong class="${direction === "buy" ? "positive" : "negative"}">${escapeHtml(formatMoneySignedCompact(net))}</strong>
      </div>
      <div class="insider-net-stats">
        <span><b class="positive">${escapeHtml(formatMoneyCompact(buyValue))}</b> buys (${escapeHtml(row.buy_count || 0)})</span>
        <span><b class="negative">${escapeHtml(formatMoneyCompact(sellValue))}</b> sales (${escapeHtml(row.sell_count || 0)})</span>
      </div>
      <p>Latest ${escapeHtml(dateOnly(row.latest_transaction_date))} · ${escapeHtml(row.top_owner || "top insider n/a")}</p>
    </article>
  `;
}

function insiderFilingTemplate(row) {
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.symbol || "")}</div>
        <div class="metric">${escapeHtml(row.form || "4")} · ${escapeHtml(row.filing_date || "")}</div>
      </div>
      <p>${escapeHtml(row.issuer_name || "Issuer")} · ${escapeHtml(row.transaction_count || 0)} parsed transactions · report ${escapeHtml(dateOnly(row.report_date))}</p>
      ${row.url ? `<a class="panel-link" href="${escapeHtml(row.url)}" target="_blank" rel="noreferrer">SEC index</a>` : ""}
    </article>
  `;
}

function buildVisibleFocusGroups(radar) {
  const groups = radar.focus_manager_groups || [
    { key: "focus", label: "Focus Managers", description: "", managers: radar.focus_managers || [] },
  ];
  return groups.map((group) => ({
    ...group,
    managers: filterItems(group.managers || []),
  })).filter((group) => group.managers.length);
}

function focusManagerGroupTemplate(group) {
  return `
    <section class="focus-group">
      <div class="focus-group-head">
        <div>
          <h4>${escapeHtml(group.label || "Focus Managers")}</h4>
          <p>${escapeHtml(group.description || "")}</p>
        </div>
        <span class="tag">${escapeHtml(group.managers.length)} managers</span>
      </div>
      <div class="focus-grid-inner">
        ${group.managers.map(focusManagerTemplate).join("")}
      </div>
    </section>
  `;
}

function focusManagerTemplate(row) {
  const positions = row.top_positions || [];
  const positionHtml = positions.slice(0, 5).map((position) => {
    const label = position.symbol || position.issuer || "Unresolved";
    const portfolio = Number(position.portfolio_weight || 0) > 0
      ? `<span>Portfolio ${escapeHtml(formatWeight(position.portfolio_weight))}</span>`
      : "";
    return `
      <div class="mini-position">
        <strong>${escapeHtml(label)}</strong>
        <span>${escapeHtml(formatWeight(position.fund_weight))}</span>
        ${portfolio}
      </div>
    `;
  }).join("");
  const status = row.status === "ok" ? `Latest filing ${dateOnly(row.latest_filing_date)}` : "No current 13F on file";
  return `
    <article class="focus-card searchable" data-search="${searchAttribute(row)}">
      <div class="focus-title">
        <div>
          <strong>${escapeHtml(row.manager_name || row.manager_key)}</strong>
          <span>${escapeHtml(status)}</span>
        </div>
      </div>
      <div class="focus-metrics">
        ${focusMetricTemplate("13F coverage", row.symbol_coverage_pct)}
        ${focusMetricTemplate("Watchlist overlap", row.thelma_watchlist_pct ?? row.alloiq_watchlist_pct)}
        ${focusMetricTemplate("Top-10 concentration", row.top10_concentration_pct)}
      </div>
      <div class="mini-positions">${positionHtml || empty("No resolved top holdings for this manager.")}</div>
    </article>
  `;
}

function focusMetricTemplate(label, value) {
  return `
    <div>
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(formatPlainPct(value))}</strong>
    </div>
  `;
}

function consensusTemplate(row, maxValue) {
  const width = Math.max(4, ((row.common_value || 0) / maxValue) * 100);
  return `
    <div class="bar-row searchable" data-search="${searchAttribute(row)}">
      <strong>${escapeHtml(row.symbol)}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${width}%"></div></div>
      <div class="metric">${row.common_manager_count || 0} funds</div>
    </div>
  `;
}

function managerTemplate(row) {
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.manager_name || row.manager_key)}</div>
        <div class="metric">${escapeHtml(row.form || "")} | ${escapeHtml(row.filing_date || "")}</div>
      </div>
      <p>Public filing covers positions as of ${escapeHtml(row.report_date || "n/a")}.</p>
    </article>
  `;
}


function formatQuantNumber(value, digits = 2) {
  if (value == null || value === "" || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (n !== 0 && Math.abs(n) < 0.01) {
    return n.toFixed(4);
  }
  return number.format(n);
}

function formatQuantMetric(value, detailFallback = "") {
  if (value == null || value === "" || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (n !== 0 && Math.abs(n) < 0.01) {
    return n.toFixed(4);
  }
  return number.format(n);
}

const QUANT_REQUESTED_WATCHLIST = [
  "NGVT", "NEE", "NXPI", "MSFT", "CRM", "AVGO", "AI", "HPQ", "SO", "DELL",
  "SMCI", "META", "PLTR", "CRWD", "TYL", "NVDA", "AMZN", "AMD", "CDNS", "MU",
  "NET", "ADBE", "JCI", "RGTI", "IBM", "FTNT", "ETR", "NI", "PANW", "CEG",
  "INTC", "PEG", "VST", "SNOW", "QCOM", "TSLA", "UBER", "AAPL", "ORCL", "GOOG",
];

const QUANT_METRIC_CATALOG = [
  { key: "Portfolio_II_Score", label: "Portfolio II Score", group: "Portfolio II", note: "Alpha Vol Target Momentum score" },
  { key: "Portfolio_II_Rank", label: "Portfolio II Rank", group: "Portfolio II" },
  { key: "Portfolio_II_Weight", label: "Portfolio II Weight", group: "Portfolio II" },
  { key: "Rank_In_Portfolio", label: "Rank in Portfolio", group: "Rank" },
  { key: "Portfolio_Rank_Count", label: "Portfolio Rank Count", group: "Rank" },
  { key: "Portfolio_Weight", label: "Portfolio Weight", group: "Rank" },
  { key: "Piotroski_F-Score", label: "Piotroski F-Score", group: "Quality", note: "6.00-9.00 quality band" },
  { key: "Z_Score_Relative_2Y", label: "Z-S Rel 2Y", group: "Z-score", note: "2Y relative to top ETF" },
  { key: "Relative_Z_Score", label: "Relative Z-Score", group: "Z-score", note: "Legacy relative strength z" },
  { key: "Sales_Growth_TTM", label: "Sales Growth TTM", group: "Growth" },
  { key: "Assets_Growth_TTM", label: "Assets Growth TTM", group: "Growth" },
  { key: "Earnings_Growth_TTM", label: "Earnings Growth TTM", group: "Growth" },
  { key: "FCF_Growth_TTM", label: "FCF Growth TTM", group: "Growth" },
  { key: "Revenue", label: "Revenue", group: "Statement" },
  { key: "Cost_Of_Revenue", label: "Cost of Revenue", group: "Statement" },
  { key: "Gross_Profit", label: "Gross Profit", group: "Statement" },
  { key: "Operating_Expenses", label: "Operating Expenses", group: "Statement" },
  { key: "Selling_General_Administrative", label: "SG&A", group: "Statement" },
  { key: "Research_And_Development", label: "Research & Development", group: "Statement" },
  { key: "Operating_Income_Loss", label: "Operating Income (Loss)", group: "Statement" },
  { key: "EBITDA", label: "EBITDA", group: "Statement" },
  { key: "EPS_Diluted", label: "EPS, Diluted", group: "Statement" },
  { key: "Cash_And_Equivalents", label: "Cash and Equivalents", group: "Balance Sheet" },
  { key: "Total_Current_Assets", label: "Total Current Assets", group: "Balance Sheet" },
  { key: "Total_Noncurrent_Assets", label: "Total Noncurrent Assets", group: "Balance Sheet" },
  { key: "Total_Current_Liabilities", label: "Total Current Liabilities", group: "Balance Sheet" },
  { key: "Total_Noncurrent_Liabilities", label: "Total Noncurrent Liabilities", group: "Balance Sheet" },
  { key: "Total_Assets", label: "Total Assets", group: "Balance Sheet" },
  { key: "Total_Liabilities", label: "Total Liabilities", group: "Balance Sheet" },
  { key: "Total_Liabilities_And_Equity", label: "Total Liabilities & Equity", group: "Balance Sheet" },
  { key: "Cash_Ratio", label: "Cash Ratio", group: "Balance Sheet" },
  { key: "Equity_to_Total_Assets", label: "Equity-to-Total-Assets Ratio", group: "Balance Sheet" },
  { key: "PS_Ratio", label: "P/Sales", group: "Valuation" },
  { key: "Price_To_Sales_Max_5Y", label: "Price to Sales Max 5Y", group: "Valuation" },
  { key: "Price_To_Sales_Min_5Y", label: "Price to Sales Min 5Y", group: "Valuation" },
  { key: "Price_To_Sales_Trend_Midpoint_5Y", label: "Price to Sales Trend Midpoint 5Y", group: "Valuation" },
  { key: "EPS_Growth_5Y_Avg", label: "5Y EPS Growth", group: "Valuation" },
  { key: "Long_Term_EPS_Growth_Rate", label: "Long-Term EPS Growth", group: "Valuation" },
  { key: "EPS_Growth_Target_PE", label: "EPS Growth Target P/E", group: "Valuation" },
  { key: "EPS_Growth_Price_Target", label: "EPS Growth Price Target", group: "Valuation" },
  { key: "EPS_Growth_Price_Target_Distance_Pct", label: "Distance to EPS Growth Target", group: "Valuation" },
  { key: "EV_EBITDA", label: "EV/EBITDA", group: "Valuation" },
  { key: "EV_EBITDA_Lower_Trend_5Y", label: "EV/EBITDA Lower Trend 5Y", group: "Valuation" },
  { key: "EV_EBITDA_Trend_Midpoint_5Y", label: "EV/EBITDA Trend Midpoint 5Y", group: "Valuation" },
  { key: "EV_EBITDA_Upper_Trend_5Y", label: "EV/EBITDA Upper Trend 5Y", group: "Valuation" },
  { key: "EV_EBITDA_Implied_Target_Line", label: "EV/EBITDA Implied Target Line", group: "Valuation" },
  { key: "Price_To_Book_Value", label: "Price to Book Value", group: "Valuation" },
  { key: "PE_Ratio", label: "P/E", group: "Valuation" },
  { key: "EV_Sales", label: "EV/Sales", group: "Valuation" },
  { key: "EV_Sales_Lower_Trend_5Y", label: "EV/Sales Lower Trend 5Y", group: "Valuation" },
  { key: "EV_Sales_Trend_Midpoint_5Y", label: "EV/Sales Trend Midpoint 5Y", group: "Valuation" },
  { key: "EV_Sales_Upper_Trend_5Y", label: "EV/Sales Upper Trend 5Y", group: "Valuation" },
  { key: "EV_Sales_Implied_Target_Line", label: "EV/Sales Implied Target Line", group: "Valuation" },
  { key: "EV_FCF", label: "EV/FCF", group: "Valuation" },
  { key: "Return_1w", label: "Returns Absolute 1W", group: "Returns" },
  { key: "Return_3m", label: "Returns Absolute 3M", group: "Returns" },
  { key: "Return_Relative_3m", label: "Returns Relative 3M", group: "Returns" },
  { key: "Return_6m", label: "Returns Absolute 6M", group: "Returns" },
  { key: "Return_Relative_6m", label: "Returns Relative 6M", group: "Returns" },
  { key: "Return_1y", label: "Returns Absolute 1Y", group: "Returns" },
  { key: "Return_Relative_1y", label: "Returns Relative 1Y", group: "Returns" },
  { key: "Return_2y", label: "Returns Absolute 2Y", group: "Returns" },
  { key: "Return_Relative_2y", label: "Returns Relative 2Y", group: "Returns" },
  { key: "Return_YTD", label: "Returns Absolute YTD", group: "Returns" },
  { key: "Return_1d", label: "Returns Absolute 1D", group: "Returns" },
  { key: "MACD_Signal_Daily", label: "MACD Signal Daily", group: "Technical" },
  { key: "MACD_Signal_Weekly", label: "MACD Signal Weekly", group: "Technical" },
  { key: "Stochastic_Oscillator_40D", label: "Stochastic Oscillator 40D", group: "Technical" },
  { key: "Sigma_Score_20D", label: "Sigma Score 20 Days", group: "Technical" },
  { key: "Sigma_Score_200D", label: "Sigma Score 200 Days", group: "Technical" },
  { key: "Sigma_Score_50D", label: "Sigma Score 50 Days", group: "Technical" },
  { key: "Z_Score_Absolute_3M", label: "Z-Score Absolute 3M", group: "Z-score" },
  { key: "Z_Score_Relative_3M", label: "Z-Score Relative 3M", group: "Z-score" },
  { key: "Z_Score_Absolute_2Y", label: "Z-Score Absolute 2Y", group: "Z-score" },
  { key: "Gross_Profit_Margin_Current_Drawdown_5Y", label: "Gross Profit Margin Current Drawdown 5Y", group: "Drawdown" },
  { key: "Max_Drawdown_2Y", label: "Max Drawdown 2Y", group: "Drawdown" },
  { key: "Max_Drawdown_5Y", label: "Max Drawdown 5Y", group: "Drawdown" },
  { key: "Median_Drawdown_5Y", label: "Median Drawdown 5Y", group: "Drawdown" },
  { key: "Current_Rally_5Y", label: "Current Rally 5Y", group: "Drawdown" },
  { key: "Max_Rally_5Y", label: "Max Rally 5Y", group: "Drawdown" },
  { key: "Percent_To_20_DMA", label: "Percent to 20-DMA", group: "Distance" },
  { key: "Percent_To_50_DMA", label: "Percent to 50-DMA", group: "Distance" },
  { key: "Percent_To_100_DMA", label: "Percent to 100-DMA", group: "Distance" },
  { key: "Percent_To_200_DMA", label: "Percent to 200-DMA", group: "Distance" },
  { key: "Realized_Vol_1M", label: "Realized Vol 1M", group: "Volatility" },
  { key: "Realized_Vol_3M", label: "Realized Vol 3M", group: "Volatility" },
  { key: "Realized_Vol_1Y", label: "Realized Vol 1Y", group: "Volatility" },
  { key: "ATR_14D_Pct", label: "Average True Range 14-Days Percent", group: "Volatility" },
  { key: "ATR_30D_Pct", label: "Average True Range 30-Days Percent", group: "Volatility" },
  { key: "Net_Profit_Margin", label: "Net Profit Margin", group: "Profitability" },
  { key: "ROA", label: "Return on Assets", group: "Profitability" },
  { key: "ROE", label: "Return on Equity", group: "Profitability" },
  { key: "Operating_Margin", label: "Operating Margin", group: "Profitability" },
  { key: "ROIC", label: "Return on Invested Capital", group: "Profitability" },
  { key: "ROCE", label: "Return on Capital Employed", group: "Profitability" },
  { key: "SPY_Correlation_200D", label: "SPY Correlation 200D", group: "Correlation" },
  { key: "SPY_Correlation_90D", label: "SPY Correlation 90D", group: "Correlation" },
  { key: "SPY_Correlation_60D", label: "SPY Correlation 60D", group: "Correlation" },
  { key: "SPY_Correlation_20D", label: "SPY Correlation 20D", group: "Correlation" },
  { key: "SPY_Correlation_5D", label: "SPY Correlation 5D", group: "Correlation" },
  { key: "GLD_Correlation_200D", label: "GLD Correlation 200D", group: "Correlation" },
  { key: "GLD_Correlation_90D", label: "GLD Correlation 90D", group: "Correlation" },
  { key: "GLD_Correlation_60D", label: "GLD Correlation 60D", group: "Correlation" },
  { key: "GLD_Correlation_20D", label: "GLD Correlation 20D", group: "Correlation" },
  { key: "GLD_Correlation_5D", label: "GLD Correlation 5D", group: "Correlation" },
  { key: "TLT_Correlation_200D", label: "TLT Correlation 200D", group: "Correlation" },
  { key: "TLT_Correlation_90D", label: "TLT Correlation 90D", group: "Correlation" },
  { key: "TLT_Correlation_60D", label: "TLT Correlation 60D", group: "Correlation" },
  { key: "TLT_Correlation_20D", label: "TLT Correlation 20D", group: "Correlation" },
  { key: "TLT_Correlation_5D", label: "TLT Correlation 5D", group: "Correlation" },
  { key: "DBC_Correlation_200D", label: "DBC Correlation 200D", group: "Correlation" },
  { key: "DBC_Correlation_90D", label: "DBC Correlation 90D", group: "Correlation" },
  { key: "DBC_Correlation_60D", label: "DBC Correlation 60D", group: "Correlation" },
  { key: "DBC_Correlation_20D", label: "DBC Correlation 20D", group: "Correlation" },
  { key: "DBC_Correlation_5D", label: "DBC Correlation 5D", group: "Correlation" },
];

[
  { key: "Industry", label: "Industry", group: "Identity" },
  { key: "Rank_Overall", label: "Rank in Universe", group: "Rank" },
  { key: "Rank_In_Sector", label: "Rank in Sector", group: "Rank" },
  { key: "Rank_In_Industry", label: "Rank in Industry", group: "Rank" },
  { key: "Rank_In_Peer_Group", label: "Rank in Peer Group", group: "Rank" },
  { key: "Analyst_Price_Target", label: "Analyst Price Target", group: "Analyst" },
  { key: "Analyst_Target_High_Price", label: "Analyst Target High", group: "Analyst" },
  { key: "Analyst_Target_Low_Price", label: "Analyst Target Low", group: "Analyst" },
  { key: "Analyst_Target_Median_Price", label: "Analyst Target Median", group: "Analyst" },
  { key: "Analyst_Price_Target_Distance_Pct", label: "Distance to Analyst PT", group: "Analyst" },
  { key: "Analyst_Recommendation_Mean", label: "Analyst Recommendation Mean", group: "Analyst" },
  { key: "Analyst_Strong_Buy_Rating", label: "Analyst Strong Buy Rating", group: "Analyst" },
  { key: "Analyst_Buy_Rating", label: "Analyst Buy Rating", group: "Analyst" },
  { key: "Analyst_Hold_Rating", label: "Analyst Hold Rating", group: "Analyst" },
  { key: "Analyst_Sell_Rating", label: "Analyst Sell Rating", group: "Analyst" },
  { key: "Analyst_Strong_Sell_Rating", label: "Analyst Strong Sell Rating", group: "Analyst" },
  { key: "Revenue_Growth_2Y_Avg", label: "2Y Avg Revenue Growth", group: "Fundamental Baseline" },
  { key: "Gross_Profit_Margin_2Y_Avg", label: "2Y Avg Gross Profit % Revenue", group: "Fundamental Baseline" },
  { key: "Operating_Expenses_To_Revenue_2Y_Avg", label: "2Y Avg OpEx % Revenue", group: "Fundamental Baseline" },
  { key: "Latest_Share_Count", label: "Latest Share Count", group: "Fundamental Baseline" },
  { key: "Share_Count_Growth_YOY", label: "Share Count Growth YoY", group: "Fundamental Baseline" },
  { key: "Price_To_Sales_Median_5Y", label: "Price to Sales Median 5Y", group: "Valuation" },
  { key: "EV_Sales_Median_Proxy", label: "EV/Sales Median Proxy", group: "Valuation" },
  { key: "EV_EBITDA_Median_Proxy", label: "EV/EBITDA Median Proxy", group: "Valuation" },
  { key: "Top_Correlated_ETF_Correlation", label: "Top Correlated ETF Correlation", group: "Correlation" },
  { key: "Return_Relative_1d", label: "Returns Relative 1D", group: "Returns" },
  { key: "Current_Drawdown_2Y", label: "Current Drawdown 2Y", group: "Drawdown" },
  { key: "Average_Drawdown_Days_2Y", label: "Average Drawdown Days 2Y", group: "Drawdown" },
  { key: "Current_Drawdown_Days_2Y", label: "Current Drawdown Days 2Y", group: "Drawdown" },
  { key: "Regression_Z_Score_2Y", label: "Standard Deviation From Trend", group: "Trend" },
  { key: "Medium_Term_Trend_CAGR", label: "Medium-Term Trend CAGR", group: "Trend" },
].forEach((metric) => {
  if (!QUANT_METRIC_CATALOG.some((existing) => existing.key === metric.key)) {
    QUANT_METRIC_CATALOG.push(metric);
  }
});

const QUANT_METRIC_BY_KEY = new Map(QUANT_METRIC_CATALOG.map((metric) => [metric.key, metric]));

function quantMetricLabel(key) {
  return QUANT_METRIC_BY_KEY.get(key)?.label || labelize(key);
}

function quantMetricValue(row, key) {
  const value = row?.[key];
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

function quantMetricRows(rows, key) {
  return rows.filter((row) => quantMetricValue(row, key) != null);
}

function quantMetricFormat(key, value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  if (/Z_Score|Relative_Z|Sigma|Regression_Z/.test(key)) {
    return number.format(n);
  }
  if (/Share_Count|Shares|Latest_Share_Count/.test(key) && !/Growth/.test(key)) {
    return compactNumber.format(n);
  }
  if (/Days|Rank|Count/.test(key) && !/Growth/.test(key)) {
    return formatQuantNumber(n, 0);
  }
  if (/PE_Ratio|PS_Ratio|EV_EBITDA|EV_Sales|EV_FCF|Price_To_Sales|Price_To_Book_Value|Cash_Ratio|Equity_to_Total_Assets|EPS_Growth_Target_PE/.test(key)) {
    return formatQuantNumber(n, Math.abs(n) >= 100 ? 1 : 2);
  }
  if (/^EPS_Growth_Price_Target$/.test(key)) {
    return moneyCompact.format(n);
  }
  if (/Return|Growth|Margin|Yield|DMA|Vol|ATR|Drawdown|Rally|Correlation|ROA|ROE|ROIC|ROCE|Stochastic|Medium_Term_Trend_CAGR|To_Revenue/.test(key)) {
    return `${n.toFixed(Math.abs(n) >= 100 ? 1 : 2)}%`;
  }
  if (/Revenue|Gross_Profit$|Assets|Liabilities|Cash_And_Equivalents|Free_Cash_Flow|Cost_Of_Revenue|Operating_Expenses|Operating_Income_Loss|Research_And_Development|Selling_General|^EBITDA$|EPS_Diluted|Analyst_Price_Target|Analyst_Target|EPS_Growth_Price_Target/.test(key)) {
    return moneyCompact.format(n);
  }
  return formatQuantNumber(n, Math.abs(n) >= 100 ? 1 : 2);
}

function quantMetricStats(rows, key) {
  const vals = quantMetricRows(rows, key).map((row) => quantMetricValue(row, key));
  if (!vals.length) return { count: 0, avg: null, min: null, max: null };
  const sorted = [...vals].sort((a, b) => a - b);
  return {
    count: vals.length,
    avg: vals.reduce((sum, value) => sum + value, 0) / vals.length,
    min: sorted[0],
    max: sorted[sorted.length - 1],
  };
}

function renderQuantMetricExplorer(block, rows) {
  const chips = document.getElementById("quantMetricHighlights");
  const xSelect = document.getElementById("quantMetricXSelect");
  const ySelect = document.getElementById("quantMetricYSelect");
  const summary = document.getElementById("quantMetricSummary");
  const table = document.getElementById("quantMetricTable");
  if (!chips && !xSelect && !ySelect && !summary && !table) return;

  const rankingRows = filterItems(rows || []);
  const keySet = new Set(rankingRows.flatMap((row) => Object.keys(row || {})));
  const pinnedMetricKeys = new Set([
    "Z_Score_Absolute_2Y",
    "Z_Score_Relative_2Y",
    "Sales_Growth_TTM",
    "Earnings_Growth_TTM",
    "Piotroski_F-Score",
  ]);
  const options = QUANT_METRIC_CATALOG.filter((metric) => keySet.has(metric.key) || pinnedMetricKeys.has(metric.key));
  const optionHtml = options
    .map((metric) => `<option value="${escapeAttribute(metric.key)}">${escapeHtml(metric.label)} · ${escapeHtml(metric.group)}</option>`)
    .join("");

  const defaultX = options.some((metric) => metric.key === "Z_Score_Absolute_2Y") ? "Z_Score_Absolute_2Y" : "Relative_Z_Score";
  const defaultY = options.some((metric) => metric.key === "Z_Score_Relative_2Y") ? "Z_Score_Relative_2Y" : "Piotroski_F-Score";
  state.quantMetricX = state.quantMetricX || defaultX;
  state.quantMetricY = state.quantMetricY || defaultY;

  [xSelect, ySelect].forEach((select, index) => {
    if (!select) return;
    const selected = index === 0 ? state.quantMetricX : state.quantMetricY;
    select.innerHTML = optionHtml;
    select.value = options.some((metric) => metric.key === selected) ? selected : (index === 0 ? defaultX : defaultY);
    if (!select.dataset.wired) {
      select.dataset.wired = "1";
      select.addEventListener("change", () => {
        state.quantMetricX = xSelect?.value || defaultX;
        state.quantMetricY = ySelect?.value || defaultY;
        renderQuantMetricExplorer(block, rankingRows);
      });
    }
  });

  const loadedWatch = QUANT_REQUESTED_WATCHLIST.filter((symbol) => rankingRows.some((row) => row.Ticker === symbol));
  const highlightKeys = ["Piotroski_F-Score", "Z_Score_Relative_2Y", "Sales_Growth_TTM", "Earnings_Growth_TTM", "FCF_Growth_TTM", "SPY_Correlation_200D"];
  if (chips) {
    chips.innerHTML = [
      `<article class="metric-chip metric-chip-watch"><span>Tracked names loaded</span><strong>${loadedWatch.length}/${QUANT_REQUESTED_WATCHLIST.length}</strong><small>${escapeHtml(loadedWatch.slice(0, 8).join(", ") || "Next quant run will fill this watchlist")}</small></article>`,
      ...highlightKeys.map((key) => {
        const stats = quantMetricStats(rankingRows, key);
        const metric = QUANT_METRIC_BY_KEY.get(key);
        return `
          <button class="metric-chip" type="button" data-metric="${escapeAttribute(key)}">
            <span>${escapeHtml(metric?.label || key)}</span>
            <strong>${quantMetricFormat(key, stats.avg)}</strong>
            <small>${stats.count ? `${stats.count} names · avg` : "Not in current snapshot"}</small>
          </button>
        `;
      }),
    ].join("");
    chips.querySelectorAll("button[data-metric]").forEach((button) => {
      button.addEventListener("click", () => {
        state.quantMetricY = button.dataset.metric || defaultY;
        renderQuantMetricExplorer(block, rankingRows);
      });
    });
  }

  const xKey = xSelect?.value || state.quantMetricX || defaultX;
  const yKey = ySelect?.value || state.quantMetricY || defaultY;
  const xStats = quantMetricStats(rankingRows, xKey);
  const yStats = quantMetricStats(rankingRows, yKey);
  if (summary) {
    summary.innerHTML = [
      { label: `X · ${quantMetricLabel(xKey)}`, value: quantMetricFormat(xKey, xStats.avg), detail: `${xStats.count} names with data` },
      { label: `Y · ${quantMetricLabel(yKey)}`, value: quantMetricFormat(yKey, yStats.avg), detail: `${yStats.count} names with data` },
      { label: "Piotroski quality band", value: "6.00 - 9.00", detail: "Higher quality filter" },
      { label: "Watchlist coverage", value: `${loadedWatch.length}/${QUANT_REQUESTED_WATCHLIST.length}`, detail: "Requested names in current score run" },
    ].map(kpiTemplate).join("");
  }

  if (table) {
    const candidateRows = rankingRows
      .filter((row) => QUANT_REQUESTED_WATCHLIST.includes(row.Ticker) || quantMetricValue(row, yKey) != null || quantMetricValue(row, xKey) != null)
      .sort((a, b) => {
        const aWatch = QUANT_REQUESTED_WATCHLIST.includes(a.Ticker) ? 1 : 0;
        const bWatch = QUANT_REQUESTED_WATCHLIST.includes(b.Ticker) ? 1 : 0;
        if (aWatch !== bWatch) return bWatch - aWatch;
        return (quantMetricValue(b, yKey) ?? -Infinity) - (quantMetricValue(a, yKey) ?? -Infinity);
      })
      .slice(0, 80);
    table.innerHTML = candidateRows.length
      ? `
        <div class="core-table-wrap">
          <table class="core-position-table">
            <thead>
              <tr>
                <th>Ticker</th>
                <th>Name</th>
                <th>Sector</th>
                <th>${escapeHtml(quantMetricLabel(xKey))}</th>
                <th>${escapeHtml(quantMetricLabel(yKey))}</th>
                <th>Piotroski</th>
                <th>Z-S Rel 2Y</th>
                <th>Top ETF</th>
              </tr>
            </thead>
            <tbody>
              ${candidateRows.map((row) => `
                <tr class="searchable${QUANT_REQUESTED_WATCHLIST.includes(row.Ticker) ? " row-highlight" : ""}" data-search="${searchAttribute(row)}">
                  <td><strong>${escapeHtml(row.Ticker || "")}</strong></td>
                  <td>${escapeHtml(row.Name || "")}</td>
                  <td>${escapeHtml(labelize(row.Sector || ""))}</td>
                  <td>${quantMetricFormat(xKey, quantMetricValue(row, xKey))}</td>
                  <td>${quantMetricFormat(yKey, quantMetricValue(row, yKey))}</td>
                  <td>${quantMetricFormat("Piotroski_F-Score", quantMetricValue(row, "Piotroski_F-Score"))}</td>
                  <td>${quantMetricFormat("Z_Score_Relative_2Y", quantMetricValue(row, "Z_Score_Relative_2Y"))}</td>
                  <td>${escapeHtml(row.Top_Correlated_ETF || row.Best_Factor || "—")}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `
      : empty("No metric rows available in this snapshot.");
  }
}

function quantTextValue(row, key, fallback = "—") {
  const value = row?.[key];
  if (value == null || value === "") return fallback;
  return String(value);
}

function quantRankValue(row, rankKey, countKey) {
  const rank = quantMetricValue(row, rankKey);
  const count = quantMetricValue(row, countKey);
  if (rank == null) return "—";
  return count == null ? `#${formatQuantNumber(rank, 0)}` : `${formatQuantNumber(rank, 0)} / ${formatQuantNumber(count, 0)}`;
}

function quantAverage(rows, key) {
  const values = rows.map((row) => quantMetricValue(row, key)).filter((value) => value != null);
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
}

function quantMode(rows, key) {
  const counts = new Map();
  rows.forEach((row) => {
    const value = quantTextValue(row, key, "");
    if (!value) return;
    counts.set(value, (counts.get(value) || 0) + 1);
  });
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || "—";
}

function renderQuantSignalContext(block, rows) {
  const kpis = document.getElementById("quantContextKpis");
  const table = document.getElementById("quantContextTable");
  if (!kpis && !table) return;

  const rankingRows = filterItems(rows || []);
  const watchRows = rankingRows.filter((row) => QUANT_REQUESTED_WATCHLIST.includes(row.Ticker));
  const contextRows = (watchRows.length ? watchRows : rankingRows)
    .slice()
    .sort((a, b) => {
      const aWatch = QUANT_REQUESTED_WATCHLIST.includes(a.Ticker) ? 0 : 1;
      const bWatch = QUANT_REQUESTED_WATCHLIST.includes(b.Ticker) ? 0 : 1;
      if (aWatch !== bWatch) return aWatch - bWatch;
      return (quantMetricValue(a, "Rank_Overall") ?? Infinity) - (quantMetricValue(b, "Rank_Overall") ?? Infinity);
    })
    .slice(0, 80);

  const sentiment = block.market_sentiment || {};
  const dataQuality = block.data_quality || {};
  const mostMissingStock = Array.isArray(dataQuality.stocks_most_missing) ? dataQuality.stocks_most_missing[0] : null;
  const missingByTicker = new Map(
    (dataQuality.stocks_most_missing || []).map((row) => [String(row.ticker || "").toUpperCase(), row])
  );
  const sentimentLatest = sentiment.latest == null ? null : Number(sentiment.latest);
  const analystRows = rankingRows.filter((row) => quantMetricValue(row, "Analyst_Price_Target_Distance_Pct") != null);
  const drawdownRows = rankingRows.filter((row) => quantMetricValue(row, "Current_Drawdown_2Y") != null);
  const strongSellCount = rankingRows.filter((row) => Number(row.Analyst_Strong_Sell_Rating || 0) > 0).length;

  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Median sentiment",
        value: sentimentLatest == null ? "—" : `${sentimentLatest.toFixed(1)}%K`,
        detail: sentiment.status === "ok"
          ? `Top ${sentiment.sample_size || 0}/${sentiment.target_sample_size || 750} processed names · upper ${quantMetricFormat("Stochastic_Oscillator_40D", sentiment.upper_limit)} · lower ${quantMetricFormat("Stochastic_Oscillator_40D", sentiment.lower_limit)}`
          : (sentiment.reason || "Pending next quant run"),
      },
      {
        label: "Analyst PT gap",
        value: quantMetricFormat("Analyst_Price_Target_Distance_Pct", quantAverage(analystRows, "Analyst_Price_Target_Distance_Pct")),
        detail: `${analystRows.length} names with target data · ${strongSellCount} strong-sell flags`,
      },
      {
        label: "Median drawdown",
        value: quantMetricFormat("Current_Drawdown_2Y", quantAverage(drawdownRows, "Current_Drawdown_2Y")),
        detail: `${drawdownRows.length} names with 2Y drawdown context`,
      },
      {
        label: "Dominant top ETF",
        value: quantMode(contextRows, "Top_Correlated_ETF"),
        detail: "Top absolute rolling correlation in the quant ETF set",
      },
      {
        label: "Sparse columns dropped",
        value: String(dataQuality.dropped_column_count || 0),
        detail: `Missing threshold ${dataQuality.sparse_column_threshold_pct == null ? "n/a" : `${dataQuality.sparse_column_threshold_pct}%`} · epoch fields ${dataQuality.epoch_columns_converted?.length || 0}`,
      },
      {
        label: "Most missing stock",
        value: mostMissingStock?.ticker || "—",
        detail: mostMissingStock ? `${mostMissingStock.missing_pct}% missing before cleanup` : "No missingness audit in this snapshot",
      },
    ].map(kpiTemplate).join("");
  }

  if (!table) return;
  table.innerHTML = contextRows.length
    ? `
      <div class="core-table-wrap quant-context-wrap">
        <table class="core-position-table quant-context-table">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Analyst</th>
              <th>PT Gap</th>
              <th>Top ETF</th>
              <th>Rank</th>
              <th>Sector Rank</th>
              <th>Z Abs 2Y</th>
              <th>Z Rel 2Y</th>
              <th>Rev 2Y</th>
              <th>Gross %</th>
              <th>OpEx %</th>
              <th>Drawdown</th>
              <th>DD Days</th>
              <th>EV/Sales</th>
              <th>Trend</th>
              <th>Missing</th>
            </tr>
          </thead>
          <tbody>
            ${contextRows.map((row) => `
              <tr class="searchable${QUANT_REQUESTED_WATCHLIST.includes(row.Ticker) ? " row-highlight" : ""}" data-search="${searchAttribute(row)}">
                <td><strong>${escapeHtml(row.Ticker || "")}</strong></td>
                <td>${escapeHtml(quantTextValue(row, "Analyst_Recommendation_Label"))}</td>
                <td>${quantMetricFormat("Analyst_Price_Target_Distance_Pct", quantMetricValue(row, "Analyst_Price_Target_Distance_Pct"))}</td>
                <td>${escapeHtml(quantTextValue(row, "Top_Correlated_ETF"))}</td>
                <td>${escapeHtml(quantRankValue(row, "Rank_Overall", "Universe_Rank_Count"))}</td>
                <td>${escapeHtml(quantRankValue(row, "Rank_In_Sector", "Sector_Rank_Count"))}</td>
                <td>${quantMetricFormat("Z_Score_Absolute_2Y", quantMetricValue(row, "Z_Score_Absolute_2Y"))}</td>
                <td>${quantMetricFormat("Z_Score_Relative_2Y", quantMetricValue(row, "Z_Score_Relative_2Y"))}</td>
                <td>${quantMetricFormat("Revenue_Growth_2Y_Avg", quantMetricValue(row, "Revenue_Growth_2Y_Avg"))}</td>
                <td>${quantMetricFormat("Gross_Profit_Margin_2Y_Avg", quantMetricValue(row, "Gross_Profit_Margin_2Y_Avg"))}</td>
                <td>${quantMetricFormat("Operating_Expenses_To_Revenue_2Y_Avg", quantMetricValue(row, "Operating_Expenses_To_Revenue_2Y_Avg"))}</td>
                <td>${quantMetricFormat("Current_Drawdown_2Y", quantMetricValue(row, "Current_Drawdown_2Y"))}</td>
                <td>${quantMetricFormat("Current_Drawdown_Days_2Y", quantMetricValue(row, "Current_Drawdown_Days_2Y"))}</td>
                <td>${quantMetricFormat("EV_Sales", quantMetricValue(row, "EV_Sales"))}</td>
                <td>${escapeHtml(quantTextValue(row, "Medium_Term_Trend_Label"))}</td>
                <td>${escapeHtml(missingByTicker.get(String(row.Ticker || "").toUpperCase())?.missing_pct == null ? "—" : `${formatQuantNumber(missingByTicker.get(String(row.Ticker || "").toUpperCase()).missing_pct, 1)}%`)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `
    : empty("Signal context will appear after the next quant snapshot includes the expanded fields.");
}

function renderQuant() {
  const block = state.payload?.quant || {};
  const statusEl = document.getElementById("quantStatus");
  const setHtml = (id, html) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = html;
  };

  if (statusEl) {
    if (block.status === "ok") {
      const built = block.built_on ? dateTimeShort(block.built_on) : "n/a";
      const requested = block.universe_requested || block.universe_size || 0;
      const skipped = (block.skipped_symbols || block.failed_tickers || []).length;
      const skipNote = skipped ? ` · ${skipped} skipped (warrants/prefs/no data)` : "";
      statusEl.textContent = `Live data through ${block.as_of || "n/a"} · ${block.processed_count || 0}/${requested} scored${skipNote} · built ${built}`;
    } else if (block.status === "skipped") {
      statusEl.textContent = block.reason || "Quant analysis not built yet. Run: python3 -m invest pipeline --mode live --kind weekly";
    } else {
      statusEl.textContent = block.reason || `Quant status: ${block.status || "unknown"}`;
    }
  }

  if (block.status !== "ok") {
    const msg = empty(block.reason || "Quant block unavailable in this snapshot.");
    setHtml("quantKpis", "");
    setHtml("quantVolRegime", msg);
    setHtml("quantTurbulence", msg);
    setHtml("quantGwTable", msg);
    setHtml("quantRankTable", msg);
    setHtml("quantFactorTable", msg);
    setHtml("quantWeightsTable", msg);
    setHtml("quantMetricHighlights", "");
    setHtml("quantMetricSummary", "");
    setHtml("quantMetricTable", msg);
    setHtml("quantContextKpis", "");
    setHtml("quantContextTable", msg);
    setHtml("quantTopIrKpis", "");
    setHtml("quantTopIrTable", msg);
    setHtml("quantPortfolioIITable", msg);
    return;
  }

  const rankingRows = Array.isArray(block.rankings) ? block.rankings : [];
  const rankings = filterItems(rankingRows);
  renderQuantMetricExplorer(block, rankings);
  renderQuantSignalContext(block, rankings);
  const metrics = block.strategy_metrics || {};
  const alphaGate = block.alpha_gate || {};
  const modelSizingGate = block.model_sizing_gate || {};
  const malvGate = block.malv_gate || {};
  const fallbackSizingAllowed =
    Boolean(alphaGate.pass) &&
    !Boolean(alphaGate.score_sign_corrected) &&
    Number(metrics.quintile_spread_21d || 0) > 0 &&
    malvGate.pass === true;
  const sizingAllowed = typeof modelSizingGate.sizing_allowed === "boolean"
    ? modelSizingGate.sizing_allowed
    : fallbackSizingAllowed;
  const signAudit = block.sign_audit || {};
  const malvRaw = metrics.malv_raw ?? metrics.malv;
  const malvHealth = metrics.malv_health || "unknown";
  const icInsufficient = metrics.ic_insufficient_sample === true;
  const icDisplay = icInsufficient
    ? "—"
    : metrics.ic != null
      ? metrics.ic
      : null;
  const malvDetail =
    malvGate.pass === false && malvGate.reason === "malv_below_threshold"
      ? `MALV ${malvRaw} < 0.05 — full-cov optimizer off; inverse-vol risk-parity fallback`
      : malvHealth === "healthy"
        ? "Covariance matrix healthy (MALV ≥ 0.05)"
        : malvHealth === "low"
          ? "Low MALV — denoised cov still thin; target ≥ 0.05"
          : malvRaw == null
            ? "MALV unavailable — need aligned return days for risk book"
            : "Covariance denoising health";
  const icDetail = icInsufficient
    ? `Need ≥${metrics.ic_walk_forward_min_obs || 12} OOS months (have ${metrics.ic_walk_forward_obs || 0}) — headline IC withheld`
    : alphaGate.score_sign_corrected
      ? `OOS IC ${metrics.ic_walk_forward_oos} over ${metrics.ic_walk_forward_obs} months (sign corrected) · ${signAudit.composite_sign || ""}`
      : metrics.ic_walk_forward_obs
        ? `Walk-forward OOS monthly IC (${metrics.ic_walk_forward_obs} months)`
        : "IC unavailable";
  setHtml(
    "quantKpis",
    [
      [
        infoLabelTemplate(
          "Signal quality",
          "Signal quality",
          "This is the walk-forward out-of-sample information coefficient. It asks whether higher-ranked stocks later outperformed lower-ranked ones in unseen periods."
        ),
        icDisplay,
        "Does the model's ranking actually work in fresh data?",
        icDetail,
      ],
      [
        infoLabelTemplate(
          "Top vs bottom basket",
          "Top vs bottom basket",
          "Compares the average return of the highest-ranked basket with the lowest-ranked basket. Bigger positive spread means the ranking is separating winners from losers."
        ),
        metrics.ic_quintile_ls,
        "How much better the model's favorites did than its least-favored names.",
        metrics.quintile_spread_21d != null
          ? `Q5−Q1 mean spread ${formatPct(metrics.quintile_spread_21d)} (21d)`
          : "Long-short quintile spread",
      ],
      [
        infoLabelTemplate(
          "Model basket edge",
          "Risk-adjusted book edge",
          "IR means information ratio: active return divided by tracking error versus SPY. Higher means a steadier edge after accounting for volatility."
        ),
        metrics.ir,
        "Risk-adjusted edge of the model's selected basket versus SPY.",
        metrics.risk_book_size
          ? `Top ${metrics.risk_book_size} names · ${
              metrics.sizing_method === "inverse_vol_fallback"
                ? "inv-vol risk-parity fallback (MALV low)"
                : "inv-vol vs SPY"
            }`
          : "risk book vs SPY (book ≤ 0.25×window)",
      ],
      [
        infoLabelTemplate(
          "Current portfolio edge",
          "Current portfolio edge",
          "This applies the same IR idea to the current portfolio weights, so you can compare the live portfolio with the model basket on a like-for-like basis."
        ),
        metrics.ir_gw_overlay,
        "How the current portfolio stacks up against SPY on a risk-adjusted basis.",
        "Long-only current weights vs SPY",
      ],
      [
        infoLabelTemplate(
          "Style signal check",
          "Style signal check",
          "Shows whether basic quality, value, and momentum ingredients still have predictive power inside this universe."
        ),
        metrics.ic_quality_value_63d,
        "Quick health check on the factor ingredients feeding the model.",
        `Sector-neutral: Q/V 63d ${formatQuantMetric(metrics.ic_quality_value_63d)} · Mom 21d ${formatQuantMetric(metrics.ic_momentum_21d)}`,
      ],
      [
        infoLabelTemplate(
          "Sizing permission",
          "Sizing permission",
          "The model only allows portfolio sizing when its validation checks are good enough. Blocked means keep the diagnostics, but do not trust weights."
        ),
        sizingAllowed ? "Open" : "Blocked",
        "Can the model turn signals into portfolio weights right now?",
        modelSizingGate.detail || modelSizingGate.reason || alphaGate.detail || alphaGate.reason || "Sizing requires positive OOS IC, top/bottom spread, and MALV",
      ],
      [
        infoLabelTemplate(
          "Diversification quality",
          "Diversification quality",
          "MALV is a covariance health check. If it is too low, the optimizer falls back to a simpler inverse-volatility method instead of trusting a weak risk matrix."
        ),
        malvRaw,
        "How reliable the model's diversification math is in this run.",
        malvDetail,
      ],
      [
        infoLabelTemplate(
          "Model basket size",
          "Model basket size",
          "This limits how many names can enter the risk book so the signal is not diluted by too many weak ideas."
        ),
        metrics.risk_book_cap,
        "Maximum number of names allowed in the active model basket.",
        `${metrics.corr_window_days || 250}d cov window · ${metrics.risk_book_size || 0} names`,
      ],
      [
        infoLabelTemplate(
          "Names scored",
          "Names scored",
          "This is the investable universe the model managed to process after removing names with missing or unusable data."
        ),
        block.processed_count,
        "How many liquid names the model actually scored in this run.",
        `${block.universe_requested || block.universe_size || 0} liquid names scored`,
      ],
    ]
      .map(([labelHtml, value, detail, explain]) =>
        kpiTemplate({
          labelHtml,
          value: formatQuantMetric(value),
          detail,
          detailHtml: explain ? `${escapeHtml(detail)} ${infoButtonTemplate(String(detail).replace(/<[^>]+>/g, ""), explain)}` : undefined,
        })
      )
      .join("")
  );

  const topIrRows = filterItems((block.top_ir_book || []).map((row) => enrichWithFlowData(row)));
  const topIrWithFlow = topIrRows.filter(
    (row) => row.flow_dpi_pct != null || row.flow_pct_bot != null || row.flow_buy_ratio != null
  );
  const topIrFlowPressureValues = topIrRows
    .map((row) => Number(row.flow_dpi_pct ?? row.flow_pct_bot))
    .filter(Number.isFinite);
  const avgDpi =
    topIrFlowPressureValues.length > 0
      ? topIrFlowPressureValues.reduce((sum, value) => sum + value, 0) / topIrFlowPressureValues.length
      : null;
  const buyFlowCount = topIrRows.filter(
    (row) => String(flowSignalForRow(row, { mode: state.flowSignalMode })).toLowerCase() === "buy"
  ).length;
  const topIrFlowCoverage = block.top_ir_flow_coverage || {};
  const topIrFlowCovered = Number(topIrFlowCoverage.with_dpi ?? topIrWithFlow.length);
  const topIrFlowTotal = Number(topIrFlowCoverage.total ?? topIrRows.length);
  const topIrFlowCoverageText = topIrFlowTotal
    ? `${topIrFlowCovered}/${topIrFlowTotal} names have FINRA/DPI rows.`
    : "Flow coverage is unavailable in this snapshot.";
  setHtml(
    "quantTopIrKpis",
    [
      [
        infoLabelTemplate(
          "Names shown",
          "Names shown",
          "The table shows the top part of the model basket so you can inspect the strongest names without scanning the full universe."
        ),
        topIrRows.length,
        "How many top-ranked names are shown in the table.",
      ],
      [
        infoLabelTemplate(
          "Typical edge",
          "Typical edge",
          "Median IR gives the middle risk-adjusted edge in the displayed list, which is often more stable than the single best name."
        ),
        topIrRows.length
          ? topIrRows.map((r) => Number(r.ir || 0)).sort((a, b) => a - b)[Math.floor(topIrRows.length / 2)]
          : null,
        "Middle-of-the-pack risk-adjusted edge across this table.",
      ],
      [
        infoLabelTemplate(
          "Average flow pressure",
          "Average flow pressure",
          "DPI is a FINRA/TRF buy-versus-sell pressure signal. Higher values mean stronger buying pressure in off-exchange trading."
        ),
        avgDpi,
        `Average institutional flow pressure across covered names. ${topIrFlowCoverageText}`,
        (value) => (value == null ? "—" : `${Number(value).toFixed(1)}%`),
      ],
      [
        infoLabelTemplate(
          "Buy flow tags",
          "Buy flow tags",
          "Counts how many names in the displayed list currently fall in the model's buy-lean flow band."
        ),
        buyFlowCount,
        `How many names currently carry a positive flow tag. ${topIrFlowCoverageText}`,
      ],
    ]
      .map(([labelHtml, value, detail, valueFormatter]) =>
        kpiTemplate({
          labelHtml,
          value: valueFormatter ? valueFormatter(value) : formatQuantMetric(value),
          detail,
        })
      )
      .join("")
  );
  setHtml(
    "quantTopIrTable",
    topIrRows.length ? quantTopIrTable(topIrRows) : empty("Top IR book unavailable — rerun postmarket/weekly quant refresh.")
  );
  const portfolioII = quantPortfolioIIBlock(block);
  const rawPortfolioIIRows = quantPortfolioIIRows(block, rankingRows);
  const portfolioIIRows = filterItems(rawPortfolioIIRows);
  setHtml(
    "quantPortfolioIITable",
    rawPortfolioIIRows.length && portfolioIIRows.length
      ? quantPortfolioIITable(portfolioIIRows, portfolioII)
      : rawPortfolioIIRows.length
        ? empty("No Portfolio II names match this search.")
        : empty(portfolioII.reason || "Portfolio II will appear after the next quant snapshot.")
  );

  const rawGwRows = quantCurrentPortfolioRows(block, rankingRows);
  const gwRows = filterItems(rawGwRows);
  setHtml(
    "quantGwTable",
    rawGwRows.length && gwRows.length
      ? quantGwTable(gwRows)
      : rawGwRows.length
        ? empty("No current holdings match this search.")
        : empty("No current holdings scored in this run.")
  );

  const vol = block.vol_regime || {};
  const volRows = filterItems(vol.regimes || []);
  setHtml(
    "quantVolRegime",
    volRows.length
      ? quantRegimeTable(volRows)
      : empty(vol.reason || "No volatility regime rows.")
  );

  const turb = block.turbulence || {};
  const eventProb = turb.event_probability;
  const eventPct =
    eventProb == null
      ? "—"
      : formatPct(Number(eventProb) <= 1 ? Number(eventProb) * 100 : Number(eventProb));
  const turbCollapse = turb.hmm_collapse || {};
  setHtml(
    "quantTurbulence",
    turb.status === "ok"
      ? `<div class="kpi-grid">${[
          kpiTemplate({ label: "Event regime probability", value: eventPct, detail: `HMM on ${turb.turbulence_years || 5}y sector turbulence` }),
          kpiTemplate({
            label: "Regime signal",
            value: turb.regime_label || (eventProb != null && Number(eventProb) >= 0.5 ? "Elevated" : "Normal"),
            detail: turbCollapse.collapsed
              ? `HMM collapsed (${((turbCollapse.pinned_frac || 0) * 100).toFixed(0)}% months pinned)`
              : "Semantic label from turbulence HMM",
          }),
        ].join("")}</div>`
      : empty(turb.reason || "Turbulence unavailable.")
  );

  setHtml(
    "quantRankTable",
    rankings.length ? quantRankingTable(rankings) : empty("No ranking rows match this search.")
  );

  const factors = filterItems(block.factor_weights || []);
  setHtml(
    "quantFactorTable",
    factors.length
      ? quantFactorTable(factors)
      : empty("Factor stability engine returned no weights; default weights may still drive scores.")
  );

  const rawWeights = quantPortfolioWeightRows(block);
  const weights = filterItems(rawWeights);
  const weightsNote =
    metrics.sizing_method === "inverse_vol_fallback"
      ? `<p class="curve-note">Covariance matrix degenerate (MALV ${malvRaw} &lt; 0.05); weights use an inverse-vol risk-parity fallback (diagonal only, no matrix inversion) instead of the full optimizer.</p>`
      : rawWeights.source === "portfolio_ii"
        ? `<p class="curve-note">Model portfolio weights are unavailable in this snapshot; showing Portfolio II weights from the Alpha Vol Target Momentum profile.</p>`
        : rawWeights.source === "top_ir_book"
          ? `<p class="curve-note">Model portfolio weights are reconstructed from the Top IR risk-book weights in this snapshot.</p>`
          : "";
  setHtml(
    "quantWeightsTable",
    rawWeights.length && weights.length
      ? quantWeightsTable(weights) + weightsNote
      : rawWeights.length
        ? empty("No portfolio weights match this search.")
        : empty("No portfolio weights computed.")
  );
}

function renderCommodityCycle() {
  const block = state.payload?.commodity_cycle || {};
  const setHtml = (id, html) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = html;
  };
  const statusEl = document.getElementById("commodityCycleStatus");
  if (statusEl) {
    statusEl.textContent =
      block.status === "ok"
        ? `${block.summary || "Commodity earnings-cycle screen ready."} As of ${block.as_of || "n/a"}.`
        : block.summary || "Commodity earnings-cycle screen unavailable in this snapshot.";
  }

  if (block.status !== "ok") {
    const msg = empty(block.summary || "Run the weekly/postmarket pipeline to populate commodity-cycle signals.");
    setHtml("commodityCycleKpis", "");
    setHtml("commodityOverList", msg);
    setHtml("commodityUnderList", msg);
    return;
  }

  const exposureText = Object.entries(block.exposure_counts || {})
    .slice(0, 4)
    .map(([key, value]) => `${labelize(key)} ${value}`)
    .join(" | ");
  setHtml(
    "commodityCycleKpis",
    [
      kpiTemplate({
        label: "Screened names",
        value: block.universe_count || 0,
        detail: `${block.published_count || 0} published candidates`,
      }),
      kpiTemplate({
        label: "Over-earning",
        value: (block.over_earning || []).length,
        detail: "High margins plus hot commodity tape",
      }),
      kpiTemplate({
        label: "Under-earning",
        value: (block.under_earning || []).length,
        detail: "Weak margins plus cold commodity tape",
      }),
      kpiTemplate({
        label: "Top exposures",
        value: exposureText || "n/a",
        detail: "Primary commodity buckets in this screen",
      }),
    ].join("")
  );

  const over = filterItems(block.over_earning || []);
  const under = filterItems(block.under_earning || []);
  setHtml(
    "commodityOverList",
    over.length
      ? over.slice(0, 16).map((row) => commodityCycleCard(row)).join("")
      : empty("No peak-cycle over-earning candidates in this snapshot.")
  );
  setHtml(
    "commodityUnderList",
    under.length
      ? under.slice(0, 16).map((row) => commodityCycleCard(row)).join("")
      : empty("No trough-cycle under-earning candidates in this snapshot.")
  );
}

function commodityCycleCard(row) {
  const tape = row.commodity_tape || {};
  const metrics = row.metrics || {};
  const isOver = row.direction === "over_earning_watch";
  const toneClass = isOver ? "negative" : "positive";
  const title = isOver ? "Over-earning risk" : "Under-earning recovery";
  const tapeLine = [
    tape.label || row.primary_exposure_label,
    tape.phase ? `phase ${labelize(tape.phase)}` : "",
    tape.three_month_pct == null ? "" : `3M ${formatPct(tape.three_month_pct)}`,
    tape.one_year_pct == null ? "" : `1Y ${formatPct(tape.one_year_pct)}`,
  ].filter(Boolean).join(" | ");
  const metricLine = [
    metrics.operating_margin == null ? "" : `Op margin ${formatPct(metrics.operating_margin)}`,
    metrics.net_margin == null ? "" : `Net margin ${formatPct(metrics.net_margin)}`,
    metrics.fcf_yield == null ? "" : `FCF yield ${formatPct(metrics.fcf_yield)}`,
    metrics.alpha_score == null ? "" : `Alpha ${number.format(metrics.alpha_score)}`,
  ].filter(Boolean).join(" | ");

  return `
    <article class="idea research-card searchable" data-search="${searchAttribute(row)}">
      <h3>
        <span>${escapeHtml(row.symbol || "Symbol")}</span>
        <span class="tag ${toneClass}">${escapeHtml(title)}</span>
      </h3>
      <p><strong>${escapeHtml(row.name || row.sector || row.primary_exposure_label || "")}</strong></p>
      <p>${escapeHtml(row.thesis || "")}</p>
      <p><strong>Next work:</strong> ${escapeHtml(row.next_work || "")}</p>
      <div class="tags">
        <span class="tag">Cycle score ${escapeHtml(number.format(Number(row.cycle_score || 0)))}</span>
        <span class="tag">${escapeHtml(row.primary_exposure_label || labelize(row.primary_exposure || ""))}</span>
        <span class="tag">Current weight ${escapeHtml(formatWeight(row.portfolio_weight || 0))}</span>
        ${tapeLine ? `<span class="tag">${escapeHtml(tapeLine)}</span>` : ""}
        ${metricLine ? `<span class="tag">${escapeHtml(metricLine)}</span>` : ""}
        ${(row.flags || []).slice(0, 3).map((flag) => `<span class="tag">${escapeHtml(flag)}</span>`).join("")}
      </div>
    </article>
  `;
}

function quantTopIrTable(rows) {
  const diagnostic = rows[0]?.mode === "diagnostic_when_sizing_gated";
  return `
    ${diagnostic ? `<p class="table-mode-banner">Sizing is gated off for this run, so this table stays visible as a diagnostic IR leaderboard.</p>` : ""}
    <div class="core-table-wrap">
      <table class="core-position-table">
        <thead>
          <tr>
            <th>Rank</th>
            <th>Ticker</th>
            <th>IR vs SPY</th>
            <th>Alpha</th>
            <th>Log-log Sharpe</th>
            <th>21d</th>
            <th>63d</th>
            <th>Flow</th>
            <th>DPI</th>
            <th>Buy pressure</th>
            <th>Bought vol</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((row) => {
              const flowSig = flowSignalForRow(row);
              const sig = String(flowSig || "").toLowerCase();
              const flowClass = sig === "buy" ? "positive" : sig === "sell" ? "negative" : "";
              const pctVal = flowPctForRow(row);
              const dpiLabel = pctVal == null ? "n/a" : `${Number(pctVal).toFixed(1)}%`;
              return `
            <tr class="searchable" data-search="${searchAttribute(row)}">
              <td>${escapeHtml(row.rank || "")}</td>
              <td>
                <strong class="table-cell-main">${escapeHtml(row.symbol || "")}</strong>
                <span class="table-cell-sub">${escapeHtml(row.name || row.sector || "Quant candidate")}</span>
              </td>
              <td>
                <span class="table-cell-main">${formatQuantNumber(row.ir, 2)}</span>
                <span class="table-cell-sub">${row.risk_book_weight == null ? (diagnostic ? "Diagnostic only" : "Unweighted") : `Weight ${formatWeight(row.risk_book_weight)}`}</span>
              </td>
              <td>${formatQuantNumber(row.alpha_score, 2)}</td>
              <td>${formatQuantNumber(row.log_log_sharpe, 2)}</td>
              <td>${row.return_21d == null ? "—" : formatPct(row.return_21d)}</td>
              <td>${row.return_63d == null ? "—" : formatPct(row.return_63d)}</td>
              <td class="${flowClass}">${escapeHtml(flowSig || "Neutral")}</td>
              <td>${escapeHtml(dpiLabel)}</td>
              <td>${row.flow_buy_pressure_score == null ? "—" : escapeHtml(number.format(row.flow_buy_pressure_score))}</td>
              <td>${row.flow_bought_volume == null ? "—" : escapeHtml(number.format(row.flow_bought_volume))}</td>
            </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    </div>
    <p class="curve-note">IR is per-name vs SPY over the aligned return window inside the risk book. DPI and buy pressure come from FINRA TRF flow (SqueezeMetrics bands; same fields as Flow Portfolio).</p>`;
}

function quantFirstNumber(...values) {
  for (const value of values) {
    if (value === null || value === undefined || value === "") continue;
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function quantTicker(row = {}) {
  return String(row.Ticker || row.ticker || row.symbol || "").toUpperCase().trim();
}

function quantRowsByTicker(rows = []) {
  return new Map((rows || []).map((row) => [quantTicker(row), row]).filter(([ticker]) => ticker));
}

function quantPortfolioIIBlock(block = {}) {
  const portfolioII = block.portfolio_ii && typeof block.portfolio_ii === "object" ? block.portfolio_ii : {};
  const factorWeights = Array.isArray(portfolioII.factor_weights) ? portfolioII.factor_weights : [];
  const activeWeights = factorWeights.filter((row) => Number(row.weight || 0) > 0);
  return {
    status: portfolioII.status || "ok",
    profile: {
      name: "Portfolio II",
      style: "Alpha Vol Target Momentum",
      ...(portfolioII.profile || {}),
    },
    method: portfolioII.method || "weighted_economic_rank_plus_inverse_vol",
    factor_weight_count: portfolioII.factor_weight_count ?? activeWeights.length,
    available_factor_count:
      portfolioII.available_factor_count ?? activeWeights.filter((row) => row.available !== false).length,
    reason: portfolioII.reason,
  };
}

function quantPortfolioIIRows(block = {}, rankingRows = []) {
  const byTicker = quantRowsByTicker(rankingRows);
  const fromHolding = (row) => {
    const ticker = quantTicker(row);
    const ranking = byTicker.get(ticker) || {};
    return {
      ...ranking,
      ...row,
      symbol: ticker,
      name: row.name || row.Name || ranking.Name || "",
      sector: row.sector || row.Sector || ranking.Sector || "",
      rank: quantFirstNumber(row.rank, row.Portfolio_II_Rank, ranking.Portfolio_II_Rank),
      score: quantFirstNumber(row.score, row.Portfolio_II_Score, ranking.Portfolio_II_Score),
      weight: quantFirstNumber(row.weight, row.Portfolio_II_Weight, ranking.Portfolio_II_Weight),
      sharpe: quantFirstNumber(row.sharpe, row.Sharpe_Ratio, ranking.Sharpe_Ratio),
      relative_z_score: quantFirstNumber(
        row.relative_z_score,
        row.Relative_Z_Score,
        ranking.Relative_Z_Score,
        ranking.Z_Score_Relative_2Y
      ),
      piotroski_f_score: quantFirstNumber(row.piotroski_f_score, row["Piotroski_F-Score"], ranking["Piotroski_F-Score"]),
      fcf_yield: quantFirstNumber(row.fcf_yield, row.FCF_Yield, ranking.FCF_Yield),
      return_63d: quantFirstNumber(row.return_63d, row.Return_63d, ranking.Return_63d),
    };
  };

  const holdings = Array.isArray(block.portfolio_ii?.holdings) ? block.portfolio_ii.holdings : [];
  const explicitRows = holdings.map(fromHolding).filter((row) => row.symbol && Number(row.weight || 0) > 0);
  if (explicitRows.length) return explicitRows.sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity));

  return (rankingRows || [])
    .map(fromHolding)
    .filter((row) => row.symbol && Number(row.weight || 0) > 0)
    .sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity) || Number(b.weight || 0) - Number(a.weight || 0));
}

function quantCurrentPortfolioRows(block = {}, rankingRows = []) {
  const byTicker = quantRowsByTicker(rankingRows);
  const holdings = Array.isArray(block.gw_holdings) ? block.gw_holdings : [];
  const rows = holdings.map((holding) => {
    const ticker = quantTicker(holding);
    const ranking = byTicker.get(ticker) || {};
    return {
      ...ranking,
      ...holding,
      symbol: ticker,
      name: holding.name || holding.Name || ranking.Name || "",
      sector: holding.sector || holding.Sector || ranking.Sector || "",
      score: quantFirstNumber(ranking.Score, ranking.Alpha_Score, holding.score),
      rank_overall: quantFirstNumber(ranking.Rank_Overall),
      rank_count: quantFirstNumber(ranking.Universe_Rank_Count),
      rank_sector: quantFirstNumber(ranking.Rank_In_Sector),
      sector_count: quantFirstNumber(ranking.Sector_Rank_Count),
      rank_portfolio: quantFirstNumber(ranking.Rank_In_Portfolio),
      portfolio_count: quantFirstNumber(ranking.Portfolio_Rank_Count),
      z_score_absolute_2y: quantFirstNumber(ranking.Z_Score_Absolute_2Y),
      z_score_relative_2y: quantFirstNumber(ranking.Z_Score_Relative_2Y),
      piotroski_f_score: quantFirstNumber(ranking["Piotroski_F-Score"]),
      top_correlated_etf: ranking.Top_Correlated_ETF || holding.top_correlated_etf || "",
      return_21d: quantFirstNumber(ranking.Return_21d, holding.return_21d),
      log_log_sharpe: quantFirstNumber(ranking.Log_Log_Sharpe, holding.log_log_sharpe, ranking.Sharpe_Ratio),
    };
  });
  if (rows.length) return rows;

  return (rankingRows || [])
    .filter((row) => quantFirstNumber(row.Portfolio_Weight, row.portfolio_weight) > 0 || quantFirstNumber(row.Rank_In_Portfolio) != null)
    .map((row) => {
      const portfolioWeight = quantFirstNumber(row.Portfolio_Weight, row.portfolio_weight);
      return {
        ...row,
        symbol: quantTicker(row),
        name: row.Name || "",
        sector: row.Sector || "",
        portfolio_weight_pct: portfolioWeight == null ? null : portfolioWeight * 100,
        score: quantFirstNumber(row.Score, row.Alpha_Score),
        rank_overall: quantFirstNumber(row.Rank_Overall),
        rank_count: quantFirstNumber(row.Universe_Rank_Count),
        rank_sector: quantFirstNumber(row.Rank_In_Sector),
        sector_count: quantFirstNumber(row.Sector_Rank_Count),
        rank_portfolio: quantFirstNumber(row.Rank_In_Portfolio),
        portfolio_count: quantFirstNumber(row.Portfolio_Rank_Count),
        z_score_absolute_2y: quantFirstNumber(row.Z_Score_Absolute_2Y),
        z_score_relative_2y: quantFirstNumber(row.Z_Score_Relative_2Y),
        piotroski_f_score: quantFirstNumber(row["Piotroski_F-Score"]),
        top_correlated_etf: row.Top_Correlated_ETF || "",
        return_21d: quantFirstNumber(row.Return_21d),
        log_log_sharpe: quantFirstNumber(row.Log_Log_Sharpe, row.Sharpe_Ratio),
      };
    });
}

function quantPortfolioIITable(rows, portfolioII = {}) {
  const profile = portfolioII.profile || {};
  const available = portfolioII.available_factor_count ?? 0;
  const total = portfolioII.factor_weight_count ?? 0;
  return `
    <p class="table-mode-banner">${escapeHtml(profile.style || "Alpha Vol Target Momentum")} · ${available}/${total} weighted factors available · inverse-vol basket weights</p>
    <div class="core-table-wrap">
      <table class="core-position-table">
        <thead>
          <tr>
            <th>Rank</th>
            <th>Ticker</th>
            <th>Weight</th>
            <th>Score</th>
            <th>Sharpe</th>
            <th>Rel Z</th>
            <th>Piotroski</th>
            <th>FCF Yield</th>
            <th>63d</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (row) => `
                <tr class="searchable" data-search="${searchAttribute(row)}">
                  <td>${escapeHtml(row.rank || "")}</td>
                  <td>
                    <strong class="table-cell-main">${escapeHtml(row.symbol || "")}</strong>
                    <span class="table-cell-sub">${escapeHtml(row.name || row.sector || "Portfolio II")}</span>
                  </td>
                  <td>${formatWeight(row.weight || 0)}</td>
                  <td>${formatQuantNumber(row.score, 2)}</td>
                  <td>${formatQuantNumber(row.sharpe, 2)}</td>
                  <td>${formatQuantNumber(row.relative_z_score, 2)}</td>
                  <td>${formatQuantNumber(row.piotroski_f_score, 1)}</td>
                  <td>${row.fcf_yield == null ? "—" : formatPct(row.fcf_yield)}</td>
                  <td>${row.return_63d == null ? "—" : formatPct(row.return_63d)}</td>
                </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

function quantGwTable(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Ticker</th>
          <th>Current weight</th>
          <th>Alpha</th>
          <th>Portfolio Rank</th>
          <th>Universe Rank</th>
          <th>Sector Rank</th>
          <th>Z 2Y</th>
          <th>Z Rel 2Y</th>
          <th>Piotroski</th>
          <th>Top ETF</th>
          <th>21d</th>
          <th>Sharpe</th>
        </tr>
      </thead>
      <tbody>
        ${rows
          .map((row) => {
            const score = formatQuantNumber(row.score, 2);
            const muted = row.status === "not_processed" ? " row-muted" : "";
            const currentWeightPct = quantFirstNumber(row.portfolio_weight_pct, row.gw_weight_pct);
            const currentWeight = quantFirstNumber(row.portfolio_weight, row.gw_weight, row.Portfolio_Weight);
            const weightLabel =
              currentWeightPct != null
                ? `${currentWeightPct.toFixed(2)}%`
                : currentWeight != null
                  ? formatWeight(currentWeight)
                  : "—";
            return `
          <tr class="searchable${muted}" data-search="${searchAttribute(row)}">
            <td>
              <strong class="table-cell-main">${escapeHtml(row.symbol || "")}</strong>
              <span class="table-cell-sub">${escapeHtml(row.name || labelize(row.sector || "Current portfolio"))}</span>
            </td>
            <td>${escapeHtml(weightLabel)}</td>
            <td>${score}</td>
            <td>${escapeHtml(row.rank_portfolio == null ? "—" : quantRankValue(row, "rank_portfolio", "portfolio_count"))}</td>
            <td>${escapeHtml(row.rank_overall == null ? "—" : quantRankValue(row, "rank_overall", "rank_count"))}</td>
            <td>${escapeHtml(row.rank_sector == null ? "—" : quantRankValue(row, "rank_sector", "sector_count"))}</td>
            <td>${quantMetricFormat("Z_Score_Absolute_2Y", row.z_score_absolute_2y)}</td>
            <td>${quantMetricFormat("Z_Score_Relative_2Y", row.z_score_relative_2y)}</td>
            <td>${formatQuantNumber(row.piotroski_f_score, 1)}</td>
            <td>${escapeHtml(row.top_correlated_etf || "—")}</td>
            <td>${row.return_21d == null ? "—" : formatPct(row.return_21d)}</td>
            <td>${formatQuantNumber(row.log_log_sharpe, 2)}</td>
          </tr>`;
          })
          .join("")}
      </tbody>
    </table>`;
}

function quantRegimeTable(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr><th>Model</th><th>Regime</th><th>Probability</th></tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td>${escapeHtml(row.Model || "")}</td>
            <td>${escapeHtml(row["Current Regime"] ?? row.Current_Regime ?? "")}</td>
            <td>${row["Regime Probability"] == null ? "—" : `${(Number(row["Regime Probability"]) * 100).toFixed(1)}%`}</td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function quantRankingTable(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Ticker</th><th>Name</th><th>Sector</th><th>Alpha</th><th>Factor</th><th>Sharpe</th><th>Log-log Sharpe</th><th>21d</th><th>63d</th>
        </tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td><strong>${escapeHtml(row.Ticker || "")}</strong></td>
            <td>${escapeHtml(row.Name || "")}</td>
            <td>${escapeHtml(labelize(row.Sector || ""))}</td>
            <td>${formatQuantNumber(row.Alpha_Score ?? row.Score, 2)}</td>
            <td>${formatQuantNumber(row.Factor_Score, 2)}</td>
            <td>${formatQuantNumber(row.Sharpe_Ratio, 2)}</td>
            <td>${formatQuantNumber(row.Log_Log_Sharpe, 2)}</td>
            <td>${row.Return_21d == null ? "—" : formatPct(row.Return_21d)}</td>
            <td>${row.Return_63d == null ? "—" : formatPct(row.Return_63d)}</td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function quantFactorTable(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr><th>Factor</th><th>Weight %</th><th>Direction</th></tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td>${escapeHtml(row.factor || "")}</td>
            <td>${row.weight_pct == null ? "—" : Number(row.weight_pct).toFixed(1)}%</td>
            <td>${escapeHtml(row.direction || "—")}</td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function quantPortfolioWeightRows(block = {}) {
  const firstNumber = (...values) => {
    for (const value of values) {
      if (value === null || value === undefined || value === "") continue;
      const parsed = Number(value);
      if (Number.isFinite(parsed)) return parsed;
    }
    return null;
  };
  const normalize = (rows, source) => {
    const normalized = (Array.isArray(rows) ? rows : [])
      .map((row) => {
        const ticker = row.Ticker || row.ticker || row.symbol || "";
        const weight = firstNumber(row.Weight, row.weight, row.risk_book_weight, row.Portfolio_II_Weight);
        if (!ticker || weight == null || weight <= 0) return null;
        return {
          ...row,
          Ticker: String(ticker).toUpperCase(),
          Name: row.Name || row.name || "",
          Sector: row.Sector || row.sector || "",
          Weight: weight,
          source,
        };
      })
      .filter(Boolean)
      .sort((a, b) => Number(b.Weight || 0) - Number(a.Weight || 0));
    normalized.source = source;
    return normalized;
  };

  const publishedWeights = normalize(block.portfolio_weights, "portfolio_weights");
  if (publishedWeights.length) return publishedWeights;

  const topIrWeights = normalize(block.top_ir_book, "top_ir_book");
  if (topIrWeights.length) return topIrWeights;

  const portfolioIIWeights = normalize(block.portfolio_ii?.holdings, "portfolio_ii");
  return portfolioIIWeights;
}

function quantWeightsTable(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr><th>Ticker</th><th>Name</th><th>Sector</th><th>Weight</th></tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td><strong>${escapeHtml(row.Ticker || "")}</strong></td>
            <td>${escapeHtml(row.Name || "")}</td>
            <td>${escapeHtml(labelize(row.Sector || ""))}</td>
            <td>${row.Weight == null ? "—" : `${(Number(row.Weight) * 100).toFixed(2)}%`}</td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function renderMacro() {
  const macro = state.payload.macro || {};
  const macroTape = document.getElementById("macroTape");
  if (macroTapeRows(macro).length === 0 && requestViewDataIfMissing("macro", "")) {
    if (macroTape) macroTape.innerHTML = empty("Loading macro proxy symbols...");
    return;
  }
  const scores = macro.scores || {};
  const scoreItems = [
    ["AI momentum", scores.ai_momentum],
    ["Risk momentum", scores.risk_momentum],
    ["Defensive momentum", scores.defensive_momentum],
    ["Volatility move", scores.vol_move],
  ];
  document.getElementById("macroScores").innerHTML = scoreItems
    .map(([label, value]) => kpiTemplate({ label, value: formatPct(value), detail: "5-day macro proxy basket" }))
    .join("");
  const rows = macroTapeRows(macro);
  const filteredTape = filterItems(rows);
  const tape = filteredTape.length > 0 || !state.query ? filteredTape : rows;
  macroTape.innerHTML =
    tape.length === 0 ? empty("No macro proxy symbols are available in this snapshot.") : tape.map(macroTileTemplate).join("");
}

function requestViewDataIfMissing(viewId, message) {
  if (state.loadedViewPayloads.has(viewId) || state.viewLoadPromises[viewId]) return false;
  const target = document.querySelector(`#${CSS.escape(viewId)} .empty, #${CSS.escape(viewId)} .list, #${CSS.escape(viewId)} .kpi-grid`);
  if (target && message) target.innerHTML = empty(message);
  ensureViewData(viewId, { silent: false })
    .then(() => scheduleActiveViewRender(viewId))
    .catch((error) => {
      state.refreshError = error.message || `${viewId} data failed`;
      updateRefreshStatus();
    });
  return true;
}

function macroTapeRows(macro = {}) {
  if (Array.isArray(macro.tape)) return macro.tape;
  if (Array.isArray(macro.tape?.rows)) return macro.tape.rows;
  if (macro.tape && typeof macro.tape === "object") {
    return Object.values(macro.tape).filter((row) => row && typeof row === "object" && row.symbol);
  }
  if (Array.isArray(macro.cross_asset_market_map)) return macro.cross_asset_market_map;
  if (Array.isArray(macro.cross_asset_market_map?.rows)) return macro.cross_asset_market_map.rows;
  return [];
}

function macroTileTemplate(row) {
  const value = row.five_day_pct || 0;
  const color = heatColor(value);
  return `
    <article class="tile searchable" style="background:${color}" data-search="${searchAttribute(row)}">
      <strong>${escapeHtml(row.symbol)}</strong>
      <span>${escapeHtml(row.label || "")}</span>
      <strong>${formatPct(value)}</strong>
      <span>${escapeHtml(row.lens || "")}</span>
    </article>
  `;
}

function renderNews() {
  const items = filterItems(state.payload.news || []);
  document.getElementById("newsList").innerHTML =
    items.length === 0 ? empty("No linked news or catalysts match this search.") : items.slice(0, 30).map(newsTemplate).join("");
}

function newsTemplate(item) {
  return `
    <article class="news-item searchable" data-search="${searchAttribute(item)}">
      <a href="${escapeAttribute(item.url)}" target="_blank" rel="noreferrer">${escapeHtml(item.title || "Source")}</a>
      <p>${escapeHtml(item.source || "Source")} | ${escapeHtml(dateOnly(item.published_at))} | ${escapeHtml(item.event_label || "General news")} | ${escapeHtml(item.source_tier || "general")}</p>
    </article>
  `;
}




function isPennyFlowRow(row) {
  const price = Number(flowPriceForRow(row));
  if (!Number.isFinite(price) || price <= 0) {
    return false;
  }
  return price < FLOW_PENNY_MAX_PRICE;
}

function flowPriceForRow(row) {
  const enriched = enrichWithFlowData(row);
  const candidates = [
    enriched.last_price,
    enriched.flow_last_price,
    enriched.flow_price,
    enriched.price,
    enriched.close,
    enriched.last,
  ];
  for (const value of candidates) {
    const price = Number(value);
    if (Number.isFinite(price) && price > 0) return price;
  }
  return null;
}

function flowPriceLabel(row) {
  const price = flowPriceForRow(row);
  return price == null ? "" : `Price ${money.format(price)}`;
}

function isLegacyFlowSignalMode() {
  return state.flowSignalMode === "legacy";
}

function flowInstitutionalBySymbol() {
  const map = {};
  const source = flowPayloadSource();
  const flow = source?.institutional_flow;
  if (!flow || flow.status !== "ok") return map;
  const rootBy = flow.by_symbol || flow.watchlist?.by_symbol;
  if (rootBy && typeof rootBy === "object") {
    Object.entries(rootBy).forEach(([sym, row]) => {
      const s = String(sym).toUpperCase().trim();
      if (s && row) map[s] = row;
    });
  }
  const quantBy = {};
  (source?.quant?.top_ir_book || []).forEach((row) => {
    const sym = String(row?.symbol || "").toUpperCase().trim();
    if (!sym) return;
    if (row.flow_dpi_pct != null || row.flow_pct_bot != null || row.flow_total_volume != null) {
      quantBy[sym] = row;
    }
  });
  const pools = [
    ...(flow.watchlist?.most_bought || []),
    ...(flow.watchlist?.most_sold || []),
    ...(flow.market_wide?.most_bought || []),
    ...(flow.market_wide?.most_sold || []),
    ...(flow.market_wide?.top_dpi || []),
    ...(flow.market_wide?.top_avg_buy_ratio || []),
  ];
  Object.values(flow.thematic || {}).forEach((block) => {
    pools.push(...(block.most_bought || []), ...(block.most_sold || []));
  });
  pools.forEach((row) => {
    const sym = String(row?.symbol || "").toUpperCase().trim();
    if (!sym) return;
    const current = map[sym];
    if (!current || Number(row.total_volume || 0) > Number(current.total_volume || 0)) {
      map[sym] = row;
    }
  });
  return { ...map, ...quantBy };
}

function enrichWithFlowData(row) {
  if (!row) return {};
  const sym = String(row.symbol || "").toUpperCase().trim();
  const fr = sym ? flowInstitutionalBySymbol()[sym] || {} : {};
  return {
    ...fr,
    ...row,
    signal_squeeze_metrics:
      row.signal_squeeze_metrics ??
      row.flow_signal_squeeze_metrics ??
      fr.signal_squeeze_metrics ??
      fr.signal,
    signal_legacy: row.signal_legacy ?? row.flow_signal_legacy ?? fr.signal_legacy,
    pct_bot_legacy: row.pct_bot_legacy ?? row.flow_pct_bot_legacy ?? fr.pct_bot_legacy,
    dpi_pct: row.dpi_pct ?? row.flow_dpi_pct ?? row.flow_pct_bot ?? fr.dpi_pct ?? fr.pct_bot,
    pct_bot: row.pct_bot ?? row.flow_pct_bot ?? fr.pct_bot,
    buy_ratio: row.buy_ratio ?? row.flow_buy_ratio ?? fr.buy_ratio,
    buy_ratio_legacy: row.buy_ratio_legacy ?? fr.buy_ratio_legacy,
    buy_ratio_label_legacy: row.buy_ratio_label_legacy ?? fr.buy_ratio_label_legacy,
    flow_total_volume: row.flow_total_volume ?? row.total_volume ?? fr.total_volume,
  };
}

function flowSignalForRow(row, options = {}) {
  const enriched = enrichWithFlowData(row);
  const mode = options.mode || state.flowSignalMode;
  if (mode === "legacy") {
    if (enriched.signal_legacy) return enriched.signal_legacy;
    const ratio = Number(enriched.buy_ratio_legacy ?? enriched.buy_ratio);
    const pct = Number(enriched.pct_bot_legacy ?? enriched.pct_bot);
    if (!Number.isFinite(ratio) || !Number.isFinite(pct)) return "Neutral";
    if (ratio >= 1.1 && pct >= 52) return "Buy";
    if (ratio < 0.9 && pct < 48) return "Sell";
    return "Neutral";
  }
  return (
    enriched.signal_squeeze_metrics ||
    enriched.signal ||
    enriched.flow_signal ||
    "Neutral"
  );
}

function computeFlowPressureClient(rows) {
  const enriched = (rows || []).map((row) => enrichWithFlowData(row));
  const totalVol =
    enriched.reduce((sum, row) => sum + Number(row.flow_total_volume || row.total_volume || 0), 0) || 1;

  const buyRows = [];
  const sellRows = [];
  enriched.forEach((row) => {
    const sig = String(flowSignalForRow(row)).toLowerCase();
    if (sig === "buy") buyRows.push(row);
    else if (sig === "sell") sellRows.push(row);
  });

  const sleeveStats = (subset) => {
    if (!subset.length) {
      return { count: 0, sleeve_weight_pct: 0, volume_share_pct: 0, return_1m: null, return_3m: null };
    }
    const weightRaw = subset.reduce((sum, row) => sum + Number(row.proposed_weight || 0), 0);
    const vol = subset.reduce((sum, row) => sum + Number(row.flow_total_volume || row.total_volume || 0), 0);
    const weightSum = weightRaw || 1;
    let ret1m = 0;
    let ret3m = 0;
    let cover1m = 0;
    let cover3m = 0;
    subset.forEach((row) => {
      const weight = Number(row.proposed_weight || 0) / weightSum;
      if (row.return_1m != null) {
        ret1m += weight * Number(row.return_1m);
        cover1m += weight;
      }
      if (row.return_3m != null) {
        ret3m += weight * Number(row.return_3m);
        cover3m += weight;
      }
    });
    return {
      count: subset.length,
      sleeve_weight_pct: Math.round(weightRaw * 10000) / 100,
      volume_share_pct: Math.round((vol / totalVol) * 10000) / 100,
      return_1m: cover1m > 0 ? Math.round(ret1m * 100) / 100 : null,
      return_3m: cover3m > 0 ? Math.round(ret3m * 100) / 100 : null,
    };
  };

  const buyStats = sleeveStats(buyRows);
  const sellStats = sleeveStats(sellRows);
  const horizons = [
    { key: "1m", label: "1M", buyKey: "return_1m" },
    { key: "3m", label: "3M", buyKey: "return_3m" },
  ].map(({ key, label, buyKey }) => {
    const buyRet = buyStats[buyKey];
    const sellRet = sellStats[buyKey];
    const spread =
      buyRet != null && sellRet != null ? Math.round((buyRet - sellRet) * 100) / 100 : null;
    return {
      key,
      label,
      buy_sleeve_return: buyRet,
      sell_sleeve_return: sellRet,
      buy_minus_sell_spread: spread,
    };
  });

  return {
    buy_count: buyStats.count,
    sell_count: sellStats.count,
    buy_sleeve_weight_pct: buyStats.sleeve_weight_pct,
    sell_sleeve_weight_pct: sellStats.sleeve_weight_pct,
    buy_volume_share_pct: buyStats.volume_share_pct,
    sell_volume_share_pct: sellStats.volume_share_pct,
    horizons,
    interpretation: isLegacyFlowSignalMode()
      ? "Sub-sleeves grouped by legacy TRF bands (ratio ≥1.1 & share ≥52% = buy; ratio <0.9 & share <48% = sell). 1M/3M are current-weight proxies."
      : "Sub-sleeves grouped by SqueezeMetrics DPI (≥45% buy, <35% sell). 1M/3M are current-weight proxies.",
  };
}

function flowPctForRow(row) {
  const enriched = enrichWithFlowData(row);
  if (!enriched) return null;
  if (isLegacyFlowSignalMode()) {
    const legacy = enriched.pct_bot_legacy ?? enriched.flow_pct_bot_legacy;
    if (legacy != null) return legacy;
  }
  return enriched.dpi_pct ?? enriched.pct_bot ?? enriched.flow_dpi_pct ?? enriched.flow_pct_bot;
}

function flowDecisionMetric(row) {
  const enriched = enrichWithFlowData(row);
  const signal = flowSignalForRow(enriched);
  const sig = String(signal || "Neutral").toLowerCase();
  const pct = Number(flowPctForRow(enriched));
  const ratio = Number(
    isLegacyFlowSignalMode()
      ? enriched.buy_ratio_legacy ?? enriched.buy_ratio
      : enriched.buy_ratio
  );
  let strength = 0;
  let thresholdLabel = isLegacyFlowSignalMode()
    ? "Buy >= 52% + ratio >= 1.10 / Sell < 48% + ratio < 0.90"
    : "Buy >= 45% DPI / Sell < 35% DPI";
  if (isLegacyFlowSignalMode()) {
    if (sig === "buy") {
      const pctEdge = Number.isFinite(pct) ? Math.max(0, pct - 52) : 0;
      const ratioEdge = Number.isFinite(ratio) ? Math.max(0, (ratio - 1.1) * 20) : 0;
      strength = pctEdge + ratioEdge;
    } else if (sig === "sell") {
      const pctEdge = Number.isFinite(pct) ? Math.max(0, 48 - pct) : 0;
      const ratioEdge = Number.isFinite(ratio) ? Math.max(0, (0.9 - ratio) * 20) : 0;
      strength = pctEdge + ratioEdge;
    }
  } else if (sig === "buy") {
    strength = Number.isFinite(pct) ? Math.max(0, pct - 45) : 0;
  } else if (sig === "sell") {
    strength = Number.isFinite(pct) ? Math.max(0, 35 - pct) : 0;
  }
  const pressure = Number(enriched.buy_pressure_score || 0) - Number(enriched.sell_pressure_score || 0);
  return {
    ...enriched,
    flow_signal: signal || "Neutral",
    flow_strength: Math.round(strength * 10) / 10,
    flow_metric_pct: Number.isFinite(pct) ? pct : null,
    flow_metric_ratio: Number.isFinite(ratio) ? ratio : null,
    flow_pressure_delta: Number.isFinite(pressure) ? pressure : 0,
    flow_threshold_label: thresholdLabel,
  };
}

function collectFlowDecisionRows(flow, options = {}) {
  const watch = flow.watchlist || {};
  const marketWide = flow.market_wide || {};
  const bySymbolRows = flow.by_symbol && typeof flow.by_symbol === "object"
    ? Object.values(flow.by_symbol)
    : [];
  const rows = [
    ...bySymbolRows,
    ...(watch.most_bought || []),
    ...(watch.most_sold || []),
    ...(marketWide.most_bought || []),
    ...(marketWide.most_sold || []),
    ...(marketWide.top_dpi || []),
    ...(marketWide.top_avg_buy_ratio || []),
  ];
  const bySymbol = new Map();
  filterPennyFlowRows(rows).forEach((row) => {
    const sym = String(row?.symbol || "").toUpperCase().trim();
    if (!sym) return;
    const enriched = flowDecisionMetric(row);
    const sig = String(enriched.flow_signal || "").toLowerCase();
    if (sig !== "buy" && sig !== "sell") return;
    const volume = Number(enriched.flow_total_volume || enriched.total_volume || 0);
    const major = volume >= FLOW_MAJOR_MIN_VOLUME || enriched.in_portfolio;
    if (!major) return;
    const current = bySymbol.get(sym);
    const currentVolume = Number(current?.flow_total_volume || current?.total_volume || 0);
    if (!current || enriched.flow_strength > current.flow_strength || volume > currentVolume) {
      bySymbol.set(sym, enriched);
    }
  });
  const sorted = [...bySymbol.values()]
    .sort((a, b) => {
      const strengthDiff = Number(b.flow_strength || 0) - Number(a.flow_strength || 0);
      if (strengthDiff) return strengthDiff;
      return Number(b.flow_total_volume || b.total_volume || 0) - Number(a.flow_total_volume || a.total_volume || 0);
    });
  return options.limit ? sorted.slice(0, options.limit) : sorted;
}

function sortFlowDecisionRows(rows) {
  const byStrength = (a, b) => {
    const strengthDiff = Number(b.flow_strength || 0) - Number(a.flow_strength || 0);
    if (strengthDiff) return strengthDiff;
    return Number(b.flow_total_volume || b.total_volume || 0) - Number(a.flow_total_volume || a.total_volume || 0);
  };
  const current = [...(rows || [])].sort(byStrength);
  if (state.flowDecisionSort === "buy") {
    return [
      ...current.filter((row) => String(row.flow_signal || "").toLowerCase() === "buy"),
      ...current.filter((row) => String(row.flow_signal || "").toLowerCase() !== "buy"),
    ];
  }
  if (state.flowDecisionSort === "sell") {
    return [
      ...current.filter((row) => String(row.flow_signal || "").toLowerCase() === "sell"),
      ...current.filter((row) => String(row.flow_signal || "").toLowerCase() !== "sell"),
    ];
  }
  return current;
}

function flowTiltForSignal(signal, mode = state.flowSignalMode) {
  const sig = String(signal || "Neutral").trim();
  const normalized = sig.charAt(0).toUpperCase() + sig.slice(1).toLowerCase();
  if (mode === "legacy") {
    if (normalized === "Buy") return 1.25;
    if (normalized === "Sell") return 0.6;
    return 0.9;
  }
  if (normalized === "Buy") return 1.1;
  if (normalized === "Sell") return 0.9;
  return 1;
}

function flowSignalModeLabel(mode = state.flowSignalMode) {
  return mode === "legacy"
    ? "Legacy (ratio ≥1.1 & share ≥52% / ratio <0.9 & share <48%)"
    : "SqueezeMetrics (DPI ≥45% / <35%)";
}

function syncFlowSignalModeButton() {
  const legacy = isLegacyFlowSignalMode();
  const label = legacy ? "Using legacy TRF bands" : "Using SqueezeMetrics DPI bands";
  const title = legacy
    ? "Click to switch to SqueezeMetrics DPI (≥45% buy, <35% sell)"
    : "Click to switch to legacy ratio + short-share bands";
  document.querySelectorAll(".flow-signal-mode-btn, #flowSignalModeBtn").forEach((btn) => {
    btn.setAttribute("aria-pressed", legacy ? "true" : "false");
    btn.classList.toggle("is-active", legacy);
    btn.textContent = label;
    btn.title = title;
  });
}

function wireFlowSignalModeToggle() {
  document.querySelectorAll(".flow-signal-mode-btn, #flowSignalModeBtn").forEach((btn) => {
    if (btn.dataset.wired === "1") return;
    btn.dataset.wired = "1";
    btn.addEventListener("click", () => {
      state.flowSignalMode = isLegacyFlowSignalMode() ? "squeeze_metrics" : "legacy";
      sessionStorage.setItem(FLOW_SIGNAL_MODE_KEY, state.flowSignalMode);
      syncFlowUrlState();
      document.documentElement.dataset.flowSignalMode = state.flowSignalMode;
      syncFlowSignalModeButton();
      if (isFlowView(activeViewId()) && state.flowPayload && !state.payload) {
        renderActiveView(activeViewId());
      } else {
        renderContent();
      }
    });
  });
}

function syncFlowDecisionSortButtons() {
  document.querySelectorAll("[data-flow-sort]").forEach((btn) => {
    const active = btn.dataset.flowSort === state.flowDecisionSort;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function wireFlowDecisionSort() {
  const controls = document.getElementById("flowDecisionControls");
  if (!controls || controls.dataset.wired === "1") return;
  controls.dataset.wired = "1";
  controls.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-flow-sort]");
    if (!btn) return;
    const next = btn.dataset.flowSort;
    if (!["all", "buy", "sell"].includes(next)) return;
    state.flowDecisionSort = next;
    sessionStorage.setItem(FLOW_DECISION_SORT_KEY, next);
    syncFlowUrlState();
    syncFlowDecisionSortButtons();
    renderFlow();
  });
}

function filterPennyFlowRows(rows) {
  if (!state.hidePennyStocksFlow || !Array.isArray(rows)) {
    return rows || [];
  }
  return rows.filter((row) => !isPennyFlowRow(row));
}

function syncFlowPennyButton() {
  const btn = document.getElementById("flowHidePennyBtn");
  if (!btn) return;
  const on = Boolean(state.hidePennyStocksFlow);
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.classList.toggle("is-active", on);
  btn.textContent = on ? `Hide penny stocks (<$${FLOW_PENNY_MAX_PRICE})` : "Show penny stocks";
}

function wireFlowPennyFilter() {
  const btn = document.getElementById("flowHidePennyBtn");
  if (!btn || btn.dataset.wired === "1") return;
  btn.dataset.wired = "1";
  btn.addEventListener("click", () => {
    state.hidePennyStocksFlow = !state.hidePennyStocksFlow;
    sessionStorage.setItem(FLOW_HIDE_PENNY_KEY, state.hidePennyStocksFlow ? "1" : "0");
    syncFlowUrlState();
    syncFlowPennyButton();
    renderFlow();
  });
}

function renderFlow() {
  forceMergeFlowProData();
  const source = flowPayloadSource();
  const flow = source.institutional_flow || {};
  const summary = document.getElementById("flowSummary");
  const periodLabel = flow.period_start && flow.period_end
    ? `FINRA TRF flow ${flow.period_start} → ${flow.period_end} (${flow.period_days || 0} sessions)`
    : "Most bought and sold from FINRA off-exchange TRF data";
  let pennyHidden = 0;
  const watch = flow.watchlist || {};
  const marketWide = flow.market_wide || {};
  const allFlowRows = [
    ...(watch.most_bought || []),
    ...(watch.most_sold || []),
    ...(marketWide.most_bought || []),
    ...(marketWide.most_sold || []),
  ];
  if (state.hidePennyStocksFlow) {
    const pennySymbols = new Set();
    allFlowRows.forEach((row) => {
      if (isPennyFlowRow(row) && row?.symbol) {
        pennySymbols.add(String(row.symbol).toUpperCase());
      }
    });
    pennyHidden = pennySymbols.size;
  }
  if (summary) {
    const pennyNote =
      state.hidePennyStocksFlow && pennyHidden
        ? ` · ${pennyHidden} penny (<$${FLOW_PENNY_MAX_PRICE}) hidden`
        : state.hidePennyStocksFlow
          ? " · penny stocks hidden"
          : "";
    summary.textContent = periodLabel + pennyNote;
  }
  const market = flow.market_summary || {};
  const legacyMode = isLegacyFlowSignalMode();
  const kpis = document.getElementById("flowKpis");
  if (kpis) {
    const marketSignal = legacyMode
      ? market.signal_legacy || market.signal || "n/a"
      : market.signal_squeeze_metrics || market.signal || "n/a";
    const sharePct = legacyMode
      ? market.dpi_share_pct_legacy
      : market.dpi_share_pct ?? market.dix_like_ratio_pct;
    kpis.innerHTML = [
      {
        label: "Market tone",
        value: marketSignal,
        detail: "Simple read on whether institutional flow is leaning positive or negative.",
      },
      {
        label: legacyMode ? "Short pressure" : "Share-flow pressure",
        value: sharePct == null ? "n/a" : `${Number(sharePct).toFixed(1)}%`,
        detail: legacyMode
          ? "How much of TRF flow looks short-heavy."
          : "Share-based read of buy versus sell pressure.",
      },
      {
        label: "Dollar-flow pressure",
        value: market.dix_dollar_pct == null ? "n/a" : `${Number(market.dix_dollar_pct).toFixed(1)}%`,
        detail: "Dollar-weighted read of buying versus selling pressure.",
      },
      {
        label: "Net flow balance",
        value: market.net_buying_proxy == null ? "n/a" : compactNumber.format(Number(market.net_buying_proxy)),
        detail: "Approximate net buying versus selling across the tape.",
      },
      {
        label: "Off-exchange volume",
        value: market.total_volume == null ? "n/a" : compactNumber.format(Number(market.total_volume)),
        detail: "Total off-exchange volume included in the signal.",
      },
    ].map(kpiTemplate).join("");
  }
  const setGrid = (id, rows) => {
    const el = document.getElementById(id);
    if (!el) return;
    const items = filterItems(filterPennyFlowRows(rows || []));
    const emptyMsg = state.hidePennyStocksFlow
      ? "No flow rows match (search or penny filter)."
      : "No flow rows match this search.";
    el.innerHTML = items.length
      ? items.map((row) => flowCardTemplate(enrichWithFlowData(row))).join("")
      : empty(emptyMsg);
  };
  const allDecisionRows = sortFlowDecisionRows(filterItems(collectFlowDecisionRows(flow)));
  const decisionRows = allDecisionRows.slice(0, 12);
  const expandedDecisionRows = allDecisionRows.slice(12);
  const decisionTable = document.getElementById("flowDecisionTable");
  const decisionMeta = document.getElementById("flowDecisionMeta");
  const bandPressure = document.getElementById("flowBandPressure");
  if (decisionMeta) {
    decisionMeta.textContent = allDecisionRows.length
      ? `${decisionRows.length} shown · ${expandedDecisionRows.length} more major signals · ${legacyMode ? "legacy bands" : "DPI bands"}`
      : "No buy/sell signals in this filtered view";
  }
  if (bandPressure) {
    bandPressure.innerHTML = flowBandPressureTemplate(allDecisionRows);
  }
  if (decisionTable) {
    decisionTable.innerHTML = decisionRows.length
      ? flowDecisionTableTemplate(decisionRows, expandedDecisionRows)
      : empty("No buy/sell flow rows match this search or filter.");
  }
  syncFlowDecisionSortButtons();
  setGrid("flowWatchBought", watch.most_bought);
  setGrid("flowWatchSold", watch.most_sold);
  setGrid("flowMarketBought", marketWide.most_bought);
  setGrid("flowMarketSold", marketWide.most_sold);
  const note = document.getElementById("flowMethodNote");
  if (note) {
    const lines = [
      cleanGwCopy(legacyMode ? flow.methodology_legacy : flow.methodology),
      cleanGwCopy(legacyMode ? market.interpretation_legacy : market.interpretation),
      `Active classification: ${flowSignalModeLabel()}.`,
    ].filter(Boolean);
    note.innerHTML = lines.length
      ? lines.map((line) => `<article class="row"><p>${escapeHtml(line)}</p></article>`).join("")
      : empty("No flow methodology note in this snapshot.");
  }
}

function flowBandPressureTemplate(rows) {
  const { buy, sell } = computeFlowBandPressureStats(rows);
  const totalAvg = buy.avg + sell.avg || 1;
  const buyWidth = Math.max(4, Math.min(96, (buy.avg / totalAvg) * 100));
  const sellWidth = Math.max(4, Math.min(96, (sell.avg / totalAvg) * 100));
  const modeText = isLegacyFlowSignalMode()
    ? "Legacy distance past active buy/sell bands"
    : "DPI points past active buy/sell bands";
  return `
    <div class="flow-band-pressure-head">
      <span>Band pressure</span>
      <small>${escapeHtml(modeText)}</small>
    </div>
    <div class="flow-band-pressure-grid">
      ${flowBandPressureSideTemplate("Buy", buy, buyWidth, "buy")}
      ${flowBandPressureSideTemplate("Sell", sell, sellWidth, "sell")}
    </div>
  `;
}

function computeFlowBandPressureStats(rows) {
  const statsFor = (side) => {
    const sideRows = (rows || []).filter((row) =>
      String(row.flow_signal || flowSignalForRow(row) || "").toLowerCase() === side
    );
    const totalStrength = sideRows.reduce((sum, row) => sum + Number(row.flow_strength || 0), 0);
    const avgStrength = sideRows.length ? totalStrength / sideRows.length : 0;
    const maxStrength = sideRows.reduce((max, row) => Math.max(max, Number(row.flow_strength || 0)), 0);
    return {
      count: sideRows.length,
      total: Math.round(totalStrength * 10) / 10,
      avg: Math.round(avgStrength * 10) / 10,
      max: Math.round(maxStrength * 10) / 10,
    };
  };
  return {
    buy: statsFor("buy"),
    sell: statsFor("sell"),
  };
}

function flowBandPressureSideTemplate(label, stats, width, side) {
  return `
    <article class="flow-band-pressure-card flow-band-pressure-${side}">
      <div>
        <span>${escapeHtml(label)}</span>
        <strong>${escapeHtml(String(stats.count))}</strong>
      </div>
      <div class="flow-band-pressure-bar" aria-label="${escapeAttribute(label)} average distance ${stats.avg} points">
        <span style="width:${Number(width).toFixed(2)}%"></span>
      </div>
      <small>Avg ${escapeHtml(number.format(stats.avg))} pts past band · max ${escapeHtml(number.format(stats.max))}</small>
    </article>
  `;
}


function renderFlowPortfolio() {
  const source = flowPayloadSource();
  const block = source.flow_signal_portfolio || {};
  const summary = document.getElementById("flowPortfolioSummary");
  const kpis = document.getElementById("flowPortfolioKpis");
  const list = document.getElementById("flowPortfolioList");
  if (!summary || !kpis || !list) return;

  if (block.status && block.status !== "ok") {
    summary.textContent = block.reason || "Flow portfolio is unavailable in this snapshot.";
    kpis.innerHTML = "";
    const perfEl = document.getElementById("flowPortfolioPerformance");
    const perfNote = document.getElementById("flowPortfolioPerformanceNote");
    if (perfEl) perfEl.innerHTML = "";
    if (perfNote) perfNote.textContent = "";
    ["flowPortfolioPressureHorizons", "flowPortfolioPressureTable"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = "";
    });
    const pressureNote = document.getElementById("flowPortfolioPressureNote");
    if (pressureNote) pressureNote.textContent = "";
    const gwTable = document.getElementById("flowPortfolioGwTable");
    if (gwTable) gwTable.innerHTML = "";
    list.innerHTML = empty(summary.textContent);
    return;
  }

  const allRows = (block.positions || []).map((row) => enrichWithFlowData(row));
  const rows = filterItems(allRows);
  const componentDefs = block.methodology?.scoring_components || [];
  const componentLabel = componentDefs.length
    ? componentDefs.map((item) => `${item.key} ${item.max_points}`).join(" | ")
    : "Manager 25 | Catalyst 20 | Portfolio Fit 12 | Price Action 10 | Option Tilt 5";
  const excludedNote =
    Number(block.excluded_unpriced_count || 0) > 0
      ? ` · ${block.excluded_unpriced_count} excluded (no 1M/3M price)`
      : "";
  const gov = block.governance || {};
  const govNote = gov.max_single_name_weight_pct
    ? ` · caps ${gov.max_single_name_weight_pct}% name / ${gov.max_bucket_weight_pct}% bucket · min ${gov.min_signal_family_count || 2} families`
    : "";
  summary.textContent = `${block.position_count || allRows.length || 0} names (max ${block.max_positions || 25}) · ${flowSignalModeLabel()}${excludedNote}${govNote}`;
  if (block.selection_note) {
    summary.title = cleanGwCopy(block.selection_note);
  }

  const avgScore = allRows.length
    ? allRows.reduce((sum, row) => sum + Number(row.score || 0), 0) / allRows.length
    : 0;
  const directionalFlowCount = allRows.filter((row) =>
    ["Buy", "Sell"].includes(String(flowSignalForRow(row)))
  ).length;
  const highPriorityCount = allRows.filter((row) => Number(row.signal_family_count || 0) >= 2).length;
  const perf = block.performance_vs_gw || {};
  const pressure = computeFlowPressureClient(allRows);
  const perf1m = (perf.horizons || []).find((h) => h.key === "1m");
  const perf3m = (perf.horizons || []).find((h) => h.key === "3m");
  const press1m = (pressure.horizons || []).find((h) => h.key === "1m");
  kpis.innerHTML = [
    { label: "Flow 1M return", value: formatPct(perf1m?.flow_return), detail: `${formatPlainPct(perf1m?.flow_price_coverage_pct)} priced` },
    { label: "Flow 3M return", value: formatPct(perf3m?.flow_return), detail: `${formatPlainPct(perf3m?.flow_price_coverage_pct)} priced` },
    {
      label: isLegacyFlowSignalMode() ? "Legacy buy-band" : "DPI buy-band",
      value: String(pressure.buy_count || 0),
      detail: `${formatPlainPct(pressure.buy_sleeve_weight_pct)} of sleeve · vol ${formatPlainPct(pressure.buy_volume_share_pct)}`,
    },
    {
      label: isLegacyFlowSignalMode() ? "Legacy sell-band" : "DPI sell-band",
      value: String(pressure.sell_count || 0),
      detail: `${formatPlainPct(pressure.sell_sleeve_weight_pct)} of sleeve · spread ${formatPp(press1m?.buy_minus_sell_spread)}`,
    },
  ].map(kpiTemplate).join("");

  const perfPanel = document.getElementById("flowPortfolioPerformance");
  const perfNote = document.getElementById("flowPortfolioPerformanceNote");
  if (perfPanel) {
    perfPanel.innerHTML = (perf.horizons || []).length
      ? flowPortfolioPerformanceTemplate(perf)
      : empty("Return comparison unavailable — prices may not have loaded.");
  }
  if (perfNote) {
    perfNote.textContent = cleanGwCopy(perf.disclaimer || "");
  }

  const pressureHorizons = document.getElementById("flowPortfolioPressureHorizons");
  const pressureTable = document.getElementById("flowPortfolioPressureTable");
  const pressureNote = document.getElementById("flowPortfolioPressureNote");
  if (pressureHorizons) {
    pressureHorizons.innerHTML = (pressure.horizons || []).length
      ? flowPortfolioPressureHorizonTemplate(pressure)
      : empty("No buy/sell sub-sleeve data for this mode.");
  }
  if (pressureTable) {
    pressureTable.innerHTML = rows.length
      ? flowPortfolioPressureTableTemplate(rows)
      : empty("No flow-pressure rows available.");
  }
  if (pressureNote) {
    pressureNote.textContent = pressure.interpretation || "";
  }

  list.innerHTML = rows.length
    ? rows.slice(0, block.max_positions || 25).map(flowPortfolioCardTemplate).join("")
    : empty("No flow-portfolio rows match this search.");
}



function flowPortfolioPressureHorizonTemplate(pressure) {
  return (pressure.horizons || [])
    .map(
      (row) => `
    <article class="horizon-tile searchable" data-search="${searchAttribute(row)}">
      <span>${escapeHtml(row.label || row.key)} · buy vs sell sub-sleeves</span>
      <strong>Buy ${escapeHtml(formatPct(row.buy_sleeve_return))} · Sell ${escapeHtml(formatPct(row.sell_sleeve_return))}</strong>
      <small>Buy − sell spread ${escapeHtml(formatPp(row.buy_minus_sell_spread))}</small>
    </article>`
    )
    .join("");
}

function flowPortfolioPressureTableTemplate(rows) {
  const legacyMode = isLegacyFlowSignalMode();
  const body = rows
    .map((row) => {
      const flowSig = flowSignalForRow(row);
      const sig = String(flowSig || "").toLowerCase();
      const flowClass = sig === "buy" ? "positive" : sig === "sell" ? "negative" : "";
      const pctVal = flowPctForRow(row);
      const tilt = isLegacyFlowSignalMode()
        ? row.flow_tilt_multiplier_legacy ?? flowTiltForSignal(flowSig, "legacy")
        : row.flow_tilt_multiplier ?? flowTiltForSignal(flowSig, "squeeze_metrics");
      const impact = isLegacyFlowSignalMode()
        ? row.flow_impact_label_legacy
        : row.flow_impact_label;
      return `
      <tr class="searchable" data-search="${searchAttribute(row)}">
        <td><strong>${escapeHtml(row.symbol || "")}</strong></td>
        <td class="${flowClass}">${escapeHtml(flowSig || "Neutral")}</td>
        <td>${pctVal == null ? "n/a" : `${escapeHtml(number.format(pctVal))}%`}</td>
        <td>${escapeHtml(formatWeight(row.proposed_weight))}</td>
        <td>${escapeHtml(number.format(tilt))}×</td>
        <td>${escapeHtml(formatPct(row.return_1m))}</td>
        <td class="${Number(row.return_contribution_1m || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(row.return_contribution_1m == null ? "n/a" : formatPp(row.return_contribution_1m))}</td>
        <td class="${Number(row.return_contribution_3m || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(row.return_contribution_3m == null ? "n/a" : formatPp(row.return_contribution_3m))}</td>
        <td>${escapeHtml(impact || "")}</td>
      </tr>`;
    })
    .join("");
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Symbol</th>
          <th>Flow</th>
          <th>${legacyMode ? "Short %" : "DPI"}</th>
          <th>Sleeve wt</th>
          <th>Tilt</th>
          <th>1M return</th>
          <th>1M contrib</th>
          <th>3M contrib</th>
          <th>Impact</th>
        </tr>
      </thead>
      <tbody>${body}</tbody>
    </table>`;
}

function flowPortfolioPerformanceTemplate(perf) {
  return (perf.horizons || [])
    .map(
      (row) => `
    <article class="horizon-tile searchable" data-search="${searchAttribute(row)}">
      <span>${escapeHtml(row.label || row.key || "Window")}</span>
      <strong>Flow ${escapeHtml(formatPct(row.flow_return))}</strong>
      <small>${escapeHtml(formatPlainPct(row.flow_price_coverage_pct))} flow priced</small>
    </article>`
    )
    .join("");
}

function flowPortfolioGwTableTemplate(rows, gwCmp) {
  const gwOnly = (gwCmp.gw_only_top || [])
    .map((row) => `<tr class="searchable" data-search="${escapeAttribute(row.symbol || "")}"><td><strong>${escapeHtml(row.symbol)}</strong></td><td colspan="6">Current portfolio only · ${escapeHtml(formatWeight(row.gw_weight))} (${escapeHtml(formatPlainPct(row.gw_weight_pct))} of current book)</td><td>Not in flow sleeve</td></tr>`)
    .join("");
  const body = rows
    .map(
      (row) => `
      <tr class="searchable" data-search="${searchAttribute(row)}">
        <td><strong>${escapeHtml(row.symbol || "")}</strong></td>
        <td>${escapeHtml(row.rank || "")}</td>
        <td>${escapeHtml(flowSignalForRow(row) || "Neutral")}</td>
        <td>${escapeHtml(formatWeight(row.proposed_weight))}</td>
        <td>${escapeHtml(formatWeight(row.gw_weight))}</td>
        <td class="${Number(row.weight_delta_vs_gw || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(formatSignedWeight(row.weight_delta_vs_gw))}</td>
        <td>${escapeHtml(formatWeight(row.peer_avg_weight))}</td>
        <td>${escapeHtml(row.gw_posture_label || labelize(row.gw_posture || ""))}</td>
      </tr>`
    )
    .join("");
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Symbol</th>
          <th>Rank</th>
          <th>Flow</th>
          <th>Sleeve wt</th>
          <th>Current weight</th>
          <th>Delta</th>
          <th>Peer avg (13F)</th>
          <th>Posture</th>
        </tr>
      </thead>
      <tbody>${body}${gwOnly}</tbody>
    </table>
    <p class="curve-note">Flow sleeve weights are score-normalized across the top ${escapeHtml(rows.length)} names (study context, not a trade instruction). Current weights are public portfolio weights.</p>`;
}


function flowPortfolioCardTemplate(row) {
  const enriched = enrichWithFlowData(row);
  const parts = enriched.score_components || row.score_components || {};
  const trigger = row.trigger || "Recheck flow persistence and catalyst path.";
  const risk = row.risk || "Flow and headline signals can reverse quickly.";
  const falsifier = row.falsifier || "Signal mix weakens or risk flags intensify.";
  const flowSig = flowSignalForRow(enriched);
  const pctVal = flowPctForRow(enriched);
  const pctLabel = isLegacyFlowSignalMode() ? "Short %" : "DPI";
  const tilt = isLegacyFlowSignalMode()
    ? enriched.flow_tilt_multiplier_legacy ?? flowTiltForSignal(flowSig, "legacy")
    : enriched.flow_tilt_multiplier ?? flowTiltForSignal(flowSig, "squeeze_metrics");
  const impact = isLegacyFlowSignalMode() ? enriched.flow_impact_label_legacy : enriched.flow_impact_label;
  const flowDetail = `${pctLabel} ${pctVal == null ? "n/a" : `${escapeHtml(number.format(pctVal))}%`} | buy/sell ratio ${enriched.flow_buy_ratio == null ? "n/a" : escapeHtml(number.format(enriched.flow_buy_ratio))} | bought ${escapeHtml(number.format(enriched.flow_bought_volume || 0))} | pressure ${escapeHtml(number.format(enriched.flow_buy_pressure_score || 0))}`;
  return `
    <article class="idea searchable" data-search="${searchAttribute(enriched)}">
      <h3>
        <span>${escapeHtml(enriched.symbol || "")}</span>
        <span class="tag">Rank ${escapeHtml(enriched.rank || "n/a")}</span>
      </h3>
      <p><strong>Score:</strong> ${escapeHtml(number.format(enriched.score || 0))} | <strong>Flow:</strong> ${escapeHtml(flowSig || "Neutral")} | <strong>Action:</strong> ${escapeHtml(labelize(enriched.trade_action || "study"))}</p>
      <p><strong>Components:</strong> M ${escapeHtml(number.format(parts.manager || 0))}, C ${escapeHtml(number.format(parts.catalyst || 0))}, F ${escapeHtml(number.format(parts.portfolio_fit || 0))}, P ${escapeHtml(number.format(parts.price_action || 0))}, O ${escapeHtml(number.format(parts.option_tilt || 0))}</p>
      <p><strong>Flow detail:</strong> ${flowDetail}</p>
      <p><strong>Flow impact:</strong> ${escapeHtml(impact || "")} · Tilt ${escapeHtml(number.format(tilt))}× · 1M contrib ${escapeHtml(row.return_contribution_1m == null ? "n/a" : formatPp(row.return_contribution_1m))}</p>
      <p><strong>Sleeve context:</strong> Flow sleeve ${escapeHtml(formatWeight(row.proposed_weight))} · Peer ${escapeHtml(formatWeight(row.peer_avg_weight))}</p>
      <p><strong>Context:</strong> ${escapeHtml(row.manager_count || 0)} managers | ${escapeHtml(row.signal_family_count || 0)} signal families | 5D ${escapeHtml(fiveDayPriceLabel(row))}</p>
      <p><strong>Rationale:</strong> ${escapeHtml(row.rationale || "")}</p>
      <p><strong>Trigger:</strong> ${escapeHtml(trigger)}</p>
      <p><strong>Risk:</strong> ${escapeHtml(risk)}</p>
      <p><strong>Falsifier:</strong> ${escapeHtml(falsifier)}</p>
      <div class="tags">
        ${(row.signal_families || []).slice(0, 5).map((family) => `<span class="tag">${escapeHtml(labelize(family))}</span>`).join("")}
      </div>
    </article>
  `;
}



function resolveMarketSelection(block) {
  const names = marketOverviewPortfolioNames(block);
  const best = block.best_performing_strategy;
  let selected = state.marketSelectedPortfolio || block.highlighted_strategy;
  if (selected === "Best Performing" && best) return "Best Performing";
  if (!names.includes(selected)) selected = names.includes(MARKET_GW_STRATEGY) ? MARKET_GW_STRATEGY : block.highlighted_strategy || names[0];
  state.marketSelectedPortfolio = selected;
  return selected;
}

function resolveMarketStrategyName(block, selectValue) {
  if (selectValue === "Best Performing" && block.best_performing_strategy) {
    return block.best_performing_strategy;
  }
  return selectValue;
}

function renderMarketOverview() {
  const block = state.payload?.market_overview || {};
  const summary = document.getElementById("marketSummary");

  if (block.status && block.status !== "ok") {
    const message =
      block.status === "skipped" || block.status === "cached_missing"
        ? "Run postmarket or weekly pipeline to populate market overview: python3 -m invest pipeline --mode live --scope all --kind postmarket"
        : block.reason || `Market overview unavailable (${block.status}).`;
    if (summary) summary.textContent = message;
    [
      "marketKpis",
      "marketAllocationTable",
      "marketSummaryTable",
      "marketRiskTable",
      "marketNotes",
      "marketWallSignalKpis",
      "marketWallSignalChart",
      "marketWallSignalLegend",
      "marketWallSignalNote",
    ].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = empty(message);
    });
    const legend = document.getElementById("marketChartLegend");
    if (legend) legend.innerHTML = "";
    return;
  }

  const calcDate = block.calculation_end_date || block.as_of || "";
  if (summary) {
    summary.textContent = calcDate
      ? `Allocation as of ${calcDate} · current portfolio, Portfolio II, flow portfolio, and model backtests`
      : "Current portfolio, Portfolio II, flow portfolio, model backtests, and strategy risks";
  }

  const select = document.getElementById("marketPortfolioSelect");
  const names = marketOverviewPortfolioNames(block);
  const selected = block.status === "ok" && names.length ? resolveMarketSelection(block) : "";
  if (select) {
    select.innerHTML = names.map((name) => `<option value="${escapeAttribute(name)}">${escapeHtml(displayStrategyName(name))}</option>`).join("");
    select.value = selected;
    if (!select.dataset.wired) {
      select.dataset.wired = "1";
      select.addEventListener("change", () => {
        state.marketSelectedPortfolio = select.value;
        renderMarketOverview();
      });
    }
  }

  const selectValue = select?.value || selected;
  const activeName = resolveMarketStrategyName(block, selectValue);
  const displayLabel = displayStrategyName(selectValue || activeName);
  const activeStrategy = (block.strategies || {})[activeName] || {};
  const kpis = document.getElementById("marketKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Available cash",
        value: block.available_cash == null ? "n/a" : money.format(block.available_cash),
        detail: "Configured sizing basis",
      },
      {
        label: "Portfolio cost basis",
        value: activeStrategy.cost_basis == null ? "n/a" : money.format(activeStrategy.cost_basis),
        detail: displayStrategyName(activeName) || "Highlighted strategy",
      },
      {
        label: "Remaining cash",
        value: activeStrategy.remaining_cash == null ? "n/a" : money.format(activeStrategy.remaining_cash),
        detail: "After whole-share sizing",
      },
      {
        label: "S&P 500 6M",
        value: block.backtest?.spy_total_return_pct == null ? "n/a" : `${Number(block.backtest.spy_total_return_pct).toFixed(2)}%`,
        detail: "Benchmark total return",
      },
    ].map(kpiTemplate).join("");
  }

  const strategyTitle = document.getElementById("marketStrategyTitle");
  const strategyMeta = document.getElementById("marketStrategyMeta");
  if (strategyTitle) {
    strategyTitle.textContent = `Highlighted Portfolio: ${displayLabel || "n/a"}`;
    if (selectValue === "Best Performing" && activeName !== selectValue) {
      strategyTitle.textContent += ` (${displayStrategyName(activeName)})`;
    }
  }
  if (strategyMeta) {
    strategyMeta.textContent = calcDate
      ? `Allocation as of ${calcDate}`
      : "Share counts at configured cash";
  }

  const allocTable = document.getElementById("marketAllocationTable");
  if (allocTable) {
    const rows = filterItems(activeStrategy.allocation || []);
    allocTable.innerHTML = rows.length
      ? allocationTableTemplate(rows)
      : empty(block.status === "skipped" ? "Market overview runs on postmarket/weekly pipeline." : "No allocation rows.");
  }

  const summaryTable = document.getElementById("marketSummaryTable");
  const backtestMeta = document.getElementById("marketBacktestMeta");
  const summaryRows = (block.backtest?.summary || []);
  if (backtestMeta) {
    backtestMeta.textContent = block.backtest?.period_months
      ? `${block.backtest.period_months}-month window · sorted by Sharpe ratio`
      : "Sorted by Sharpe ratio";
  }
  if (summaryTable) {
    summaryTable.innerHTML = summaryRows.length
      ? backtestSummaryTableTemplate(summaryRows, activeName)
      : empty("Backtest summary unavailable in this snapshot.");
  }

  window.requestAnimationFrame(() => {
    drawMarketPerformanceChart(block, activeName);
    drawMarketWallSignalChart(block);
  });

  const riskTable = document.getElementById("marketRiskTable");
  const risks = filterItems((block.risk_by_strategy || {})[activeName] || []);
  if (riskTable) {
    riskTable.innerHTML = risks.length
      ? riskTableTemplate(risks)
      : empty("No risk rows for this portfolio.");
  }

  const notes = document.getElementById("marketNotes");
  if (notes) {
    const lines = [block.methodology, ...(block.notes || [])].filter(Boolean);
    notes.innerHTML = lines.length
      ? lines.map((line) => `<article class="row"><p>${escapeHtml(cleanGwCopy(line))}</p></article>`).join("")
      : empty("No notes in this snapshot.");
  }
}

function backtestSummaryTableTemplate(rows, highlighted) {
  const stat = (value, suffix = "") => (
    value == null || value === "" || !Number.isFinite(Number(value))
      ? "n/a"
      : `${Number(value).toFixed(2)}${suffix}`
  );
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Strategy</th>
          <th>Total Return</th>
          <th>CAGR</th>
          <th>Volatility</th>
          <th>Sharpe</th>
          <th>Max DD</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => `
          <tr class="searchable${row.strategy === highlighted ? " row-highlight" : ""}${row.strategy === MARKET_GW_STRATEGY ? " row-highlight-gw" : ""}${row.strategy === MARKET_FLOW_STRATEGY ? " row-highlight-flow" : ""}" data-search="${escapeAttribute(row.strategy || "")}">
            <td><strong>${escapeHtml(displayStrategyName(row.strategy))}</strong>${row.proxy_horizon ? `<small>${escapeHtml(String(row.proxy_horizon).toUpperCase())} proxy</small>` : ""}</td>
            <td>${stat(row.total_return_pct, "%")}</td>
            <td>${stat(row.cagr_pct, "%")}</td>
            <td>${stat(row.volatility_pct, "%")}</td>
            <td>${stat(row.sharpe_ratio)}</td>
            <td>${stat(row.max_drawdown_pct, "%")}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function drawMarketPerformanceChart(block, highlighted) {
  const chart = document.getElementById("marketPerformanceChart");
  const legend = document.getElementById("marketChartLegend");
  if (!chart) return;
  const seriesMap = block.backtest?.series || {};
  const keys = marketOverviewPortfolioNames({ ...block, portfolio_names: Object.keys(seriesMap) })
    .filter((name) => name !== "Best Performing");
  if (!keys.length) {
    if (legend) legend.innerHTML = "";
    chart.innerHTML = `<div class="market-chart-empty">Backtest series unavailable.</div>`;
    return;
  }

  const width = 1440;
  const height = 560;
  const padLeft = 58;
  const padTop = 10;
  const padRight = 28;
  const padBottom = 50;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const parsed = keys.map((name) => ({
    name,
    points: (seriesMap[name] || [])
      .map((p) => ({ date: new Date(p.date), value: Number(p.value) }))
      .filter((p) => Number.isFinite(p.date.getTime()) && Number.isFinite(p.value)),
  })).filter((s) => s.points.length > 1);

  if (!parsed.length) {
    chart.innerHTML = `<div class="market-chart-empty">No drawable backtest series in this snapshot.</div>`;
    return;
  }

  const allDates = parsed.flatMap((s) => s.points.map((p) => p.date.getTime()));
  const minX = Math.min(...allDates);
  const maxX = Math.max(...allDates);
  const allY = parsed.flatMap((s) => s.points.map((p) => p.value));
  let minY = Math.min(...allY);
  let maxY = Math.max(...allY);
  const span = Math.max(maxY - minY, 1e-6);
  minY = minY - span * 0.08;
  maxY = maxY + span * 0.08;

  const xFor = (date) => padLeft + ((date.getTime() - minX) / Math.max(maxX - minX, 1)) * plotW;
  const yFor = (value) => padTop + (1 - (value - minY) / Math.max(maxY - minY, 1e-6)) * plotH;
  const linePath = (points) => points.map((pt, idx) => {
    const x = xFor(pt.date).toFixed(2);
    const y = yFor(pt.value).toFixed(2);
    return `${idx === 0 ? "M" : "L"}${x} ${y}`;
  }).join(" ");
  const yTicks = [minY, minY + (maxY - minY) / 2, maxY];
  const dateFmt = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
  const startLabel = dateFmt.format(new Date(minX));
  const endLabel = dateFmt.format(new Date(maxX));
  const seriesPaths = parsed.map((series) => {
    const isFlow = series.name === MARKET_FLOW_STRATEGY;
    const isHighlight = series.name === highlighted && !isFlow;
    const isSpy = series.name === "S&P 500";
    let stroke = brandColors.muted;
    let alpha = 0.35;
    let strokeWidth = 1.2;
    let dash = "";
    if (isSpy) {
      stroke = brandColors.red;
      alpha = 1;
      strokeWidth = 2.4;
      dash = "7 5";
    } else if (isFlow) {
      stroke = brandColors.teal;
      alpha = 1;
      strokeWidth = 3.2;
    } else if (isHighlight) {
      stroke = brandColors.blue;
      alpha = 1;
      strokeWidth = 2.8;
    }
    return `<path d="${linePath(series.points)}" fill="none" stroke="${stroke}" stroke-width="${strokeWidth}" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="${dash}" opacity="${alpha}"></path>`;
  }).join("");

  chart.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      <rect x="0" y="0" width="${width}" height="${height}" rx="8" fill="transparent"></rect>
      <rect x="${padLeft}" y="${padTop}" width="${plotW}" height="${plotH}" rx="6" fill="${brandColors.surfaceAlt}" opacity="0.42"></rect>
      ${yTicks.map((tick, tickIndex) => {
        const y = yFor(tick).toFixed(2);
        return `
          ${tickIndex === 1 ? `<line x1="${padLeft}" y1="${y}" x2="${width - padRight}" y2="${y}" stroke="${brandColors.line}" stroke-dasharray="4 5" opacity="0.45"></line>` : ""}
          <text x="${padLeft - 10}" y="${Number(y) + 4}" text-anchor="end">${tick.toFixed(2)}</text>
        `;
      }).join("")}
      ${seriesPaths}
      <text x="${padLeft}" y="${height - 14}">${escapeHtml(startLabel)}</text>
      <text x="${width - padRight}" y="${height - 14}" text-anchor="end">${escapeHtml(endLabel)}</text>
    </svg>
  `;

  if (legend) {
    const hasFlow = parsed.some((s) => s.name === MARKET_FLOW_STRATEGY);
    legend.innerHTML = [
      hasFlow ? `<span><i style="background:${brandColors.teal}"></i>Flow + Signals</span>` : "",
      `<span><i style="background:${brandColors.blue}"></i>${escapeHtml(displayStrategyName(highlighted) || "Highlighted")}</span>`,
      `<span><i class="dashed" style="color:${brandColors.red}"></i>S&amp;P 500</span>`,
      `<span><i style="background:${brandColors.muted};opacity:0.5"></i>Other strategies</span>`,
    ]
      .filter(Boolean)
      .join("");
  }
}

function marketWallRawSignals(block) {
  return (
    block.wall_vol_signals ||
    block.wallVolSignals ||
    block.market_signals ||
    block.marketSignals ||
    state.payload?.wall_vol_signals ||
    state.payload?.market_signals?.wall_vol_signals ||
    null
  );
}

function marketSignalNumber(...values) {
  for (const value of values) {
    const num = Number(value);
    if (Number.isFinite(num)) return num;
  }
  return null;
}

function marketSignalDate(value) {
  const parsed = value ? new Date(value) : null;
  return parsed && Number.isFinite(parsed.getTime()) ? parsed : null;
}

function marketSignalStd(values) {
  if (!values.length) return 0;
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length;
  return Math.sqrt(variance);
}

function marketSignalMedian(values) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function marketSignalReturns(points, lookback, index) {
  if (index < lookback) return 0;
  const current = Number(points[index]?.value);
  const prior = Number(points[index - lookback]?.value);
  if (!Number.isFinite(current) || !Number.isFinite(prior) || prior === 0) return 0;
  return (current / prior - 1) * 100;
}

function marketSignalRealizedVol(points, lookback, index) {
  if (index < lookback + 1) return 0;
  const returns = [];
  for (let i = index - lookback + 1; i <= index; i += 1) {
    const current = Number(points[i]?.value);
    const prior = Number(points[i - 1]?.value);
    if (Number.isFinite(current) && Number.isFinite(prior) && prior !== 0) {
      returns.push((current / prior - 1) * 100);
    }
  }
  return marketSignalStd(returns);
}

function normalizeMarketWallSeries(seriesLike) {
  if (!Array.isArray(seriesLike)) return [];
  return seriesLike
    .map((row) => {
      const date = marketSignalDate(row.date || row.as_of || row.timestamp);
      const callWallPct = marketSignalNumber(
        row.call_wall_pct,
        row.sectors_pct_to_call_wall,
        row.sector_pct_to_call_wall,
        row.distance_pct,
        row.value
      );
      if (!date || callWallPct == null) return null;
      return {
        date,
        callWallPct,
        median: marketSignalNumber(row.median, row.middle, row.average),
        upper1sd: marketSignalNumber(row.upper_1sd, row.upper_1sigma, row.plus_1sd, row.plus_1sigma),
        lower1sd: marketSignalNumber(row.lower_1sd, row.lower_1sigma, row.minus_1sd, row.minus_1sigma),
        volRatio: marketSignalNumber(row.spy_vix3m_vix1m, row.spy_vol_ratio, row.vol_ratio),
        volRatioZ: marketSignalNumber(row.spy_vix3m_vix1m_z, row.spy_vol_ratio_z, row.vol_ratio_z),
        toppingCount: marketSignalNumber(row.topping_count, row.topping_pattern_count, row.top_count),
        toppingThreshold: marketSignalNumber(row.topping_threshold, row.topping_high_threshold),
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.date - b.date);
}

function buildRealMarketWallSignals(block) {
  const raw = marketWallRawSignals(block);
  if (!raw) return null;
  const series =
    raw.sectors_to_call_wall_average ||
    raw.sectors_pct_to_call_wall_average ||
    raw.sector_call_wall_average ||
    raw.call_wall_average ||
    raw.series ||
    [];
  const points = normalizeMarketWallSeries(series);
  if (!points.length) return null;
  const values = points.map((point) => point.callWallPct).filter(Number.isFinite);
  const fallbackMedian = marketSignalNumber(raw.median, raw.middle) ?? marketSignalMedian(values);
  const fallbackStd = marketSignalNumber(raw.std, raw.stdev, raw.standard_deviation) ?? marketSignalStd(values);
  const toppingThreshold = marketSignalNumber(raw.topping_threshold, raw.topping_high_threshold) ?? 400;
  points.forEach((point) => {
    point.median = point.median ?? fallbackMedian;
    point.upper1sd = point.upper1sd ?? point.median + fallbackStd;
    point.lower1sd = point.lower1sd ?? point.median - fallbackStd;
    point.volRatio = point.volRatio ?? 1;
    point.volRatioZ = point.volRatioZ ?? 0;
    point.toppingCount = point.toppingCount ?? 0;
    point.toppingThreshold = point.toppingThreshold ?? toppingThreshold;
  });
  return {
    source: raw.source || "call-wall feed",
    isProxy: false,
    points,
    note:
      raw.note ||
      "Sectors % to call wall averages ETF distance to call-wall resistance. Yellow fires on first cross below -1 sigma; purple marks topping clusters; red marks SPY vol sigma stress.",
  };
}

function buildProxyMarketWallSignals(block) {
  const spySeries = (block.backtest?.series || {})["S&P 500"] || [];
  const sourcePoints = spySeries
    .map((row) => ({
      date: marketSignalDate(row.date),
      value: Number(row.value),
    }))
    .filter((row) => row.date && Number.isFinite(row.value))
    .sort((a, b) => a.date - b.date);
  if (sourcePoints.length < 12) return null;

  let rollingHigh = sourcePoints[0].value;
  const seeded = sourcePoints.map((point, index) => {
    rollingHigh = Math.max(rollingHigh, point.value);
    const ret5 = marketSignalReturns(sourcePoints, 5, index);
    const ret21 = marketSignalReturns(sourcePoints, 21, index);
    const vol5 = marketSignalRealizedVol(sourcePoints, 5, index);
    const vol21 = marketSignalRealizedVol(sourcePoints, 21, index);
    const drawdownPct = rollingHigh ? (point.value / rollingHigh - 1) * 100 : 0;
    const callWallPct = Math.max(-2.5, Math.min(9.5, 5.25 - Math.max(ret5, 0) * 0.72 - Math.max(ret21, 0) * 0.16 + Math.abs(Math.min(drawdownPct, 0)) * 0.22));
    const volRatio = vol21 > 0 ? vol5 / vol21 : 1;
    return { ...point, ret5, ret21, drawdownPct, callWallPct, volRatio };
  });
  const values = seeded.map((point) => point.callWallPct);
  const median = marketSignalMedian(values);
  const std = marketSignalStd(values) || 1;
  const volRatios = seeded.map((point) => point.volRatio).filter(Number.isFinite);
  const volMedian = marketSignalMedian(volRatios);
  const volStd = marketSignalStd(volRatios) || 0.1;
  const points = seeded.map((point) => {
    const volRatioZ = (point.volRatio - volMedian) / volStd;
    const toppingCount = Math.max(
      0,
      Math.min(1000, Math.round(245 + Math.max(point.ret21, 0) * 18 + Math.max(point.ret5, 0) * 24 + Math.max(volRatioZ, 0) * 62))
    );
    return {
      date: point.date,
      callWallPct: point.callWallPct,
      median,
      upper1sd: median + std,
      lower1sd: median - std,
      volRatio: point.volRatio,
      volRatioZ,
      toppingCount,
      toppingThreshold: 400,
    };
  });
  return {
    source: "SPY-derived proxy",
    isProxy: true,
    points,
    note:
      "Proxy mode: using S&P 500 backtest history to shape the chart until the sector ETF call-wall and VIX1M/VIX3M feed is wired. Do not treat this as live options-wall data.",
  };
}

function buildMarketWallSignals(block) {
  return buildRealMarketWallSignals(block) || buildProxyMarketWallSignals(block);
}

function firstClusterIndexes(points, predicate) {
  const indexes = [];
  let wasActive = false;
  points.forEach((point, index) => {
    const active = Boolean(predicate(point, index));
    if (active && !wasActive) indexes.push(index);
    wasActive = active;
  });
  return indexes;
}

function formatMarketSignalPercent(value) {
  return value == null || !Number.isFinite(Number(value)) ? "n/a" : `${Number(value).toFixed(2)}%`;
}

function formatMarketSignalRatio(value) {
  return value == null || !Number.isFinite(Number(value)) ? "n/a" : Number(value).toFixed(2);
}

function renderMarketSignalKpis(signal) {
  const target = document.getElementById("marketWallSignalKpis");
  if (!target) return;
  const latest = signal.points[signal.points.length - 1];
  const callActive = latest.callWallPct <= latest.lower1sd;
  const volActive = latest.volRatioZ >= 1.2;
  const toppingActive = latest.toppingCount >= latest.toppingThreshold;
  const cards = [
    {
      label: "Sectors % to call wall",
      value: formatMarketSignalPercent(latest.callWallPct),
      detail: callActive ? "Below -1 sigma sell rail" : "Upside distance still open",
      className: callActive ? "signal-warning" : "",
    },
    {
      label: "-1 sigma sell line",
      value: formatMarketSignalPercent(latest.lower1sd),
      detail: "Yellow fires on first cross below",
      className: callActive ? "signal-warning" : "",
    },
    {
      label: "SPY VIX3M / VIX1M",
      value: formatMarketSignalRatio(latest.volRatio),
      detail: `z ${formatMarketSignalRatio(latest.volRatioZ)}${volActive ? " · stress" : ""}`,
      className: volActive ? "signal-danger" : "",
    },
    {
      label: "Topping pattern count",
      value: latest.toppingCount == null ? "n/a" : `${Math.round(latest.toppingCount)} / 1000`,
      detail: `cluster threshold ${Math.round(latest.toppingThreshold || 400)}`,
      className: toppingActive ? "signal-purple" : "",
    },
  ];
  target.innerHTML = cards
    .map(
      (card) => `
        <article class="market-signal-card ${card.className}">
          <span>${escapeHtml(card.label)}</span>
          <strong>${escapeHtml(card.value)}</strong>
          <small>${escapeHtml(card.detail)}</small>
        </article>
      `
    )
    .join("");
}

function drawMarketWallSignalChart(block) {
  const chart = document.getElementById("marketWallSignalChart");
  const legend = document.getElementById("marketWallSignalLegend");
  const note = document.getElementById("marketWallSignalNote");
  if (!chart) return;
  const signal = buildMarketWallSignals(block);
  if (!signal || !signal.points.length) {
    chart.innerHTML = `<div class="market-chart-empty">No call-wall or SPY proxy history available in this snapshot.</div>`;
    if (legend) legend.innerHTML = "";
    if (note) note.textContent = "";
    const kpis = document.getElementById("marketWallSignalKpis");
    if (kpis) kpis.innerHTML = "";
    return;
  }

  renderMarketSignalKpis(signal);
  if (note) note.textContent = signal.note;

  const points = signal.points;
  const width = 1100;
  const height = 560;
  const padLeft = 64;
  const padRight = 40;
  const padTop = 22;
  const padBottom = 44;
  const gap = 36;
  const topH = 168;
  const bottomTop = padTop + topH + gap;
  const bottomH = height - bottomTop - padBottom;
  const plotW = width - padLeft - padRight;
  const minX = Math.min(...points.map((point) => point.date.getTime()));
  const maxX = Math.max(...points.map((point) => point.date.getTime()));
  const xFor = (date) => padLeft + ((date.getTime() - minX) / Math.max(maxX - minX, 1)) * plotW;

  const bottomValues = points.flatMap((point) => [point.callWallPct, point.median, point.upper1sd, point.lower1sd]).filter(Number.isFinite);
  let minY = Math.min(...bottomValues);
  let maxY = Math.max(...bottomValues);
  const yPad = Math.max((maxY - minY) * 0.16, 0.65);
  minY -= yPad;
  maxY += yPad;
  const yBottom = (value) => bottomTop + (1 - (value - minY) / Math.max(maxY - minY, 1e-6)) * bottomH;

  const topValues = points.flatMap((point) => [point.volRatioZ, (point.toppingCount - (point.toppingThreshold || 400)) / 160]).filter(Number.isFinite);
  let topMin = Math.min(-1.5, ...topValues);
  let topMax = Math.max(2.25, ...topValues);
  const topPad = Math.max((topMax - topMin) * 0.12, 0.25);
  topMin -= topPad;
  topMax += topPad;
  const yTop = (value) => padTop + (1 - (value - topMin) / Math.max(topMax - topMin, 1e-6)) * topH;

  const pathFor = (series, yFor) =>
    series
      .map((point, index) => {
        const x = xFor(point.date).toFixed(2);
        const y = yFor(point.value).toFixed(2);
        return `${index === 0 ? "M" : "L"}${x} ${y}`;
      })
      .join(" ");
  const callSeries = points.map((point) => ({ date: point.date, value: point.callWallPct }));
  const medianSeries = points.map((point) => ({ date: point.date, value: point.median }));
  const upperSeries = points.map((point) => ({ date: point.date, value: point.upper1sd }));
  const lowerSeries = points.map((point) => ({ date: point.date, value: point.lower1sd }));
  const volSeries = points.map((point) => ({ date: point.date, value: point.volRatioZ }));
  const toppingSeries = points.map((point) => ({
    date: point.date,
    value: (point.toppingCount - (point.toppingThreshold || 400)) / 160,
  }));
  const callSignalIndexes = firstClusterIndexes(points, (point, index) => {
    const prior = index > 0 ? points[index - 1] : null;
    return point.callWallPct <= point.lower1sd && (!prior || prior.callWallPct > prior.lower1sd);
  });
  const volSignalIndexes = firstClusterIndexes(points, (point) => point.volRatioZ >= 1.2);
  const toppingIndexes = firstClusterIndexes(points, (point) => point.toppingCount >= (point.toppingThreshold || 400));
  const dateFmt = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
  const startLabel = dateFmt.format(new Date(minX));
  const endLabel = dateFmt.format(new Date(maxX));
  const midLabel = dateFmt.format(new Date(minX + (maxX - minX) / 2));

  chart.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-label="Wall and volatility exhaustion chart" role="img">
      <rect x="0" y="0" width="${width}" height="${height}" rx="8" fill="transparent"></rect>
      <rect x="${padLeft}" y="${padTop}" width="${plotW}" height="${topH}" rx="6" fill="${brandColors.surfaceAlt}" opacity="0.46"></rect>
      <rect x="${padLeft}" y="${bottomTop}" width="${plotW}" height="${bottomH}" rx="6" fill="${brandColors.surfaceAlt}" opacity="0.56"></rect>
      <line x1="${padLeft}" y1="${yTop(0).toFixed(2)}" x2="${width - padRight}" y2="${yTop(0).toFixed(2)}" stroke="${brandColors.line}" stroke-dasharray="4 5" opacity="0.6"></line>
      <line x1="${padLeft}" y1="${yTop(1.2).toFixed(2)}" x2="${width - padRight}" y2="${yTop(1.2).toFixed(2)}" stroke="${brandColors.red}" stroke-dasharray="7 5" opacity="0.55"></line>
      <path d="${pathFor(volSeries, yTop)}" fill="none" stroke="${brandColors.blue}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"></path>
      <path d="${pathFor(toppingSeries, yTop)}" fill="none" stroke="${brandColors.plum}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"></path>
      <path d="${pathFor(upperSeries, yBottom)}" fill="none" stroke="${brandColors.muted}" stroke-width="1.4" stroke-dasharray="8 6" opacity="0.58"></path>
      <path d="${pathFor(medianSeries, yBottom)}" fill="none" stroke="${brandColors.ink}" stroke-width="1.4" stroke-dasharray="3 6" opacity="0.54"></path>
      <path d="${pathFor(lowerSeries, yBottom)}" fill="none" stroke="${brandColors.yellow}" stroke-width="1.8" stroke-dasharray="8 5" opacity="0.9"></path>
      <path d="${pathFor(callSeries, yBottom)}" fill="none" stroke="${brandColors.yellow}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"></path>
      ${callSignalIndexes
        .map((index) => {
          const point = points[index];
          return `<circle cx="${xFor(point.date).toFixed(2)}" cy="${yBottom(point.callWallPct).toFixed(2)}" r="6.5" fill="${brandColors.yellow}" stroke="${brandColors.ink}" stroke-width="1.5"></circle>`;
        })
        .join("")}
      ${volSignalIndexes
        .map((index) => {
          const point = points[index];
          const x = xFor(point.date).toFixed(2);
          const y = yTop(point.volRatioZ).toFixed(2);
          return `<path d="M${x} ${Number(y) - 7} L${Number(x) + 7} ${y} L${x} ${Number(y) + 7} L${Number(x) - 7} ${y} Z" fill="${brandColors.red}" opacity="0.88"></path>`;
        })
        .join("")}
      ${toppingIndexes
        .map((index) => {
          const point = points[index];
          return `<circle cx="${xFor(point.date).toFixed(2)}" cy="${yTop((point.toppingCount - (point.toppingThreshold || 400)) / 160).toFixed(2)}" r="6" fill="${brandColors.plum}" opacity="0.92"></circle>`;
        })
        .join("")}
      <text x="${padLeft}" y="${padTop - 7}">SPY vol sigma / topping cluster</text>
      <text x="${padLeft}" y="${bottomTop - 10}">Sectors % to call wall average</text>
      <text x="${padLeft - 10}" y="${yBottom(maxY - yPad).toFixed(2)}" text-anchor="end">+1σ</text>
      <text x="${padLeft - 10}" y="${yBottom(points[points.length - 1].median).toFixed(2)}" text-anchor="end">mid</text>
      <text x="${padLeft - 10}" y="${yBottom(points[points.length - 1].lower1sd).toFixed(2)}" text-anchor="end">-1σ</text>
      <text x="${width - padRight + 8}" y="${yTop(1.2).toFixed(2)}">1.2σ</text>
      <text x="${padLeft}" y="${height - 14}">${escapeHtml(startLabel)}</text>
      <text x="${padLeft + plotW / 2}" y="${height - 14}" text-anchor="middle">${escapeHtml(midLabel)}</text>
      <text x="${width - padRight}" y="${height - 14}" text-anchor="end">${escapeHtml(endLabel)}</text>
    </svg>
  `;

  if (legend) {
    legend.innerHTML = [
      `<span><i style="background:${brandColors.yellow}"></i>Sectors % to call wall</span>`,
      `<span><i class="dashed" style="color:${brandColors.yellow}"></i>-1σ yellow sell rail</span>`,
      `<span><i style="background:${brandColors.blue}"></i>SPY VIX3M / VIX1M z</span>`,
      `<span><i style="background:${brandColors.plum}"></i>Topping cluster</span>`,
      signal.isProxy ? `<span><i style="background:${brandColors.muted};opacity:0.55"></i>${escapeHtml(signal.source)}</span>` : "",
    ]
      .filter(Boolean)
      .join("");
  }
}

function renderAllocation() {
  const block = state.payload.portfolio_allocation || {};
  const summary = document.getElementById("allocationSummary");
  if (summary) {
    summary.textContent = block.as_of
      ? `As of ${dateTimeShort(block.as_of)} · ${displayStrategyName(block.default_strategy || CURRENT_PORTFOLIO_LABEL)}`
      : "Model weights, share sizing, and risk targets";
  }

  const kpis = document.getElementById("allocationKpis");
  if (kpis) {
    const current = block.current || {};
    kpis.innerHTML = [
      {
        label: "Available cash",
        value: block.available_cash == null ? "n/a" : money.format(block.available_cash),
        detail: "Configured sizing basis in portfolio_allocation.yaml",
      },
      {
        label: "Cost basis",
        value: current.cost_basis == null ? "n/a" : money.format(current.cost_basis),
        detail: "Invested notional for highlighted strategy",
      },
      {
        label: "Remaining cash",
        value: current.remaining_cash == null ? "n/a" : money.format(current.remaining_cash),
        detail: "Unallocated after whole-share sizing",
      },
      {
        label: "Positions",
        value: current.position_count == null ? "n/a" : String(current.position_count),
        detail: "Non-zero share lines",
      },
    ].map(kpiTemplate).join("");
  }

  const strategyTitle = document.getElementById("allocationStrategyTitle");
  const strategyMeta = document.getElementById("allocationStrategyMeta");
  const current = block.current || {};
  if (strategyTitle) strategyTitle.textContent = current.name || block.default_strategy || "Current Allocation";
  if (strategyMeta) {
    strategyMeta.textContent = current.cost_basis != null
      ? `Cost basis ${money.format(current.cost_basis)} · ${current.position_count || 0} positions`
      : "Share counts at configured cash";
  }

  const allocTable = document.getElementById("allocationTable");
  if (allocTable) {
    const rows = filterItems(current.allocation || []);
    allocTable.innerHTML = rows.length
      ? allocationTableTemplate(rows)
      : empty(block.status === "skipped" ? "Allocation runs on postmarket/weekly pipeline." : "No allocation rows in this snapshot.");
  }

  const buckets = document.getElementById("allocationBuckets");
  if (buckets) {
    const bucketRows = block.by_bucket || [];
    buckets.innerHTML = bucketRows.length
      ? bucketRows.map((row) => `
          <article class="row searchable" data-search="${escapeHtml(`${row.bucket} ${row.weight_pct}`)}">
            <strong>${escapeHtml(resolveBucketLabel(row.bucket, row))}</strong>
            <span>${Number(row.weight_pct || 0).toFixed(2)}% of current book</span>
          </article>
        `).join("")
      : empty("No bucket mix available.");
  }

  const riskTable = document.getElementById("allocationRiskTable");
  if (riskTable) {
    const risks = filterItems(block.risk || []);
    riskTable.innerHTML = risks.length
      ? riskTableTemplate(risks)
      : empty("No risk rows — need OHLC history and positive share counts.");
  }

  const strategies = document.getElementById("allocationStrategies");
  if (strategies) {
    const alt = block.strategies || [];
    strategies.innerHTML = alt.length
      ? alt.map((strategy) => strategySummaryTemplate(strategy)).join("")
      : empty("Alternate model portfolios appear on weekly runs (Factor ETF, Varadi Set 1).");
  }

  const notes = document.getElementById("allocationNotes");
  if (notes) {
    const lines = [block.methodology, ...(block.notes || [])].filter(Boolean);
    notes.innerHTML = lines.length
      ? lines.map((line) => `<article class="row"><p>${escapeHtml(cleanGwCopy(line))}</p></article>`).join("")
      : empty("No allocation notes in this snapshot.");
  }
}

function allocationTableTemplate(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Ticker</th>
          <th>Bucket</th>
          <th>Alloc %</th>
          <th>Price</th>
          <th>Portion</th>
          <th>Shares</th>
          <th>Cost basis</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td><strong>${escapeHtml(row.symbol || "")}</strong></td>
            <td>${escapeHtml(resolveBucketLabel(row.bucket || "unmapped", row))}</td>
            <td>${Number(row.allocation_pct || 0).toFixed(2)}%</td>
            <td>${row.price == null ? "n/a" : money.format(row.price)}</td>
            <td>${row.portion_usd == null ? "n/a" : money.format(row.portion_usd)}</td>
            <td>${row.shares == null ? "0" : Number(row.shares).toLocaleString()}</td>
            <td>${row.cost_basis == null ? "n/a" : money.format(row.cost_basis)}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function riskTableTemplate(rows) {
  return `
    <table class="core-position-table">
      <thead>
        <tr>
          <th>Ticker</th>
          <th>Shares</th>
          <th>Alloc %</th>
          <th>Stop</th>
          <th>% to stop</th>
          <th>Target</th>
          <th>% to target</th>
          <th>Risk to stop</th>
          <th>Risk to target</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => `
          <tr class="searchable" data-search="${searchAttribute(row)}">
            <td><strong>${escapeHtml(row.symbol || "")}</strong></td>
            <td>${Number(row.shares || 0).toLocaleString()}</td>
            <td>${Number(row.allocation_pct || 0).toFixed(2)}%</td>
            <td>${row.stop_loss == null ? "n/a" : money.format(row.stop_loss)}</td>
            <td>${formatPct(row.percent_to_stop)}</td>
            <td>${row.price_target == null ? "n/a" : money.format(row.price_target)}</td>
            <td>${formatPct(row.percent_to_target)}</td>
            <td>${row.risk_to_stop_usd == null ? "n/a" : money.format(row.risk_to_stop_usd)}</td>
            <td>${row.risk_to_target_usd == null ? "n/a" : money.format(row.risk_to_target_usd)}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function strategySummaryTemplate(strategy) {
  const top = (strategy.allocation || []).slice(0, 5);
  return `
    <article class="row searchable" data-search="${escapeHtml(strategy.name || "")}">
      <strong>${escapeHtml(strategy.name || "Strategy")}</strong>
      <span>Cost basis ${money.format(strategy.cost_basis || 0)} · ${strategy.position_count || 0} positions · Remaining ${money.format(strategy.remaining_cash || 0)}</span>
      <p>${top.map((row) => `${escapeHtml(row.symbol)} ${Number(row.allocation_pct || 0).toFixed(1)}%`).join(" · ") || "No holdings"}</p>
    </article>
  `;
}

function flowCardTemplate(row) {
  const flowSig = flowSignalForRow(row);
  const signalClass = flowSig === "Buy" ? "positive" : flowSig === "Sell" ? "negative" : "";
  const pctVal = flowPctForRow(row);
  const ratioLabel = isLegacyFlowSignalMode()
    ? row.buy_ratio_label_legacy || row.buy_ratio_label || "n/a"
    : row.buy_ratio_label || "n/a";
  const pctLabel = isLegacyFlowSignalMode() ? "Short share" : "DPI";
  const price = flowPriceForRow(row);
  const pricePart = price == null ? "" : `<strong>Last price:</strong> ${money.format(price)} | `;
  return `
    <article class="idea research-card searchable" data-search="${searchAttribute(row)}">
      <h3>
        <span>${escapeHtml(row.symbol || "Symbol")}</span>
        <span class="tag ${signalClass}">${escapeHtml(flowSig || "Neutral")}</span>
      </h3>
      <p><strong>${pctLabel}:</strong> ${pctVal == null ? "n/a" : `${Number(pctVal).toFixed(1)}%`} | <strong>Buy/sell proxy ratio:</strong> ${escapeHtml(ratioLabel)}${!isLegacyFlowSignalMode() && row.dix_dollar_pct != null ? ` | <strong>DIX $:</strong> ${Number(row.dix_dollar_pct).toFixed(1)}%` : ""}</p>
      <p><strong>Volume:</strong> bought ${Number(row.bought_volume || 0).toLocaleString()} / sold ${Number(row.sold_volume || 0).toLocaleString()} (total ${Number(row.total_volume || 0).toLocaleString()})${row.buy_pressure_score != null ? ` | <strong>Buy pressure:</strong> ${escapeHtml(number.format(row.buy_pressure_score))}` : ""}</p>
      <p>${pricePart}<strong>5D price:</strong> ${escapeHtml(fiveDayPriceLabel(row))}${row.in_portfolio ? " | In portfolio" : ""}</p>
      <p>${escapeHtml(row.interpretation || "")}</p>
      <div class="tags">
        <span class="tag">TRF proxy</span>
        ${row.in_watchlist ? '<span class="tag">Watchlist</span>' : ""}
      </div>
    </article>
  `;
}

function flowDecisionTableTemplate(rows, expandedRows = []) {
  const metricLabel = isLegacyFlowSignalMode() ? "Short %" : "DPI";
  const allRows = [...rows, ...expandedRows];
  const maxStrength = Math.max(1, ...allRows.map((row) => Number(row.flow_strength || 0)));
  const renderRows = (items) => items.map((row) => {
    const sig = String(row.flow_signal || flowSignalForRow(row) || "Neutral");
    const sigClass = sig.toLowerCase() === "buy" ? "buy" : sig.toLowerCase() === "sell" ? "sell" : "neutral";
    const strength = Number(row.flow_strength || 0);
    const strengthPct = Math.min(100, Math.max(5, (strength / maxStrength) * 100));
    const metric = row.flow_metric_pct == null ? "n/a" : `${Number(row.flow_metric_pct).toFixed(1)}%`;
    const ratio = row.flow_metric_ratio == null ? "n/a" : Number(row.flow_metric_ratio).toFixed(2);
    const volume = Number(row.flow_total_volume || row.total_volume || 0);
    const priceLabel = flowPriceLabel(row);
    const actionText = sigClass === "buy"
      ? "Flow says buy-lean"
      : sigClass === "sell"
        ? "Flow says sell-lean"
        : "Flow neutral";
    const decisionDetail = sigClass === "buy"
      ? `${strength.toFixed(1)} pts above buy band`
      : sigClass === "sell"
        ? `${strength.toFixed(1)} pts below sell band`
        : "inside neutral band";
    const evidenceButton = evidenceButtonTemplate({
      title: `${row.symbol || "Symbol"} flow evidence`,
      symbol: row.symbol,
      decision: actionText,
      sources: ["FINRA TRF", isLegacyFlowSignalMode() ? "Legacy TRF bands" : "SqueezeMetrics DPI bands"],
      freshness: row.as_of || row.date || "current snapshot",
      method: row.flow_threshold_label || flowSignalModeLabel(),
      why: `${metricLabel} ${metric}; buy/sell proxy ${ratio}; strength ${strength.toFixed(1)}.`,
      notes: [
        priceLabel,
        volume ? `${volume.toLocaleString()} TRF shares included in the read.` : "",
        decisionDetail,
      ],
      metrics: {
        signal: sig,
        [metricLabel]: metric,
        strength: `${strength.toFixed(1)} pts`,
        volume: volume ? volume.toLocaleString() : "n/a",
      },
    });
    return `
      <tr class="flow-decision-row flow-decision-${sigClass} searchable" data-search="${searchAttribute(row)}">
        <td><span class="flow-signal-pill">${escapeHtml(sig)}</span></td>
        <td>
          <strong>${escapeHtml(row.symbol || "Symbol")}</strong>
          ${priceLabel ? `<small>${escapeHtml(priceLabel)}</small>` : ""}
        </td>
        <td>
          <strong>${escapeHtml(metric)}</strong>
          <small>${escapeHtml(row.flow_threshold_label || "")}</small>
        </td>
        <td>
          <div class="flow-strength-meter" aria-label="${escapeAttribute(`${sig} strength ${strength.toFixed(1)}`)}">
            <span style="width: ${strengthPct}%"></span>
          </div>
          <small>${escapeHtml(strength.toFixed(1))} pts past band</small>
        </td>
        <td>
          <strong>${escapeHtml(ratio)}</strong>
          <small>buy/sell proxy</small>
        </td>
        <td>
          <strong>${escapeHtml(volume ? volume.toLocaleString() : "n/a")}</strong>
          <small>TRF shares</small>
        </td>
        <td>
          <strong>${escapeHtml(actionText)}</strong>
          <small>${escapeHtml(decisionDetail)}</small>
          ${evidenceButton}
        </td>
      </tr>
    `;
  }).join("");
  const expandedBuyCount = expandedRows.filter((row) => String(row.flow_signal || "").toLowerCase() === "buy").length;
  const expandedSellCount = expandedRows.filter((row) => String(row.flow_signal || "").toLowerCase() === "sell").length;
  const columns = ["Signal", "Name", metricLabel, "How strong", "Buy / sell", "Volume", "Flow read"];
  return `
    ${dataTableTemplate({
      columns,
      rows: [renderRows(rows)],
      className: "core-position-table flow-decision-table",
      caption: "Institutional flow buy and sell signals",
    })}
    ${expandedRows.length ? `
      <details class="flow-decision-more">
        <summary>
          <span>Show ${expandedRows.length} more major flow signals</span>
          <small>${expandedBuyCount} buy above band · ${expandedSellCount} sell below band · ${escapeHtml(flowSignalModeLabel())}</small>
        </summary>
        <div class="flow-decision-more-table">
          ${dataTableTemplate({
            columns,
            rows: [renderRows(expandedRows)],
            className: "core-position-table flow-decision-table flow-decision-table-expanded",
            caption: "Additional institutional flow signals",
          })}
        </div>
      </details>
    ` : ""}
  `;
}

function renderMethodology() {
  const method = state.payload.methodology || {};
  const current = method.current_run || {};
  const pipeline = method.pipeline || {};
  const scoring = method.scoring_model || {};
  const risk = method.risk_and_sizing || {};
  const privacy = method.public_privacy || {};
  const dataHealth = state.payload.data_health || {};
  const freshness = state.payload.freshness || {};
  const summary = document.getElementById("methodSummary");
  if (summary) {
    summary.textContent = method.updated_by_backend
      ? `Generated by backend ${method.version || ""}`.trim()
      : "Derived from current public snapshot";
  }
  const methodKpis = document.getElementById("methodKpis");
  if (methodKpis) {
    methodKpis.innerHTML = [
      {
        label: "System status",
        value: labelize(current.data_mode || state.payload.site?.data_mode || (method.updated_by_backend ? "live" : "snapshot")),
        detail: method.summary || "How the live backend turns inputs into approval-only trade targets.",
      },
      {
        label: "High-confidence ideas",
        value: String(current.confirmed_card_count || 0),
        detail: "Names with at least two independent signal families confirming the setup.",
      },
      {
        label: "Approval items",
        value: String(current.open_approval_ticket_count || 0),
        detail: "Add, trim, hold, or watch decisions tracked in this run.",
      },
      {
        label: "Source posture",
        value: labelize(dataHealth.recommendation_posture || freshness.actionability || "verify"),
        detail: dataHealth.weak_source_count == null
          ? "Publication safety and source coverage"
          : `${dataHealth.weak_source_count} weak source${dataHealth.weak_source_count === 1 ? "" : "s"} tracked`,
      },
    ].map(kpiTemplate).join("");
  }
  const pipelineList = document.getElementById("methodPipelineList");
  if (pipelineList) {
    const cadence = pipeline.cadence || [];
    const steps = pipeline.steps || [];
    pipelineList.innerHTML = [
      ...cadence.map(methodCadenceTemplate),
      ...steps.map(methodStepTemplate),
    ].join("") || empty("No pipeline methodology in this snapshot.");
  }
  const sourceList = document.getElementById("methodSourceList");
  if (sourceList) {
    const sourceRows = current.source_statuses || dataHealth.sources || freshness.source_health?.sources || [];
    const sources = filterItems(sourceRows);
    sourceList.innerHTML = sources.length
      ? sources.map(methodSourceTemplate).join("")
      : empty("No source status summary in this snapshot.");
  }
  const scoringList = document.getElementById("methodScoringList");
  if (scoringList) {
    const components = scoring.components || [];
    const rules = scoring.promotion_rules || [];
    scoringList.innerHTML = [
      methodScoringIntroTemplate(),
      methodResearchAlphaLayerTemplate(state.payload?.research_alpha),
      ...components.map(methodScoreTemplate),
      rules.length ? methodDecisionRulesTemplate(rules) : "",
    ].join("") || empty("No scoring model in this snapshot.");
  }
  const riskList = document.getElementById("methodRiskList");
  if (riskList) {
    riskList.innerHTML = methodRiskTemplate(risk, privacy);
  }
}

function methodCadenceTemplate(item) {
  const runLabel = methodCadenceLabel(item.kind);
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(runLabel)}</div>
        <div class="metric">${escapeHtml(item.when || "")}</div>
      </div>
      <p>${escapeHtml(methodCadenceSummary(item))}</p>
    </article>
  `;
}

function methodStepTemplate(item) {
  const sourceLabel = methodSourceKindLabel(item.key);
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(item.label || item.key || "Pipeline step")}</div>
        <div class="metric">${escapeHtml(sourceLabel)}</div>
      </div>
      <p>${escapeHtml(item.source || "")}</p>
    </article>
  `;
}

function methodScoreTemplate(item) {
  const label = methodScoreLabel(item.key);
  const summary = methodScoreSummary(item);
  return `
    <article class="row searchable" data-search="${searchAttribute(item)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(label)}</div>
        <div class="metric">${escapeHtml(methodScoreWeightLabel(item))}</div>
      </div>
      <p>${escapeHtml(summary)}</p>
    </article>
  `;
}

function methodRuleTemplate(label, rule) {
  return `
    <article class="row searchable" data-search="${searchAttribute({ label, rule })}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(label)}</div>
      </div>
      <p>${escapeHtml(rule || "")}</p>
    </article>
  `;
}

function methodScoringIntroTemplate() {
  return `
    <article class="row method-intro-row">
      <div class="row-main">
        <div class="symbol">What is actually scored here</div>
        <div class="metric">Signal families</div>
      </div>
      <p>The base Engine score is built from public signal families: manager 13F overlap, catalysts/news, current portfolio fit, recent price action, and option tilt. The Research Alpha layer then adds processed quant fundamentals before ranking model targets.</p>
    </article>
  `;
}

function methodResearchAlphaLayerTemplate(block = {}) {
  const summary = block?.summary || {};
  const ranked = summary.ranked_names || (block?.ranks || []).length || 0;
  return `
    <article class="row method-intro-row">
      <div class="row-main">
        <div class="symbol">Research Alpha overlay</div>
        <div class="metric">${escapeHtml(String(ranked))} ranked</div>
      </div>
      <p>Company score now blends the base signal score with processed quant fundamentals: growth, margins, cash generation, balance sheet, ROIC/Cash ROIC, valuation support, and Piotroski. These fundamentals also feed scenarios, drawdown risk, evidence, and sizing gates.</p>
    </article>
  `;
}

function methodDecisionRulesTemplate(rules) {
  return `
    <article class="row method-rule-card searchable" data-search="${escapeAttribute(rules.join(" "))}">
      <div class="row-main">
        <div class="symbol">Decision rules before priority study</div>
        <div class="metric">${escapeHtml(String(rules.length))} checks</div>
      </div>
      <ul class="method-rule-list">
        ${rules.map((rule) => `<li>${escapeHtml(methodRuleSummary(rule))}</li>`).join("")}
      </ul>
    </article>
  `;
}

function methodSourceTemplate(source) {
  const status = source.status || "unknown";
  const statusClass = status === "ok" ? "positive" : status === "missing" || status === "stale" ? "negative" : "";
  return `
    <article class="row searchable" data-search="${searchAttribute(source)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(source.label || source.source || "Source")}</div>
        <div class="metric ${statusClass}">${escapeHtml(methodSourceStatusLabel(status))}</div>
      </div>
      <p>${escapeHtml(source.detail || "No source detail in this snapshot.")}</p>
    </article>
  `;
}

function methodScoreWeightLabel(item) {
  if (item.max_points != null) return `${item.max_points} max`;
  return "Weighted";
}

function methodCadenceLabel(kind = "") {
  const key = String(kind || "").toLowerCase();
  return {
    premarket: "Premarket refresh",
    market_open: "Market open refresh",
    intraday: "Intraday refresh",
    midday: "Midday refresh",
    market_close: "Market close refresh",
    postmarket: "Postmarket refresh",
    weekly: "Weekly deep review",
  }[key] || labelize(key || "run");
}

function methodCadenceSummary(item) {
  return item.purpose || "Refresh pipeline inputs and publish updated approval-only targets.";
}

function methodSourceKindLabel(key = "") {
  const normalized = String(key || "").toLowerCase();
  return {
    filings: "Public filings",
    broker_sync: "Private sync",
    news: "Catalysts",
    prices: "Prices",
    earnings: "Calendar",
    external_signals: "External feeds",
    company_underwriting: "Company underwriting",
    sector_underwriting: "Sector signal layer",
    features: "Feature matrix",
    study_book: "Scenario book",
    risk: "Risk layer",
    portfolio_construction: "Portfolio optimizer",
    privacy: "Public output",
    warehouse: "Warehouse",
  }[normalized] || labelize(normalized || "source");
}

function methodSourceStatusLabel(status = "") {
  const normalized = String(status || "").toLowerCase();
  return {
    ok: "Ready",
    stale: "Stale",
    missing: "Missing",
    error: "Error",
    skipped: "Skipped",
  }[normalized] || labelize(normalized || "unknown");
}

function methodScoreLabel(key = "") {
  const normalized = String(key || "").toLowerCase();
  return {
    company_underwriting: "Company underwriting",
    sector_underwriting: "Sector signal layer",
    manager_13f: "Manager 13F",
    macro_timing_risk: "Macro and timing risk",
    expected_return: "Expected return",
    drawdown_risk: "Drawdown risk",
    sizing: "Sizing",
    manager: "Manager 13F",
    catalyst: "Catalyst signals",
    portfolio_fit: "Portfolio fit",
    price_action: "Price action",
    option_tilt: "Option tilt",
  }[normalized] || labelize(normalized || "component");
}

function methodScoreSummary(item) {
  const key = String(item.key || "").toLowerCase();
  const fallback = item.rule || "";
  const summaries = {
    company_underwriting: "Research Alpha layer: processed fundamentals, price structure, catalysts, and falsifiers help shape the 3-12m scenario view.",
    sector_underwriting: "Research Alpha layer: sector bucket, AI demand, power, credit pressure, and sector context help adjust the setup.",
    manager_13f: "13F ownership confirms or challenges an idea, but the live base score still treats it as one signal family.",
    macro_timing_risk: "Research Alpha layer: macro, liquidity, rates, and earnings proximity affect timing and allowed size.",
    expected_return: "Research Alpha layer: bull/base/bear scenarios are blended into a risk-adjusted forward-return estimate.",
    drawdown_risk: "Research Alpha layer: concentration, volatility, crowding, put tilt, and sharp moves penalize expected return or sizing.",
    sizing: "Sizing uses a Carver-style forecast, volatility target, no-trade buffer, and risk constraints for approval-only target weights.",
    manager: "Public 13F overlap: more tracked-manager ownership and stronger manager exposure add ranking support.",
    catalyst: "Scores fresh news, events, contracts, revisions, supply constraints, financing risk, and regulatory risk.",
    portfolio_fit: "Checks whether the name fits the current book, including ownership, overlap, crowding, and white-space value.",
    price_action: "Uses recent price movement for entry discipline and risk timing.",
    option_tilt: "Uses public option posture from filings as a small support or risk signal.",
  };
  return summaries[key] || fallback;
}

function methodRuleSummary(rule) {
  const text = String(rule || "");
  return text
    .replace(/^Every ranked ticker receives /i, "Every ranked ticker must have ")
    .replace(/^A ticker cannot receive Add unless /i, "No Add unless ")
    .replace(/^Strong 13F ownership without /i, "Strong 13F ownership without ")
    .replace(/^Promotion rule\s*/i, "")
    .trim();
}

function methodRiskTemplate(risk, privacy) {
  const limits = risk.limits || {};
  const limitRows = Object.entries(limits).map(([key, value]) => ({
    label: labelize(key),
    value: key.includes("weight") || key.includes("turnover") || key.includes("delta") ? formatWeight(value) : String(value),
  }));
  const flags = risk.constraint_flags_observed || [];
  const fields = privacy.stripped_fields || [];
  const rows = [
    ...limitRows.map((item) => `
      <article class="row searchable" data-search="${searchAttribute(item)}">
        <div class="row-main">
          <div class="symbol">${escapeHtml(item.label)}</div>
          <div class="metric">${escapeHtml(item.value)}</div>
        </div>
      </article>
    `),
    methodRuleTemplate("Decision boundary", risk.approval_required ? "Every add, trim, hold, or watch item carries a current weight, target weight, and timestamp." : "Decision status unavailable."),
    methodRuleTemplate("Live execution", "THELMA shows target weights; execution stays manual."),
    methodRuleTemplate("Observed risk flags", flags.length ? flags.map(labelize).join(", ") : "No risk-control flags were applied to the current trade set."),
    methodRuleTemplate("Public sanitizer", `Public mode is ${privacy.mode || "weights_only"} and strips ${fields.join(", ")}.`),
  ];
  return rows.join("");
}

function renderAudit() {
  const audit = state.payload.audit || {};
  if (!audit.engine_health && requestViewDataIfMissing("audit", "Loading audit and source health...")) return;
  const freshness = state.payload.freshness || {};
  const dataHealth = state.payload.data_health || {};
  const engineHealth = audit.engine_health || {};
  const calendarHealth = audit.calendar_health || {};
  const sourceRows = audit.source_freshness || freshness.source_health?.sources || dataHealth.sources || [];
  const gapRows = audit.data_gaps || freshness.missing_inputs || [];
  const auditStatus = audit.overall_status || freshness.status || state.payload.status || "unknown";
  const summary = document.getElementById("auditSummary");
  if (summary) {
    summary.textContent = `Audit ${audit.version || "snapshot"} | ${labelize(auditStatus)}`;
  }
  const kpis = document.getElementById("auditKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Audit status",
        value: labelize(auditStatus),
        detail: "Publication safety and source health",
      },
      {
        label: "Learning",
        value: labelize(engineHealth.learning_status || "unknown"),
        detail: `${engineHealth.feature_count || 0} engine features`,
      },
      {
        label: "Calendar",
        value: labelize(calendarHealth.status || "unknown"),
        detail: `${calendarHealth.earnings_event_count || 0} earnings events`,
      },
      {
        label: "Source health",
        value: sourceRows.length ? `${sourceRows.filter((row) => row.status === "ok").length}/${sourceRows.length}` : "n/a",
        detail: dataHealth.weak_source_count == null
          ? "Inputs checked for this run"
          : `${dataHealth.weak_source_count} weak source${dataHealth.weak_source_count === 1 ? "" : "s"} flagged`,
      },
    ].map(kpiTemplate).join("");
  }
  const sources = document.getElementById("auditSourceList");
  if (sources) {
    const rows = filterItems(sourceRows);
    sources.innerHTML = rows.length ? rows.map(dataHealthTemplate).join("") : empty("No audit source details in this snapshot.");
  }
  const gaps = document.getElementById("auditGapList");
  if (gaps) {
    const rows = filterItems(gapRows);
    gaps.innerHTML = rows.length ? rows.map(auditGapTemplate).join("") : empty("No current data gaps.");
  }
}

function auditGapTemplate(row) {
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.label || row.area || "Gap")}</div>
        <div class="metric">${escapeHtml(labelize(row.status || "unknown"))}</div>
      </div>
      <p>${escapeHtml(row.detail || "")}</p>
    </article>
  `;
}

function renderCalendar() {
  const calendars = state.payload.calendars || {};
  const earnings = calendars.earnings || {};
  const filings = calendars.filings_13f || {};
  const cycle = filings.current_cycle || {};
  const summary = document.getElementById("calendarSummary");
  if (summary) {
    summary.textContent = cycle.deadline ? `Next 13F deadline ${dateOnly(cycle.deadline)}` : "Forward event windows";
  }
  const kpis = document.getElementById("calendarKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Earnings events",
        value: String(earnings.event_count || 0),
        detail: `${earnings.confirmed_count || 0} confirmed, ${earnings.estimated_count || 0} estimated`,
      },
      {
        label: "13F cycle",
        value: cycle.label || "Unknown",
        detail: cycle.quarter_end ? `Quarter end ${dateOnly(cycle.quarter_end)}` : "No cycle metadata",
      },
      {
        label: "13F deadline",
        value: cycle.deadline ? dateOnly(cycle.deadline) : "Unknown",
        detail: "45-day SEC rule, next business day if needed",
      },
      {
        label: "Manager filings",
        value: `${filings.filed_count || 0}/${filings.manager_count || 0}`,
        detail: `${filings.late_count || 0} late, ${filings.pending_count || 0} pending`,
      },
    ].map(kpiTemplate).join("");
  }
  const earningsList = document.getElementById("calendarEarningsList");
  if (earningsList) {
    const rows = filterItems(earnings.events || []);
    earningsList.innerHTML = rows.length ? rows.slice(0, 24).map(calendarEarningsTemplate).join("") : empty("No earnings events available.");
  }
  const filingList = document.getElementById("calendarFilingList");
  if (filingList) {
    const rows = filterItems(filings.managers || []);
    filingList.innerHTML = rows.length ? rows.slice(0, 24).map(calendarFilingTemplate).join("") : empty("No 13F calendar rows available.");
  }
}

function calendarEarningsTemplate(event) {
  return `
    <article class="row searchable" data-search="${searchAttribute(event)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(event.symbol || "Event")}</div>
        <div class="metric">${escapeHtml(dateOnly(event.event_date))}</div>
      </div>
      <p>${escapeHtml(event.title || event.event_type || "")}</p>
      <div class="tag-row">
        <span class="tag">${escapeHtml(labelize(event.risk_window || "unknown"))}</span>
        <span class="tag">${escapeHtml(labelize(event.confirmed_or_estimated || "estimated"))}</span>
        <span class="tag">${escapeHtml(`${number.format((event.confidence || 0) * 100)}% confidence`)}</span>
      </div>
    </article>
  `;
}

function calendarFilingTemplate(row) {
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.manager_name || row.manager_key || "Manager")}</div>
        <div class="metric">${escapeHtml(labelize(row.status || "pending"))}</div>
      </div>
      <p>${escapeHtml(row.quarter_end || "")} quarter deadline ${escapeHtml(dateOnly(row.deadline))}${row.latest_filing_date ? ` | latest filed ${escapeHtml(dateOnly(row.latest_filing_date))}` : ""}</p>
    </article>
  `;
}

function modelTargetsBlock() {
  return state.payload?.model_targets || state.payload?.research_alpha?.model_targets || {};
}

function modelTargetForSymbol(symbol) {
  const sym = String(symbol || "").toUpperCase();
  if (!sym) return null;
  return (modelTargetsBlock().rows || []).find((row) => String(row.symbol || "").toUpperCase() === sym) || null;
}

function resolvedModelTargetRow(row = {}) {
  const canonical = modelTargetForSymbol(row.symbol) || {};
  return {
    ...canonical,
    ...row,
    price_structure: row.price_structure || canonical.price_structure,
    investor_risk: row.investor_risk || canonical.investor_risk,
    recommendation_provenance: {
      ...(canonical.recommendation_provenance || {}),
      ...(row.recommendation_provenance || {}),
    },
    score_components: {
      ...(canonical.score_components || {}),
      ...(row.score_components || {}),
    },
    constraint_details: row.constraint_details || canonical.constraint_details,
    constraints: row.constraints || canonical.constraints,
  };
}

function numericValue(...values) {
  for (const value of values) {
    if (value == null || value === "") continue;
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function fiveDayPriceValue(row = {}, linkedRow = null) {
  const source = linkedRow || modelTargetForSymbol(row.symbol) || {};
  const riskRow = riskModelRowForSymbol(row.symbol);
  const rowReturns = row.returns || row.price_returns || row.performance || {};
  const sourceReturns = source.returns || source.price_returns || source.performance || {};
  const riskReturns = riskRow?.returns || {};
  return numericValue(
    row.five_day_pct,
    row.price_5d_pct,
    row.return_5d_pct,
    row.return_5d,
    row["5d"],
    rowReturns["5d"],
    rowReturns.five_day_pct,
    source.five_day_pct,
    source.price_5d_pct,
    source.return_5d_pct,
    source.return_5d,
    source["5d"],
    sourceReturns["5d"],
    sourceReturns.five_day_pct,
    source.price_context?.five_day_pct,
    source.flow_context?.five_day_pct,
    source.recommendation_provenance?.price_returns?.["5d"],
    source.recommendation_provenance?.price_return_5d_pct,
    riskRow?.five_day_pct,
    riskRow?.price_5d_pct,
    riskRow?.return_5d_pct,
    riskReturns["5d"],
    riskReturns.five_day_pct,
  );
}

function fiveDayPriceLabel(row = {}, linkedRow = null) {
  const value = fiveDayPriceValue(row, linkedRow);
  return value == null ? "unavailable" : formatPct(value);
}

function riskAdjustedReturnValue(row = {}) {
  return numericValue(
    row.risk_adjusted_return_pct,
    row.risk_adjusted_expected_return_pct,
    row.raw_risk_adjusted_return_pct,
    row.expected_return_pct,
    row.probability_weighted_return_pct,
  );
}

function riskAdjustedReturnLabel(row = {}) {
  const value = riskAdjustedReturnValue(row);
  return value == null ? "n/a" : formatPct(value);
}

function companyAlphaMethodologyTemplate(block = {}) {
  const targetGross = block.book_deployment?.target_gross_weight == null
    ? "configured target gross"
    : formatWeight(block.book_deployment.target_gross_weight);
  const cards = [
    {
      label: "Signal Stack",
      title: "Company-first 3-12m scenarios",
      body: "Ranks names using live yfinance horizons, processed fundamentals, factor returns/volatility when available, 13F consensus, catalysts/news, FINRA TRF flow, Carver trend, and macro regime.",
      tags: ["Growth", "Margins", "Cash flow", "ROIC", "Valuation", "Piotroski"],
    },
    {
      label: "Sizing Engine",
      title: "Zero-book model targets",
      body: `Starts from zero, then applies a Carver-style forecast x volatility target x no-trade buffer framework before deploying toward ${targetGross}.`,
      tags: ["Single-name caps", "Bucket caps", "Sector gates", "Floor/ceiling"],
    },
    {
      label: "Scope Rules",
      title: "Book-agnostic rank list",
      body: "Current portfolio weights, trade-feed actions, Market Overview stops, ETF sleeves, and model sleeves do not decide who enters this company-alpha ranking.",
      tags: ["No live sleeve sizing", "No stop rows", "No ETF sleeves"],
    },
    {
      label: "Forecast Caveat",
      title: "Risk-adjusted, not guaranteed",
      body: "Risk-adjusted return is a probability-weighted bull/base/bear blend minus drawdown penalties. Use Market Overview for live sleeve sizing and stop context.",
      tags: ["Bull/base/bear", "Drawdown penalty", "Scenario estimate"],
    },
  ];
  return `
    <div class="methodology-brief-grid" aria-label="Research Alpha methodology">
      ${cards.map((card) => `
        <article class="methodology-brief-card">
          <span>${escapeHtml(card.label)}</span>
          <strong>${escapeHtml(card.title)}</strong>
          <p>${escapeHtml(card.body)}</p>
          <div>
            ${card.tags.map((tag) => `<em>${escapeHtml(tag)}</em>`).join("")}
          </div>
        </article>
      `).join("")}
    </div>
  `;
}

function renderModelTargets() {
  const block = modelTargetsBlock();
  const kpis = block.header_kpis || {};
  const rows = filterItems(block.rows || []);
  const summary = document.getElementById("modelTargetsSummary");
  if (summary) {
    summary.textContent = kpis.target_count
      ? `${kpis.constrained_count || 0} constrained of ${kpis.target_count || 0} targets · top ${kpis.top_symbol || "n/a"}`
      : "Target weights with explicit constraints";
  }
  const method = document.getElementById("modelTargetsMethod");
  if (method) {
    method.innerHTML = companyAlphaMethodologyTemplate(state.payload?.research_alpha || {});
  }
  const kpiGrid = document.getElementById("modelTargetsKpis");
  if (kpiGrid) {
    const severityCounts = block.constraint_severity_counts || {};
    kpiGrid.innerHTML = [
      {
        label: "Targets",
        value: String(kpis.target_count || 0),
        detail: "Rows with model target weights",
      },
      {
        label: "Constrained",
        value: String(kpis.constrained_count || 0),
        detail: `${severityCounts.hard_stop || 0} hard stops · ${severityCounts.size_cap || 0} size caps`,
      },
      {
        label: "Review Required",
        value: String(severityCounts.review_required || 0),
        detail: `${kpis.unconstrained_count || 0} pass all explicit gates`,
      },
      {
        label: "Add candidates",
        value: String(kpis.add_candidate_count || 0),
        detail: "Target above current weight",
      },
      {
        label: "Trim candidates",
        value: String(kpis.trim_candidate_count || 0),
        detail: "Target below current weight",
      },
      {
        label: "Top target",
        value: kpis.top_symbol || "n/a",
        detail: kpis.top_expected_return_pct == null
          ? "Expected-return rank"
          : `${formatPct(kpis.top_expected_return_pct)} expected return`,
      },
      {
        label: "Quant sizing",
        value: kpis.quant_sizing_allowed ? "Allowed" : "Gated",
        detail: "Validation status from quant alpha gate",
      },
    ].map(kpiTemplate).join("");
  }

  const taxonomy = block.constraint_taxonomy || [];
  const counts = block.constraint_counts || {};
  const constraintMeta = document.getElementById("modelTargetsConstraintMeta");
  if (constraintMeta) constraintMeta.textContent = `${taxonomy.length || 0} constraints tracked`;
  const constraintList = document.getElementById("modelTargetsConstraintList");
  if (constraintList) {
    constraintList.innerHTML = taxonomy.length
      ? taxonomy.map((item) => modelTargetConstraintTemplate(item, counts[item.key] || 0)).join("")
      : empty("No constraint taxonomy in this snapshot.");
  }

  const rowsMeta = document.getElementById("modelTargetsRowsMeta");
  if (rowsMeta) rowsMeta.textContent = `${rows.length} visible rows · current → target`;
  const list = document.getElementById("modelTargetsRows");
  if (list) {
    list.innerHTML = rows.length
      ? rows.map(modelTargetRowTemplate).join("")
      : empty("No model target rows match the current search.");
  }
  window.requestAnimationFrame(updateModelTargetsScrollCue);
  window.setTimeout(updateModelTargetsScrollCue, 250);
}

function modelTargetConstraintTemplate(item, count) {
  return `
    <article class="model-target-constraint searchable" data-search="${searchAttribute(item)}">
      <div>
        <strong>${escapeHtml(item.label || labelize(item.key || ""))}</strong>
        <p>${escapeHtml(item.description || "")}</p>
      </div>
      <span>${escapeHtml(String(count))}</span>
    </article>
  `;
}

function modelTargetRowTemplate(row) {
  row = resolvedModelTargetRow(row);
  const delta = Number(row.recommended_delta_weight || 0);
  const target = Number(row.model_target_weight ?? row.carver_seed_target_weight ?? 0);
  const current = Number(row.current_weight || 0);
  const severity = row.constraint_severity || "none";
  const confidence = Number(row.recommendation_provenance?.confidence_score ?? row.confidence ?? row.evidence_score ?? 0);
  const actionLabel = delta > 0.0005 ? "Buy / Add" : delta < -0.0005 ? "Sell / Trim" : "Hold";
  const actionClass = delta > 0.0005 ? "buy" : delta < -0.0005 ? "sell" : "hold";
  const components = Object.entries(row.score_components || {})
    .filter(([, value]) => Number.isFinite(Number(value)))
    .sort((a, b) => Math.abs(Number(b[1])) - Math.abs(Number(a[1])))
    .slice(0, 3)
    .map(([key, value]) => `${labelize(key)} ${formatPlainPct(Number(value))}`);
  const why = components.length
    ? components.join(" · ")
    : (row.recommendation_provenance?.sources || []).slice(0, 3).map(labelize).join(" · ") || "Signal stack supports the current target.";
  const constraintDetails = Array.isArray(row.constraint_details) ? row.constraint_details : [];
  const constraints = constraintDetails.length ? constraintDetails : (Array.isArray(row.constraints) ? row.constraints : []);
  const conflictNotes = [];
  if (constraints.length) {
    conflictNotes.push(...constraints.slice(0, 2).map((item) => (
      typeof item === "string"
        ? labelize(item)
        : item.label || labelize(item.key || item.severity || "constraint")
    )));
  }
  if (row.orthogonality_adjustment?.discount_pct != null && Number(row.orthogonality_adjustment.discount_pct) > 5) {
    conflictNotes.push(`overlap discount ${formatPlainPct(row.orthogonality_adjustment.discount_pct)}`);
  }
  if (row.investor_risk?.downside_to_floor_pct != null) {
    conflictNotes.push(`floor risk ${formatPct(row.investor_risk.downside_to_floor_pct)}`);
  }
  if (row.flow_context?.flow_signal) conflictNotes.push(`flow ${labelize(row.flow_context.flow_signal)}`);
  const disagreement = conflictNotes.length ? [...new Set(conflictNotes)].join(" · ") : "No major blocker flagged.";
  const structure = row.target_structure || row.structure || {};
  const active = state.riskModelSymbol === row.symbol ? " active" : "";
  return `
    <article class="${reviewRowClass(`model-target-row decision-card${active}`)}" data-search="${searchAttribute(row)}">
      <div class="decision-card-main">
        <div class="decision-card-identity">
          <span class="decision-action ${actionClass}">${actionLabel}</span>
          <div class="decision-card-title">
            <div>
              <h4>${escapeHtml(row.symbol || "Unknown")}</h4>
              <p>${escapeHtml(row.bucket_label || labelize(row.bucket || "portfolio name"))}</p>
            </div>
          </div>
        </div>
        <div class="decision-card-metrics">
          ${modelTargetMetric("Target", formatWeight(target))}
          ${modelTargetMetric("Delta", formatSignedWeight(delta))}
          ${modelTargetMetric("Expected", row.expected_return_pct == null ? "n/a" : formatPct(row.expected_return_pct))}
          ${modelTargetMetric("Confidence", confidence ? `${Math.round(confidence)}%` : "n/a")}
        </div>
      </div>
      <div class="decision-card-read">
        <p><strong>Why it scored:</strong> ${escapeHtml(why)}</p>
        <p><strong>What disagrees:</strong> ${escapeHtml(disagreement)}</p>
      </div>
      <details class="decision-card-detail">
        <summary>Why this target?</summary>
        <div class="model-target-structure">
          ${modelTargetStructureTemplate(structure)}
          <div class="decision-card-metrics compact">
            ${modelTargetMetric("Current", formatWeight(current))}
            ${modelTargetMetric("Max", formatWeight(row.max_allowed_weight))}
            ${modelTargetMetric("Risk-adj.", riskAdjustedReturnLabel(row))}
            ${modelTargetMetric("Port. impact", row.investor_risk?.portfolio_impact_to_floor_pct == null ? "n/a" : `${formatPp(row.investor_risk.portfolio_impact_to_floor_pct)}`)}
          </div>
        </div>
      </details>
    </article>`;
}

function modelTargetStructureTemplate(structure) {
  if (!structure || structure.status !== "ok") return "";
  const detail = structure.detail || "Floor/ceiling swing structure unavailable.";
  const level = floorCeilingLevelText(structure);
  const distance = floorCeilingDistance(structure);
  const distanceText = distance == null ? "" : `${formatPct(distance)} ${structure.regime === "bear" ? "from ceiling" : "above support"}`;
  return `
    <div class="model-target-structure">
      <div>
        <strong>${escapeHtml(level)}</strong>
        ${distanceText ? `<span>${escapeHtml(distanceText)}</span>` : ""}
        <p>${escapeHtml(detail)}${structure.material_distance_pct == null ? "" : ` Material distance ${escapeHtml(formatPlainPct(structure.material_distance_pct))}.`}</p>
      </div>
    </div>
  `;
}

function riskModelBlock() {
  return state.payload?.risk_model || {};
}

function riskModelRowForSymbol(symbol) {
  const sym = String(symbol || "").toUpperCase();
  if (!sym) return null;
  return (riskModelBlock().symbols || []).find((row) => String(row.symbol || "").toUpperCase() === sym) || null;
}

function riskModelOptimizerBlock() {
  const construction = state.payload?.portfolio_construction || {};
  return construction.optimizer || riskModelBlock().pre_trade_optimizer || {};
}

function riskModelBookDeployment() {
  return state.payload?.research_alpha?.book_deployment || {};
}

function riskModelOptimizerOverride() {
  return (
    riskModelBookDeployment().optimizer_override
    || riskModelBlock().portfolio_basis?.optimizer_override
    || {}
  );
}

function riskModelPortfolioRows() {
  const modelRows = modelTargetsBlock().rows || [];
  const optimizer = riskModelOptimizerBlock();
  const optimized = optimizer.optimized_weights || {};
  const actions = optimizer.actions || optimizer.candidate_actions || [];
  const actionBySymbol = Object.fromEntries(
    actions.map((row) => [String(row.symbol || "").toUpperCase(), row]),
  );
  const symbols = new Set();
  modelRows.forEach((row) => {
    const sym = String(row.symbol || "").toUpperCase();
    if (!sym) return;
    if (Number(row.model_target_weight || 0) > 0.0005 || Number(optimized[sym] || 0) > 0.0005) {
      symbols.add(sym);
    }
  });
  Object.entries(optimized).forEach(([sym, weight]) => {
    if (Number(weight || 0) > 0.0005) symbols.add(String(sym).toUpperCase());
  });
  const merged = [...symbols].map((symbol) => {
    const model = modelRows.find((row) => String(row.symbol || "").toUpperCase() === symbol) || { symbol };
    const action = actionBySymbol[symbol] || {};
    const modelTarget = Number(model.model_target_weight || 0);
    const optimizedWeight = Number(
      optimized[symbol] ?? action.optimized_weight ?? modelTarget,
    );
    const optimizerDelta = action.delta_weight != null
      ? Number(action.delta_weight)
      : optimizedWeight - modelTarget;
    return {
      ...model,
      symbol,
      model_target_weight: modelTarget,
      optimized_weight: optimizedWeight,
      optimizer_delta_weight: optimizerDelta,
      recommended_delta_weight: model.recommended_delta_weight ?? optimizerDelta,
      carver_seed_target_weight: Number(
        model.carver_seed_target_weight ?? model.model_target_weight ?? 0,
      ),
    };
  });
  merged.sort(
    (a, b) => Number(b.model_target_weight || 0) - Number(a.model_target_weight || 0),
  );
  return filterItems(merged);
}

function riskModelPortfolioRowTemplate(row, index) {
  const active = state.riskModelSymbol === row.symbol ? " active" : "";
  const modelDelta = Number(row.recommended_delta_weight || 0);
  const optimizerDelta = Number(row.optimizer_delta_weight || 0);
  const delta = Math.abs(optimizerDelta) >= 0.0005 ? optimizerDelta : modelDelta;
  const deltaClass = delta > 0 ? "positive" : delta < 0 ? "negative" : "";
  const verdict = labelize(row.verdict || "study");
  const seed = Number(row.carver_seed_target_weight || 0);
  const model = Number(row.model_target_weight || 0);
  const seedLine = seed > 0.0005 && Math.abs(seed - model) >= 0.0005
    ? `<span>Seed ${escapeHtml(formatWeight(seed))}</span>`
    : "";
  const optOnly = model <= 0.0005 && Number(row.optimized_weight || 0) > 0.0005;
  return `
    <button type="button" class="research-rank-row searchable${active}" data-risk-symbol="${escapeAttribute(row.symbol)}" data-search="${searchAttribute(row)}" aria-pressed="${active ? "true" : "false"}" aria-label="${escapeAttribute(`Inspect ${row.symbol} risk model sizing`)}">
      <div class="research-rank-head">
        <span class="research-rank-num">#${escapeHtml(index + 1)}</span>
        <strong>${escapeHtml(row.symbol)}</strong>
        <span class="research-rank-pct">${escapeHtml(formatWeight(row.model_target_weight))}</span>
      </div>
      <div class="research-sector-line">
        ${seedLine}
        <span>Risk-opt ${escapeHtml(formatWeight(row.optimized_weight))}</span>
        <span class="${deltaClass}">Δ ${escapeHtml(formatSignedWeight(delta))}</span>
        ${formatManagerNewsLine(row) ? `<span>${escapeHtml(formatManagerNewsLine(row))}</span>` : ""}
      </div>
      <div class="tags">
        <span class="tag">${escapeHtml(verdict)}</span>
        ${row.constraint_severity && row.constraint_severity !== "none" ? `<span class="tag">${escapeHtml(labelize(row.constraint_severity))}</span>` : ""}
        ${optOnly ? `<span class="tag">Optimizer-only</span>` : ""}
        ${row.risk_adjusted_return_pct != null ? `<span class="tag">${escapeHtml(formatPct(row.risk_adjusted_return_pct))} risk-adj</span>` : ""}
      </div>
    </button>
  `;
}

function renderRiskModelPortfolioDeepDive() {
  const sym = state.riskModelSymbol;
  const portfolioRow = sym
    ? riskModelPortfolioRows().find((row) => row.symbol === sym)
    : null;
  const alphaRow = sym ? researchAlphaRow(sym) : null;
  const row = alphaRow || portfolioRow;
  const meta = document.getElementById("riskModelPortfolioDeepMeta");
  const panel = document.getElementById("riskModelPortfolioDeep");
  if (!panel) return;
  if (!row) {
    if (meta) meta.textContent = "Select a name";
    panel.innerHTML = empty("Select a portfolio name to inspect model and risk-optimizer sizing.");
    return;
  }
  if (meta) {
    meta.textContent = `${resolveBucketLabel(row.bucket, row)} · model ${formatWeight(row.model_target_weight)}`;
  }
  const optimizerNote = portfolioRow && Math.abs(Number(portfolioRow.optimizer_delta_weight || 0)) >= 0.0005
    ? `Risk-optimizer target ${formatWeight(portfolioRow.optimized_weight)} (${formatSignedWeight(portfolioRow.optimizer_delta_weight)} vs model book).`
    : `Risk-optimizer target ${formatWeight(portfolioRow?.optimized_weight ?? row.model_target_weight)} · aligned with model book.`;
  panel.innerHTML = `
    <div class="research-deep-layout">
      <header class="research-deep-header">
        <div class="research-deep-title">
          <h3>${escapeHtml(row.symbol)}</h3>
          <span class="research-deep-verdict">${escapeHtml(labelize(row.verdict || "study"))}</span>
        </div>
        <p class="research-deep-subtitle">3–12m model book · ${escapeHtml(formatManagerNewsLine(row) || "13F & news n/a")}</p>
      </header>
      ${researchDeepSection(
        "Model sizing",
        "Zero-book Carver target",
        researchAlphaSizingBody(row),
        "research-deep-section-accent",
      )}
      ${researchDeepSection(
        "Risk optimizer",
        "Factor-constrained target",
        `<p class="research-sizing-note">${escapeHtml(optimizerNote)}</p>
         <div class="research-weight-grid">
           <div class="research-weight-stat">
             <span>Model target</span>
             <strong>${escapeHtml(formatWeight(row.model_target_weight))}</strong>
           </div>
           <div class="research-weight-stat">
             <span>Risk-opt target</span>
             <strong>${escapeHtml(formatWeight(portfolioRow?.optimized_weight ?? row.model_target_weight))}</strong>
           </div>
           <div class="research-weight-stat">
             <span>Optimizer delta</span>
             <strong>${escapeHtml(formatSignedWeight(portfolioRow?.optimizer_delta_weight ?? 0))}</strong>
           </div>
           <div class="research-weight-stat">
             <span>Model delta</span>
             <strong>${escapeHtml(formatSignedWeight(row.recommended_delta_weight))}</strong>
           </div>
         </div>`,
      )}
      ${(row.constraint_details || []).length
        ? researchDeepSection(
            "Constraints",
            `${(row.constraint_details || []).length} active`,
            researchAlphaConstraintBody(row),
          )
        : ""}
    </div>
  `;
}

function renderRiskModelPortfolioPanel() {
  const rows = riskModelPortfolioRows();
  const basis = riskModelBlock().portfolio_basis || {};
  const deploy = riskModelBookDeployment();
  const override = riskModelOptimizerOverride();
  const meta = document.getElementById("riskModelPortfolioMeta");
  if (meta) {
    const seedPct = deploy.seed_invested_weight != null ? formatWeight(deploy.seed_invested_weight) : "n/a";
    const investedPct = formatWeight(deploy.invested_weight ?? basis.invested_weight ?? 0);
    const gap = override.total_absolute_gap_weight != null
      ? formatPlainPct(override.total_absolute_gap_weight * 100)
      : "n/a";
    meta.textContent = deploy.mode
      ? `Carver seed ${seedPct} → deployed ${investedPct} · optimizer gap ${gap} · ${rows.length} names by model %`
      : `${rows.length} names · sorted by model % · run pipeline for book deploy`;
  }
  const list = document.getElementById("riskModelPortfolioList");
  if (!list) return;
  if (!rows.length) {
    list.innerHTML = empty("No portfolio sizing rows in this snapshot. Run the pipeline to build model_targets.");
    return;
  }
  list.innerHTML = rows.map((row, index) => riskModelPortfolioRowTemplate(row, index)).join("");
  list.querySelectorAll("[data-risk-symbol]").forEach((node) => {
    node.addEventListener("click", () => {
      state.riskModelSymbol = node.getAttribute("data-risk-symbol") || "";
      renderRiskModelPortfolioDeepDive();
      list.querySelectorAll(".research-rank-row").forEach((el) => {
        el.classList.toggle("active", el.getAttribute("data-risk-symbol") === state.riskModelSymbol);
        el.setAttribute("aria-pressed", el.getAttribute("data-risk-symbol") === state.riskModelSymbol ? "true" : "false");
      });
    });
  });
  if (!state.riskModelSymbol || !rows.some((row) => row.symbol === state.riskModelSymbol)) {
    state.riskModelSymbol = rows[0].symbol;
  }
  renderRiskModelPortfolioDeepDive();
  list.querySelectorAll(".research-rank-row").forEach((el) => {
    el.classList.toggle("active", el.getAttribute("data-risk-symbol") === state.riskModelSymbol);
    el.setAttribute("aria-pressed", el.getAttribute("data-risk-symbol") === state.riskModelSymbol ? "true" : "false");
  });
}

function renderRiskModel() {
  const block = riskModelBlock();
  const portfolio = block.portfolio || {};
  const portfolioBasis = block.portfolio_basis || {};
  const attribution = block.attribution || {};
  const covariance = block.covariance || {};
  const optimizer = block.pre_trade_optimizer || {};
  const summary = document.getElementById("riskModelSummary");
  if (summary) {
    const breaches = portfolio.limit_breaches || [];
    const hardStops = breaches.filter((row) => row.severity === "hard_stop").length;
    summary.textContent = block.status
      ? `${hardStops ? `${hardStops} hard stop${hardStops === 1 ? "" : "s"}` : "Inside hard stops"} · beta ${number.format(portfolio.raw_beta_to_spy || 0)}`
      : "Risk model pending";
  }
  const method = document.getElementById("riskModelMethod");
  if (method) {
    const integrations = block.source_integrations || [];
    const active = integrations.filter((row) => row.status === "active").map((row) => row.label);
    method.textContent = block.status
      ? `${portfolioBasis.label || "Portfolio"} · ${labelize(block.status)} · ${active.length ? `${active.join(" + ")} active` : "No open-provider snapshot joined"}`
      : "Run the pipeline to build risk_model.";
  }
  const formula = document.getElementById("riskModelFormula");
  if (formula) {
    formula.textContent = riskModelPlainFormula();
  }
  const kpis = document.getElementById("riskModelKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Portfolio beta",
        value: portfolio.raw_beta_to_spy == null ? "n/a" : number.format(portfolio.raw_beta_to_spy),
        detail: `Active beta ${portfolio.active_beta_to_spy == null ? "n/a" : number.format(portfolio.active_beta_to_spy)}`,
      },
      {
        label: "Factor breaches",
        value: String((portfolio.limit_breaches || []).length),
        detail: "Hard factor exposure limits and soft caps",
      },
      {
        label: "Common risk",
        value: covariance.common_factor_risk_share_pct == null ? "n/a" : `${number.format(covariance.common_factor_risk_share_pct)}%`,
        detail: `Specific ${covariance.specific_risk_share_pct == null ? "n/a" : `${number.format(covariance.specific_risk_share_pct)}%`}`,
      },
      {
        label: formatModelBookReturnLabel(attribution),
        value: attribution.actual_return_pct == null ? "n/a" : formatPct(attribution.actual_return_pct),
        detail: formatModelBookReturnDetail(attribution),
      },
      {
        label: "Stock vs factors",
        value: attribution.residual_contribution_pct == null ? "n/a" : formatPp(attribution.residual_contribution_pct),
        detail: formatAttributionResidualDetail(attribution),
      },
      {
        label: "Book invested",
        value: formatWeight(portfolioBasis.invested_weight ?? construction.portfolio_weight ?? 0),
        detail: `${formatWeight(portfolioBasis.cash_weight ?? construction.cash_weight ?? 0)} cash · target gross ${formatWeight(portfolioBasis.target_gross_weight ?? 1)}`,
      },
    ].map(riskMetricTile).join("");
  }

  renderRiskModelPortfolioPanel();

  const exposureList = document.getElementById("riskModelExposureList");
  const exposureMeta = document.getElementById("riskModelExposureMeta");
  if (exposureMeta) exposureMeta.textContent = portfolioBasis.label || "Current portfolio";
  if (exposureList) {
    const rows = portfolio.factor_exposures || [];
    const breaches = Object.fromEntries((portfolio.limit_breaches || []).map((row) => [row.factor, row]));
    exposureList.innerHTML = rows.length
      ? rows.slice(0, 10).map((row) => riskExposureRow(row, breaches[row.factor])).join("")
      : empty("No factor exposures in this snapshot.");
  }

  const attributionMeta = document.getElementById("riskModelAttributionMeta");
  if (attributionMeta) {
    attributionMeta.textContent = formatModelBookReturnExplain(attribution);
  }
  const attributionList = document.getElementById("riskModelAttribution");
  if (attributionList) {
    const rows = attribution.factors || [];
    const factorTotal = attribution.factor_contribution_pct;
    attributionList.innerHTML = [
      riskFactorCard({
        label: "Factor + intercept",
        value: factorTotal == null ? "n/a" : formatPp(factorTotal),
        detail: `${rows.length} drivers · reconciled ${labelize(attribution.decomposition_status || "ok")}`,
        tone: Number(factorTotal || 0) >= 0 ? "constructive" : "warning",
      }),
      ...rows.map((row) => riskAttributionRow(row)),
      riskFactorCard({
        label: "Residual (stock-specific)",
        value: attribution.residual_contribution_pct == null ? "n/a" : formatPp(attribution.residual_contribution_pct),
        detail: formatAttributionResidualDetail(attribution),
        tone: Number(attribution.residual_contribution_pct || 0) >= 0 ? "constructive" : "warning",
      }),
    ].join("") || empty("No factor attribution in this snapshot.");
  }

  const covarianceList = document.getElementById("riskModelCovariance");
  if (covarianceList) {
    const riskRows = (covariance.top_factor_risk || []).slice(0, 5).map((row) => riskFactorCard({
      label: `${row.label} risk`,
      value: `${number.format(row.risk_share_pct || 0)}%`,
      detail: "Share of proxy annualized covariance risk",
    }));
    const pairRows = (covariance.top_correlated_pairs || []).slice(0, 5).map((row) => riskCovarianceRow(row));
    covarianceList.innerHTML = [
      riskFactorCard({
        label: "Annualized vol estimate",
        value: covariance.annualized_portfolio_vol_estimate == null ? "n/a" : `${number.format(covariance.annualized_portfolio_vol_estimate)}%`,
        detail: covariance.method || "Diagonal factor covariance proxy.",
      }),
      ...riskRows,
      ...pairRows,
    ].join("") || empty("No covariance proxy in this snapshot.");
  }

  const optimizerList = document.getElementById("riskModelOptimizer");
  if (optimizerList) {
    const hedges = optimizer.hedge_suggestions || [];
    const candidates = optimizer.candidate_actions || [];
    optimizerList.innerHTML = [
      riskFactorCard({
        label: "Trade gate",
        value: labelize(optimizer.status || "pending"),
        detail: optimizer.objective || "Maximize expected alpha inside risk limits.",
      }),
      ...hedges.slice(0, 5).map((row) => riskOptimizerRow(row)),
      ...candidates.map((row) => riskFactorCard({
        label: row.symbol,
        value: formatSignedWeight(row.delta_weight),
        detail: `${formatPct(row.expected_return_pct)} expected return · ${labelize(row.constraint_severity || "none")}`,
      })),
    ].join("") || empty("No optimizer rows in this snapshot.");
  }

  const construction = state.payload?.portfolio_construction || {};
  const constructionOptimizer = construction.optimizer || {};
  const leverage = constructionOptimizer.volatility_and_leverage || {};
  const backlog = constructionOptimizer.backlog || {};
  const learning = construction.learning || {};
  const realized = construction.realized_attribution || {};
  const hindsight = learning.hindsight_portfolio || {};
  const constraintRows = constructionOptimizer.constraints?.factor_constraints || [];
  const constructionSummary = document.getElementById("riskConstructionSummary");
  if (constructionSummary) {
    constructionSummary.innerHTML = [
      {
        label: "Portfolio basis",
        value: construction.portfolio_label || portfolioBasis.label || "3–12m Alpha",
        detail: `${formatWeight(construction.portfolio_weight || portfolioBasis.invested_weight || 0)} invested · ${formatWeight(construction.cash_weight ?? portfolioBasis.cash_weight ?? 0)} cash`,
      },
      {
        label: "Active objective",
        value: labelize(constructionOptimizer.objective_mode || "not available"),
        detail: "Risk-adjusted goal used to calculate portfolio weights.",
      },
      {
        label: "Target volatility",
        value: leverage.target_annual_volatility == null ? "n/a" : formatPct(leverage.target_annual_volatility * 100),
        detail: leverage.staged_by_turnover_limit ? "Reduction staged by daily turnover limit." : "Gross exposure fits the volatility target.",
      },
      {
        label: "Applied leverage",
        value: leverage.applied_leverage == null ? "n/a" : `${number.format(leverage.applied_leverage)}x`,
        detail: `Allowed ${number.format(leverage.minimum_leverage || 0)}x to ${number.format(leverage.maximum_leverage || 0)}x`,
      },
      {
        label: "Factor controls",
        value: String(constraintRows.length),
        detail: "Exposure limits enforced during optimization.",
      },
      {
        label: "Trade backlog",
        value: String(backlog.active_trade_count || 0),
        detail: `${formatPlainPct((backlog.total_absolute_gap_weight || 0) * 100)} total weight still to move.`,
      },
      {
        label: "Outcome learning",
        value: `${learning.completed_outcome_count || 0}/${learning.minimum_outcomes_for_recalibration || 20}`,
        detail: "Completed outcomes versus minimum recalibration sample.",
      },
    ].map(riskMetricTile).join("");
  }
  const constructionConstraints = document.getElementById("riskConstructionConstraints");
  if (constructionConstraints) {
    constructionConstraints.innerHTML = constraintRows.length
      ? constraintRows.map((row) => riskFactorCard({
          label: row.factor,
          value: number.format(row.solve_limit || 0),
          detail: row.existing_breach_grandfathered
            ? `Current ${number.format(row.current_exposure || 0)} exceeds configured ${number.format(row.configured_limit || 0)}; the optimizer cannot worsen it.`
            : `Current ${number.format(row.current_exposure || 0)} · configured limit ${number.format(row.configured_limit || 0)}.`,
          tone: row.existing_breach_grandfathered ? "warning" : "constructive",
        })).join("")
      : empty("No direct factor constraints in this snapshot.");
  }
  const constructionLearning = document.getElementById("riskConstructionLearning");
  if (constructionLearning) {
    constructionLearning.innerHTML = [
      riskFactorCard({
        label: "Factor vs stock (model book)",
        value: realized.status === "available" ? `${formatPp(realized.factor_pnl_pct)} factor · ${formatPp(realized.idiosyncratic_pnl_pct)} stock-specific` : "Unavailable",
        detail: realized.status === "available"
          ? `${formatModelBookReturnLabel(realized)} ${formatPct(realized.actual_return_pct)} · ${formatPp(realized.unexplained_pnl_pct)} unexplained.`
          : "Run the risk model to split the model-book return into factors and stock-specific pieces.",
      }),
      riskFactorCard({
        label: "Sizing skill vs luck",
        value: labelize(hindsight.skill_assessment || hindsight.status || "collecting"),
        detail: hindsight.completed_observations
          ? `${hindsight.completed_observations} outcomes · sizing edge ${formatPp(hindsight.sizing_edge_vs_equal_weight_pct)} · luck proxy ${hindsight.luck_probability_proxy == null ? "n/a" : number.format(hindsight.luck_probability_proxy)}.`
          : hindsight.interpretation || "Collecting realized outcomes.",
      }),
      riskFactorCard({
        label: "Backlog history",
        value: `${learning.backlog_history_count || 0} snapshot${learning.backlog_history_count === 1 ? "" : "s"}`,
        detail: backlog.law_of_motion || "Tracks the remaining gap between current and optimized weights.",
      }),
      riskFactorCard({
        label: "Transaction costs",
        value: "Ignored",
        detail: "No synthetic spread or market-impact proxy is used for this small portfolio.",
      }),
    ].join("");
  }

  const taxonomy = document.getElementById("riskModelTaxonomy");
  if (taxonomy) {
    taxonomy.innerHTML = (block.factor_taxonomy || []).map((row) => riskLibraryRow(row)).join("") || empty("No factor taxonomy in this snapshot.");
  }

  const pipeline = document.getElementById("riskModelPipeline");
  if (pipeline) {
    const operatorRows = (block.pipeline_operators || []).map((name) => `<span>${escapeHtml(name)}</span>`).join("");
    const failureRows = (block.failure_modes || []).map((row) => riskFactorCard({
      label: row.title,
      value: "Failure mode",
      detail: row.detail,
      tone: "warning",
    })).join("");
    pipeline.innerHTML = `
      ${riskFormulaCard(riskModelPlainFormula())}
      <div class="risk-pipeline">${operatorRows}</div>
      ${failureRows}
    `;
  }

  const providers = document.getElementById("riskModelProviders");
  if (providers) {
    providers.innerHTML = (block.source_integrations || []).map((row) => riskProviderRow(row)).join("") || empty("No open risk-model providers configured.");
  }

  const gaps = document.getElementById("riskModelDataGaps");
  if (gaps) {
    const dataGaps = (block.data_gaps || []).map((gap) => riskFactorCard({
      label: riskCoverageLabel(gap),
      value: riskCoverageValue(gap),
      detail: gap,
      tone: riskCoverageTone(gap),
    }));
    gaps.innerHTML = dataGaps.join("") || empty("No material coverage notes in this snapshot.");
  }
}

function riskMetricTile({ label, value, detail }) {
  return `
    <article class="risk-metric-tile">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
      <small>${escapeHtml(detail)}</small>
    </article>
  `;
}

function riskModelPlainFormula() {
  return "Each stock move is split into broad market/theme exposure and stock-specific movement. Portfolio risk is then budgeted from those two pieces.";
}

function riskToneFromSeverity(severity) {
  if (severity === "hard_stop") return "danger";
  if (severity === "size_cap" || severity === "review_required") return "warning";
  return "";
}

function riskSeverityLabel(breach) {
  if (!breach) return "Within budget";
  if (breach.severity === "hard_stop") return "Hard stop";
  if (breach.severity === "size_cap") return "Size cap";
  return labelize(breach.severity || "Review");
}

function riskExposureRow(row, breach) {
  const exposure = Number(row.exposure || 0);
  const limit = Number(breach?.limit || row.limit || 3);
  const scale = Math.max(Math.abs(exposure), Math.abs(limit), 0.75) * 1.18;
  const fillWidth = Math.min(100, (Math.abs(exposure) / scale) * 100);
  const limitLeft = Math.min(100, (Math.abs(limit) / scale) * 100);
  const tone = riskToneFromSeverity(breach?.severity);
  const over = breach?.excess == null ? "" : ` · ${number.format(breach.excess)} over`;
  const note = breach?.note || "Current weighted portfolio exposure";
  return `
    <article class="risk-exposure-row ${tone ? `risk-row-${escapeAttribute(tone)}` : ""}">
      <div class="risk-row-head">
        <div>
          <strong>${escapeHtml(row.label || labelize(row.factor))}</strong>
          <span>${escapeHtml(riskSeverityLabel(breach))}${escapeHtml(over)}</span>
        </div>
        <b>${escapeHtml(number.format(exposure))}</b>
      </div>
      <div class="risk-exposure-track">
        <span style="width:${fillWidth}%;"></span>
        ${breach ? `<i style="left:${limitLeft}%;"></i>` : ""}
      </div>
      <p>${escapeHtml(note)}${breach?.limit == null ? "" : ` Limit ${escapeHtml(number.format(breach.limit))}.`}</p>
    </article>
  `;
}

function riskFormulaCard(formula) {
  return formula ? `<article class="risk-formula">${escapeHtml(formula)}</article>` : "";
}

function riskAttributionRow(row) {
  const value = Number(row.contribution_pct || 0);
  const width = Math.min(100, Math.abs(value) * 14);
  return `
    <article class="risk-attribution-row">
      <div>
        <strong>${escapeHtml(row.label || labelize(row.factor))}</strong>
        <span class="${value >= 0 ? "positive" : "negative"}">${escapeHtml(formatPp(value))}</span>
      </div>
      <div class="risk-attribution-track">
        <span style="width:${width}%;background:${value >= 0 ? "var(--green)" : "var(--red)"}"></span>
      </div>
    </article>
  `;
}

function riskCovarianceRow(row) {
  const corr = Number(row.factor_correlation || 0);
  const shared = (row.shared_factors || []).map((factor) => factor.label).filter(Boolean).join(" · ");
  return riskFactorCard({
    label: row.symbols.join(" / "),
    value: number.format(corr),
    detail: `Shared ${shared || "factor loadings"}`,
    tone: Math.abs(corr) > 0.55 ? "warning" : "",
  });
}

function riskOptimizerRow(row) {
  return riskFactorCard({
    label: labelize(row.factor),
    value: labelize(row.severity || "review"),
    detail: row.suggestion,
    tone: row.severity === "hard_stop" ? "danger" : "warning",
  });
}

function riskCoverageLabel(text = "") {
  if (text.includes("PASSOWN issuer holdings are active")) return "ETF ownership";
  if (text.includes("Barra")) return "Commercial model";
  if (text.includes("bid/ask") || text.includes("execution")) return "Execution data";
  return "Coverage note";
}

function riskCoverageValue(text = "") {
  if (text.includes("PASSOWN issuer holdings are active")) return "Active + fallback";
  if (text.includes("Barra")) return "Not licensed";
  if (text.includes("bid/ask") || text.includes("execution")) return "Not live";
  return "Coverage";
}

function riskCoverageTone(text = "") {
  if (text.includes("PASSOWN issuer holdings are active")) return "";
  return "warning";
}

function riskLibraryRow(row) {
  return `
    <article class="risk-library-row ${row.status === "not_available" ? "risk-row-warning" : ""}">
      <div>
        <span>${escapeHtml(row.key || "")}</span>
        <strong>${escapeHtml(row.label || "")}</strong>
      </div>
      <p>${escapeHtml(row.definition || "")}</p>
      <small>${escapeHtml(row.why_it_matters || "")}</small>
    </article>
  `;
}

function riskProviderRow(row) {
  const active = row.status === "active";
  const inactive = row.status === "configured_inactive";
  const status = active
    ? `Active${row.sample_size ? ` · ${row.sample_size} names` : ""}`
    : inactive
      ? "Configured · inactive"
      : "Configured";
  const detail = active
    ? `Snapshot as of ${row.snapshot_as_of || "current run"}.`
    : row.inactive_reason || "No snapshot joined this run; this source is not contributing to the current model.";
  return `
    <article class="risk-provider-row ${active ? "risk-row-constructive" : "risk-row-warning"}">
      <div>
        <strong>${escapeHtml(row.label || "")}</strong>
        <span>${escapeHtml(status)}</span>
      </div>
      <p>${escapeHtml(row.role || "")}</p>
      <small>${escapeHtml(detail)}</small>
    </article>
  `;
}

function riskFactorCard({ label, value, detail, tone = "" }) {
  return `
    <article class="risk-factor-card ${tone ? `risk-factor-${escapeAttribute(tone)}` : ""}">
      <div>
        <strong>${escapeHtml(label || "Factor")}</strong>
        <span>${escapeHtml(value ?? "n/a")}</span>
      </div>
      <p>${escapeHtml(detail || "")}</p>
    </article>
  `;
}

function floorCeilingLevelText(structure = {}) {
  if (structure.regime === "bull") return `Floor ${formatMaybeMoney(structure.floor)}`;
  if (structure.regime === "bear") return `Ceiling ${formatMaybeMoney(structure.ceiling)}`;
  return "No active floor/ceiling";
}

function floorCeilingDistance(structure = {}) {
  const close = Number(structure.last_close);
  const level = structure.regime === "bull" ? Number(structure.floor) : Number(structure.ceiling);
  if (!close || !level || Number.isNaN(close) || Number.isNaN(level)) return null;
  return ((close / level) - 1) * 100;
}

function floorCeilingCompact(structure = {}) {
  if (!structure?.status || structure.status !== "ok") return "";
  const distance = floorCeilingDistance(structure);
  const direction = structure.regime === "bull" ? "above floor" : structure.regime === "bear" ? "vs ceiling" : "from level";
  const distanceText = distance == null ? "" : ` · ${formatPct(distance)} ${direction}`;
  return `${labelize(structure.regime || "unknown")} · ${floorCeilingLevelText(structure)}${distanceText}`;
}

function formatMaybeMoney(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return money.format(Number(value));
}

function modelTargetMetric(label, value) {
  const metricClass = `metric-${String(label || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "") || "value"}`;
  return `
    <div class="${escapeAttribute(metricClass)}">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
    </div>
  `;
}

function renderResearchAlpha() {
  const block = state.payload?.research_alpha || {};
  const summary = block.summary || {};
  const summaryEl = document.getElementById("researchAlphaSummary");
  if (summaryEl) {
    summaryEl.textContent = summary.top_symbol
      ? `Top ${summary.top_symbol} ${formatPct(summary.top_risk_adjusted_return_pct)} risk-adjusted · ${summary.ranked_names || 0} ranked`
      : "Company-first scenarios from live prices, quant, 13F, and macro";
  }
  const methodEl = document.getElementById("researchAlphaMethod");
  if (methodEl) {
    methodEl.innerHTML = block.methodology
      ? companyAlphaMethodologyTemplate(block)
      : `<p class="notice">${escapeHtml("Run the pipeline to build research_alpha.")}</p>`;
  }
  const kpis = document.getElementById("researchAlphaKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Research names",
        value: String(summary.research_names || 0),
        detail: "3-12m company-first scenarios",
      },
      {
        label: "Company layer",
        value: String(summary.company_layer_count || 0),
        detail: `${summary.company_review_required || 0} names need deeper review`,
      },
      {
        label: "Sector layer",
        value: String(summary.sector_layer_count || 0),
        detail: `${summary.sector_gate_count || 0} sector setup gates active`,
      },
      {
        label: "Top expected return",
        value: summary.top_symbol || "n/a",
        detail: summary.top_risk_adjusted_return_pct == null
          ? "Risk-adjusted scenario return"
          : `${formatPct(summary.top_risk_adjusted_return_pct)} risk-adjusted`,
      },
      {
        label: "Sizing targets",
        value: String(summary.sizing_target_count || 0),
        detail: `${summary.active_add_trim_count || 0} current add/trim items`,
      },
      {
        label: "Flow overlay",
        value: `${summary.flow_buy_count || 0} buy / ${summary.flow_sell_count || 0} sell`,
        detail: "TRF DPI band tilts scenario return and sizing",
      },
      {
        label: "Training examples",
        value: String(summary.training_examples || 0),
        detail: labelize(summary.learning_status || "awaiting forward returns"),
      },
    ].map(kpiTemplate).join("");
  }
  const rows = filterItems(block.ranks || []);
  if (!state.researchAlphaSymbol && rows[0]) {
    state.researchAlphaSymbol = rows[0].symbol;
  }
  const rankMeta = document.getElementById("researchAlphaRankMeta");
  if (rankMeta) rankMeta.textContent = `${rows.length} names · risk-adjusted bull/base/bear blend`;
  const rankList = document.getElementById("researchAlphaRankList");
  if (rankList) {
    rankList.innerHTML = rows.length
      ? rows.map((row) => researchAlphaRankTemplate(row)).join("")
      : empty("No research alpha ranks are available in this snapshot. The next refresh will republish this view when the rank feed is ready.");
    rankList.querySelectorAll("[data-alpha-symbol]").forEach((node) => {
      node.addEventListener("click", () => {
        state.researchAlphaSymbol = node.getAttribute("data-alpha-symbol") || "";
        renderResearchAlphaDeepDive();
        rankList.querySelectorAll(".research-rank-row").forEach((el) => {
          el.classList.toggle("active", el.getAttribute("data-alpha-symbol") === state.researchAlphaSymbol);
          el.setAttribute("aria-pressed", el.getAttribute("data-alpha-symbol") === state.researchAlphaSymbol ? "true" : "false");
        });
      });
    });
  }
  renderResearchAlphaDeepDive();
}

function researchAlphaRankTemplate(row) {
  const active = state.researchAlphaSymbol === row.symbol ? " active" : "";
  const verdict = labelize(row.verdict || "study");
  const themeLabel = resolveBucketLabel(row.bucket, row);
  const fetchedSector = row.fetched_sector || "";
  return `
    <button type="button" class="research-rank-row searchable${active}" data-alpha-symbol="${escapeAttribute(row.symbol)}" data-search="${searchAttribute(row)}" aria-pressed="${active ? "true" : "false"}" aria-label="${escapeAttribute(`Inspect ${row.symbol} research alpha`)}">
      <div class="research-rank-head">
        <span class="research-rank-num">#${escapeHtml(row.rank)}</span>
        <strong>${escapeHtml(row.symbol)}</strong>
        <span class="research-rank-pct ${Number(row.risk_adjusted_return_pct) >= 0 ? "positive" : "negative"}">${escapeHtml(formatPct(row.risk_adjusted_return_pct))}</span>
      </div>
      <div class="research-sector-line">
        <span>Theme ${escapeHtml(themeLabel)}</span>
        ${fetchedSector ? `<span>Sector ${escapeHtml(fetchedSector)}</span>` : ""}
        ${formatManagerNewsLine(row) ? `<span>${escapeHtml(formatManagerNewsLine(row))}</span>` : ""}
      </div>
      <div class="tags">
        <span class="tag">${escapeHtml(verdict)}</span>
        ${row.flow_signal ? `<span class="tag">Flow ${escapeHtml(labelize(row.flow_signal))}</span>` : ""}
        <span class="tag">Company score ${escapeHtml(number.format(row.company_score || 0))}</span>
      </div>
    </button>
  `;
}

function renderResearchAlphaDeepDive() {
  const sym = state.researchAlphaSymbol;
  const row = sym ? researchAlphaRow(sym) : null;
  const meta = document.getElementById("researchAlphaDeepMeta");
  const panel = document.getElementById("researchAlphaDeepDive");
  if (!panel) return;
  if (!row) {
    if (meta) meta.textContent = "Select a ranked name";
    panel.innerHTML = empty("Select a ranked name to inspect scenarios and sizing.");
    return;
  }
  const scenarios = row.scenario_returns_pct || {};
  const stack = row.decision_stack || {};
  const verdictClass = row.verdict === "hold" ? "verdict-hold" : row.verdict === "trim" ? "verdict-trim" : row.verdict === "avoid" ? "verdict-avoid" : "verdict-study";
  const themeLabel = resolveBucketLabel(row.bucket, row);
  const sectorLabel = row.fetched_sector ? ` · Sector ${row.fetched_sector}` : "";
  if (meta) {
    meta.textContent = `${themeLabel}${sectorLabel} · #${row.rank || "—"}`;
  }
  panel.innerHTML = `
    <div class="research-deep-layout">
      <header class="research-deep-header">
        <div class="research-deep-title">
          <h3>${escapeHtml(row.symbol)}</h3>
          <span class="research-deep-verdict ${verdictClass}">${escapeHtml(labelize(row.verdict || "study"))}</span>
        </div>
        <p class="research-deep-subtitle">3–12m model book · ${escapeHtml(formatManagerNewsLine(row) || "13F & news n/a")}</p>
      </header>

      <div class="research-deep-summary">
        <div class="research-deep-primary-metric">
          <span class="research-deep-metric-label">Risk-adjusted</span>
          <strong class="research-deep-return ${Number(row.risk_adjusted_return_pct) >= 0 ? "positive" : "negative"}">${escapeHtml(formatPct(row.risk_adjusted_return_pct))}</strong>
          <small>12m expected return after risk</small>
        </div>
        <div class="research-deep-score-grid">
          ${researchDeepScoreTile("Company", row.company_score)}
          ${researchDeepScoreTile("Sector", row.sector_score)}
          ${researchDeepScoreTile("Evidence", row.evidence_score)}
          ${researchDeepScoreTile("13F managers", row.manager_count)}
          ${researchDeepScoreTile("Key news (7d)", row.important_news_count)}
          ${researchDeepScoreTile("Drawdown risk", row.drawdown_risk, true)}
        </div>
      </div>

      ${researchDeepSection(
        "Bull / Base / Bear",
        "Scenario range",
        researchDeepScenarioRow(scenarios, row.sizing_verdict),
      )}

      ${researchDeepTextBlock(
        "Company thesis",
        "Bottom-up view",
        row.company_thesis,
        "research-deep-section-thesis",
      )}

      ${researchDeepMemoGrid(row)}

      ${researchDeepSection(
        "Decision stack",
        "Weighted layer scores",
        researchAlphaDecisionStack(stack),
      )}

      ${researchDeepSection(
        "Model sizing",
        "Zero-book Carver target",
        researchAlphaSizingBody(row),
        "research-deep-section-accent",
      )}

      ${researchDeepSection(
        "Constraints",
        `${(row.constraint_details || []).length} active`,
        researchAlphaConstraintBody(row),
      )}

      ${researchDeepRiskGrid(row)}
    </div>
  `;
}

function researchDeepScoreTile(label, value, invertScale = false) {
  const display = invertScale
    ? `${escapeHtml(value ?? "n/a")}/100`
    : escapeHtml(formatScore100(value));
  return `
    <div class="research-deep-score-tile">
      <span>${escapeHtml(label)}</span>
      <strong>${display}</strong>
    </div>
  `;
}

function researchDeepSection(title, subtitle, body, extraClass = "") {
  return `
    <section class="research-deep-section ${extraClass}">
      <div class="research-deep-section-head">
        <h4>${escapeHtml(title)}</h4>
        <span>${escapeHtml(subtitle)}</span>
      </div>
      <div class="research-deep-section-body">${body}</div>
    </section>
  `;
}

function researchDeepTextBlock(title, subtitle, value, extraClass = "") {
  return researchDeepSection(
    title,
    subtitle,
    `<p class="research-deep-copy">${escapeHtml(value || "—")}</p>`,
    extraClass,
  );
}

function researchDeepScenarioRow(scenarios, verdict) {
  return `
    <div class="research-scenario-row">
      <div class="research-scenario-pill">
        <span>Bull</span>
        <strong class="positive">${escapeHtml(formatPct(scenarios.bull))}</strong>
      </div>
      <div class="research-scenario-pill">
        <span>Base</span>
        <strong>${escapeHtml(formatPct(scenarios.base))}</strong>
      </div>
      <div class="research-scenario-pill">
        <span>Bear</span>
        <strong class="negative">${escapeHtml(formatPct(scenarios.bear))}</strong>
      </div>
      <div class="research-scenario-pill research-scenario-verdict">
        <span>Sizing</span>
        <strong>${escapeHtml(labelize(verdict || "No Trade"))}</strong>
      </div>
    </div>
  `;
}

function researchDeepMemoGrid(row) {
  const cards = [
    ["Company reason", row.company_reason, "wide"],
    ["Sector map", researchSectorMapText(row)],
    ["Sector setup", row.sector_setup],
    ["Catalyst clock", row.catalyst_clock],
    ["Valuation setup", row.valuation_setup],
    ["13F + macro", row.manager_macro],
  ];
  return `
    <div class="research-note-grid">
      ${cards.map(([label, value, span]) => researchDeepNoteCard(label, value, span)).join("")}
    </div>
  `;
}

function researchSectorMapText(row) {
  const theme = resolveBucketLabel(row.bucket, row);
  if (row.fetched_sector) {
    return `Fetched sector: ${row.fetched_sector}. AI thesis theme: ${theme}.`;
  }
  return `AI thesis theme: ${theme}. No fetched company sector is available in this snapshot.`;
}

function researchDeepRiskGrid(row) {
  const cards = [
    ["Risk", row.risk_note],
    ["Falsifier", row.falsifier],
    ["Increase size if", researchSizingCondition(row, "increase")],
    ["Decrease size if", researchSizingCondition(row, "decrease")],
  ];
  return `
    <div class="research-note-grid research-note-grid-risk">
      ${cards.map(([label, value]) => researchDeepNoteCard(label, value)).join("")}
    </div>
  `;
}

function researchAlphaConstraintBody(row) {
  row = resolvedModelTargetRow(row);
  const constraints = row.constraint_details || [];
  return `
    ${modelTargetStructureTemplate(row.price_structure)}
    <div class="model-target-constraints research-alpha-constraints">
      ${constraints.length
        ? constraints.map((item) => `<span title="${escapeAttribute(item.trigger || item.description || "")}">${escapeHtml(item.label || labelize(item.key || ""))}</span>`).join("")
        : "<span>No active constraint</span>"}
    </div>
    <p class="research-deep-copy">${escapeHtml(row.constraint_summary || "No active constraint.")}</p>
  `;
}

function researchDeepNoteCard(label, value, span = "") {
  return `
    <section class="research-note-card ${span === "wide" ? "research-note-card-wide" : ""}">
      <h4>${escapeHtml(label)}</h4>
      <p>${escapeHtml(value || "—")}</p>
    </section>
  `;
}

function researchSizingCondition(row, direction) {
  const explicit = direction === "increase" ? row.increase_size_if : row.decrease_size_if;
  if (explicit) return explicit;
  const delta = Number(row.recommended_delta_weight || 0);
  const target = Number(row.model_target_weight || 0);
  const sectorGate = Boolean(row.sector_gate_active);
  const companyReview = Boolean(row.company_review_required);
  if (direction === "increase") {
    if (delta > 0.0005) {
      return "Model target clears the no-trade buffer from a zero book start.";
    }
    if (!sectorGate && !companyReview && Number(row.risk_adjusted_return_pct || 0) > 12 && target > 0.0005) {
      return "Company proof, sector setup, and risk-adjusted return remain constructive.";
    }
    return "No current note.";
  }
  return "No current note.";
}

function formatScore100(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(value)}/100`;
}

function researchAlphaDecisionStack(stack) {
  const layers = stack?.layers || {};
  const weights = stack?.weights || { company: 0.6, sector: 0.2, f13: 0.1, macro: 0.1 };
  const rows = [
    ["company", "Company", weights.company],
    ["sector", "Sector", weights.sector],
    ["f13", "13F", weights.f13],
    ["macro", "Macro", weights.macro],
  ];
  return `
    <div class="research-stack-bars">
      ${rows.map(([key, label, weight]) => {
        const score = Number(layers[key] || 0);
        const width = Math.max(0, Math.min(100, score));
        return `
        <div class="research-stack-row">
          <span class="research-stack-label">${escapeHtml(label)} ${escapeHtml(formatPlainPct((weight || 0) * 100))}</span>
          <div class="research-stack-track" aria-hidden="true">
            <div class="research-stack-fill" style="width:${width}%"></div>
          </div>
          <strong>${escapeHtml(formatScore100(layers[key]))}</strong>
        </div>
      `;
      }).join("")}
    </div>
    ${stack?.blended != null ? `<p class="curve-note">Blended ${escapeHtml(formatScore100(stack.blended))}</p>` : ""}
  `;
}

function researchAlphaSizingBody(row) {
  const sizingNote = row.sizing_note || researchSizingSummary(row);
  const weights = `
    <div class="research-weight-grid">
      <div class="research-weight-stat">
        <span>Model target</span>
        <strong>${escapeHtml(formatWeight(row.model_target_weight))}</strong>
      </div>
      <div class="research-weight-stat">
        <span>Suggested add</span>
        <strong>${escapeHtml(formatSignedWeight(row.recommended_delta_weight))}</strong>
      </div>
      <div class="research-weight-stat">
        <span>Max allowed</span>
        <strong>${escapeHtml(formatWeight(row.max_allowed_weight))}</strong>
      </div>
      <div class="research-weight-stat">
        <span>Buffer</span>
        <strong>${escapeHtml(formatWeight(row.carver_buffer_band))}</strong>
      </div>
    </div>
  `;
  return `
    <p class="research-sizing-note">${escapeHtml(sizingNote)}</p>
    ${weights}
    <p class="curve-note">Carver seed from a zero book, then cap-aware fill to target gross weight. Live current weights and trailing stops are in Market Overview.</p>
    ${row.sizing_summary ? `<p class="curve-note">${escapeHtml(row.sizing_summary)}</p>` : ""}
  `;
}

function researchSizingSummary(row) {
  const target = Number(row.model_target_weight || 0);
  const delta = Number(row.recommended_delta_weight || 0);
  if (row.verdict === "avoid" || target <= 0.0005) {
    return "No model allocation after constraints.";
  }
  if (Math.abs(delta) < 0.0005) {
    return "Model target is inside the no-trade buffer from a zero book start.";
  }
  return "Model-only suggested add from a zero book start.";
}

const SIGNAL_FAMILY_LABELS = {
  manager: "Manager",
  catalyst: "Catalyst",
  catalyst_rss: "Catalyst",
  catalyst_sentiment: "External Feeds",
  portfolio_fit: "Portfolio Fit",
  price_action: "Price Action",
  option_tilt: "Option Tilt",
};

function formatSignalFamilies(families) {
  const list = Array.isArray(families) ? families : [];
  const labels = [...new Set(list.map((f) => SIGNAL_FAMILY_LABELS[f] || labelize(f)))];
  return labels.length ? labels.join(", ") : "n/a";
}

function renderEngine() {
  const engine = state.payload.engine || {};
  const paper = state.payload.paper_portfolio || {};
  const optimizer = engine.optimizer || {};
  const learning = engine.learning || {};
  const metrics = paper.metrics || {};
  const summary = document.getElementById("engineSummary");
  if (summary) {
    summary.textContent = `${engine.version || "engine"} | ${labelize(engine.objective || "objective")}`;
  }
  const methodEl = document.getElementById("engineMethod");
  if (methodEl) {
    methodEl.innerHTML = tradingEngineMethodTemplate(cleanGwCopy(
      engine.methodology ||
      state.payload.research_alpha?.methodology ||
      "Run the pipeline to populate expected-return ranks and methodology."
    ));
  }
  const explainedEl = document.getElementById("engineRankingExplained");
  const explained = (engine.ranking_explained || []).filter(
    (item) => String(item.term || "").trim().toLowerCase() !== "current %"
  );
  if (explainedEl) {
    explainedEl.innerHTML = explained.length
      ? `<ul class="engine-explained-list">${explained
          .map(
            (item) =>
              `<li><strong>${escapeHtml(item.term || "")}</strong> — ${escapeHtml(item.detail || "")}</li>`,
          )
          .join("")}</ul>`
      : empty("Ranking glossary not in this snapshot — re-run postmarket pipeline.");
  }
  const kpis = document.getElementById("engineKpis");
  if (kpis) {
    kpis.innerHTML = [
      {
        label: "Mode",
        value: labelize(engine.mode || "approval_plus_paper"),
        detail: "Portfolio-weight target engine",
      },
      {
        label: "Learning",
        value: labelize(learning.status || "unknown"),
        detail: `${learning.outcome_count || 0}/${learning.minimum_required || 20} outcomes`,
      },
      {
        label: "Optimizer",
        value: labelize(optimizer.type || "long_only_weight_optimizer"),
        detail: `${optimizer.allocation_count || 0} constrained allocations`,
      },
      {
        label: "Paper",
        value: String(metrics.paper_trade_count || 0),
        detail: `${metrics.filled_proxy_count || 0} proxy fills`,
      },
    ].map(kpiTemplate).join("");
  }
  const rankMeta = document.getElementById("engineRankMeta");
  const rankRows = filterItems(engine.ranked_candidates || []);
  renderEngineValidationPanels({ engine, paper, rankRows });
  if (rankMeta) {
    rankMeta.textContent = rankRows.length
      ? `${rankRows.length} names · sorted by risk-adjusted 3–12m expected return`
      : "3-12 month equity candidates";
  }
  const ranks = document.getElementById("engineRankList");
  if (ranks) {
    ranks.innerHTML = rankRows.length
      ? rankRows.slice(0, 24).map(engineRankTemplate).join("")
      : empty("No engine ranks available.");
  }
  const paperList = document.getElementById("paperTradeList");
  if (paperList) {
    const rows = filterItems(paper.paper_trades || []);
    paperList.innerHTML = rows.length ? rows.slice(0, 24).map(paperTradeTemplate).join("") : empty("No paper trades in this snapshot.");
  }
}

function tradingEngineMethodTemplate(text = "") {
  const raw = String(text || "").trim();
  const cards = [
    {
      label: "Ranking",
      title: "3-12m expected-return stack",
      body: sentenceMatching(raw, ["bull/base/bear", "probability-weighted"]) ||
        "Expected-return ranks blend bull, base, and bear scenarios over a 3-12 month horizon.",
    },
    {
      label: "Penalty",
      title: "Drawdown risk haircut",
      body: sentenceMatching(raw, ["drawdown", "penalties"]) ||
        "Volatility, crowding, put-heavy 13F posture, and position-size risk reduce the headline expected return.",
    },
    {
      label: "Signals",
      title: "Independent evidence families",
      body: sentenceMatching(raw, ["Signal families", "live scoring"]) ||
        "Manager ownership, catalysts, portfolio fit, flow, price action, and factor quality are treated as separate evidence layers.",
    },
    {
      label: "Execution",
      title: "Approval-only targets",
      body: sentenceMatching(raw, ["not live execution", "approval-only"]) ||
        "Paper portfolio and optimizer rows publish target weights for review. The app does not place live orders.",
    },
  ];
  return `
    <div class="engine-method-grid" aria-label="Trading Engine methodology">
      ${cards.map((card) => `
        <article class="engine-method-card">
          <span>${escapeHtml(card.label)}</span>
          <strong>${escapeHtml(card.title)}</strong>
          <p>${escapeHtml(card.body)}</p>
        </article>
      `).join("")}
    </div>
  `;
}

function sentenceMatching(text, fragments = []) {
  const sentences = String(text || "").split(/(?<=[.!?])\s+/).map((sentence) => sentence.trim()).filter(Boolean);
  return sentences.find((sentence) => fragments.some((fragment) => sentence.toLowerCase().includes(String(fragment).toLowerCase()))) || "";
}

function renderEngineValidationPanels({ engine, paper, rankRows }) {
  const quant = state.payload.quant || {};
  const construction = state.payload.portfolio_construction || {};
  const learning = construction.learning || engine.learning || {};
  const optimizer = construction.optimizer || engine.optimizer || {};
  const metrics = quant.strategy_metrics || {};
  const alphaGate = quant.alpha_gate || state.payload.research_alpha?.quant_alpha_gate || engine.alpha_gate || {};
  const modelRows = modelTargetsBlock().rows || state.payload.research_alpha?.model_targets?.rows || [];
  const signalValidation = document.getElementById("engineSignalValidation");
  if (signalValidation) {
    const completed = Number(learning.completed_outcome_count || learning.outcome_count || 0);
    const minimum = Number(learning.minimum_outcomes_for_recalibration || learning.minimum_required || 20);
    signalValidation.innerHTML = [
      validationMetricTemplate({
        label: "IC",
        value: metrics.ic_walk_forward_oos == null ? "—" : number.format(metrics.ic_walk_forward_oos),
        detail: metrics.ic_walk_forward_obs
          ? `${metrics.ic_walk_forward_obs} OOS months${alphaGate.score_sign_corrected ? " · sign corrected" : ""}`
          : "Waiting for walk-forward history",
        tone: metricTone(metrics.ic_walk_forward_oos),
      }),
      validationMetricTemplate({
        label: "Rank IC",
        value: metrics.ic == null ? "—" : number.format(metrics.ic),
        detail: "Higher score should rank later winners above losers.",
        tone: metricTone(metrics.ic),
      }),
      validationMetricTemplate({
        label: "Hit rate",
        value: learning.selection_hit_rate == null ? "Pending" : formatPct(Number(learning.selection_hit_rate) * 100),
        detail: `${completed}/${minimum} completed model-target outcomes`,
        tone: learning.selection_hit_rate == null ? "pending" : metricTone(Number(learning.selection_hit_rate) - 0.5),
      }),
      validationMetricTemplate({
        label: "Top quintile",
        value: metrics.quintile_spread_21d == null ? "—" : formatPct(metrics.quintile_spread_21d),
        detail: "Q5 minus Q1 forward-return spread.",
        tone: metricTone(metrics.quintile_spread_21d),
      }),
      validationMetricTemplate({
        label: "Turnover",
        value: optimizer.estimated_turnover == null
          ? (paper.metrics?.paper_trade_count == null ? "—" : String(paper.metrics.paper_trade_count))
          : formatWeight(optimizer.estimated_turnover),
        detail: "How much the model wants to move this run.",
        tone: "neutral",
      }),
    ].join("");
  }

  const factorContribution = document.getElementById("engineFactorContribution");
  if (factorContribution) {
    factorContribution.innerHTML = factorContributionTableTemplate(
      buildFactorContributionRows(modelRows, metrics, learning, alphaGate)
    );
  }

  const calibration = document.getElementById("engineCalibration");
  if (calibration) {
    calibration.innerHTML = calibrationTemplate({ optimizer, learning, metrics, alphaGate });
  }

  const targetConfidence = document.getElementById("engineTargetConfidence");
  if (targetConfidence) {
    const rows = (modelRows.length ? modelRows : rankRows)
      .map((row) => ({ ...row, validation_confidence: modelTargetValidationConfidence(row, learning, alphaGate) }))
      .sort((a, b) => Number(b.validation_confidence?.score || 0) - Number(a.validation_confidence?.score || 0))
      .slice(0, 10);
    targetConfidence.innerHTML = modelTargetConfidenceTableTemplate(rows, learning);
  }

  const orthModel = state.payload.research_alpha?.orthogonality_adjustment || {};
  const factorSet = buildFactorDiagnosticSet(modelRows.length ? modelRows : rankRows, metrics, learning, optimizer, orthModel);
  const factorQuality = document.getElementById("engineFactorQuality");
  if (factorQuality) {
    factorQuality.innerHTML = factorQualityTableTemplate(factorSet.qualityRows);
  }
  const orthogonality = document.getElementById("engineOrthogonality");
  if (orthogonality) {
    orthogonality.innerHTML = orthogonalityMatrixTemplate(factorSet.matrix);
  }
  const riskSpan = document.getElementById("engineRiskSpan");
  if (riskSpan) {
    riskSpan.innerHTML = riskSpanTemplate(factorSet.riskSpan);
  }
}

function validationMetricTemplate({ label, value, detail, tone = "neutral" }) {
  return `
    <article class="validation-metric validation-${escapeAttribute(tone)}">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value == null ? "—" : String(value))}</strong>
      <small>${escapeHtml(detail || "")}</small>
    </article>
  `;
}

function metricTone(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "pending";
  if (n > 0) return "positive";
  if (n < 0) return "negative";
  return "neutral";
}

function buildFactorContributionRows(rows, metrics, learning, alphaGate) {
  const completed = Number(learning.completed_outcome_count || 0);
  const minRequired = Number(learning.minimum_outcomes_for_recalibration || 20);
  const pending = completed < minRequired;
  const familyRows = [
    {
      family: "Research Alpha",
      active: rows.filter((row) => row.expected_return_pct != null),
      evidence: learning.selection_hit_rate == null
        ? "Pending"
        : Number(learning.selection_hit_rate) >= 0.5 ? "Helped" : "Hurt",
      forward: learning.selection_hit_rate == null
        ? "Needs outcomes"
        : `${formatPct(Number(learning.selection_hit_rate) * 100)} hit rate`,
    },
    {
      family: "Flow",
      active: rows.filter((row) => row.flow_context?.flow_signal && row.flow_context.flow_signal !== "Neutral"),
      evidence: pending ? "Pending" : "Review",
      forward: pending ? "No completed flow cohort yet" : "See cohort ledger",
    },
    {
      family: "13F",
      active: rows.filter((row) => Number(row.manager_count || row.tier1_manager_count || 0) > 0),
      evidence: pending ? "Pending" : "Review",
      forward: pending ? "No completed 13F cohort yet" : "See cohort ledger",
    },
    {
      family: "Quant IR",
      active: rows.filter((row) => Number(row.quant_top_ir_points || 0) > 0 || row.quant_top_ir),
      evidence: Number(metrics.ir || 0) > 0 ? "Helped" : Number(metrics.ir || 0) < 0 ? "Hurt" : "Pending",
      forward: metrics.ir == null
        ? "IR unavailable"
        : `Model basket IR ${number.format(metrics.ir)}${alphaGate.score_sign_corrected ? " · sign corrected" : ""}`,
    },
    {
      family: "Carver",
      active: rows.filter((row) => Number(row.carver_seed_target_weight || row.carver_target_weight || 0) > 0),
      evidence: pending ? "Pending" : "Review",
      forward: pending ? "No completed Carver cohort yet" : "See cohort ledger",
    },
    {
      family: "Price structure",
      active: rows.filter((row) => row.price_structure?.status === "ok"),
      evidence: pending ? "Pending" : "Review",
      forward: pending ? "No completed floor/ceiling cohort yet" : "See cohort ledger",
    },
  ];
  const overallAvg = average(rows.map((row) => Number(row.expected_return_pct)).filter(Number.isFinite));
  return familyRows.map((row) => {
    const avgExpected = average(row.active.map((item) => Number(item.expected_return_pct)).filter(Number.isFinite));
    const edge = avgExpected == null || overallAvg == null ? null : avgExpected - overallAvg;
    return {
      ...row,
      count: row.active.length,
      avgExpected,
      edge,
    };
  });
}

function average(values) {
  const nums = (values || []).filter((value) => Number.isFinite(Number(value))).map(Number);
  if (!nums.length) return null;
  return nums.reduce((sum, value) => sum + value, 0) / nums.length;
}

function factorContributionTableTemplate(rows) {
  if (!rows.length) return empty("No factor families available.");
  return `
    <table>
      <thead>
        <tr>
          <th>Family</th>
          <th>Forward read</th>
          <th>Current edge</th>
          <th>Names</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => {
          const tone = row.evidence === "Helped" ? "positive" : row.evidence === "Hurt" ? "negative" : "pending";
          return `
            <tr>
              <td><strong>${escapeHtml(row.family)}</strong><small>${escapeHtml(row.forward)}</small></td>
              <td><span class="validation-pill validation-${escapeAttribute(tone)}">${escapeHtml(row.evidence)}</span></td>
              <td>${escapeHtml(row.edge == null ? "—" : formatPp(row.edge))}<small>${escapeHtml(row.avgExpected == null ? "Expected return unavailable" : `${formatPct(row.avgExpected)} avg expected`)}</small></td>
              <td>${escapeHtml(String(row.count))}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    </table>
  `;
}

function calibrationTemplate({ optimizer, learning, metrics, alphaGate }) {
  const calibration = optimizer.calibration || {};
  const expectedCalibration = state.payload.research_alpha?.expected_return_calibration || {};
  const completed = Number(learning.completed_outcome_count || 0);
  const minimum = Number(learning.minimum_outcomes_for_recalibration || 20);
  const ready = completed >= minimum;
  const currentPenalty = expectedCalibration.drawdown_risk_return_penalty ?? "0.18";
  return `
    <div class="calibration-strip">
      ${validationMetricTemplate({
        label: "Calibration state",
        value: ready ? "Empirical" : "Baseline",
        detail: ready ? "Completed outcomes can update weights." : `${completed}/${minimum} outcomes; constants stay guarded.`,
        tone: ready ? "positive" : "pending",
      })}
      ${validationMetricTemplate({
        label: "Drawdown penalty",
        value: String(currentPenalty),
        detail: expectedCalibration.source === "learned_from_completed_outcomes"
          ? "Learned from completed forward-return outcomes."
          : "Baseline guardrail until outcomes mature.",
        tone: "neutral",
      })}
      ${validationMetricTemplate({
        label: "Validated IC",
        value: metrics.ic_walk_forward_oos == null ? "—" : number.format(metrics.ic_walk_forward_oos),
        detail: calibration.formula || "Vol × validated IC × standardized score, blended with scenario return.",
        tone: metricTone(metrics.ic_walk_forward_oos),
      })}
      ${validationMetricTemplate({
        label: "Sign handling",
        value: alphaGate.score_sign_corrected ? "Corrected" : "Native",
        detail: alphaGate.detail || "Uses published alpha gate.",
        tone: alphaGate.pass ? "positive" : "pending",
      })}
    </div>
    <p class="validation-note">Learned calibration should update expected-return weights only after enough completed decisions exist in the same regime family. Until then, the model shows validation evidence but keeps conservative constants.</p>
  `;
}

function modelTargetValidationConfidence(row, learning, alphaGate) {
  const completed = Number(learning.completed_outcome_count || 0);
  const minimum = Number(learning.minimum_outcomes_for_recalibration || 20);
  const empiricalReady = completed >= minimum;
  const bounded = (value, min, max) => Math.max(min, Math.min(max, value));
  const evidence = bounded(Number(row.evidence_score ?? 50), 0, 100);
  const expectedReturn = Number(row.expected_return_pct);
  const expectedContribution = Number.isFinite(expectedReturn)
    ? bounded((expectedReturn + 5) / 20, 0, 1) * 24
    : 6;
  const signalCount = Number(row.signal_family_count || row.signal_families?.length || 0);
  const quant = Number(row.quant_top_ir_points || 0);
  const flowSignal = row.flow_context?.flow_signal;
  const flow = flowSignal === "Buy" ? 7 : flowSignal === "Sell" ? -8 : flowSignal === "Neutral" ? 2 : 0;
  const structureRegime = row.price_structure?.regime;
  const structure = structureRegime === "bull" ? 7 : structureRegime === "bear" ? -9 : 0;
  const constraintDetails = Array.isArray(row.constraint_details)
    ? row.constraint_details
    : Array.isArray(row.constraints)
      ? row.constraints.map((key) => ({ key, label: labelize(key), severity: "review_required" }))
      : [];
  const severityPenalty = {
    informational: 0,
    review_required: 5,
    size_cap: 8,
    hard_stop: 18,
  };
  const materialConstraints = constraintDetails
    .map((constraint) => ({
      ...constraint,
      penalty: severityPenalty[constraint.severity] ?? 5,
    }))
    .filter((constraint) => constraint.penalty > 0);
  const constraintPenalty = bounded(
    materialConstraints.reduce((sum, constraint) => sum + constraint.penalty, 0),
    0,
    34
  );
  const alphaGateContribution = alphaGate.pass ? (alphaGate.score_sign_corrected ? 7 : 8) : -8;
  const rawScore =
    evidence * 0.45
    + expectedContribution
    + Math.min(signalCount, 6) * 3
    + Math.min(quant * 1.5, 8)
    + flow
    + structure
    + alphaGateContribution
    - constraintPenalty;
  const raw = Math.max(0, Math.min(100, rawScore));
  const cap = empiricalReady ? 95 : 62;
  const score = Math.round(Math.min(raw, cap));
  const constraintSummary = materialConstraints.length
    ? `-${constraintPenalty} pts from ${materialConstraints.slice(0, 3).map((constraint) => constraint.label || labelize(constraint.key)).join(", ")}`
    : "No material constraint penalty";
  const expectedSummary = Number.isFinite(expectedReturn)
    ? `${formatPct(expectedReturn)} expected return contributes ${number.format(expectedContribution)} pts`
    : "Expected return unavailable";
  const gateSummary = alphaGate.pass
    ? `alpha gate open${alphaGate.score_sign_corrected ? " after sign correction" : ""}`
    : "alpha gate blocked or unavailable";
  return {
    score,
    cap,
    empiricalReady,
    label: score >= 75 ? "High" : score >= 50 ? "Medium" : "Low",
    detail: empiricalReady
      ? `Historical outcomes available; ${expectedSummary}; ${constraintSummary}; ${gateSummary}.`
      : `Capped at ${cap}/100 until ${minimum} completed outcomes; ${expectedSummary}; ${constraintSummary}; ${gateSummary}.`,
  };
}

function modelTargetConfidenceTableTemplate(rows) {
  if (!rows.length) return empty("No model target confidence rows available.");
  return `
    <table>
      <thead>
        <tr>
          <th>Name</th>
          <th>Confidence</th>
          <th>Why</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => {
          const confidence = row.validation_confidence || {};
          const tone = confidence.score >= 75 ? "positive" : confidence.score >= 50 ? "pending" : "negative";
          const reasons = [
            `${formatPct(row.expected_return_pct)} expected`,
            `${number.format(row.evidence_score || 0)}/100 evidence`,
            row.flow_context?.flow_signal ? `${row.flow_context.flow_signal} flow` : "",
            row.price_structure?.regime ? `${row.price_structure.regime} structure` : "",
          ].filter(Boolean).join(" · ");
          return `
            <tr>
              <td><strong>${escapeHtml(row.symbol || "Symbol")}</strong><small>${escapeHtml(row.bucket_label || resolveBucketLabel(row.bucket || "unmapped", row))}</small></td>
              <td><span class="validation-pill validation-${escapeAttribute(tone)}">${escapeHtml(confidence.label || "n/a")} ${escapeHtml(String(confidence.score ?? "—"))}/100</span></td>
              <td>${escapeHtml(reasons)}<small>${escapeHtml(confidence.detail || "")}</small></td>
            </tr>
          `;
        }).join("")}
      </tbody>
    </table>
  `;
}

function buildFactorDiagnosticSet(rows, metrics, learning, optimizer, orthModel = {}) {
  const factorDefs = [
    {
      key: "research_alpha",
      label: "Research Alpha",
      bucket: "sentiment",
      vector: (row) => Number(row.expected_return_pct),
      ic: metrics.ic_walk_forward_oos,
      rankIc: metrics.ic,
      qSpread: metrics.quintile_spread_21d,
    },
    {
      key: "flow",
      label: "Flow",
      bucket: "flow",
      vector: (row) => flowDiagnosticValue(row),
    },
    {
      key: "ownership",
      label: "13F / Crowding",
      bucket: "ownership/crowding",
      vector: (row) => Number(row.score_components?.manager ?? row.manager_count ?? 0),
    },
    {
      key: "quant_ir",
      label: "Quant IR",
      bucket: "momentum",
      vector: (row) => Number(row.quant_top_ir_points ?? row.score_components?.quant_risk_adjusted_leaderboard ?? 0),
      ic: metrics.ic,
      rankIc: metrics.ic_walk_forward_oos,
      qSpread: metrics.quintile_spread_21d,
    },
    {
      key: "carver",
      label: "Carver",
      bucket: "momentum",
      vector: (row) => Number(row.score_components?.carver_forecast ?? row.carver_seed_target_weight ?? 0),
    },
    {
      key: "price_structure",
      label: "Price Structure",
      bucket: "momentum",
      vector: (row) => priceStructureDiagnosticValue(row),
    },
    {
      key: "quality",
      label: "Quality",
      bucket: "quality",
      vector: (row) => Number(row.score_components?.fundamental_underwriting ?? row.company_score ?? 0),
      ic: metrics.ic_quality_value_63d,
    },
    {
      key: "value_growth",
      label: "Value / Growth",
      bucket: "value/growth",
      vector: (row) => Number(row.score_components?.quant_quality_value ?? 0),
      ic: metrics.ic_quality_value_63d,
    },
    {
      key: "momentum",
      label: "Momentum",
      bucket: "momentum",
      vector: (row) => Number(row.score_components?.price_action ?? 0),
      ic: metrics.ic_momentum_21d,
    },
    {
      key: "volatility",
      label: "Volatility",
      bucket: "volatility",
      vector: (row) => Number(row.investor_risk?.volatility_score ?? row.drawdown_risk ?? 0),
    },
    {
      key: "liquidity",
      label: "Liquidity",
      bucket: "liquidity",
      vector: (row) => {
        const volume = Number(row.flow_context?.flow_total_volume || 0);
        return volume > 0 ? Math.log10(volume) : NaN;
      },
    },
    {
      key: "sentiment",
      label: "Sentiment",
      bucket: "sentiment",
      vector: (row) => Number(row.score_components?.catalyst_sentiment ?? 0),
    },
    {
      key: "macro_beta",
      label: "Macro Beta",
      bucket: "macro beta",
      vector: (row) => Number(row.sector_score ?? 0),
    },
    {
      key: "ai_theme",
      label: "AI Theme",
      bucket: "AI theme exposure",
      vector: (row) => aiThemeDiagnosticValue(row),
    },
  ];
  const vectors = factorDefs
    .map((factor) => {
      const values = rows.map((row) => factor.vector(row));
      const clean = values.filter((value) => Number.isFinite(Number(value)));
      return {
        ...factor,
        values,
        coverage: rows.length ? clean.length / rows.length : 0,
        activeCount: clean.length,
        avgExpected: average(rows.filter((row, idx) => Number.isFinite(Number(values[idx])) && Number(values[idx]) !== 0).map((row) => Number(row.expected_return_pct)).filter(Number.isFinite)),
      };
    })
    .filter((factor) => factor.activeCount >= 2);
  const matrix = vectors.map((a) => ({
    factor: a,
    cells: vectors.map((b) => ({
      factor: b,
      correlation: a.key === b.key ? 1 : pearsonCorrelation(a.values, b.values),
    })),
  }));
  const overallAvg = average(rows.map((row) => Number(row.expected_return_pct)).filter(Number.isFinite));
  const residualValidation = new Map(
    (orthModel.residual_factor_validation || []).map((row) => [row.factor, row]),
  );
  const qualityRows = vectors.map((factor) => {
    const residual = residualValidation.get(factor.key) || {};
    const maxOtherCorr = Math.max(
      0,
      ...matrix
        .find((row) => row.factor.key === factor.key)
        .cells
        .filter((cell) => cell.factor.key !== factor.key && Number.isFinite(cell.correlation))
        .map((cell) => Math.abs(cell.correlation)),
    );
    const premium = residual.current_residual_premium_pct ?? (factor.avgExpected == null || overallAvg == null ? null : factor.avgExpected - overallAvg);
    const status = factorQualityStatus({
      coverage: factor.coverage,
      maxOtherCorr,
      premium,
      ic: factor.ic,
      completed: Number(learning.completed_outcome_count || 0),
    });
    return {
      ...factor,
      maxOtherCorr,
      premium,
      independentRetainedPct: residual.independent_retained_pct,
      residualQSpread: residual.q5_q1_spread_pct,
      topQuintileReturnPct: residual.top_quintile_return_pct,
      bottomQuintileReturnPct: residual.bottom_quintile_return_pct,
      validationStatus: residual.validation_status,
      turnover: optimizer.estimated_turnover,
      status,
    };
  });
  return {
    matrix,
    qualityRows,
    riskSpan: buildRiskSpanRows(factorDefs, vectors),
  };
}

function flowDiagnosticValue(row) {
  const dpi = Number(row.flow_context?.flow_dpi_pct);
  if (Number.isFinite(dpi)) return dpi - 42.5;
  const overlay = Number(row.score_components?.flow_overlay);
  if (Number.isFinite(overlay)) return overlay;
  return NaN;
}

function priceStructureDiagnosticValue(row) {
  const structure = row.price_structure || {};
  const distance = Number(structure.material_distance_pct);
  const regime = structure.regime === "bull" ? 1 : structure.regime === "bear" ? -1 : 0;
  if (Number.isFinite(distance)) return regime * distance;
  return regime || NaN;
}

function aiThemeDiagnosticValue(row) {
  const bucket = String(row.bucket || row.bucket_label || "").toLowerCase();
  if (!bucket) return NaN;
  return bucket.includes("ai") || bucket.includes("semis") || bucket.includes("datacenter") ? 1 : 0;
}

function pearsonCorrelation(a, b) {
  const pairs = [];
  for (let i = 0; i < Math.min(a.length, b.length); i += 1) {
    const x = Number(a[i]);
    const y = Number(b[i]);
    if (Number.isFinite(x) && Number.isFinite(y)) pairs.push([x, y]);
  }
  if (pairs.length < 3) return null;
  const meanX = pairs.reduce((sum, pair) => sum + pair[0], 0) / pairs.length;
  const meanY = pairs.reduce((sum, pair) => sum + pair[1], 0) / pairs.length;
  let num = 0;
  let denX = 0;
  let denY = 0;
  pairs.forEach(([x, y]) => {
    const dx = x - meanX;
    const dy = y - meanY;
    num += dx * dy;
    denX += dx * dx;
    denY += dy * dy;
  });
  const den = Math.sqrt(denX * denY);
  return den <= 0 ? null : num / den;
}

function factorQualityStatus({ coverage, maxOtherCorr, premium, ic, completed }) {
  if (coverage < 0.35) return "Unproven";
  if (maxOtherCorr >= 0.75) return "Redundant";
  if (ic != null && Number(ic) < 0 && premium != null && premium < 0) return "Noisy";
  if ((premium != null && premium > 0) || Number(ic) > 0 || completed >= 20) return "Useful";
  return "Unproven";
}

function factorQualityTableTemplate(rows) {
  if (!rows.length) return empty("No factor diagnostics available.");
  return `
    <table>
      <thead>
        <tr>
          <th>Factor</th>
          <th>IC</th>
          <th>Q5-Q1</th>
          <th>Independent</th>
          <th>Max corr</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((row) => {
          const tone = row.status === "Useful" ? "positive" : row.status === "Redundant" || row.status === "Noisy" ? "negative" : "pending";
          return `
            <tr>
              <td><strong>${escapeHtml(row.label)}</strong><small>${escapeHtml(row.bucket)} · ${formatPlainPct(row.coverage * 100)} coverage</small></td>
              <td>${escapeHtml(row.ic == null ? "—" : number.format(row.ic))}<small>${escapeHtml(row.rankIc == null ? "Rank IC pending" : `Rank ${number.format(row.rankIc)}`)}</small></td>
              <td>${escapeHtml(row.residualQSpread == null ? row.qSpread == null ? "—" : formatPct(row.qSpread) : formatPct(row.residualQSpread))}<small>${escapeHtml(row.premium == null ? "Residual premium pending" : `${formatPp(row.premium)} residual edge`)}</small></td>
              <td>${escapeHtml(row.independentRetainedPct == null ? "—" : formatPlainPct(row.independentRetainedPct))}<small>${escapeHtml(row.validationStatus ? labelize(row.validationStatus) : "Residualized vector")}</small></td>
              <td>${escapeHtml(number.format(row.maxOtherCorr || 0))}</td>
              <td><span class="validation-pill validation-${escapeAttribute(tone)}">${escapeHtml(row.status)}</span></td>
            </tr>
          `;
        }).join("")}
      </tbody>
    </table>
  `;
}

function orthogonalityMatrixTemplate(matrix) {
  if (!matrix.length) return empty("No factor matrix available.");
  return `
    <div class="orthogonality-scroll">
      <table class="orthogonality-matrix">
        <thead>
          <tr>
            <th>Factor</th>
            ${matrix.map((row) => `<th>${escapeHtml(shortFactorLabel(row.factor.label))}</th>`).join("")}
          </tr>
        </thead>
        <tbody>
          ${matrix.map((row) => `
            <tr>
              <th>${escapeHtml(shortFactorLabel(row.factor.label))}</th>
              ${row.cells.map((cell) => {
                const corr = cell.correlation;
                const abs = Math.abs(Number(corr || 0));
                const tone = row.factor.key === cell.factor.key ? "self" : abs >= 0.75 ? "hot" : abs >= 0.45 ? "warm" : "cool";
                return `<td class="corr-${tone}">${escapeHtml(corr == null ? "—" : number.format(corr))}</td>`;
              }).join("")}
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
    <p class="validation-note">High absolute correlations mean potential double-counting. The orthogonal score should discount redundant factors and keep the strongest independent contribution.</p>
  `;
}

function shortFactorLabel(label) {
  return String(label || "")
    .replace("Research Alpha", "Alpha")
    .replace("Price Structure", "Price")
    .replace("13F / Crowding", "13F")
    .replace("Value / Growth", "Val/Gro")
    .replace("Macro Beta", "Macro")
    .replace("AI Theme", "AI")
    .slice(0, 8);
}

function buildRiskSpanRows(factorDefs, vectors) {
  const covered = new Set(vectors.filter((factor) => factor.coverage >= 0.35).map((factor) => factor.bucket));
  const buckets = [
    "value/growth",
    "quality",
    "momentum",
    "volatility",
    "liquidity",
    "sentiment",
    "flow",
    "ownership/crowding",
    "macro beta",
    "AI theme exposure",
  ];
  return buckets.map((bucket) => {
    const factors = vectors.filter((factor) => factor.bucket === bucket);
    const coverage = average(factors.map((factor) => factor.coverage).filter(Number.isFinite));
    return {
      bucket,
      covered: covered.has(bucket),
      factorCount: factors.length,
      coverage,
      note: riskSpanNote(bucket, covered.has(bucket), factors.length),
    };
  });
}

function riskSpanNote(bucket, covered, count) {
  if (covered) return `${count} active factor${count === 1 ? "" : "s"} in current model rows.`;
  const notes = {
    "value/growth": "Use processed fundamentals before adding TA-Lib style extras.",
    quality: "Fundamental underwriting should cover this once data is populated.",
    momentum: "Covered by price action, Carver, Quant IR, and price structure.",
    volatility: "Needs explicit realized/downside-vol factor in the target rows.",
    liquidity: "Needs dollar-volume and turnover history outside flow-only names.",
    sentiment: "News/catalyst sentiment exists, but forward validation is thin.",
    flow: "DPI bands exist; needs cohort outcomes.",
    "ownership/crowding": "13F manager/crowding exists; needs cohort outcomes.",
    "macro beta": "Sector score proxy exists, but factor beta needs stronger model feed.",
    "AI theme exposure": "Bucket taxonomy covers theme exposure.",
  };
  return notes[bucket] || "Missing or weak factor bucket.";
}

function riskSpanTemplate(rows) {
  return rows.map((row) => `
    <article class="risk-span-item ${row.covered ? "is-covered" : "is-missing"}">
      <strong>${escapeHtml(labelize(row.bucket))}</strong>
      <span>${escapeHtml(row.covered ? "Covered" : "Weak / missing")}</span>
      <small>${escapeHtml(row.note)}${row.coverage == null ? "" : ` Coverage ${formatPlainPct(row.coverage * 100)}.`}</small>
    </article>
  `).join("");
}

function engineRankTemplate(row) {
  const displayRank = row.display_rank ?? row.rank ?? "";
  const expected =
    row.expected_return_pct ?? row.risk_adjusted_return_pct ?? row.expected_return_rank_score;
  const pw = row.probability_weighted_return_pct;
  const bucketLabel = row.bucket_label || resolveBucketLabel(row.bucket || "unmapped", row);
  const expectedClass = Number(expected) >= 0 ? "positive" : "negative";
  const pwClass = Number(pw) >= 0 ? "positive" : "negative";
  const headline =
    expected != null && row.risk_adjusted_return_pct != null
      ? formatPct(expected)
      : number.format(row.expected_return_rank_score || 0);
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.symbol || "Symbol")}</div>
        <div class="metric">#${escapeHtml(displayRank)} | ${escapeHtml(headline)}</div>
      </div>
      <p>${escapeHtml(bucketLabel)} | ${escapeHtml(formatSignalFamilies(row.signal_families))}</p>
      <div class="tag-row">
        ${
          expected != null && row.risk_adjusted_return_pct != null
            ? `<span class="tag ${expectedClass}">Expected ${escapeHtml(formatPct(expected))}</span>`
            : ""
        }
        ${
          pw != null
            ? `<span class="tag ${pwClass}">PW return ${escapeHtml(formatPct(pw))}</span>`
            : ""
        }
        ${
          expected == null || row.risk_adjusted_return_pct == null
            ? `<span class="tag">Engine score ${escapeHtml(number.format(row.expected_return_rank_score || 0))}</span>`
            : ""
        }
      </div>
    </article>
  `;
}

function paperTradeTemplate(row) {
  return `
    <article class="row searchable" data-search="${searchAttribute(row)}">
      <div class="row-main">
        <div class="symbol">${escapeHtml(row.symbol || "Paper")}</div>
        <div class="metric">${escapeHtml(labelize(row.trade_action || "study"))} ${escapeHtml(formatWeight(row.recommended_delta_weight || 0))}</div>
      </div>
      <p>${escapeHtml(labelize(row.status || "planned"))} via ${escapeHtml(row.fill_policy || "next close proxy")}; target ${escapeHtml(formatWeight(row.target_weight || 0))}</p>
    </article>
  `;
}

function normalizeSignalMapCard(row, fallback = {}) {
  if (!row || !row.symbol) return null;
  const score = Number(
    row.score
      ?? row.priority
      ?? row.confidence
      ?? row.expected_return_rank_score
      ?? row.expected_return_score
      ?? fallback.score
      ?? 0,
  );
  const managerCount = Number(
    row.consensus_manager_count
      ?? row.manager_count
      ?? row.consensus_fund_count
      ?? row.focus_manager_count
      ?? fallback.consensus_manager_count
      ?? fallback.manager_count
      ?? 0,
  );
  const signalFamilyCount = Number(
    row.signal_family_count
      ?? (Array.isArray(row.signal_families) ? row.signal_families.length : 0)
      ?? fallback.signal_family_count
      ?? 0,
  );
  const newsCount = Number(row.news_count ?? row.event_count ?? fallback.news_count ?? signalFamilyCount);
  return {
    ...fallback,
    ...row,
    score: Number.isFinite(score) && score > 0 ? score : 50,
    consensus_manager_count: Number.isFinite(managerCount) && managerCount > 0 ? managerCount : 1,
    news_count: Number.isFinite(newsCount) && newsCount > 0 ? newsCount : Math.max(1, signalFamilyCount),
  };
}

function signalMapCards() {
  const payload = state.payload || {};
  const bySymbol = new Map();
  const addRows = (rows = [], fallbackFor = () => ({})) => {
    const list = Array.isArray(rows) ? rows : [];
    list.forEach((row) => {
      const normalized = normalizeSignalMapCard(row, fallbackFor(row));
      if (!normalized) return;
      const existing = bySymbol.get(normalized.symbol);
      bySymbol.set(normalized.symbol, existing ? { ...normalized, ...existing } : normalized);
    });
  };

  addRows(payload.decision_cards || []);
  addRows(payload.portfolio_benchmark?.action_queue || [], (row) => ({
    bucket: row.bucket,
    score: row.score ?? row.priority,
    consensus_manager_count: row.manager_count,
    news_count: row.signal_family_count,
  }));
  addRows(payload.model_targets?.ranked || payload.model_targets?.targets || []);
  addRows(payload.positions || payload.portfolio?.positions || [], (row) => ({
    score: row.score ?? row.priority ?? 55,
    consensus_manager_count: row.manager_count ?? 1,
    news_count: 1,
  }));

  return Array.from(bySymbol.values())
    .filter((card) => card.symbol)
    .sort((a, b) => (Number(b.score) || 0) - (Number(a.score) || 0));
}

function drawSignalCanvas(cards) {
  const canvas = document.getElementById("signalCanvas");
  if (!canvas || !canvas.offsetWidth) return;
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.offsetWidth;
  const height = Math.max(320, Math.round(width * 0.44));
  state.signalPoints = [];
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  canvas.style.height = `${height}px`;
  const context = canvas.getContext("2d");
  context.scale(ratio, ratio);
  context.clearRect(0, 0, width, height);
  context.fillStyle = brandColors.surfaceAlt;
  context.fillRect(0, 0, width, height);
  const padLeft = 44;
  const padTop = 24;
  const padRight = 26;
  const padBottom = 62;
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;
  context.strokeStyle = brandColors.line;
  context.lineWidth = 1;
  context.strokeRect(padLeft, padTop, plotWidth, plotHeight);
  context.globalAlpha = 0.72;
  for (let i = 1; i < 4; i += 1) {
    const x = padLeft + (plotWidth / 4) * i;
    const y = padTop + (plotHeight / 4) * i;
    context.beginPath();
    context.moveTo(x, padTop);
    context.lineTo(x, padTop + plotHeight);
    context.moveTo(padLeft, y);
    context.lineTo(padLeft + plotWidth, y);
    context.stroke();
  }
  context.globalAlpha = 1;
  context.fillStyle = brandColors.muted;
  context.font = "600 12px Geist, system-ui, sans-serif";
  context.fillText("Consensus funds", width - 136, height - 22);
  context.save();
  context.translate(14, height / 2 + 44);
  context.rotate(-Math.PI / 2);
  context.fillText("Signal score", 0, 0);
  context.restore();
  if (!cards.length) {
    context.fillStyle = brandColors.muted;
    context.font = "600 13px Geist, system-ui, sans-serif";
    context.fillText("No signal points match this search.", padLeft + 14, padTop + 30);
    return;
  }
  const maxScore = Math.max(...cards.map((card) => card.score || 0), 60);
  const radar = state.payload?.manager_radar || {};
  const managerUniverse = Math.max(
    radar.stored_latest_count || 0,
    radar.manager_count || 0,
    10,
  );
  const maxManagers = Math.max(
    ...cards.map((card) => card.consensus_manager_count || 0),
    managerUniverse,
  );
  const legend = [
    ["Owned", brandColors.terminal],
    ["Add", brandColors.green],
    ["Trim/Risk", brandColors.red],
  ];
  legend.forEach(([label, color], index) => {
    const x = padLeft + index * 82;
    const y = height - 30;
    context.beginPath();
    context.arc(x, y - 4, 4, 0, Math.PI * 2);
    context.fillStyle = color;
    context.fill();
    context.fillStyle = brandColors.muted;
    context.font = "600 11px Geist, system-ui, sans-serif";
    context.fillText(label, x + 9, y);
  });
  cards.slice(0, 24).forEach((card) => {
    const x = padLeft + ((card.consensus_manager_count || 0) / maxManagers) * plotWidth;
    const y = padTop + (1 - (card.score || 0) / maxScore) * plotHeight;
    const radius = Math.max(7, Math.min(18, 7 + (card.news_count || 0) * 1.8));
    const selected = state.signalSelectedSymbol === card.symbol;
    const hovered = state.signalHoverSymbol === card.symbol;
    const action = (state.payload.portfolio_benchmark?.action_queue || []).find((item) => item.symbol === card.symbol);
    const delta = Number(action?.recommended_delta_weight || 0);
    const pointColor = delta > 0 ? brandColors.green : delta < 0 ? brandColors.red : resolveBucketColor(card.bucket);
    state.signalPoints.push({ x, y, radius, card });
    if (selected || hovered) {
      context.beginPath();
      context.arc(x, y, radius + 6, 0, Math.PI * 2);
      context.fillStyle = brandColors.terminal;
      context.globalAlpha = selected ? 0.16 : 0.1;
      context.fill();
      context.globalAlpha = 1;
    }
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.fillStyle = pointColor;
    context.globalAlpha = selected || hovered ? 0.98 : 0.82;
    context.fill();
    context.globalAlpha = 1;
    context.strokeStyle = selected || hovered ? brandColors.terminal : brandColors.surface;
    context.lineWidth = selected || hovered ? 2 : 1;
    context.stroke();
    context.fillStyle = brandColors.ink;
    context.font = `${selected || hovered ? "800" : "700"} 12px Geist, system-ui, sans-serif`;
    context.fillText(card.symbol, Math.min(width - 48, x + radius + 5), y + 4);
  });
}

function filteredCards() {
  return filterItems(signalMapCards());
}

function filterItems(items) {
  if (!state.query) return items;
  return items.filter((item) => searchText(item).includes(state.query));
}

function searchText(value) {
  return JSON.stringify(value || {}).toLowerCase();
}

function searchAttribute(value) {
  return escapeAttribute(searchText(value));
}

function labelize(value = "") {
  return String(value)
    .replace(/[_-]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
    .replace(/\bAi\b/g, "AI")
    .replace(/\bGw\b/g, "Current")
    .replace(/\b13f\b/gi, "13F");
}

function managerGroupLabel(row = {}) {
  if (row.manager_tier === "tier_1") return "Tier 1 Watch";
  if (row.manager_tier === "tier_2") return "13F comparison";
  return row.manager_group || "13F comparison";
}

function formatAttributionHorizon(attribution = {}) {
  if (attribution.horizon_label) return attribution.horizon_label;
  const key = attribution.horizon || attribution.horizon_key || "3m";
  const fallback = { "5d": "5 trading days", "1m": "21 trading days", "3m": "63 trading days" };
  return fallback[key] || labelize(key);
}

function formatManagerNewsLine(row = {}) {
  const mgr = Number(row.manager_count || 0);
  const tier1 = Number(row.tier1_manager_count || 0);
  const news = Number(row.news_count || 0);
  const key = Number(row.important_news_count || 0);
  if (!mgr && !news && !key) return "";
  const mgrPart = tier1 > 0 ? `${mgr} mgr (${tier1} T1)` : `${mgr} mgr`;
  const newsPart = key > 0 ? `${key} key news` : news > 0 ? `${news} news` : "";
  return [mgrPart, newsPart].filter(Boolean).join(" · ");
}

function formatModelBookReturnLabel(attribution = {}) {
  return `Model book · ${formatAttributionHorizon(attribution)}`;
}

function formatModelBookReturnExplain(attribution = {}) {
  const window = formatAttributionHorizon(attribution);
  return `Today's weights × ${window} returns · not account P&L`;
}

function formatModelBookReturnDetail(attribution = {}) {
  const onInvested = attribution.return_on_invested_pct;
  if (onInvested == null) return formatModelBookReturnExplain(attribution);
  const cash = attribution.cash_weight ?? 0;
  const sleeve = attribution.coverage_weight;
  return `${formatPct(onInvested)} on ${formatWeight(sleeve)} stocks · ${formatWeight(cash)} cash at 0%`;
}

function formatAttributionResidualDetail() {
  return "After factors · same window";
}

function formatPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  const prefix = Number(value) > 0 ? "+" : "";
  return `${prefix}${number.format(value)}%`;
}

function formatPlainPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(value)}%`;
}

function formatPp(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  const prefix = Number(value) > 0 ? "+" : "";
  return `${prefix}${number.format(value)} pp`;
}

function formatSignedWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "0.00%";
  const scaled = Number(value) * 100;
  const prefix = scaled > 0 ? "+" : "";
  return `${prefix}${number.format(scaled)}%`;
}

function formatAbsWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "0.00%";
  return `${number.format(Math.abs(Number(value)) * 100)}%`;
}

function formatWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "0.00%";
  return `${number.format(Number(value) * 100)}%`;
}

function displayActionText(value = "") {
  return String(value || "")
    .replace(/research proposals?/gi, "trades")
    .replace(/proposal set/gi, "trade set")
    .replace(/proposal/gi, "trade")
    .replace(/size any hedge at/gi, "keep risk budget at")
    .replace(/hedge budget/gi, "risk budget")
    .replace(/hold hedge/gi, "hold")
    .replace(/\s+/g, " ")
    .trim();
}

function displayStudyLabel(value = "") {
  return displayActionText(value)
    .replace(/research/gi, "study")
    .replace(/\s+/g, " ")
    .trim();
}

function dateOnly(value) {
  if (!value) return "date unavailable";
  return String(value).slice(0, 10);
}

function dateTimeShort(value) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value || "unknown");
  return parsed.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function formatCarverReportTime(value) {
  const raw = String(value || "").trim();
  const match = raw.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})\s+(\d{1,2}):(\d{2})$/);
  if (!match) return raw || "n/a";
  const [, day, month, year, hour, minute] = match;
  const parsed = new Date(Date.UTC(
    Number(year),
    Number(month) - 1,
    Number(day),
    Number(hour),
    Number(minute),
  ));
  if (Number.isNaN(parsed.getTime())) return raw;
  return `${parsed.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  })} ET`;
}

function timeOnly(value) {
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) return "unknown";
  return parsed.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function heatColor(value) {
  const pct = Math.max(-8, Math.min(8, Number(value) || 0));
  if (pct >= 0) {
    const intensity = 36 + Math.round((pct / 8) * 42);
    return `hsl(157 48% ${intensity}%)`;
  }
  const intensity = 44 + Math.round((Math.abs(pct) / 8) * 26);
  return `hsl(0 42% ${intensity}%)`;
}

function empty(message) {
  return `<div class="empty">${escapeHtml(message)}</div>`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttribute(value) {
  return escapeHtml(value);
}

init().catch((error) => {
  markAppReady();
  document.querySelector(".content").innerHTML = `<div class="empty">THELMA failed to load: ${escapeHtml(error.message)}</div>`;
});
