from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import yaml

from invest.config import CONFIG_DIR
from invest.io import atomic_write_yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GW_LATEST_PATH = REPO_ROOT / "data" / "latest.json"
GW_PORTFOLIO_PATH = CONFIG_DIR / "gw_portfolio.yaml"
SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")
ALLOWED_URL_HOSTS = {"thelma.finance", "www.thelma.finance", "raw.githubusercontent.com", "github.com"}


def _redacted_url(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.hostname or ""
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _validate_url(url: str) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        raise ValueError("GW sync URL must be an absolute HTTPS URL")
    if host not in ALLOWED_URL_HOSTS:
        raise ValueError(f"GW sync URL host {host!r} is not allowed")


def _validate_source_path(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    root = REPO_ROOT.resolve()
    if not (resolved == root or root in resolved.parents):
        raise ValueError(f"GW sync file must be inside the repository: {resolved}")
    return resolved


def _parse_positions(payload: dict) -> list[dict[str, float]]:
    portfolio = payload.get("portfolio")
    if not isinstance(portfolio, dict):
        raise ValueError("Missing portfolio block in upstream payload")

    rows = portfolio.get("by_symbol")
    if not isinstance(rows, list):
        raise ValueError("Missing portfolio.by_symbol rows in upstream payload")

    by_symbol: dict[str, float] = {}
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
        if not SYMBOL_RE.match(symbol):
            raise ValueError(f"Invalid GW symbol {symbol!r}")
        weight_pct = float(weight_pct)
        if weight_pct < 0 or weight_pct > 100:
            raise ValueError(f"Invalid GW weight for {symbol}: {weight_pct}")
        by_symbol[symbol] = by_symbol.get(symbol, 0.0) + weight_pct

    if not by_symbol:
        raise ValueError("No usable symbol + weight_pct rows found in upstream payload")
    total = sum(by_symbol.values())
    if total <= 0 or total > 125:
        raise ValueError(f"GW sync weight total is outside expected bounds: {total:.2f}%")

    return [{"symbol": sym, "weight_pct": round(weight, 4)} for sym, weight in sorted(by_symbol.items())]


def _load_payload(*, url: str | None, source_path: Path | None) -> tuple[dict, str]:
    if url:
        _validate_url(url)
        req = Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "ThelmaFinance/1.0"},
        )
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), _redacted_url(url)

    path = _validate_source_path(source_path or DEFAULT_GW_LATEST_PATH)
    if not path.exists():
        raise FileNotFoundError(f"GW source not found: {path}")
    return json.loads(path.read_text(encoding="utf-8")), str(path)


def sync_gw_portfolio(
    *,
    url: str | None = None,
    source_path: Path | None = None,
    target_path: Path = GW_PORTFOLIO_PATH,
    dry_run: bool = False,
) -> Path:
    payload, synced_from = _load_payload(url=url, source_path=source_path)
    positions = _parse_positions(payload)
    output = {
        "positions": positions,
        "synced_from": synced_from,
        "synced_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }

    if dry_run:
        print(yaml.safe_dump(output, sort_keys=False))
        return target_path

    atomic_write_yaml(target_path, output)

    print(f"Synced GW portfolio: {len(positions)} rows -> {target_path}")
    return target_path
