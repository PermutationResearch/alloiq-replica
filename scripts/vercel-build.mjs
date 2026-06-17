import { access, mkdir, open, readdir, readFile, rename, stat } from "node:fs/promises";
import { dirname } from "node:path";

const required = [
  "public/index.html",
  "public/dashboard.html",
  "public/app.js",
  "public/styles.css",
  "public/data/brief.json",
  "public/data/latest.json",
];

for (const file of required) {
  await access(file);
}

const latest = JSON.parse(await readFile("public/data/latest.json", "utf8"));
const dataDir = "public/data";
const FLOW_PORTFOLIO_NAME = "Flow + Signals Portfolio";
const BEST_PERFORMING_NAME = "Best Performing";
const MAX_VIEW_CHUNK_BYTES = Number(process.env.THELMA_MAX_VIEW_CHUNK_BYTES || 2_000_000);
const REQUIRED_BLOCKS = [
  "portfolio",
  "portfolio_benchmark",
  "market_overview",
  "model_targets",
  "engine",
  "methodology",
];

async function atomicWriteText(path, text) {
  await mkdir(dirname(path), { recursive: true });
  const temp = `${path}.${process.pid}.${Date.now()}.tmp`;
  const fh = await open(temp, "w");
  try {
    await fh.writeFile(text);
    await fh.sync();
  } finally {
    await fh.close();
  }
  await rename(temp, path);
}

async function atomicWriteJson(path, payload) {
  await atomicWriteText(path, JSON.stringify(payload));
}

function assertFreshLatest(payload) {
  if (process.env.THELMA_ALLOW_STALE_BUILD === "1") return;
  const freshness = payload.freshness || {};
  const site = payload.site || {};
  const status = String(freshness.status || "").toLowerCase();
  if (status !== "ok") {
    throw new Error(`Refusing static build: freshness.status is ${status || "missing"}`);
  }
  const builtAt = site.built_at || freshness.built_at;
  if (!builtAt) throw new Error("Refusing static build: missing site.built_at");
  const maxAgeHours = Number(site.stale_status?.max_age_hours || 20);
  const built = new Date(builtAt);
  if (!Number.isFinite(built.getTime())) {
    throw new Error(`Refusing static build: invalid built_at ${builtAt}`);
  }
  const ageHours = (Date.now() - built.getTime()) / 3_600_000;
  if (ageHours > maxAgeHours) {
    throw new Error(`Refusing static build: latest.json is ${ageHours.toFixed(1)}h old (max ${maxAgeHours}h)`);
  }
  const missing = REQUIRED_BLOCKS.filter((key) => payload[key] === undefined || payload[key] === null);
  if (missing.length) {
    throw new Error(`Refusing static build: missing required blocks ${missing.join(", ")}`);
  }
}

assertFreshLatest(latest);

function collectSymbolContext(value, context = {}) {
  if (!value || typeof value !== "object") return;
  if (Array.isArray(value)) {
    for (const item of value) collectSymbolContext(item, context);
    return;
  }
  const symbol = typeof value.symbol === "string" ? value.symbol.toUpperCase() : "";
  if (symbol) {
    if (value.bucket && !context.buckets?.[symbol]) {
      context.buckets ??= {};
      context.buckets[symbol] = value.bucket;
    }
    for (const key of ["last_price", "proxy_fill_price", "price_per_share", "last", "price"]) {
      const price = Number(value[key]);
      if (Number.isFinite(price) && price > 0 && !context.prices?.[symbol]) {
        context.prices ??= {};
        context.prices[symbol] = price;
        break;
      }
    }
  }
  for (const child of Object.values(value)) collectSymbolContext(child, context);
}

function wholeShares(portion, price) {
  if (!Number.isFinite(price) || price <= 0 || Math.abs(portion) < 1e-6) return 0;
  const raw = portion / price;
  const whole = Math.floor(raw);
  return whole === 0 && raw >= 0.5 ? 1 : whole;
}

function flowAllocationRows(flowPositions, context, availableCash) {
  const rawWeights = new Map();
  for (const row of flowPositions) {
    const symbol = typeof row.symbol === "string" ? row.symbol.toUpperCase().trim() : "";
    const weight = Number(row.proposed_weight || 0);
    if (symbol && weight > 0) rawWeights.set(symbol, (rawWeights.get(symbol) || 0) + weight);
  }
  const total = Array.from(rawWeights.values()).reduce((sum, weight) => sum + weight, 0);
  if (total <= 0) return [];
  return Array.from(rawWeights.entries())
    .map(([symbol, rawWeight]) => {
      const weight = rawWeight / total;
      const price = Number(context.prices?.[symbol] || 0);
      const portion = weight * availableCash;
      const shares = wholeShares(portion, price);
      const costBasis = price > 0 ? shares * price : 0;
      return {
        symbol,
        bucket: context.buckets?.[symbol] || "unmapped",
        allocation_pct: Number((weight * 100).toFixed(2)),
        price: price > 0 ? Number(price.toFixed(2)) : null,
        portion_usd: Number(portion.toFixed(2)),
        shares,
        cost_basis: Number(costBasis.toFixed(2)),
      };
    })
    .sort((a, b) => b.allocation_pct - a.allocation_pct || a.symbol.localeCompare(b.symbol));
}

