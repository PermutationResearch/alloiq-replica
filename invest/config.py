from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
PUBLIC_DATA = ROOT / "public" / "data"


def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name) as f:
        return yaml.safe_load(f)


def gw_weights() -> dict[str, float]:
    """Return GW portfolio weights as decimals keyed by symbol."""
    data = load_yaml("gw_portfolio.yaml")
    return {row["symbol"]: row["weight_pct"] / 100.0 for row in data["positions"]}


def bucket_for(symbol: str | None, issuer: str | None = None) -> str:
    from invest.thesis_buckets import normalize_bucket

    data = load_yaml("buckets.yaml")
    buckets = data.get("symbol_buckets", {})
    etf_buckets = data.get("model_etf_buckets", {})
    issuer_buckets = data.get("issuer_buckets", {})
    if symbol and symbol in buckets:
        return normalize_bucket(buckets[symbol])
    if symbol and symbol in etf_buckets:
        return normalize_bucket(etf_buckets[symbol])
    issuer_u = issuer.upper().strip() if issuer else ""
    if issuer_u and issuer_u in issuer_buckets:
        return normalize_bucket(issuer_buckets[issuer_u])
    return "unmapped"


def bucket_display_label(bucket: str | None) -> str:
    from invest.thesis_buckets import bucket_label

    return bucket_label(bucket)


def managers() -> list[dict]:
    return load_yaml("managers.yaml").get("managers", [])
