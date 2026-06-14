const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

let payload = null;

init().catch((error) => {
  document.body.insertAdjacentHTML("afterbegin", `<p class="stale-banner">Symbol page failed to load: ${escapeHtml(error.message)}</p>`);
});

async function init() {
  payload = await loadSymbolPayload();
  render();
}

async function loadJson(path) {
  const response = await fetch(`${path}?ts=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function loadSymbolPayload() {
  const chunks = await Promise.all([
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
  const symbol = currentSymbol();
  const target = targetRow(symbol);
  const alpha = alphaRow(symbol);
  const action = actionRow(symbol);
  const portfolio = (payload.portfolio?.by_symbol || []).find((row) => row.symbol === symbol);
  if (!target && !alpha && !portfolio) {
    document.getElementById("symbolTitle").textContent = symbol || "Unknown Symbol";
    document.getElementById("symbolSubtitle").textContent = "No symbol-level row exists in this snapshot.";
    return;
  }
  const title = document.getElementById("symbolTitle");
  title.textContent = symbol;
  document.title = `${symbol} | THELMA`;
  document.getElementById("symbolDate").textContent = payload.as_of ? `Snapshot ${payload.as_of}` : "Latest snapshot";
  document.getElementById("symbolSubtitle").textContent = `${labelize(target?.bucket_label || alpha?.bucket_label || portfolio?.bucket || "portfolio")} · ${target?.recommendation_provenance?.model_version || "research snapshot"}`;
  renderPrimaryAction(action, target);
  renderKpis(target, alpha, portfolio);
  renderTargetRisk(target, action);
  renderStructure(target?.price_structure || alpha?.price_structure);
  renderFactorRisk(symbol);
  renderConstraints(target);
  renderThesis(alpha, target);
}

function currentSymbol() {
  const path = location.pathname.split("/").filter(Boolean);
  const fromPath = path[0] === "symbol" ? path[1] : "";
  const fromQuery = new URLSearchParams(location.search).get("symbol");
  return String(fromPath || fromQuery || "").toUpperCase();
}

function targetRow(symbol) {
  return (payload.model_targets?.rows || []).find((row) => row.symbol === symbol) || null;
}

function alphaRow(symbol) {
  const block = payload.research_alpha || {};
  return (block.deep_dives || {})[symbol] || (block.ranks || []).find((row) => row.symbol === symbol) || null;
}

function actionRow(symbol) {
  return (payload.portfolio_benchmark?.action_queue || []).find((row) => row.symbol === symbol) || null;
}

function renderPrimaryAction(action, target) {
  const delta = Number(action?.recommended_delta_weight || target?.recommended_delta_weight || 0);
  const label = delta > 0 ? "Add" : delta < 0 ? "Trim" : "Hold";
  document.getElementById("symbolPrimaryAction").innerHTML = `
    <span>${escapeHtml(label)}</span>
    <strong class="${delta > 0 ? "positive" : delta < 0 ? "negative" : ""}">${escapeHtml(delta ? formatAbsWeight(delta) : "No active resize")}</strong>
    <small>${escapeHtml(action?.action || target?.investor_risk?.why_not_larger || "No active action in this snapshot.")}</small>
  `;
}

function renderKpis(target, alpha, portfolio) {
  const risk = target?.investor_risk || {};
  const items = [
    ["Current", formatWeight(target?.current_weight ?? portfolio?.weight)],
    ["Target", formatWeight(target?.model_target_weight)],
    ["Expected Return", formatPct(target?.expected_return_pct ?? alpha?.risk_adjusted_return_pct)],
    ["Severity", labelize(target?.constraint_severity || "none")],
    ["Floor Impact", risk.portfolio_impact_to_floor_pct == null ? "n/a" : formatPp(risk.portfolio_impact_to_floor_pct)],
    ["Max Add", formatWeight(risk.max_add_weight)],
  ];
  document.getElementById("symbolKpis").innerHTML = items.map(([label, value]) => `
    <article class="kpi">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
      <small>${escapeHtml(payload.as_of || "latest")}</small>
    </article>
  `).join("");
}

function renderTargetRisk(target, action) {
  const risk = target?.investor_risk || {};
  const prov = target?.recommendation_provenance || {};
  document.getElementById("symbolTargetRisk").innerHTML = `
    <div class="symbol-stat-grid">
      ${stat("Current", formatWeight(target?.current_weight))}
      ${stat("Model target", formatWeight(target?.model_target_weight))}
      ${stat("Max allowed", formatWeight(target?.max_allowed_weight))}
      ${stat("Downside to floor", risk.downside_to_floor_pct == null ? "n/a" : formatPct(risk.downside_to_floor_pct))}
      ${stat("Portfolio impact", risk.portfolio_impact_to_floor_pct == null ? "n/a" : formatPp(risk.portfolio_impact_to_floor_pct))}
      ${stat("Confidence", prov.confidence_score != null ? `${prov.confidence_score}/100` : action?.confidence ? `${action.confidence}/100` : "n/a")}
    </div>
    <p class="symbol-note">${escapeHtml(risk.why_not_larger || "No target risk note available.")}</p>
  `;
}

function renderStructure(structure) {
  const target = document.getElementById("symbolStructure");
  if (!structure || structure.status !== "ok") {
    target.innerHTML = `<div class="empty">Floor/ceiling structure is unavailable for this symbol.</div>`;
    return;
  }
  target.innerHTML = `
    <div class="symbol-structure-card">
      <strong>${escapeHtml(floorCeilingCompact(structure))}</strong>
      <p>${escapeHtml(structure.detail || "")} Material distance ${escapeHtml(formatPlainPct(structure.material_distance_pct))}.</p>
      ${floorCeilingSparkline(structure)}
    </div>
  `;
}

function renderConstraints(target) {
  const constraints = target?.constraint_details || [];
  document.getElementById("symbolConstraints").innerHTML = constraints.length
    ? constraints.map((item) => `
      <article class="symbol-constraint constraint-${escapeAttribute(item.severity || "informational")}">
        <strong>${escapeHtml(item.severity_label || labelize(item.severity))}: ${escapeHtml(item.label)}</strong>
        <p>${escapeHtml(item.trigger || item.description || "")}</p>
      </article>
    `).join("")
    : `<div class="empty">No active constraints.</div>`;
}

function renderFactorRisk(symbol) {
  const target = document.getElementById("symbolFactorRisk");
  if (!target) return;
  const riskModel = payload.risk_model || {};
  const row = (riskModel.symbols || []).find((item) => item.symbol === symbol);
  if (!row) {
    target.innerHTML = `<div class="empty">No factor-risk row exists for this symbol.</div>`;
    return;
  }
  const micro = row.microstructure || {};
  target.innerHTML = `
    <div class="symbol-factor-grid">
      <div>
        <span>Raw beta</span>
        <strong>${escapeHtml(row.raw_beta == null ? "n/a" : number.format(row.raw_beta))}</strong>
      </div>
      <div>
        <span>Predicted</span>
        <strong>${escapeHtml(row.predicted_return_pct == null ? "n/a" : formatPct(row.predicted_return_pct))}</strong>
      </div>
      <div>
        <span>Residual</span>
        <strong class="${Number(row.residual_return_pct || 0) >= 0 ? "positive" : "negative"}">${escapeHtml(row.residual_return_pct == null ? "n/a" : formatPct(row.residual_return_pct))}</strong>
      </div>
      <div>
        <span>Liquidity</span>
        <strong>${escapeHtml(labelize(micro.liquidity_tier || "unknown"))}</strong>
      </div>
    </div>
    <p class="symbol-note">${escapeHtml(row.hidden_factor_warning || "No hidden factor warning available.")}</p>
    <div class="symbol-factor-list">
      ${(row.top_factor_exposures || []).map((factor) => `
        <span>${escapeHtml(factor.label)} <strong>${escapeHtml(number.format(factor.exposure || 0))}</strong></span>
      `).join("")}
    </div>
    <p class="symbol-note">${escapeHtml(micro.warning || "No microstructure note available.")}</p>
  `;
}

function renderThesis(alpha, target) {
  const prov = target?.recommendation_provenance || {};
  const changed = prov.changed_since_last_run || {};
  const flow = target?.flow_context || {};
  document.getElementById("symbolThesis").innerHTML = `
    <div class="symbol-copy-stack">
      <p><strong>Thesis:</strong> ${escapeHtml(alpha?.company_thesis || "No thesis in this snapshot.")}</p>
      <p><strong>Why now:</strong> ${escapeHtml(alpha?.company_reason || "No company reason in this snapshot.")}</p>
      <p><strong>Falsifier:</strong> ${escapeHtml(alpha?.falsifier || "No falsifier in this snapshot.")}</p>
      <p><strong>Provenance:</strong> ${escapeHtml(provenanceSummary(prov))}</p>
      ${flow.flow_signal ? `<p><strong>Flow:</strong> ${escapeHtml(flow.flow_signal)} · ${escapeHtml(flow.flow_impact_label || "flow context available")}</p>` : ""}
      ${changed.status ? `<p><strong>Changed since last run:</strong> ${escapeHtml(labelize(changed.status))}. ${escapeHtml(changed.detail || "")}</p>` : ""}
    </div>
  `;
}

function stat(label, value) {
  return `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function provenanceSummary(prov = {}) {
  const parts = [];
  if (prov.confidence_score != null) parts.push(`confidence ${prov.confidence_score}/100`);
  if (prov.sources?.length) parts.push(`sources ${prov.sources.map(labelize).join(" · ")}`);
  if (prov.source_freshness) parts.push(`freshness ${labelize(prov.source_freshness)}`);
  if (prov.price_coverage) parts.push(`price ${labelize(prov.price_coverage)}`);
  if (prov.model_version) parts.push(prov.model_version);
  return parts.join(" · ") || "n/a";
}

function floorCeilingCompact(structure = {}) {
  const close = Number(structure.last_close);
  const level = structure.regime === "bull" ? Number(structure.floor) : Number(structure.ceiling);
  const levelText = structure.regime === "bull" ? `Floor ${formatMaybeMoney(structure.floor)}` : `Ceiling ${formatMaybeMoney(structure.ceiling)}`;
  if (!close || !level || Number.isNaN(close) || Number.isNaN(level)) return `${labelize(structure.regime)} · ${levelText}`;
  const distance = ((close / level) - 1) * 100;
  const direction = structure.regime === "bull" ? "above floor" : "vs ceiling";
  return `${labelize(structure.regime)} · ${levelText} · ${formatPct(distance)} ${direction}`;
}

function floorCeilingSparkline(structure = {}) {
  const swings = structure.recent_swings || [];
  if (swings.length < 2) return "";
  const width = 360;
  const height = 90;
  const prices = swings.map((row) => Number(row.price)).filter((price) => !Number.isNaN(price));
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const span = Math.max(0.01, max - min);
  const points = swings.map((row, index) => {
    const x = swings.length === 1 ? width / 2 : 12 + (index / (swings.length - 1)) * (width - 24);
    const y = 10 + (1 - ((Number(row.price) - min) / span)) * (height - 20);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  return `<svg class="symbol-spark" viewBox="0 0 ${width} ${height}" role="img" aria-label="Recent floor and ceiling swing path"><polyline points="${points}"></polyline></svg>`;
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

function labelize(value = "") {
  return String(value || "")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function escapeAttribute(value) {
  return escapeHtml(value).replaceAll("`", "&#096;");
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