function fallbackRiskRows(rows) {
  return rows
    .map((row) => {
      const price = Number(row.price || 0);
      const portion = Number(row.portion_usd || 0);
      const rowShares = Number(row.shares || 0);
      if (price <= 0 || (rowShares <= 0 && portion <= 0)) return null;
      const shares = rowShares > 0 ? rowShares : portion / price;
      const stopLoss = price * 0.9;
      const priceTarget = price + (price - stopLoss) * 1.5;
      return {
        symbol: row.symbol,
        shares: rowShares >= 1 ? Math.trunc(rowShares) : Number(shares.toFixed(4)),
        allocation_pct: row.allocation_pct,
        cost_basis: row.cost_basis,
        price_target: Number(priceTarget.toFixed(2)),
        percent_to_target: Number(((priceTarget / price - 1) * 100).toFixed(2)),
        stop_loss: Number(stopLoss.toFixed(2)),
        percent_to_stop: Number(((stopLoss / price - 1) * 100).toFixed(2)),
        risk_to_target_usd: Number(((priceTarget - price) * shares).toFixed(2)),
        risk_to_stop_usd: Number(((stopLoss - price) * shares).toFixed(2)),
        reward_to_risk: 1.5,
        stop_source: "price_fallback",
      };
    })
    .filter(Boolean);
}

function enrichMarketOverviewWithFlow(payload) {
  const market = payload.market_overview;
  const flowPositions = payload.flow_signal_portfolio?.positions || [];
  if (!market || market.status !== "ok" || !flowPositions.length) return;
  if (market.strategies?.[FLOW_PORTFOLIO_NAME] && market.risk_by_strategy?.[FLOW_PORTFOLIO_NAME]) return;

  const context = {};
  collectSymbolContext(payload, context);
  const availableCash = Number(market.available_cash || 25000);
  const allocation = flowAllocationRows(flowPositions, context, availableCash);
  if (!allocation.length) return;

  const costBasis = allocation.reduce((sum, row) => sum + Number(row.cost_basis || 0), 0);
  market.strategies = {
    ...(market.strategies || {}),
    [FLOW_PORTFOLIO_NAME]: {
      name: FLOW_PORTFOLIO_NAME,
      allocation,
      cost_basis: Number(costBasis.toFixed(2)),
      remaining_cash: Number((availableCash - costBasis).toFixed(2)),
      position_count: allocation.filter((row) => row.shares && row.symbol !== "CASH").length,
    },
  };
  const names = (market.portfolio_names || []).filter((name) => name !== FLOW_PORTFOLIO_NAME);
  const bestIndex = names.indexOf(BEST_PERFORMING_NAME);
  if (bestIndex >= 0) names.splice(bestIndex, 0, FLOW_PORTFOLIO_NAME);
  else names.push(FLOW_PORTFOLIO_NAME);
  market.portfolio_names = names;
  market.risk_by_strategy = {
    ...(market.risk_by_strategy || {}),
    [FLOW_PORTFOLIO_NAME]: fallbackRiskRows(allocation),
  };
}

enrichMarketOverviewWithFlow(latest);

function pick(keys) {
  const out = {
    status: "ok",
    as_of: latest.as_of,
    session: latest.session,
    site: latest.site || {},
    freshness: latest.freshness || null,
    product: latest.product || {},
    thesis_buckets: latest.thesis_buckets || {},
  };
  for (const key of keys) {
    if (latest[key] !== undefined) out[key] = latest[key];
  }
  return out;
}

function slimManagerPosition(position) {
  return {
    symbol: position?.symbol,
    issuer: position?.issuer,
    fund_weight: position?.fund_weight,
    portfolio_weight: position?.portfolio_weight,
  };
}

function slimFocusManager(manager) {
  return {
    ...manager,
    positions: undefined,
    top_positions: (manager?.top_positions || []).slice(0, 5).map(slimManagerPosition),
  };
}

function slimFocusGroup(group) {
  return {
    ...group,
    managers: (group?.managers || []).map(slimFocusManager),
  };
}

