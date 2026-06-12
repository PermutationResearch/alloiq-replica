import { access, mkdir, readdir, readFile, stat, writeFile } from "node:fs/promises";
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

async function existingChunk(name) {
  try {
    return JSON.parse(await readFile(`${dataDir}/${name}.json`, "utf8"));
  } catch {
    return null;
  }
}

const chunks = {
  "model-targets": pick(["model_targets", "research_alpha", "risk_model"]),
  "research-alpha": pick(["research_alpha", "model_targets", "quant"]),
  market: pick(["market_overview", "portfolio", "portfolio_benchmark", "risk_model", "macro", "carver"]),
  macro: pick(["macro", "carver", "market_overview"]),
  quant: pick(["quant", "risk_model", "research_alpha", "commodity_cycle"]),
  "commodity-cycle": pick(["commodity_cycle", "quant", "macro"]),
  engine: pick(["engine", "data_health", "audit", "methodology"]),
  audit: pick(["audit", "data_health", "engine"]),
  method: pick(["methodology", "engine", "data_health"]),
  managers: pick(["manager_radar", "portfolio_benchmark", "research_alpha"]),
  insiders:
    latest.insider_trading !== undefined
      ? pick(["insider_trading", "transactions"])
      : (await existingChunk("insiders")) || pick(["insider_trading", "transactions"]),
  moves: pick(["portfolio_benchmark", "portfolio", "model_targets", "risk_model", "carver", "macro"]),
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
  await writeFile(file, JSON.stringify(payload));
  const info = await stat(file);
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

await writeFile(`${dataDir}/manifest.json`, JSON.stringify(manifest));

const cleanRouteAliases = {
  "public/trade-os/index.html": "public/dashboard.html",
  "public/fr/dashboard/index.html": "public/dashboard.html",
  "public/fr/trade-os/index.html": "public/dashboard.html",
  "public/portfolio/index.html": "public/dashboard.html",
  "public/model-targets/index.html": "public/dashboard.html",
  "public/risk-model/index.html": "public/dashboard.html",
  "public/ai-thesis-core/index.html": "public/ai-thesis-core.html",
};

for (const [target, source] of Object.entries(cleanRouteAliases)) {
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, await readFile(source, "utf8"));
}

const publicFiles = await readdir("public");
if (!publicFiles.length) {
  throw new Error("public/ is empty");
}

console.log(
  `Static Vercel build ready: public/ (${Object.keys(chunks).length} view chunks, ${Object.keys(cleanRouteAliases).length} clean route aliases)`,
);
