import {
  bucketDisplayColor,
  bucketDisplayLabel,
  bucketThesisCopy,
} from "./thesis-buckets.js";

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

let payload = null;

init().catch((error) => {
  document.body.insertAdjacentHTML("afterbegin", `<p class="stale-banner">Portfolio page failed to load: ${escapeHtml(error.message)}</p>`);
});

async function init() {
  payload = await loadPortfolioPayload();
  render();
  document.getElementById("copyWeightsButton")?.addEventListener("click", copyWeightsCsv);
}

async function loadJson(path) {
  const response = await fetch(`${path}?ts=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function loadPortfolioPayload() {
  const chunks = await Promise.all([
    loadJson("/data/brief.json"),
    loadJson("/data/market.json"),
    loadJson("/data/model-targets.json"),
  ]);
  return chunks.reduce((acc, chunk) => deepMerge(acc, chunk), {});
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

function render() {
  const asOf = payload.as_of || "";
  const siteName = displayBrandName(payload.site?.name || payload.product?.name || "Thelma");
  document.title = `Portfolio | ${siteName}${asOf ? ` ${asOf}` : ""}`;
  document.getElementById("portfolioDate").textContent = asOf ? `Snapshot ${asOf}` : "Public snapshot";
  const eyebrow = document.querySelector(".portfolio-hero .eyebrow");
  if (eyebrow) eyebrow.textContent = `${siteName} / portfolio`;
  renderSummary();
  renderWeightTable();
  renderBucketThesis();
  renderConcentrationMap();
  renderRebalanceList();
  renderPortfolioFactorRisk();
  renderAttribution();
}

function renderSummary() {
  const portfolio = payload.portfolio || {};
  const benchmark = payload.portfolio_benchmark || {};
  const symbols = sortedSymbols();
  const buckets = sortedBuckets();
  const topFive = sumWeights(symbols.slice(0, 5));
  const topTen = sumWeights(symbols.slice(0, 10));
  const topBucket = buckets[0] || {};
  const aiPeer = (benchmark.benchmarks || []).find((row) => row.name === "AI Thesis Core median proxy")
    || (benchmark.benchmarks || [])[0];
  const summary = [
    {
      label: "Public positions",
      value: String(portfolio.symbol_count || symbols.length || 0),
      detail: "Weights only, no share counts.",
    },
    {
      label: "Top 5 concentration",
      value: formatWeight(topFive),
      detail: `Top 10: ${formatWeight(topTen)}.`,
    },
    {
      label: "Largest thesis bucket",
      value: labelize(topBucket.bucket || "n/a"),
      detail: `${formatWeight(topBucket.weight)} of public weights.`,
    },
    ...["3M", "YTD", "1Y"].map((label) => returnWindowCard(benchmark, label)),
    {
      label: "Vs AI peer proxy",
      value: aiPeer ? formatPp(aiPeer.portfolio_vs_benchmark) : "n/a",
      detail: aiPeer ? `${aiPeer.name}, delayed public 13F proxy.` : "Peer proxy unavailable.",
    },
  ];
  document.getElementById("portfolioSummary").innerHTML = summary.map(summaryCard).join("");
}

function displayBrandName(name) {
  return /^(alloiq|thelma)$/i.test(String(name || "").trim()) ? "Thelma" : String(name || "Thelma");
}

function renderWeightTable() {
  const actionsBySymbol = Object.fromEntries((payload.portfolio_benchmark?.action_queue || []).map((row) => [row.symbol, row]));
  const rows = sortedSymbols();
  document.getElementById("portfolioWeightTable").innerHTML = rows.length
    ? rows.map((row, index) => {
        const action = actionsBySymbol[row.symbol] || {};
        const delta = Number(action.recommended_delta_weight || 0);
        const actionLabel = action.trade_action ? labelize(action.trade_action) : "Hold / study";
        const structure = priceStructureForSymbol(row.symbol);
        return `
          <article class="portfolio-weight-row">
            <div class="portfolio-rank">${index + 1}</div>
            <div>
              <a class="symbol-link" href="/symbol/${escapeHtml(row.symbol)}">${escapeHtml(row.symbol)}</a>
              <span>${escapeHtml(labelize(row.bucket))}</span>
            </div>
            <div class="portfolio-weight-visual">
              <div class="bar-track">
                <div class="bar-fill" style="width:${barWidth(row.weight)}%;background:${bucketDisplayColor(row.bucket, payload)}"></div>
              </div>
              <strong>${escapeHtml(formatWeight(row.weight))}</strong>
            </div>
            <div class="portfolio-copy-note">
              <span class="${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(delta ? formatSignedWeight(delta) : actionLabel)}</span>
              <small>${escapeHtml(action.post_action_weight == null ? "No active resize" : `After move ${formatWeight(action.post_action_weight)}`)}</small>
            </div>
            ${portfolioStructureBlock(structure)}
          </article>
        `;
      }).join("")
    : empty("No public portfolio weights are available.");
}

function renderBucketThesis() {
  const buckets = sortedBuckets();
  document.getElementById("bucketThesisList").innerHTML = buckets.length
    ? buckets.map((bucket) => `
      <article class="bucket-thesis-card">
        <div class="bucket-thesis-head">
          <span class="dot" style="background:${bucketDisplayColor(bucket.bucket, payload)}"></span>
          <strong>${escapeHtml(labelize(bucket.bucket))}</strong>
          <span>${escapeHtml(formatWeight(bucket.weight))}</span>
        </div>
        <p>${escapeHtml(bucketThesisCopy(bucket.bucket, payload))}</p>
      </article>
    `).join("")
    : empty("No bucket weights are available.");
}

function renderConcentrationMap() {
  const symbols = sortedSymbols();
  const buckets = sortedBuckets();
  document.getElementById("concentrationMap").innerHTML = `
    <div class="copy-stack">
      <h4>Top holdings</h4>
      <div class="bar-list">${symbols.slice(0, 12).map((row) => weightBar(row.symbol, row.weight, row.bucket)).join("")}</div>
    </div>
    <div class="copy-stack">
      <h4>Thesis mix</h4>
      <div class="bar-list">${buckets.map((row) => weightBar(labelize(row.bucket), row.weight, row.bucket)).join("")}</div>
    </div>
  `;
}

function renderRebalanceList() {
  const actions = payload.portfolio_benchmark?.action_queue || [];
  document.getElementById("portfolioRebalanceList").innerHTML = actions.length
    ? actions.slice(0, 8).map((action) => {
        const delta = Number(action.recommended_delta_weight || 0);
        const structure = priceStructureForSymbol(action.symbol);
        return `
          <article class="rebalance-row">
            <div>
              <a class="symbol-link" href="/symbol/${escapeHtml(action.symbol)}">${escapeHtml(action.symbol)}</a>
              <p>${escapeHtml(action.action || action.why || "")}</p>
              ${portfolioStructureBlock(structure, "compact")}
            </div>
            <div class="rebalance-metrics">
              <span>Current ${escapeHtml(formatWeight(action.portfolio_weight))}</span>
              <span>After ${escapeHtml(formatWeight(action.post_action_weight ?? action.portfolio_weight))}</span>
              <strong class="${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(delta ? tradeWeightLabel(delta) : "Hold")}</strong>
            </div>
          </article>
        `;
      }).join("")
    : empty("No active add/trim trades in this snapshot.");
}

function modelTargetBySymbol() {
  return Object.fromEntries((payload.model_targets?.rows || []).map((row) => [row.symbol, row]));
}

function priceStructureForSymbol(symbol) {
  return modelTargetBySymbol()[symbol]?.price_structure || null;
}

function portfolioStructureBlock(structure, mode = "") {
  if (!structure || structure.status !== "ok") return "";
  const level = floorCeilingLevelText(structure);
  const compact = floorCeilingCompact(structure);
  const label = compact ? `${labelize(structure.regime || "unknown")} · ${compact}` : level;
  return `
    <div class="portfolio-structure-note ${mode === "compact" ? "portfolio-structure-note-compact" : ""}">
      <span>Price structure</span>
      <strong>${escapeHtml(label)}</strong>
      <small>${escapeHtml(structure.detail || "Floor/ceiling swing structure available.")}${structure.material_distance_pct == null ? "" : ` Material distance ${escapeHtml(formatPlainPct(structure.material_distance_pct))}.`}</small>
    </div>
  `;
}

function floorCeilingLevelText(structure = {}) {
  if (structure.regime === "bull") return `Floor ${formatMaybeMoney(structure.floor)}`;
  if (structure.regime === "bear") return `Ceiling ${formatMaybeMoney(structure.ceiling)}`;
  return "No active floor/ceiling";
}

function floorCeilingCompact(structure = {}) {
  const close = Number(structure.last_close);
  const level = structure.regime === "bull" ? Number(structure.floor) : Number(structure.ceiling);
  if (!close || !level || Number.isNaN(close) || Number.isNaN(level)) return floorCeilingLevelText(structure);
  const distance = ((close / level) - 1) * 100;
  const direction = structure.regime === "bull" ? "above floor" : "vs ceiling";
  return `${floorCeilingLevelText(structure)} · ${formatPct(distance)} ${direction}`;
}

function renderAttribution() {
  const rows = [
    ...(payload.portfolio_benchmark?.top_contributors || []),
    ...(payload.portfolio_benchmark?.top_detractors || []),
  ]
    .filter((row) => row.contribution_pct != null)
    .sort((a, b) => Math.abs(Number(b.contribution_pct || 0)) - Math.abs(Number(a.contribution_pct || 0)))
    .slice(0, 10);
  document.getElementById("portfolioAttribution").innerHTML = rows.length
    ? rows.map((row) => {
        const contribution = Number(row.contribution_pct || 0);
        return `
          <article class="attribution-card">
            <strong>${escapeHtml(row.symbol)}</strong>
            <span class="${contribution >= 0 ? "positive" : "negative"}">${escapeHtml(formatPp(contribution))}</span>
            <small>${escapeHtml(labelize(row.bucket || "portfolio"))} | ${escapeHtml(formatWeight(row.weight))} weight | ${escapeHtml(formatPct(row.five_day_pct))} 5D price</small>
          </article>
        `;
      }).join("")
    : empty("No recent return-driver data in this public snapshot.");
}

function renderPortfolioFactorRisk() {
  const target = document.getElementById("portfolioFactorRisk");
  if (!target) return;
  const riskModel = payload.risk_model || {};
  const portfolio = riskModel.portfolio || {};
  const covariance = riskModel.covariance || {};
  const attribution = riskModel.attribution || {};
  const exposures = portfolio.factor_exposures || [];
  const breaches = portfolio.limit_breaches || [];
  target.innerHTML = riskModel.status ? `
    <div class="portfolio-factor-grid">
      <article>
        <span>Portfolio beta</span>
        <strong>${escapeHtml(portfolio.raw_beta_to_spy == null ? "n/a" : number.format(portfolio.raw_beta_to_spy))}</strong>
        <small>Active beta ${escapeHtml(portfolio.active_beta_to_spy == null ? "n/a" : number.format(portfolio.active_beta_to_spy))}</small>
      </article>
      <article>
        <span>Common risk</span>
        <strong>${escapeHtml(covariance.common_factor_risk_share_pct == null ? "n/a" : `${number.format(covariance.common_factor_risk_share_pct)}%`)}</strong>
        <small>Specific ${escapeHtml(covariance.specific_risk_share_pct == null ? "n/a" : `${number.format(covariance.specific_risk_share_pct)}%`)}</small>
      </article>
      <article>
        <span>Residual alpha</span>
        <strong class="${Number(attribution.residual_contribution_pct || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(formatPp(attribution.residual_contribution_pct))}</strong>
        <small>${escapeHtml(labelize(attribution.horizon || "current"))} attribution</small>
      </article>
      <article>
        <span>Breaches</span>
        <strong>${escapeHtml(String(breaches.length))}</strong>
        <small>${escapeHtml(breaches[0]?.note || "No factor limit breach detected.")}</small>
      </article>
    </div>
    <div class="portfolio-factor-list">
      ${exposures.slice(0, 6).map((row) => `
        <div>
          <span>${escapeHtml(row.label || labelize(row.factor))}</span>
          <strong>${escapeHtml(number.format(row.exposure || 0))}</strong>
        </div>
      `).join("")}
    </div>
  ` : empty("No factor risk model in this snapshot.");
}

async function copyWeightsCsv() {
  const rows = sortedSymbols();
  const actionsBySymbol = Object.fromEntries((payload.portfolio_benchmark?.action_queue || []).map((row) => [row.symbol, row]));
  const csv = [
    ["symbol", "weight_pct", "bucket", "target_delta_pct", "after_move_weight_pct"],
    ...rows.map((row) => {
      const action = actionsBySymbol[row.symbol] || {};
      return [
        row.symbol,
        percentNumber(row.weight),
        labelize(row.bucket),
        percentNumber(action.recommended_delta_weight || 0),
        percentNumber(action.post_action_weight ?? row.weight),
      ];
    }),
  ].map((row) => row.map(csvCell).join(",")).join("\n");
  try {
    await navigator.clipboard.writeText(csv);
    setCopyStatus("Copied sanitized ticker weights. Paste into a sheet and size by your own portfolio value.");
  } catch {
    fallbackCopy(csv);
    setCopyStatus("Copied via fallback text box. Paste into a sheet and size by your own portfolio value.");
  }
}

function fallbackCopy(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "readonly");
  area.style.position = "fixed";
  area.style.left = "-9999px";
  document.body.appendChild(area);
  area.select();
  document.execCommand("copy");
  area.remove();
}

function setCopyStatus(message) {
  const element = document.getElementById("copyStatus");
  if (element) element.textContent = message;
}

function sortedSymbols() {
  const modelRows = payload?.model_targets?.rows || payload?.research_alpha?.model_targets?.rows || [];
  const model = modelRows
    .filter((row) => Number(row.model_target_weight || 0) > 0.0005)
    .map((row) => ({ ...row, weight: Number(row.model_target_weight || 0) }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
  if (model.length) return model;
  return [...(payload?.portfolio?.by_symbol || [])].sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function sortedBuckets() {
  const buckets = new Map();
  sortedSymbols().forEach((row) => {
    const bucket = row.bucket || "unmapped";
    buckets.set(bucket, (buckets.get(bucket) || 0) + Number(row.weight || 0));
  });
  const modelBuckets = [...buckets.entries()]
    .map(([bucket, weight]) => ({ bucket, weight }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
  if (modelBuckets.length) return modelBuckets;
  return [...(payload?.portfolio?.by_bucket || [])].sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function returnWindowCard(benchmark, label) {
  const row = horizonFor(benchmark, label);
  return {
    label: `${label} return proxy`,
    value: row ? formatPct(row.portfolio_return) : "n/a",
    detail: row ? `${formatPlainPct(row.price_coverage_pct)} priced | current-weight proxy` : "Window unavailable.",
  };
}

function horizonFor(benchmark, label) {
  const target = String(label || "").toLowerCase();
  return (benchmark.horizon_returns || []).find((row) => (
    String(row.label || "").toLowerCase() === target || String(row.key || "").toLowerCase() === target
  ));
}

function summaryCard(item) {
  return `
    <article class="kpi">
      <span>${escapeHtml(item.label)}</span>
      <strong>${escapeHtml(item.value)}</strong>
      <small>${escapeHtml(item.detail)}</small>
    </article>
  `;
}

function weightBar(label, weight, bucket) {
  return `
    <div class="bar-row">
      <strong>${escapeHtml(label)}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${barWidth(weight)}%;background:${bucketDisplayColor(bucket, payload)}"></div></div>
      <div class="metric">${escapeHtml(formatWeight(weight))}</div>
    </div>
  `;
}

function sumWeights(rows) {
  return rows.reduce((sum, row) => sum + Number(row.weight || 0), 0);
}

function barWidth(weight) {
  return Math.max(2, Math.min(100, Number(weight || 0) * 100));
}

function percentNumber(value) {
  return number.format(Number(value || 0) * 100);
}

function csvCell(value) {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function formatWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(Number(value) * 100)}%`;
}

function formatSignedWeight(value) {
  const numeric = Number(value || 0);
  return `${numeric >= 0 ? "+" : ""}${formatWeight(numeric)}`;
}

function tradeWeightLabel(value) {
  const numeric = Number(value || 0);
  if (numeric > 0) return `Add ${formatWeight(Math.abs(numeric))}`;
  if (numeric < 0) return `Trim ${formatWeight(Math.abs(numeric))}`;
  return "Hold";
}

function formatPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${Number(value) >= 0 ? "+" : ""}${number.format(Number(value))}%`;
}

function formatPlainPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(Number(value))}%`;
}

function formatPp(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${Number(value) >= 0 ? "+" : ""}${number.format(Number(value))} pp`;
}

function formatMaybeMoney(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return money.format(Number(value));
}

function labelize(value) {
  return bucketDisplayLabel(value, payload);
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
