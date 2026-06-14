#!/usr/bin/env python3
"""Normalize local THELMA data and invoke the Python 3.12 Toraniko runner."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invest.io import atomic_write_json  # noqa: E402

INPUT = ROOT / "data" / "risk_model" / "toraniko" / "input.json"
OUTPUT = ROOT / "data" / "risk_model" / "toraniko" / "latest.json"
ETF_HOLDINGS = ROOT / "data" / "risk_model" / "etf_issuer_holdings" / "latest.json"
RISK_PYTHON = ROOT / ".venv-risk" / "bin" / "python"
RUNNER = ROOT / "scripts" / "toraniko-risk-runner.py"


def _finite(value: Any, default: float | None = None) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(out) or math.isinf(out):
        return default
    return out


def _fundamental_info(symbol: str) -> dict[str, Any]:
    path = ROOT / "data" / "fundamentals" / f"{symbol.upper()}.json"
    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text())
    except Exception:
        return {}
    return obj.get("info") if isinstance(obj, dict) and isinstance(obj.get("info"), dict) else {}


def _manager_index(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = (payload.get("manager_radar") or {}).get("by_symbol") or {}
    return {str(sym).upper(): row for sym, row in rows.items() if isinstance(row, dict)}


def _etf_issuer_index() -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
    if not ETF_HOLDINGS.exists():
        return {}, None
    try:
        payload = json.loads(ETF_HOLDINGS.read_text())
    except Exception:
        return {}, None
    rows = payload.get("by_symbol") or {}
    if not isinstance(rows, dict):
        return {}, payload
    return {str(sym).upper(): row for sym, row in rows.items() if isinstance(row, dict)}, payload


def build_input() -> dict[str, Any]:
    latest_path = ROOT / "public" / "data" / "latest.json"
    if not latest_path.exists():
        latest_path = ROOT / "data" / "latest.json"
    payload = json.loads(latest_path.read_text())
    managers = _manager_index(payload)
    etf_issuer_by_symbol, etf_snapshot = _etf_issuer_index()
    rows = []
    for row in (payload.get("quant") or {}).get("rankings") or []:
        symbol = str(row.get("Ticker") or "").upper()
        if not symbol:
            continue
        info = _fundamental_info(symbol)
        market_cap = _finite(info.get("marketCap") or info.get("nonDilutedMarketCap"))
        if not market_cap:
            continue
        manager = managers.get(symbol) or {}
        etf_issuer = etf_issuer_by_symbol.get(symbol) or {}
        rows.append(
            {
                "symbol": symbol,
                "sector": row.get("Sector") or info.get("sector") or "Unmapped",
                "return_21d_pct": _finite(row.get("Return_21d")),
                "momentum_score": _finite(row.get("Momentum_Score"), 0.0),
                "quality_value_score": _finite(row.get("Quality_Value_Score"), 0.0),
                "market_cap": market_cap,
                "held_percent_institutions": _finite(info.get("heldPercentInstitutions"), 0.0),
                "held_percent_insiders": _finite(info.get("heldPercentInsiders"), 0.0),
                "manager_count": _finite(manager.get("common_manager_count"), 0.0),
                "etf_issuer_ownership_pct": _finite(etf_issuer.get("issuer_ownership_pct"), None),
                "etf_issuer_weight_pct": _finite(etf_issuer.get("aggregate_weight_pct"), None),
                "etf_issuer_fund_count": _finite(etf_issuer.get("fund_count"), 0.0),
                "etf_issuer_source": etf_issuer.get("source"),
            }
        )
    return {
        "as_of": payload.get("as_of"),
        "source": str(latest_path.relative_to(ROOT)),
        "etf_issuer_holdings": {
            "status": (etf_snapshot or {}).get("status") if isinstance(etf_snapshot, dict) else None,
            "issuer": (etf_snapshot or {}).get("issuer") if isinstance(etf_snapshot, dict) else None,
            "as_of": (etf_snapshot or {}).get("as_of") if isinstance(etf_snapshot, dict) else None,
            "coverage": (etf_snapshot or {}).get("coverage") if isinstance(etf_snapshot, dict) else None,
            "path": str(ETF_HOLDINGS.relative_to(ROOT)) if ETF_HOLDINGS.exists() else None,
        },
        "rows": rows,
    }


def main() -> None:
    if not RISK_PYTHON.exists():
        raise SystemExit(f"Missing {RISK_PYTHON}; create it with `uv venv --python /opt/homebrew/bin/python3.12 .venv-risk`.")
    INPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = build_input()
    atomic_write_json(INPUT, payload, indent=2)
    print(f"Wrote Toraniko input: {len(payload['rows'])} rows")
    subprocess.run([str(RISK_PYTHON), str(RUNNER), str(INPUT), str(OUTPUT)], check=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from exc
