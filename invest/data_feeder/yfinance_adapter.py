"""Small yfinance source adapter for the metric feeder."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Iterable

import numpy as np
import pandas as pd
import yfinance as yf

from invest.data_feeder.cache import is_missing_value, json_safe
from invest.data_feeder.registry import MetricDefinition


DEFAULT_YFINANCE_TTL_DAYS = 7.0


def _finite_float(value: Any) -> float:
    try:
        val = float(value)
    except Exception:
        return float("nan")
    return val if math.isfinite(val) else float("nan")


def _first_statement_value(frame: pd.DataFrame | None, keys: Iterable[str]) -> Any:
    if frame is None or getattr(frame, "empty", True):
        return None
    for key in keys:
        if key in frame.index:
            values = pd.to_numeric(frame.loc[key], errors="coerce").dropna()
            if not values.empty:
                return json_safe(values.iloc[0])
    return None


def _statement_values(frame: pd.DataFrame | None, keys: Iterable[str], *, limit: int = 2) -> list[float]:
    if frame is None or getattr(frame, "empty", True):
        return []
    for key in keys:
        if key in frame.index:
            values = pd.to_numeric(frame.loc[key], errors="coerce").dropna()
            return [float(value) for value in values.iloc[:limit] if np.isfinite(float(value))]
    return []


class YFinanceMetricAdapter:
    """Extract registry-defined fields from yfinance info/statements."""

    def __init__(self, *, ttl_days: float = DEFAULT_YFINANCE_TTL_DAYS, request_interval: float = 0.25):
        self.ttl_days = ttl_days
        self.request_interval = request_interval
        self._last_request = 0.0

    def _throttle(self) -> None:
        now = time.monotonic()
        wait = self.request_interval - (now - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def fundamentals(self, ticker_symbol: str, *, refresh: bool = False) -> dict[str, Any]:
        from invest.quant.fundamentals_cache import load_cached, store

        cached = None if refresh else load_cached(ticker_symbol, self.ttl_days)
        if cached is not None:
            return cached
        self._throttle()
        ticker = yf.Ticker(ticker_symbol)
        bundle = {
            "info": ticker.info or {},
            "financials": ticker.financials,
            "balance_sheet": ticker.balance_sheet,
            "cashflow": ticker.cashflow,
            "quarterly_financials": ticker.quarterly_financials,
            "quarterly_balance_sheet": ticker.quarterly_balance_sheet,
            "quarterly_cashflow": ticker.quarterly_cashflow,
        }
        store(ticker_symbol, bundle)
        return bundle

    def extract_metric(self, definition: MetricDefinition, bundle: dict[str, Any]) -> Any:
        meta = dict(definition.yfinance or {})
        info = bundle.get("info") or {}
        if "info_field" in meta:
            value = info.get(meta["info_field"])
            if meta.get("scale") == "percent_from_ratio" and not is_missing_value(value):
                value = _finite_float(value) * 100.0
            return json_safe(value)

        if "statement" in meta:
            statement = bundle.get(str(meta["statement"]))
            return _first_statement_value(statement, meta.get("fields") or [])

        if "derived" in meta:
            return json_safe(self._derive(str(meta["derived"]), bundle))

        return None

    def _derive(self, key: str, bundle: dict[str, Any]) -> Any:
        info = bundle.get("info") or {}
        bs = bundle.get("balance_sheet")
        cf = bundle.get("cashflow")
        fin = bundle.get("financials")

        total_assets = _finite_float(_first_statement_value(bs, ["Total Assets", "TotalAssets"]))
        total_liab = _finite_float(_first_statement_value(bs, ["Total Liabilities Net Minority Interest", "Total Liab", "TotalLiabilitiesNetMinorityInterest"]))
        equity = _finite_float(_first_statement_value(bs, ["Stockholders Equity", "Total Stockholder Equity", "StockholdersEquity"]))
        current_liab = _finite_float(_first_statement_value(bs, ["Current Liabilities", "Total Current Liabilities", "CurrentLiabilities"]))
        cash = _finite_float(_first_statement_value(bs, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments", "CashAndCashEquivalents"]))
        ebit = _finite_float(_first_statement_value(fin, ["EBIT", "Operating Income", "OperatingIncome"]))
        revenue = _finite_float(_first_statement_value(fin, ["Total Revenue", "TotalRevenue"]))
        net_income = _finite_float(_first_statement_value(fin, ["Net Income", "NetIncome"]))
        intangible_assets = _finite_float(_first_statement_value(bs, ["Intangible Assets", "IntangibleAssets"]))
        goodwill = _finite_float(_first_statement_value(bs, ["Goodwill"]))
        current_assets = _finite_float(_first_statement_value(bs, ["Current Assets", "Total Current Assets", "CurrentAssets"]))
        market_cap = _finite_float(info.get("marketCap"))
        enterprise_value = _finite_float(info.get("enterpriseValue"))
        fcf = _finite_float(
            _first_statement_value(cf, ["Free Cash Flow", "FreeCashFlow"])
            or info.get("freeCashflow")
        )
        price = _finite_float(info.get("currentPrice") or info.get("regularMarketPrice"))
        eps = _finite_float(info.get("trailingEps"))
        trailing_pe = _finite_float(info.get("trailingPE"))

        if key == "cash_ratio" and current_liab:
            return cash / current_liab
        if key == "total_noncurrent_assets":
            return total_assets - current_assets
        if key == "total_noncurrent_liabilities":
            return total_liab - current_liab
        if key == "total_liabilities_and_equity":
            return total_liab + equity
        if key == "equity_to_total_assets" and total_assets:
            return equity / total_assets
        if key == "debt_ratio" and total_assets:
            return total_liab / total_assets
        if key == "liabilities_to_equity" and equity:
            return total_liab / equity
        if key == "roce":
            capital_employed = total_assets - current_liab
            return (ebit / capital_employed) * 100.0 if capital_employed else np.nan
        if key == "tangible_book_value":
            intangibles = sum(v for v in (intangible_assets, goodwill) if np.isfinite(v))
            return total_assets - total_liab - intangibles
        if key == "return_on_tangible_equity":
            intangibles = sum(v for v in (intangible_assets, goodwill) if np.isfinite(v))
            tangible_equity = total_assets - total_liab - intangibles
            return (net_income / tangible_equity) * 100.0 if tangible_equity else np.nan
        if key == "fcf_yield" and market_cap:
            return (fcf / market_cap) * 100.0
        if key == "earnings_yield":
            if trailing_pe and trailing_pe > 0:
                return 100.0 / trailing_pe
            return (eps / price) * 100.0 if price else np.nan
        if key == "ev_fcf" and fcf:
            return enterprise_value / fcf
        if key == "earnings_price_ratio":
            earnings_yield = self._derive("earnings_yield", bundle)
            return earnings_yield / 100.0 if earnings_yield else np.nan
        if key == "book_to_market_ratio" and market_cap:
            return equity / market_cap
        if key == "sales_per_share":
            shares = _finite_float(info.get("sharesOutstanding"))
            return revenue / shares if shares else np.nan
        if key == "fcf_per_share":
            shares = _finite_float(info.get("sharesOutstanding"))
            return fcf / shares if shares else np.nan
        if key == "q_score":
            quick = _finite_float(info.get("quickRatio"))
            return min(quick / 5.0, 1.0) if np.isfinite(quick) else np.nan
        if key == "coverage_score":
            interest_expense = _finite_float(_first_statement_value(fin, ["Interest Expense", "InterestExpense"]))
            coverage = ebit / abs(interest_expense) if interest_expense else np.nan
            return min(coverage / 10.0, 1.0) if np.isfinite(coverage) else np.nan
        if key == "carry":
            earnings_yield = self._derive("earnings_yield", bundle)
            fcf_yield = self._derive("fcf_yield", bundle)
            values = [v for v in (earnings_yield, fcf_yield) if np.isfinite(_finite_float(v))]
            return float(np.mean(values)) if values else np.nan
        if key == "rd_to_gross_profit_2y_avg":
            rd_values = _statement_values(
                fin,
                ["Research And Development", "Research Development", "ResearchAndDevelopment"],
                limit=2,
            )
            gross_values = _statement_values(fin, ["Gross Profit", "GrossProfit"], limit=2)
            ratios = [
                rd / gross
                for rd, gross in zip(rd_values, gross_values)
                if np.isfinite(rd) and np.isfinite(gross) and gross
            ]
            return float(np.mean(ratios)) if ratios else np.nan
        return None

    def fetch_ticker_metrics(
        self,
        ticker_symbol: str,
        definitions: Iterable[MetricDefinition],
        *,
        refresh: bool = False,
    ) -> tuple[str, dict[str, Any], str | None]:
        try:
            bundle = self.fundamentals(ticker_symbol, refresh=refresh)
            values = {
                definition.key: self.extract_metric(definition, bundle)
                for definition in definitions
                if definition.yfinance
            }
            return ticker_symbol.upper(), values, None
        except Exception as exc:
            return ticker_symbol.upper(), {}, str(exc)


def fetch_yfinance_metric_frame(
    tickers: Iterable[str],
    definitions: Iterable[MetricDefinition],
    *,
    refresh: bool = False,
    max_workers: int = 4,
    ttl_days: float = DEFAULT_YFINANCE_TTL_DAYS,
) -> tuple[pd.DataFrame, dict[str, str]]:
    adapter = YFinanceMetricAdapter(ttl_days=ttl_days)
    symbols = [str(t).upper().strip() for t in tickers if str(t).strip()]
    yf_defs = [definition for definition in definitions if definition.yfinance]
    rows: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    if not symbols or not yf_defs:
        return pd.DataFrame(), errors
    workers = max(1, int(max_workers or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(adapter.fetch_ticker_metrics, symbol, yf_defs, refresh=refresh): symbol
            for symbol in symbols
        }
        for future in as_completed(futures):
            symbol, values, error = future.result()
            if error:
                errors[symbol] = error
            row = {"Ticker": symbol}
            row.update(values)
            rows.append(row)
    return pd.DataFrame(rows), errors
