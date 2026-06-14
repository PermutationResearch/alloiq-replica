#!/usr/bin/env python3
"""Build a Toraniko factor-risk snapshot from normalized THELMA inputs."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import polars as pl
from toraniko.model import estimate_factor_returns
from toraniko.styles import center_xsection, factor_sze

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invest.io import atomic_write_json  # noqa: E402


STYLE_MAP = {
    "market": "MKTBETA",
    "MOM11M": "MOM11M",
    "PASSOWN": "PASSOWN",
    "QUALITY_VALUE": "QUALITY_VALUE",
    "SIZE": "SIZE",
}


def _finite(value: object, default: float | None = None) -> float | None:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if math.isnan(out) or math.isinf(out):
        return default
    return out


def _sector_name(value: object) -> str:
    raw = str(value or "Unmapped").strip() or "Unmapped"
    return "".join(ch if ch.isalnum() else "_" for ch in raw).strip("_") or "Unmapped"


def build_snapshot(input_path: Path, output_path: Path) -> dict:
    payload = json.loads(input_path.read_text())
    as_of = payload.get("as_of") or ""
    rows = []
    for row in payload.get("rows") or []:
        market_cap = _finite(row.get("market_cap"))
        asset_return = _finite(row.get("return_21d_pct"))
        if not market_cap or market_cap <= 0 or asset_return is None:
            continue
        inst = max(0.0, min(1.0, _finite(row.get("held_percent_institutions"), 0.0) or 0.0))
        insider = max(0.0, min(0.95, _finite(row.get("held_percent_insiders"), 0.0) or 0.0))
        manager_count = max(0.0, _finite(row.get("manager_count"), 0.0) or 0.0)
        etf_issuer_ownership_pct = _finite(row.get("etf_issuer_ownership_pct"), None)
        etf_issuer_weight_pct = _finite(row.get("etf_issuer_weight_pct"), None)
        etf_issuer_fund_count = max(0.0, _finite(row.get("etf_issuer_fund_count"), 0.0) or 0.0)
        fallback_raw = (inst * max(0.2, 1.0 - insider)) + min(0.45, math.log(market_cap) / 72.0) - min(0.18, manager_count / 90.0)
        if etf_issuer_ownership_pct is not None and etf_issuer_fund_count > 0:
            ownership_component = min(2.75, math.log1p(max(0.0, etf_issuer_ownership_pct)) * 1.25)
            weight_component = min(0.85, math.log1p(max(0.0, etf_issuer_weight_pct or 0.0)) / 3.0)
            breadth_component = min(0.45, etf_issuer_fund_count / 18.0)
            passive_raw = ownership_component + weight_component + breadth_component + fallback_raw * 0.25
            passown_source = "ETF issuer holdings + institutional fallback"
        else:
            passive_raw = fallback_raw
            passown_source = "THELMA institutional/free-float/size proxy"
        rows.append(
            {
                "date": as_of,
                "symbol": str(row.get("symbol") or "").upper(),
                "asset_returns": asset_return,
                "market_cap": market_cap,
                "sector": _sector_name(row.get("sector")),
                "mom_raw": _finite(row.get("momentum_score"), 0.0) or 0.0,
                "quality_value_raw": _finite(row.get("quality_value_score"), 0.0) or 0.0,
                "passown_raw": passive_raw,
                "held_percent_institutions": inst,
                "held_percent_insiders": insider,
                "etf_issuer_ownership_pct": etf_issuer_ownership_pct,
                "etf_issuer_weight_pct": etf_issuer_weight_pct,
                "etf_issuer_fund_count": etf_issuer_fund_count,
                "passown_source": passown_source,
            }
        )
    if len(rows) < 40:
        raise SystemExit(f"Need at least 40 rows for Toraniko snapshot, got {len(rows)}")

    base = pl.DataFrame(rows)
    mkt_cap_df = base.select("date", "symbol", "market_cap")
    size_df = factor_sze(mkt_cap_df).collect().with_columns((-pl.col("sze_score")).alias("SIZE")).select("date", "symbol", "SIZE")
    sector_names = sorted(base["sector"].unique().to_list())
    sector_df = base.select("date", "symbol", "sector").with_columns(
        *[(pl.col("sector") == sector).cast(pl.Float64).alias(sector) for sector in sector_names]
    ).drop("sector")
    style_df = (
        base.join(size_df, on=["date", "symbol"])
        .with_columns(
            center_xsection("mom_raw", "date", True).alias("MOM11M"),
            center_xsection("quality_value_raw", "date", True).alias("QUALITY_VALUE"),
            center_xsection("passown_raw", "date", True).alias("PASSOWN"),
        )
        .select("date", "symbol", "MOM11M", "PASSOWN", "QUALITY_VALUE", "SIZE")
    )
    returns_df = base.select("date", "symbol", "asset_returns")

    factor_df, residual_df = estimate_factor_returns(
        returns_df,
        mkt_cap_df,
        sector_df,
        style_df,
        winsor_factor=0.1,
        residualize_styles=True,
    )
    factor_row = factor_df.row(0, named=True)
    residual_row = residual_df.row(0, named=True)
    actual = {row["symbol"]: float(row["asset_returns"]) for row in rows}
    residuals = {sym: round(float(value), 4) for sym, value in residual_row.items() if sym != "date" and value is not None}
    predicted = {sym: round(actual[sym] - residuals.get(sym, 0.0), 4) for sym in actual if sym in residuals}
    style_rows = style_df.to_dicts()
    exposures = {
        row["symbol"]: {
            "MOM11M": round(float(row["MOM11M"]), 4),
            "PASSOWN": round(float(row["PASSOWN"]), 4),
            "QUALITY_VALUE": round(float(row["QUALITY_VALUE"]), 4),
            "SIZE": round(float(row["SIZE"]), 4),
        }
        for row in style_rows
    }

    y = np.array([actual[sym] for sym in predicted])
    e = np.array([residuals[sym] for sym in predicted])
    tss = float(np.sum((y - y.mean()) ** 2)) or 1.0
    r_squared = 1.0 - float(np.sum(e ** 2)) / tss
    factor_returns = {}
    sector_factor_returns = {}
    for key, value in factor_row.items():
        if key == "date":
            continue
        mapped = STYLE_MAP.get(key)
        if mapped:
            factor_returns[mapped] = round(float(value), 4)
        else:
            sector_factor_returns[key] = round(float(value), 4)

    snapshot = {
        "provider": "toraniko",
        "schema_version": "thelma-risk-provider-v1",
        "status": "active",
        "as_of": as_of,
        "horizon": "1m",
        "sample_size": len(rows),
        "regression": {
            "status": "ok",
            "provider": "toraniko",
            "sample_size": len(rows),
            "r_squared": round(max(-1.0, min(1.0, r_squared)), 4),
            "factor_returns": factor_returns,
            "sector_factor_returns": sector_factor_returns,
            "residuals": residuals,
            "predicted_returns": predicted,
        },
        "symbol_exposures": exposures,
        "passive_ownership_proxy": {
            row["symbol"]: {
                "source": row["passown_source"],
                "held_percent_institutions": row["held_percent_institutions"],
                "held_percent_insiders": row["held_percent_insiders"],
                "etf_issuer_ownership_pct": row["etf_issuer_ownership_pct"],
                "etf_issuer_weight_pct": row["etf_issuer_weight_pct"],
                "etf_issuer_fund_count": row["etf_issuer_fund_count"],
                "proxy_exposure": exposures[row["symbol"]]["PASSOWN"],
            }
            for row in rows
            if row["symbol"] in exposures
        },
        "notes": [
            "Toraniko estimated market, sector, style factor returns from THELMA's current cross-section.",
            "PASSOWN uses public ETF issuer holdings when available, with institutional/free-float/size as fallback coverage.",
        ],
    }
    atomic_write_json(output_path, snapshot, indent=2)
    return snapshot


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: toraniko-risk-runner.py INPUT_JSON OUTPUT_JSON")
    snapshot = build_snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"Wrote Toraniko snapshot: {snapshot['sample_size']} rows, R2 {snapshot['regression']['r_squared']}")


if __name__ == "__main__":
    main()
