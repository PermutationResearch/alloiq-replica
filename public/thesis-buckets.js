const LEGACY_BUCKET_ALIASES = {
  frontier_ai_platforms: "ai_platforms",
  semis_networking_hbm: "semis_ai_hardware",
  ai_software_winners: "ai_software",
  power_grid_gas_nuclear: "ai_power_infrastructure",
  neocloud_datacenters: "ai_datacenter_compute",
  ai_enabled_financials: "ai_financials",
};

const THESIS_BUCKET_LABELS = {
  ai_platforms: "AI Platforms & Hyperscalers",
  semis_ai_hardware: "Semis & AI Hardware",
  ai_software: "AI Software & Security",
  ai_power_infrastructure: "AI Power & Grid Infrastructure",
  ai_utilities_generation: "AI Utilities & Power Generation",
  ai_energy_services: "Energy Services & Commodities",
  ai_datacenter_compute: "AI Datacenter & Neocloud",
  ai_financials: "AI-Enabled Financials",
  disrupted_incumbents: "Disrupted Incumbents",
  unmapped: "Unmapped",
};

const THESIS_BUCKET_COLORS = {
  ai_platforms: "#64748b",
  semis_ai_hardware: "#08745f",
  ai_software: "#6b4c9a",
  ai_power_infrastructure: "#0f7580",
  ai_utilities_generation: "#148f6a",
  ai_energy_services: "#a67c00",
  ai_datacenter_compute: "#b5681e",
  ai_financials: "#245c7a",
  disrupted_incumbents: "#7a4d4d",
  unmapped: "#6b7280",
};

const THESIS_BUCKET_SUMMARY = {
  ai_platforms: "Own the platforms most likely to turn AI usage into durable revenue, retention, and operating leverage.",
  semis_ai_hardware: "Own the choke points in AI compute: accelerators, HBM, networking, and systems that capture hyperscaler capex.",
  ai_software: "Own software names where AI can improve product velocity, pricing power, or net retention.",
  ai_power_infrastructure: "Own datacenter power, thermal, and grid equipment that captures AI buildout orders and backlog.",
  ai_utilities_generation: "Own utilities and generators where contracted AI-load demand converts into durable rate-base or long-duration revenue.",
  ai_energy_services: "Track energy services and commodity-linked names tied to AI infrastructure buildout — cyclical, size carefully.",
  ai_datacenter_compute: "Own AI infrastructure and data-center capacity when utilization, customer quality, and financing terms are attractive.",
  ai_financials: "Own financials where AI improves underwriting, distribution, fraud, or operating efficiency.",
  disrupted_incumbents: "Track vulnerable incumbents where AI may compress margins or break legacy distribution.",
  unmapped: "Positions that still need a cleaner thesis bucket before they deserve more size.",
};

export { THESIS_BUCKET_COLORS, THESIS_BUCKET_SUMMARY };

export function normalizeBucketId(bucket) {
  const raw = String(bucket || "unmapped").trim();
  if (!raw) return "unmapped";
  if (THESIS_BUCKET_LABELS[raw]) return raw;
  return LEGACY_BUCKET_ALIASES[raw] || raw;
}

function taxonomyFromPayload(payload) {
  return payload?.thesis_buckets?.by_id
    || payload?.research_alpha?.thesis_buckets?.by_id
    || null;
}

export function bucketDisplayLabel(bucket, payload = null) {
  const id = normalizeBucketId(bucket);
  const meta = taxonomyFromPayload(payload)?.[id];
  if (meta?.label) return meta.label;
  return THESIS_BUCKET_LABELS[id] || id.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function bucketDisplayColor(bucket, payload = null) {
  const id = normalizeBucketId(bucket);
  const meta = taxonomyFromPayload(payload)?.[id];
  const color = meta?.color || THESIS_BUCKET_COLORS[id] || "#6b7280";
  return color.toLowerCase() === ["#25", "58d5"].join("") ? "#64748b" : color;
}

export function bucketThesisCopy(bucket, payload = null) {
  const id = normalizeBucketId(bucket);
  const meta = taxonomyFromPayload(payload)?.[id];
  if (meta?.summary) return meta.summary;
  return THESIS_BUCKET_SUMMARY[id] || THESIS_BUCKET_SUMMARY.unmapped;
}

export function bucketMarketSector(bucket, payload = null) {
  const id = normalizeBucketId(bucket);
  const meta = taxonomyFromPayload(payload)?.[id];
  return meta?.market_sector || "";
}
