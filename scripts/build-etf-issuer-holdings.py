#!/usr/bin/env python3
"""Fetch public ETF issuer holdings used by the PASSOWN factor."""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invest.io import atomic_write_json  # noqa: E402

PUBLIC_DATA = ROOT / "public" / "data" / "latest.json"
DATA_LATEST = ROOT / "data" / "latest.json"
OUTPUT = ROOT / "data" / "risk_model" / "etf_issuer_holdings" / "latest.json"

SPDR_BASE_URL = (
    "https://www.ssga.com/us/en/intermediary/etfs/library-content/products/"
    "fund-data/etfs/us/holdings-daily-us-en-{ticker}.xlsx"
)

SPDR_FUNDS = [
    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "category": "large_cap_core"},
    {"ticker": "SPTM", "name": "SPDR Portfolio S&P 1500 Composite Stock Market ETF", "category": "total_market"},
    {"ticker": "SPLG", "name": "SPDR Portfolio S&P 500 ETF", "category": "large_cap_core"},
    {"ticker": "SPYG", "name": "SPDR Portfolio S&P 500 Growth ETF", "category": "large_cap_growth"},
    {"ticker": "SPYV", "name": "SPDR Portfolio S&P 500 Value ETF", "category": "large_cap_value"},
    {"ticker": "MDY", "name": "SPDR S&P MidCap 400 ETF Trust", "category": "mid_cap_core"},
    {"ticker": "SPMD", "name": "SPDR Portfolio S&P 400 Mid Cap ETF", "category": "mid_cap_core"},
    {"ticker": "SPSM", "name": "SPDR Portfolio S&P 600 Small Cap ETF", "category": "small_cap_core"},
    {"ticker": "DIA", "name": "SPDR Dow Jones Industrial Average ETF Trust", "category": "large_cap_core"},
    {"ticker": "XLC", "name": "Communication Services Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLY", "name": "Consumer Discretionary Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLP", "name": "Consumer Staples Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLE", "name": "Energy Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLF", "name": "Financial Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLV", "name": "Health Care Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLI", "name": "Industrial Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLK", "name": "Technology Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLB", "name": "Materials Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLRE", "name": "Real Estate Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XLU", "name": "Utilities Select Sector SPDR Fund", "category": "sector"},
    {"ticker": "XSD", "name": "SPDR S&P Semiconductor ETF", "category": "sector"},
    {"ticker": "XNTK", "name": "SPDR NYSE Technology ETF", "category": "sector"},
]
MAX_FUND_STALENESS_DAYS = 45


def _finite(value: Any, default: float | None = None) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(out) or math.isinf(out):
        return default
    return out


def _latest_payload() -> dict[str, Any]:
    path = PUBLIC_DATA if PUBLIC_DATA.exists() else DATA_LATEST
    return json.loads(path.read_text())


def _universe(payload: dict[str, Any]) -> set[str]:
    symbols = {
        str(row.get("Ticker") or row.get("symbol") or "").upper()
        for row in (payload.get("quant") or {}).get("rankings") or []
    }
    symbols.update(
        str(row.get("symbol") or "").upper()
        for row in (payload.get("portfolio") or {}).get("by_symbol") or []
    )
    symbols.update(
        str(row.get("symbol") or "").upper()
        for row in ((payload.get("model_targets") or {}).get("rows") or [])
    )
    return {sym for sym in symbols if sym}


def _fundamental_info(symbol: str) -> dict[str, Any]:
    path = ROOT / "data" / "fundamentals" / f"{symbol.upper()}.json"
    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text())
    except Exception:
        return {}
    return obj.get("info") if isinstance(obj, dict) and isinstance(obj.get("info"), dict) else {}


def _shares_outstanding(symbol: str) -> float | None:
    info = _fundamental_info(symbol)
    return _finite(
        info.get("sharesOutstanding")
        or info.get("impliedSharesOutstanding")
        or info.get("floatShares"),
        None,
    )


def _parse_spdr_file(content: bytes, fund: dict[str, str]) -> tuple[list[dict[str, Any]], str]:
    df = pd.read_excel(BytesIO(content), header=None)
    header_matches = df.index[df.iloc[:, 0].astype(str).str.strip().eq("Name")].tolist()
    if not header_matches:
        raise ValueError(f"No holdings header found for {fund['ticker']}")
    header = header_matches[0]
    preamble = df.iloc[:header, :2].dropna(how="all")
    meta = {
        str(row[0]).rstrip(":").strip(): row[1]
        for _, row in preamble.iterrows()
        if pd.notna(row[0]) and pd.notna(row[1])
    }
    as_of_raw = str(meta.get("Holdings") or "").split("As of")[-1].strip()
    as_of = datetime.strptime(as_of_raw, "%d-%b-%Y").date().isoformat() if as_of_raw else ""

    holdings = df.iloc[header + 1 :].copy()
    holdings.columns = [str(col).strip() for col in df.iloc[header].tolist()]
    holdings = holdings[holdings["Ticker"].notna()]
    rows: list[dict[str, Any]] = []
    for _, row in holdings.iterrows():
        ticker = str(row.get("Ticker") or "").strip().upper()
        if not ticker or ticker == "-":
            continue
        rows.append(
            {
                "symbol": ticker,
                "name": str(row.get("Name") or "").strip(),
                "fund": fund["ticker"],
                "issuer": "State Street SPDR",
                "category": fund["category"],
                "weight_pct": _finite(row.get("Weight"), 0.0) or 0.0,
                "shares_held": _finite(row.get("Shares Held"), 0.0) or 0.0,
                "source_url": SPDR_BASE_URL.format(ticker=fund["ticker"].lower()),
                "as_of": as_of,
            }
        )
    return rows, as_of


