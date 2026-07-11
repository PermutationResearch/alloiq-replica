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

async function readJsonFromFirstAvailable(paths) {
  const misses = [];
  for (const path of paths) {
    try {
      return JSON.parse(await readFile(path, "utf8"));
    } catch (error) {
      if (error?.code !== "ENOENT") throw error;
      misses.push(path);
    }
  }
  throw new Error(`Missing required JSON file. Tried: ${misses.join(", ")}`);
}

async function optionalArtifactStatus(file, href, schema = null) {
  try {
    const info = await stat(file);
    let payload = null;
    try {
      payload = JSON.parse(await readFile(file, "utf8"));
    } catch {
      payload = null;
    }
    return {
      href,
      bytes: info.size,
      status: artifactPayloadStatus(payload),
      as_of: payload?.as_of || payload?.freshness?.as_of || null,
      built_at: payload?.built_at || payload?.site?.built_at || payload?.freshness?.built_at || null,
      schema,
    };
  } catch (error) {
    if (error?.code === "ENOENT") return null;
    throw error;
  }
}

function artifactPayloadStatus(payload) {
  if (!payload || typeof payload !== "object") return "failed";
  const primaryStatuses = [
    payload.status,
    payload.quant?.status,
    payload.portfolio_ii?.status,
    payload.carver?.status,
    payload.institutional_flow?.status,
    payload.flow_signal_portfolio?.status,
  ].filter(Boolean).map((value) => String(value).toLowerCase());
  const statuses = primaryStatuses.length
    ? primaryStatuses
    : [payload.freshness?.status].filter(Boolean).map((value) => String(value).toLowerCase());
  if (statuses.some((status) => ["failed", "error", "missing"].includes(status))) return "failed";
  if (statuses.some((status) => ["partial", "stale", "blocked", "limited", "attention"].includes(status))) return "partial";
  return statuses.length ? "ok" : "ok";
}

function schemaForArtifactName(name) {
  if (name === "latest") return "latest";
  if (name === "quant" || name === "demo-pro-quant") return "quant";
  if (name === "managers" || name === "demo-pro-managers") return "manager_radar";
  if (name === "flow" || name === "demo-pro-flow") return "flow";
  if (name === "market" || name === "macro" || name === "moves") return "carver";
  return null;
}

let latest = await readJsonFromFirstAvailable(["data/latest.json", "public/data/latest.json"]);
const dataDir = "public/data";
const FLOW_PORTFOLIO_NAME = "Flow + Signals Portfolio";
const CURRENT_PORTFOLIO_NAME = "Geoffrey Woo Portfolio";
const PORTFOLIO_II_NAME = "Portfolio II";
const BEST_PERFORMING_NAME = "Best Performing";
const MAX_VIEW_CHUNK_BYTES = Number(process.env.THELMA_MAX_VIEW_CHUNK_BYTES || 5_000_000);
const ACCESS_TIER = (process.env.THELMA_PUBLIC_ACCESS_TIER || "free").toLowerCase();
const PAID_ACCESS_TIERS = new Set(["pro", "internal"]);
const HAS_PAID_ACCESS = PAID_ACCESS_TIERS.has(ACCESS_TIER);
const PREMIUM_FEATURES = {
  flow: {
    key: "flow",
    label: "Flow Intelligence",
    tier: "pro",
    teaser: "FINRA TRF/DPI flow dashboard, buy/sell pressure, and thematic off-exchange signals.",
  },
  flowPortfolio: {
    key: "flow-portfolio",
    label: "Flow Portfolio",
    tier: "pro",
    teaser: "Flow-built allocation, pressure horizons, and comparison versus the current book.",
  },
  managers: {
    key: "managers",
    label: "13F Manager Radar",
    tier: "pro",
    teaser: "Full manager filing status, focus-manager holdings, consensus ownership, and 13F filing calendar.",
  },
  earnings: {
    key: "earnings",
    label: "Earnings Intelligence",
    tier: "pro",
    teaser: "Upcoming earnings markers, filing-derived events, and analysis context for portfolio names.",
  },
  quant: {
    key: "quant",
    label: "Quant Analysis",
    tier: "pro",
    teaser: "Portfolio factor quality, residual return diagnostics, and quantitative signal attribution.",
  },
  commodityCycle: {
    key: "commodity-cycle",
    label: "Commodity Cycle",
    tier: "pro",
    teaser: "Commodity cycle regime, energy/materials screens, and macro-linked portfolio timing context.",
  },
};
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
  if (status === "partial") {
    console.warn("WARNING: latest.json freshness.status is partial — publishing loaded data with verification warnings.");
  } else if (status !== "ok") {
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
    console.warn(`WARNING: latest.json is ${ageHours.toFixed(1)}h old (max ${maxAgeHours}h) — proceeding anyway`);
  }
  const missing = REQUIRED_BLOCKS.filter((key) => payload[key] === undefined || payload[key] === null);
  if (missing.length) {
    throw new Error(`Refusing static build: missing required blocks ${missing.join(", ")}`);
  }
}