function managerViewPayload() {
  const payload = pick(["manager_radar", "portfolio_benchmark"]);
  const radar = payload.manager_radar || {};
  payload.manager_radar = {
    ...radar,
    by_symbol: undefined,
    focus_managers: radar.focus_manager_groups
      ? undefined
      : (radar.focus_managers || []).map(slimFocusManager),
    focus_manager_groups: (radar.focus_manager_groups || []).map(slimFocusGroup),
  };
  return payload;
}

function slimRiskModel(block) {
  if (!block || typeof block !== "object") return block;
  const {
    symbols,
    factor_returns: factorReturns,
    provider_snapshots: providerSnapshots,
    ...rest
  } = block;
  void symbols;
  void factorReturns;
  void providerSnapshots;
  return rest;
}

function riskModelViewPayload() {
  const payload = pick(["risk_model", "model_targets", "portfolio_construction"]);
  payload.risk_model = slimRiskModel(payload.risk_model);
  return payload;
}

function slimRiskPayload(keys) {
  const payload = pick(keys);
  payload.risk_model = slimRiskModel(payload.risk_model);
  return payload;
}

async function existingChunk(name) {
  try {
    return JSON.parse(await readFile(`${dataDir}/${name}.json`, "utf8"));
  } catch {
    return null;
  }
}

const chunks = {
  "model-targets": pick(["model_targets"]),
  "risk-model": riskModelViewPayload(),
  "research-alpha": pick(["research_alpha"]),
  market: slimRiskPayload(["market_overview", "portfolio", "portfolio_benchmark", "risk_model", "macro", "carver"]),
  macro: pick(["macro", "carver", "market_overview"]),
  quant: pick(["quant"]),
  "commodity-cycle": pick(["commodity_cycle", "quant", "macro"]),
  engine: pick(["engine", "data_health", "audit", "methodology"]),
  audit: pick(["audit", "data_health", "engine"]),
  method: pick(["methodology", "engine", "data_health"]),
  managers: managerViewPayload(),
  insiders:
    latest.insider_trading !== undefined
      ? pick(["insider_trading", "transactions"])
      : (await existingChunk("insiders")) || pick(["insider_trading", "transactions"]),
  moves: slimRiskPayload(["portfolio_benchmark", "portfolio", "model_targets", "risk_model", "carver", "macro"]),
  calendar: pick(["calendars", "earnings_events", "weekly_research"]),
  earnings: pick(["earnings_events", "calendars", "news"]),
  research: pick(["weekly_research", "ideas", "news"]),
  news: pick(["news", "earnings_events"]),
};

await mkdir(dataDir, { recursive: true });
const manifest = {
  status: "ok",
  as_of: latest.as_of,
  built_at: latest.site?.built_at || null,
  freshness: latest.freshness || null,
  files: {
    brief: "/data/brief.json",
    latest: "/data/latest.json",
    flow: "/data/flow.json",
  },
  views: {},
};

for (const [name, payload] of Object.entries(chunks)) {
  const file = `${dataDir}/${name}.json`;
  await atomicWriteJson(file, payload);
  const info = await stat(file);
  if (info.size > MAX_VIEW_CHUNK_BYTES) {
    throw new Error(`${file} is ${info.size} bytes, above THELMA_MAX_VIEW_CHUNK_BYTES=${MAX_VIEW_CHUNK_BYTES}`);
  }
  manifest.views[name] = {
    href: `/data/${name}.json`,
    bytes: info.size,
    freshness: latest.freshness?.screens?.[name] || latest.freshness || null,
    warning: info.size > 750_000 ? "large_view_payload" : null,
  };
}

for (const [key, href] of Object.entries(manifest.files)) {
  const info = await stat(`public${href}`);
  manifest.files[key] = { href, bytes: info.size };
}

await atomicWriteJson(`${dataDir}/manifest.json`, manifest);

const cleanRouteAliases = {
  "public/trade-os/index.html": "public/dashboard.html",
  "public/fr/dashboard/index.html": "public/dashboard.html",
  "public/fr/trade-os/index.html": "public/dashboard.html",
  "public/portfolio/index.html": "public/portfolio.html",
  "public/model-targets/index.html": "public/dashboard.html",
  "public/risk-model/index.html": "public/dashboard.html",
  "public/ai-thesis-core/index.html": "public/ai-thesis-core.html",
};

for (const [target, source] of Object.entries(cleanRouteAliases)) {
  await mkdir(dirname(target), { recursive: true });
  await atomicWriteText(target, await readFile(source, "utf8"));
}

const publicFiles = await readdir("public");
if (!publicFiles.length) {
  throw new Error("public/ is empty");
}

console.log(
  `Static Vercel build ready: public/ (${Object.keys(chunks).length} view chunks, ${Object.keys(cleanRouteAliases).length} clean route aliases)`,
);
