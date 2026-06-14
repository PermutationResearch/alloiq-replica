from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import yaml

from invest.config import CONFIG_DIR, ROOT, gw_weights

POSITIONS_FEED_PATH = CONFIG_DIR / "positions_feed.yaml"


@dataclass
class PortfolioSnapshot:
    weights: dict[str, float]
    source: str
    as_of: str
    row_count: int
    detail: str


def _normalize(weights: dict[str, float]) -> dict[str, float]:
    cleaned = {sym.upper(): float(w) for sym, w in weights.items() if sym and w is not None}
    total = sum(cleaned.values())
    if total <= 0:
        return cleaned
    if total > 1.5:
        return {sym: w / 100.0 for sym, w in cleaned.items()}
    if total > 1.01:
        return {sym: w / total for sym, w in cleaned.items()}
    return cleaned


def _rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("positions"), list):
        return payload["positions"]
    if isinstance(payload.get("weights"), dict):
        return [{"symbol": sym, "weight": wt} for sym, wt in payload["weights"].items()]
    if isinstance(payload.get("by_symbol"), list):
        return payload["by_symbol"]
    return []


def _weight_from_row(row: dict[str, Any]) -> float | None:
    for key in ("weight", "portfolio_weight", "current_weight"):
        if row.get(key) is not None:
            return float(row[key])
    if row.get("weight_pct") is not None:
        return float(row["weight_pct"]) / 100.0
    return None


def _weights_from_rows(rows: list[dict[str, Any]], normalize: bool) -> dict[str, float]:
    weights: dict[str, float] = {}
    for row in rows:
        sym = row.get("symbol") or row.get("ticker")
        wt = _weight_from_row(row)
        if not sym or wt is None:
            continue
        weights[str(sym).upper()] = wt
    return _normalize(weights) if normalize else weights


def _load_feed_config() -> dict[str, Any]:
    if POSITIONS_FEED_PATH.exists():
        with open(POSITIONS_FEED_PATH) as f:
            return yaml.safe_load(f) or {}
    return {}