def _fetch_spdr_holdings(fund: dict[str, str], session: requests.Session) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    url = SPDR_BASE_URL.format(ticker=fund["ticker"].lower())
    response = session.get(url, timeout=45)
    response.raise_for_status()
    rows, as_of = _parse_spdr_file(response.content, fund)
    return rows, {
        "ticker": fund["ticker"],
        "issuer": "State Street SPDR",
        "name": fund["name"],
        "category": fund["category"],
        "as_of": as_of,
        "holding_count": len(rows),
        "source_url": url,
        "status": "active",
    }


def build_snapshot() -> dict[str, Any]:
    payload = _latest_payload()
    universe = _universe(payload)
    session = requests.Session()
    session.headers.update({"User-Agent": "THELMA risk-model research snapshot"})

    fetched_rows: list[dict[str, Any]] = []
    funds: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for fund in SPDR_FUNDS:
        try:
            rows, fund_meta = _fetch_spdr_holdings(fund, session)
            funds.append(fund_meta)
            fetched_rows.extend(row for row in rows if row["symbol"] in universe)
        except Exception as exc:
            errors.append({"ticker": fund["ticker"], "error": f"{type(exc).__name__}: {exc}"})

    parsed_dates = [
        datetime.fromisoformat(str(fund["as_of"])).date()
        for fund in funds
        if fund.get("as_of")
    ]
    latest_fund_date = max(parsed_dates) if parsed_dates else None
    fresh_funds = set()
    for fund in funds:
        if not latest_fund_date or not fund.get("as_of"):
            fund["status"] = "stale_excluded"
            continue
        as_of = datetime.fromisoformat(str(fund["as_of"])).date()
        age_days = (latest_fund_date - as_of).days
        fund["age_days_vs_latest"] = age_days
        if age_days <= MAX_FUND_STALENESS_DAYS:
            fresh_funds.add(fund["ticker"])
            fund["status"] = "active"
        else:
            fund["status"] = "stale_excluded"
            errors.append(
                {
                    "ticker": fund["ticker"],
                    "error": f"Excluded stale holdings: {fund['as_of']} is {age_days} days older than latest {latest_fund_date.isoformat()}",
                }
            )
    all_rows = [row for row in fetched_rows if row["fund"] in fresh_funds]

    by_symbol: dict[str, dict[str, Any]] = {}
    for symbol in sorted(universe):
        rows = [row for row in all_rows if row["symbol"] == symbol]
        if not rows:
            continue
        shares_out = _shares_outstanding(symbol)
        shares_held = sum(float(row.get("shares_held") or 0.0) for row in rows)
        issuer_ownership_pct = (shares_held / shares_out) * 100.0 if shares_out else None
        by_symbol[symbol] = {
            "symbol": symbol,
            "source": "ETF issuer holdings",
            "issuer": "State Street SPDR",
            "fund_count": len(rows),
            "funds": sorted(
                [
                    {
                        "fund": row["fund"],
                        "category": row["category"],
                        "weight_pct": round(float(row.get("weight_pct") or 0.0), 4),
                        "shares_held": round(float(row.get("shares_held") or 0.0), 2),
                        "as_of": row.get("as_of"),
                        "source_url": row.get("source_url"),
                    }
                    for row in rows
                ],
                key=lambda item: item["weight_pct"],
                reverse=True,
            ),
            "aggregate_weight_pct": round(sum(float(row.get("weight_pct") or 0.0) for row in rows), 4),
            "shares_held": round(shares_held, 2),
            "shares_outstanding": round(shares_out, 2) if shares_out else None,
            "issuer_ownership_pct": round(issuer_ownership_pct, 4) if issuer_ownership_pct is not None else None,
        }

    as_of_dates = sorted({fund["as_of"] for fund in funds if fund.get("as_of")})
    return {
        "provider": "etf_issuer_holdings",
        "status": "active" if by_symbol else "no_coverage",
        "issuer": "State Street SPDR",
        "as_of": as_of_dates[-1] if as_of_dates else payload.get("as_of"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "coverage": {
            "fund_count": len(fresh_funds),
            "configured_fund_count": len(SPDR_FUNDS),
            "symbol_count": len(by_symbol),
            "universe_count": len(universe),
            "coverage_pct": round((len(by_symbol) / len(universe)) * 100.0, 2) if universe else 0.0,
            "max_fund_staleness_days": MAX_FUND_STALENESS_DAYS,
        },
        "funds": funds,
        "by_symbol": by_symbol,
        "errors": errors,
        "notes": [
            "PASSOWN uses current public SPDR issuer holdings where available.",
            "Institutional/free-float/size remains a fallback for symbols outside the issuer-file coverage set.",
        ],
    }


def main() -> None:
    snapshot = build_snapshot()
    atomic_write_json(OUTPUT, snapshot, indent=2)
    coverage = snapshot["coverage"]
    print(
        "Wrote ETF issuer holdings snapshot: "
        f"{coverage['symbol_count']}/{coverage['universe_count']} symbols, "
        f"{coverage['fund_count']} funds"
    )
    if snapshot.get("errors"):
        print(f"ETF fetch warnings: {len(snapshot['errors'])}")


if __name__ == "__main__":
    main()
