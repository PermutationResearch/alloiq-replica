from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np
import yfinance as yf


def _finite(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pct(value: Any) -> float | None:
    out = _finite(value)
    return None if out is None else out * 100.0


def _ratio(value: Any) -> float | None:
    return _finite(value)


def _compact_info(info: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": info.get("symbol"),
        "name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "currency": info.get("currency"),
        "exchange": info.get("exchange"),
        "quote_type": info.get("quoteType"),
    }


def _history_metrics(ticker: str, period: str = "1y") -> dict[str, Any]:
    hist = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True)
    if hist is None or hist.empty or "Close" not in hist:
        return {"status": "missing_history"}
    close = hist["Close"].dropna()
    volume = hist["Volume"].dropna() if "Volume" in hist else None
    if close.empty:
        return {"status": "missing_history"}
    last = _finite(close.iloc[-1])

    def ret(days: int) -> float | None:
        if len(close) <= days:
            return None
        base = _finite(close.iloc[-days - 1])
        if last is None or base is None or base <= 0:
            return None
        return ((last / base) - 1.0) * 100.0

    daily = close.pct_change().dropna()
    vol = _finite(daily.std() * math.sqrt(252) * 100.0) if len(daily) > 2 else None
    downside = daily[daily < 0]
    downside_vol = _finite(downside.std() * math.sqrt(252) * 100.0) if len(downside) > 2 else None
    dollar_volume = None
    if volume is not None and not volume.empty:
        dollar_volume = _finite((close.tail(20) * volume.tail(20)).mean())
    return {
        "status": "ok",
        "last_price": last,
        "return_5d_pct": ret(5),
        "return_21d_pct": ret(21),
        "return_63d_pct": ret(63),
        "return_126d_pct": ret(126),
        "return_252d_pct": ret(252),
        "realized_vol_1y_pct": vol,
        "downside_vol_1y_pct": downside_vol,
        "avg_20d_dollar_volume": dollar_volume,
    }


@dataclass(frozen=True)
class YFinanceProvider:
    """Small meta-API over yfinance for decision-ready finance objects."""

    history_period: str = "1y"

    def snapshot(self, ticker: str) -> dict[str, Any]:
        symbol = ticker.upper().strip()
        yf_ticker = yf.Ticker(symbol)
        info = yf_ticker.info or {}
        history = _history_metrics(symbol, self.history_period)
        return {
            "status": "ok",
            "source": "yfinance",
            "as_of": datetime.now(timezone.utc).isoformat(),
            "identity": _compact_info(info),
            "price": history,
            "valuation": self.valuation_from_info(info),
            "quality": self.quality_from_info(info),
            "growth": self.growth_from_info(info),
            "balance_sheet_risk": self.balance_sheet_risk_from_info(info),
            "factor_inputs": self.factor_inputs_from_blocks(info, history),
            "grounding_policy": {
                "structured_data": "pricing, ratios, shares, and fundamentals come only from yfinance",
                "web_grounding": "disabled by default; use only for qualitative catalyst context",
            },
        }

    def valuation_from_info(self, info: dict[str, Any]) -> dict[str, Any]:
        return {
            "market_cap": _finite(info.get("marketCap")),
            "enterprise_value": _finite(info.get("enterpriseValue")),
            "trailing_pe": _ratio(info.get("trailingPE")),
            "forward_pe": _ratio(info.get("forwardPE")),
            "peg_ratio": _ratio(info.get("pegRatio")),
            "price_to_book": _ratio(info.get("priceToBook")),
            "price_to_sales_ttm": _ratio(info.get("priceToSalesTrailing12Months")),
            "ev_to_revenue": _ratio(info.get("enterpriseToRevenue")),
            "ev_to_ebitda": _ratio(info.get("enterpriseToEbitda")),
            "dividend_yield_pct": _pct(info.get("dividendYield")),
            "beta": _ratio(info.get("beta")),
        }

    def quality_from_info(self, info: dict[str, Any]) -> dict[str, Any]:
        return {
            "gross_margin_pct": _pct(info.get("grossMargins")),
            "operating_margin_pct": _pct(info.get("operatingMargins")),
            "profit_margin_pct": _pct(info.get("profitMargins")),
            "ebitda_margin_pct": _pct(info.get("ebitdaMargins")),
            "return_on_equity_pct": _pct(info.get("returnOnEquity")),
            "return_on_assets_pct": _pct(info.get("returnOnAssets")),
            "operating_cashflow": _finite(info.get("operatingCashflow")),
            "free_cashflow": _finite(info.get("freeCashflow")),
        }

    def growth_from_info(self, info: dict[str, Any]) -> dict[str, Any]:
        return {
            "revenue_growth_pct": _pct(info.get("revenueGrowth")),
            "earnings_growth_pct": _pct(info.get("earningsGrowth")),
            "revenue_per_share": _finite(info.get("revenuePerShare")),
            "trailing_eps": _finite(info.get("trailingEps")),
            "forward_eps": _finite(info.get("forwardEps")),
        }

    def balance_sheet_risk_from_info(self, info: dict[str, Any]) -> dict[str, Any]:
        total_debt = _finite(info.get("totalDebt"))
        cash = _finite(info.get("totalCash"))
        market_cap = _finite(info.get("marketCap"))
        return {
            "total_debt": total_debt,
            "cash": cash,
            "net_debt": None if total_debt is None or cash is None else total_debt - cash,
            "debt_to_equity": _ratio(info.get("debtToEquity")),
            "current_ratio": _ratio(info.get("currentRatio")),
            "quick_ratio": _ratio(info.get("quickRatio")),
            "net_debt_to_market_cap": None
            if total_debt is None or cash is None or not market_cap
            else (total_debt - cash) / market_cap,
        }

    def factor_inputs_from_blocks(self, info: dict[str, Any], history: dict[str, Any]) -> dict[str, Any]:
        valuation = self.valuation_from_info(info)
        quality = self.quality_from_info(info)
        growth = self.growth_from_info(info)
        risk = self.balance_sheet_risk_from_info(info)
        return {
            "value": {
                "forward_pe": valuation["forward_pe"],
                "price_to_book": valuation["price_to_book"],
                "ev_to_ebitda": valuation["ev_to_ebitda"],
            },
            "quality": {
                "gross_margin_pct": quality["gross_margin_pct"],
                "return_on_equity_pct": quality["return_on_equity_pct"],
                "free_cashflow": quality["free_cashflow"],
            },
            "growth": growth,
            "momentum": {
                "return_21d_pct": history.get("return_21d_pct"),
                "return_63d_pct": history.get("return_63d_pct"),
                "return_126d_pct": history.get("return_126d_pct"),
            },
            "volatility": {
                "realized_vol_1y_pct": history.get("realized_vol_1y_pct"),
                "downside_vol_1y_pct": history.get("downside_vol_1y_pct"),
            },
            "liquidity": {
                "avg_20d_dollar_volume": history.get("avg_20d_dollar_volume"),
            },
            "leverage": {
                "debt_to_equity": risk["debt_to_equity"],
                "net_debt_to_market_cap": risk["net_debt_to_market_cap"],
            },
        }

    def compare(self, tickers: list[str]) -> dict[str, Any]:
        rows = [self.snapshot(ticker) for ticker in tickers]
        return {
            "status": "ok",
            "source": "yfinance",
            "symbols": [row["identity"].get("symbol") or ticker.upper() for row, ticker in zip(rows, tickers)],
            "rows": rows,
            "cross_section": cross_section_scores(rows),
        }