def _redacted_url(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.hostname or ""
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _allowed_http_hosts(http_cfg: dict[str, Any]) -> set[str]:
    hosts = http_cfg.get("allowed_hosts") or []
    return {str(host).lower().strip() for host in hosts if str(host).strip()}


def _validate_http_url(url: str, *, token: str | None, http_cfg: dict[str, Any]) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in {"https", "http"} or not host:
        raise ValueError("HTTP position feed URL must be an absolute http(s) URL")
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if token and parts.scheme != "https":
        raise ValueError("Refusing to send a bearer token to a non-HTTPS position feed")
    if token and host in local_hosts:
        raise ValueError("Refusing to send a bearer token to a local position feed")
    if parts.scheme == "http" and host not in local_hosts:
        raise ValueError("Plain HTTP position feeds are only allowed for localhost development")
    allowed = _allowed_http_hosts(http_cfg)
    if allowed and host not in allowed:
        raise ValueError(f"Position feed host {host!r} is not in http.allowed_hosts")


def _from_gw_yaml() -> PortfolioSnapshot:
    weights = gw_weights()
    return PortfolioSnapshot(
        weights=weights,
        source="gw_portfolio_yaml",
        as_of=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        row_count=len(weights),
        detail=f"{len(weights)} rows from config/gw_portfolio.yaml",
    )


def _from_json_file(path: Path, normalize: bool) -> PortfolioSnapshot:
    with open(path) as f:
        payload = json.load(f)
    rows = _rows_from_payload(payload)
    weights = _weights_from_rows(rows, normalize)
    if not weights:
        raise ValueError(f"No positions parsed from {path}")
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
    return PortfolioSnapshot(
        weights=weights,
        source="json_file",
        as_of=mtime,
        row_count=len(weights),
        detail=f"{len(weights)} rows from {path}",
    )


def _from_csv_file(path: Path, normalize: bool) -> PortfolioSnapshot:
    rows: list[dict[str, Any]] = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    weights = _weights_from_rows(rows, normalize)
    if not weights:
        raise ValueError(f"No positions parsed from CSV {path}")
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
    return PortfolioSnapshot(
        weights=weights,
        source="csv_file",
        as_of=mtime,
        row_count=len(weights),
        detail=f"{len(weights)} rows from {path}",
    )


def _from_http(cfg: dict[str, Any], normalize: bool) -> PortfolioSnapshot:
    http_cfg = cfg.get("http") or {}
    url = os.environ.get("THELMA_POSITIONS_URL") or os.environ.get("ALLOIQ_POSITIONS_URL") or http_cfg.get("url") or ""
    if not url:
        raise ValueError("HTTP position feed configured but no URL (set http.url or THELMA_POSITIONS_URL)")
    headers = {"Accept": "application/json", "User-Agent": "ThelmaFinance/1.0"}
    token_env = http_cfg.get("token_env") or "THELMA_POSITIONS_TOKEN"
    if token_env == "ALLOIQ_POSITIONS_TOKEN":
        token_env = "THELMA_POSITIONS_TOKEN"
    token = os.environ.get(token_env)
    _validate_http_url(url, token=token, http_cfg=http_cfg)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    redacted = _redacted_url(url)
    req = Request(url, headers=headers)
    timeout = int(http_cfg.get("timeout_seconds") or 30)
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"HTTP position feed failed for {redacted}: {exc.__class__.__name__}") from exc
    rows = _rows_from_payload(payload)
    weights = _weights_from_rows(rows, normalize)
    if not weights:
        raise ValueError(f"No positions parsed from HTTP feed {redacted}")
    as_of = payload.get("as_of") if isinstance(payload, dict) else None
    return PortfolioSnapshot(
        weights=weights,
        source="http",
        as_of=str(as_of or datetime.now(timezone.utc).replace(microsecond=0).isoformat()),
        row_count=len(weights),
        detail=f"{len(weights)} rows from {redacted}",
    )


def load_portfolio_snapshot() -> PortfolioSnapshot:
    """Load portfolio weights from configured feed with gw_portfolio.yaml fallback."""
    cfg = _load_feed_config()
    normalize = bool(cfg.get("normalize_weights", True))
    source = (cfg.get("source") or "gw_yaml").lower()

    candidates: list[tuple[str, Callable[[], PortfolioSnapshot]]] = []
    if source == "http":
        candidates.append(("http", lambda: _from_http(cfg, normalize)))
    elif source == "json_file":
        path = Path(cfg.get("json_file", {}).get("path") or "data/positions/live.json")
        if not path.is_absolute():
            path = ROOT / path
        candidates.append(("json_file", lambda: _from_json_file(path, normalize)))
    elif source == "csv_file":
        path = Path(cfg.get("csv_file", {}).get("path") or "data/positions/live.csv")
        if not path.is_absolute():
            path = ROOT / path
        candidates.append(("csv_file", lambda: _from_csv_file(path, normalize)))
    elif source != "gw_yaml":
        raise ValueError(f"Unknown positions feed source: {source}")

    env_file = os.environ.get("THELMA_POSITIONS_FILE") or os.environ.get("ALLOIQ_POSITIONS_FILE")
    if env_file:
        path = Path(env_file)
        if path.suffix.lower() == ".csv":
            candidates.insert(0, ("env_csv", lambda: _from_csv_file(path, normalize)))
        else:
            candidates.insert(0, ("env_json", lambda: _from_json_file(path, normalize)))

    for label, loader in candidates:
        try:
            snap = loader()
            print(f"Portfolio feed [{label}]: {snap.detail}")
            return snap
        except Exception as exc:
            print(f"Portfolio feed [{label}] failed: {exc}")

    snap = _from_gw_yaml()
    print(f"Portfolio feed [fallback]: {snap.detail}")
    return snap
