"""Price-history source adapter for data-feeder metrics."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

from invest.config import DATA_DIR
from invest.data_feeder.cache import is_missing_value, json_safe
from invest.data_feeder.registry import MetricDefinition


LEARNING_CLOSE_CACHE_PATH = DATA_DIR / "learning" / "yfinance_adjusted_close_cache.json"

SECTOR_ETF_MAP = {
    "Technology": "XLK",
    "Consumer Cyclical": "XLY",
    "Communication Services": "XLC",
    "Financial Services": "XLF",
    "Industrials": "XLI",
    "Basic Materials": "XLB",
    "Energy": "XLE",
    "Real Estate": "XLRE",
    "Healthcare": "XLV",
    "Consumer Defensive": "XLP",
    "Utilities": "XLU",
}
FACTOR_ETFS = [
    "SPY",
    "QQQ",
    "IWM",
    "DIA",
    "EEM",
    "EFA",
    "IVE",
    "IVW",
    "MDY",
    "MTUM",
    "RSP",
    "QUAL",
    "SIZE",
    "USMV",
    "GLD",
    "TLT",
    "DBC",
]
BENCHMARK_SYMBOLS = tuple(dict.fromkeys([*SECTOR_ETF_MAP.values(), *FACTOR_ETFS]))

PRICE_HISTORY_METRICS = {
    "AR_Coeff",
    "Best_Factor",
    "Beta_Down_Market",
    "Beta_Up_Market",
    "CS_Mean_Reversion",
    "Correlation_Score",
    "Dollar_Volume_90D",
    "Hurst_Exponent",
    "Log_Log_Utility",
    "Momentum",
    "Return_5d",
    "Return_10d",
    "Return_21d",
    "Return_63d",
    "Return_126d",
    "Return_252d",
    "Rolling_Market_Correlation",
    "Stop_Loss_Impact",
    "Top_Correlated_ETF",
    "Top_Correlated_ETF_Correlation",
    "Trend",
    "Vol_Autocorr",
}

FACTOR_DERIVED_METRICS = {
    "Earnings_Growth_Rate_5y",
    "Growth",
    "Meets_Triple_Rule",
    "Peter_Lynch_Fair_Value",
    "Peter_Lynch_Fair_Value_Upside",
    "Profitability_Factor",
    "Relative_Carry",
    "Risk_Flag",
    "Value_Factor",
    "Vision",
}

ALL_DERIVED_METRICS = PRICE_HISTORY_METRICS | FACTOR_DERIVED_METRICS


def _safe_float(value: Any) -> float | None:
    if is_missing_value(value):
        return None
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _json_float(value: Any) -> Any:
    val = _safe_float(value)
    return json_safe(val) if val is not None else None


def _symbol(value: Any) -> str:
    return str(value or "").upper().strip()


def _clean_history(frame: pd.DataFrame | None) -> pd.DataFrame:
    if frame is None or frame.empty or "Close" not in frame.columns:
        return pd.DataFrame()
    out = frame.copy()
    out["Close"] = pd.to_numeric(out["Close"], errors="coerce")
    out = out.dropna(subset=["Close"])
    if "Volume" not in out.columns:
        out["Volume"] = np.nan
    else:
        out["Volume"] = pd.to_numeric(out["Volume"], errors="coerce")
    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, errors="coerce")
    out = out.loc[out.index.notna()].sort_index()
    try:
        if out.index.tz is not None:
            out.index = out.index.tz_convert(None)
    except Exception:
        try:
            out.index = out.index.tz_localize(None)
        except Exception:
            pass
    return out[~out.index.duplicated(keep="last")]


def _load_learning_close_histories(symbols: Iterable[str]) -> dict[str, pd.DataFrame]:
    wanted = {_symbol(sym) for sym in symbols if _symbol(sym)}
    if not wanted or not LEARNING_CLOSE_CACHE_PATH.exists():
        return {}
    try:
        payload = json.loads(LEARNING_CLOSE_CACHE_PATH.read_text())
    except Exception:
        return {}
    points: dict[str, list[tuple[pd.Timestamp, float]]] = {sym: [] for sym in wanted}
    for row in payload.get("rows") or []:
        as_of = pd.to_datetime(row.get("as_of"), errors="coerce")
        if pd.isna(as_of):
            continue
        prices = row.get("prices") or {}
        for sym in wanted:
            price = _safe_float(prices.get(sym))
            if price and price > 0:
                points[sym].append((as_of, price))
    histories: dict[str, pd.DataFrame] = {}
    for sym, rows in points.items():
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda item: item[0])
        histories[sym] = _clean_history(
            pd.DataFrame(
                {"Close": [price for _, price in rows], "Volume": np.nan},
                index=[as_of for as_of, _ in rows],
            )
        )
    return histories


def _download_yfinance_histories(
    symbols: Iterable[str],
    *,
    period: str,
    request_interval: float = 0.25,
) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    symbols = sorted({_symbol(sym) for sym in symbols if _symbol(sym)})
    if not symbols:
        return {}, {}
    try:
        import yfinance as yf

        time.sleep(max(0.0, request_interval))
        raw = yf.download(
            tickers=symbols,
            period=period,
            interval="1d",
            auto_adjust=True,
            progress=False,
            group_by="ticker",
            threads=True,
        )
    except Exception as exc:
        return {}, {"__download__": str(exc)}

    if raw is None or raw.empty:
        return {}, {"__download__": "yfinance returned no price history"}

    histories: dict[str, pd.DataFrame] = {}
    if isinstance(raw.columns, pd.MultiIndex):
        first = set(raw.columns.get_level_values(0))
        last = set(raw.columns.get_level_values(-1))
        for sym in symbols:
            sub = pd.DataFrame()
            try:
                if sym in first:
                    sub = raw[sym]
                elif sym in last:
                    sub = raw.xs(sym, axis=1, level=-1)
            except Exception:
                sub = pd.DataFrame()
            hist = _clean_history(sub)
            if not hist.empty:
                histories[sym] = hist
    elif len(symbols) == 1:
        hist = _clean_history(raw)
        if not hist.empty:
            histories[symbols[0]] = hist

    errors = {sym: "missing from yfinance price panel" for sym in symbols if sym not in histories}
    return histories, errors


def _prefer_history(current: pd.DataFrame | None, replacement: pd.DataFrame | None) -> pd.DataFrame:
    current = _clean_history(current)
    replacement = _clean_history(replacement)
    if replacement.empty:
        return current
    if current.empty:
        return replacement
    has_live_volume = "Volume" in replacement.columns and replacement["Volume"].notna().any()
    has_current_volume = "Volume" in current.columns and current["Volume"].notna().any()
    if len(replacement) >= len(current) or (has_live_volume and not has_current_volume):
        return replacement
    return current


def _close(frame: pd.DataFrame) -> pd.Series:
    if frame is None or frame.empty or "Close" not in frame.columns:
        return pd.Series(dtype=float)
    return pd.to_numeric(frame["Close"], errors="coerce").dropna()


def _log_returns(frame: pd.DataFrame) -> pd.Series:
    close = _close(frame)
    if len(close) < 2:
        return pd.Series(dtype=float)
    close = close[close > 0]
    ratio = close / close.shift(1)
    ratio = ratio[(ratio > 0) & np.isfinite(ratio)]
    if ratio.empty:
        return pd.Series(dtype=float)
    return np.log(ratio).replace([np.inf, -np.inf], np.nan).dropna()


def _simple_returns(frame: pd.DataFrame) -> pd.Series:
    close = _close(frame)
    if len(close) < 2:
        return pd.Series(dtype=float)
    return close.pct_change(fill_method=None).dropna()


def _pct_return(close: pd.Series, days: int) -> float:
    if close is None or len(close) <= days:
        return np.nan
    prior = _safe_float(close.iloc[-(days + 1)])
    current = _safe_float(close.iloc[-1])
    if prior is None or current is None or prior <= 0:
        return np.nan
    return (current / prior - 1.0) * 100.0


def _breakout(close: pd.Series, lookback: int = 20, smooth: int = 5) -> float:
    if close is None or len(close) < lookback:
        return np.nan
    roll_max = close.rolling(lookback, min_periods=max(2, lookback // 2)).max()
    roll_min = close.rolling(lookback, min_periods=max(2, lookback // 2)).min()
    denom = (roll_max - roll_min).replace(0, np.nan)
    roll_mean = (roll_max + roll_min) / 2.0
    output = 40.0 * ((close - roll_mean) / denom)
    smoothed = output.ewm(span=smooth, min_periods=max(1, smooth // 2)).mean()
    scaled = (smoothed + 40.0) / 80.0
    return float(scaled.iloc[-1]) if not scaled.empty and pd.notna(scaled.iloc[-1]) else np.nan


def _log_log_utility(returns: pd.Series) -> float:
    safe = returns.clip(lower=-0.9999).dropna()
    positive = np.log1p(safe)
    positive = positive[positive > 0]
    return float(np.log1p(positive).mean()) if not positive.empty else np.nan


def _safe_autocorr(series: pd.Series, *, lag: int = 1, min_obs: int = 20) -> float:
    clean = series.replace([np.inf, -np.inf], np.nan).dropna()
    if len(clean) < max(min_obs, lag + 2):
        return np.nan
    shifted = clean.shift(lag)
    aligned = pd.concat([clean, shifted], axis=1).dropna()
    if aligned.shape[0] < min_obs:
        return np.nan
    left = aligned.iloc[:, 0]
    right = aligned.iloc[:, 1]
    if left.std() < 1e-12 or right.std() < 1e-12:
        return np.nan
    value = left.corr(right)
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else np.nan


def _vol_autocorr(returns: pd.Series, window: int = 252) -> float:
    squared = (returns.tail(window) ** 2).dropna()
    return _safe_autocorr(squared, lag=1, min_obs=20)


def _stop_loss_impact(returns: pd.Series, stop_loss: float = -0.04) -> float:
    clean = returns.dropna()
    return float((clean < stop_loss).mean()) if not clean.empty else np.nan


def _ar_coeff(returns: pd.Series) -> float:
    clean = returns.dropna().tail(252)
    return _safe_autocorr(clean, lag=1, min_obs=20)


def _hurst(returns: pd.Series) -> float:
    clean = returns.dropna().to_numpy()
    if len(clean) < 20:
        return np.nan
    cumulative = np.cumsum(clean - np.mean(clean))
    r = np.ptp(cumulative)
    s = np.std(clean)
    return float(np.log(max(r / s, 1e-12)) / np.log(len(clean))) if s > 0 else np.nan


def _regime_betas(stock_returns: pd.Series, market_returns: pd.Series, lookback: int = 252) -> dict[str, float]:
    df = pd.concat([stock_returns, market_returns], axis=1).dropna().tail(lookback)
    if df.shape[0] < 60:
        return {"down_beta": np.nan, "up_beta": np.nan, "conservative_beta": np.nan}
    df.columns = ["stock", "market"]

    def slope(sample: pd.DataFrame) -> float:
        if sample.shape[0] < 3:
            return np.nan
        var = float(sample["market"].var())
        if not math.isfinite(var) or var < 1e-12:
            return np.nan
        cov = float(sample["stock"].cov(sample["market"]))
        out = cov / var
        return out if math.isfinite(out) else np.nan

    overall = slope(df)
    down = slope(df.loc[df["market"] < 0])
    up = slope(df.loc[df["market"] >= 0])
    if not math.isfinite(down):
        down = overall
    if not math.isfinite(up):
        up = overall
    conservative = max([b for b in (down, up) if math.isfinite(b)], default=np.nan)
    return {"down_beta": down, "up_beta": up, "conservative_beta": conservative}


def _corr(left: pd.Series, right: pd.Series, min_obs: int = 60) -> float:
    aligned = pd.concat([left, right], axis=1).dropna()
    if aligned.shape[0] < min_obs:
        return np.nan
    if aligned.iloc[:, 0].std() < 1e-12 or aligned.iloc[:, 1].std() < 1e-12:
        return 0.0
    value = aligned.iloc[:, 0].corr(aligned.iloc[:, 1])
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else np.nan


def _dollar_volume_90d(history: pd.DataFrame) -> float:
    if history is None or history.empty or "Volume" not in history.columns:
        return np.nan
    close = _close(history)
    volume = pd.to_numeric(history["Volume"], errors="coerce").reindex(close.index)
    dollar = (close * volume).replace([np.inf, -np.inf], np.nan).dropna()
    if dollar.empty:
        return np.nan
    return float(dollar.rolling(90, min_periods=min(20, len(dollar))).mean().iloc[-1])


def _base_rows(base_frame: pd.DataFrame | None) -> dict[str, Mapping[str, Any]]:
    if base_frame is None or base_frame.empty or "Ticker" not in base_frame.columns:
        return {}
    rows: dict[str, Mapping[str, Any]] = {}
    for _, row in base_frame.iterrows():
        sym = _symbol(row.get("Ticker"))
        if sym:
            rows[sym] = row
    return rows


def _base_row(rows: Mapping[str, Mapping[str, Any]], ticker: str) -> Mapping[str, Any]:
    row = rows.get(str(ticker))
    return row if row is not None else {}


def _first_metric(values: Mapping[str, Any], row: Mapping[str, Any], keys: Iterable[str]) -> float | None:
    for key in keys:
        val = _safe_float(values.get(key))
        if val is not None:
            return val
        val = _safe_float(row.get(key))
        if val is not None:
            return val
    return None


def _derive_factor_metrics(values: dict[str, Any], row: Mapping[str, Any]) -> None:
    growth = _first_metric(
        values,
        row,
        ["Sales_Growth_YOY", "Sales_Growth_TTM", "Revenue_Growth_Rate_5y", "Earnings_Growth_YOY"],
    )
    if growth is not None:
        values["Growth"] = growth

    eps_growth = _first_metric(
        values,
        row,
        ["Earnings_Growth_Rate_5y", "Long_Term_EPS_Growth_Rate", "EPS_Growth_5Y_Avg", "Earnings_Growth_YOY", "Earnings_Growth_TTM"],
    )
    if eps_growth is not None:
        values["Earnings_Growth_Rate_5y"] = eps_growth

    pe = _first_metric(values, row, ["PE_Ratio"])
    ps = _first_metric(values, row, ["PS_Ratio"])
    values["Value_Factor"] = min(1.0 / ((pe + ps) / 2.0), 1.0) if pe and ps and (pe + ps) > 0 else 0.0

    profit_inputs = [
        _first_metric(values, row, ["ROE"]),
        _first_metric(values, row, ["ROIC"]),
        _first_metric(values, row, ["Net_Profit_Margin"]),
    ]
    profits = [value for value in profit_inputs if value is not None]
    values["Profitability_Factor"] = min(float(np.mean(profits)) / 100.0, 1.0) if profits else 0.0

    sector = str(row.get("Sector") or "")
    net_income = _first_metric(values, row, ["Net_Income", "Operating_Income_Loss"])
    sales_growth_ttm = _first_metric(values, row, ["Sales_Growth_TTM"])
    vision_score = 0.0
    if sector == "Technology" and net_income is not None and net_income < 0:
        vision_score += 5.0
    if sales_growth_ttm is not None and sales_growth_ttm > 20:
        vision_score += 3.0
    values["Vision"] = min(vision_score / 8.0, 1.0)

    eps = _first_metric(values, row, ["EPS_Diluted"])
    price = _first_metric(values, row, ["Current_Price", "Price"])
    dividend_yield = _first_metric(values, row, ["Dividend_Yield"]) or 0.0
    growth_for_value = eps_growth if eps_growth is not None else growth
    if eps is not None and eps > 0 and growth_for_value is not None and growth_for_value > 0:
        fair_pe = float(np.clip(growth_for_value + max(dividend_yield, 0.0), 5.0, 35.0))
        fair_value = eps * fair_pe
        values["Peter_Lynch_Fair_Value"] = fair_value
        if price is not None and price > 0:
            values["Peter_Lynch_Fair_Value_Upside"] = (fair_value / price - 1.0) * 100.0
    if pe is not None and growth_for_value is not None and growth_for_value > 0:
        roe = _first_metric(values, row, ["ROE"]) or 0.0
        debt_ratio = _first_metric(values, row, ["Debt_Ratio"])
        value_ok = pe <= (growth_for_value + max(dividend_yield, 0.0))
        quality_ok = roe >= 10.0 or values.get("Profitability_Factor", 0.0) >= 0.1
        balance_ok = debt_ratio is None or debt_ratio <= 0.7
        values["Meets_Triple_Rule"] = 1.0 if value_ok and quality_ok and balance_ok else 0.0

    beta = _first_metric(values, row, ["Beta_Down_Market", "Beta_to_SPY"])
    vol = _first_metric(values, row, ["Realized_Vol_1Y", "GARCH_Vol"])
    if vol is None:
        vol = _safe_float(values.get("_calculated_vol_1y"))
    if beta is not None or vol is not None:
        if (beta is not None and beta >= 1.5) or (vol is not None and vol >= 70):
            values["Risk_Flag"] = "high"
        elif (beta is not None and beta >= 1.1) or (vol is not None and vol >= 40):
            values["Risk_Flag"] = "watch"
        else:
            values["Risk_Flag"] = "normal"


def build_price_history_metric_frame(
    tickers: Iterable[str],
    *,
    histories: Mapping[str, pd.DataFrame],
    etf_histories: Mapping[str, pd.DataFrame] | None = None,
    base_frame: pd.DataFrame | None = None,
    definitions: Iterable[MetricDefinition] | None = None,
) -> pd.DataFrame:
    needed = {definition.key for definition in definitions or []} or set(ALL_DERIVED_METRICS)
    needed |= {"Ticker"}
    base_by_ticker = _base_rows(base_frame)
    etf_histories = etf_histories or {}
    spy_history = etf_histories.get("SPY")
    spy_log = _log_returns(spy_history) if spy_history is not None else pd.Series(dtype=float)
    spy_simple = _simple_returns(spy_history) if spy_history is not None else pd.Series(dtype=float)

    rows: list[dict[str, Any]] = []
    for ticker in [_symbol(t) for t in tickers if _symbol(t)]:
        history = _clean_history(histories.get(ticker))
        base_row = base_by_ticker.get(ticker, {})
        values: dict[str, Any] = {"Ticker": ticker}

        if not history.empty:
            close = _close(history)
            log_returns = _log_returns(history)
            simple_returns = _simple_returns(history)
            for days in (5, 10, 21, 63, 126, 252):
                values[f"Return_{days}d"] = _pct_return(close, days)
            values["Momentum"] = values.get("Return_252d")
            values["Current_Price"] = _json_float(close.iloc[-1]) if not close.empty else None
            values["Dollar_Volume_90D"] = _dollar_volume_90d(history)
            values["Trend"] = _breakout(close)
            if not log_returns.empty:
                values["AR_Coeff"] = _ar_coeff(log_returns)
                values["Log_Log_Utility"] = _log_log_utility(log_returns)
                values["Vol_Autocorr"] = _vol_autocorr(log_returns)
                values["Stop_Loss_Impact"] = _stop_loss_impact(log_returns)
                values["Hurst_Exponent"] = _hurst(log_returns)
                vol = float(log_returns.tail(252).std() * math.sqrt(252) * 100.0) if len(log_returns) >= 20 else np.nan
                values["_calculated_vol_1y"] = vol
            if not spy_log.empty and not log_returns.empty:
                betas = _regime_betas(log_returns, spy_log)
                values["Beta_Down_Market"] = betas.get("down_beta")
                values["Beta_Up_Market"] = betas.get("up_beta")
                values["Beta_to_SPY"] = betas.get("conservative_beta")
            if not spy_simple.empty and not simple_returns.empty:
                values["Rolling_Market_Correlation"] = _corr(simple_returns.tail(90), spy_simple.tail(90), min_obs=20)

            factor_corrs: dict[str, float] = {}
            for etf, etf_history in etf_histories.items():
                if etf == ticker:
                    continue
                corr = _corr(log_returns, _log_returns(etf_history), min_obs=60)
                if pd.notna(corr):
                    factor_corrs[etf] = corr
            if factor_corrs:
                best = max(factor_corrs, key=lambda key: abs(factor_corrs[key]))
                values["Best_Factor"] = best
                values["Correlation_Score"] = factor_corrs[best]
                values["Top_Correlated_ETF"] = best
                values["Top_Correlated_ETF_Correlation"] = factor_corrs[best] * 100.0

        _derive_factor_metrics(values, base_row)
        rows.append({key: json_safe(value) for key, value in values.items() if key in needed and key != "_calculated_vol_1y"})

    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame

    if "Relative_Carry" in needed:
        if "Carry" in frame.columns or (base_frame is not None and "Carry" in base_frame.columns):
            carry_rows = frame[["Ticker"]].copy()
            source = _base_rows(base_frame)
            carry_rows["Sector"] = [
                _base_row(source, ticker).get("Sector") for ticker in carry_rows["Ticker"]
            ]
            carry_rows["Carry"] = [
                _first_metric({}, _base_row(source, ticker), ["Carry"]) for ticker in carry_rows["Ticker"]
            ]
            if "Carry" in frame.columns:
                carry_rows["Carry"] = carry_rows["Carry"].fillna(pd.to_numeric(frame["Carry"], errors="coerce"))
            carry = pd.to_numeric(carry_rows["Carry"], errors="coerce")
            sector_median = carry_rows.assign(Carry_Numeric=carry).groupby("Sector")["Carry_Numeric"].transform("median")
            frame["Relative_Carry"] = (carry - sector_median).fillna(0.0)
        else:
            frame["Relative_Carry"] = 0.0

    if "CS_Mean_Reversion" in needed:
        frame["CS_Mean_Reversion"] = _cs_mean_reversion(frame["Ticker"], histories, base_by_ticker)

    return frame


def _cs_mean_reversion(
    tickers: pd.Series,
    histories: Mapping[str, pd.DataFrame],
    base_by_ticker: Mapping[str, Mapping[str, Any]],
    *,
    horizon: int = 126,
    ewma_span: int = 32,
) -> pd.Series:
    closes: dict[str, pd.Series] = {}
    for ticker in tickers:
        close = _close(histories.get(str(ticker)))
        if len(close) >= horizon + 5:
            closes[str(ticker)] = close
    if not closes:
        return pd.Series(0.0, index=tickers.index)
    close_df = pd.DataFrame(closes).sort_index().ffill()
    vol = close_df.pct_change(fill_method=None).rolling(63, min_periods=20).std()
    normalized = close_df / vol.replace(0, np.nan)
    instrument_change = normalized.diff(horizon)
    sectors = pd.Series(
        {
            ticker: str(_base_row(base_by_ticker, ticker).get("Sector") or "Unknown")
            for ticker in instrument_change.columns
        }
    )
    sector_change = instrument_change.T.groupby(sectors).transform("mean").T
    forecast = (-(instrument_change - sector_change)).ewm(span=ewma_span, min_periods=max(1, ewma_span // 2)).mean()
    latest = forecast.iloc[-1].replace([np.inf, -np.inf], np.nan).fillna(0.0).to_dict()
    return tickers.map(lambda ticker: float(latest.get(str(ticker), 0.0)))


def fetch_price_history_metric_frame(
    tickers: Iterable[str],
    definitions: Iterable[MetricDefinition],
    *,
    base_frame: pd.DataFrame | None = None,
    fetch_live: bool = True,
    refresh: bool = False,
    period: str = "5y",
) -> tuple[pd.DataFrame, dict[str, str]]:
    symbols = [_symbol(ticker) for ticker in tickers if _symbol(ticker)]
    if not symbols:
        return pd.DataFrame(), {}

    needed_defs = [
        definition
        for definition in definitions
        if definition.key in ALL_DERIVED_METRICS
        or definition.source in {"price_history_derived", "factor_derived"}
    ]
    if not needed_defs:
        return pd.DataFrame(), {}

    all_symbols = list(dict.fromkeys([*symbols, *BENCHMARK_SYMBOLS]))
    histories = {} if refresh else _load_learning_close_histories(all_symbols)
    errors: dict[str, str] = {}
    if fetch_live or refresh:
        downloaded, errors = _download_yfinance_histories(all_symbols, period=period)
        for sym, history in downloaded.items():
            histories[sym] = _prefer_history(histories.get(sym), history)

    etf_histories = {sym: histories.get(sym, pd.DataFrame()) for sym in BENCHMARK_SYMBOLS}
    stock_histories = {sym: histories.get(sym, pd.DataFrame()) for sym in symbols}
    frame = build_price_history_metric_frame(
        symbols,
        histories=stock_histories,
        etf_histories=etf_histories,
        base_frame=base_frame,
        definitions=needed_defs,
    )
    for sym in symbols:
        if sym not in stock_histories or stock_histories[sym].empty:
            errors.setdefault(sym, "no usable price history")
    return frame, errors
