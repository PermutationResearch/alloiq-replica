#!/usr/bin/env python3
"""Build the offline supervised ranker artifact."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from invest.learning.supervised_ranker import (
    DEFAULT_HORIZONS,
    DEFAULT_FALLBACK_BENCHMARKS,
    DEFAULT_MAX_TRAINING_ROWS_OUTPUT,
    DEFAULT_MIN_TRAINING_ROWS,
    SUPERVISED_RANKER_PATH,
    TRAINING_ROWS_PATH,
    YFINANCE_PRICE_CACHE_PATH,
    build_and_write_supervised_ranker,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build supervised forward-alpha ranker from local artifacts.")
    parser.add_argument("--quant-dir", type=Path, default=None, help="Directory containing quant lane artifacts.")
    parser.add_argument("--price-dir", type=Path, default=None, help="Directory containing price lane artifacts.")
    parser.add_argument("--output", type=Path, default=SUPERVISED_RANKER_PATH, help="Ranker JSON output path.")
    parser.add_argument(
        "--training-rows-output",
        type=Path,
        default=TRAINING_ROWS_PATH,
        help="JSONL output for leakage-auditable training rows.",
    )
    parser.add_argument(
        "--min-training-rows",
        type=int,
        default=DEFAULT_MIN_TRAINING_ROWS,
        help="Minimum labeled examples required per horizon before fitting.",
    )
    parser.add_argument(
        "--max-training-row-output",
        type=int,
        default=DEFAULT_MAX_TRAINING_ROWS_OUTPUT,
        help="Maximum JSONL training rows to write for audit. Use --full-training-rows for all rows.",
    )
    parser.add_argument(
        "--full-training-rows",
        action="store_true",
        help="Write every row to the JSONL audit file instead of the capped sample.",
    )
    parser.add_argument("--benchmark", default="SPY", help="Benchmark symbol for forward alpha labels.")
    parser.add_argument(
        "--fallback-benchmarks",
        default=",".join(DEFAULT_FALLBACK_BENCHMARKS),
        help="Comma-separated fallback benchmark symbols when the primary benchmark is unavailable.",
    )
    parser.add_argument(
        "--no-yfinance",
        action="store_true",
        help="Disable yfinance adjusted-close backfill and use only local price artifacts.",
    )
    parser.add_argument(
        "--refresh-yfinance",
        action="store_true",
        help="Ignore the local yfinance cache and fetch adjusted closes again.",
    )
    parser.add_argument(
        "--yfinance-cache",
        type=Path,
        default=YFINANCE_PRICE_CACHE_PATH,
        help="Adjusted-close cache path used for yfinance backfill.",
    )
    parser.add_argument(
        "--horizons",
        default=",".join(str(horizon) for horizon in DEFAULT_HORIZONS),
        help="Comma-separated business-day forward horizons.",
    )
    args = parser.parse_args()
    horizons = tuple(int(part.strip()) for part in args.horizons.split(",") if part.strip())
    fallback_benchmarks = tuple(part.strip().upper() for part in args.fallback_benchmarks.split(",") if part.strip())
    artifact = build_and_write_supervised_ranker(
        quant_dir=args.quant_dir,
        price_dir=args.price_dir,
        output_path=args.output,
        training_rows_path=args.training_rows_output,
        horizons=horizons,
        benchmark_symbol=args.benchmark,
        fallback_benchmark_symbols=fallback_benchmarks,
        min_training_rows=args.min_training_rows,
        max_training_rows_output=None if args.full_training_rows else args.max_training_row_output,
        use_yfinance_backfill=not args.no_yfinance,
        yfinance_cache_path=args.yfinance_cache,
        yfinance_refresh=args.refresh_yfinance,
    )
    summary = {
        "status": artifact.get("status"),
        "trained_horizons": (artifact.get("training") or {}).get("trained_horizons"),
        "feature_rows": (artifact.get("training") or {}).get("feature_rows"),
        "labeled_rows_by_horizon": (artifact.get("training") or {}).get("labeled_rows_by_horizon"),
        "predictions": len(artifact.get("predictions") or []),
        "artifact_path": artifact.get("artifact_path"),
        "training_rows_path": artifact.get("training_rows_path"),
        "training_rows_written": artifact.get("training_rows_written"),
        "training_rows_output_is_sample": artifact.get("training_rows_output_is_sample"),
        "yfinance_backfill": artifact.get("yfinance_backfill"),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
