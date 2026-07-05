#!/usr/bin/env python3
"""Build the metric-feeder coverage/cache artifact."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/thelma-matplotlib")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from invest.config import DATA_DIR, PUBLIC_DATA
from invest.data_feeder import (
    DATA_FEEDER_LATEST_PATH,
    build_data_feeder_snapshot,
    write_data_feeder_snapshot,
)


def _quant_payload(payload: dict) -> dict:
    quant = payload.get("quant")
    if isinstance(quant, dict) and quant.get("rankings"):
        return quant
    return payload if payload.get("rankings") else {}


def _load_latest_payload(path: Path | None = None) -> dict:
    paths = (
        [path]
        if path
        else [
            DATA_DIR / "latest.json",
            PUBLIC_DATA / "demo-pro-quant.json",
            PUBLIC_DATA / "latest.json",
            PUBLIC_DATA / "quant.json",
        ]
    )
    fallback: dict = {}
    for candidate in paths:
        if not candidate:
            continue
        try:
            payload = json.loads(Path(candidate).read_text())
            if not fallback:
                fallback = payload
            if _quant_payload(payload).get("rankings"):
                return payload
        except Exception:
            continue
    return fallback


def _rankings_frame(payload: dict) -> pd.DataFrame:
    rows = (_quant_payload(payload).get("rankings")) or []
    return pd.DataFrame(rows)


def _symbols_from_payload(payload: dict, limit: int | None = None) -> list[str]:
    symbols: list[str] = []
    seen: set[str] = set()

    def add(symbol: str | None) -> None:
        if not symbol:
            return
        sym = str(symbol).upper().strip()
        if not sym or sym in seen:
            return
        seen.add(sym)
        symbols.append(sym)

    quant = _quant_payload(payload)
    for row in (quant.get("rankings")) or []:
        add(row.get("Ticker") or row.get("symbol"))
    for row in ((payload.get("portfolio") or {}).get("by_symbol")) or []:
        add(row.get("symbol"))
    for sym in (quant.get("failed_tickers")) or []:
        add(sym)

    if not symbols:
        try:
            from invest.quant.core import tickers

            for sym in tickers:
                add(sym)
        except Exception:
            pass
    return symbols[:limit] if limit else symbols


def main() -> int:
    parser = argparse.ArgumentParser(description="Build auditable metric-feeder diagnostics.")
    parser.add_argument("--latest", type=Path, default=None, help="latest.json path to read rankings from.")
    parser.add_argument("--output", type=Path, default=DATA_FEEDER_LATEST_PATH)
    parser.add_argument("--public-output", type=Path, default=PUBLIC_DATA / "data-feeder.json")
    parser.add_argument("--as-of", default=None)
    parser.add_argument("--max-tickers", type=int, default=None)
    parser.add_argument(
        "--fill-yfinance",
        action="store_true",
        help="Fill yfinance-backed metrics using the local fundamentals cache first.",
    )
    parser.add_argument(
        "--refresh-yfinance",
        action="store_true",
        help="Ignore the local fundamentals cache and fetch yfinance-backed metrics again.",
    )
    parser.add_argument("--yfinance-workers", type=int, default=None)
    parser.add_argument(
        "--fill-price-history",
        action="store_true",
        help="Fill price-history/factor-derived metrics using yfinance OHLCV plus local close cache.",
    )
    parser.add_argument(
        "--refresh-price-history",
        action="store_true",
        help="Ignore local close cache and refetch price-history/factor-derived metrics.",
    )
    parser.add_argument("--price-history-period", default="5y")
    parser.add_argument(
        "--keep-unusable-tickers",
        action="store_true",
        help="Do not replace known stale/missing symbols with thematic substitutes.",
    )
    args = parser.parse_args()

    payload = _load_latest_payload(args.latest)
    frame = _rankings_frame(payload)
    symbols = _symbols_from_payload(payload, args.max_tickers)
    if args.max_tickers and not frame.empty and "Ticker" in frame.columns:
        keep = set(symbols)
        frame = frame.loc[frame["Ticker"].astype(str).str.upper().isin(keep)].copy()

    snapshot = build_data_feeder_snapshot(
        frame,
        tickers=symbols,
        as_of=args.as_of or (_quant_payload(payload).get("as_of") or payload.get("as_of")),
        fetch_yfinance=args.fill_yfinance or args.refresh_yfinance,
        refresh_yfinance=args.refresh_yfinance,
        yfinance_max_workers=args.yfinance_workers,
        fetch_price_history=args.fill_price_history or args.refresh_price_history,
        refresh_price_history=args.refresh_price_history,
        price_history_period=args.price_history_period,
        replace_unusable_tickers=not args.keep_unusable_tickers,
    )
    write_data_feeder_snapshot(snapshot, path=args.output, public_path=args.public_output)
    print(
        json.dumps(
            {
                "status": snapshot.get("status"),
                "as_of": snapshot.get("as_of"),
                "ticker_count": snapshot.get("ticker_count"),
                "registry_metric_count": snapshot.get("registry_metric_count"),
                "present_metric_count": snapshot.get("present_metric_count"),
                "average_metric_coverage_pct": snapshot.get("average_metric_coverage_pct"),
                "output": str(args.output),
                "public_output": str(args.public_output),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