assertFreshLatest(latest);

function finiteNumber(...values) {
  for (const value of values) {
    if (value === null || value === undefined || value === "") continue;
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function riskReturnIndex(payload) {
  const rows = payload?.risk_model?.symbols || [];
  return new Map(
    rows
      .filter((row) => row?.symbol)
      .map((row) => [
        String(row.symbol).toUpperCase(),
        finiteNumber(row.five_day_pct, row.returns?.["5d"], row.price_returns?.["5d"]),
      ]),
  );
}

function backfillFiveDayReturns(payload) {
  const returnsBySymbol = riskReturnIndex(payload);
  const modelTargets = payload?.model_targets?.rows || payload?.research_alpha?.model_targets?.rows || [];
  const targetBySymbol = new Map(modelTargets.map((row) => [String(row.symbol || "").toUpperCase(), row]));

  function resolve(row) {
    if (!row?.symbol) return null;
    const sym = String(row.symbol).toUpperCase();
    const target = targetBySymbol.get(sym) || {};
    const riskValue = returnsBySymbol.get(sym);
    return finiteNumber(
      row.five_day_pct,
      row.returns?.["5d"],
      row.price_returns?.["5d"],
      target.five_day_pct,
      target.returns?.["5d"],
      target.price_returns?.["5d"],
      riskValue,
    );
  }

  for (const collection of [
    modelTargets,
    payload?.portfolio_benchmark?.action_queue || [],
    payload?.recommended_moves || [],
    payload?.portfolio_benchmark?.study_queue || [],
    payload?.portfolio_benchmark?.exposure_gaps || [],
  ]) {
    for (const row of collection) {
      const value = resolve(row);
      if (value !== null) row.five_day_pct = Number(value.toFixed(4));
    }
  }
}

backfillFiveDayReturns(latest);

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

function portfolioIIAllocationRows(holdings, context, availableCash) {
  const rawRows = [];
  for (const row of holdings) {
    const symbol = typeof row.symbol === "string" ? row.symbol.toUpperCase().trim() : "";
    const weight = Number(row.weight || row.Portfolio_II_Weight || row.proposed_weight || 0);
    if (!symbol || weight <= 0) continue;
    rawRows.push({ ...row, symbol, weight });
  }
  const total = rawRows.reduce((sum, row) => sum + row.weight, 0);
  if (total <= 0) return [];
  return rawRows
    .map((row) => {
      const weight = row.weight / total;
      const price = Number(context.prices?.[row.symbol] || row.price || row.last_price || 0);
      const portion = weight * availableCash;
      const shares = wholeShares(portion, price);
      const costBasis = price > 0 ? shares * price : 0;
      return {
        symbol: row.symbol,
        name: row.name || row.Name || "",
        bucket: context.buckets?.[row.symbol] || row.bucket || row.sector || "unmapped",
        allocation_pct: Number((weight * 100).toFixed(2)),
        price: price > 0 ? Number(price.toFixed(2)) : null,
        portion_usd: Number(portion.toFixed(2)),
        shares,
        cost_basis: Number(costBasis.toFixed(2)),
        portfolio_ii_rank: row.rank ?? row.Portfolio_II_Rank ?? null,
        portfolio_ii_score: row.score ?? row.Portfolio_II_Score ?? null,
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
  addFlowProxyBacktest(market, flowPositions);
}

function enrichMarketOverviewWithPortfolioII(payload) {
  const market = payload.market_overview;
  const holdings = payload.quant?.portfolio_ii?.holdings || [];
  if (!market || market.status !== "ok" || !holdings.length) return;
  if (market.strategies?.[PORTFOLIO_II_NAME] && market.risk_by_strategy?.[PORTFOLIO_II_NAME]) return;

  const context = {};
  collectSymbolContext(market, context);
  for (const row of holdings) {
    const symbol = typeof row.symbol === "string" ? row.symbol.toUpperCase().trim() : "";
    if (!symbol) continue;
    context.buckets ??= {};
    context.buckets[symbol] ||= row.bucket || row.sector || "unmapped";
  }
  const availableCash = Number(market.available_cash || 25000);
  const allocation = portfolioIIAllocationRows(holdings, context, availableCash);
  if (!allocation.length) return;

  const costBasis = allocation.reduce((sum, row) => sum + Number(row.cost_basis || 0), 0);
  market.strategies = {
    ...(market.strategies || {}),
    [PORTFOLIO_II_NAME]: {
      name: PORTFOLIO_II_NAME,
      allocation,
      cost_basis: Number(costBasis.toFixed(2)),
      remaining_cash: Number((availableCash - costBasis).toFixed(2)),
      position_count: allocation.length,
      source: "quant.portfolio_ii.holdings",
      method: payload.quant?.portfolio_ii?.method || null,
    },
  };

  const names = (market.portfolio_names || []).filter((name) => name !== PORTFOLIO_II_NAME);
  const currentIndex = names.indexOf(CURRENT_PORTFOLIO_NAME);
  const flowIndex = names.indexOf(FLOW_PORTFOLIO_NAME);
  const insertIndex = currentIndex >= 0 ? currentIndex + 1 : flowIndex >= 0 ? flowIndex : names.indexOf(BEST_PERFORMING_NAME);
  if (insertIndex >= 0) names.splice(insertIndex, 0, PORTFOLIO_II_NAME);
  else names.push(PORTFOLIO_II_NAME);
  market.portfolio_names = names;
  market.risk_by_strategy = {
    ...(market.risk_by_strategy || {}),
    [PORTFOLIO_II_NAME]: fallbackRiskRows(allocation),
  };
  addPortfolioIIProxyBacktest(market, holdings);
}

enrichMarketOverviewWithFlow(latest);

function addFlowProxyBacktest(market, flowPositions) {
  const backtest = market?.backtest;
  if (!backtest || !Array.isArray(flowPositions) || !flowPositions.length) return;
  const summary = Array.isArray(backtest.summary) ? [...backtest.summary] : [];
  if (summary.some((row) => row?.strategy === FLOW_PORTFOLIO_NAME)) return;
  let totalReturnPct = flowPositions.reduce((sum, row) => sum + Number(row.return_contribution_3m || 0), 0);
  if (!Number.isFinite(totalReturnPct) || Math.abs(totalReturnPct) < 0.0001) {
    totalReturnPct = flowPositions.reduce(
      (sum, row) => sum + Number(row.proposed_weight || row.score_weight || 0) * Number(row.return_3m || 0),
      0,
    );
  }
  if (!Number.isFinite(totalReturnPct) || Math.abs(totalReturnPct) < 0.0001) return;
  const finalValue = 1 + totalReturnPct / 100;
  const periodMonths = Number(backtest.period_months || 6) || 6;
  const cagrPct = finalValue > 0 ? (Math.pow(finalValue, 12 / periodMonths) - 1) * 100 : totalReturnPct;
  summary.push({
    strategy: FLOW_PORTFOLIO_NAME,
    total_return_pct: Number(totalReturnPct.toFixed(2)),
    cagr_pct: Number(cagrPct.toFixed(2)),
    volatility_pct: null,
    sharpe_ratio: null,
    max_drawdown_pct: null,
    final_value: Number(finalValue.toFixed(4)),
    proxy_horizon: "3m",
    proxy_source: "flow_signal_portfolio.positions",
  });
  summary.sort((a, b) => Number(b.sharpe_ratio || -Infinity) - Number(a.sharpe_ratio || -Infinity));
  backtest.summary = summary;
  market.notes = [
    ...(market.notes || []),
    "Flow + Signals Portfolio is included from the latest healthy flow sleeve; when full 6-month backtest history is unavailable, the table shows the sleeve's 3-month weighted return proxy without drawing a fake chart line.",
  ];
}

function addPortfolioIIProxyBacktest(market, holdings) {
  const backtest = market?.backtest;
  if (!backtest || !Array.isArray(holdings) || !holdings.length) return;
  const summary = Array.isArray(backtest.summary) ? [...backtest.summary] : [];
  if (summary.some((row) => row?.strategy === PORTFOLIO_II_NAME)) return;
  const weightSum = holdings.reduce((sum, row) => sum + Math.max(0, Number(row.weight || 0)), 0);
  if (weightSum <= 0) return;
  const totalReturnPct = holdings.reduce((sum, row) => {
    const weight = Math.max(0, Number(row.weight || 0)) / weightSum;
    return sum + weight * Number(row.return_63d || 0);
  }, 0);
  if (!Number.isFinite(totalReturnPct) || Math.abs(totalReturnPct) < 0.0001) return;
  const finalValue = 1 + totalReturnPct / 100;
  const periodMonths = 3;
  const cagrPct = finalValue > 0 ? (Math.pow(finalValue, 12 / periodMonths) - 1) * 100 : totalReturnPct;
  summary.push({
    strategy: PORTFOLIO_II_NAME,
    total_return_pct: Number(totalReturnPct.toFixed(2)),
    cagr_pct: Number(cagrPct.toFixed(2)),
    volatility_pct: null,
    sharpe_ratio: null,
    max_drawdown_pct: null,
    final_value: Number(finalValue.toFixed(4)),
    proxy_horizon: "63d",
    proxy_source: "quant.portfolio_ii.holdings",
  });
  summary.sort((a, b) => Number(b.sharpe_ratio || -Infinity) - Number(a.sharpe_ratio || -Infinity));
  backtest.summary = summary;
  market.notes = [
    ...(market.notes || []),
    "Portfolio II is included from the latest quant holdings; when full 6-month backtest history is unavailable, the table shows its 63-day weighted return proxy without drawing a fake chart line.",
  ];
}

function restoreExistingFlowBacktest(market, fallbackMarket) {
  const flowSeries = fallbackMarket?.backtest?.series?.[FLOW_PORTFOLIO_NAME];
  const flowSummary = (fallbackMarket?.backtest?.summary || []).find((row) => row?.strategy === FLOW_PORTFOLIO_NAME);
  if (!market?.backtest || !Array.isArray(flowSeries) || flowSeries.length < 2) return;
  market.backtest.series = {
    ...(market.backtest.series || {}),
    [FLOW_PORTFOLIO_NAME]: flowSeries,
  };
  if (flowSummary && !(market.backtest.summary || []).some((row) => row?.strategy === FLOW_PORTFOLIO_NAME && !row.proxy_horizon)) {
    market.backtest.summary = [
      ...(market.backtest.summary || []).filter((row) => row?.strategy !== FLOW_PORTFOLIO_NAME),
      flowSummary,
    ].sort((a, b) => Number(b.sharpe_ratio || -Infinity) - Number(a.sharpe_ratio || -Infinity));
  }
}

function cloneJson(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

function lockedFeature(feature, meta = {}) {
  return {
    status: "locked",
    access_tier: ACCESS_TIER,
    required_tier: feature.tier,
    feature: feature.key,
    label: feature.label,
    teaser: feature.teaser,
    ...meta,
  };
}

function stripFlowStrategy(market) {
  if (!market || typeof market !== "object") return market;
  const out = scrubFlowStrategyRows(cloneJson(market));
  if (out.strategies) delete out.strategies[FLOW_PORTFOLIO_NAME];
  if (out.risk_by_strategy) delete out.risk_by_strategy[FLOW_PORTFOLIO_NAME];
  if (Array.isArray(out.portfolio_names)) {
    out.portfolio_names = out.portfolio_names.filter((name) => name !== FLOW_PORTFOLIO_NAME);
  }
  if (out.highlighted_strategy === FLOW_PORTFOLIO_NAME) {
    out.highlighted_strategy = out.portfolio_names?.[0] || BEST_PERFORMING_NAME;
  }
  return out;
}

function scrubFlowStrategyRows(value) {
  if (Array.isArray(value)) {
    return value
      .filter((item) => item?.name !== FLOW_PORTFOLIO_NAME && item?.strategy !== FLOW_PORTFOLIO_NAME)
      .map(scrubFlowStrategyRows);
  }
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.entries(value)
      .filter(([key, row]) => (
        key !== FLOW_PORTFOLIO_NAME
        && row?.name !== FLOW_PORTFOLIO_NAME
        && row?.strategy !== FLOW_PORTFOLIO_NAME
      ))
      .map(([key, row]) => [key, scrubFlowStrategyRows(row)])
  );
}

function publicMarketOverview() {
  return latest.market_overview;
}

function flowTeaserPayload() {
  if (HAS_PAID_ACCESS) return pick(["institutional_flow", "flow_signal_portfolio"]);
  const flow = latest.institutional_flow || {};
  const portfolio = latest.flow_signal_portfolio || {};
  return {
    ...pick([]),
    access: {
      tier: ACCESS_TIER,
      premium_features: [PREMIUM_FEATURES.flow, PREMIUM_FEATURES.flowPortfolio],
    },
    institutional_flow: lockedFeature(PREMIUM_FEATURES.flow, {
      as_of: flow.as_of || latest.as_of,
      period_start: flow.period_start,
      period_end: flow.period_end,
      period_days: flow.period_days,
    }),
    flow_signal_portfolio: lockedFeature(PREMIUM_FEATURES.flowPortfolio, {
      as_of: portfolio.as_of || latest.as_of,
      candidate_count: portfolio.candidate_count,
      position_count: portfolio.position_count,
      selection_note: portfolio.selection_note,
    }),
  };
}

function managersTeaserPayload() {
  if (HAS_PAID_ACCESS) return managerViewPayload();
  const radar = latest.manager_radar || {};
  const filings = latest.calendars?.filings_13f || {};
  return {
    ...pick(["portfolio_benchmark"]),
    manager_radar: lockedFeature(PREMIUM_FEATURES.managers, {
      manager_count: radar.manager_count,
      stored_latest_count: radar.stored_latest_count,
      consensus_preview_count: (radar.top_consensus || []).length,
    }),
    calendars: {
      filings_13f: lockedFeature(PREMIUM_FEATURES.managers, {
        manager_count: filings.manager_count,
        filed_count: filings.filed_count,
        next_deadline: filings.next_deadline,
      }),
    },
  };
}

function earningsTeaserPayload() {
  if (HAS_PAID_ACCESS) return pick(["earnings_events", "calendars", "news"]);
  const events = latest.earnings_events || [];
  return {
    ...pick(["news"]),
    earnings_events: lockedFeature(PREMIUM_FEATURES.earnings, {
      event_count: events.length,
      next_event_date: events[0]?.event_date || null,
      next_symbol: events[0]?.symbol || null,
    }),
    calendars: {
      earnings: lockedFeature(PREMIUM_FEATURES.earnings, {
        event_count: latest.calendars?.earnings?.length || events.length,
      }),
    },
  };
}

function quantTeaserPayload() {
  if (HAS_PAID_ACCESS) return pick(["quant"]);
  const factors = latest.quant?.factor_quality || latest.quant?.factors || [];
  return {
    ...pick([]),
    quant: lockedFeature(PREMIUM_FEATURES.quant, {
      factor_count: Array.isArray(factors) ? factors.length : 0,
      has_risk_model: Boolean(latest.risk_model),
      has_carver_context: Boolean(latest.carver),
    }),
  };
}

function commodityCycleTeaserPayload() {
  if (HAS_PAID_ACCESS) return pick(["commodity_cycle", "quant", "macro"]);
  const cycle = latest.commodity_cycle || {};
  return {
    ...pick([]),
    commodity_cycle: lockedFeature(PREMIUM_FEATURES.commodityCycle, {
      regime: cycle.regime || cycle.current_regime || null,
      screen_count: Array.isArray(cycle.screens) ? cycle.screens.length : 0,
      has_macro_context: Boolean(latest.macro),
    }),
  };
}

function publicLatestPayload() {
  if (HAS_PAID_ACCESS) return latest;
  const payload = cloneJson(latest);
  delete payload.institutional_flow;
  delete payload.flow_signal_portfolio;
  delete payload.manager_radar;
  delete payload.earnings_events;
  delete payload.quant;
  delete payload.commodity_cycle;
  delete payload.carver;
  if (payload.calendars) {
    delete payload.calendars.earnings;
    delete payload.calendars.filings_13f;
  }
  payload.market_overview = cloneJson(payload.market_overview);
  payload.access = {
    tier: ACCESS_TIER,
    premium_features: Object.values(PREMIUM_FEATURES),
  };
  return payload;
}

function demoProPayload(keys) {
  const payload = pick([
    "site",
    "freshness",
    "product",
    "thesis_buckets",
    ...keys,
  ]);
  payload.status = "ok";
  payload.access = {
    tier: "pro",
    demo: true,
    premium_features: Object.values(PREMIUM_FEATURES),
  };
  return payload;
}

function assertDemoProPayload(name, payload, requiredChecks) {
  const missing = requiredChecks
    .filter(([label, check]) => !check(payload))
    .map(([label]) => label);
  if (missing.length) {
    throw new Error(`${name} is missing required demo Pro data: ${missing.join(", ")}`);
  }
}

function slimDemoFlowBlock(block, portfolio) {
  if (!block) return block;
  const flow = cloneJson(block);
  const keepSymbols = new Set();
  const addSymbol = (row) => {
    const symbol = row?.symbol || row?.ticker;
    if (symbol) keepSymbols.add(String(symbol).toUpperCase());
  };
  [
    ...(flow.watchlist?.most_bought || []),
    ...(flow.watchlist?.most_sold || []),
    ...(flow.market_wide?.most_bought || []),
    ...(flow.market_wide?.most_sold || []),
    ...(flow.market_wide?.top_dpi || []),
    ...(flow.market_wide?.top_avg_buy_ratio || []),
    ...(portfolio?.positions || []),
  ].forEach(addSymbol);
  const slimBySymbol = (rows) => {
    if (!rows || typeof rows !== "object") return rows;
    const entries = Object.entries(rows);
    return Object.fromEntries(entries.filter(([symbol]) => keepSymbols.has(String(symbol).toUpperCase())).slice(0, 220));
  };
  flow.by_symbol = slimBySymbol(flow.by_symbol);
  if (flow.watchlist?.by_symbol) {
    flow.watchlist.by_symbol = slimBySymbol(flow.watchlist.by_symbol);
  }
  return flow;
}

function hasUsableDemoFlow(payload) {
  return Boolean(
    payload?.institutional_flow?.status === "ok"
      && Array.isArray(payload.institutional_flow?.market_wide?.most_bought)
      && payload.institutional_flow.market_wide.most_bought.length > 0
      && Array.isArray(payload.institutional_flow?.market_wide?.most_sold)
      && payload.institutional_flow.market_wide.most_sold.length > 0
      && Array.isArray(payload.flow_signal_portfolio?.positions)
      && payload.flow_signal_portfolio.positions.length > 0,
  );
}

function hasUsableDemoEarnings(payload) {
  return Array.isArray(payload?.earnings_events) && payload.earnings_events.length > 0;
}

function isLockedFeature(block) {
  return Boolean(block && typeof block === "object" && block.status === "locked");
}

function hasUsableDemoManagers(payload) {
  const radar = payload?.manager_radar;
  return Boolean(
    radar
      && !isLockedFeature(radar)
      && (
        (Array.isArray(radar.focus_manager_groups) && radar.focus_manager_groups.length > 0)
        || (Array.isArray(radar.focus_managers) && radar.focus_managers.length > 0)
      )
      && Array.isArray(radar.manager_status)
      && radar.manager_status.length > 0,
  );
}

function hasOkBlock(payload, key) {
  return Boolean(payload?.[key] && String(payload[key]?.status || "ok").toLowerCase() === "ok");
}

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
    const value = latest[key] !== undefined ? latest[key] : latest.payload?.[key];
    if (value !== undefined) out[key] = value;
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

function slimManagerRadar(radar = {}) {
  return {
    ...radar,
    by_symbol: undefined,
    focus_managers: radar.focus_manager_groups
      ? undefined
      : (radar.focus_managers || []).map(slimFocusManager),
    focus_manager_groups: (radar.focus_manager_groups || []).map(slimFocusGroup),
  };
}

function managerViewPayload() {
  const payload = pick(["manager_radar", "portfolio_benchmark"]);
  payload.manager_radar = slimManagerRadar(payload.manager_radar || {});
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

async function latestHealthyLanePayload(lane, isUsable) {
  try {
    const dir = `data/artifacts/${lane}`;
    const files = (await readdir(dir))
      .filter((file) => file.endsWith(".json") && file !== "latest.json")
      .sort()
      .reverse();
    for (const file of files) {
      const artifact = JSON.parse(await readFile(`${dir}/${file}`, "utf8"));
      const payload = artifact?.payload || {};
      if (artifact?.status === "ok" && (!isUsable || isUsable(payload))) return payload;
    }
  } catch {
    return null;
  }
  return null;
}

function hasUsableResearchAlpha(payload) {
  return Boolean(
    Array.isArray(payload?.research_alpha?.ranks)
      && payload.research_alpha.ranks.length > 0
      && Array.isArray(payload?.model_targets?.rows)
      && payload.model_targets.rows.length > 0,
  );
}

const researchAlphaArtifact = await latestHealthyLanePayload("research_alpha", hasUsableResearchAlpha);
const existingResearchAlphaChunk = await existingChunk("research-alpha");
const existingModelTargetsChunk = await existingChunk("model-targets");
const researchAlphaChunkFallback =
  existingResearchAlphaChunk || existingModelTargetsChunk
    ? {
        ...existingResearchAlphaChunk,
        ...existingModelTargetsChunk,
      }
    : null;
const resolvedResearchAlphaFallback = hasUsableResearchAlpha(researchAlphaArtifact)
  ? researchAlphaArtifact
  : hasUsableResearchAlpha(researchAlphaChunkFallback)
    ? researchAlphaChunkFallback
    : null;
if (!hasUsableResearchAlpha(latest) && resolvedResearchAlphaFallback) {
  latest = {
    ...latest,
    ...resolvedResearchAlphaFallback,
    site: latest.site,
    freshness: latest.freshness,
    data_health: latest.data_health,
    artifact_manifest: latest.artifact_manifest,
  };
}

const marketFlowArtifact = await latestHealthyLanePayload("flow", (payload) => (
  Array.isArray(payload?.flow_signal_portfolio?.positions)
    && payload.flow_signal_portfolio.positions.length > 0
));
const marketFlowFallback = hasUsableDemoFlow(latest)
  ? latest
  : marketFlowArtifact?.flow_signal_portfolio?.positions?.length
    ? { ...latest, ...marketFlowArtifact }
    : await existingChunk("demo-pro-flow");
const existingMarketChunk = await existingChunk("market");
if (marketFlowFallback?.flow_signal_portfolio?.positions?.length) {
  const marketPayload = {
    ...latest,
    institutional_flow: marketFlowFallback.institutional_flow || latest.institutional_flow,
    flow_signal_portfolio: marketFlowFallback.flow_signal_portfolio,
    market_overview: cloneJson(latest.market_overview),
  };
  enrichMarketOverviewWithFlow(marketPayload);
  restoreExistingFlowBacktest(marketPayload.market_overview, existingMarketChunk?.market_overview);
  latest.market_overview = marketPayload.market_overview;
}
const portfolioIIQuantPayload = latest.quant?.portfolio_ii?.holdings?.length
  ? latest
  : await existingChunk("demo-pro-quant");
if (portfolioIIQuantPayload?.quant?.portfolio_ii?.holdings?.length) {
  const marketPayload = {
    ...latest,
    quant: portfolioIIQuantPayload.quant,
    market_overview: cloneJson(latest.market_overview),
  };
  enrichMarketOverviewWithPortfolioII(marketPayload);
  latest.market_overview = marketPayload.market_overview;
}
if (latest.market_overview?.strategies?.[CURRENT_PORTFOLIO_NAME]) {
  latest.market_overview.highlighted_strategy = CURRENT_PORTFOLIO_NAME;
}

const chunks = {
  "model-targets": pick(["model_targets"]),
  "risk-model": riskModelViewPayload(),
  "research-alpha": pick(["research_alpha"]),
  market: {
    ...slimRiskPayload(["portfolio", "portfolio_benchmark", "risk_model", "macro", "carver"]),
    market_overview: publicMarketOverview(),
  },
  macro: {
    ...pick(["macro", "carver"]),
    market_overview: publicMarketOverview(),
  },
  quant: quantTeaserPayload(),
  "commodity-cycle": commodityCycleTeaserPayload(),
  engine: pick(["engine", "data_health", "audit", "methodology"]),
  audit: pick(["audit", "data_health", "engine"]),
  method: pick(["methodology", "engine", "data_health"]),
  managers: managersTeaserPayload(),
  insiders:
    latest.insider_trading !== undefined
      ? pick(["insider_trading", "transactions"])
      : (await existingChunk("insiders")) || pick(["insider_trading", "transactions"]),
  moves: slimRiskPayload(["portfolio_benchmark", "portfolio", "model_targets", "risk_model", "carver", "macro"]),
  calendar: HAS_PAID_ACCESS
    ? pick(["calendars", "earnings_events", "weekly_research"])
    : {
        ...pick(["weekly_research"]),
        calendars: {
          earnings: lockedFeature(PREMIUM_FEATURES.earnings),
          filings_13f: lockedFeature(PREMIUM_FEATURES.managers),
        },
        earnings_events: lockedFeature(PREMIUM_FEATURES.earnings),
      },
  earnings: earningsTeaserPayload(),
  research: pick(["weekly_research", "ideas", "news"]),
  news: pick(["news"]),
  flow: flowTeaserPayload(),
};

await mkdir(dataDir, { recursive: true });
await atomicWriteJson(`${dataDir}/latest.json`, publicLatestPayload());
const demoProFlow = demoProPayload([
  "institutional_flow",
  "flow_signal_portfolio",
  "portfolio_benchmark",
  "market_overview",
  "portfolio_allocation",
]);
demoProFlow.institutional_flow = slimDemoFlowBlock(demoProFlow.institutional_flow, demoProFlow.flow_signal_portfolio);
const demoProFlowArtifact = await latestHealthyLanePayload("flow", (payload) => hasUsableDemoFlow({ ...demoProFlow, ...payload }));
const demoProFlowFromArtifact = demoProFlowArtifact
  ? {
      ...demoProFlow,
      ...demoProFlowArtifact,
      institutional_flow: slimDemoFlowBlock(demoProFlowArtifact.institutional_flow, demoProFlowArtifact.flow_signal_portfolio),
    }
  : null;
const demoProFlowFallback = await existingChunk("demo-pro-flow");
const resolvedDemoProFlow = hasUsableDemoFlow(demoProFlow)
  ? demoProFlow
  : hasUsableDemoFlow(demoProFlowFromArtifact)
    ? demoProFlowFromArtifact
    : demoProFlowFallback;
assertDemoProPayload("demo-pro-flow.json", resolvedDemoProFlow, [
  ["institutional_flow", (payload) => payload.institutional_flow?.status === "ok"],
  ["market_wide.most_bought", (payload) => Array.isArray(payload.institutional_flow?.market_wide?.most_bought) && payload.institutional_flow.market_wide.most_bought.length > 0],
  ["market_wide.most_sold", (payload) => Array.isArray(payload.institutional_flow?.market_wide?.most_sold) && payload.institutional_flow.market_wide.most_sold.length > 0],
  ["flow_signal_portfolio.positions", (payload) => Array.isArray(payload.flow_signal_portfolio?.positions) && payload.flow_signal_portfolio.positions.length > 0],
]);
await atomicWriteJson(`${dataDir}/demo-pro-flow.json`, resolvedDemoProFlow);
const demoProManagers = {
  ...demoProPayload(["calendars", "portfolio_benchmark"]),
  manager_radar: slimManagerRadar(
    (
      await latestHealthyLanePayload("13f", hasUsableDemoManagers)
    )?.manager_radar
      || managerViewPayload().manager_radar
      || {},
  ),
};
assertDemoProPayload("demo-pro-managers.json", demoProManagers, [
  ["manager_radar", (payload) => hasUsableDemoManagers(payload)],
  [
    "manager_radar.focus_manager_groups",
    (payload) => (
      Array.isArray(payload.manager_radar?.focus_manager_groups)
      && payload.manager_radar.focus_manager_groups.length > 0
    ),
  ],
  [
    "manager_radar.manager_status",
    (payload) => (
      Array.isArray(payload.manager_radar?.manager_status)
      && payload.manager_radar.manager_status.length > 0
    ),
  ],
]);
await atomicWriteJson(`${dataDir}/demo-pro-managers.json`, demoProManagers);
const demoProEarnings = demoProPayload([
  "earnings_events",
  "calendars",
  "news",
]);
const demoProEarningsFallback = await existingChunk("demo-pro-earnings");
const resolvedDemoProEarnings = hasUsableDemoEarnings(demoProEarnings) ? demoProEarnings : demoProEarningsFallback;
assertDemoProPayload("demo-pro-earnings.json", resolvedDemoProEarnings, [
  ["earnings_events", (payload) => Array.isArray(payload.earnings_events) && payload.earnings_events.length > 0],
]);
await atomicWriteJson(`${dataDir}/demo-pro-earnings.json`, resolvedDemoProEarnings);
const demoProQuant = demoProPayload(["quant"]);
const demoProQuantArtifact = await latestHealthyLanePayload("quant", (payload) => String(payload?.quant?.status || "").toLowerCase() === "ok");
await atomicWriteJson(
  `${dataDir}/demo-pro-quant.json`,
  hasOkBlock(demoProQuant, "quant")
    ? demoProQuant
    : demoProQuantArtifact?.quant
      ? { ...demoProQuant, ...demoProQuantArtifact }
      : (await existingChunk("demo-pro-quant")) || demoProQuant,
);
const demoProCommodityCycle = demoProPayload(["commodity_cycle"]);
const resolvedDemoProCommodityCycle = hasOkBlock(demoProCommodityCycle, "commodity_cycle")
  ? demoProCommodityCycle
  : demoProQuantArtifact?.commodity_cycle
    ? { ...demoProCommodityCycle, ...demoProQuantArtifact }
    : (await existingChunk("demo-pro-commodity-cycle")) || demoProCommodityCycle;
if (String(latest.quant?.status || "").toLowerCase() === "ok") {
  resolvedDemoProCommodityCycle.quant = latest.quant;
}
await atomicWriteJson(`${dataDir}/demo-pro-commodity-cycle.json`, resolvedDemoProCommodityCycle);
const manifest = {
  schema_version: "thelma-public-manifest-v2",
  status: "ok",
  as_of: latest.as_of,
  built_at: latest.site?.built_at || null,
  freshness: latest.freshness || null,
  access: {
    tier: ACCESS_TIER,
    premium_features: Object.values(PREMIUM_FEATURES),
  },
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

manifest.artifacts = {};
for (const [key, row] of Object.entries(manifest.files)) {
  const artifact = await optionalArtifactStatus(`public${row.href}`, row.href, key === "latest" ? "latest" : null);
  manifest.artifacts[`data/${key}`] = {
    key: `data/${key}`,
    ...(artifact || row),
  };
}
for (const [key, row] of Object.entries(manifest.views)) {
  manifest.artifacts[`data/${key}`] = {
    key: `data/${key}`,
    href: row.href,
    bytes: row.bytes,
    status: artifactPayloadStatus(row.freshness || latest.freshness || {}),
    schema: key === "quant" ? "quant" : key === "managers" ? "manager_radar" : key === "flow" ? "flow" : null,
    as_of: row.freshness?.as_of || latest.as_of || null,
    built_at: row.freshness?.built_at || latest.site?.built_at || null,
  };
}
for (const fileName of await readdir(dataDir)) {
  if (!fileName.endsWith(".json") || fileName === "manifest.json") continue;
  const name = fileName.slice(0, -5);
  const key = `data/${name}`;
  const artifact = await optionalArtifactStatus(`${dataDir}/${fileName}`, `/data/${fileName}`, schemaForArtifactName(name));
  if (artifact) {
    manifest.artifacts[key] = { key, ...artifact };
  }
}
const agentEndpointSchemas = {
  manifest: null,
  freshness: null,
  brief: null,
  "portfolio-ii": "portfolio_ii",
  "quant-summary": "quant",
  carver: "carver",
  managers: "manager_radar",
  flow: "flow",
};
const agentEndpoints = {};
for (const [name, schema] of Object.entries(agentEndpointSchemas)) {
  const artifact = await optionalArtifactStatus(`public/agent/${name}.json`, `/agent/${name}.json`, schema);
  if (!artifact) continue;
  const key = `agent/${name}`;
  agentEndpoints[key] = { key, ...artifact };
  manifest.artifacts[key] = agentEndpoints[key];
}
manifest.agent = {
  base_href: "/agent",
  manifest_href: "/agent/manifest.json",
  endpoints: agentEndpoints,
  explain_blocks: ["portfolio_ii", "quant", "carver", "manager_radar", "flow"],
};
manifest.schemas = {
  latest: { href: "/schemas/finance/latest.schema.json" },
  quant: { href: "/schemas/finance/quant.schema.json" },
  portfolio_ii: { href: "/schemas/finance/portfolio_ii.schema.json" },
  manager_radar: { href: "/schemas/finance/manager_radar.schema.json" },
  carver: { href: "/schemas/finance/carver.schema.json" },
  flow: { href: "/schemas/finance/flow.schema.json" },
};
manifest.artifact_count = Object.keys(manifest.artifacts).length;
manifest.artifact_status_summary = Object.values(manifest.artifacts).reduce((acc, row) => {
  const status = row.status || "unknown";
  acc[status] = (acc[status] || 0) + 1;
  return acc;
}, {});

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
