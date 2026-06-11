"""Canonical AI thesis bucket ids, labels, and legacy aliases."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

# Canonical bucket ids (stored in buckets.yaml symbol mappings and payloads).
AI_PLATFORMS = "ai_platforms"
SEMIS_AI_HARDWARE = "semis_ai_hardware"
AI_SOFTWARE = "ai_software"
AI_POWER_INFRASTRUCTURE = "ai_power_infrastructure"
AI_UTILITIES_GENERATION = "ai_utilities_generation"
AI_ENERGY_SERVICES = "ai_energy_services"
AI_DATACENTER_COMPUTE = "ai_datacenter_compute"
AI_FINANCIALS = "ai_financials"
DISRUPTED_INCUMBENTS = "disrupted_incumbents"
UNMAPPED = "unmapped"

DEFAULT_THESIS_BUCKETS: dict[str, dict[str, Any]] = {
    AI_PLATFORMS: {
        "label": "AI Platforms & Hyperscalers",
        "short_label": "AI Platforms",
        "market_sector": "Communication Services / Technology",
        "color": "#64748b",
        "legacy_ids": ["frontier_ai_platforms"],
    },
    SEMIS_AI_HARDWARE: {
        "label": "Semis & AI Hardware",
        "short_label": "Semis / HW",
        "market_sector": "Technology",
        "color": "#08745f",
        "legacy_ids": ["semis_networking_hbm"],
    },
    AI_SOFTWARE: {
        "label": "AI Software & Security",
        "short_label": "AI Software",
        "market_sector": "Technology",
        "color": "#6b4c9a",
        "legacy_ids": ["ai_software_winners"],
    },
    AI_POWER_INFRASTRUCTURE: {
        "label": "AI Power & Grid Infrastructure",
        "short_label": "Power / Infra",
        "market_sector": "Industrials",
        "color": "#0f7580",
        "legacy_ids": ["power_grid_gas_nuclear"],
    },
    AI_UTILITIES_GENERATION: {
        "label": "AI Utilities & Power Generation",
        "short_label": "Utilities / Gen",
        "market_sector": "Utilities",
        "color": "#148f6a",
        "legacy_ids": [],
    },
    AI_ENERGY_SERVICES: {
        "label": "Energy Services & Commodities",
        "short_label": "Energy Services",
        "market_sector": "Energy / Materials",
        "color": "#a67c00",
        "legacy_ids": [],
    },
    AI_DATACENTER_COMPUTE: {
        "label": "AI Datacenter & Neocloud",
        "short_label": "Datacenter",
        "market_sector": "Technology / Industrials",
        "color": "#b5681e",
        "legacy_ids": ["neocloud_datacenters"],
    },
    AI_FINANCIALS: {
        "label": "AI-Enabled Financials",
        "short_label": "Financials",
        "market_sector": "Financials",
        "color": "#245c7a",
        "legacy_ids": ["ai_enabled_financials"],
    },
    DISRUPTED_INCUMBENTS: {
        "label": "Disrupted Incumbents",
        "short_label": "Disrupted",
        "market_sector": "Mixed",
        "color": "#7a4d4d",
        "legacy_ids": [],
    },
    UNMAPPED: {
        "label": "Unmapped",
        "short_label": "Unmapped",
        "market_sector": "Unknown",
        "color": "#6b7280",
        "legacy_ids": [],
    },
}

DEFAULT_LEGACY_ALIASES: dict[str, str] = {
    "frontier_ai_platforms": AI_PLATFORMS,
    "semis_networking_hbm": SEMIS_AI_HARDWARE,
    "ai_software_winners": AI_SOFTWARE,
    "power_grid_gas_nuclear": AI_POWER_INFRASTRUCTURE,
    "neocloud_datacenters": AI_DATACENTER_COMPUTE,
    "ai_enabled_financials": AI_FINANCIALS,
}


@lru_cache(maxsize=1)
def _bucket_config() -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    with open(CONFIG_DIR / "buckets.yaml") as f:
        data = yaml.safe_load(f) or {}
    meta = data.get("thesis_buckets") or DEFAULT_THESIS_BUCKETS
    aliases = dict(DEFAULT_LEGACY_ALIASES)
    aliases.update(data.get("bucket_legacy_aliases") or {})
    for bucket_id, row in meta.items():
        for legacy in row.get("legacy_ids") or []:
            aliases[str(legacy)] = bucket_id
    return meta, aliases


def normalize_bucket(bucket: str | None) -> str:
    raw = str(bucket or UNMAPPED).strip()
    if not raw:
        return UNMAPPED
    meta, aliases = _bucket_config()
    if raw in meta:
        return raw
    return aliases.get(raw, raw)


def thesis_bucket_meta(bucket: str | None) -> dict[str, Any]:
    bucket_id = normalize_bucket(bucket)
    meta, _ = _bucket_config()
    row = dict(meta.get(bucket_id) or DEFAULT_THESIS_BUCKETS.get(bucket_id) or DEFAULT_THESIS_BUCKETS[UNMAPPED])
    row["id"] = bucket_id
    return row


def bucket_label(bucket: str | None) -> str:
    return str(thesis_bucket_meta(bucket).get("label") or "Unmapped")


def bucket_short_label(bucket: str | None) -> str:
    meta = thesis_bucket_meta(bucket)
    return str(meta.get("short_label") or meta.get("label") or "Unmapped")


def bucket_market_sector(bucket: str | None) -> str:
    return str(thesis_bucket_meta(bucket).get("market_sector") or "Unknown")


def bucket_color(bucket: str | None) -> str:
    return str(thesis_bucket_meta(bucket).get("color") or "#6b7280")


def ai_thesis_bucket_ids() -> frozenset[str]:
    meta, _ = _bucket_config()
    return frozenset(
        bucket_id
        for bucket_id, row in meta.items()
        if bucket_id not in {DISRUPTED_INCUMBENTS, UNMAPPED} and row.get("ai_thesis", True)
    )


AI_THESIS_BUCKETS = ai_thesis_bucket_ids()


def thesis_bucket_taxonomy() -> dict[str, Any]:
    meta, aliases = _bucket_config()
    buckets = []
    for bucket_id in sorted(meta.keys(), key=lambda b: bucket_label(b)):
        row = thesis_bucket_meta(bucket_id)
        buckets.append(
            {
                "id": bucket_id,
                "label": row.get("label"),
                "short_label": row.get("short_label"),
                "market_sector": row.get("market_sector"),
                "color": row.get("color"),
                "legacy_ids": row.get("legacy_ids") or [],
            }
        )
    return {
        "version": "2026-06-thesis-buckets-v1",
        "buckets": buckets,
        "by_id": {row["id"]: row for row in buckets},
        "legacy_aliases": aliases,
    }