def _rank_score(values: list[float | None], *, lower_is_better: bool = False) -> list[float | None]:
    finite = [(i, v) for i, v in enumerate(values) if v is not None and math.isfinite(v)]
    if not finite:
        return [None for _ in values]
    finite.sort(key=lambda item: item[1], reverse=not lower_is_better)
    denom = max(1, len(finite) - 1)
    scores: list[float | None] = [None for _ in values]
    for rank, (idx, _) in enumerate(finite):
        scores[idx] = round(100.0 * (1.0 - rank / denom), 2)
    return scores


def cross_section_scores(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    forward_pe = [row["valuation"].get("forward_pe") for row in rows]
    roe = [row["quality"].get("return_on_equity_pct") for row in rows]
    growth = [row["growth"].get("revenue_growth_pct") for row in rows]
    momentum = [row["price"].get("return_63d_pct") for row in rows]
    vol = [row["price"].get("realized_vol_1y_pct") for row in rows]
    liquidity = [row["price"].get("avg_20d_dollar_volume") for row in rows]

    value_scores = _rank_score(forward_pe, lower_is_better=True)
    quality_scores = _rank_score(roe)
    growth_scores = _rank_score(growth)
    momentum_scores = _rank_score(momentum)
    volatility_scores = _rank_score(vol, lower_is_better=True)
    liquidity_scores = _rank_score(liquidity)

    out = []
    for idx, row in enumerate(rows):
        factors = {
            "value": value_scores[idx],
            "quality": quality_scores[idx],
            "growth": growth_scores[idx],
            "momentum": momentum_scores[idx],
            "volatility": volatility_scores[idx],
            "liquidity": liquidity_scores[idx],
        }
        finite = [v for v in factors.values() if v is not None]
        out.append(
            {
                "symbol": row["identity"].get("symbol"),
                "factor_scores": factors,
                "composite_score": None if not finite else round(float(np.mean(finite)), 2),
                "normalization": "cross_section_rank_0_100",
            }
        )
    return out
