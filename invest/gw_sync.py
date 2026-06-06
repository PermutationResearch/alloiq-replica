from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

import yaml

from invest.config import CONFIG_DIR

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GW_LATEST_PATH = REPO_ROOT / "data" / "latest.json"
GW_PORTFOLIO_PATH = CONFIG_DIR / "gw_portfolio.yaml"


def _parse_positions(payload: dict) -> list[dict[str, float]]:
    portfolio = payload.get("portfolio")
    if not isinstance(portfolio, dict):
        raise ValueError("Missing portfolio block in upstream payload")

    rows = portfolio.get("by_symbol")
    if not isinstance(rows, list):
        raise ValueError("Missing portfolio.by_symbol rows in upstream payload")

    parsed: list[dict[str, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").upper().strip()
        raw_weight_pct = row.get("weight_pct")
        raw_weight = row.get("weight")
        raw_total_weight = row.get("total_weight")
        if raw_weight_pct is not None:
            weight_pct = float(raw_weight_pct)
        elif raw_weight is not None:
            weight_pct = float(raw_weight) * 100.0
        elif raw_total_weight is not None:
            weight_pct = float(raw_total_weight) * 100.0
        else:
            weight_pct = None

        if not symbol or weight_pct is None:
            continue
        parsed.append({"symbol": symbol, "weight_pct": round(float(weight_pct), 4)})

    if not parsed:
        raise ValueError("No usable symbol + weight_pct rows found in upstream payload")

    return parsed


def _load_payload(*, url: str | None, source_path: Path | None) -> tuple[dict, str]:
    if url:
        req = Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "ThelmaFinance/1.0"},
        )
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), url

    path = source_path or DEFAULT_GW_LATEST_PATH
    if not path.exists():
        raise FileNotFoundError(f"GW source not found: {path}")
    return json.loads(path.read_text(encoding="utf-8")), str(path)


def sync_gw_portfolio(
    *,
    url: str | None = None,
    source_path: Path | None = None,
    target_path: Path = GW_PORTFOLIO_PATH,
) -> Path:
    payload, synced_from = _load_payload(url=url, source_path=source_path)
    positions = _parse_positions(payload)
    output = {
        "positions": positions,
        "synced_from": synced_from,
        "synced_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }

    target_path.parent.mkdir(parents=True, exist_ok=True)
    with open(target_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(output, f, sort_keys=False)

    print(f"Synced GW portfolio: {len(positions)} rows -> {target_path}")
    return target_path
