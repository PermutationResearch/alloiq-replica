import { bucketDisplayColor, bucketDisplayLabel } from "./thesis-buckets.js";

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

let payload = null;
let brief = null;

init().catch((error) => {
  document.body.insertAdjacentHTML("afterbegin", `<p class="stale-banner">Homepage failed to load: ${escapeHtml(error.message)}</p>`);
});

async function init() {
  const briefRequest = loadJson("/data/brief.json");
  const modelTargetsRequest = loadJson("/data/model-targets.json");
  brief = await briefRequest;
  payload = payloadShellFromBrief(brief);
  wireHomeFlowNavigation();
  try {
    payload = deepMerge(payload || {}, await modelTargetsRequest);
  } catch (error) {
    console.error("Homepage model-target payload failed", error);
  }
  render();
}

async function loadJson(path) {
  const response = await fetch(`${path}?ts=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function payloadShellFromBrief(data = {}) {
  const stack = data.decision_stack || {};
  return {
    as_of: data.as_of,
    session: data.session,
    site: data.site || {},
    macro: data.macro || {},
    product: { name: "THELMA" },
    portfolio_benchmark: {
      action_queue: stack.lead_trade ? [stack.lead_trade] : [],
      horizon_returns: stack.horizon_returns || [],
      benchmarks: stack.benchmarks || [],
    },
  };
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

function wireHomeFlowNavigation() {
  document.querySelectorAll(".home-flow a").forEach((link) => {
    if (link.dataset.wired === "1") return;
    link.dataset.wired = "1";
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target) return;
      event.preventDefault();
      document.body.classList.add("page-leaving");
      window.setTimeout(() => {
        window.location.href = link.href;
      }, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 140);
    });
  });
}

function render() {
  const asOf = payload.as_of || "";
  document.title = asOf ? `THELMA - AI Markets Portfolio ${asOf}` : "THELMA - AI Markets Portfolio";
  document.getElementById("homeDate").textContent = asOf ? `Snapshot ${asOf}` : "Public snapshot";
  renderSnapshot();
  renderPerformance();
  renderTopTrade();
  renderFreshness();
  renderTopWeights();
  renderBucketMix();
}

function renderSnapshot() {
  const symbols = sortedModelSymbols();
  const top = symbols[0];
  const count = symbols.length || 0;
  document.getElementById("homeSnapshot").textContent = `${count} symbols`;
  const snapshot = document.querySelector("#homeSnapshot + small");
  if (snapshot) {
    snapshot.textContent = top ? `Largest model weight: ${top.symbol} ${formatWeight(top.weight)}` : "Model weights";
  }
}

function renderPerformance() {
  const attribution = payload.risk_model?.attribution || {};
  const title = document.getElementById("homePerformance");
  const detail = document.getElementById("homePerformanceDetail");
  if (!title || !detail) return;
  const benchmarkReturn = horizonFor("3M") || horizonFor("YTD") || (payload.portfolio_benchmark?.horizon_returns || [])[0];
  if (attribution.actual_return_pct == null) {
    title.textContent = benchmarkReturn ? formatPct(benchmarkReturn.portfolio_return) : "n/a";
    detail.textContent = benchmarkReturn
      ? `${benchmarkReturn.label || benchmarkReturn.key || "Latest"} current-weight proxy`
      : "No return attribution in this snapshot.";
    return;
  }
  title.textContent = `${attribution.horizon_label || attribution.horizon || "Model"} ${formatPct(attribution.actual_return_pct)}`;
  detail.textContent = [
    attribution.factor_contribution_pct == null ? "" : `factor ${formatPct(attribution.factor_contribution_pct)}`,
    attribution.residual_contribution_pct == null ? "" : `residual ${formatPct(attribution.residual_contribution_pct)}`,
    "model-book attribution",
  ].filter(Boolean).join(" | ");
}

function renderTopTrade() {
  const trade = (payload.portfolio_benchmark?.action_queue || [])[0];
  const title = document.getElementById("homeTopTrade");
  const detail = document.getElementById("homeTopTradeDetail");
  if (!trade) {
    const target = sortedModelSymbols()[0];
    title.textContent = target ? `${target.symbol} ${formatWeight(target.weight)}` : "No target";
    detail.textContent = target ? "Largest model weight" : "No model weight in the current feed.";
    return;
  }
  title.textContent = trade.symbol || "Trade";
  detail.textContent = tradeLabel(trade);
}

function renderFreshness() {
  const builtAt = payload.site?.built_at || "";
  const status = payload.site?.stale_status || {};
  const builtDate = builtAt ? new Date(builtAt) : null;
  const fresh = builtDate && !status.is_stale_at_build;
  document.getElementById("homeFreshness").textContent = fresh ? "Fresh" : "Check run";
  document.getElementById("homeFreshnessDetail").textContent = builtDate
    ? `Built ${builtDate.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}`
    : "Missing build timestamp";
}

function renderTopWeights() {
  const rows = sortedModelSymbols().slice(0, 10);
  document.getElementById("homeTopWeights").innerHTML = rows.length
    ? rows.map((row) => weightBar(row.symbol, row.weight, row.bucket)).join("")
    : empty("No model portfolio weights available.");
}

function renderBucketMix() {
  const rows = sortedModelBuckets();
  document.getElementById("homeBucketMix").innerHTML = rows.length
    ? rows.map((row) => weightBar(homeBucketLabel(row.bucket), row.weight, row.bucket)).join("")
    : empty("No model thesis bucket weights available.");
}

function sortedSymbols() {
  return [...(payload?.portfolio?.by_symbol || [])].sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function sortedModelSymbols() {
  const rows = payload?.model_targets?.rows || payload?.research_alpha?.model_targets?.rows || [];
  return rows
    .filter((row) => Number(row.model_target_weight || 0) > 0.0005)
    .map((row) => ({ ...row, weight: Number(row.model_target_weight || 0) }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function sortedModelBuckets() {
  const buckets = new Map();
  sortedModelSymbols().forEach((row) => {
    const bucket = row.bucket || "unmapped";
    buckets.set(bucket, (buckets.get(bucket) || 0) + Number(row.weight || 0));
  });
  return [...buckets.entries()]
    .map(([bucket, weight]) => ({ bucket, weight }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function horizonFor(label) {
  const target = String(label || "").toLowerCase();
  return (payload?.portfolio_benchmark?.horizon_returns || []).find((row) => (
    String(row.label || "").toLowerCase() === target || String(row.key || "").toLowerCase() === target
  ));
}

function tradeLabel(trade) {
  const delta = Number(trade.recommended_delta_weight || 0);
  if (delta > 0) return `Add ${formatAbsWeight(delta)}`;
  if (delta < 0) return `Trim ${formatAbsWeight(delta)}`;
  return `Hold at ${formatWeight(trade.portfolio_weight)}`;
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

function barWidth(weight) {
  return Math.max(2, Math.min(100, Number(weight || 0) * 100));
}

function formatWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(Number(value) * 100)}%`;
}

function formatAbsWeight(value) {
  return formatWeight(Math.abs(Number(value || 0)));
}

function formatPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${Number(value) >= 0 ? "+" : ""}${number.format(Number(value))}%`;
}

function labelize(value) {
  return bucketDisplayLabel(value, payload);
}

function homeBucketLabel(value) {
  const full = bucketDisplayLabel(value, payload);
  const compact = {
    "AI Platforms & Hyperscalers": "Platforms",
    "AI Utilities & Power Generation": "Power",
    "AI Datacenter & Neocloud": "Datacenter",
    "Semis & AI Hardware": "Semis",
    "AI Software & Security": "Software",
  };
  return compact[full] || full.replace(/^AI\s+/i, "");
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
