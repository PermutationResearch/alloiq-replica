
"""
Quantitative portfolio analysis — pure Python.
No Streamlit package required. The `st` name below is a local no-op shim only.
"""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any


class _QuantUI:
    """Local UI shim (not the Streamlit library)."""

    def __init__(self):
        self.sidebar = self

    def set_page_config(self, **_kwargs):
        return None

    def cache_data(self, func=None, /, **_kwargs):
        if callable(func):
            return lru_cache(maxsize=64)(func)

        def decorator(fn):
            return lru_cache(maxsize=64)(fn)

        return decorator

    def cache_resource(self, func=None, /, **_kwargs):
        return self.cache_data(func, **_kwargs)

    @contextmanager
    def spinner(self, *_args, **_kwargs):
        yield

    @contextmanager
    def expander(self, *_args, **_kwargs):
        yield SimpleNamespace()

    def columns(self, n):
        return tuple(SimpleNamespace() for _ in range(int(n)))

    def tabs(self, labels):
        return tuple(SimpleNamespace() for _ in labels)

    def stop(self):
        raise RuntimeError("quant pipeline stop")

    def rerun(self):
        return None

    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


st = _QuantUI()

import pandas as pd 
import numpy as np
import yfinance as yf
from datetime import datetime
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
import time
import threading
import logging
import warnings
from scipy.stats import linregress, chi2, norm
from scipy import stats
from scipy.linalg import solve_toeplitz
import cvxpy as cp
from arch import arch_model
from arch.utility.exceptions import ConvergenceWarning
warnings.filterwarnings("ignore", category=ConvergenceWarning)
warnings.filterwarnings(
    "ignore",
    message="invalid value encountered in divide",
    category=RuntimeWarning,
    module=r"numpy\.lib\._function_base_impl",
)
from sklearn.covariance import LedoitWolf
from functools import lru_cache
from sklearn.decomposition import PCA
from statsmodels.stats.outliers_influence import variance_inflation_factor
from sklearn.linear_model import LinearRegression, Ridge
from tenacity import retry, stop_after_attempt, wait_exponential, wait_fixed, retry_if_exception_type, retry_if_exception
import random
import plotly.graph_objects as go
from statsmodels.tsa.api import Holt
from sklearn.preprocessing import RobustScaler
import statsmodels.tsa.stattools as smt
import plotly.express as px
from hmmlearn.hmm import GaussianHMM
from sklearn.covariance import OAS
from scipy.linalg import eigh
import statsmodels.tsa.api as sm
# Add these to your main script's import section
import arch

def _safe_beta_slope(y_values, x_values):
    y_arr = np.asarray(y_values, dtype=float)
    x_arr = np.asarray(x_values, dtype=float)
    mask = np.isfinite(y_arr) & np.isfinite(x_arr)
    y_arr = y_arr[mask]
    x_arr = x_arr[mask]
    if y_arr.size < 2 or x_arr.size < 2:
        return 0.0
    y_std = float(np.std(y_arr, ddof=1))
    x_std = float(np.std(x_arr, ddof=1))
    if y_std <= 1e-8 or x_std <= 1e-8:
        return 0.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        corr = np.corrcoef(y_arr, x_arr)[0, 1]
    if not np.isfinite(corr):
        return 0.0
    return float(corr * (y_std / x_std))


warnings.filterwarnings(
    "ignore",
    category=RuntimeWarning,
    message="Mean of empty slice",
)
from sklearn.metrics import mean_absolute_error
from plotly.subplots import make_subplots
from scipy.stats import linregress
import numpy as np
import pandas as pd
# --- Basic Configuration ---
logging.basicConfig(filename='stock_analysis.log', level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
# --- Deterministic Configuration ---
SEED = 42
DETERMINISTIC_MODE = True  # fixed seeds; data end date rolls daily (live mode)

def _set_deterministic_seed():
    np.random.seed(SEED)
    random.seed(SEED)

_set_deterministic_seed()

def _analysis_end_datetime():
    """Last bar date for pulls — today (live), or QUANT_ANALYSIS_END_DATE override."""
    import os

    override = os.environ.get("QUANT_ANALYSIS_END_DATE", "").strip()
    if override:
        return pd.Timestamp(override).to_pydatetime()
    return pd.Timestamp.now().normalize().to_pydatetime()

def _analysis_end_str():
    return pd.Timestamp(_analysis_end_datetime()).strftime("%Y-%m-%d")

def _analysis_year():
    return pd.Timestamp(_analysis_end_datetime()).year


# --- Yahoo Finance rate limiting ---
try:
    from yfinance.exceptions import YFRateLimitError
except ImportError:
    class YFRateLimitError(Exception):
        pass

YF_MIN_REQUEST_INTERVAL = 0.55
YF_MAX_WORKERS = 2
_yf_lock = threading.Lock()
_yf_last_request = 0.0
_BATCH_TICKER_HISTORIES = {}


def _is_yf_rate_limit_error(exc):
    if isinstance(exc, YFRateLimitError):
        return True
    msg = str(exc).lower()
    return "rate limit" in msg or "too many requests" in msg or "429" in msg


def _yf_retryable(exc):
    return _is_yf_rate_limit_error(exc) or isinstance(
        exc, (ConnectionError, TimeoutError, OSError)
    )


def _yf_throttle():
    global _yf_last_request
    with _yf_lock:
        now = time.monotonic()
        wait = YF_MIN_REQUEST_INTERVAL - (now - _yf_last_request)
        if wait > 0:
            time.sleep(wait)
        _yf_last_request = time.monotonic()


def history_from_log_returns(ticker, returns_dict, base_price=100.0):
    """Rebuild OHLCV-ish frame from cached log returns (avoids extra Yahoo calls)."""
    series = returns_dict.get(ticker) if returns_dict else None
    if series is None or getattr(series, "empty", True):
        return pd.DataFrame()
    series = series.dropna().sort_index()
    close = base_price * np.exp(series.cumsum())
    return pd.DataFrame(
        {
            "Open": close,
            "High": close,
            "Low": close,
            "Close": close,
            "Volume": 0.0,
        },
        index=close.index,
    )


def _returns_perf_from_history(history, periods):
    out = {}
    if history is None or history.empty or "Close" not in history.columns:
        return {f"Return_{p}d": np.nan for p in periods}
    for period in periods:
        if period is not None and len(history) > period:
            out[f"Return_{period}d"] = (
                history["Close"].iloc[-1] / history["Close"].iloc[-(period + 1)] - 1
            ) * 100
        else:
            out[f"Return_{period}d"] = np.nan
    return out


def _pct_change_from_close(close: pd.Series, period: int) -> float:
    if close is None or len(close) <= period:
        return np.nan
    current = close.iloc[-1]
    prior = close.iloc[-(period + 1)]
    return (current / prior - 1) * 100 if prior and prior > 0 else np.nan


def _ytd_return_from_close(close: pd.Series) -> float:
    if close is None or close.empty:
        return np.nan
    current_year = close[close.index.year == _analysis_year()]
    if current_year.empty:
        return np.nan
    first = current_year.iloc[0]
    return (close.iloc[-1] / first - 1) * 100 if first and first > 0 else np.nan


def _tail_z_score(series: pd.Series, window: int) -> float:
    if series is None or len(series) < max(20, window):
        return np.nan
    tail = pd.to_numeric(series.tail(window), errors="coerce").dropna()
    if len(tail) < max(20, min(window, 60)):
        return np.nan
    std = tail.std()
    if not std or pd.isna(std):
        return np.nan
    return (tail.iloc[-1] - tail.mean()) / std


def _percent_to_dma(close: pd.Series, window: int) -> float:
    if close is None or len(close) < window:
        return np.nan
    ma = close.rolling(window).mean().iloc[-1]
    price = close.iloc[-1]
    return (price / ma - 1) * 100 if ma and ma > 0 else np.nan


def _realized_vol_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < window + 1:
        return np.nan
    returns = close.pct_change(fill_method=None).tail(window).dropna()
    if returns.empty:
        return np.nan
    return returns.std() * np.sqrt(252) * 100


def _atr_pct(history: pd.DataFrame, window: int) -> float:
    required = {"High", "Low", "Close"}
    if history is None or history.empty or not required.issubset(history.columns) or len(history) < window + 1:
        return np.nan
    high = history["High"]
    low = history["Low"]
    close = history["Close"]
    tr = pd.concat(
        [
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.rolling(window).mean().iloc[-1]
    price = close.iloc[-1]
    return (atr / price) * 100 if price and price > 0 else np.nan


def _max_drawdown_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    if tail.empty:
        return np.nan
    drawdown = tail / tail.cummax() - 1
    return drawdown.min() * 100


def _median_drawdown_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    if tail.empty:
        return np.nan
    drawdown = tail / tail.cummax() - 1
    return drawdown.median() * 100


def _current_rally_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    trough = tail.cummin().iloc[-1]
    current = tail.iloc[-1]
    return (current / trough - 1) * 100 if trough and trough > 0 else np.nan


def _max_rally_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    rally = tail / tail.cummin() - 1
    return rally.max() * 100


def _macd_signal(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> float:
    if close is None or len(close) < slow + signal:
        return np.nan
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    signal_line = macd.ewm(span=signal, adjust=False).mean()
    price = close.iloc[-1]
    return ((macd.iloc[-1] - signal_line.iloc[-1]) / price) * 100 if price and price > 0 else np.nan


def _stochastic_oscillator(close: pd.Series, window: int = 40) -> float:
    if close is None or len(close) < window:
        return np.nan
    tail = close.tail(window)
    low = tail.min()
    high = tail.max()
    if high == low:
        return np.nan
    return (tail.iloc[-1] - low) / (high - low) * 100


def _rolling_corr_pct(stock_returns: pd.Series, benchmark_history: pd.DataFrame | None, window: int) -> float:
    if benchmark_history is None or benchmark_history.empty or "Close" not in benchmark_history.columns:
        return np.nan
    benchmark_returns = benchmark_history["Close"].pct_change(fill_method=None).dropna()
    common_idx = stock_returns.index.intersection(benchmark_returns.index)
    if len(common_idx) < max(5, min(window, 20)):
        return np.nan
    s = stock_returns.loc[common_idx].tail(window)
    b = benchmark_returns.loc[common_idx].tail(window)
    if s.std() < 1e-8 or b.std() < 1e-8:
        return np.nan
    corr = s.corr(b)
    return corr * 100 if pd.notna(corr) else np.nan


def _current_drawdown_pct(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    if tail.empty:
        return np.nan
    return (tail.iloc[-1] / tail.cummax().iloc[-1] - 1) * 100


def _current_drawdown_days(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    if tail.empty:
        return np.nan
    drawdown = tail / tail.cummax() - 1
    current = 0
    for is_drawdown in (drawdown < -1e-9).iloc[::-1]:
        if not is_drawdown:
            break
        current += 1
    return float(current)


def _average_drawdown_days(close: pd.Series, window: int) -> float:
    if close is None or len(close) < 2:
        return np.nan
    tail = close.tail(min(window, len(close))).dropna()
    if tail.empty:
        return np.nan
    drawdown = tail / tail.cummax() - 1
    runs: list[int] = []
    current = 0
    for is_drawdown in drawdown < -1e-9:
        if is_drawdown:
            current += 1
        elif current:
            runs.append(current)
            current = 0
    if current:
        runs.append(current)
    return float(np.mean(runs)) if runs else 0.0


def _regression_z_score(close: pd.Series, window: int = 714) -> tuple[float, float]:
    if close is None or len(close) < 60:
        return np.nan, np.nan
    tail = pd.to_numeric(close.tail(min(window, len(close))), errors="coerce").dropna()
    tail = tail[tail > 0]
    if len(tail) < 60:
        return np.nan, np.nan
    y = np.log(tail.to_numpy(dtype=float))
    x = np.arange(len(y), dtype=float)
    slope, intercept, *_ = linregress(x, y)
    fitted = intercept + slope * x
    residuals = y - fitted
    std = np.std(residuals, ddof=1)
    z_score = residuals[-1] / std if std and np.isfinite(std) else np.nan
    cagr = (np.exp(slope * 252) - 1) * 100 if np.isfinite(slope) else np.nan
    return z_score, cagr


def _finite_float(value: Any) -> float:
    try:
        val = float(value)
    except (TypeError, ValueError):
        return np.nan
    return val if np.isfinite(val) else np.nan


def _first_finite(*values: Any) -> float:
    for value in values:
        val = _finite_float(value)
        if np.isfinite(val):
            return val
    return np.nan


def _growth_to_pct(value: Any) -> float:
    val = _finite_float(value)
    if not np.isfinite(val):
        return np.nan
    return val * 100 if abs(val) <= 3 else val


def _average_statement_growth(df: pd.DataFrame | None, possible_keys: list[str], max_cols: int = 6) -> float:
    values = _statement_values(df, possible_keys, max_cols=max_cols)
    if len(values) < 2:
        return np.nan
    growth: list[float] = []
    for idx in range(len(values) - 1):
        current = _finite_float(values.iloc[idx])
        prior = _finite_float(values.iloc[idx + 1])
        if np.isfinite(current) and np.isfinite(prior) and prior > 0 and current > 0:
            growth.append((current / prior - 1) * 100)
    return float(np.mean(growth)) if growth else np.nan


def _latest_series_growth(values: pd.Series, lag: int = 1) -> float:
    if values is None or len(values) <= lag:
        return np.nan
    current = _finite_float(values.iloc[0])
    prior = _finite_float(values.iloc[lag])
    if not np.isfinite(current) or not np.isfinite(prior) or prior == 0:
        return np.nan
    return float((current / abs(prior) - 1) * 100)


def _latest_statement_growth(
    df: pd.DataFrame | None,
    possible_keys: list[str],
    *,
    lag: int = 1,
    max_cols: int = 8,
) -> float:
    values = _statement_values(df, possible_keys, max_cols=max(max_cols, lag + 1))
    return _latest_series_growth(values, lag=lag)


def _average_series_growth(values: pd.Series, lag: int = 1, max_pairs: int = 4) -> float:
    if values is None or len(values) <= lag:
        return np.nan
    growth: list[float] = []
    for idx in range(min(max_pairs, len(values) - lag)):
        current = _finite_float(values.iloc[idx])
        prior = _finite_float(values.iloc[idx + lag])
        if np.isfinite(current) and np.isfinite(prior) and prior != 0:
            growth.append((current / abs(prior) - 1) * 100)
    return float(np.mean(growth)) if growth else np.nan


def _valuation_trend_snapshot(series: pd.Series, implied_target: Any = np.nan) -> dict[str, float]:
    clean = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    clean = clean[clean > 0]
    if clean.empty:
        return {
            "lower": np.nan,
            "midpoint": np.nan,
            "upper": np.nan,
            "implied_target": _finite_float(implied_target),
        }
    values = clean.to_numpy(dtype=float)
    if len(values) >= 20:
        x = np.arange(len(values), dtype=float)
        slope, intercept = np.polyfit(x, values, 1)
        fitted = intercept + slope * x
        midpoint = float(fitted[-1])
        band = float(np.std(values - fitted, ddof=1)) if len(values) > 1 else 0.0
    else:
        midpoint = float(np.median(values))
        q25, q75 = np.percentile(values, [25, 75])
        band = float((q75 - q25) / 2)
    target = _finite_float(implied_target)
    return {
        "lower": midpoint - band if np.isfinite(band) else np.nan,
        "midpoint": midpoint,
        "upper": midpoint + band if np.isfinite(band) else np.nan,
        "implied_target": target if np.isfinite(target) else midpoint,
    }


def _implied_ev_multiple(price_target: Any, shares_outstanding: Any, net_debt: Any, denominator: Any) -> float:
    target = _finite_float(price_target)
    shares = _finite_float(shares_outstanding)
    debt = _finite_float(net_debt)
    denom = _finite_float(denominator)
    if not all(np.isfinite(v) for v in [target, shares, debt, denom]) or target <= 0 or shares <= 0 or denom <= 0:
        return np.nan
    return (target * shares + debt) / denom


def _statement_values(df: pd.DataFrame | None, possible_keys: list[str], max_cols: int = 8) -> pd.Series:
    if df is None or getattr(df, "empty", True):
        return pd.Series(dtype=float)
    for key in possible_keys:
        if key in df.index:
            values = pd.to_numeric(df.loc[key], errors="coerce").dropna()
            return values.iloc[:max_cols]
    return pd.Series(dtype=float)


def _free_cash_flow_values(df: pd.DataFrame | None, max_cols: int = 8) -> pd.Series:
    direct = _statement_values(df, ["Free Cash Flow", "FreeCashFlow"], max_cols=max_cols)
    if not direct.empty:
        return direct
    operating = _statement_values(
        df,
        ["Operating Cash Flow", "Total Cash From Operating Activities", "TotalCashFromOperatingActivities"],
        max_cols=max_cols,
    )
    capex = _statement_values(df, ["Capital Expenditure", "CapitalExpenditures"], max_cols=max_cols)
    common = operating.index.intersection(capex.index)
    if common.empty:
        return pd.Series(dtype=float)
    return (operating.loc[common] + capex.loc[common]).replace([np.inf, -np.inf], np.nan).dropna().iloc[:max_cols]


def _average_statement_ratio(
    numerator_df: pd.DataFrame | None,
    denominator_df: pd.DataFrame | None,
    numerator_keys: list[str],
    denominator_keys: list[str],
    max_cols: int = 8,
) -> float:
    numerator = _statement_values(numerator_df, numerator_keys, max_cols=max_cols)
    denominator = _statement_values(denominator_df, denominator_keys, max_cols=max_cols)
    common = numerator.index.intersection(denominator.index)
    if common.empty:
        return np.nan
    denom = denominator.loc[common].replace(0, np.nan)
    ratios = (numerator.loc[common] / denom).replace([np.inf, -np.inf], np.nan).dropna()
    return ratios.mean() * 100 if not ratios.empty else np.nan


def _statement_ratio_series(
    numerator_df: pd.DataFrame | None,
    denominator_df: pd.DataFrame | None,
    numerator_keys: list[str],
    denominator_keys: list[str],
    max_cols: int = 20,
) -> pd.Series:
    numerator = _statement_values(numerator_df, numerator_keys, max_cols=max_cols)
    denominator = _statement_values(denominator_df, denominator_keys, max_cols=max_cols)
    common = numerator.index.intersection(denominator.index)
    if common.empty:
        return pd.Series(dtype=float)
    denom = denominator.loc[common].replace(0, np.nan)
    ratios = (numerator.loc[common] / denom).replace([np.inf, -np.inf], np.nan).dropna()
    if ratios.empty:
        return pd.Series(dtype=float)
    if isinstance(ratios.index, pd.DatetimeIndex):
        return ratios.sort_index()
    return ratios.iloc[::-1]


def _current_statement_ratio_drawdown_pct(
    numerator_df: pd.DataFrame | None,
    denominator_df: pd.DataFrame | None,
    numerator_keys: list[str],
    denominator_keys: list[str],
    max_cols: int = 20,
) -> float:
    ratios = _statement_ratio_series(
        numerator_df,
        denominator_df,
        numerator_keys,
        denominator_keys,
        max_cols=max_cols,
    )
    return _current_drawdown_pct(ratios, len(ratios)) if len(ratios) >= 2 else np.nan


def _average_quarterly_yoy_growth(df: pd.DataFrame | None, possible_keys: list[str], max_pairs: int = 4) -> float:
    values = _statement_values(df, possible_keys, max_cols=max_pairs + 4)
    if len(values) < 5:
        return np.nan
    growth: list[float] = []
    for idx in range(min(max_pairs, len(values) - 4)):
        current = values.iloc[idx]
        prior = values.iloc[idx + 4]
        if pd.notna(current) and pd.notna(prior) and prior != 0:
            growth.append((current / abs(prior) - 1) * 100)
    return float(np.mean(growth)) if growth else np.nan


def calculate_market_sentiment_from_returns(
    returns_dict: dict[str, pd.Series],
    window: int = 40,
    min_names: int = 25,
    target_names: int = 750,
) -> dict[str, Any]:
    """Median 40-day stochastic across the processed quant liquidity universe."""
    meta = {
        "target_sample_size": int(target_names),
        "source": "processed_quant_liquidity_universe",
    }
    if not returns_dict:
        return {"status": "unavailable", "reason": "no_returns", **meta}
    panel = pd.DataFrame({
        ticker: np.exp(pd.to_numeric(returns, errors="coerce").dropna().cumsum()) * 100
        for ticker, returns in returns_dict.items()
        if returns is not None and not getattr(returns, "empty", True)
    }).dropna(how="all")
    if panel.shape[1] < min_names or len(panel) < window:
        return {
            "status": "insufficient",
            "sample_size": int(panel.shape[1]),
            "reason": f"need at least {min_names} names and {window} days",
            **meta,
        }
    low = panel.rolling(window).min()
    high = panel.rolling(window).max()
    stochastic = ((panel - low) / (high - low).replace(0, np.nan) * 100).replace([np.inf, -np.inf], np.nan)
    median = stochastic.median(axis=1).dropna()
    if median.empty:
        return {"status": "unavailable", "sample_size": int(panel.shape[1]), "reason": "empty_median", **meta}
    mean = float(median.mean())
    std = float(median.std())
    latest = float(median.iloc[-1])
    return {
        "status": "ok",
        "sample_size": int(panel.shape[1]),
        "latest": latest,
        "historical_mean": mean,
        "historical_std": std,
        "upper_limit": mean + std,
        "lower_limit": mean - std,
        "z_score": (latest - mean) / std if std else np.nan,
        "lookback_days": int(len(median)),
        **meta,
    }


def fetch_fred_series(series_id, start=None, end=None):
    """
    Fetch one FRED series via the public graph CSV endpoint.
    Avoids pandas_datareader, which breaks on Python 3.13+.
    """
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    df = pd.read_csv(url)
    date_col, value_col = df.columns[0], df.columns[1]
    df[date_col] = pd.to_datetime(df[date_col])
    df[value_col] = pd.to_numeric(df[value_col].replace(".", np.nan), errors="coerce")
    out = df.set_index(date_col)[[value_col]].rename(columns={value_col: series_id})
    if start is not None:
        out = out.loc[pd.Timestamp(start) :]
    if end is not None:
        out = out.loc[: pd.Timestamp(end)]
    return out


def fetch_fred_dataframe(series_ids, start=None, end=None):
    """Fetch and join multiple FRED series."""
    if isinstance(series_ids, str):
        series_ids = [series_ids]
    frames = [fetch_fred_series(sid, start=start, end=end) for sid in series_ids]
    return pd.concat(frames, axis=1) if frames else pd.DataFrame()


# --- Data Structures and Mappings ---
sector_etf_map = {
    'Technology': 'XLK', 'Consumer Cyclical': 'XLY', 'Communication Services': 'XLC',
    'Financial Services': 'XLF', 'Industrials': 'XLI', 'Basic Materials': 'XLB',
    'Energy': 'XLE', 'Real Estate': 'XLRE', 'Healthcare': 'XLV',
    'Consumer Defensive': 'XLP', 'Utilities': 'XLU'
}
factor_etfs = ['QQQ', 'IWM', 'DIA', 'EEM', 'EFA', 'IVE', 'IVW', 'MDY', 'MTUM', 'RSP', 'SPY', 'QUAL', 'SIZE', 'USMV', 'GLD', 'TLT', 'DBC']
etf_list = list(set(sector_etf_map.values()) | set(factor_etfs))
default_weights = {
    "(Dividends + Share Buyback) / FCF": 5.0, "CapEx / (Depr + Amor)": 4.5, "Debt Ratio": 6.0,
    "Gross Profit Margin": 7.5, "Inventory Turnover": 4.5, "Net Profit Margin": 6.5,
    "Return on Assets": 6.0, "Assets Growth TTM": 5.5, "Assets Growth QOQ": 7.0,
    "Assets Growth YOY": 5.5, "FCF Growth TTM": 5.0, "FCF Growth QOQ": 6.0,
    "FCF Growth YOY": 6.0, "Dividend Yield": 4.0, "FCF Yield": 6.5, "Operating Margin": 4.5,
    "Liabilities to Equity Ratio": 4.5, "Earnings Per Share, Diluted": 4.5, "Dividend Payout Ratio": 0,
    "Return On Invested Capital": 6.0, "Piotroski F-Score": 6.5, "Operating Leverage": 5.5,
    "Cash Return On Invested Capital": 6.0, "Asset Turnover": 4.5, "Current Ratio": 6.0,
    "Dividends / FCF": 5.5, "Interest Coverage": 2.5, "Quick Ratio": 4.5, "Return on Equity": 7.0,
    "Share Buyback / FCF": 5.5, "Earnings Growth TTM": 5.5, "Earnings Growth QOQ": 6.5,
    "Earnings Growth YOY": 6.5, "Sales Growth TTM": 5.5, "Sales Growth QOQ": 5.5,
    "Sales Growth YOY": 6.5, "Earnings Yield": 6.5, "Market-Cap": 4.5, "P/E": 4.5, "P/Sales": 4.5,
    "Free Cash Flow": 3.5, "Free Cash Flow to Net Income": 5.5, "Sales Per Share": 4.5,
    "Free Cash Flow Per Share": 5.5, "Sharpe Ratio": 18.0, "Relative Z-Score": 18.0,
    "Market Correlation": 4.5, "Correlation_Score": 4.5, "Trend": 5.5, "Q Score": 6.5,
    "Coverage Score": 5.5, "Beta_to_SPY": -10, "GARCH_Vol": 5.5, "Vision": 4.5,
    "Value Factor": 6.0, "Profitability_Factor": 6.0, "Log_Log_Utility": 5.0,
    "Vol_Autocorr": 5.0, "Log_Log_Sharpe": 10.0, "Stop_Loss_Impact": 2.5, "AR_Coeff": 4.0,
    "Tangible_Book_Value": 4.5, "Return_On_Tangible_Equity": 6.0, "Insider_Ownership_Ratio": 6.0,
    "Earnings_Growth_Rate_5y": 5.5, "Peter_Lynch_Fair_Value": 4.5, "Peter_Lynch_Fair_Value_Upside": 6.0,
    "Revenue_Growth_Rate_5y": 5.5, "Meets_Triple_Rule": 3.0, "Return_21d": 4.0, "Return_63d": 4.5,
    "Return_126d": 5.0, "Return_252d": 5.5, "Audit Risk": 3.0, "Board Risk": 3.0, "Compensation Risk": 3.0,
    "Shareholder Rights Risk": 3.0, "Overall Risk": 4.0, "Institutional Ownership Ratio": 6.0,
    "Hurst Exponent (Lo's R/S)": 6.0, "5-Day Return": 3.0,
    "10-Day Return": 3.5
}
# --- FULLY CORRECTED 'columns' LIST ---
columns = [
    "Ticker", "Name","Market_Cap", "Dividend_Yield", "PE_Ratio", "EPS_Diluted",
    "Sales_Per_Share", "FCF_Per_Share", "Asset_Turnover", "CapEx_to_DepAmor",
    "Current_Ratio", "Debt_Ratio", "Dividends_to_FCF", "Gross_Profit_Margin",
    "Interest_Coverage", "Inventory_Turnover", "Net_Profit_Margin", "Quick_Ratio",
    "ROA", "ROE", "Share_Buyback_to_FCF", "Dividends_Plus_Buyback_to_FCF",
    "Assets_Growth_TTM", "Earnings_Growth_TTM", "FCF_Growth_TTM", "Sales_Growth_TTM",
    "Assets_Growth_QOQ", "Earnings_Growth_QOQ", "FCF_Growth_QOQ", "Sales_Growth_QOQ",
    "Assets_Growth_YOY", "Earnings_Growth_YOY", "FCF_Growth_YOY", "Sales_Growth_YOY",
    "FCF_Yield", "RD_to_Gross_Profit_2Y_Avg", "Earnings_Yield", "PS_Ratio", "Free_Cash_Flow", "Operating_Margin",
    "FCF_to_Net_Income", "Liabilities_to_Equity", "Dividend_Payout_Ratio",
    "Operating_Leverage", "Piotroski_F-Score", "ROIC", "Cash_ROIC",
    "Dollar_Volume_90D", "Score", "Sharpe_Ratio", "Relative_Z_Score",
    "Rolling_Market_Correlation", "Correlation_Score", "Trend", "Q_Score",
    "Coverage_Score", "Risk_Flag", "Beta_to_SPY", "GARCH_Vol", "Vision",
    "Best_Factor", "Value_Factor", "Profitability_Factor", "Log_Log_Utility",
    "Vol_Autocorr", "Log_Log_Sharpe", "Stop_Loss_Impact", "AR_Coeff", "Sector", "Tangible_Book_Value", "Return_On_Tangible_Equity",
    "Insider_Ownership_Ratio", "Earnings_Growth_Rate_5y",
    "Peter_Lynch_Fair_Value", "Peter_Lynch_Fair_Value_Upside",
    "Revenue_Growth_Rate_5y", "Meets_Triple_Rule", "Return_21d", "Return_63d", "Return_126d", "Return_252d",
    "Audit_Risk", "Board_Risk", "Compensation_Risk", "Shareholder_Rights_Risk",
    "Overall_Risk", "Institutional_Ownership_Ratio", "Hurst_Exponent",
    "Momentum", "Growth",
    "Earnings_Price_Ratio","Book_to_Market_Ratio",
    "Beta_Down_Market", "Beta_Up_Market",
"Carry", "Relative_Carry", "CS_Mean_Reversion","Return_5d", "Return_10d",
]
REQUESTED_METRIC_COLUMNS = [
    "Industry", "Exchange", "Currency",
    "Rank_Overall", "Universe_Rank_Count", "Rank_In_Sector", "Sector_Rank_Count",
    "Rank_In_Industry", "Industry_Rank_Count", "Rank_In_Peer_Group",
    "Peer_Group_Rank_Count",
    "Analyst_Price_Target", "Analyst_Target_High_Price", "Analyst_Target_Low_Price",
    "Analyst_Target_Median_Price", "Analyst_Price_Target_Distance_Pct",
    "Analyst_Recommendation_Mean", "Analyst_Recommendation_Label",
    "Analyst_Opinion_Count", "Analyst_Strong_Buy_Rating", "Analyst_Buy_Rating",
    "Analyst_Hold_Rating", "Analyst_Sell_Rating", "Analyst_Strong_Sell_Rating",
    "Piotroski_F-Score",
    "Sales_Growth_TTM", "Assets_Growth_TTM", "Earnings_Growth_TTM",
    "FCF_Growth_TTM", "Revenue_Growth_2Y_Avg", "Gross_Profit_Margin_2Y_Avg",
    "Operating_Expenses_To_Revenue_2Y_Avg", "Latest_Share_Count",
    "Share_Count_Growth_YOY",
    "Revenue", "Cost_Of_Revenue", "Gross_Profit", "Operating_Expenses",
    "Selling_General_Administrative", "Research_And_Development",
    "Operating_Income_Loss", "EBITDA", "EPS_Diluted", "Total_Current_Assets",
    "Total_Noncurrent_Assets", "Total_Current_Liabilities",
    "Total_Noncurrent_Liabilities", "Total_Assets", "Total_Liabilities",
    "Total_Liabilities_And_Equity", "PS_Ratio", "Price_To_Sales_Max_5Y",
    "Price_To_Sales_Median_5Y", "Price_To_Sales_Min_5Y", "EV_EBITDA", "Price_To_Book_Value",
    "PE_Ratio", "EV_Sales", "EV_Sales_Median_Proxy", "EV_EBITDA_Median_Proxy",
    "EV_FCF", "Top_Correlated_ETF", "Top_Correlated_ETF_Correlation",
    "Return_1d", "Return_Relative_1d", "Return_1w", "Return_3m",
    "Return_Relative_3m", "Return_6m", "Return_Relative_6m",
    "Return_1y", "Return_Relative_1y", "Return_2y",
    "Return_Relative_2y", "Return_YTD", "MACD_Signal_Daily",
    "MACD_Signal_Weekly", "Stochastic_Oscillator_40D",
    "Sigma_Score_20D", "Sigma_Score_50D", "Sigma_Score_200D",
    "Z_Score_Absolute_3M", "Z_Score_Relative_3M",
    "Z_Score_Absolute_2Y", "Z_Score_Relative_2Y",
    "Gross_Profit_Margin_Current_Drawdown_5Y", "Max_Drawdown_2Y",
    "Current_Drawdown_2Y", "Average_Drawdown_Days_2Y", "Current_Drawdown_Days_2Y",
    "Max_Drawdown_5Y", "Median_Drawdown_5Y", "Current_Rally_5Y",
    "Max_Rally_5Y", "Percent_To_20_DMA", "Percent_To_50_DMA",
    "Percent_To_100_DMA", "Percent_To_200_DMA", "Realized_Vol_1M",
    "Realized_Vol_3M", "Realized_Vol_1Y", "ATR_14D_Pct",
    "ATR_30D_Pct", "SPY_Correlation_200D", "SPY_Correlation_90D",
    "SPY_Correlation_60D", "SPY_Correlation_20D", "SPY_Correlation_5D",
    "Net_Profit_Margin", "ROA", "ROE", "Operating_Margin", "ROIC",
    "Regression_Z_Score_2Y", "Medium_Term_Trend_CAGR", "Medium_Term_Trend_Label",
    "GLD_Correlation_200D", "GLD_Correlation_90D", "GLD_Correlation_60D",
    "GLD_Correlation_20D", "GLD_Correlation_5D", "TLT_Correlation_200D",
    "TLT_Correlation_90D", "TLT_Correlation_60D", "TLT_Correlation_20D",
    "TLT_Correlation_5D", "DBC_Correlation_200D", "DBC_Correlation_90D",
    "DBC_Correlation_60D", "DBC_Correlation_20D", "DBC_Correlation_5D",
]
for _metric_column in REQUESTED_METRIC_COLUMNS:
    if _metric_column not in columns:
        columns.append(_metric_column)

IMPLEMENTED_METRIC_COLUMNS = [
    "Cash_And_Equivalents",
    "Cash_Ratio",
    "Equity_to_Total_Assets",
    "ROCE",
    "EPS_Growth_5Y_Avg",
    "Long_Term_EPS_Growth_Rate",
    "EPS_Growth_Target_PE",
    "EPS_Growth_Price_Target",
    "EPS_Growth_Price_Target_Distance_Pct",
    "Price_To_Sales_Trend_Midpoint_5Y",
    "EV_Sales_Lower_Trend_5Y",
    "EV_Sales_Trend_Midpoint_5Y",
    "EV_Sales_Upper_Trend_5Y",
    "EV_Sales_Implied_Target_Line",
    "EV_EBITDA_Lower_Trend_5Y",
    "EV_EBITDA_Trend_Midpoint_5Y",
    "EV_EBITDA_Upper_Trend_5Y",
    "EV_EBITDA_Implied_Target_Line",
]
for _metric_column in IMPLEMENTED_METRIC_COLUMNS:
    if _metric_column not in columns:
        columns.append(_metric_column)
tickers = ["KLAC", "NVDA", "NEU", "APH", "MSFT", "UI", "CME", "HLI", "EXEL", "HWM", "LRCX", "APP", "SCCO", "NFLX", "LLY", "EHC", "VRSK", "MCO", "RMD", "ALLE", "CTAS", "META", "CRS", "AGX", "INTU", "HALO", "RCL", "HEI", "CF", "GOOG", "EME", "DRI", "WWD", "TT", "TMUS", "BR", "BAH", "FTDR", "TDG", "FCFS", "CBOE", "VST", "JNJ", "AVGO", "BLK", "EAT", "NTAP", "IESC", "COP", "MTDR", "AIT", "AMAT", "SFM", "CW", "TPR", "STX", "RL", "HIMS", "WTS", "HCA", "NDAQ", "VRT", "AMGN", "COST", "ESE", "ROL", "MPLX", "FAST", "NVT", "CTRA", "BMI", "COR", "MELI", "WING", "NEM", "NSC", "FIX", "LRN", "BWXT", "EXPE", "POWL", "WELL", "SXT", "MA", "UTHR", "GD", "USFD", "PM", "ETN", "QDEL", "EVR", "MDT", "VEEV", "BKNG", "WINA", "FICO", "FSS", "FTNT", "PATK", "LECO", "GILD", "RSG", "MCK", "ICE", "CAKE", "PWR", "PLTR", "ALSN", "IPAR", "HESM", "GWW", "SYY", "ITW", "AWI", "PKG", "IBM", "QCOM", "CSCO", "CAH", "ITT", "LII", "DPZ", "URI", "TXRH", "TXN", "MO", "GSHD", "EBAY", "AJG", "FTI", "MSI", "ZTS", "CTRE", "IMO", "IDXX", "ORCL", "ITRI", "DY", "V", "GRMN", "PPC", "SPGI", "LEU", "UBER", "ALV", "LNG", "ADP", "SNPS", "TGLS", "GE", "PRIM", "UNP", "BSY", "MWA", "AXON", "TRGP", "EA", "ABT", "PH", "WAB", "FFIV", "JCI", "LIN", "VRSN", "MPWR", "TEL", "HD", "MAR", "MORN", "CACC", "NYT", "UHS", "QLYS", "SSNC", "CPRX", "LCII", "CL", "JBL", "OVV", "BX", "PJT", "YUM", "CVNA", "NXST", "FOX", "RRR", "DTE", "NTES", "WM", "LMT", "ACN", "DGX", "ROP", "MRK", "UGI", "BYD", "CR", "XOM", "DUOL", "MCD", "NDSN", "KTB", "LAD", "WMB", "APO", "MGY", "REVG", "ADI", "FN", "DE", "DLB", "GEN", "MNST", "HLT", "SBAC", "ENB", "ADT", "SYK", "CTSH", "EW", "BRO", "FLR", "CHTR", "VZ", "ARMK", "PLNT", "EXPD", "PNR", "PAYX", "MSA", "CHE", "GGG", "CDNS", "T", "AON", "CDW", "NRG", "IDCC", "CAT", "PTC", "TNL", "DIS", "UNH", "BRBR", "ATI", "DOCS", "LPLA", "JHG", "BJ", "SANM", "CCK", "ANSS", "PAG", "PR", "AMD", "XEL", "TW", "PIPR", "ATMU", "VMI", "WEC", "KMI", "RTX", "LULU", "HUBB","CORZ", "SHW", "OSK","RDDT", "PCAR", "CPA", "RS", "CACI", "AZO", "AROC", "PINS", "SNEX", "DORM", "PTCT", "MSCI", "PODD", "ECL", "ROK", "WDFC", "JKHY", "MTN", "HAL", "NOW", "TROW", "IRDM", "STE", "FDS", "MLI", "SBRA", "EXE", "PAYC", "HURN", "SCI", "GDDY", "BABA", "TSCO", "EMR", "ESAB", "CSL", "VICI", "DG", "SNA", "TDY", "GVA", "ORLY", "CHEF", "BMRN", "CIVI", "CHDN", "DK", "FHI", "EXR", "SU", "ENS", "MC", "HOOD", "DELL", "NXPI", "VRTX", "HON", "HAS", "UFPT", "KRYS", "CMCSA", "BDC", "ENSG", "LVS", "ULTA", "PG", "HRB", "ISRG", "SPXC", "GLPI", "ABBV", "EOG", "TER", "KR", "VMC", "PEGA", "HES", "GFF", "HSY", "SSD", "CPRT", "CEG", "UPWK", "CROX", "ATR", "EPD", "DCI", "HQY", "LOPE", "CORT", "TJX", "BSX", "BCPC", "ELS", "FLO", "H", "G", "DKS", "AEIS", "COKE", "EQT", "ROAD", "AMP", "VC", "HAE", "CVX", "WSM", "AAPL", "DDS", "REGN", "INGR", "WH", "MEDP", "CMG", "JAZZ", "AMT", "AEE", "PEP", "ET", "NFG", "LAZ", "KFY", "OSIS", "PCTY", "DOV", "WDC", "LAMR", "MMSI", "NTNX", "ZBH", "IT", "GHC", "WMT", "PHM", "ATO", "ACMR", "MATX", "TKR", "MAIN", "OXY", "WCC", "NEE", "TTC", "OKE", "QSR", "HLNE", "TRU", "CRM", "BKR", "IBP", "AYI", "CNM", "EXP", "URBN", "SKYW", "SWKS", "DT", "AME", "WMG", "BOOT", "FLEX", "WES", "ELF", "F", "PBH", "MANH", "AOS", "OTIS", "APPF", "CPNG", "MKSI", "OLED", "XYL", "GPOR", "SLB", "TMO", "TTMI", "ADM", "TYL", "AMZN", "PEG", "EPR", "STAG", "FANG", "PAGP", "SMLR", "NOC", "CWH", "ADBE", "DECK", "TXT", "LOW", "NBIX", "AMCR", "MSM", "CVLT", "K", "CNP", "YUMC", "SPSC", "CRH", "A", "BRK-A", "LNTH", "MKTX", "RPRX", "CSX", "PII", "SAIC", "NET", "ADSK", "GMS", "CARR", "RMBS", "THC", "IVZ", "CTVA", "CRUS", "PAA", "NNN", "CBT", "AR", "WMS", "CHH", "WPC", "MMS", "ES", "TDW", "FDX", "OHI", "KMB", "WCN", "NKE", "POWI", "WAT", "CMI", "CLX", "LOGI", "OTEX", "BMY", "FIVE", "UPS", "YOU", "BBWI", "EXC", "PPL", "NUE", "EFX", "STRL", "AMG", "MPC", "WSO", "DXCM", "CVS", "IEX", "WHD", "DVN", "TRMB", "KAI", "AVY", "WST", "TMDX", "GM", "CIEN", "UAL", "NSP", "HXL", "ZM", "YELP", "KVUE", "TTD", "LNT", "FOUR", "MAT", "FLS", "ROST", "PSX", "RPM", "KEX", "LKQ", "CP", "LTH", "CARG", "DDOG", "CGNX", "BROS", "ANF", "LHX", "PFE", "NVR", "OC", "TMHC", "MARA", "PANW", "AL", "GTLS", "GNTX", "MIDD", "GPN", "EMN", "GLW", "AVT", "PEN", "INFA", "BCO", "STZ", "HST", "CBRE", "FTAI", "ASO", "THO", "D", "TRNO", "OWL", "ZBRA", "RRC", "NI", "CWEN", "BLD", "ABNB", "CHD", "ACIW", "SKX", "POOL", "SKY", "KO", "VAC", "ED", "DVA", "SLGN", "GPC", "RKLB", "AMED", "PSN", "IQV", "FUL", "WFRD", "LH", "CLH", "LPX", "MUSA", "FE", "SMCI", "VIRT", "GEHC", "MMM", "GTES", "LEA", "TDC", "MAS", "ACM", "GNRC", "CVCO", "DOCU", "DBX", "ESS", "COHR", "KDP", "PPG", "DOX", "GPI", "BDX", "VNT", "GIS", "FNF", "PGNY", "OPCH", "BOX", "UDR", "MOH", "RBA", "JLL", "SHOO", "SBUX", "EGP", "BXP", "MLM", "CRC", "TGTX", "MTD", "ODFL", "UFPI", "APA", "MYRG", "CELH", "FI", "VNOM", "GPK", "PARA", "TEX", "RVLV", "BRKR", "KEYS", "OMC", "CDE", "JBHT", "BIIB", "FCX", "SRE", "ACAD", "MDLZ", "CMS", "INCY", "MTZ", "OGN", "ST", "SPG", "BALL", "EPRT", "LFUS", "ATGE", "CUBE", "INSM", "HTHT", "GATX", "IP", "J", "EXLS", "VLO", "HOLX", "XPO", "MTCH", "DAL", "ALKS", "LYB", "ENTG", "SLM", "BL", "ARRY", "CNC", "LW", "FMC", "ELAN", "ARW", "KNF", "YETI", "CAVA", "ESI", "SITE", "TREX", "WEN", "ABG", "VNO", "TGT", "MKC", "HP", "RRX", "BFAM", "DHR", "AVB", "MHO", "R", "TTEK", "SEE", "CNXC", "CRI", "NOVT", "MGM", "AA", "TOST", "BG", "KIM", "MSTR", "SMPL", "LEVI", "REG", "VVV", "PINC", "WSC", "MSGS", "ROIV", "NVS", "ETR", "SMG", "TGNA", "HRI", "ZS", "VRNA", "CCJ", "ALGN", "AMH", "BLDR", "DX", "STLD", "SWX", "LYV", "PSTG", "INOD", "TGI", "PK", "HPE", "BEN", "LYFT", "BZ", "SON", "CHWY", "SHAK", "WDAY", "SO", "CBZ", "EVRG", "ROOT", "FRT", "AN", "GXO", "CHRW", "PYPL", "HR", "KHC", "CCL", "HL", "TCOM", "GDS", "MTSI", "LBRT", "VSEC", "COO", "WYNN", "HOG", "AXTA", "HRL", "INVH", "SR", "GWRE", "HSIC", "FTV", "BCC", "MGNI", "ACLS", "ZTO", "CCCS", "IDA", "BBY", "APTV", "MOG-A", "PZZA", "EQR", "MAA", "FND", "RBLX", "SKT", "LIVN", "DRS", "SWK", "BURL", "ARCC", "KBR", "SNX", "ON", "FIS", "VSCO", "WU", "CSGP", "AAOI", "EPAM", "TFX", "TAP", "BKH", "MOS", "SYNA", "JEF", "SM", "AKAM", "TSLA", "POST", "NSIT", "GOLF", "WHR", "TEAM", "ITGR", "RGC", "VOD", "AAON", "COIN", "FSLR", "DV", "ALNY", "SIG", "BC", "TECH", "BWA", "SAND", "DUK", "TNET", "M", "TRP", "TPH", "PLAY", "IRM", "MOD", "MAC", "TSSI", "NCLH", "NFE", "HGV", "QRVO", "BILL", "QTWO", "IPG", "REXR", "ETSY", "NE", "DASH", "CRGY", "INSP", "BE", "COTY", "PLD", "TMC", "AFRM", "DEI", "CBRL", "SMR", "EG", "DXC", "LSTR", "TIGR", "NJR", "CAG", "DAN", "AEO", "TSN", "HII", "COLM", "WY", "FCN", "KNX", "KRG", "HPQ", "ORA", "CRWD", "FR", "SOFI", "WRBY", "CLSK", "EIX", "OLN", "RYTM", "IONS", "RGLD", "CUZ", "WTRG", "AMKR", "GMED", "SNOW", "BRX", "ABR", "AXSM", "FROG", "WTW", "KTOS", "TDS", "VCYT", "OKTA", "DKNG", "APD", "ICLR", "AVDX", "O", "LSCC", "CRK", "RHI", "CNK", "IONQ", "EQIX", "BPMC", "GME", "CPB", "JXN", "SAIA", "B", "ENPH", "RIOT", "PTGX", "EYE", "APLE", "FUN", "MQ", "SIRI", "TTWO", "KSS", "TARS", "SAP", "BTU", "PNW", "ASGN", "NOK", "KRC", "WW", "GO", "MNDY", "SJM", "SYM", "VRNS", "AEM", "MHK", "MP", "VITL", "KKR", "PVH", "BBIO", "OGS", "KGC", "GEO", "NSA", "MASI", "CAR", "ABM", "GT", "MDB", "AMR", "CPT", "DAR", "APLD", "LITE", "IRTC", "FIVN", "LUV", "AVA", "HASI", "ARQT", "AVTR", "PRGO", "VTR", "HUBS", "CNX", "MCHP", "ROKU", "RXRX", "CENX", "ALK", "AVAV", "NVAX", "SPB", "DD", "CCI", "FRPT", "FUBO", "DOC", "EQH", "NOG", "AES", "PCG", "WBA", "TENB", "EL", "SMTC", "CUK", "PCOR", "OUST", "Z", "ARE", "SAM", "MIR", "XRAY", "CC", "BCRX", "ADMA", "SLAB", "ACHC", "DBRG", "NLY", "SOUN", "TWLO", "RDNT", "GRPN", "TNXP", "DOW", "CRL", "DINO", "BRZE", "BA", "RGTI", "PL", "UPST", "AGCO", "DLTR", "WK", "AKRO", "KYMR", "VERX", "TEVA", "UUUU", "ESTC", "PGY", "PI", "CE", "GH", "GTLB", "IR", "AAL", "STEP", "SGRY", "HSAI", "VTRS", "ICUI", "STLA", "ILMN", "COMP", "AEVA", "PRCT", "ACHR", "MRVL", "CPRI", "HCTI", "PARR", "NVST", "ALKT", "CWAN", "HTZ", "CYTK", "COMM", "MRCY", "TDOC", "CZR", "AMBA", "IFF", "SNAP", "QBTS", "ALGM", "CALX", "KD", "FL", "ZETA", "SLNO", "GKOS", "INTA", "BEAM", "LUMN", "AI", "ALC", "DNB", "RNA", "HCC", "NOV", "PTEN", "MRUS", "W", "CABO", "RNG", "FRSH", "CCOI", "PAAS", "MBLY", "SATS", "SITM", "KMX", "CFLT", "ENVX", "ALHC", "MAN", "MPW", "TVTX", "SG", "IREN", "INTC", "VSAT", "S", "CRNX", "BAX", "NCNO", "RDW", "CLF", "IOVA", "SUI", "CIFR", "PCT", "PATH", "FOLD", "PTON", "NGD", "RVMD", "AG", "VFC", "MUR", "TWST", "RIG", "AGI", "VERA", "FYBR", "DYN", "GENI", "ALB", "NUVL", "HUN", "ACVA", "ASH", "IRT", "CRSP", "EXAS", "NWL", "QS", "PENN", "SRPT", "ZLAB", "SPR", "ALIT", "JOBY", "RGEN", "WBD", "LCID", "IAC", "NVTS", "AAP", "MDGL", "VERV", "HBI", "APVO", "NIO", "TNDM", "VKTX", "APLS", "ACLX", "RELY", "RUN", "PCVX", "RKT", "U", "AMC", "RARE", "DOCN", "NEOG", "AUR", "TXG", "RHP", "OPEN", "CNR", "LUNR", "JBLU", "ASAN", "RIVN", "COLD", "BB", "ESLT", "NTLA", "DAVE", "JPM", "SEDG", "BTI", "GFL", "TME", "CRDO", "MRNA", "WFC", "CASY", "CLS", "QUBT", "TBBK", "PLUG", "SAN", "FUTU", "MS", "GS", "DB", "PFGC", "SEIC", "SRAD", "STT", "RXO", "MAG", "BMO", "NTRS", "FSK", "CCEP", "TIGO", "C", "IBKR", "COF", "ING", "ATAT", "RCAT", "EWBC", "URTH", "BBAI", "WBS", "BPOP", "BK", "OLLI", "BCS", "MT", "TGB", "SCHW", "BBVA", "UNM", "SF", "APG", "MKL", "OMF", "VNET", "SYF", "TCBI", "RYAAY", "AWK", "NVMI", "L", "RJF", "FERG", "BFH", "GRAB", "STWD", "ONB", "OZK", "UBS", "GRRR", "RNST", "GFI", "LYG", "TSM", "BAP", "BUD", "FNB", "NXT", "FHN", "RF", "CFG", "AER", "RITM", "STNE", "HBAN", "DTM", "ERJ", "FLUT", "CALM", "TTE", "CADE", "EQNR", "ZION", "QFIN", "GRND", "KEY", "GNW", "RY", "MTB", "ASND", "CBSH", "ITUB", "RELX", "TS", "CRBG", "LMND", "NWG", "WTFC", "QGEN", "MLGO", "SE", "ASB", "WRB", "CX", "CFR", "ARES", "PNFP", "HUT", "AXP", "SNV", "WULF", "VOYA", "SPHR", "XPEV", "HIG", "HDB", "PNC", "SHEL", "BKU", "BAM", "AXS", "GSK", "BILI", "WGS", "FCNCA", "NGG", "HMC", "BAC", "VLY", "TPL", "TAK", "CMA", "LDOS", "BTBT", "ALLY", "HWC", "UEC", "CINF", "HOLO", "TFC", "UL", "EOSE", "PLMR", "ACI", "FITB", "MUFG", "YMM", "SSRM", "HIW", "OGE", "MMYT", "USB", "DNN", "KC", "CYBR", "AIG", "UBSI", "IBN", "GLNG", "LNC", "TRV", "BOH", "GL", "CAMT", "BTDR", "MU", "STM", "WAL", "UMBF", "BNS", "PGR", "TPG", "CB", "ARGX", "AZN", "SLG", "SMFG", "THG", "WTM", "HMY", "CHKP", "CNO", "ORI", "ALL", "ZWS", "LEGN", "NTRA", "UMC", "KNSL", "AGO", "NU", "ONON", "AMX", "AIZ", "SSB", "PB", "BANC", "VAL", "MTG", "XP", "ZIM", "AEP", "PFSI", "PBF", "SNY", "MULN", "EH", "ABEV", "MET", "ACGL", "OSCR", "AFL", "AFG", "CHX", "RGA", "GFS", "GGB", "FRO", "WIX", "GBCI", "RIO", "CI", "TAL", "GMAB", "SIGI", "ERIE", "COLB", "PECO", "VIST", "PFG", "POR", "STNG", "NICE", "BHF", "WEX", "FMX", "AUB", "HUM", "MMC", "PBR-A", "TM", "SQM", "RNR", "ARR", "CWST", "RLI", "BIO", "JHX", "CMC", "ADC", "HLN", "PRU", "ESNT", "KMPR", "KNTK", "DHI", "DSGX", "DEO", "EEFT", "INFY", "ATKR", "GLBE", "KBH", "PSA", "JD", "WLK", "LEN", "RH", "FAF", "ELV", "PRGS", "GLOB", "AGNC", "ANET", "TRIP", "SRRK", "ASTS", "XENE", "TOL", "MTH", "BHVN", "SMMT"]
#tickers = ["KLAC", "NVDA", "NEU", "APH", "MSFT", "UI", "CME", "HLI", "EXEL", "HWM", "LRCX", "APP", "SCCO", "NFLX", "LLY", "EHC", "VRSK", "MCO", "RMD", "ALLE", "CTAS", "META", "CRS", "AGX", "INTU", "HALO", "RCL", "HEI", "CF", "GOOG", "EME", "DRI", "WWD", "TT", "TMUS", "BR", "BAH", "FTDR", "TDG", "FCFS", "CBOE", "VST", "JNJ", "AVGO", "BLK", "EAT", "NTAP", "IESC", "COP", "MTDR", "AIT", "AMAT", "SFM", "CW", "TPR", "STX", "RL", "HIMS", "WTS", "HCA", "NDAQ", "VRT", "AMGN", "COST", "ESE", "ROL", "MPLX", "FAST", "NVT", "CTRA", "BMI", "COR", "MELI", "WING", "NEM", "NSC", "FIX", "LRN", "BWXT", "EXPE", "POWL", "WELL", "SXT", "MA", "UTHR", "GD", "USFD", "PM", "ETN", "QDEL", "EVR", "MDT", "VEEV", "BKNG", "WINA", "FICO", "FSS", "FTNT", "PATK", "LECO", "GILD", "RSG", "MCK", "ICE", "CAKE", "PWR", "PLTR", "ALSN", "IPAR", "HESM", "GWW", "SYY", "ITW", "AWI", "PKG", "IBM", "QCOM", "CSCO", "CAH", "ITT", "LII", "DPZ", "URI", "TXRH", "TXN", "MO", "GSHD", "EBAY", "AJG", "FTI", "MSI", "ZTS", "CTRE", "IMO", "IDXX", "ORCL", "ITRI", "DY", "V", "GRMN", "PPC", "SPGI", "LEU", "UBER", "ALV", "LNG", "ADP", "SNPS", "TGLS", "GE", "PRIM", "UNP", "BSY", "MWA", "AXON", "TRGP", "EA", "ABT", "PH", "WAB", "FFIV", "JCI", "LIN", "VRSN", "MPWR", "TEL", "HD", "MAR", "MORN", "CACC", "NYT", "UHS", "QLYS", "SSNC", "CPRX", "LCII", "CL", "JBL", "OVV", "BX", "PJT", "YUM", "CVNA", "NXST", "FOX", "RRR", "DTE", "NTES", "WM", "LMT", "ACN", "DGX", "ROP", "MRK", "UGI", "BYD", "CR", "XOM", "DUOL", "MCD", "NDSN", "KTB", "LAD"]
# --- FULLY CORRECTED 'METRIC_NAME_MAP' ---
METRIC_NAME_MAP = {
    "Dividends_Plus_Buyback_to_FCF": "(Dividends + Share Buyback) / FCF", "CapEx_to_DepAmor": "CapEx / (Depr + Amor)",
    "ROA": "Return on Assets", "ROE": "Return on Equity", "ROIC": "Return On Invested Capital",
    "Cash_ROIC": "Cash Return On Invested Capital", "PS_Ratio": "P/Sales", "EPS_Diluted": "Earnings Per Share, Diluted",
    "Free_Cash_Flow": "Free Cash Flow", "FCF_to_Net_Income": "Free Cash Flow to Net Income", "Sales_Per_Share": "Sales Per Share",
    "FCF_Per_Share": "Free Cash Flow Per Share", "Piotroski_F-Score": "Piotroski F-Score", "PE_Ratio": "P/E",
    "Dividend_Yield": "Dividend Yield", "FCF_Yield": "FCF Yield", "Operating_Margin": "Operating Margin",
    "Liabilities_to_Equity": "Liabilities to Equity Ratio", "Dividend_Payout_Ratio": "Dividend Payout Ratio",
    "Operating_Leverage": "Operating Leverage", "Assets_Growth_TTM": "Assets Growth TTM", "Earnings_Growth_TTM": "Earnings Growth TTM",
    "FCF_Growth_TTM": "FCF Growth TTM", "Sales_Growth_TTM": "Sales Growth TTM", "Assets_Growth_QOQ": "Assets Growth QOQ",
    "Earnings_Growth_QOQ": "Earnings Growth QOQ", "FCF_Growth_QOQ": "FCF Growth QOQ", "Sales_Growth_QOQ": "Sales Growth QOQ",
    "Assets_Growth_YOY": "Assets Growth YOY", "Earnings_Growth_YOY": "Earnings Growth YOY", "FCF_Growth_YOY": "FCF Growth YOY",
    "Sales_Growth_YOY": "Sales Growth YOY", "Earnings_Yield": "Earnings Yield", "Market_Cap": "Market-Cap", "Debt_Ratio": "Debt Ratio",
    "Gross_Profit_Margin": "Gross Profit Margin", "Inventory_Turnover": "Inventory Turnover", "Net_Profit_Margin": "Net Profit Margin",
    "Asset_Turnover": "Asset Turnover", "Current_Ratio": "Current Ratio", "Dividends_to_FCF": "Dividends / FCF",
    "Interest_Coverage": "Interest Coverage", "Quick_Ratio": "Quick Ratio", "Share_Buyback_to_FCF": "Share Buyback / FCF",
    "Sharpe_Ratio": "Sharpe Ratio", "Relative_Z_Score": "Relative Z-Score", "Rolling_Market_Correlation": "Market Correlation",
    "Correlation_Score": "Correlation_Score", "Trend": "Trend", "Q_Score": "Q Score", "Coverage_Score": "Coverage Score",
    "Risk_Flag": "Risk_Flag", "Beta_to_SPY": "Beta_to_SPY", "GARCH_Vol": "GARCH_Vol", "Vision": "Vision", "Best_Factor": "Best_Factor",
    "Value_Factor": "Value Factor", "Profitability_Factor": "Profitability Factor", "Log_Log_Utility": "Log_Log_Utility",
    "Vol_Autocorr": "Vol_Autocorr", "Log_Log_Sharpe": "Log_Log_Sharpe", "Stop_Loss_Impact": "Stop_Loss_Impact",
    "AR_Coeff": "AR_Coeff", "Tangible_Book_Value": "Tangible Book Value", "Return_On_Tangible_Equity": "Return on Tangible Equity",
    "Insider_Ownership_Ratio": "Insider Ownership Ratio", "Earnings_Growth_Rate_5y": "5-Year Earnings Growth Rate",
    "Peter_Lynch_Fair_Value": "Peter Lynch Fair Value", "Peter_Lynch_Fair_Value_Upside": "Peter Lynch Fair Value Upside",
    "Revenue_Growth_Rate_5y": "5-Year Revenue Growth Rate", "Meets_Triple_Rule": "Meets Triple Rule", "Return_21d": "21-Day Return",
    "Return_63d": "63-Day Return", "Return_126d": "126-Day Return", "Return_252d": "252-Day Return", "Audit_Risk": "Audit Risk",
    "Board_Risk": "Board Risk", "Compensation_Risk": "Compensation Risk", "Shareholder_Rights_Risk": "Shareholder Rights Risk",
    "Overall_Risk": "Overall Risk", "Institutional_Ownership_Ratio": "Institutional Ownership Ratio",
    "Hurst_Exponent": "Hurst Exponent (Lo's R/S)", "Momentum": "Momentum", "Growth": "Growth", # <-- COMMA ADDED HERE
    "Earnings_Price_Ratio": "Earnings-Price Ratio (E/P)", "Book_to_Market_Ratio": "Book-to-Market Ratio (B/M)",
    "Beta_Down_Market": "Down-Market Beta", "Beta_Up_Market": "Up-Market Beta",
    "Carry": "Shareholder Yield (Carry)", "Relative_Carry": "Relative Carry vs Sector",
    "CS_Mean_Reversion": "Cross-Sectional Mean Reversion","Return_5d": "5-Day Return", # <--- ADDED NEW MAPPING
    "Return_10d": "10-Day Return",
}
METRIC_NAME_MAP.update({
    "Cash_And_Equivalents": "Cash and Equivalents",
    "Cash_Ratio": "Cash Ratio",
    "Equity_to_Total_Assets": "Equity-to-Total-Assets Ratio",
    "ROCE": "Return on Capital Employed",
    "EPS_Growth_5Y_Avg": "5Y EPS Growth",
    "Long_Term_EPS_Growth_Rate": "Long-Term EPS Growth",
    "EPS_Growth_Target_PE": "EPS Growth Target P/E",
    "EPS_Growth_Price_Target": "EPS Growth Price Target",
    "EPS_Growth_Price_Target_Distance_Pct": "Distance to EPS Growth Target",
    "EV_Sales_Lower_Trend_5Y": "EV/Sales Lower Trend Band 5Y",
    "EV_Sales_Trend_Midpoint_5Y": "EV/Sales Trend Midpoint 5Y",
    "EV_Sales_Upper_Trend_5Y": "EV/Sales Upper Trend Band 5Y",
    "EV_Sales_Implied_Target_Line": "EV/Sales Implied Target Line",
    "EV_EBITDA_Lower_Trend_5Y": "EV/EBITDA Lower Trend Band 5Y",
    "EV_EBITDA_Trend_Midpoint_5Y": "EV/EBITDA Trend Midpoint 5Y",
    "EV_EBITDA_Upper_Trend_5Y": "EV/EBITDA Upper Trend Band 5Y",
    "EV_EBITDA_Implied_Target_Line": "EV/EBITDA Implied Target Line",
})
REVERSE_METRIC_NAME_MAP = {v: k for k, v in METRIC_NAME_MAP.items()}

portfolio_ii_profile = {
    "id": "portfolio_ii",
    "name": "Portfolio II",
    "style": "Alpha Vol Target Momentum",
    "description": "Static metric-weight profile supplied for the second quant portfolio.",
}

portfolio_ii_metric_weights = {
    "(Dividends + Share Buyback) / FCF": 5.5,
    "Asset Turnover": 5.0,
    "CapEx / (Depr + Amor)": 5.0,
    "Current Ratio": 6.5,
    "Debt Ratio": 6.5,
    "Dividends / FCF": 6.0,
    "Gross Profit Margin": 8.0,
    "Interest Coverage": 3.0,
    "Inventory Turnover": 5.0,
    "Net Profit Margin": 7.0,
    "Quick Ratio": 5.0,
    "Return on Assets": 6.5,
    "Return on Equity": 7.5,
    "Share Buyback / FCF": 6.0,
    "Assets Growth TTM": 6.0,
    "Earnings Growth TTM": 6.0,
    "Assets Growth QOQ": 7.5,
    "Earnings Growth QOQ": 7.0,
    "Assets Growth YOY": 6.0,
    "Earnings Growth YOY": 7.0,
    "FCF Growth TTM": 5.5,
    "Sales Growth TTM": 6.0,
    "FCF Growth QOQ": 6.5,
    "Sales Growth QOQ": 6.0,
    "FCF Growth YOY": 6.5,
    "Sales Growth YOY": 7.0,
    "Dividend Yield": 4.5,
    "Earnings Yield": 7.0,
    "FCF Yield": 7.0,
    "Market-Cap": 5.0,
    "P/E": 5.0,
    "P/Sales": 5.0,
    "Free Cash Flow": 4.0,
    "Operating Margin": 5.0,
    "Free Cash Flow to Net Income": 6.0,
    "Liabilities to Equity Ratio": 5.0,
    "Earnings Per Share, Diluted": 5.0,
    "Sales Per Share": 5.0,
    "Piotroski F-Score": 7.0,
    "Free Cash Flow Per Share": 6.0,
    "Dividend Payout Ratio": 0.0,
    "Operating Leverage": 6.0,
    "Sharpe Ratio": 20.0,
    "Relative Z-Score": 20.0,
    "Cash Return On Invested Capital": 6.5,
    "Return On Invested Capital": 6.5,
}

portfolio_ii_weights = {
    REVERSE_METRIC_NAME_MAP.get(name, name): weight
    for name, weight in portfolio_ii_metric_weights.items()
}

# Columns excluded from IC / dynamic factor weighting (targets, composites, identifiers).
IC_EXCLUDED_FACTOR_COLUMNS = frozenset({
    "Ticker", "Name", "Sector", "Score", "Factor_Score", "Alpha_Score",
    "Return_5d", "Return_10d", "Return_21d", "Return_63d", "Return_126d", "Return_252d",
    "Risk_Flag", "Best_Factor",
})

# Near-duplicate factors: keep the member with highest Final_Weight after IC pass.
FACTOR_DUPLICATE_GROUPS = (
    ("Earnings_Yield", "Earnings_Price_Ratio"),
)


def ic_eligible_factor_columns(results_df: pd.DataFrame) -> list[str]:
    """Numeric columns safe to use as IC predictors (not returns, scores, or IDs)."""
    eligible = []
    for col in results_df.columns:
        if col in IC_EXCLUDED_FACTOR_COLUMNS:
            continue
        if "Return" in col:
            continue
        if not pd.api.types.is_numeric_dtype(results_df[col]):
            continue
        eligible.append(col)
    return eligible


def prune_duplicate_factor_weights(agg_df: pd.DataFrame) -> pd.DataFrame:
    """Zero duplicate-group losers and renormalize Final_Weight to 100%."""
    if agg_df.empty or "Final_Weight" not in agg_df.columns:
        return agg_df
    out = agg_df.copy()
    drop: set[str] = set()
    for group in FACTOR_DUPLICATE_GROUPS:
        present = [g for g in group if g in out.index]
        if len(present) < 2:
            continue
        weights = out.loc[present, "Final_Weight"].fillna(0.0)
        keep = weights.idxmax()
        drop.update(g for g in present if g != keep)
    if drop:
        out.loc[list(drop), "Final_Weight"] = 0.0
        if "Final_Score" in out.columns:
            out.loc[list(drop), "Final_Score"] = 0.0
        total = float(out["Final_Weight"].sum())
        if total > 0:
            out["Final_Weight"] = out["Final_Weight"] / total * 100.0
    return out


def apply_alpha_score_to_results_df(
    results_df: pd.DataFrame,
    rationale_df=None,
    *,
    static_weights=None,
    score_output_col: str = "Alpha_Score",
    set_primary_score: bool = True,
) -> pd.DataFrame:
    """
    Set composite score from IC Final_Weight table (display = scoring).
    Falls back to static default_weights if rationale is empty.
    """
    out = results_df.copy()
    alpha_raw = pd.Series(0.0, index=out.index, dtype=float)

    if rationale_df is not None and not rationale_df.empty and "Final_Weight" in rationale_df.columns:
        for short_name, row in rationale_df.iterrows():
            w = float(row.get("Final_Weight") or 0.0)
            if not np.isfinite(w) or w <= 0 or short_name not in out.columns:
                continue
            avg_ic = row.get("avg_ic", 0.0)
            rank_ascending = bool(pd.notna(avg_ic) and float(avg_ic) >= 0)
            alpha_raw += (
                out[short_name].rank(pct=True, ascending=rank_ascending).fillna(0.5) * w
            )

    if alpha_raw.abs().sum() <= 0 and static_weights:
        for long_name, weight in static_weights.items():
            w = float(weight) if weight is not None and np.isfinite(weight) else 0.0
            if w <= 0:
                continue
            short_name = REVERSE_METRIC_NAME_MAP.get(long_name, long_name)
            if short_name not in out.columns:
                continue
            alpha_raw += out[short_name].rank(pct=True, ascending=True).fillna(0.5) * w

    if alpha_raw.notna().any() and alpha_raw.abs().sum() > 0:
        med = float(alpha_raw.median())
        mad = float((alpha_raw - med).abs().median())
        denom = mad if mad > 0 else 1.0
        out[score_output_col] = 0.6745 * (alpha_raw - med) / denom
        if set_primary_score and out[score_output_col].notna().any():
            out["Alpha_Score"] = out[score_output_col]
            out["Score"] = out[score_output_col]
    elif set_primary_score:
        out[score_output_col] = np.nan
        if score_output_col == "Alpha_Score" and "Factor_Score" in out.columns:
            out["Score"] = out["Factor_Score"]
    return out
################################################################################
# SECTION 1: ALL FUNCTION DEFINITIONS
################################################################################

# --- Helper Functions ---
def calculate_growth(current, previous):
    if pd.isna(current) or pd.isna(previous) or previous == 0: return np.nan
    return (current - previous) / abs(previous) * 100

def metric_name(col):
    return METRIC_NAME_MAP.get(col, col)
def _yf_close_panel(raw, single_ticker=False):
    """Normalize yfinance download to a Close-price panel (handles MultiIndex layouts)."""
    if raw is None or raw.empty:
        return pd.DataFrame()
    if isinstance(raw.columns, pd.MultiIndex):
        for field in ("Close", "Adj Close"):
            if field in raw.columns.get_level_values(0):
                panel = raw[field].copy()
                panel.columns.name = None
                return panel.dropna(how="all")
            if field in raw.columns.get_level_values(1):
                panel = raw.xs(field, axis=1, level=1).copy()
                return panel.dropna(how="all")
    for field in ("Close", "Adj Close"):
        if field in raw.columns:
            if single_ticker:
                return raw[[field]].rename(columns={field: "Close"})
            return raw[[field]] if len(raw.columns) == 1 else raw
    if len(raw.columns) == 1:
        return raw.rename(columns={raw.columns[0]: "Close"})
    return pd.DataFrame()


def get_macro_data(ticker_symbol, start_date, end_date):
    """Fetches data specifically for the macro regime analysis."""
    _yf_throttle()
    data = yf.download(
        ticker_symbol,
        start=start_date,
        end=end_date,
        progress=False,
        auto_adjust=True,
    )
    if data is None or data.empty:
        return None
    if isinstance(data.columns, pd.MultiIndex) or "Close" not in data.columns:
        data = _yf_close_panel(data, single_ticker=True)
    if data is None or data.empty:
        return None
    return data
def get_value(df, possible_keys, col_index=0):
    for key in possible_keys:
        if key in df.index and df.loc[key] is not None:
            series = df.loc[key]
            if isinstance(series, pd.Series) and len(series) > col_index:
                val = series.iloc[col_index]
                return pd.to_numeric(val, errors='coerce') if val is not None else np.nan
            elif not isinstance(series, pd.Series):
                 val = series
                 return pd.to_numeric(val, errors='coerce') if val is not None else np.nan
    return np.nan
def fit_msar_and_plot(df, title):
    """
    Fits a 2-state Markov-Switching model to the turbulence series
    and creates an interactive plot of the high-volatility regime probability.
    """

    # --- 1. Basic validation ---
    if df.empty or df['Turbulence'].isnull().all() or len(df) < 50:
        st.warning(f"Not enough data to fit MSAR for {title}.")
        return None, None

    # Ensure Date exists and is sorted
    if 'Date' in df.columns:
        df = df.sort_values('Date')
    else:
        df = df.sort_index()

    # --- 2. Use level (not pct change), standardised ---
    # Many regime papers work on the level or a transformed level of the index.
    y = df['Turbulence'].astype(float).dropna()
    if len(y) < 50:
        st.warning(f"Not enough non-null turbulence data for {title}.")
        return None, None

    # Standardise to avoid scale issues across different assets/indices
    y_mean = y.mean()
    y_std = y.std()
    if y_std == 0 or np.isnan(y_std):
        st.warning(f"Turbulence series has zero or undefined variance for {title}.")
        return None, None

    y_stdized = (y - y_mean) / y_std

    # --- 3. Define and fit Markov-Switching model ---
    # 2 regimes, constant mean per regime, switching variance
    model = sm.tsa.MarkovRegression(
        y_stdized,
        k_regimes=2,
        trend='c',
        switching_variance=True
    )

    try:
        # Deterministic EM from default starting values (search_reps=0)
        res = model.fit(search_reps=0, disp=False)
    except Exception as e:
        st.error(f"MSAR model fitting failed for {title}: {e}")
        return None, None

    # --- 4. Identify high-volatility regime robustly ---
    # statsmodels stores regime-specific variances in res.params in a structured way,
    # but to avoid brittle direct indexing, we reconstruct regime variances
    # from the smoothed residuals per regime.

    # Smoothed probabilities: T x k array
    smoothed_probs = res.smoothed_marginal_probabilities

    # Approximate per-regime variance by weighting squared residuals
    # This is more robust than "last 2 params" assumptions.
    resid = res.resid
    regime_vars = []
    for k in range(model.k_regimes):
        weights = smoothed_probs[k]
        # Normalise weights to sum to 1 to avoid scale issues
        w_sum = weights.sum()
        if w_sum == 0:
            regime_vars.append(np.nan)
        else:
            regime_vars.append(np.sum(weights * (resid ** 2)) / w_sum)

    # Choose regime with highest variance as "high vol"
    high_vol_regime = int(np.nanargmax(regime_vars))

    # --- 5. Attach high-vol regime probability to df ---
    # Align smoothed probabilities with y index
    prob_series = pd.Series(
        smoothed_probs[high_vol_regime],
        index=y_stdized.index,
        name='MSAR_Event'
    )

    # Ensure df has Date aligned with y index; if not, join on index
    if 'Date' in df.columns:
        df = df.set_index(y_stdized.index)
    df['MSAR_Event'] = prob_series

    # --- 6. Plot with Plotly ---
    fig = go.Figure()
    # Use Date if available, else index
    x_vals = df['Date'] if 'Date' in df.columns else df.index

    fig.add_trace(go.Bar(
        x=x_vals,
        y=df['MSAR_Event'] * 100,
        name='Probability of High-Vol Regime',
        marker_color='rgba(26, 118, 255, 0.6)'
    ))
    fig.update_layout(
        title=f'MSAR-Detected Probability of High-Volatility Regime in {title}',
        yaxis_title='Probability (%)',
        template='plotly_dark',
        height=300,
        margin=dict(l=20, r=20, t=40, b=20)
    )
    fig.add_hline(
        y=50,
        line_dash="dash",
        line_color="gray",
        annotation_text="50% Threshold"
    )

    # --- 7. Summarise regimes (mean and volatility) ---
    # Regime-specific means are accessible directly through res.params for the constants.
    # To avoid fragile indexing, we reconstruct them using predicted means per regime.

    regime_means = []
    for k in range(model.k_regimes):
        # Approximate regime mean by weighting y with regime probabilities
        weights = smoothed_probs[k]
        w_sum = weights.sum()
        if w_sum == 0:
            regime_means.append(np.nan)
        else:
            regime_means.append(np.sum(weights * y_stdized) / w_sum)

    summary = pd.DataFrame(
        {
            'Mean (standardised)': regime_means,
            'Volatility (std dev, standardised)': np.sqrt(regime_vars),
        },
        index=[f'Regime {i}' for i in range(model.k_regimes)]
    )

    return fig, summary

def compute_z_scored_factors(results_df, default_weights):
    """
    Returns a DataFrame of cross-sectional z-scores for all factors
    that appear in default_weights and exist in results_df.
    """

    # Keep only factors that actually exist in results_df
    common_factors = [f for f in default_weights.keys() if f in results_df.columns]

    if not common_factors:
        # Nothing to score
        return pd.DataFrame(index=results_df.index)

    # Slice the factor columns
    factor_df = results_df[common_factors].copy()

    # Cross-sectional z-score per factor (column-wise)
    z_factors = (factor_df - factor_df.mean()) / factor_df.std(ddof=0)

    # If a factor has zero std (all same value), z-score becomes NaN; set to 0
    z_factors = z_factors.fillna(0.0)

    return z_factors

def apply_weighted_score(results_df, default_weights):
    """
    Adds a 'Score' column to results_df using z-scored factors
    and the given default_weights.
    """

    z_factors = compute_z_scored_factors(results_df, default_weights)

    if z_factors.empty:
        results_df['Score'] = np.nan
        return results_df

    # Align weights to the z_factors columns
    weights = pd.Series(
        {f: w for f, w in default_weights.items() if f in z_factors.columns},
        index=z_factors.columns
    )

    # Weighted sum across factors: Score_i = Σ_j (w_j * z_ij)
    results_df['Score'] = z_factors.mul(weights, axis=1).sum(axis=1)

    return results_df
def calculate_regime_aware_betas(stock_returns, market_returns, lookback=252,
                                 min_total_obs=60, min_regime_obs=20):
    """
    Calculates separate betas for up-market and down-market days, plus a conservative beta.

    - stock_returns: pd.Series of stock returns (aligned by date)
    - market_returns: pd.Series of market returns (aligned by date)
    - lookback: number of most recent observations to use
    - min_total_obs: minimum total observations required to attempt regime betas
    - min_regime_obs: minimum observations per regime (up/down) to trust separate betas

    Returns a dict:
        {
            'down_beta': float or np.nan,
            'up_beta': float or np.nan,
            'conservative_beta': float or np.nan
        }
    """

    # --- 1. Align and slice data ---
    df = pd.concat([stock_returns, market_returns], axis=1).dropna().tail(lookback)
    if df.empty or df.shape[0] < 5:
        # Not enough data to say anything meaningful
        return {'down_beta': np.nan, 'up_beta': np.nan, 'conservative_beta': np.nan}

    df.columns = ['stock', 'market']

    # --- 2. Split into regimes ---
    down_market_days = df[df['market'] < 0]
    up_market_days   = df[df['market'] >= 0]

    n_total = len(df)
    n_down  = len(down_market_days)
    n_up    = len(up_market_days)

    # --- 3. Basic sanity checks ---
    # If overall sample is tiny, just bail out
    if n_total < min_total_obs:
        return {'down_beta': np.nan, 'up_beta': np.nan, 'conservative_beta': np.nan}

    # Helper: robust single beta on full sample
    def overall_beta(data):
        # Avoid regression if market series is nearly constant
        if data['market'].std() < 1e-6 or np.isnan(data['market'].std()):
            return 0.0
        slope = linregress(data['market'], data['stock']).slope
        return slope

    # Helper: robust beta for a given regime
    def regime_beta(data):
        if len(data) < 3:
            return np.nan
        if data['market'].std() < 1e-6 or np.isnan(data['market'].std()):
            return np.nan
        slope = linregress(data['market'], data['stock']).slope
        return slope

    # --- 4. If one regime is too small, fall back to overall beta ---
    if (n_down < min_regime_obs) or (n_up < min_regime_obs):
        try:
            beta = overall_beta(df)
        except Exception:
            beta = np.nan

        return {
            'down_beta': beta,
            'up_beta': beta,
            # Conservative choice: treat overall beta as the risk measure
            'conservative_beta': beta
        }

    # --- 5. Compute separate betas for up and down regimes ---
    try:
        down_beta = regime_beta(down_market_days)
    except Exception:
        down_beta = np.nan

    try:
        up_beta = regime_beta(up_market_days)
    except Exception:
        up_beta = np.nan

    # --- 6. If both regime betas failed, fall back to overall ---
    if np.isnan(down_beta) and np.isnan(up_beta):
        try:
            beta = overall_beta(df)
        except Exception:
            beta = np.nan
        return {
            'down_beta': beta,
            'up_beta': beta,
            'conservative_beta': beta
        }

    # --- 7. Define conservative beta ---
    # One sensible choice: focus on downside risk – conservative_beta = max(down_beta, up_beta)
    # You can change this rule depending on your risk philosophy.
    betas = [b for b in [down_beta, up_beta] if not np.isnan(b)]
    if len(betas) == 0:
        conservative_beta = np.nan
    else:
        conservative_beta = max(betas)

    return {
        'down_beta': down_beta,
        'up_beta': up_beta,
        'conservative_beta': conservative_beta
    }


# --- Macro regime helpers (deterministic; MSAR uses search_reps=0) ---
def calculate_returns(price_df):
    """Daily percent returns from a yfinance OHLCV frame."""
    if price_df is None or price_df.empty:
        return pd.Series(dtype=float)
    close = price_df['Close'] if 'Close' in price_df.columns else price_df.iloc[:, 0]
    return close.pct_change(fill_method=None).dropna() * 100


def fit_garch_model(returns_series):
    try:
        scaled = returns_series.dropna().astype(float)
        scaled = scaled[np.isfinite(scaled)]
        if len(scaled) < 30 or scaled.std() < 1e-8:
            return None, "Insufficient return data for GARCH."
        model = arch_model(scaled, vol='Garch', p=1, q=1, rescale=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            warnings.filterwarnings(
                "ignore",
                category=RuntimeWarning,
                message=".*Values in x were outside bounds.*",
                module=r"scipy\.optimize\._slsqp_py",
            )
            res = model.fit(disp='off', show_warning=False)
        if getattr(res, "convergence_flag", 0) not in (0, None):
            return None, "GARCH optimizer did not converge."
        return res, "OK"
    except Exception as e:
        return None, str(e)


def _prepare_hmm_observations(values, min_obs=12, n_components=2):
    """
    Clean and z-score 1D series for hmmlearn (k-means init fails on flat/duplicate panels).
    """
    y = np.asarray(values, dtype=float).ravel()
    y = y[np.isfinite(y)]
    if len(y) < min_obs:
        return None
    std = float(np.std(y, ddof=1))
    if std < 1e-8:
        return None
    if len(np.unique(y)) < max(n_components * 2, 4):
        return None
    return ((y - np.mean(y)) / std).reshape(-1, 1)


def fit_hmm_gaussian(cond_vol_series, n_hidden_states):
    try:
        clean = cond_vol_series.dropna().astype(float)
        clean = clean[np.isfinite(clean.values)]
        y = _prepare_hmm_observations(
            clean.values,
            min_obs=30,
            n_components=n_hidden_states,
        )
        if y is None:
            return (None, None, None, None, None, None), "Insufficient data for HMM."
        model = GaussianHMM(
            n_components=n_hidden_states,
            covariance_type="diag",
            n_iter=200,
            random_state=SEED,
            init_params="stmc",
            params="stmc",
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            model.fit(y)
        probs = model.predict_proba(y)
        idx = clean.index[: len(y)]
        hmm_post_probs_df = pd.DataFrame(probs, index=idx)
        means = model.means_.flatten()
        covars = np.asarray(model.covars_)
        if covars.ndim == 3:
            sigmas = np.sqrt(np.maximum(covars[:, 0, 0], 1e-12))
        else:
            sigmas = np.sqrt(np.maximum(covars.reshape(-1), 1e-12))
        states = probs.argmax(axis=1)
        return (states, means, sigmas, None, hmm_post_probs_df, None), "OK"
    except Exception as e:
        return (None, None, None, None, None, None), str(e)


def fit_msar_model(returns_series, k_reg=3, order_ar=1, trend_msar='n'):
    try:
        y = returns_series.dropna().astype(float)
        if len(y) < 50 or y.std() < 1e-8:
            return None, "Insufficient data for MSAR."
        y_std = (y - y.mean()) / y.std()
        if not np.all(np.isfinite(y_std)) or float(y_std.std()) < 1e-8:
            return None, "Insufficient data for MSAR."
        trend = 'c' if trend_msar == 'c' else 'n'
        model = sm.tsa.MarkovRegression(
            y_std, k_regimes=k_reg, trend=trend, switching_variance=True
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            res = model.fit(search_reps=0, disp=False)
        return res, "OK"
    except Exception as e:
        return None, str(e)


def create_regime_table(hmm_states, hmm_means, hmm_sigmas, hmm_post_probs_df,
                        msar_states, msar_post_probs_df, rt_sp500):
    rows = []
    if hmm_post_probs_df is not None and not hmm_post_probs_df.empty:
        latest = hmm_post_probs_df.iloc[-1]
        regime = int(latest.idxmax()) if hasattr(latest, 'idxmax') else int(latest.argmax())
        rows.append({
            'Model': 'HMM (GARCH vol)',
            'Current Regime': regime,
            'Regime Probability': float(latest.max()),
        })
    if msar_post_probs_df is not None and not msar_post_probs_df.empty:
        latest = msar_post_probs_df.iloc[-1]
        regime = int(latest.idxmax()) if hasattr(latest, 'idxmax') else int(latest.argmax())
        rows.append({
            'Model': 'MSAR (returns)',
            'Current Regime': regime,
            'Regime Probability': float(latest.max()),
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def plot_vol_regimes_prob(dates, series, probs_df, title, y_axis_label=""):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=dates, y=series, name=y_axis_label or "Series", line=dict(color='lightgray')))
    for col in probs_df.columns:
        fig.add_trace(go.Scatter(x=probs_df.index, y=probs_df[col] * 100, name=f'Regime {col}', stackgroup='one'))
    fig.update_layout(title=title, yaxis_title='Probability (%)', template='plotly_dark', height=350)
    st.plotly_chart(fig, use_container_width=True)


def return_dist_stats(returns_series):
    st.dataframe(returns_series.describe().to_frame('Stats'))


def test_dist(returns_series, test_type):
    r = returns_series.dropna().astype(float)
    if r.empty:
        st.warning(f"No data for {test_type} test.")
        return
    if test_type == 'mean':
        t_stat, p_val = stats.ttest_1samp(r, 0.0, nan_policy='omit')
        st.write(f"Mean t-test: t={t_stat:.3f}, p={p_val:.4f}")
    elif test_type == 'normal':
        from scipy import stats as scipy_stats
        k2, p = scipy_stats.normaltest(r)
        st.write(f"D'Agostino K² normality: stat={k2:.3f}, p={p:.4f}")


def display_theoretical_background():
    st.header("Theoretical Background")
    st.markdown(
        """
        This dashboard combines cross-sectional factor scoring, regime detection (HMM / MSAR),
        turbulence (Mahalanobis) metrics, and portfolio construction with optional hedging.

        **Deterministic mode:** `SEED`, `ANALYSIS_END_DATE`, and `DETERMINISTIC_MODE` at the top of
        the script freeze randomness, data end dates, and concurrent result ordering so repeated
        runs match when inputs are unchanged.
        """
    )


def display_macro_regime_analysis():
    """
    Orchestrates and displays the entire macro volatility regime analysis.
    This function encapsulates the logic from the standalone regime analysis app.
    """
    st.header("📈 S&P 500 Macro Volatility Regime Analysis")
    st.info("This section analyzes the S&P 500 returns to identify the current market regime (e.g., Low, Medium, High Volatility). Understanding the macro 'weather' is crucial before selecting individual stocks.")

    # --- Configuration ---
    data_start_date = "2007-01-01"
    data_end_date = _analysis_end_str()
    n_hidden_states = 3  # HMM states
    k_regimes = 3      # MSAR regimes

    # --- Step 1: Fetch Data and Compute All Models ---
    with st.spinner("Fetching S&P 500 data and fitting GARCH, HMM, and MSAR models..."):
        # Use the renamed function to avoid conflicts
        sp500_daily_full_data = get_macro_data('^GSPC', data_start_date, data_end_date)
        
        if sp500_daily_full_data is None or sp500_daily_full_data.empty: # Added robustness check
            st.error("No valid S&P 500 data for analysis. Please check '^GSPC' ticker or date range.")
            return

        rt_sp500 = calculate_returns(sp500_daily_full_data)
        
        if rt_sp500 is None or rt_sp500.empty:
            st.error("No valid S&P 500 returns data for analysis.")
            return

        garch_results_sp500, garch_message = fit_garch_model(rt_sp500)
        garch_cond_vol_series_spx = garch_results_sp500.conditional_volatility if garch_results_sp500 else None

        # Check if GARCH result is valid before passing to HMM
        if garch_cond_vol_series_spx is None or garch_cond_vol_series_spx.empty or garch_cond_vol_series_spx.isnull().all(): # Added robustness check
            st.warning("GARCH conditional volatility could not be computed. Skipping HMM analysis.")
            hmm_results, hmm_message = (None, None, None, None, None, None), "Skipped due to GARCH failure."
        else:
            hmm_results, hmm_message = fit_hmm_gaussian(garch_cond_vol_series_spx, n_hidden_states)
        
        hmm_states, hmm_means, hmm_sigmas, _, hmm_post_probs_df, _ = hmm_results

        msar_results_sp500, msar_message = fit_msar_model(rt_sp500, k_reg=k_regimes, order_ar=1, trend_msar='n')
        msar_post_probs_df, msar_states = (None, None)
        if msar_results_sp500 and hasattr(msar_results_sp500, 'smoothed_marginal_probabilities'): # Added hasattr check
            msar_post_probs_df = msar_results_sp500.smoothed_marginal_probabilities
            if msar_post_probs_df is not None:
                msar_states = msar_post_probs_df.idxmax(axis=1).values

    # --- Step 2: Display Current Volatility Regime Table ---
    st.subheader("Current Market Regime & Implications")
    regime_table = create_regime_table(hmm_states, hmm_means, hmm_sigmas, hmm_post_probs_df, msar_states, msar_post_probs_df, rt_sp500)
    if regime_table is not None and not regime_table.empty:
        st.dataframe(regime_table, use_container_width=True)
    else:
        st.error("Could not generate regime table: one or more models failed to converge or data was insufficient.") # Improved error message

    # --- Step 3: Display Charts and Detailed Results in Expander ---
    with st.expander("View Detailed Charts and Model Diagnostics"):
        st.subheader("Visualizations")
        # HMM plot
        if hmm_post_probs_df is not None and garch_cond_vol_series_spx is not None: # Added check for garch_cond_vol_series_spx
            st.write("#### HMM Volatility Regime Probabilities")
            plot_vol_regimes_prob(
                hmm_post_probs_df.index, garch_cond_vol_series_spx, hmm_post_probs_df,
                "HMM on GARCH Conditional Volatility", y_axis_label="GARCH Cond. Vol (Daily %)"
            )
        # MSAR plot
        if msar_post_probs_df is not None:
            st.write("#### MSAR Volatility Regime Probabilities")
            plot_vol_regimes_prob(
                msar_post_probs_df.index, rt_sp500, msar_post_probs_df,
                "MSAR on S&P 500 Returns", y_axis_label="S&P 500 Daily Returns (%)"
            )

        st.subheader("Model Diagnostics")
        col1, col2 = st.columns(2)
        with col1:
            st.write("#### Return Distribution & Tests")
            return_dist_stats(rt_sp500)
            test_dist(rt_sp500, 'mean')
            test_dist(rt_sp500, 'normal')
        with col2:
            st.write("#### GARCH Model Results")
            if garch_results_sp500:
                st.text(garch_results_sp500.summary().as_text())
            else:
                st.error(garch_message)       


def _sanitize_symmetric_matrix(matrix, fallback_size=1, max_abs=1e6):
    """Return a finite clipped square matrix suitable for eigensolvers."""
    try:
        arr = np.asarray(matrix, dtype=float)
    except Exception:
        return np.eye(max(int(fallback_size or 1), 1))

    if arr.ndim != 2 or arr.shape[0] != arr.shape[1] or arr.size == 0:
        return np.eye(max(int(fallback_size or 1), 1))

    if not np.isfinite(arr).any():
        return np.eye(arr.shape[0])

    arr = np.nan_to_num(arr, nan=0.0, posinf=max_abs, neginf=-max_abs)
    arr = np.clip(arr, -max_abs, max_abs)
    arr = (arr + arr.T) / 2
    return arr


def _finite_avg_diagonal(matrix, default=1.0):
    diag = np.diag(np.asarray(matrix, dtype=float))
    diag = diag[np.isfinite(diag)]
    if diag.size == 0:
        return default
    avg = float(np.mean(np.clip(diag, 0.0, None)))
    return avg if np.isfinite(avg) and avg > 0 else default


def _ridge_covariance(returns_df, ridge_frac=1e-4):
    """Sample covariance + ridge (no sklearn OAS) — stable for turbulence loops."""
    X = returns_df.replace([np.inf, -np.inf], np.nan).fillna(0.0).values
    n_obs, n_vars = X.shape
    if n_vars < 1:
        return np.array([[]])
    if n_obs < 2:
        return np.eye(n_vars)
    sigma = np.cov(X, rowvar=False)
    sigma = _sanitize_symmetric_matrix(sigma, fallback_size=n_vars)
    ridge = max(ridge_frac * _finite_avg_diagonal(sigma), 1e-10)
    return sigma + ridge * np.eye(n_vars)


def _oas_covariance(returns_df, annualize=1.0):
    """OAS shrinkage with zero-variance column drop and ridge fallback."""
    clean = returns_df.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    std = clean.std(axis=0, ddof=1)
    valid_cols = std[std > 1e-8].index.tolist()
    if len(valid_cols) < 2:
        n = max(len(clean.columns), 1)
        return np.eye(n) * annualize
    panel = clean[valid_cols]
    if panel.shape[0] < panel.shape[1] + 1:
        cov = panel.cov().values * annualize
    else:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                cov = OAS().fit(panel).covariance_ * annualize
        except Exception:
            cov = panel.cov().values * annualize
    cov = _sanitize_symmetric_matrix(cov, fallback_size=len(valid_cols))
    m = cov.shape[0]
    ridge = max(1e-8 * _finite_avg_diagonal(cov), 1e-10)
    return cov + ridge * np.eye(m)


def _spectral_denoise(cov_matrix, n_obs, n_vars):
    """Marčenko–Pastur floor on eigenvalues; avoids blow-ups in precision matrices."""
    cov_matrix = _sanitize_symmetric_matrix(cov_matrix, fallback_size=max(int(n_vars or 1), 1))
    try:
        evals, evecs = eigh(cov_matrix, check_finite=False)
    except Exception:
        evals = np.full(cov_matrix.shape[0], _finite_avg_diagonal(cov_matrix))
        return cov_matrix, evals

    if not np.all(np.isfinite(evecs)):
        evals = np.full(cov_matrix.shape[0], _finite_avg_diagonal(cov_matrix))
        return cov_matrix, evals

    evals = np.nan_to_num(evals, nan=0.0, posinf=1e6, neginf=0.0)
    q = max(n_obs / max(n_vars, 1), 1.01)
    sigma_sq = float(np.mean(np.clip(evals, 0.0, 1e6)))
    if not np.isfinite(sigma_sq) or sigma_sq <= 0:
        sigma_sq = _finite_avg_diagonal(cov_matrix)
    mp_threshold = sigma_sq * (1 + (1 / q) + 2 * np.sqrt(1 / q))
    evals_denoised = np.clip(np.maximum(evals, mp_threshold * 0.1), 1e-12, 1e6)
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        cov_denoised = (evecs * evals_denoised) @ evecs.T
    cov_denoised = _sanitize_symmetric_matrix(
        cov_denoised,
        fallback_size=cov_matrix.shape[0],
    )
    return cov_denoised, evals_denoised


# Helper function required by the main function
def nearest_psd_matrix(matrix):
    """Project to PSD via eigenvalue clipping (avoids scipy SVD matmul warnings)."""
    try:
        arr = np.asarray(matrix, dtype=float)
        if arr.ndim != 2 or arr.shape[0] != arr.shape[1]:
            return arr
        arr = _sanitize_symmetric_matrix(arr, fallback_size=arr.shape[0])
        evals, evecs = np.linalg.eigh(arr)
        if not np.all(np.isfinite(evecs)):
            return arr
        evals = np.nan_to_num(evals, nan=0.0, posinf=1e6, neginf=0.0)
        evals = np.clip(evals, 1e-10, 1e6)
        with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
            psd = (evecs * evals) @ evecs.T
        return _sanitize_symmetric_matrix(psd, fallback_size=arr.shape[0])
    except Exception as e:
        logging.error(f"Error in PSD correction: {e}")
        n = len(matrix) if hasattr(matrix, "__len__") else 1
        return np.eye(max(n, 1))

def compute_turbulence(price_df, years=3, alpha=0.01):
    """
    Computes financial turbulence (Mahalanobis distance) from a price dataframe.
    Adapted from the original script to be more robust.
    """
    # Ensure 'Date' is the index
    if 'Date' in price_df.columns:
        price_df = price_df.set_index('Date')

    returns = price_df.pct_change().dropna()
    distances = []
    days_in_year = 252
    lookback_window = years * days_in_year

    if len(returns) < lookback_window:
        st.warning(f"Not enough data for {years}-year turbulence calculation. Need {lookback_window} days, have {len(returns)}.")
        return pd.DataFrame({'Turbulence': []}, index=[])

    for i in range(lookback_window, len(returns)):
        past_returns = returns.iloc[i - lookback_window : i]
        mu = past_returns.mean().values
        y = returns.iloc[i].values
        sigma = _ridge_covariance(past_returns, ridge_frac=max(alpha, 1e-4))
        inv_sig = np.linalg.pinv(sigma, rcond=1e-8)
        quad = float((y - mu).T @ inv_sig @ (y - mu))
        distances.append(max(0.0, quad) if np.isfinite(quad) else np.nan)

    turbulence_df = pd.DataFrame(
        {'Turbulence': distances},
        index=returns.index[lookback_window:]
    )
    return turbulence_df

def data_smoothing(turbulence_df):
    """
    Performs data smoothing by taking square root and monthly average.
    Adapted to use pandas resampling for cleaner code.
    """
    if turbulence_df.empty:
        return pd.DataFrame(columns=['Date', 'Turbulence'])
        
    # Take the square root of turbulence
    sqrt_turbulence = np.sqrt(turbulence_df['Turbulence'])

    # Compute monthly mean turbulence
    monthly_turbulence = sqrt_turbulence.resample("ME").mean().to_frame()
    monthly_turbulence = monthly_turbulence.rename(columns={"Turbulence": "Turbulence"})
    
    return monthly_turbulence.reset_index().rename(columns={'index':'Date'})

def fit_hmm_and_plot(df, title):
    """
    Fits a 2-state HMM, identifies regimes, and creates an interactive plot.
    Replaces the original script's manual implementation with hmmlearn and Plotly.
    """
    if df.empty or df["Turbulence"].isnull().all():
        st.warning(f"No valid data to fit HMM for {title}.")
        return None, None, None, None

    y = _prepare_hmm_observations(df["Turbulence"].values, min_obs=12, n_components=2)
    if y is None:
        st.warning(f"Insufficient variation for HMM fit: {title}.")
        return None, None, None, None

    n_obs = len(y)
    model = GaussianHMM(
        n_components=2,
        covariance_type="diag",
        n_iter=200,
        random_state=SEED,
        init_params="stmc",
        params="stmc",
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        model.fit(y)

    # Identify Event vs. Normal regimes (Event regime has higher mean/volatility)
    state_means = model.means_.flatten()
    event_index = np.argmax(state_means)
    normal_index = np.argmin(state_means)
    
    # Get smoothed probabilities
    smoothed_probs = model.predict_proba(y)
    df['Event'] = smoothed_probs[:, event_index]

    # Extract regime characteristics
    persistence = model.transmat_.diagonal()
    def _state_sigma(idx):
        c = np.asarray(model.covars_[idx])
        return float(np.sqrt(max(c.reshape(-1)[0], 1e-12)))

    event_regime = [persistence[event_index], model.means_[event_index][0], _state_sigma(event_index)]
    normal_regime = [persistence[normal_index], model.means_[normal_index][0], _state_sigma(normal_index)]

    # Create Plotly figure
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df['Date'], y=df['Event'] * 100,
        name='Probability of Event Regime',
        marker_color='rgba(239, 85, 59, 0.6)'
    ))
    fig.update_layout(
        title=f'HMM-Detected Probability of High-Turbulence Regime in {title}',
        yaxis_title='Probability (%)',
        template='plotly_dark',
        height=300,
        margin=dict(l=20, r=20, t=40, b=20)
    )
    fig.add_hline(y=50, line_dash="dash", line_color="gray", annotation_text="50% Threshold")

    return df[['Date', 'Event']], event_regime, normal_regime, fig

# --------------------------------------------------------------------------------------
# --- CORRECTED FUNCTION ---------------------------------------------------------------
# --------------------------------------------------------------------------------------
def display_turbulence_and_regime_analysis():
    """
    Main orchestrator function to run and display the entire analysis in Streamlit.
    (UPDATED to handle data failures and remove broken summary table)
    """
    st.header("🔥 Financial Turbulence & Macro Regime Detection")
    st.info("This analysis uses the Mahalanobis distance to measure financial turbulence. Hidden Markov (HMM) and Markov-Switching Autoregressive (MSAR) models then identify the probability of being in a high-turbulence 'event' regime.")

    with st.spinner("Fetching live macroeconomic and market data..."):
        econ_growth, inflation, sector_prices, currency_prices = fetch_turbulence_data()

    # --- ADDED: Graceful handling of data download failure ---
    if sector_prices.empty or currency_prices.empty: # Added robustness check
        st.warning("Could not proceed with turbulence analysis due to missing market data.")
        return # Stop the function here if data is unavailable

    with st.spinner("Calculating and smoothing financial turbulence..."):
        sector_turbulence = compute_turbulence(sector_prices, years=10)
        currency_turbulence = compute_turbulence(currency_prices, years=3)
        sector_turbulence_monthly = data_smoothing(sector_turbulence)
        currency_turbulence_monthly = data_smoothing(currency_turbulence)

    st.subheader("Regime Detection on Equity Turbulence")
    st.markdown("Comparing HMM (distribution-based) vs. MSAR (parameter-based) models.")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # HMM Analysis
        # Note: fit_hmm_and_plot expects 'Date' in index or a column. data_smoothing outputs 'Date' column.
        hmm_results_df, event_regime, normal_regime, hmm_fig = fit_hmm_and_plot(sector_turbulence_monthly.copy(), "Equity Turbulence (HMM)")
        if hmm_fig:
            st.plotly_chart(hmm_fig, use_container_width=True)

    with col2:
        # MSAR Analysis
        msar_fig, msar_summary = fit_msar_and_plot(sector_turbulence_monthly.copy(), "Equity Turbulence (MSAR)")
        if msar_fig:
            st.plotly_chart(msar_fig, use_container_width=True)

    if msar_summary is not None and not msar_summary.empty: # Added check for empty summary
        st.write("MSAR Detected Regime Parameters (for Equity Turbulence):")
        st.dataframe(msar_summary.style.format("{:.4f}"))
        
    # --- REMOVED: Broken summary table section ---
    # The following code was removed because the 'results' variable was never defined,
    # which would have caused a NameError.
# --------------------------------------------------------------------------------------
# --- END OF CORRECTION ----------------------------------------------------------------
# --------------------------------------------------------------------------------------
def calculate_robust_hedge_weights(
    core_portfolio_returns, 
    hedge_instrument_returns, 
    lambda_uncertainty=0.5,
    market_factor_for_regime='SPY' ### CHANGE: Added parameter to define the market regime
):
    """
    Calculates optimal hedge weights using a tracking error minimization framework
    that accounts for beta estimation uncertainty (regularization) and is calibrated
    to DOWN-MARKET regimes for maximum robustness.
    """
    # 1. Align data and drop NaNs
    common_index = core_portfolio_returns.index.intersection(hedge_instrument_returns.index)
    if len(common_index) < 60:
        logging.warning("Insufficient data for robust hedging. Returning zero weights.")
        return pd.Series(0.0, index=hedge_instrument_returns.columns)
        
    y = core_portfolio_returns.loc[common_index]
    X = hedge_instrument_returns.loc[common_index]

    ### CHANGE: Define regimes based on the market factor
    if market_factor_for_regime not in X.columns:
        logging.error(f"Market factor {market_factor_for_regime} not in hedge instruments. Falling back.")
        down_market_index = X.index # Fallback to using all data
    else:
        market_returns = X[market_factor_for_regime]
        down_market_index = market_returns[market_returns < 0].index
        if len(down_market_index) < 30: # Ensure enough data for stable estimates
            logging.warning("Insufficient down-market days for regime hedge. Using full sample.")
            down_market_index = X.index

    # Slice the data to only include down-market days for beta calculation
    y_down = y.loc[down_market_index]
    X_down = X.loc[down_market_index]

    # 2. Estimate Betas (B matrix) and Uncertainty using ONLY the down-market data
    betas = []
    beta_variances = []

    for stock in y.columns:
        # For each stock, regress its returns against ALL hedge instruments using down-market data
        model = Ridge(alpha=0.1, fit_intercept=True).fit(X_down, y_down[stock])
        betas.append(model.coef_)
        
        # Estimate uncertainty from the residuals of this down-market regression
        residuals = y_down[stock] - model.predict(X_down)
        beta_variances.append(np.var(residuals))

    B = np.array(betas)
    Omega_beta = np.diag(beta_variances)

    # 3. Construct Components for the Optimal Hedge Formula
    # IMPORTANT: The covariance matrices should still be calculated on the FULL dataset
    # to capture the overall risk structure, not just the down-market structure.
    Sigma_hedge = X.cov().values
    
    regularizer = B.T @ Omega_beta @ B
    robust_Sigma = Sigma_hedge + (lambda_uncertainty * regularizer)
    
    combined_df = pd.concat([y, X], axis=1)
    full_cov_matrix = combined_df.cov()
    Sigma_core_hedge = full_cov_matrix.loc[y.columns, X.columns].values
    sum_covariances = np.sum(Sigma_core_hedge, axis=0)
    
    # 4. Solve for Optimal Hedge Weights
    try:
        inv_robust_Sigma = np.linalg.inv(nearest_psd_matrix(robust_Sigma))
        optimal_hedge_weights = -1 * inv_robust_Sigma @ sum_covariances
        
        return pd.Series(optimal_hedge_weights, index=X.columns)
        
    except np.linalg.LinAlgError:
        logging.error("Robust hedging failed due to singular matrix. Returning zero weights.")
        return pd.Series(0.0, index=X.columns)

def fetch_macro_data(start_date="2018-01-01", end_date=None):
    """
    Fetches key macroeconomic time-series data from the FRED database.
    This version uses a default start date and calculates the end date automatically.
    """
    try:
        end_date = _analysis_end_datetime() if end_date is None else pd.Timestamp(end_date).to_pydatetime()
        
        ten_year_yield = fetch_fred_series('DGS10', start=start_date, end=end_date)
        stress_index = fetch_fred_series('STLFSI3', start=start_date, end=end_date)
        
        macro_df = pd.concat([ten_year_yield, stress_index], axis=1)
        macro_df.columns = ['Interest_Rate', 'Stress_Index']
        
        # Forward-fill to handle non-trading days, then back-fill any initial NaNs
        macro_df = macro_df.ffill().bfill()
        
        logging.info("Successfully fetched macroeconomic data.")
        return macro_df
    except Exception as e:
        logging.error(f"Failed to fetch macro data: {e}")
        # Return a dummy dataframe on failure to prevent crashes
        date_range = pd.date_range(start=start_date, end=_analysis_end_datetime())
        return pd.DataFrame(0, index=date_range, columns=['Interest_Rate', 'Stress_Index'])

def fetch_turbulence_data(end_date=None):
    """
    Fetches live data for economic growth, inflation, sectors, and currencies.
    This version is corrected to be robust against yfinance download failures.
    """
    end_date = _analysis_end_datetime() if end_date is None else pd.Timestamp(end_date).to_pydatetime()
    start_date = "1990-01-01"
    empty_df = pd.DataFrame()

    # 1. Economic Data from FRED
    try:
        fred_tickers = {
            'GNPC96': 'Economic Growth', # Real Gross National Product, Quarterly
            'CPIAUCSL': 'Inflation'       # Consumer Price Index, Monthly
        }
        econ_df = fetch_fred_dataframe(list(fred_tickers.keys()), start="1947-01-01", end=end_date)
        econ_df = econ_df.rename(columns=fred_tickers)
        econ_growth = econ_df[['Economic Growth']].dropna().pct_change() * 100
        inflation = econ_df[['Inflation']].dropna().pct_change() * 100
    except Exception as e:
        logging.error(f"Failed to fetch FRED data: {e}")
        # Return 4 empty dataframes to match the expected output signature
        return empty_df, empty_df, empty_df, empty_df

    # 2. S&P 500 Sector Data (Robust Download)
    sector_tickers = list(sector_etf_map.values())
    _yf_throttle()
    raw_sector_data = yf.download(
        sector_tickers,
        start=start_date,
        end=end_date,
        progress=False,
        auto_adjust=True,
        group_by="column",
    )
    sector_prices = _yf_close_panel(raw_sector_data)
    if sector_prices.empty:
        logging.error("yfinance download for sector tickers failed or returned invalid data.")

    currency_tickers = ['EURUSD=X', 'JPY=X', 'GBPUSD=X', 'CHF=X', 'CAD=X', 'AUDUSD=X', 'NZDUSD=X', 'SEK=X', 'NOK=X']
    _yf_throttle()
    raw_currency_data = yf.download(
        currency_tickers,
        start=start_date,
        end=end_date,
        progress=False,
        auto_adjust=True,
        group_by="column",
    )
    currency_prices = _yf_close_panel(raw_currency_data)
    if currency_prices.empty:
        logging.error("yfinance download for currency tickers failed or returned invalid data.")

    if sector_prices.empty or currency_prices.empty:
        return empty_df, empty_df, empty_df, empty_df

    return (
        econ_growth.reset_index().rename(columns={"index": "Date", "DATE": "Date"}),
        inflation.reset_index().rename(columns={"index": "Date", "DATE": "Date"}),
        sector_prices.reset_index().rename(columns={"index": "Date", "Date": "Date"}),
        currency_prices.reset_index().rename(columns={"index": "Date", "Date": "Date"}),
    )
def _run_analysis_on_subset(_data_subset, _all_possible_metrics, _reverse_metric_map):
    """
    Helper function to run the core factor stability analysis on a given subset of data.
    This encapsulates the logic of the original run_factor_stability_analysis function.
    """
    if _data_subset.empty or len(_data_subset.index.unique()) < 252: # Need at least a year of data
        logging.warning("Data subset is too small for meaningful stability analysis. Returning empty results.")
        return {metric: 0.0 for metric in _all_possible_metrics}, pd.DataFrame()

    time_horizons = {
        "1M": "Return_21d", "3M": "Return_63d",
        "6M": "Return_126d", "12M": "Return_252d",
    }
    valid_metric_cols = [c for c in _data_subset.columns if pd.api.types.is_numeric_dtype(_data_subset[c]) and 'Return' not in c and c not in ['Ticker', 'Name', 'Score']]
    stability_results = {}

    # Group data by date for cross-sectional analysis
    grouped_data = _data_subset.groupby(_data_subset.index)

    for horizon_label, target_column in time_horizons.items():
        if target_column in _data_subset.columns:
            historical_pure_returns = []
            # Iterate through time to perform point-in-time cross-sectional regressions
            for date, group in grouped_data:
                pure_returns_today = calculate_pure_returns(group, valid_metric_cols, target=target_column)
                if not pure_returns_today.empty:
                    historical_pure_returns.append(pure_returns_today)
            
            if historical_pure_returns:
                stability_df = analyze_coefficient_stability(historical_pure_returns)
                stability_results[horizon_label] = stability_df

    auto_weights, rationale_df = aggregate_stability_and_set_weights(
        stability_results, _all_possible_metrics, _reverse_metric_map
    )
    
    return auto_weights, rationale_df         
# --- Deep Dive Data Functions (for UI) ---
@lru_cache(maxsize=64)
def fetch_and_organize_deep_dive_data(_ticker_symbol):
    try:
        ticker = yf.Ticker(_ticker_symbol)
        info = ticker.info
        hist_10y = ticker.history(period="10y", auto_adjust=True, interval="1d").tz_localize(None) # Added tz_localize(None)
        financials = ticker.financials
        balance_sheet = ticker.balance_sheet
        cashflow = ticker.cashflow
        if not info: return {"Error": f"Could not retrieve info for {_ticker_symbol}."}
        price_data = {
            'Price': info.get('currentPrice', info.get('regularMarketPrice')), 'Change': info.get('regularMarketChange'),
            'Change (%)': info.get('regularMarketChangePercent', 0) * 100, 'Day Low': info.get('dayLow'),
            'Day High': info.get('dayHigh'), 'Year High': info.get('fiftyTwoWeekHigh'), 'Year Low': info.get('fiftyTwoWeekLow'),
            '50-Day Avg': info.get('fiftyDayAverage'), '200-Day Avg': info.get('twoHundredDayAverage'),
            'Exchange': info.get('exchange'), 'Volume': info.get('volume'), 'Avg Volume': info.get('averageVolume'),
            'Open': info.get('open'), 'Previous Close': info.get('previousClose'), 'Market Cap': info.get('marketCap'),
            'Shares Outstanding': info.get('sharesOutstanding'), 'Beta': info.get('beta'),
            'Enterprise Value': info.get('enterpriseValue')
        }
        perf_data = {}
        if not hist_10y.empty:
            close_prices = hist_10y['Close']
            periods = {'1D': 1, '5D': 5, '1M': 21, '3M': 63, '6M': 126, 'YTD': None, '1Y': 252, '3Y': 252*3, '5Y': 252*5, '10Y': 252*10, 'Max': len(close_prices)-1}
            for name, p in periods.items():
                try:
                    if name == 'YTD':
                        current_year_prices = close_prices[close_prices.index.year == _analysis_year()] # Get prices for current year
                        if not current_year_prices.empty: # Added check for empty current_year_prices
                            ytd_start_price = current_year_prices.iloc[0]
                            perf_data[name] = (close_prices.iloc[-1] / ytd_start_price - 1) * 100 if ytd_start_price > 0 else np.nan
                        else: perf_data[name] = np.nan
                    elif p is not None and len(close_prices) > p and p > 0:
                        start_price = close_prices.iloc[-(p+1)]
                        perf_data[name] = (close_prices.iloc[-1] / start_price - 1) * 100 if start_price > 0 else np.nan
                    elif p is None and name == 'Max' and len(close_prices) > 1:
                        start_price = close_prices.iloc[0]
                        perf_data[name] = (close_prices.iloc[-1] / start_price - 1) * 100 if start_price > 0 else np.nan
                    else: perf_data[name] = np.nan
                except IndexError: perf_data[name] = np.nan
        ratios_ttm = {
            'P/E Ratio (TTM)': info.get('trailingPE'), 'Forward P/E Ratio': info.get('forwardPE'),
            'P/S Ratio (TTM)': info.get('priceToSalesTrailing12Months'), 'P/B Ratio (TTM)': info.get('priceToBook'),
            'EV/Revenue (TTM)': info.get('enterpriseToRevenue'), 'EV/EBITDA (TTM)': info.get('enterpriseToEbitda'),
            'Earnings Yield (TTM)': (1 / info.get('trailingPE')) * 100 if info.get('trailingPE') and info.get('trailingPE') != 0 else np.nan,
            'FCF Yield (TTM)': (info.get('freeCashflow', 0) / info.get('marketCap', 1)) * 100 if info.get('marketCap') and info.get('marketCap') != 0 else np.nan,
            'Dividend Yield (TTM)': info.get('dividendYield', 0) * 100,
            'Payout Ratio (TTM)': info.get('payoutRatio'), 'Current Ratio (TTM)': info.get('currentRatio'),
            'Quick Ratio (TTM)': info.get('quickRatio'), 'Debt/Equity (TTM)': info.get('debtToEquity'),
            'Return on Equity (ROE, TTM)': info.get('returnOnEquity', 0) * 100,
            'Return on Assets (ROA, TTM)': info.get('returnOnAssets', 0) * 100,
            'Gross Margin (TTM)': info.get('grossMargins', 0) * 100,
            'Operating Margin (TTM)': info.get('operatingMargins', 0) * 100,
            'Profit Margin (TTM)': info.get('profitMargins', 0) * 100,
        }
        def statement_to_df(df):
            if df is None or df.empty: return pd.DataFrame({"Data Not Available": []})
            df_display = df.copy()
            df_display.index.name = "Metric"
            df_display.columns = [d.strftime('%Y-%m-%d') for d in df_display.columns]
            # FIX: Replaced deprecated .applymap() with .map()
            return df_display.map(lambda x: f'{x:,.0f}' if isinstance(x, (int, float)) else x)
        return {
            "Price Data": price_data, "Performance": perf_data, "Key Ratios (TTM)": ratios_ttm,
            "Income Statement": statement_to_df(financials), "Balance Sheet": statement_to_df(balance_sheet),
            "Cash Flow": statement_to_df(cashflow),
        }
    except Exception as e: return {"Error": f"An error occurred: {e}"}
# Place this in SECTION 1 with other function definitions
# Place this in SECTION 1 with other function definitions

def plot_factor_exposure_breakdown(portfolio_betas):
    """
    Creates an interactive bar chart showing the portfolio's exposure to different risk factors.
    """
    df = portfolio_betas.reset_index()
    df.columns = ['Factor', 'Beta Exposure']
    df = df.sort_values('Beta Exposure', key=abs, ascending=True)

    colors = ['#00CC96' if val >= 0 else '#EF553B' for val in df['Beta Exposure']]
    
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=df['Factor'],
        x=df['Beta Exposure'],
        orientation='h',
        marker_color=colors,
        hoverinfo='y+x',
        hovertemplate='<b>Factor:</b> %{y}<br><b>Exposure (Beta):</b> %{x:.3f}<extra></extra>'
    ))
    
    # Add a zero line for reference
    fig.add_shape(type="line", x0=0, y0=-0.5, x1=0, y1=len(df)-0.5,
                  line=dict(color="rgba(255, 255, 255, 0.5)", width=2))
    
    fig.update_layout(
        title_text='Systematic Risk Exposure Breakdown',
        xaxis_title='Portfolio Beta to Factor',
        yaxis_title=None,
        template='plotly_dark',
        showlegend=False,
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(showgrid=True, gridwidth=0.1, gridcolor='rgba(255, 255, 255, 0.1)'),
        yaxis=dict(showgrid=False)
    )
    return fig
def calculate_portfolio_factor_betas(portfolio_ts, factor_returns_df):
    import numpy as np
    import pandas as pd
    from sklearn.linear_model import Ridge

    if portfolio_ts.empty or factor_returns_df.empty:
        return pd.Series(0.0, index=factor_returns_df.columns, name="Factor Betas")

    common_idx = portfolio_ts.index.intersection(factor_returns_df.index)
    if len(common_idx) < 30:
        return pd.Series(0.0, index=factor_returns_df.columns, name="Factor Betas")

    y = portfolio_ts.loc[common_idx].copy()
    X = factor_returns_df.loc[common_idx].copy()

    # Clean inf → NaN
    X = X.replace([np.inf, -np.inf], np.nan)

    # Fill gaps (holiday/closed market)
    X = X.ffill().bfill()

    # Median fill
    X = X.fillna(X.median(numeric_only=True))

    # Drop hopeless columns
    X = X.dropna(axis=1, how='all')

    # Variance filter
    X = X.loc[:, X.std() > 1e-8]

    # Clean y
    y = y.replace([np.inf, -np.inf], np.nan).ffill().bfill().fillna(y.median())

    # Final alignment
    common_final = X.index.intersection(y.dropna().index)
    if len(common_final) < 20:
        print("DEBUG: Too few points after cleaning — falling back to SPY beta only")
        # Single-factor fallback to SPY if available
        if 'SPY' in factor_returns_df.columns:
            spy_ret = factor_returns_df['SPY'].loc[common_idx]
            if spy_ret.std() > 1e-8:
                slope = _safe_beta_slope(y, spy_ret)
                betas = pd.Series(0.0, index=factor_returns_df.columns)
                betas['SPY'] = slope
                return betas
        return pd.Series(0.0, index=factor_returns_df.columns, name="Factor Betas")

    X_final = X.loc[common_final]
    y_final = y.loc[common_final]

    # If still no columns with variation → fallback
    if X_final.empty or X_final.shape[1] == 0:
        print("DEBUG: No valid factors after all cleaning — falling back to SPY beta only")
        if 'SPY' in factor_returns_df.columns:
            spy_ret = factor_returns_df['SPY'].loc[common_final]
            if spy_ret.std() > 1e-8:
                slope = _safe_beta_slope(y_final, spy_ret)
                betas = pd.Series(0.0, index=factor_returns_df.columns)
                betas['SPY'] = slope
                return betas
        return pd.Series(0.0, index=factor_returns_df.columns, name="Factor Betas")

    try:
        model = Ridge(alpha=0.1).fit(X_final, y_final)
        betas = pd.Series(0.0, index=factor_returns_df.columns)
        for col, coef in zip(X_final.columns, model.coef_):
            betas[col] = coef
        return betas
    except Exception as e:
        print(f"ERROR in Ridge.fit: {str(e)}")
        print(f"X_final shape: {X_final.shape}, remaining cols: {list(X_final.columns)}")
        # Still fallback to SPY if possible
        if 'SPY' in factor_returns_df.columns:
            spy_ret = factor_returns_df['SPY'].loc[common_final]
            if spy_ret.std() > 1e-8:
                slope = _safe_beta_slope(y_final, spy_ret)
                betas = pd.Series(0.0, index=factor_returns_df.columns)
                betas['SPY'] = slope
                return betas
        return pd.Series(0.0, index=factor_returns_df.columns, name="Factor Betas")

def get_benchmark_metrics(benchmark_ticker="SPY", period="3y"):
    """
    Calculates key risk/return metrics for a benchmark ETF.
    """
    try:
        hist = yf.Ticker(benchmark_ticker).history(period=period, auto_adjust=True, interval="1d").tz_localize(None) # Added auto_adjust, interval, tz_localize
        if hist.empty or 'Close' not in hist.columns: # Added robustness check
            raise ValueError(f"No valid data for benchmark {benchmark_ticker}")

        returns = hist['Close'].pct_change(fill_method=None).dropna() # FIX: fill_method=None
        
        if returns.empty: # Added robustness check
            return {'Volatility': np.nan, 'Sharpe Ratio': np.nan}

        volatility = returns.std() * np.sqrt(252)
        sharpe_ratio = (returns.mean() * 252) / volatility if volatility > 0 else 0
        
        return {'Volatility': volatility, 'Sharpe Ratio': sharpe_ratio}
    except Exception as e:
        logging.error(f"Could not get benchmark metrics for {benchmark_ticker}: {e}")
        return {'Volatility': np.nan, 'Sharpe Ratio': np.nan}       
def winsorize_returns(returns_dict, lookback_T=126, d_max=6.0):
    """
    Winsorizes returns based on the robust z-score method described in
    "The Elements of Quantitative Investing".

    d_{i,t} = |log(1 + r_it)| / median(|log(1 + r_{i,t-1})|, ..., |log(1 + r_{i,t-T})|)

    Args:
        returns_dict (dict): Dictionary where keys are tickers and values are pd.Series of log returns.
        lookback_T (int): The lookback period (T) for the rolling median.
        d_max (float): The threshold. Returns whose score exceeds this are capped.

    Returns:
        dict: A new dictionary with the winsorized log return series.
    """
    winsorized_dict = {}
    total_winsorized_points = 0

    for ticker, log_returns in returns_dict.items():
        if log_returns.empty or len(log_returns) < lookback_T:
            winsorized_dict[ticker] = log_returns
            continue

        # Use simple returns for the formula's r_it component
        simple_returns = np.expm1(log_returns)
        
        # Calculate the absolute log returns for the median calculation
        abs_log_returns = log_returns.abs()
        
        # Calculate the rolling median denominator from the formula
        rolling_median_denom = abs_log_returns.rolling(window=lookback_T, min_periods=20).median().shift(1)
        
        
        # Avoid division by zero and fill NaNs robustly
        rolling_median_denom.replace(0, np.nan, inplace=True)
        # FIX: Replaced deprecated .fillna(method=...) with .ffill()
        rolling_median_denom.ffill(inplace=True)
        # Backfill any remaining NaNs at the beginning of the series
        rolling_median_denom.fillna(abs_log_returns.median(), inplace=True)
        
        # Calculate the d_it score for each point in time
        d_it = abs_log_returns / rolling_median_denom
        
        # Identify outliers
        outliers_mask = d_it > d_max
        
        if outliers_mask.any():
            total_winsorized_points += outliers_mask.sum()
            
            # Create a copy to modify
            winsorized_returns_series = log_returns.copy()
            
            # For each outlier, calculate the capped value
            # Capped |log(1+r)| = d_max * median(...)
            cap_value = d_max * rolling_median_denom[outliers_mask]
            
            # Preserve the original sign of the outlier return
            signed_cap = np.sign(log_returns[outliers_mask]) * cap_value
            
            # Apply the cap
            winsorized_returns_series[outliers_mask] = signed_cap
            
            winsorized_dict[ticker] = winsorized_returns_series
        else:
            # No outliers, just use the original series
            winsorized_dict[ticker] = log_returns
            
    logging.info(f"Winsorization complete. Capped {total_winsorized_points} outlier data points across all tickers.")
    return winsorized_dict
def display_deep_dive_data(ticker_symbol):
    data = fetch_and_organize_deep_dive_data(ticker_symbol)
    if "Error" in data:
        st.error(data["Error"])
        return
    for section, content in data.items():
        with st.expander(f"**{section}**", expanded=(section == "Key Ratios (TTM)")):
            if isinstance(content, dict):
                df = pd.DataFrame.from_dict(content, orient='index', columns=['Value'])
                df.index.name = 'Metric'
                df['Value'] = df['Value'].apply(lambda x: f"{x:,.2f}" if isinstance(x, (int, float)) else x)
                st.dataframe(df, use_container_width=True)
            elif isinstance(content, pd.DataFrame):
                st.dataframe(content, use_container_width=True)

# --- Advanced Metric & Data Fetching Functions ---
def fetch_all_etf_histories(_etf_list, period="3y"):
    """Batch-download ETF histories in one Yahoo request when possible."""
    symbols = sorted(set(_etf_list))
    etf_histories = {}
    if not symbols:
        return etf_histories
    try:
        _yf_throttle()
        raw = yf.download(
            symbols,
            period=period,
            auto_adjust=True,
            progress=False,
            group_by="ticker",
            threads=False,
        )
    except Exception as e:
        logging.error(f"Batch ETF download failed: {e}")
        return etf_histories

    if raw is None or raw.empty:
        return etf_histories

    def _normalize(hist):
        hist = hist.dropna(subset=["Close"])
        if hasattr(hist.index, "tz_localize"):
            try:
                hist.index = hist.index.tz_localize(None)
            except TypeError:
                hist.index = hist.index.tz_convert(None)
        return hist

    if isinstance(raw.columns, pd.MultiIndex):
        for sym in symbols:
            try:
                sub = raw[sym]
            except (KeyError, TypeError):
                continue
            if sub is None or sub.empty or "Close" not in sub.columns:
                continue
            hist = _normalize(sub.copy())
            if not hist.empty:
                etf_histories[sym] = hist
    elif len(symbols) == 1 and "Close" in raw.columns:
        hist = _normalize(raw.copy())
        if not hist.empty:
            etf_histories[symbols[0]] = hist

    return {k: etf_histories[k] for k in sorted(etf_histories)}


def _normalize_yf_history_frame(hist):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return pd.DataFrame()
    out = hist.copy().dropna(subset=["Close"])
    if hasattr(out.index, "tz_localize"):
        try:
            out.index = out.index.tz_localize(None)
        except TypeError:
            out.index = out.index.tz_convert(None)
    return out


def prime_ticker_history_cache(_tickers, period="5y"):
    """Batch-download stock histories once, then let per-ticker fundamentals run separately."""
    global _BATCH_TICKER_HISTORIES
    symbols = sorted({str(sym).upper().strip() for sym in _tickers if sym})
    _BATCH_TICKER_HISTORIES = {}
    if not symbols:
        return _BATCH_TICKER_HISTORIES
    try:
        _yf_throttle()
        raw = yf.download(
            symbols,
            period=period,
            interval="1d",
            auto_adjust=True,
            progress=False,
            group_by="ticker",
            threads=True,
        )
    except Exception as e:
        logging.warning(f"Batch stock history download failed; falling back per ticker: {e}")
        return _BATCH_TICKER_HISTORIES

    if raw is None or raw.empty:
        return _BATCH_TICKER_HISTORIES

    histories = {}
    if isinstance(raw.columns, pd.MultiIndex):
        first_level = set(raw.columns.get_level_values(0))
        last_level = set(raw.columns.get_level_values(-1))
        for sym in symbols:
            sub = pd.DataFrame()
            try:
                if sym in first_level:
                    sub = raw[sym]
                elif sym in last_level:
                    sub = raw.xs(sym, axis=1, level=-1)
            except (KeyError, TypeError):
                sub = pd.DataFrame()
            hist = _normalize_yf_history_frame(sub)
            if not hist.empty:
                histories[sym] = hist
    elif len(symbols) == 1:
        hist = _normalize_yf_history_frame(raw)
        if not hist.empty:
            histories[symbols[0]] = hist

    _BATCH_TICKER_HISTORIES = {k: histories[k] for k in sorted(histories)}
    logging.info("Batch stock history cache loaded %s/%s symbols", len(_BATCH_TICKER_HISTORIES), len(symbols))
    return _BATCH_TICKER_HISTORIES


def _cached_ticker_history(ticker_symbol):
    symbol = str(ticker_symbol).upper().strip()
    hist = _BATCH_TICKER_HISTORIES.get(symbol)
    return hist.copy() if hist is not None and not hist.empty else pd.DataFrame()



@retry(
    stop=stop_after_attempt(6),
    wait=wait_exponential(multiplier=2, min=5, max=120),
    retry=retry_if_exception(_yf_retryable),
    reraise=True,
)
def fetch_ticker_data(ticker_symbol):
    ticker = yf.Ticker(ticker_symbol)
    history = _cached_ticker_history(ticker_symbol)
    if history.empty:
        _yf_throttle()
        history = ticker.history(period="5y", auto_adjust=True, interval="1d").tz_localize(None)
    info = ticker.info
    financials = ticker.financials
    balancesheet = ticker.balance_sheet
    cashflow = ticker.cashflow
    quarterly_financials = ticker.quarterly_financials
    quarterly_balancesheet = ticker.quarterly_balance_sheet
    quarterly_cashflow = ticker.quarterly_cashflow
    return ticker, history, info, financials, balancesheet, cashflow, quarterly_financials, quarterly_balancesheet, quarterly_cashflow

# --- Quantitative Functions ---

def calculate_mahalanobis_metrics(returns, cov_matrix, periods=252):
    """
    Calculate Mahalanobis distance and MALV for precision matrix evaluation.
    MALV = variance of squared Mahalanobis distances (higher => healthier denoised cov).
    """
    try:
        if returns is None or getattr(returns, "empty", True):
            return np.nan, []

        if isinstance(cov_matrix, pd.DataFrame):
            tickers = [t for t in cov_matrix.index if t in returns.columns]
            if len(tickers) < 2:
                return np.nan, []
            returns = returns[tickers].copy()
            cov_arr = cov_matrix.loc[tickers, tickers].values.astype(float)
        else:
            cov_arr = np.asarray(cov_matrix, dtype=float)
            if cov_arr.ndim != 2 or cov_arr.shape[0] < 2:
                return np.nan, []
            n = min(cov_arr.shape[0], returns.shape[1])
            returns = returns.iloc[:, :n]
            cov_arr = cov_arr[:n, :n]

        returns = returns.replace([np.inf, -np.inf], np.nan).dropna(how="any")
        if len(returns) < max(10, periods // 10):
            return np.nan, []

        cov_arr = nearest_psd_matrix(cov_arr)
        if not np.all(np.isfinite(cov_arr)):
            return np.nan, []

        n = cov_arr.shape[0]
        ridge = max(1e-10, 1e-8 * _finite_avg_diagonal(cov_arr))
        cov_arr = cov_arr + ridge * np.eye(n)
        precision_matrix = np.linalg.pinv(cov_arr)
        precision_matrix = _sanitize_symmetric_matrix(
            precision_matrix,
            fallback_size=n,
            max_abs=1e12,
        )

        mahalanobis_distances = []
        for t in range(len(returns)):
            r_t = returns.iloc[t].values.astype(float)
            if not np.all(np.isfinite(r_t)):
                continue
            r_t = np.clip(r_t, -10.0, 10.0)
            with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
                quad = float(r_t @ precision_matrix @ r_t)
            if not np.isfinite(quad) or quad < 0:
                continue
            mahalanobis_distances.append(np.sqrt(quad))

        if len(mahalanobis_distances) < max(10, periods // 10):
            return np.nan, []

        mahalanobis_distances = np.array(mahalanobis_distances, dtype=float)
        malv = float(np.var(mahalanobis_distances**2, ddof=1))
        return malv if np.isfinite(malv) else np.nan, mahalanobis_distances
    except Exception as e:
        logging.error(f"Error in Mahalanobis calculation: {e}")
        return np.nan, []

def calculate_idiosyncratic_variance(returns_df, factor_returns_df, betas):
    """
    Calculate idiosyncratic variance for each asset.
    """
    try:
        idio_vars = {}
        # Align returns and factors
        common_index = returns_df.index.intersection(factor_returns_df.index)
        returns_df_aligned = returns_df.loc[common_index]
        factor_returns_df_aligned = factor_returns_df.loc[common_index]

        if returns_df_aligned.empty or factor_returns_df_aligned.empty: # Added robustness checks
            return pd.Series(0.0, index=returns_df.columns, name='IdioVariance')

        # Filter out factor columns that have zero variance for regression stability
        X_filtered = factor_returns_df_aligned.loc[:, factor_returns_df_aligned.std() > 1e-6] # Added filtering

        if X_filtered.empty: # If all factors have zero variance, idiosyncratic variance is total variance
            for ticker in returns_df_aligned.columns:
                idio_vars[ticker] = np.var(returns_df_aligned[ticker]) * 252
            return pd.Series(idio_vars, name='IdioVariance').fillna(0)

        for ticker in returns_df_aligned.columns:
            X = X_filtered.values
            y = returns_df_aligned[ticker].values
            
            # Simple regression to find residuals
            # Use Ridge for better stability if factors are highly correlated,
            # but LinearRegression is fine for residuals.
            model = LinearRegression().fit(X, y)
            residuals = y - model.predict(X)
            idio_vars[ticker] = np.var(residuals) * 252  # Annualized
        
        return pd.Series(idio_vars, name='IdioVariance').fillna(0)
    except Exception as e:
        logging.error(f"Error in idiosyncratic variance calculation: {e}")
        return pd.Series(0.0, index=returns_df.columns, name='IdioVariance')
def calculate_fmp_weights(returns_df, new_factor_returns, cov_matrix, existing_factors_returns=None):
    """
    Calculates CORRECTED Factor-Mimicking Portfolio (FMP) weights.
    The weights are calculated as w ∝ Σ⁻¹ * β, which maximizes factor exposure
    for a given level of portfolio variance.
    """
    try:
        tickers = returns_df.columns
        cov_matrix_psd = nearest_psd_matrix(cov_matrix)

        # Check for singularity after PSD adjustment
        if np.linalg.cond(cov_matrix_psd) > 1e10: # Added singularity check
            logging.warning("FMP: Covariance matrix is ill-conditioned after PSD. Returning equal weights.")
            return pd.Series(np.ones(len(tickers)) / len(tickers), index=tickers)

        precision_matrix = np.linalg.inv(cov_matrix_psd)
        
        common_idx = returns_df.index.intersection(new_factor_returns.index)
        if existing_factors_returns is not None:
            common_idx = common_idx.intersection(existing_factors_returns.index)

        aligned_returns = returns_df.loc[common_idx]
        aligned_new_factor = new_factor_returns.loc[common_idx]

        if existing_factors_returns is not None and not existing_factors_returns.empty:
            aligned_existing_factors = existing_factors_returns.loc[common_idx]
            # Ensure aligned_existing_factors has non-zero variance columns for regression
            X_existing_filtered = aligned_existing_factors.loc[:, aligned_existing_factors.std() > 1e-6] # Added filtering
            if not X_existing_filtered.empty:
                model = LinearRegression().fit(X_existing_filtered, aligned_new_factor)
                ortho_factor_series = aligned_new_factor - pd.Series(model.predict(X_existing_filtered), index=common_idx)
            else: # If existing factors are constant, new factor is already orthogonal
                ortho_factor_series = aligned_new_factor
        else:
            ortho_factor_series = aligned_new_factor

        # Ensure ortho_factor_series has variance for regression
        if ortho_factor_series.std() < 1e-6: # Added check for constant factor
            logging.warning("FMP: Orthogonalized factor has no variance. Returning equal weights.")
            return pd.Series(np.ones(len(tickers)) / len(tickers), index=tickers)

        # Estimate the betas of assets to the (orthogonalized) factor
        betas = []
        for ticker in aligned_returns.columns:
            # Use Ridge regression for more stable beta estimates
            model = Ridge(alpha=0.1).fit(ortho_factor_series.values.reshape(-1, 1), aligned_returns[ticker].values)
            betas.append(model.coef_[0])
        B = np.array(betas) # This is now a 1D array

        # The correct FMP formula is w ∝ Σ⁻¹ * β
        raw_weights = precision_matrix @ B
        
        # Normalize the raw weights to sum to 1 (for a long-only portfolio interpretation)
        # We take the absolute value to handle potential negative weights from the calculation
        abs_weights = np.abs(raw_weights)
        if abs_weights.sum() > 1e-9:
            final_weights = abs_weights / abs_weights.sum()
        else: # Fallback if all weights are zero
            final_weights = np.ones(len(tickers)) / len(tickers)

        return pd.Series(final_weights, index=tickers)

    except Exception as e:
        logging.error(f"Error in FMP calculation: {e}")
        return pd.Series(np.ones(len(returns_df.columns)) / len(returns_df.columns), index=returns_df.columns)
# --- CORRECTED PLOTTING FUNCTION 1 ---
def plot_sector_concentration(sector_counts):
    """
    Creates a colorful and interactive horizontal bar chart for sector concentration using Plotly.
    """
    df = sector_counts.reset_index()
    df.columns = ['Sector', 'Count']
    
    colors = px.colors.qualitative.Plotly
    num_colors = len(colors)
    sector_color_map = {sector: colors[i % num_colors] for i, sector in enumerate(df['Sector'])}
    
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=df['Sector'],
        x=df['Count'],
        orientation='h',
        marker_color=[sector_color_map[s] for s in df['Sector']],
        text=df['Count'],
        textposition='outside',
        hoverinfo='y+x',
        hovertemplate='<b>Sector:</b> %{y}<br><b>Count:</b> %{x}<extra></extra>'
    ))

    fig.update_layout(
        title_text='Sector Concentration in Long Book',
        xaxis_title='Number of Stocks',
        yaxis_title=None,
        template='plotly_dark',
        showlegend=False,
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(showgrid=False),
        yaxis=dict(
            autorange="reversed",
            showgrid=False
        )
    )
    return fig

# --- CORRECTED PLOTTING FUNCTION 2 ---
def plot_factor_correlations(factor_correlations):
    """
    Creates an interactive bar chart for factor correlations, coloring bars by sign (positive/negative).
    """
    df = factor_correlations.reset_index()
    df.columns = ['Factor', 'Correlation']
    
    colors = ['#00CC96' if val >= 0 else '#EF553B' for val in df['Correlation']]
    
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=df['Factor'],
        x=df['Correlation'],
        orientation='h',
        marker_color=colors,
        text=[f'{c:.3f}' for c in df['Correlation']],
        textposition='outside',
        hoverinfo='y+x',
        hovertemplate='<b>Factor ETF:</b> %{y}<br><b>Correlation:</b> %{x:.3f}<extra></extra>'
    ))
    
    fig.update_layout(
        title_text='Long Book Correlation to Factor ETFs',
        xaxis_title='Correlation Coefficient',
        yaxis_title=None,
        template='plotly_dark',
        showlegend=False,
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(showgrid=False, zeroline=True, zerolinewidth=2, zerolinecolor='gray'),
        yaxis=dict(
            autorange="reversed",
            showgrid=False
        )
    )
    return fig

def calculate_cross_sectional_alpha_ic(
    results_df,
    returns_dict,
    score_col="Alpha_Score",
    forward_days=21,
    min_names=40,
    lookback_days=252,
    step=5,
):
    """
    Time-averaged cross-sectional Spearman IC: snapshot Alpha_Score vs forward simple
    return over the next ``forward_days`` trading days, recomputed from each anchor date.
    """
    empty = {
        "ic": np.nan,
        "ic_mean": np.nan,
        "ic_std": np.nan,
        "ic_obs": 0,
        "ic_snapshot": np.nan,
        "ic_horizon_days": int(forward_days),
    }
    if results_df is None or results_df.empty or not returns_dict or "Ticker" not in results_df.columns:
        return empty.copy()
    col = score_col if score_col in results_df.columns else None
    if col is None and "Score" in results_df.columns:
        col = "Score"
    if col is None:
        return empty.copy()

    scores = (
        results_df.dropna(subset=["Ticker"])
        .drop_duplicates(subset=["Ticker"], keep="first")
        .set_index("Ticker")[col]
        .astype(float)
    )
    simple = {}
    for ticker, log_r in returns_dict.items():
        if ticker not in scores.index or log_r is None or len(log_r) < forward_days + 10:
            continue
        s = np.expm1(pd.Series(log_r).astype(float))
        if not s.empty:
            simple[ticker] = s
    if not simple:
        return empty.copy()
    rets = pd.DataFrame(simple).sort_index()
    tickers = scores.index.intersection(rets.columns)
    if len(tickers) < min_names:
        return empty.copy()
    scores = scores.loc[tickers]
    rets = rets[tickers]

    def _cs_ic_at(pos):
        fwd = (1.0 + rets.iloc[pos + 1 : pos + 1 + forward_days]).prod(axis=0) - 1.0
        panel = pd.DataFrame({"score": scores, "fwd": fwd})
        panel = panel.replace([np.inf, -np.inf], np.nan).dropna()
        if len(panel) < min_names:
            return np.nan
        if panel["score"].std() < 1e-12 or panel["fwd"].std() < 1e-12:
            return np.nan
        return panel["score"].corr(panel["fwd"], method="spearman")

    last_pos = len(rets) - forward_days - 1
    if last_pos < 0:
        return empty.copy()
    start_pos = max(0, last_pos - lookback_days)
    ic_list = []
    for pos in range(start_pos, last_pos + 1, max(1, step)):
        ic = _cs_ic_at(pos)
        if pd.notna(ic):
            ic_list.append(float(ic))

    ic_snapshot = _cs_ic_at(last_pos)
    ic_mean = float(np.mean(ic_list)) if ic_list else np.nan
    ic_std = float(np.std(ic_list, ddof=1)) if len(ic_list) > 1 else np.nan
    out = empty.copy()
    out["ic_mean"] = ic_mean
    out["ic_std"] = ic_std
    out["ic_obs"] = len(ic_list)
    out["ic_snapshot"] = float(ic_snapshot) if pd.notna(ic_snapshot) else np.nan
    out["ic"] = ic_mean if pd.notna(ic_mean) else out["ic_snapshot"]
    return out


def calculate_portfolio_information_ratio(portfolio_returns_ts, benchmark_returns_ts):
    """Annualized information ratio: active return vs benchmark / tracking error."""
    try:
        port = pd.to_numeric(portfolio_returns_ts, errors="coerce").dropna()
        bench = pd.to_numeric(benchmark_returns_ts, errors="coerce").dropna()
        aligned = pd.concat([port.rename("p"), bench.rename("b")], axis=1).dropna()
        if len(aligned) < 20:
            return np.nan
        active = aligned["p"] - aligned["b"]
        if active.std() < 1e-12:
            return 0.0
        mean_active = active.mean() * 252
        te = active.std() * np.sqrt(252)
        return mean_active / te if te > 0 else np.nan
    except Exception as e:
        logging.error(f"Error in calculate_portfolio_information_ratio: {e}")
        return np.nan

def calculate_information_metrics(forecasted_alphas_ts, portfolio_returns_ts, benchmark_returns_ts):
    """
    Calculate Information Coefficient (IC) and Information Ratio (IR).
    
    Args:
        forecasted_alphas_ts (pd.Series): Time series of forecasted alpha (e.g., from alpha_weights).
        portfolio_returns_ts (pd.Series): Time series of portfolio's realized returns.
        benchmark_returns_ts (pd.Series): Time series of benchmark's realized returns (e.g., SPY).

    Returns:
        tuple: (Information Coefficient, Information Ratio) or (np.nan, np.nan).
    """
    try:
        # --- Robustly prepare series for concatenation ---
        series_to_concat = []
        if not forecasted_alphas_ts.empty:
            series_to_concat.append(forecasted_alphas_ts.rename('alpha_forecast'))
        if not portfolio_returns_ts.empty:
            series_to_concat.append(portfolio_returns_ts.rename('portfolio_returns'))
        if not benchmark_returns_ts.empty:
            series_to_concat.append(benchmark_returns_ts.rename('benchmark_returns'))

        if len(series_to_concat) < 2: # Need at least two series to calculate correlation or active returns
            logging.warning("Insufficient non-empty series for IC/IR calculation after filtering.")
            return np.nan, np.nan
            
        # Align and concatenate
        aligned_df = pd.concat(series_to_concat, axis=1).dropna()
        
        # Explicitly ensure numeric dtypes, coercing errors
        for col in aligned_df.columns:
            aligned_df[col] = pd.to_numeric(aligned_df[col], errors='coerce')
        aligned_df = aligned_df.dropna() # Drop NaNs introduced by coercion

        if len(aligned_df) < 20: 
            logging.warning("Insufficient data for IC/IR calculation after alignment and coercion (need >=20 points).")
            return np.nan, np.nan
        
        # Ensure all expected columns are present after concat/dropna/coercion
        if 'alpha_forecast' not in aligned_df.columns or \
           'portfolio_returns' not in aligned_df.columns or \
           'benchmark_returns' not in aligned_df.columns:
            logging.warning("One or more essential columns ('alpha_forecast', 'portfolio_returns', 'benchmark_returns') missing after alignment. Skipping IC/IR.")
            return np.nan, np.nan

        alpha_forecast = aligned_df['alpha_forecast']
        portfolio_returns = aligned_df['portfolio_returns']
        benchmark_returns = aligned_df['benchmark_returns']

        # Information Coefficient (Spearman for robustness)
        # Ensure both series have variance for correlation
        if alpha_forecast.std() < 1e-9 or portfolio_returns.std() < 1e-9:
            ic = 0.0 # No variability, no correlation
        else:
            ic = alpha_forecast.corr(portfolio_returns, method='spearman')
        
        # Information Ratio (IR)
        active_returns = portfolio_returns - benchmark_returns
        
        if active_returns.std() == 0: # Check for constant active returns
            ir = 0.0 # No variability, so no active risk. IR is 0.
        else:
            mean_active_return = active_returns.mean() * 252 # Annualize mean active return
            tracking_error = active_returns.std() * np.sqrt(252) # Annualize tracking error
            ir = mean_active_return / tracking_error if tracking_error > 0 else np.nan
        
        return ic, ir
    except Exception as e:
        logging.error(f"Error in calculate_information_metrics: {e}")
        return np.nan, np.nan
def decompose_portfolio_risk(portfolio_returns_df, weights_df, factor_returns_df, factor_cov_matrix):
    """
    Decomposes the portfolio's total variance into systematic (factor) and specific (idiosyncratic) risk.
    Based on the principles of the Fundamental Law of Active Management.

    Args:
        portfolio_returns_df (pd.DataFrame): DataFrame of the portfolio's constituent stock returns.
        weights_df (pd.DataFrame): DataFrame with 'Ticker' and 'Weight' columns.
        factor_returns_df (pd.DataFrame): DataFrame of returns for the risk factors.
        factor_cov_matrix (pd.DataFrame): The covariance matrix of the factor returns.

    Returns:
        tuple: A tuple containing (total_variance, systematic_variance, specific_variance).
    """
    try:
        p_weights = weights_df.set_index('Ticker')['Weight']
        
        # 1. Calculate the total variance of the portfolio directly from its return series
        # Ensure returns are aligned and only valid tickers from weights_df are used
        aligned_returns = portfolio_returns_df.reindex(columns=p_weights.index).dropna(how='all')
        if aligned_returns.empty: # Added robustness check
            logging.warning("Aligned portfolio returns are empty for risk decomposition.")
            return np.nan, np.nan, np.nan

        # Reindex weights to aligned_returns.columns and fill NA with 0
        final_p_weights = p_weights.reindex(aligned_returns.columns).fillna(0)
        
        # Ensure weights sum to 1 to represent a portfolio
        if final_p_weights.sum() == 0: # Added robustness check
            logging.warning("Portfolio weights sum to zero for risk decomposition.")
            return np.nan, np.nan, np.nan
        final_p_weights = final_p_weights / final_p_weights.sum() # Normalize weights

        portfolio_ts = (aligned_returns * final_p_weights).sum(axis=1)
        total_variance = portfolio_ts.var() * 252  # Annualized

        # 2. Calculate each stock's beta exposure to the factors
        common_idx = aligned_returns.index.intersection(factor_returns_df.index)
        aligned_stock_returns = aligned_returns.loc[common_idx]
        aligned_factor_returns = factor_returns_df.loc[common_idx]
        
        # Added robustness checks for data length for regression
        if aligned_stock_returns.empty or aligned_factor_returns.empty or aligned_stock_returns.shape[0] < aligned_factor_returns.shape[1] + 2:
            logging.warning("Insufficient data for stable beta estimation in risk decomposition.")
            return total_variance, 0.0, total_variance # Assume all risk is specific if betas can't be estimated

        # Filter out factor columns that have zero variance for regression stability
        X_filtered = aligned_factor_returns.loc[:, aligned_factor_returns.std() > 1e-6]
        if X_filtered.empty: # Added robustness check
            logging.warning("All factor returns have zero variance. Assuming all risk is specific.")
            return total_variance, 0.0, total_variance

        betas_df = pd.DataFrame(index=aligned_stock_returns.columns, columns=X_filtered.columns)
        for ticker in aligned_stock_returns.columns:
            model = Ridge(alpha=0.1).fit(X_filtered, aligned_stock_returns[ticker])
            betas_df.loc[ticker] = model.coef_
        
        # Map betas back to the full set of factor columns, filling 0 for dropped ones
        full_betas_df = pd.DataFrame(0.0, index=betas_df.index, columns=factor_returns_df.columns)
        full_betas_df.loc[betas_df.index, X_filtered.columns] = betas_df

        # 3. Calculate Systematic (Factor) Variance: (w*B)' * F * (w*B)
        # w*B gives the weighted beta exposure of the portfolio to each factor
        portfolio_betas = (final_p_weights.values @ full_betas_df.values)
        
        # Ensure factor_cov_matrix is PSD
        factor_cov_matrix_psd = nearest_psd_matrix(factor_cov_matrix)

        systematic_variance = portfolio_betas.T @ factor_cov_matrix_psd @ portfolio_betas

        # 4. Calculate Specific (Idiosyncratic) Variance
        specific_variance = total_variance - systematic_variance
        
        # Ensure non-negative specific variance
        if specific_variance < 0:
            specific_variance = 0.0
            systematic_variance = total_variance - specific_variance # Recalculate if specific was negative

        return total_variance, systematic_variance, specific_variance

    except Exception as e:
        logging.error(f"Error in risk decomposition: {e}")
        return np.nan, np.nan, np.nan
# --- All Individual Metric Calculation Functions ---
def calculate_garch_volatility(returns, window=252, dist='t'):
    if returns.empty or len(returns) < window or returns.isna().all(): return np.nan
    try:
        # GARCH model expects non-zero mean and some variance to fit
        scaled_returns = returns.dropna() * 100 # Scale returns for better numerical stability in GARCH
        if len(scaled_returns) < 5 or scaled_returns.std() < 1e-6: return np.nan
        
        model = arch_model(scaled_returns, vol='Garch', p=1, q=1, dist=dist, rescale=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            warnings.filterwarnings(
                "ignore",
                category=RuntimeWarning,
                message=".*Values in x were outside bounds.*",
                module=r"scipy\.optimize\._slsqp_py",
            )
            res = model.fit(disp='off', last_obs=None, options={'maxiter': 500}, show_warning=False)
        if getattr(res, "convergence_flag", 0) not in (0, None):
            return returns[-window:].std() * np.sqrt(252)
        cond_vol = res.conditional_volatility.iloc[-1] / 100 # Unscale volatility
        return cond_vol * np.sqrt(252)
    except Exception as e: # Explicitly capture exception
        logging.warning(f"GARCH for {returns.name if isinstance(returns, pd.Series) else 'N/A'} failed: {e}. Falling back to simple historical vol.") # Added logging
        return returns[-window:].std() * np.sqrt(252)
        
def calculate_log_log_utility(returns):
    if returns.empty or returns.isna().all(): return np.nan
    try:
        # Clip to ensure log1p doesn't get values too close to -1 for stability
        # and ensure inner log1p operates on positive values
        safe_returns = returns.clip(lower=-0.9999) # Added clipping
        log_1p_returns = np.log1p(safe_returns) # log(1 + r)
        
        positive_log_returns = log_1p_returns[log_1p_returns > 0]
        if positive_log_returns.empty: return np.nan
        
        log_log_utility = np.mean(np.log1p(positive_log_returns))
        return log_log_utility if np.isfinite(log_log_utility) else np.nan
    except Exception as e: # Added specific exception and logging
        logging.warning(f"Error in calculate_log_log_utility: {e}")
        return np.nan

def calculate_annualized_sharpe(log_returns, window=252, risk_free_rate=0.04):
    """Annualized Sharpe from daily log returns (mean/vol * sqrt(252) formulation)."""
    if log_returns is None or log_returns.empty:
        return np.nan
    r = log_returns.dropna().tail(window)
    if len(r) < 30:
        return np.nan
    ann_mean = float(r.mean() * 252)
    ann_vol = float(r.std(ddof=1) * np.sqrt(252))
    if ann_vol < 1e-10 or not np.isfinite(ann_vol):
        return np.nan
    sharpe = (ann_mean - risk_free_rate) / ann_vol
    return float(sharpe) if np.isfinite(sharpe) else np.nan


def calculate_log_log_sharpe(returns, window=252, risk_free_rate=0.04):
    if returns.empty or len(returns.dropna()) < window: return np.nan # Added dropna and better length check
    try:
        safe_returns = returns[-window:].clip(lower=-0.9999).dropna() # Added dropna
        if len(safe_returns) < window/2: return np.nan # Ensure enough data after dropna
        
        log_returns = np.log1p(safe_returns)
        log_log_returns = log_returns[log_returns > 0]
        
        if log_log_returns.empty or log_log_returns.isna().all(): return np.nan
        
        # Annualize
        mean_return = log_log_returns.mean() * 252
        std_return = log_log_returns.std() * np.sqrt(252)
        
        # Convert annual risk-free rate to daily for comparison if needed, though for Sharpe, it's consistent
        # daily_rf = risk_free_rate / 252 # This seems to be comparing annual mean to daily rf. Better to annualize RF.
        annual_rf = risk_free_rate # Corrected to annual RF for annualized mean_return

        if std_return is None or std_return == 0 or pd.isna(std_return): return np.nan
        
        # Using annual_rf directly as mean_return is also annualized
        return (mean_return - annual_rf) / std_return
    except Exception as e: # Added specific exception and logging
        logging.warning(f"Error in calculate_log_log_sharpe: {e}")
        return np.nan

def calculate_volatility_autocorrelation(returns, window=252):
    if returns.empty or len(returns.dropna()) < window: return np.nan # Added dropna and better length check
    try:
        # Use absolute returns or squared returns for volatility persistence
        squared_returns = (returns[-window:]**2).dropna()
        if len(squared_returns) < 2: return np.nan
        return squared_returns.autocorr(lag=1)
    except Exception as e: # Added specific exception and logging
        logging.warning(f"Error in calculate_volatility_autocorrelation: {e}")
        return np.nan

def calculate_stop_loss_impact(returns, stop_loss_level=-0.04):
    if returns.empty: return np.nan
    return (returns < stop_loss_level).mean()

def calculate_ar_coefficient(returns, lags=1, window=252):
    if returns.empty or returns.isna().all(): return np.nan
    effective_window = min(window, len(returns))
    if effective_window < 20: return np.nan # Need enough data for regression

    # Prepare data for AR(1) regression
    y_series = returns[-effective_window:].dropna()
    X_series = y_series.shift(lags).dropna() # Lagged returns
    y_series = y_series.reindex(X_series.index) # Align y
    
    if len(X_series) < 10: return np.nan # Need enough aligned data points
    
    try:
        # Check for zero variance in X_series to prevent linregress failure
        if X_series.std() < 1e-6: # Added check for constant X_series
            return 0.0 # No variability in lagged returns, so coefficient is 0
        
        slope, _, _, p_value, _ = linregress(X_series, y_series)
        # Only return coefficient if statistically significant and finite
        return slope if p_value < 0.1 and np.isfinite(slope) else 0.0
    except Exception as e: # Catch specific exception
        logging.warning(f"Error in calculate_ar_coefficient: {e}") # Added logging
        return 0.0

def breakout(price, lookback=20, smooth=5):
    if len(price) < lookback: return np.nan
    roll_max = price.rolling(lookback, min_periods=lookback//2).max()
    roll_min = price.rolling(lookback, min_periods=lookback//2).min()
    roll_mean = (roll_max + roll_min) / 2.0
    output = 40.0 * ((price - roll_mean) / (roll_max - roll_min))
    smoothed_output = output.ewm(span=smooth, min_periods=smooth//2).mean()
    scaled_output = (smoothed_output + 40.0) / 80.0
    return scaled_output.iloc[-1] if not scaled_output.empty else np.nan
def calculate_volatility_adjusted_z_score(full_prices_series, ticker="Unknown", metric="Z-score", sector=None):
    """
    Calculates a robust, volatility-adjusted Z-score for a price or relative strength series.

    The Z-score measures how far the current price (log-transformed) is from its rolling median,
    scaled by an adaptive dispersion measure. The dispersion is adjusted by recent volatility
    relative to historical volatility to make the score 'volatility-adjusted'.

    Args:
        full_prices_series (pd.Series): The full history of the price or relative strength series.
                                        This should ideally be the longest available series.
        ticker (str): Ticker symbol for logging.
        metric (str): Name of the metric for logging.
        sector (str): Sector for applying a heuristic adjustment.

    Returns:
        float: The volatility-adjusted Z-score, or np.nan if calculation fails.
    """
    if full_prices_series.empty or full_prices_series.isna().any() or (full_prices_series <= 0).any():
        logging.error(f"Invalid price data for {metric} calculation (Ticker: {ticker}): empty, contains NaN, or non-positive values")
        return np.nan

    min_data_for_vol_and_zscore = 252 # Minimum days needed for a stable annualized volatility and meaningful Z-score
    min_data_for_median_mad = 63 # Minimum days for robust median/MAD for the z-score window

    if len(full_prices_series) < min_data_for_vol_and_zscore:
        logging.error(f"Insufficient data length for {metric} calculation (Ticker: {ticker}): {len(full_prices_series)} < {min_data_for_vol_and_zscore} days")
        return np.nan

    # Calculate log returns for volatility measures
    daily_log_returns = np.log(full_prices_series / full_prices_series.shift(1)).dropna()
    
    if daily_log_returns.empty or len(daily_log_returns) < min_data_for_vol_and_zscore:
        logging.error(f"Insufficient valid return data for {metric} calculation (Ticker: {ticker}) after dropping NaNs (need {min_data_for_vol_and_zscore} days).")
        return np.nan

    # 1. Calculate historical volatility (longer term, more stable)
    historical_vol = daily_log_returns.std() * np.sqrt(252) # Annualized historical volatility from the entire series
    
    # 2. Define the current observation window for recent volatility
    recent_vol_window = 63 # approx 3 months
    if len(daily_log_returns) < recent_vol_window:
        logging.warning(f"Not enough recent data for current volatility for {ticker} ({len(daily_log_returns)} days). Using available length for recent vol.")
        current_vol = daily_log_returns.std() * np.sqrt(252) # Fallback to full series vol if not enough recent
    else:
        current_vol = daily_log_returns.tail(recent_vol_window).std() * np.sqrt(252) # Annualized recent volatility

    # Handle zero volatilities
    if historical_vol == 0 or np.isnan(historical_vol):
        vol_factor = 1.0
    else:
        vol_factor = current_vol / historical_vol
    
    # Adaptive window for Z-score calculation (for median/MAD of log prices)
    # This window influences how far back we look for the 'mean' (median_y) and 'std' (MAD)
    # It adapts based on vol_factor: higher volatility -> larger window for more robust stats; lower vol -> smaller, more responsive window.
    # Min 126 days (6 months), Max 504 days (2 years)
    adaptive_z_score_window = int(min(max(126, 252 * (1 + vol_factor)), 504))
    
    # Ensure the window does not exceed the available data length of the full_prices_series
    actual_z_score_window = min(len(full_prices_series), adaptive_z_score_window)

    if actual_z_score_window < min_data_for_median_mad:
        logging.warning(f"Insufficient data for Z-score median/MAD calculation for {ticker} (actual window {actual_z_score_window} < {min_data_for_median_mad}). Returning NaN.")
        return np.nan

    logging.info(f"Calculating {metric} for {ticker} with adaptive Z-score window {actual_z_score_window} days (vol_factor: {vol_factor:.2f})")

    # Use the adaptive window for log-transformed prices to calculate median and MAD
    y = np.log(full_prices_series.tail(actual_z_score_window)).values
    median_y = np.median(y)
    mad = np.median(np.abs(y - median_y))

    if mad == 0 or np.isnan(mad):
        logging.warning(f"Zero or NaN MAD in {metric} calculation for {ticker}")
        return np.nan

    # The robust Z-score calculation:
    # (Current log price - Median log price) / (Robust dispersion * Volatility scaling * Sector scaling)
    # 0.6745 is the factor to convert MAD to standard deviation for normal distribution.
    robust_z = 0.6745 * (y[-1] - median_y) / (mad * vol_factor)
    
    return robust_z

def recalculate_relative_z_scores(top_15_df, etf_histories, period="3y", window=252, min_window=200):
    """
    Recalculates relative Z-scores for a list of stocks against their benchmark ETFs.
    Modified to pass the full relative strength series to calculate_volatility_adjusted_z_score.
    """
    relative_z_scores = []
    for idx, row in top_15_df.iterrows():
        ticker = row['Ticker']
        best_factor = row['Best_Factor']
        sector = row['Sector']
        try:
            logging.info(f"Recalculating Z-Score for {ticker}, Best_Factor: {best_factor}")
            
            history = yf.Ticker(ticker).history(period=period, auto_adjust=True, interval="1d").tz_localize(None)
            etf_history = etf_histories.get(best_factor)

            if not history.empty and etf_history is not None and not etf_history.empty:
                etf_history = etf_history.copy()
                etf_history.index = etf_history.index.tz_localize(None)
                
                # Align the full series, then calculate the relative strength
                common_index_full = history.index.intersection(etf_history.index)
                
                if len(common_index_full) >= min_window: # Ensure enough data for a meaningful Z-score
                    aligned_stock_full = history['Close'][common_index_full]
                    aligned_etf_full = etf_history['Close'][common_index_full]
                    
                    if (aligned_etf_full == 0).any():
                        logging.warning(f"Zero prices found in ETF {best_factor} for {ticker}, cannot calculate relative strength.")
                        relative_z_scores.append(np.nan)
                        continue

                    full_relative_strength = aligned_stock_full / aligned_etf_full
                    
                    if not full_relative_strength.isna().any() and (full_relative_strength > 0).all() and np.isfinite(full_relative_strength).all():
                        # Pass the FULL relative strength series to the Z-score function
                        z_score = calculate_volatility_adjusted_z_score(full_relative_strength, ticker=ticker, sector=sector)
                        relative_z_scores.append(z_score)
                        logging.info(f"Calculated Z-Score for {ticker} vs {best_factor}: {z_score:.4f}")
                    else:
                        relative_z_scores.append(np.nan)
                        logging.warning(f"Invalid full relative strength data for {ticker} vs {best_factor}")
                else:
                    relative_z_scores.append(np.nan)
                    logging.warning(f"Insufficient data for {ticker} vs {best_factor}: {len(common_index_full)} days")
            else:
                relative_z_scores.append(np.nan)
                logging.warning(f"Empty history for {ticker} or {best_factor}")
        except Exception as e:
            relative_z_scores.append(np.nan)
            logging.error(f"Error recalculating Z-Score for {ticker}: {str(e)}")
            
    return relative_z_scores

def calculate_portfolio_relative_z_score(weighted_df, etf_histories, best_etf, period="3y", window=252, min_window=200):
    """
    Calculates the relative Z-score of the entire portfolio against its best-correlated ETF.
    Modified to pass the full relative strength series to calculate_volatility_adjusted_z_score.
    """
    portfolio_prices = None

    if 'Weight' not in weighted_df.columns or weighted_df['Weight'].sum() == 0:
        logging.warning("Invalid weights for portfolio Z-score calculation.")
        return np.nan, best_etf

    for idx, row in weighted_df.iterrows():
        ticker = row['Ticker']
        weight = row['Weight']
        try:
            history = yf.Ticker(ticker).history(period=period, auto_adjust=True, interval="1d").tz_localize(None)
            if history.empty or 'Close' not in history.columns or len(history) < 2:
                continue

            # Rebase individual stock prices to 100 at the start of its history for weighted sum
            # We need sufficient history for rebasing, otherwise `iloc[0]` might fail or be misleading.
            # Use `min_window` as a heuristic minimum for rebasing stability.
            if len(history) < min_window:
                logging.debug(f"Skipping {ticker} for portfolio Z-score: insufficient history ({len(history)} < {min_window})")
                continue

            rebased_prices = 100 * (history['Close'] / history['Close'].iloc[0])

            if portfolio_prices is None:
                portfolio_prices = rebased_prices * weight
            else:
                # Align indices when adding, fill NaNs with 0
                portfolio_prices = portfolio_prices.add(rebased_prices * weight, fill_value=0)

        except Exception as e:
            logging.error(f"Error getting history for {ticker} in portfolio Z-score calc: {e}")
            continue

    if portfolio_prices is None or portfolio_prices.empty:
        logging.error("Failed to construct portfolio price series for Z-score calculation.")
        return np.nan, best_etf

    portfolio_prices = portfolio_prices.dropna()
    if portfolio_prices.empty:
        logging.error("Portfolio price series is empty after dropping NaNs.")
        return np.nan, best_etf

    etf_prices_df = etf_histories.get(best_etf)
    if etf_prices_df is None or etf_prices_df.empty or len(etf_prices_df) < 2:
        logging.warning(f"No history for best ETF '{best_etf}' in portfolio Z-score calculation.")
        return np.nan, best_etf

    # Rebase ETF prices to 100 at its history start
    etf_prices = 100 * (etf_prices_df['Close'] / etf_prices_df['Close'].iloc[0])

    # Align portfolio and ETF prices (take the common period for the full relative strength calculation)
    # CRITICAL FIX: Removed [-window:] slicing here. Pass the FULL common history.
    common_index_full = portfolio_prices.index.intersection(etf_prices.index)

    if len(common_index_full) < min_window: # Ensure minimum history for Z-score calculation
        logging.warning(f"Insufficient overlap for full portfolio vs {best_etf}: {len(common_index_full)} days (need at least {min_window})")
        return np.nan, best_etf

    aligned_portfolio_full = portfolio_prices.loc[common_index_full]
    aligned_etf_full = etf_prices.loc[common_index_full]

    if (aligned_etf_full == 0).any(): 
        logging.warning(f"Zero prices found in ETF {best_etf}, cannot calculate relative strength for portfolio.")
        return np.nan, best_etf

    full_relative = aligned_portfolio_full / aligned_etf_full

    if not full_relative.isna().any() and (full_relative > 0).all() and np.isfinite(full_relative).all():
        # CRITICAL FIX: Removed `period=len(common_index)` as `calculate_volatility_adjusted_z_score` no longer uses it.
        # Pass the FULL `full_relative` series.
        z_score = calculate_volatility_adjusted_z_score(full_relative, ticker="Portfolio", sector=None) # Passed sector=None
        logging.info(f"Portfolio Z-Score vs {best_etf}: {z_score:.4f}")
        return z_score, best_etf

    logging.warning("Invalid portfolio full relative data after alignment.")
    return np.nan, best_etf
def calculate_piotroski_f_score(financials, balancesheet, cashflow, total_assets, roa, net_income):
    score = 0
    try:
        # ROA > 0
        if pd.notna(roa) and roa > 0: score += 1
        
        # Operating Cash Flow > 0
        op_cash_flow = get_value(cashflow, ['Operating Cash Flow', 'TotalCashFromOperatingActivities']) # Added alternative key
        if pd.notna(op_cash_flow) and op_cash_flow > 0: score += 1
        
        # OCF > Net Income (Accruals)
        if pd.notna(op_cash_flow) and pd.notna(net_income) and op_cash_flow > net_income: score += 1
        
        # Long Term Debt decrease
        long_term_debt_curr = get_value(balancesheet, ['Long Term Debt', 'LongTermDebt']) # Added alternative key
        long_term_debt_prev = get_value(balancesheet, ['Long Term Debt', 'LongTermDebt'], 1) # Added alternative key
        if pd.notna(long_term_debt_curr) and pd.notna(long_term_debt_prev) and long_term_debt_curr <= long_term_debt_prev: score += 1
        
        # Current Ratio increase
        current_assets_curr = get_value(balancesheet, ['Total Current Assets', 'CurrentAssets']) # Added alternative key
        current_liabilities_curr = get_value(balancesheet, ['Total Current Liabilities', 'CurrentLiabilities']) # Added alternative key
        current_ratio_curr = current_assets_curr / current_liabilities_curr if pd.notna(current_assets_curr) and pd.notna(current_liabilities_curr) and current_liabilities_curr != 0 else np.nan
        
        current_assets_prev = get_value(balancesheet, ['Total Current Assets', 'CurrentAssets'], 1) # Added alternative key
        current_liabilities_prev = get_value(balancesheet, ['Total Current Liabilities', 'CurrentLiabilities'], 1) # Added alternative key
        current_ratio_prev = current_assets_prev / current_liabilities_prev if pd.notna(current_assets_prev) and pd.notna(current_liabilities_prev) and current_liabilities_prev != 0 else np.nan
        
        if pd.notna(current_ratio_curr) and pd.notna(current_ratio_prev) and current_ratio_curr > current_ratio_prev: score += 1
        
        # Gross Margin increase
        gross_profit_curr = get_value(financials, ['Gross Profit', 'GrossProfit']) # Added alternative key
        total_revenue_curr = get_value(financials, ['Total Revenue', 'TotalRevenue']) # Added alternative key
        gross_margin_curr = gross_profit_curr / total_revenue_curr if pd.notna(gross_profit_curr) and pd.notna(total_revenue_curr) and total_revenue_curr != 0 else np.nan
        
        gross_profit_prev = get_value(financials, ['Gross Profit', 'GrossProfit'], 1) # Added alternative key
        total_revenue_prev = get_value(financials, ['Total Revenue', 'TotalRevenue'], 1) # Added alternative key
        gross_margin_prev = gross_profit_prev / total_revenue_prev if pd.notna(gross_profit_prev) and pd.notna(total_revenue_prev) and total_revenue_prev != 0 else np.nan
        
        if pd.notna(gross_margin_curr) and pd.notna(gross_margin_prev) and gross_margin_curr > gross_margin_prev: score += 1
        
        # Asset Turnover increase
        total_revenue_curr = get_value(financials, ['Total Revenue', 'TotalRevenue']) # Added alternative key
        total_assets_curr = total_assets # Already provided as argument
        asset_turnover_curr = total_revenue_curr / total_assets_curr if pd.notna(total_revenue_curr) and pd.notna(total_assets_curr) and total_assets_curr != 0 else np.nan
        
        total_revenue_prev = get_value(financials, ['Total Revenue', 'TotalRevenue'], 1) # Added alternative key
        total_assets_prev = get_value(balancesheet, ['Total Assets', 'TotalAssets'], 1) # Added alternative key
        asset_turnover_prev = total_revenue_prev / total_assets_prev if pd.notna(total_revenue_prev) and pd.notna(total_assets_prev) and total_assets_prev != 0 else np.nan
        
        if pd.notna(asset_turnover_curr) and pd.notna(asset_turnover_prev) and asset_turnover_curr > asset_turnover_prev: score += 1

        # Share Issuances / Dilution (should be 0 for no new shares issued)
        # Using CommonStockSharesOutstanding from balancesheet, index 0 vs index 1
        shares_curr = get_value(balancesheet, ['Common Stock Shares Outstanding', 'CommonStockSharesOutstanding'])
        shares_prev = get_value(balancesheet, ['Common Stock Shares Outstanding', 'CommonStockSharesOutstanding'], 1)
        if pd.notna(shares_curr) and pd.notna(shares_prev) and shares_curr <= shares_prev: score += 1
        
    except Exception as e: # Added specific exception and logging
        logging.warning(f"Error calculating Piotroski F-Score: {e}")
    return score

def calculate_lo_modified_variance(sub_series, q):
    n = len(sub_series)
    if n < 2: return np.nan
    mean_val = np.mean(sub_series)
    if np.allclose(sub_series, mean_val): return 0.0
    sample_var = np.sum((sub_series - mean_val)**2) / n
    if sample_var < 0: return np.nan
    if q <= 0 or q >= n: return sample_var
    try:
        autocovariances = smt.acovf(sub_series, adjusted=False, fft=True, nlag=q)[1:]
        if len(autocovariances) != q: return sample_var
    except Exception: return sample_var
    autocovariance_sum = 0.0
    for j in range(q):
        weight = 1.0 - ((j + 1) / (q + 1.0))
        autocovariance_sum += weight * autocovariances[j]
    modified_var = sample_var + 2.0 * autocovariance_sum
    return max(0.0, modified_var)

def calculate_hurst_lo_modified(series, min_n=10, max_n=None, q_method='auto'):
    if isinstance(series, pd.Series): series = series.values
    series = series[~np.isnan(series)]
    N = len(series)
    if max_n is None: max_n = N // 2
    max_n = min(max_n, N - 1)
    min_n = max(2, min_n) # Ensure min_n is at least 2 for diff/variance
    if N < 20 or min_n >= max_n: return np.nan, pd.DataFrame() # Not enough data or invalid range
    
    # Generate unique intervals (scales)
    ns = np.unique(np.geomspace(min_n, max_n, num=20, dtype=int))
    ns = [n_val for n_val in ns if n_val >= min_n] # Filter to ensure >= min_n
    if not ns: return np.nan, pd.DataFrame() # No valid intervals

    rs_values, valid_ns = [], []
    for n in ns:
        if n < 2: continue # Cannot compute R/S for n<2
        
        q = 0
        if isinstance(q_method, int): q = max(0, min(q_method, n - 1))
        elif q_method == 'auto' and n > 10: q = max(0, min(int(np.floor(1.1447 * (n**(1/3)))), n - 1))
        
        rs_chunk = []
        num_chunks = N // n
        if num_chunks == 0: continue # No full chunks of size n
        
        for i in range(num_chunks):
            chunk = series[i*n : (i+1)*n]
            if len(chunk) < 2: continue # Chunk too small
            
            mean = np.mean(chunk)
            if np.allclose(chunk, mean, rtol=1e-8, atol=1e-10): continue # Constant chunk

            mean_adjusted = chunk - mean
            cum_dev = np.cumsum(mean_adjusted)
            R = np.ptp(cum_dev) # Range of cumulative deviations
            
            if pd.isna(R) or R < 0: continue # Invalid range

            modified_var = calculate_lo_modified_variance(chunk, q)
            if pd.isna(modified_var) or modified_var < 1e-12: continue # Invalid or zero variance

            S_q = np.sqrt(modified_var)
            rs = R / S_q
            if not pd.isna(rs) and rs >= 0: rs_chunk.append(rs)
        
        if rs_chunk:
            rs_values.append(np.mean(rs_chunk))
            valid_ns.append(n)
    
    if len(valid_ns) < 3: return np.nan, pd.DataFrame() # Need at least 3 points for a robust regression
    results_df = pd.DataFrame({'interval': valid_ns, 'rs_mean': rs_values}).dropna()
    if len(results_df) < 3: return np.nan, pd.DataFrame() # After dropping NaNs

    try:
        # Log-log regression to find Hurst exponent
        # Ensure log values are finite
        log_interval = np.log(results_df['interval'])
        log_rs_mean = np.log(results_df['rs_mean'])
        
        if not np.isfinite(log_interval).all() or not np.isfinite(log_rs_mean).all(): # Added check for finite log values
            logging.warning("Non-finite log values for Hurst regression.") # Added logging
            return np.nan, pd.DataFrame()

        hurst, _, _, _, _ = linregress(log_interval, log_rs_mean)
        return hurst, results_df
    except Exception as e: # Catch specific exception
        logging.warning(f"Error in Hurst regression: {e}. Returning NaN.") # Added logging
        return np.nan, pd.DataFrame()

# Add this to SECTION 1 with your other functions
def get_normalized_prices(_returns_dict):
    """
    Calculates volatility-normalized prices for all tickers.
    """
    # Create a DataFrame of prices from log returns
    all_prices_df = pd.DataFrame({
        ticker: np.exp(rets.cumsum()) * 100  # Start all at 100
        for ticker, rets in _returns_dict.items()
    })
    
    # Calculate rolling 3-month volatility
    all_vols_df = all_prices_df.pct_change().rolling(window=63, min_periods=20).std()
    
    # Normalize price by its volatility
    normalized_prices = (all_prices_df / all_vols_df).ffill().bfill()
    return normalized_prices
def calculate_relative_carry(results_df):
    """
    Calculates the relative carry for each stock against its sector median.
    Rx_t = Cx_t - median(C_sector_t)
    """
    if 'Carry' not in results_df.columns or 'Sector' not in results_df.columns: # Added robustness check
        st.warning("Cannot calculate Relative Carry: Missing 'Carry' or 'Sector' column. Setting to 0.0")
        results_df['Relative_Carry'] = 0.0
        return results_df

    # Calculate the median carry for each sector
    # Ensure 'Carry' column is numeric and handle NaNs gracefully
    results_df['Carry_Numeric'] = pd.to_numeric(results_df['Carry'], errors='coerce') # Added explicit numeric conversion
    
    if results_df['Carry_Numeric'].isnull().all(): # Added check for all NaN carry
        st.warning("All 'Carry' values are NaN. Cannot calculate Relative Carry. Setting to 0.0")
        results_df['Relative_Carry'] = 0.0
        return results_df

    # Group by sector and transform to get the median for each stock's sector
    sector_median_carry = results_df.groupby('Sector')['Carry_Numeric'].transform('median')
    
    # The final signal is the stock's carry minus its sector's median carry
    results_df['Relative_Carry'] = results_df['Carry_Numeric'] - sector_median_carry
    
    # Clean up the temporary column
    results_df = results_df.drop(columns=['Carry_Numeric'])

    return results_df

# ADD THIS NEW, COMBINED FUNCTION
def aggregate_stability_and_set_weights(stability_results, all_metrics, reverse_metric_map):
    """
    Aggregates stability metrics from multiple time horizons and sets final portfolio weights.
    This is the deterministic replacement for the simulation-based method.
    """
    if not stability_results:
        return {metric: 0.0 for metric in all_metrics}, pd.DataFrame()

    # Collect all factors present across all horizons
    all_factors = set()
    for horizon, df in stability_results.items():
        all_factors.update(df.index)

    agg_df = pd.DataFrame(index=list(all_factors))
    
    # Create a DataFrame where columns are horizons and values are pure returns
    # This forms the basis of our stability analysis
    pure_returns_across_horizons = pd.concat(stability_results.values(), axis=1, keys=stability_results.keys())
    
    # Calculate key stability metrics across the horizons for each factor
    agg_df['avg_pure_return'] = pure_returns_across_horizons.mean(axis=1)
    agg_df['std_pure_return'] = pure_returns_across_horizons.std(axis=1)
    
    # The "Coefficient Sharpe Ratio" measures signal strength vs. noise across time horizons
    agg_df['sharpe_ratio_coeff'] = agg_df['avg_pure_return'] / agg_df['std_pure_return'].replace(0, np.nan)
    
    # Consistency Score: How often does the signal's sign match the average sign?
    def calculate_consistency(row):
        if pd.isna(row['avg_pure_return']) or row['avg_pure_return'] == 0:
            return 0.0
        sign_of_avg = np.sign(row['avg_pure_return'])
        horizon_values = pure_returns_across_horizons.loc[row.name].dropna()
        if horizon_values.empty:
            return 0.0
        same_sign_count = (np.sign(horizon_values) == sign_of_avg).sum()
        return same_sign_count / len(horizon_values)

    agg_df['consistency_score'] = agg_df.apply(calculate_consistency, axis=1)

    # Final Score for weighting: rewards high signal-to-noise and high consistency
    agg_df['Final_Score'] = agg_df['sharpe_ratio_coeff'].abs() * (agg_df['consistency_score'] ** 2)
    agg_df = agg_df.sort_values('Final_Score', ascending=False).fillna(0)
    
    total_score = agg_df['Final_Score'].sum()
    if total_score > 0:
        agg_df['Final_Weight'] = (agg_df['Final_Score'] / total_score) * 100
    else:
        agg_df['Final_Weight'] = 0.0

    # Create the final dictionary of weights to be used by the app
    final_weights_dict = {metric: 0.0 for metric in all_metrics}
    for short_name, row in agg_df.iterrows():
        long_name = METRIC_NAME_MAP.get(short_name, short_name)
        if long_name in all_metrics:
            final_weights_dict[long_name] = row['Final_Weight']
            
    return final_weights_dict, agg_df

def check_multicollinearity(X, characteristics, vif_threshold=10.0, corr_threshold=0.99):
    """
    Removes highly correlated features and features with high VIF.
    
    Returns
    -------
    list of str
        Filtered list of characteristics that survived the checks
    """
    if X.empty or len(characteristics) == 0:
        return []

    # Step 0: Make sure we only work with requested characteristics that actually exist
    valid_chars = [c for c in characteristics if c in X.columns]
    if not valid_chars:
        return []

    X = X[valid_chars].copy()

    # Step 1: Replace inf/-inf with NaN and fill NaNs with column median
    X = X.replace([np.inf, -np.inf], np.nan)
    
    # Median fill — but only if column is not completely NaN
    for col in X.columns:
        if X[col].notna().sum() > 0:
            X[col] = X[col].fillna(X[col].median())
        else:
            # If column is all NaN → drop it completely
            X = X.drop(columns=[col])

    if X.empty or X.shape[1] < 2:
        return []

    # Step 2: Remove columns with near-zero variance
    stds = X.std()
    non_constant_cols = stds[stds > 1e-8].index.tolist()
    X = X[non_constant_cols]

    if X.shape[1] < 2:
        return non_constant_cols  # at least return what's left

    # Step 3: Remove near-perfectly correlated features (faster than VIF)
    corr_matrix = X.corr().abs()
    upper = corr_matrix.where(np.triu(np.ones(corr_matrix.shape), k=1).astype(bool))
    
    # Find columns to drop (any correlation >= threshold)
    to_drop_corr = [
        column for column in upper.columns
        if (upper[column] >= corr_threshold).any()
    ]

    X = X.drop(columns=to_drop_corr, errors='ignore')

    if X.shape[1] < 2:
        return [c for c in non_constant_cols if c not in to_drop_corr]

    # Step 4: VIF calculation — only on remaining features
    try:
        from statsmodels.stats.outliers_influence import variance_inflation_factor
        
        vif_data = pd.DataFrame()
        vif_data["feature"] = X.columns
        vif_values = []
        
        for i in range(X.shape[1]):
            try:
                vif = variance_inflation_factor(X.values, i)
                vif_values.append(vif)
            except Exception as e:
                # Singular matrix, overflow, etc. → treat as very high VIF
                vif_values.append(1e12)
                
        vif_data["VIF"] = vif_values
        
        high_vif_features = vif_data[vif_data["VIF"] > vif_threshold]["feature"].tolist()
        
        # Final filtered list
        surviving = [c for c in X.columns if c not in high_vif_features]
        
        return surviving

    except Exception as e:
        # If VIF completely fails (e.g. statsmodels bug, memory issue, singular everything)
        print(f"VIF calculation failed: {str(e)}. Keeping features after correlation filter only.")
        return X.columns.tolist()

def calculate_portfolio_factor_correlations(weighted_df, etf_histories, period="3y", min_days=240):
    """
    Calculates the correlation of a weighted portfolio's returns against a list of ETF returns.
    """
    logging.info("Starting robust portfolio factor correlations calculation")
    correlations = pd.Series(dtype=float)

    portfolio_returns = None
    if 'Weight' not in weighted_df.columns or weighted_df.empty:
        logging.warning("Weighted DataFrame is empty or missing 'Weight' column.")
        return correlations

    for idx, row in weighted_df.iterrows():
        ticker = row['Ticker']
        weight = row['Weight']
        try:
            history = yf.Ticker(ticker).history(period=period, auto_adjust=True, interval="1d").tz_localize(None)
            if history.empty or 'Close' not in history.columns:
                continue

            # FIX: Set fill_method to None to resolve FutureWarning
            returns = history['Close'].pct_change(fill_method=None).dropna()

            if returns.empty:
                continue

            if portfolio_returns is None:
                portfolio_returns = returns * weight
            else:
                portfolio_returns = portfolio_returns.add(returns * weight, fill_value=0)
        except Exception as e:
            logging.error(f"Error fetching history for {ticker} in factor correlation: {e}")
            continue

    if portfolio_returns is None or portfolio_returns.empty:
        logging.error("Failed to compute portfolio returns for factor correlation.")
        return correlations

    portfolio_returns = portfolio_returns.dropna()

    for etf, etf_history in etf_histories.items():
        if etf_history.empty or 'Close' not in etf_history.columns:
            continue
        try:
            # FIX: Set fill_method to None to resolve FutureWarning
            etf_returns = etf_history['Close'].pct_change(fill_method=None).dropna()

            if etf_returns.empty:
                continue
            
            common_index = portfolio_returns.index.intersection(etf_returns.index)
            if len(common_index) < min_days:
                continue
                
            aligned_portfolio = portfolio_returns.loc[common_index]
            aligned_etf = etf_returns.loc[common_index]

            # Ensure there is variance in both series for correlation
            if aligned_portfolio.std() < 1e-6 or aligned_etf.std() < 1e-6: # Added variance check
                corr = 0.0
            else:
                corr = aligned_portfolio.corr(aligned_etf)
            
            if np.isfinite(corr):
                correlations[etf] = corr
                
        except Exception as e:
            logging.error(f"Error calculating correlation for ETF {etf}: {e}")
            continue
            
    if correlations.empty:
        logging.warning("No valid correlations computed, falling back to SPY")
        spy_history = etf_histories.get('SPY')
        if spy_history is not None and not spy_history.empty:
            # FIX: Set fill_method to None to resolve FutureWarning
            spy_returns = spy_history['Close'].pct_change(fill_method=None).dropna()
            common_index = portfolio_returns.index.intersection(spy_returns.index)
            if len(common_index) >= min_days:
                if portfolio_returns.loc[common_index].std() < 1e-6 or spy_returns.loc[common_index].std() < 1e-6: # Added variance check
                    corr = 0.0
                else:
                    corr = portfolio_returns.loc[common_index].corr(spy_returns.loc[common_index])
                correlations['SPY'] = corr if np.isfinite(corr) else 0.5
            else:
                correlations['SPY'] = 0.5
    
    return correlations.sort_values(ascending=False)

def aggregate_stability_and_set_weights(stability_results, all_metrics, reverse_metric_map):
    """
    Aggregates stability metrics from multiple time horizons and sets final portfolio weights.
    This is the deterministic replacement for the simulation-based method.
    """
    if not stability_results:
        return {metric: 0.0 for metric in all_metrics}, pd.DataFrame()

    # Collect all factors present across all horizons
    all_factors = set()
    for horizon, df_series in stability_results.items():
        all_factors.update(df_series.index)

    agg_df = pd.DataFrame(index=list(all_factors))
    
    # Create a DataFrame where columns are horizons and values are pure returns
    # This correctly handles the input, which is a dictionary of Series
    pure_returns_across_horizons = pd.concat(stability_results.values(), axis=1, keys=stability_results.keys())
    
    # Calculate key stability metrics across the horizons for each factor
    agg_df['avg_pure_return'] = pure_returns_across_horizons.mean(axis=1)
    agg_df['std_pure_return'] = pure_returns_across_horizons.std(axis=1)
    
    # The "Coefficient Sharpe Ratio" measures signal strength vs. noise across time horizons
    agg_df['sharpe_ratio_coeff'] = agg_df['avg_pure_return'] / agg_df['std_pure_return'].replace(0, np.nan)
    
    # Consistency Score: How often does the signal's sign match the average sign?
    def calculate_consistency(row):
        if pd.isna(row['avg_pure_return']) or row['avg_pure_return'] == 0:
            return 0.0
        sign_of_avg = np.sign(row['avg_pure_return'])
        horizon_values = pure_returns_across_horizons.loc[row.name].dropna()
        if horizon_values.empty:
            return 0.0
        same_sign_count = (np.sign(horizon_values) == sign_of_avg).sum()
        return same_sign_count / len(horizon_values)

    agg_df['consistency_score'] = agg_df.apply(calculate_consistency, axis=1)

    # Final Score for weighting: rewards high signal-to-noise and high consistency
    agg_df['Final_Score'] = agg_df['sharpe_ratio_coeff'].abs() * (agg_df['consistency_score'] ** 2)
    agg_df = agg_df.sort_values('Final_Score', ascending=False).fillna(0)
    
    total_score = agg_df['Final_Score'].sum()
    if total_score > 0:
        agg_df['Final_Weight'] = (agg_df['Final_Score'] / total_score) * 100
    else:
        agg_df['Final_Weight'] = 0.0

    # Create the final dictionary of weights to be used by the app
    final_weights_dict = {metric: 0.0 for metric in all_metrics}
    for short_name, row in agg_df.iterrows():
        long_name = METRIC_NAME_MAP.get(short_name, short_name)
        if long_name in all_metrics:
            final_weights_dict[long_name] = row['Final_Weight']
            
    # The original function also returned the aggregated rationale dataframe
    # Let's add the avg_pure_return back into the returned dataframe for display
    agg_df['avg_sharpe_coeff'] = agg_df['sharpe_ratio_coeff'] # Match column name for UI
    return final_weights_dict, agg_df  

def calculate_pure_returns(df, characteristics, target='Return_252d', vif_threshold=5, use_pca=True, pca_variance_threshold=0.95):
    """
    MODIFIED: Calculates the Spearman Information Coefficient (IC) for each factor.
    Returns a Series of IC values, which serve as the factor's 'pure return' or signal strength.
    """
    if df.empty or target not in df.columns or df[target].isnull().all() or len(df) < 30:
        return pd.Series(dtype=float, name="Factor_ICs")
    
    # 1. Identify relevant data and clean NaNs
    y_raw = pd.to_numeric(df[target], errors='coerce')
    valid_characteristics = [col for col in characteristics if col in df.columns and pd.api.types.is_numeric_dtype(df[col])]
    X_raw = df[valid_characteristics].copy().replace([np.inf, -np.inf], np.nan)
    
    # Drop rows where target return is missing
    valid_indices = y_raw.dropna().index
    X, y = X_raw.loc[valid_indices], y_raw.loc[valid_indices]
    
    if X.empty or y.empty or len(y) < 30:
        logging.warning(f"Insufficient data for IC calculation: {len(y)} samples.")
        return pd.Series(dtype=float, name="Factor_ICs")

    # Fill remaining NaNs in factors with the column median
    for col in X.columns:
        if X[col].isna().any():
            X[col] = X[col].fillna(X[col].median())
        if X[col].var() < 1e-8:
            X = X.drop(columns=[col])

    # --- Implement Factor Neutralization (Proxy: Sector Neutralization) ---
    # Although true rank neutralization is complex, we can use residuals from sector regression
    
    # 2. Rank Returns (Y) - Higher return is better (Lower rank value = higher return)
    # We rank descending (high to low) because higher return is better
    y_rank = y.rank(ascending=False, method='average')

    ic_results = pd.Series(dtype=float, index=X.columns, name="Factor_ICs")
    
    for factor in X.columns:
        X_factor = X[factor]

        # 3. Determine Ranking Direction (Crucial Step: Higher/Lower factor value is better?)
        # We must decide which direction the factor should be ranked to correlate positively with Y_rank
        # We use the factor's default definition combined with a simple preliminary correlation.
        
        # Determine preferred direction based on the factor name (or assume higher is better if unknown)
        # Note: In a real-world scenario, the direction is usually learned over time.
        
        short_name = factor
        # Default assumption: Higher value is better (e.g., Growth, Quality)
        # Exceptions: Value (P/E, P/S, P/B -> lower is better)
        is_factor_ascending = not any(v in short_name for v in ['P/E', 'PS_Ratio', 'Debt', 'Risk', 'Stop_Loss', 'Vol', 'Beta', 'Liabilities'])

        # Calculate rank ascending based on the factor's preferred direction
        X_rank = X_factor.rank(ascending=is_factor_ascending, method='average')
        
        # 4. Compute Spearman IC (Correlation between X_rank and Y_rank)
        # The correlation between two rank series is the Spearman IC.
        ic = X_rank.corr(y_rank, method='spearman')
        
        # 5. Store the IC. This IC serves as the magnitude and direction of the signal.
        ic_results.loc[factor] = ic

    # Return the series of ICs, which will be analyzed for stability
    return ic_results.clip(lower=-1.0, upper=1.0) # IC must be between -1 and 1
# We will use a simplified vol calculation here for demonstration.

def calculate_ewma_volatility(returns_series, span=63, annualize=True):
    """
    Calculates Exponentially Weighted Moving Average (EWMA) volatility.
    
    Args:
        returns_series (pd.Series): Daily percentage returns.
        span (int): The span for the EWMA calculation (e.g., 63 for approx 3 months).
        annualize (bool): Whether to annualize the volatility.
        
    Returns:
        pd.Series: EWMA conditional volatility.
    """
    if returns_series.empty or len(returns_series.dropna()) < 2:
        return pd.Series(np.nan, index=returns_series.index)
    
    # Square the returns to get daily variances
    squared_returns = returns_series.dropna()**2
    
    # Calculate EWMA of squared returns to get conditional variance
    ewma_variance = squared_returns.ewm(span=span, adjust=False).mean()
    
    # Take the square root to get conditional volatility
    ewma_vol = np.sqrt(ewma_variance)
    
    if annualize:
        ewma_vol *= np.sqrt(252) # Annualize daily volatility
        
    # Reindex to original returns series to maintain length, filling initial NaNs
    return ewma_vol.reindex(returns_series.index, method='ffill').bfill()

@lru_cache(maxsize=1024)
def calculate_returns_cached(ticker, periods_tuple):
    periods = list(periods_tuple)
    try:
        # We need a longer period to ensure we can calculate 252-day returns,
        # but also sufficient for shorter periods. "2y" is a good balance.
        # Max period requested is 252 days, so 2 years (approx 504 days) of history is sufficient.
        history = yf.Ticker(ticker).history(period="2y", auto_adjust=True)
        if history.empty or len(history) < max(p for p in periods if p is not None):
            return {f"Return_{p}d": np.nan for p in periods}
        
        returns = {}
        for period in periods:
            if period is not None and len(history) > period:
                # Calculate simple percentage return (current / past - 1)
                returns[f"Return_{period}d"] = (history['Close'].iloc[-1] / history['Close'].iloc[-(period+1)] - 1) * 100
            else:
                returns[f"Return_{period}d"] = np.nan
        return returns
    except Exception as e:
        logging.error(f"Error calculating returns for {ticker} for periods {periods_tuple}: {e}")
        return {f"Return_{p}d": np.nan for p in periods}

def _is_failed_ticker_name(name: object) -> bool:
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return True
    s = str(name)
    return "(Processing Error)" in s or "(Failed to fetch" in s


def process_single_ticker(ticker_symbol, etf_histories, sector_etf_map):
    try:
        _, history, info, financials, balancesheet, cashflow, quarterly_financials, quarterly_balancesheet, quarterly_cashflow = fetch_ticker_data(ticker_symbol)
        
        if history.empty or not info: # Improved initial data check
            if history.empty and not info:
                reason = "no_history_or_info"
            elif history.empty:
                reason = "no_history"
            else:
                reason = "no_info"
            logging.warning("Quant skip %s: %s", ticker_symbol, reason)
            failure = pd.Series(dtype=float)
            failure.attrs["failure_reason"] = reason
            return None, failure

        data = {col: np.nan for col in columns}
        data['Ticker'] = ticker_symbol
        data['Name'] = info.get('longName', 'N/A')
        data['Sector'] = info.get('sector', 'Unknown')
        data['Industry'] = info.get('industry', 'Unknown')
        data['Exchange'] = info.get('exchange', info.get('fullExchangeName', ''))
        data['Currency'] = info.get('currency', '')
        
        market_cap = _finite_float(info.get('marketCap'))
        dividend_yield = _finite_float(info.get('dividendYield'))
        shares_outstanding = _finite_float(info.get('sharesOutstanding'))
        current_price = _first_finite(info.get('currentPrice'), info.get('regularMarketPrice'))
        data['Market_Cap'] = market_cap
        data['Dividend_Yield'] = dividend_yield * 100 if np.isfinite(dividend_yield) else np.nan
        data['PE_Ratio'] = _finite_float(info.get('trailingPE'))
        data['EPS_Diluted'] = _finite_float(info.get('trailingEps'))
        data['Latest_Share_Count'] = shares_outstanding
        data['Analyst_Price_Target'] = _finite_float(info.get('targetMeanPrice'))
        data['Analyst_Target_High_Price'] = _finite_float(info.get('targetHighPrice'))
        data['Analyst_Target_Low_Price'] = _finite_float(info.get('targetLowPrice'))
        data['Analyst_Target_Median_Price'] = _finite_float(info.get('targetMedianPrice'))
        data['Analyst_Recommendation_Mean'] = _finite_float(info.get('recommendationMean'))
        data['Analyst_Opinion_Count'] = _finite_float(info.get('numberOfAnalystOpinions'))
        recommendation_key = str(info.get('recommendationKey') or '').strip().lower().replace("-", "_").replace(" ", "_")
        recommendation_label = recommendation_key.replace("_", " ").title() if recommendation_key else ""
        data['Analyst_Recommendation_Label'] = recommendation_label
        data['Analyst_Strong_Buy_Rating'] = 1 if recommendation_key == "strong_buy" else 0
        data['Analyst_Buy_Rating'] = 1 if recommendation_key == "buy" else 0
        data['Analyst_Hold_Rating'] = 1 if recommendation_key == "hold" else 0
        data['Analyst_Sell_Rating'] = 1 if recommendation_key == "sell" else 0
        data['Analyst_Strong_Sell_Rating'] = 1 if recommendation_key == "strong_sell" else 0
        data['Analyst_Price_Target_Distance_Pct'] = (
            (data['Analyst_Price_Target'] / current_price - 1) * 100
            if np.isfinite(current_price) and current_price > 0 and np.isfinite(data['Analyst_Price_Target'])
            else np.nan
        )
        data['Insider_Ownership_Ratio'] = info.get('heldPercentInsiders', 0) * 100
        data['Institutional_Ownership_Ratio'] = info.get('heldPercentInstitutions', 0) * 100
        data['Audit_Risk'], data['Board_Risk'], data['Compensation_Risk'], data['Shareholder_Rights_Risk'], data['Overall_Risk'] = \
            info.get('auditRisk',np.nan), info.get('boardRisk',np.nan), info.get('compensationRisk',np.nan), info.get('shareHolderRightsRisk',np.nan), info.get('overallRisk',np.nan) # Used np.nan for missing info values
        
        # Financial statement data extraction, default to 0 or np.nan if not found
        revenue = get_value(financials, ['Total Revenue', 'TotalRevenue']) or 0
        gross_profit = get_value(financials, ['Gross Profit', 'GrossProfit']) or 0
        net_income = get_value(financials, ['Net Income', 'NetIncome']) or 0
        operating_income = get_value(financials, ['Operating Income', 'OperatingIncome']) or 0
        interest_expense = get_value(financials, ['Interest Expense', 'InterestExpense']) or 0
        ebit = get_value(financials, ['Ebit', 'EBIT']) or 0
        total_assets = get_value(balancesheet, ['Total Assets', 'TotalAssets']) or 0
        total_liabilities = get_value(balancesheet, ['Total Liabilities Net Minority Interest', 'Total Liabilities', 'TotalLiab']) or 0
        intangibles = (get_value(balancesheet, ['Intangible Assets', 'IntangibleAssets']) or 0) + (get_value(balancesheet, ['Goodwill']) or 0)
        total_equity = get_value(
            balancesheet,
            [
                'Stockholders Equity',
                'Total Stockholder Equity',
                'Total Stockholder Equity Gross Minority Interest',
                'Total Equity Gross Minority Interest',
                'Common Stock Equity',
                'TotalStockholderEquity',
            ],
        ) or 0
        current_assets = get_value(balancesheet, ['Current Assets', 'Total Current Assets', 'CurrentAssets']) or 0
        current_liabilities = get_value(
            balancesheet,
            ['Current Liabilities', 'Total Current Liabilities', 'CurrentLiabilities'],
        ) or 0
        cash_and_equivalents = _first_finite(
            get_value(
                balancesheet,
                [
                    'Cash And Cash Equivalents',
                    'Cash Cash Equivalents And Short Term Investments',
                    'Cash And Cash Equivalents And Short Term Investments',
                    'Cash Financial',
                    'Cash',
                    'CashAndCashEquivalents',
                ],
            ),
            info.get('totalCash'),
        )
        inventory = get_value(balancesheet, ['Inventory']) or 0
        cogs = get_value(financials, ['Cost Of Revenue', 'CostOfRevenue']) or 0
        operating_cash_flow = get_value(cashflow, ['Operating Cash Flow', 'TotalCashFromOperatingActivities']) or 0
        capex = get_value(cashflow, ['Capital Expenditure', 'CapitalExpenditures']) or 0
        depreciation = get_value(cashflow, ['Depreciation And Amortization', 'Depreciation']) or 0
        dividends_paid = get_value(cashflow, ['Dividends Paid', 'DividendsPaid']) or 0
        buybacks = get_value(cashflow, ['Repurchase Of Capital Stock', 'RepurchaseOfStock']) or 0
        fcf = operating_cash_flow + capex # Capex is usually negative, so this is OCF - |CapEx|
        operating_expenses = get_value(financials, ['Operating Expense', 'OperatingExpenses', 'Total Operating Expenses'])
        sga = get_value(financials, ['Selling General And Administration', 'SellingGeneralAndAdministration'])
        rnd = get_value(financials, ['Research And Development', 'ResearchDevelopment'])
        ebitda = info.get('ebitda') or (ebit + depreciation if pd.notna(ebit) and pd.notna(depreciation) else np.nan)

        data['Revenue'] = revenue
        data['Cost_Of_Revenue'] = cogs
        data['Gross_Profit'] = gross_profit
        data['Operating_Expenses'] = operating_expenses
        data['Selling_General_Administrative'] = sga
        data['Research_And_Development'] = rnd
        data['Operating_Income_Loss'] = operating_income
        data['EBITDA'] = ebitda
        data['Cash_And_Equivalents'] = cash_and_equivalents
        data['Total_Current_Assets'] = current_assets
        data['Total_Noncurrent_Assets'] = total_assets - current_assets if total_assets and current_assets is not None else np.nan
        data['Total_Current_Liabilities'] = current_liabilities
        data['Total_Noncurrent_Liabilities'] = total_liabilities - current_liabilities if total_liabilities and current_liabilities is not None else np.nan
        data['Total_Assets'] = total_assets
        data['Total_Liabilities'] = total_liabilities
        data['Total_Liabilities_And_Equity'] = total_liabilities + total_equity if total_liabilities is not None and total_equity is not None else np.nan
        data['EV_EBITDA'] = info.get('enterpriseToEbitda')
        data['Price_To_Book_Value'] = info.get('priceToBook')
        data['EV_Sales'] = info.get('enterpriseToRevenue')
        enterprise_value = info.get('enterpriseValue')
        data['EV_FCF'] = enterprise_value / fcf if enterprise_value and fcf else np.nan
        data['Revenue_Growth_2Y_Avg'] = _average_quarterly_yoy_growth(
            quarterly_financials,
            ['Total Revenue', 'TotalRevenue'],
        )
        data['Gross_Profit_Margin_2Y_Avg'] = _average_statement_ratio(
            quarterly_financials,
            quarterly_financials,
            ['Gross Profit', 'GrossProfit'],
            ['Total Revenue', 'TotalRevenue'],
        )
        data['Operating_Expenses_To_Revenue_2Y_Avg'] = _average_statement_ratio(
            quarterly_financials,
            quarterly_financials,
            ['Operating Expense', 'OperatingExpenses', 'Total Operating Expenses'],
            ['Total Revenue', 'TotalRevenue'],
        )
        share_values = _statement_values(
            quarterly_balancesheet,
            ['Ordinary Shares Number', 'Share Issued', 'Common Stock Shares Outstanding'],
            max_cols=8,
        )
        if not share_values.empty and pd.notna(share_values.iloc[0]):
            data['Latest_Share_Count'] = share_values.iloc[0]
        if len(share_values) > 4 and share_values.iloc[4] != 0:
            data['Share_Count_Growth_YOY'] = (share_values.iloc[0] / abs(share_values.iloc[4]) - 1) * 100

        # Safeguard divisions
        data['Current_Ratio'] = current_assets / current_liabilities if current_liabilities > 0 else np.nan # Safeguarded division
        data['Quick_Ratio'] = (current_assets - inventory) / current_liabilities if current_liabilities > 0 else np.nan # Safeguarded division
        data['Cash_Ratio'] = cash_and_equivalents / current_liabilities if current_liabilities > 0 else np.nan
        data['Debt_Ratio'] = total_liabilities / total_assets if total_assets > 0 else np.nan # Safeguarded division
        data['Liabilities_to_Equity'] = total_liabilities / total_equity if total_equity > 0 else np.nan # Safeguarded division
        data['Equity_to_Total_Assets'] = total_equity / total_assets if total_assets > 0 else np.nan
        data['Gross_Profit_Margin'] = (gross_profit / revenue) * 100 if revenue > 0 else np.nan # Safeguarded division
        data['Operating_Margin'] = (operating_income / revenue) * 100 if revenue > 0 else np.nan # Safeguarded division
        data['Net_Profit_Margin'] = (net_income / revenue) * 100 if revenue > 0 else np.nan # Safeguarded division
        data['ROA'] = (net_income / total_assets) * 100 if total_assets > 0 else np.nan # Safeguarded division
        data['ROE'] = (net_income / total_equity) * 100 if total_equity > 0 else np.nan # Safeguarded division
        data['PS_Ratio'] = market_cap / revenue if revenue > 0 and np.isfinite(market_cap) and market_cap > 0 else np.nan # Safeguarded division
        data['FCF_Yield'] = (fcf / market_cap) * 100 if np.isfinite(market_cap) and market_cap > 0 else np.nan # Safeguarded division
        data['Sales_Per_Share'] = revenue / shares_outstanding if np.isfinite(shares_outstanding) and shares_outstanding > 0 else np.nan # Safeguarded division
        data['FCF_Per_Share'] = fcf / shares_outstanding if np.isfinite(shares_outstanding) and shares_outstanding > 0 else np.nan # Safeguarded division
        data['Asset_Turnover'] = revenue / total_assets if total_assets > 0 else np.nan # Safeguarded division
        data['CapEx_to_DepAmor'] = abs(capex) / depreciation if depreciation > 0 else np.nan # Safeguarded division
        data['Dividends_to_FCF'] = abs(dividends_paid) / fcf if fcf > 0 else np.nan # Safeguarded division
        data['Interest_Coverage'] = ebit / abs(interest_expense) if interest_expense != 0 else np.nan # Safeguarded division
        data['Inventory_Turnover'] = cogs / inventory if inventory > 0 else np.nan # Safeguarded division
        data['Share_Buyback_to_FCF'] = abs(buybacks) / fcf if fcf > 0 else np.nan # Safeguarded division
        data['Dividends_Plus_Buyback_to_FCF'] = (abs(dividends_paid) + abs(buybacks)) / fcf if fcf > 0 else np.nan # Safeguarded division
        data['Earnings_Yield'] = (data['EPS_Diluted'] / current_price) * 100 if np.isfinite(current_price) and current_price > 0 and np.isfinite(data['EPS_Diluted']) else np.nan # Safeguarded division
        data['FCF_to_Net_Income'] = fcf / net_income if net_income > 0 else np.nan # Safeguarded division
        data['Tangible_Book_Value'] = total_assets - intangibles - total_liabilities if all(pd.notna([total_assets, intangibles, total_liabilities])) else np.nan
        data['Return_On_Tangible_Equity'] = (net_income / data['Tangible_Book_Value']) * 100 if pd.notna(data['Tangible_Book_Value']) and data['Tangible_Book_Value'] != 0 else np.nan
        revenue_keys = ['Total Revenue', 'TotalRevenue']
        assets_keys = ['Total Assets', 'TotalAssets']
        earnings_keys = ['Net Income', 'NetIncome', 'Net Income Common Stockholders', 'NetIncomeCommonStockholders']
        fcf_annual_values = _free_cash_flow_values(cashflow, max_cols=8)
        fcf_quarterly_values = _free_cash_flow_values(quarterly_cashflow, max_cols=8)
        data['Sales_Growth_TTM'] = _first_finite(
            _growth_to_pct(info.get('revenueGrowth')),
            _latest_statement_growth(financials, revenue_keys, lag=1, max_cols=4),
        )
        data['Assets_Growth_TTM'] = _latest_statement_growth(balancesheet, assets_keys, lag=1, max_cols=4)
        data['Earnings_Growth_TTM'] = _first_finite(
            _growth_to_pct(info.get('earningsGrowth')),
            _latest_statement_growth(financials, earnings_keys, lag=1, max_cols=4),
        )
        data['FCF_Growth_TTM'] = _latest_series_growth(fcf_annual_values, lag=1)
        data['Sales_Growth_QOQ'] = _latest_statement_growth(quarterly_financials, revenue_keys, lag=1, max_cols=8)
        data['Assets_Growth_QOQ'] = _latest_statement_growth(quarterly_balancesheet, assets_keys, lag=1, max_cols=8)
        data['Earnings_Growth_QOQ'] = _latest_statement_growth(quarterly_financials, earnings_keys, lag=1, max_cols=8)
        data['FCF_Growth_QOQ'] = _latest_series_growth(fcf_quarterly_values, lag=1)
        data['Sales_Growth_YOY'] = _first_finite(
            _average_quarterly_yoy_growth(quarterly_financials, revenue_keys),
            _latest_statement_growth(financials, revenue_keys, lag=1, max_cols=4),
        )
        data['Assets_Growth_YOY'] = _first_finite(
            _average_quarterly_yoy_growth(quarterly_balancesheet, assets_keys),
            _latest_statement_growth(balancesheet, assets_keys, lag=1, max_cols=4),
        )
        data['Earnings_Growth_YOY'] = _first_finite(
            _average_quarterly_yoy_growth(quarterly_financials, earnings_keys),
            _latest_statement_growth(financials, earnings_keys, lag=1, max_cols=4),
        )
        data['FCF_Growth_YOY'] = _first_finite(
            _average_series_growth(fcf_quarterly_values, lag=4, max_pairs=4),
            _latest_series_growth(fcf_annual_values, lag=1),
        )
        info_earnings_growth = _growth_to_pct(info.get('earningsGrowth'))
        info_quarterly_earnings_growth = _growth_to_pct(info.get('earningsQuarterlyGrowth'))
        eps_growth_5y_avg = _average_statement_growth(
            financials,
            ['Diluted EPS', 'DilutedEPS', 'Basic EPS', 'BasicEPS'],
            max_cols=6,
        )
        peg_ratio = _first_finite(info.get('trailingPegRatio'), info.get('pegRatio'))
        peg_implied_growth = (
            data['PE_Ratio'] / peg_ratio
            if pd.notna(data.get('PE_Ratio')) and data['PE_Ratio'] > 0 and pd.notna(peg_ratio) and peg_ratio > 0
            else np.nan
        )
        long_term_eps_growth = _first_finite(eps_growth_5y_avg, peg_implied_growth, info_earnings_growth, info_quarterly_earnings_growth)
        data['EPS_Growth_5Y_Avg'] = eps_growth_5y_avg
        data['Long_Term_EPS_Growth_Rate'] = long_term_eps_growth
        data['Earnings_Growth_Rate_5y'] = long_term_eps_growth
        data['Revenue_Growth_Rate_5y'] = _growth_to_pct(info.get('revenueGrowth'))
        target_pe = _first_finite(data.get('PE_Ratio'), info.get('forwardPE'), 15)
        target_pe = float(np.clip(target_pe, 5, 35)) if pd.notna(target_pe) else np.nan
        data['EPS_Growth_Target_PE'] = target_pe
        eps_base = _finite_float(data.get('EPS_Diluted'))
        growth_for_target = _finite_float(long_term_eps_growth)
        if (
            pd.notna(eps_base)
            and eps_base > 0
            and pd.notna(growth_for_target)
            and pd.notna(target_pe)
            and current_price
            and current_price > 0
        ):
            target_growth_decimal = float(np.clip(growth_for_target / 100, -0.5, 0.35))
            target_eps = eps_base * ((1 + target_growth_decimal) ** 5)
            data['EPS_Growth_Price_Target'] = target_eps * target_pe if target_eps > 0 else np.nan
            data['EPS_Growth_Price_Target_Distance_Pct'] = (
                (data['EPS_Growth_Price_Target'] / current_price - 1) * 100
                if pd.notna(data['EPS_Growth_Price_Target'])
                else np.nan
            )
        data['Piotroski_F-Score'] = calculate_piotroski_f_score(financials, balancesheet, cashflow, total_assets, data['ROA'], net_income)
        nopat = operating_income * (1 - 0.25) if operating_income else np.nan
        invested_capital = total_assets - current_liabilities if all(pd.notna([total_assets, current_liabilities])) else np.nan
        data['ROCE'] = (ebit / invested_capital) * 100 if invested_capital and invested_capital > 0 else np.nan
        data['ROIC'] = (nopat / invested_capital) * 100 if invested_capital and invested_capital > 0 else np.nan
        data['Cash_ROIC'] = (fcf / invested_capital) * 100 if invested_capital and invested_capital > 0 else np.nan
        
        log_returns = pd.Series(dtype=float) # Initialized empty Series
        if not history.empty and 'Close' in history.columns:
            log_returns = np.log(history['Close'] / history['Close'].shift(1)).dropna() # FIX: fill_method=None is implicit here
            if not log_returns.empty:
                data['GARCH_Vol'] = calculate_garch_volatility(log_returns)
                data['AR_Coeff'] = calculate_ar_coefficient(log_returns)
                data['Log_Log_Utility'] = calculate_log_log_utility(log_returns)
                data['Sharpe_Ratio'] = calculate_annualized_sharpe(log_returns)
                data['Log_Log_Sharpe'] = calculate_log_log_sharpe(log_returns)
                data['Vol_Autocorr'] = calculate_volatility_autocorrelation(log_returns)
                data['Stop_Loss_Impact'] = calculate_stop_loss_impact(log_returns)
                hurst, _ = calculate_hurst_lo_modified(log_returns)
                data['Hurst_Exponent'] = hurst
                data['Trend'] = breakout(history['Close'])
                
                # Check for history length before calculating rolling mean
                if len(history) >= 90: # Added length check
                    data['Dollar_Volume_90D'] = (history['Volume'] * history['Close']).rolling(90).mean().iloc[-1]
                else:
                    data['Dollar_Volume_90D'] = np.nan # Not enough data
                
                if len(history) > 252: # Added length check
                    data['Momentum'] = (history['Close'].iloc[-1] / history['Close'].iloc[-252] - 1) * 100
                else:
                    data['Momentum'] = np.nan
                
                spy_hist = etf_histories.get('SPY')
                if spy_hist is not None and not spy_hist.empty:
                    spy_returns = np.log(spy_hist['Close'] / spy_hist['Close'].shift(1)).dropna()
                    # Call your new regime-aware function
                    beta_data = calculate_regime_aware_betas(log_returns, spy_returns)
                    # Store the more detailed beta information
                    if isinstance(beta_data, dict):
                        data['Beta_to_SPY'] = beta_data.get('conservative_beta') # Use conservative beta for general display
                        data['Beta_Down_Market'] = beta_data.get('down_beta')
                        data['Beta_Up_Market'] = beta_data.get('up_beta')
                    else: # Fallback if function returned a single value (shouldn't happen with fixed logic)
                        data['Beta_to_SPY'] = beta_data
                        data['Beta_Down_Market'] = beta_data
                        data['Beta_Up_Market'] = beta_data
                else: # Added else block for missing SPY data
                    data['Beta_to_SPY'], data['Beta_Down_Market'], data['Beta_Up_Market'] = np.nan, np.nan, np.nan
                
                rolling_correlations = {}
                for etf, etf_history in etf_histories.items():
                    if etf_history is not None and not etf_history.empty:
                        etf_returns = np.log(etf_history['Close'] / etf_history['Close'].shift(1)).dropna() # FIX: fill_method=None is implicit here
                        common_idx = log_returns.index.intersection(etf_returns.index)
                        if len(common_idx) > 90:
                            if log_returns.loc[common_idx].std() < 1e-6 or etf_returns.loc[common_idx].std() < 1e-6: # Added variance check
                                corr = 0.0
                            else:
                                corr = log_returns.loc[common_idx].corr(etf_returns.loc[common_idx])
                            if pd.notna(corr): rolling_correlations[etf] = corr
                
                if rolling_correlations:
                    best_factor_ticker = max(rolling_correlations, key=lambda k: abs(rolling_correlations.get(k, 0)))
                    data['Best_Factor'] = best_factor_ticker
                    data['Correlation_Score'] = rolling_correlations.get(best_factor_ticker)
                    
                    best_etf_hist = etf_histories.get(best_factor_ticker)
                    if best_etf_hist is not None:
                        common_idx_z = history.index.intersection(best_etf_hist.index)
                        if len(common_idx_z) > 200:
                            # Ensure no division by zero or non-positive values
                            if (best_etf_hist['Close'][common_idx_z] <= 0).any(): # Added non-positive check
                                data['Relative_Z_Score'] = np.nan
                                logging.warning(f"Non-positive best ETF prices for {ticker_symbol}")
                            else:
                                relative_strength = history['Close'][common_idx_z] / best_etf_hist['Close'][common_idx_z]
                                data['Relative_Z_Score'] = calculate_volatility_adjusted_z_score(relative_strength, ticker=ticker_symbol, sector=data['Sector'])
                
        # Update the tuple of periods passed to calculate_returns_cached
        returns_perf = _returns_perf_from_history(history, [5, 10, 21, 63, 126, 252])
        data.update(returns_perf)
        if not history.empty and "Close" in history.columns:
            close = pd.to_numeric(history["Close"], errors="coerce").dropna()
            stock_simple_returns = close.pct_change(fill_method=None).dropna()
            spy_hist_for_returns = etf_histories.get("SPY")
            spy_close = (
                pd.to_numeric(spy_hist_for_returns["Close"], errors="coerce").dropna()
                if spy_hist_for_returns is not None and not spy_hist_for_returns.empty and "Close" in spy_hist_for_returns.columns
                else pd.Series(dtype=float)
            )

            data["Return_1d"] = _pct_change_from_close(close, 1)
            spy_return_1d = _pct_change_from_close(spy_close, 1)
            data["Return_Relative_1d"] = (
                data["Return_1d"] - spy_return_1d
                if pd.notna(data["Return_1d"]) and pd.notna(spy_return_1d)
                else np.nan
            )
            data["Return_1w"] = data.get("Return_5d")
            data["Return_3m"] = data.get("Return_63d")
            data["Return_6m"] = data.get("Return_126d")
            data["Return_1y"] = data.get("Return_252d")
            data["Return_2y"] = _pct_change_from_close(close, 504)
            data["Return_YTD"] = _ytd_return_from_close(close)
            regression_z, trend_cagr = _regression_z_score(close, 714)
            data["Regression_Z_Score_2Y"] = regression_z
            data["Medium_Term_Trend_CAGR"] = trend_cagr
            data["Medium_Term_Trend_Label"] = (
                "Positive" if pd.notna(trend_cagr) and trend_cagr > 0
                else "Negative" if pd.notna(trend_cagr) and trend_cagr < 0
                else "Flat"
            )
            market_cap_current = data.get("Market_Cap")
            net_debt_proxy = (
                enterprise_value - market_cap_current
                if pd.notna(enterprise_value) and pd.notna(market_cap_current)
                else 0
            )
            eps_growth_price_target = data.get("EPS_Growth_Price_Target")
            if shares_outstanding and revenue and revenue > 0:
                ps_history = (close * shares_outstanding / revenue).replace([np.inf, -np.inf], np.nan).dropna()
                if not ps_history.empty:
                    data["Price_To_Sales_Max_5Y"] = ps_history.max()
                    data["Price_To_Sales_Median_5Y"] = ps_history.median()
                    data["Price_To_Sales_Min_5Y"] = ps_history.min()
                    ps_trend = _valuation_trend_snapshot(ps_history)
                    data["Price_To_Sales_Trend_Midpoint_5Y"] = ps_trend["midpoint"]
                if pd.notna(data.get("EV_Sales")) and pd.notna(data.get("PS_Ratio")) and data.get("PS_Ratio"):
                    ev_sales_history = (
                        ps_history * (data["EV_Sales"] / data["PS_Ratio"])
                    ).replace([np.inf, -np.inf], np.nan).dropna()
                    if not ev_sales_history.empty:
                        data["EV_Sales_Median_Proxy"] = ev_sales_history.median()
                        ev_sales_target = _implied_ev_multiple(
                            eps_growth_price_target,
                            shares_outstanding,
                            net_debt_proxy,
                            revenue,
                        )
                        ev_sales_trend = _valuation_trend_snapshot(ev_sales_history, implied_target=ev_sales_target)
                        data["EV_Sales_Lower_Trend_5Y"] = ev_sales_trend["lower"]
                        data["EV_Sales_Trend_Midpoint_5Y"] = ev_sales_trend["midpoint"]
                        data["EV_Sales_Upper_Trend_5Y"] = ev_sales_trend["upper"]
                        data["EV_Sales_Implied_Target_Line"] = ev_sales_trend["implied_target"]
            if shares_outstanding and pd.notna(ebitda) and ebitda > 0:
                ev_ebitda_history = ((close * shares_outstanding + net_debt_proxy) / ebitda).replace([np.inf, -np.inf], np.nan).dropna()
                if not ev_ebitda_history.empty:
                    data["EV_EBITDA_Median_Proxy"] = ev_ebitda_history.median()
                    ev_ebitda_target = _implied_ev_multiple(
                        eps_growth_price_target,
                        shares_outstanding,
                        net_debt_proxy,
                        ebitda,
                    )
                    ev_ebitda_trend = _valuation_trend_snapshot(ev_ebitda_history, implied_target=ev_ebitda_target)
                    data["EV_EBITDA_Lower_Trend_5Y"] = ev_ebitda_trend["lower"]
                    data["EV_EBITDA_Trend_Midpoint_5Y"] = ev_ebitda_trend["midpoint"]
                    data["EV_EBITDA_Upper_Trend_5Y"] = ev_ebitda_trend["upper"]
                    data["EV_EBITDA_Implied_Target_Line"] = ev_ebitda_trend["implied_target"]

            for label, period in [("3m", 63), ("6m", 126), ("1y", 252), ("2y", 504)]:
                stock_return = _pct_change_from_close(close, period)
                spy_return = _pct_change_from_close(spy_close, period)
                data[f"Return_Relative_{label}"] = stock_return - spy_return if pd.notna(stock_return) and pd.notna(spy_return) else np.nan

            data["MACD_Signal_Daily"] = _macd_signal(close)
            weekly_close = close.resample("W-FRI").last() if isinstance(close.index, pd.DatetimeIndex) else pd.Series(dtype=float)
            data["MACD_Signal_Weekly"] = _macd_signal(weekly_close)
            data["Stochastic_Oscillator_40D"] = _stochastic_oscillator(close, 40)
            data["Sigma_Score_20D"] = _tail_z_score(close, 20)
            data["Sigma_Score_50D"] = _tail_z_score(close, 50)
            data["Sigma_Score_200D"] = _tail_z_score(close, 200)
            data["Z_Score_Absolute_3M"] = _tail_z_score(close, 63)
            data["Z_Score_Absolute_2Y"] = _tail_z_score(close, 504)

            if data.get("Best_Factor"):
                best_etf_hist = etf_histories.get(data["Best_Factor"])
                if best_etf_hist is not None and not best_etf_hist.empty and "Close" in best_etf_hist.columns:
                    common_relative_idx = close.index.intersection(best_etf_hist.index)
                    if len(common_relative_idx) >= 63:
                        relative_close = close.loc[common_relative_idx] / best_etf_hist["Close"].loc[common_relative_idx]
                        data["Z_Score_Relative_3M"] = _tail_z_score(relative_close, 63)
                        data["Z_Score_Relative_2Y"] = _tail_z_score(relative_close, 504)

            data["Gross_Profit_Margin_Current_Drawdown_5Y"] = _current_statement_ratio_drawdown_pct(
                quarterly_financials,
                quarterly_financials,
                ["Gross Profit", "GrossProfit"],
                ["Total Revenue", "TotalRevenue"],
                max_cols=20,
            )
            data["Current_Drawdown_2Y"] = _current_drawdown_pct(close, 504)
            data["Max_Drawdown_2Y"] = _max_drawdown_pct(close, 504)
            data["Average_Drawdown_Days_2Y"] = _average_drawdown_days(close, 504)
            data["Current_Drawdown_Days_2Y"] = _current_drawdown_days(close, 504)
            data["Max_Drawdown_5Y"] = _max_drawdown_pct(close, 1260)
            data["Median_Drawdown_5Y"] = _median_drawdown_pct(close, 1260)
            data["Current_Rally_5Y"] = _current_rally_pct(close, 1260)
            data["Max_Rally_5Y"] = _max_rally_pct(close, 1260)
            data["Percent_To_20_DMA"] = _percent_to_dma(close, 20)
            data["Percent_To_50_DMA"] = _percent_to_dma(close, 50)
            data["Percent_To_100_DMA"] = _percent_to_dma(close, 100)
            data["Percent_To_200_DMA"] = _percent_to_dma(close, 200)
            data["Realized_Vol_1M"] = _realized_vol_pct(close, 21)
            data["Realized_Vol_3M"] = _realized_vol_pct(close, 63)
            data["Realized_Vol_1Y"] = _realized_vol_pct(close, 252)
            data["ATR_14D_Pct"] = _atr_pct(history, 14)
            data["ATR_30D_Pct"] = _atr_pct(history, 30)

            for benchmark in ["SPY", "GLD", "TLT", "DBC"]:
                benchmark_history = etf_histories.get(benchmark)
                for window in [200, 90, 60, 20, 5]:
                    data[f"{benchmark}_Correlation_{window}D"] = _rolling_corr_pct(
                        stock_simple_returns, benchmark_history, window
                    )
            data["Top_Correlated_ETF"] = data.get("Best_Factor")
            corr_score = data.get("Correlation_Score")
            data["Top_Correlated_ETF_Correlation"] = (
                corr_score * 100 if pd.notna(corr_score) and abs(corr_score) <= 1 else corr_score
            )

        data['Growth'] = data.get('Sales_Growth_YOY')
        
        # Ensure values are numeric before comparison/calculation
        quick_ratio_val = data.get('Quick_Ratio', 0)
        data['Q_Score'] = min(pd.to_numeric(quick_ratio_val, errors='coerce') / 5.0, 1.0) if pd.notna(quick_ratio_val) and quick_ratio_val > 0 else 0.0 # Used pd.to_numeric
        
        interest_coverage_val = data.get('Interest_Coverage', 0)
        data['Coverage_Score'] = min(pd.to_numeric(interest_coverage_val, errors='coerce') / 10.0, 1.0) if pd.notna(interest_coverage_val) and interest_coverage_val > 0 else 0.0 # Used pd.to_numeric
        
        vision_score = 0
        if data.get('Sector') == 'Technology' and pd.notna(net_income) and net_income < 0: vision_score += 5
        if pd.notna(data.get('Sales_Growth_TTM')) and data.get('Sales_Growth_TTM') > 20: vision_score += 3
        data['Vision'] = min(vision_score / 8.0, 1.0)
        
        pe_val = data.get('PE_Ratio'); ps_val = data.get('PS_Ratio')
        if pd.notna(pe_val) and pd.notna(ps_val) and (pe_val + ps_val) > 0:
            data['Value_Factor'] = min(1 / ((pe_val + ps_val) / 2.0), 1.0)
        else:
            data['Value_Factor'] = 0.0

        profit_metrics = [data.get('ROE'), data.get('ROIC'), data.get('Net_Profit_Margin')]
        valid_profit_metrics = [m for m in profit_metrics if pd.notna(m)]
        data['Profitability_Factor'] = min(np.mean(valid_profit_metrics) / 100.0, 1.0) if valid_profit_metrics else 0.0
        
        earnings_yield_val = data.get('Earnings_Yield', 0)
        fcf_yield_val = data.get('FCF_Yield', 0)
        data['Carry'] = (pd.to_numeric(earnings_yield_val, errors='coerce') + pd.to_numeric(fcf_yield_val, errors='coerce')) / 2.0 # Used pd.to_numeric
        
        # Add E/P and B/M ratios directly
        data['Earnings_Price_Ratio'] = data['Earnings_Yield'] / 100 if pd.notna(data.get('Earnings_Yield')) else np.nan # Added explicit calc
        data['Book_to_Market_Ratio'] = (total_equity / data['Market_Cap']) if data['Market_Cap'] > 0 and total_equity is not None else np.nan # Added explicit calc

        result_list = [data.get(col) for col in columns]
        return result_list, log_returns

    except Exception as e:
        logging.error(f"Critical error processing {ticker_symbol}: {e}", exc_info=True)
        failure = pd.Series(dtype=float)
        failure.attrs["failure_reason"] = f"processing_exception:{type(e).__name__}:{str(e)[:160]}"
        return None, failure


def process_tickers(_tickers, _etf_histories, _sector_etf_map):
    results, returns_dict, failed_tickers, failed_ticker_reasons = [], {}, [], {}
    prime_ticker_history_cache(_tickers)
    with ThreadPoolExecutor(max_workers=max(1, YF_MAX_WORKERS)) as executor:
        future_to_ticker = {
            executor.submit(process_single_ticker, ticker, _etf_histories, _sector_etf_map): ticker
            for ticker in sorted(_tickers)
        }
        for future in tqdm(as_completed(future_to_ticker), total=len(_tickers), desc="Processing All Ticker Metrics"):
            ticker = future_to_ticker[future]
            try:
                result, returns = future.result()
                if result is not None and not _is_failed_ticker_name(result[1]):
                    results.append(result)
                    if returns is not None and not returns.empty:
                        returns_dict[ticker] = returns
                else:
                    failed_tickers.append(ticker)
                    if result is not None and len(result) > 1 and _is_failed_ticker_name(result[1]):
                        failed_ticker_reasons[ticker] = "failed_name"
                    else:
                        failed_ticker_reasons[ticker] = getattr(returns, "attrs", {}).get(
                            "failure_reason",
                            "processing_failed",
                        )
            except Exception as e:
                logging.error(f"Failed to process {ticker} in future: {e}")
                failed_tickers.append(ticker)
                failed_ticker_reasons[ticker] = f"worker_exception:{type(e).__name__}:{str(e)[:160]}"
            
    if not results:
        empty_df = pd.DataFrame(columns=columns)
        empty_df.attrs["failed_ticker_reasons"] = failed_ticker_reasons
        return empty_df, failed_tickers, {}

    # Sort by ticker for deterministic row order after concurrent fetch
    results.sort(key=lambda row: row[columns.index('Ticker')] if row else '')
    results_df = pd.DataFrame(results, columns=columns)
    results_df.attrs["failed_ticker_reasons"] = failed_ticker_reasons

    missing_frame = results_df.replace([np.inf, -np.inf], np.nan).isna()
    for col in results_df.select_dtypes(include=["object"]).columns:
        stripped = results_df[col].astype(str).str.strip()
        missing_frame[col] = missing_frame[col] | stripped.isin({"", "None", "nan", "NaN", "N/A", "—"})

    row_missing_pct = missing_frame.mean(axis=1).fillna(0.0)
    row_missing_count = missing_frame.sum(axis=1).fillna(0).astype(int)
    tickers_for_missing = results_df["Ticker"].astype(str) if "Ticker" in results_df.columns else pd.Series("", index=results_df.index)
    names_for_missing = results_df["Name"].astype(str) if "Name" in results_df.columns else pd.Series("", index=results_df.index)
    missing_rows = [
        {
            "ticker": str(tickers_for_missing.iloc[idx]),
            "name": str(names_for_missing.iloc[idx]),
            "missing_count": int(row_missing_count.iloc[idx]),
            "missing_pct": round(float(row_missing_pct.iloc[idx]) * 100, 2),
        }
        for idx in row_missing_pct.sort_values(ascending=False).index
    ]
    results_df.attrs["missingness_by_stock"] = missing_rows
    results_df.attrs["missingness_by_column"] = {
        str(col): float(value)
        for col, value in missing_frame.mean(axis=0).fillna(0.0).sort_values(ascending=False).items()
    }
    
    text_cols = {
        'Ticker',
        'Name',
        'Sector',
        'Industry',
        'Exchange',
        'Currency',
        'Best_Factor',
        'Risk_Flag',
        'Analyst_Recommendation_Label',
        'Top_Correlated_ETF',
        'Medium_Term_Trend_Label',
    }
    numeric_cols = [c for c in columns if c not in text_cols]
    results_df[numeric_cols] = results_df[numeric_cols].apply(pd.to_numeric, errors='coerce')
    
    skip_all_nan_zero = {
        "Sharpe_Ratio",
        "Relative_Z_Score",
        "Log_Log_Sharpe",
        "Rolling_Market_Correlation",
        "Correlation_Score",
    }
    skip_all_nan_zero.update(REQUESTED_METRIC_COLUMNS)
    for col in results_df.select_dtypes(include=np.number).columns:
        if results_df[col].isna().all():
            if col not in skip_all_nan_zero:
                results_df[col] = 0.0
        else:
            median_val = results_df[col].median()
            results_df[col] = results_df[col].fillna(median_val) # Direct assignment
        # Constant columns left unchanged for deterministic runs
    
    returns_dict = {k: returns_dict[k] for k in sorted(returns_dict)}
    return results_df.infer_objects(copy=False), failed_tickers, returns_dict
# REPLACE THE BODY of run_factor_stability_analysis with this new logic
def run_factor_stability_analysis(results_df, all_metrics=None, reverse_metric_map=None):
    """
    Bleeding Edge Factor Weighting Engine:
    Eigen-Centrality Redundancy Pruning + Empirical Bayes Shrinkage.
    Returns weights keyed by column name (short); rationale_df is source of truth for alpha.
    """
    del reverse_metric_map  # API compatibility
    time_horizons = {"1W": "Return_5d", "1M": "Return_21d", "3M": "Return_63d", "6M": "Return_126d", "12M": "Return_252d"}
    valid_chars = ic_eligible_factor_columns(results_df)

    horizon_ics = {}
    for label, target in time_horizons.items():
        if target in results_df.columns:
            ics = calculate_pure_returns(results_df, valid_chars, target=target)
            if not ics.empty:
                horizon_ics[label] = ics

    if not horizon_ics:
        return {}, pd.DataFrame(), {}

    ic_panel = pd.concat(horizon_ics.values(), axis=1, keys=horizon_ics.keys())
    agg_df = pd.DataFrame(index=ic_panel.index)
    agg_df['avg_ic'] = ic_panel.mean(axis=1)
    agg_df['std_ic'] = ic_panel.std(axis=1)
    agg_df['ic_ir'] = agg_df['avg_ic'] / agg_df['std_ic'].replace(0, np.nan)
    agg_df['consistency'] = ic_panel.apply(
        lambda x: (np.sign(x) == np.sign(agg_df.loc[x.name, 'avg_ic'])).mean(), axis=1
    )

    # Redundancy Pruning via Eigen-Centrality
    factor_data = results_df[valid_chars].replace([np.inf, -np.inf], np.nan)
    factor_data = factor_data.fillna(factor_data.median())
    factor_data = factor_data.loc[:, factor_data.std(ddof=1) > 1e-8]
    try:
        if factor_data.shape[1] >= 2 and factor_data.shape[0] >= factor_data.shape[1] + 1:
            f_cov = _oas_covariance(factor_data, annualize=1.0)
            f_vols = np.sqrt(np.clip(np.diag(f_cov), 1e-12, None))
            f_corr = f_cov / np.outer(f_vols, f_vols)
            crowding_load = np.abs(f_corr).sum(axis=1)
            agg_df['redundancy_multiplier'] = 1 / np.log1p(crowding_load)
        else:
            agg_df['redundancy_multiplier'] = 1.0
    except Exception:
        agg_df['redundancy_multiplier'] = 1.0

    # Empirical Bayes Shrinkage
    raw_signal = agg_df['ic_ir'].abs() * agg_df['consistency'] * agg_df['redundancy_multiplier']
    sig_var, noise_var = agg_df['avg_ic'].var(), agg_df['std_ic'].mean() ** 2
    shrinkage_v = np.clip(
        noise_var / (sig_var + noise_var) if (sig_var + noise_var) > 0 else 0.5, 0.1, 0.9
    )
    agg_df['Final_Score'] = (shrinkage_v * raw_signal.median()) + ((1 - shrinkage_v) * raw_signal)

    total_score = agg_df['Final_Score'].sum()
    agg_df['Final_Weight'] = (agg_df['Final_Score'] / total_score * 100) if total_score > 0 else 0.0
    agg_df = prune_duplicate_factor_weights(agg_df)

    final_weights_dict = {}
    for short_name, row in agg_df.iterrows():
        w = float(row["Final_Weight"]) if np.isfinite(row["Final_Weight"]) else 0.0
        if w > 0:
            final_weights_dict[str(short_name)] = w

    return final_weights_dict, agg_df, horizon_ics

# The user's provided `robust_vol_calc` is more sophisticated and could be swapped in.
def get_all_prices_and_vols(_tickers, _returns_dict):
    if not _returns_dict: # Added robustness check for empty returns_dict
        return pd.DataFrame() # Return empty if no returns

    all_prices_df = pd.DataFrame({t: np.exp(rets.cumsum()) for t, rets in _returns_dict.items() if not rets.empty})
    
    if all_prices_df.empty: # Added robustness check for empty prices_df
        return pd.DataFrame()
        
    # --- MODIFICATION START ---
    # Calculate EWMA volatility for each ticker in one concat to avoid dataframe fragmentation.
    daily_pct_returns = all_prices_df.pct_change(fill_method=None)
    vol_series_by_ticker = {}
    for ticker in all_prices_df.columns:
        ticker_returns = daily_pct_returns[ticker].dropna()
        if ticker_returns.empty:
            continue
        vol_series_by_ticker[ticker] = calculate_ewma_volatility(
            ticker_returns,
            span=63,
            annualize=False,
        )

    if not vol_series_by_ticker:
        return pd.DataFrame()

    all_vols_df = pd.concat(vol_series_by_ticker, axis=1).reindex(all_prices_df.index)
    
    # Normalize by dividing price by its daily (non-annualized) volatility
    normalized_prices = (all_prices_df / all_vols_df).replace([np.inf, -np.inf], np.nan).dropna() # Added replace inf/nan
    # --- MODIFICATION END ---
    
    return normalized_prices

def calculate_cs_mean_reversion(results_df, normalized_prices, horizon=126, ewma_span=32):
    """
    Calculates the cross-sectional mean reversion signal.
    Dx_t = [Nx_t - Nx_tau] - [NA_t - NA_tau]
    Forecast = -EWMA(Dx_t, span)
    This version is corrected for robustness against insufficient data.
    """
    # --- ROBUSTNESS CHECK 1: Ensure there is enough data for the calculation ---
    if normalized_prices.empty or len(normalized_prices) < horizon + 5: # Add a small buffer
        logging.warning(f"Insufficient data for CS Mean Reversion (need >{horizon} days, have {len(normalized_prices)}). Setting signal to 0.")
        # Directly create the column and fill it with zeros
        results_df['CS_Mean_Reversion'] = 0.0
        return results_df

    # Align normalized_prices columns to tickers in results_df
    valid_tickers_in_prices = [t for t in results_df['Ticker'].unique() if t in normalized_prices.columns]
    if not valid_tickers_in_prices:
        logging.warning("No common tickers between results_df and normalized_prices. Setting CS Mean Reversion to 0.")
        results_df['CS_Mean_Reversion'] = 0.0
        return results_df

    normalized_prices_aligned = normalized_prices[valid_tickers_in_prices]

    # Get the sector for each ticker, ensuring alignment
    sector_map = results_df.drop_duplicates('Ticker').set_index('Ticker')['Sector'].reindex(valid_tickers_in_prices)

    instrument_change = normalized_prices_aligned.diff(horizon)

    valid_cols = sector_map[sector_map.notna()].index.tolist()
    instrument_change = instrument_change[valid_cols]

    sector_labels = sector_map.loc[valid_cols].values
    asset_class_change = instrument_change.T.groupby(sector_labels).transform('mean').T

    outperformance = instrument_change - asset_class_change
    
    # The final forecast is the negative EWMA of this outperformance
    forecast = -outperformance.ewm(span=ewma_span, min_periods=max(1, ewma_span//2)).mean()

    # --- ROBUSTNESS CHECK 2: Ensure the forecast calculation was successful ---
    if forecast.empty or forecast.iloc[-1].isnull().all():
        logging.warning("CS Mean Reversion calculation resulted in no valid signals. Setting to 0.")
        results_df['CS_Mean_Reversion'] = 0.0
        return results_df

    # Get the latest forecast for each ticker
    latest_forecast = forecast.iloc[-1].rename('CS_Mean_Reversion_Val') # Renamed to avoid direct conflict
    
    # --- THE DEFINITIVE FIX: Use .map() to safely create the column ---
    # This guarantees the 'CS_Mean_Reversion' column is created.
    # Tickers not in `latest_forecast` will get NaN.
    results_df['CS_Mean_Reversion'] = results_df['Ticker'].map(latest_forecast)
    
    # Now that the column is guaranteed to exist, this .fillna() is safe.
    results_df['CS_Mean_Reversion'] = results_df['CS_Mean_Reversion'].fillna(0.0)
    
    return results_df
def calculate_ideal_weights(factor_rankings, etf_histories, df, pure_returns=None, rank_threshold=1000, max_weight=15.0, pure_return_weight=0.8):
    """
    Calculates dynamic 'ideal' weights for the metric sliders.
    """
    all_metrics = list(default_weights.keys())
    long_to_short_map = REVERSE_METRIC_NAME_MAP

    if factor_rankings.empty or 'Avg_Rank' not in factor_rankings.columns:
        factor_rankings = pd.DataFrame(index=[long_to_short_map.get(m, m) for m in all_metrics],
                                      columns=['Avg_Rank']).fillna(1.0)

    valid_factors = factor_rankings[factor_rankings['Avg_Rank'] < rank_threshold].copy()
    if valid_factors.empty:
        valid_factors = factor_rankings.copy()
        valid_factors['Avg_Rank'] = valid_factors['Avg_Rank'].fillna(valid_factors['Avg_Rank'].median() if valid_factors['Avg_Rank'].notna().any() else 1.0)

    valid_factors['Inverse_Corr_Rank'] = 1 / valid_factors['Avg_Rank'].replace(0, 1e-6)
    total_inverse_corr_rank = valid_factors['Inverse_Corr_Rank'].sum() or 1e-6

    pure_return_ranks = {}
    if pure_returns is not None and not pure_returns.empty and pure_returns.abs().sum() > 0:
        pure_return_ranks_series = pure_returns.abs().rank(ascending=False, na_option='bottom')
        pure_return_ranks = {metric: 1 / rank if not pd.isna(rank) and rank > 0 else 1e-6
                            for metric, rank in pure_return_ranks_series.items()}
        total_inverse_pure_rank = sum(pure_return_ranks.values()) or 1e-6
    else:
        total_inverse_pure_rank = len(all_metrics)
        pure_return_ranks = {long_to_short_map.get(m, m): 1.0 for m in all_metrics}

    weights = {}
    for long_name in all_metrics:
        short_name = long_to_short_map.get(long_name, long_name)
        corr_rank_weight = (valid_factors.loc[short_name, 'Inverse_Corr_Rank'] / total_inverse_corr_rank * 100) if short_name in valid_factors.index else 1.0
        pure_rank_weight = (pure_return_ranks.get(short_name, 1.0) / total_inverse_pure_rank * 100) if total_inverse_pure_rank > 0 else 1.0
        weights[long_name] = (1 - pure_return_weight) * corr_rank_weight + pure_return_weight * pure_rank_weight

    excess_weight = 0.0
    for metric in weights:
        if weights[metric] > max_weight:
            excess_weight += weights[metric] - max_weight
            weights[metric] = max_weight

    non_capped_sum = sum(w for w in weights.values() if w < max_weight and w > 0)
    if non_capped_sum > 0:
        for metric in weights:
            if weights[metric] < max_weight and weights[metric] > 0:
                weights[metric] += (weights[metric] / non_capped_sum) * excess_weight

    total_weight = sum(weights.values())
    if total_weight > 0:
        norm_factor = 100.0 / total_weight
        for metric in weights:
            weights[metric] *= norm_factor
    else:
        weights = {metric: 100.0 / len(all_metrics) for metric in all_metrics}

    cluster_fig = None 
    etf_clusters = {etf: [etf] for etf in etf_histories.keys()}
    return weights, cluster_fig, etf_clusters

def analyze_factor_correlations(df, returns_dict):
    """
    Analyzes factor correlations with robust data cleaning.
    """
    if df.empty:
        logging.error("analyze_factor_correlations received empty DataFrame")
        st.error("No valid tickers for correlation analysis")
        return df, pd.DataFrame(), pd.DataFrame(columns=['Avg_Rank']).fillna(1.0) # Return empty df for factor_rankings

    numeric_cols = df.select_dtypes(include=np.number).columns.tolist()
    if not numeric_cols:
        return df, pd.DataFrame(), pd.DataFrame(columns=['Avg_Rank']).fillna(1.0)
    
    valid_data = df[numeric_cols].copy()
    
    # FIX: Replaced inplace=True with direct reassignment
    valid_data = valid_data.replace([np.inf, -np.inf], np.nan)
    valid_data = valid_data.dropna(axis=1, how='all') # Drop columns that are all NaN
    
    if valid_data.empty: # Check if empty after dropping all-NaN columns
        logging.warning("No valid data for correlation after NaN/inf cleaning. Returning empty results.")
        return df, pd.DataFrame(), pd.DataFrame(columns=['Avg_Rank']).fillna(1.0)

    for col in valid_data.columns:
        median_val = valid_data[col].median()
        # FIX: Replaced inplace=True with direct reassignment
        valid_data[col] = valid_data[col].fillna(median_val)
        # Constant columns left unchanged for deterministic runs

    if valid_data.empty or len(valid_data) < 2:
        logging.warning("Insufficient valid data for correlation. Returning empty results.")
        return df, pd.DataFrame(), pd.DataFrame(columns=['Avg_Rank']).fillna(1.0) # Ensure empty factor_rankings has a 'Metrics' column if needed later

    try:
        # Ensure that valid_data has at least 2 columns before calculating correlation matrix
        if valid_data.shape[1] < 2:
            logging.warning("Only one valid numeric column left for correlation. Cannot compute matrix.")
            # Changed the index to reflect the single remaining column
            return df, pd.DataFrame(), pd.DataFrame(index=[valid_data.columns[0]], columns=['Avg_Rank']).fillna(1.0) 

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            corr_matrix = np.corrcoef(valid_data.T, rowvar=True)
        corr_matrix = np.where(np.isfinite(corr_matrix), corr_matrix, 0.0)
        
        valid_metrics = valid_data.columns.tolist()
        correlation_results = pd.DataFrame(corr_matrix, index=valid_metrics, columns=valid_metrics)

        abs_corrs = correlation_results.abs()
        ranks_dict = {col: abs_corrs[col].rank(ascending=False, na_option='bottom') for col in valid_metrics}
        ranks = pd.concat(ranks_dict, axis=1)
        ranks['Avg_Rank'] = ranks.mean(axis=1, skipna=True)
        factor_rankings = ranks[['Avg_Rank']].copy()
        factor_rankings['Metrics'] = factor_rankings.index # Add 'Metrics' column for consistency if needed by other functions

        return df, correlation_results, factor_rankings

    except Exception as e:
        logging.error(f"Error in analyze_factor_correlations after cleaning: {str(e)}")
        return df, pd.DataFrame(), pd.DataFrame(columns=['Avg_Rank']).fillna(1.0)

def calculate_correlation_matrix(tickers, returns_dict, window=90):
    """
    Sophisticated Covariance Estimation:
    1. Oracle Approximating Shrinkage (OAS) - Better than Ledoit-Wolf for small T.
    2. Spectral Denoising - Clips the 'noise' eigenvalues using Marčenko-Pastur limits.
    3. Tikhonov Regularization - Ensures the Precision Matrix (Inverse) is stable.
    """
    n = len(tickers)
    if n == 0 or not returns_dict:
        return pd.DataFrame(), pd.DataFrame()

    # 1. Align and Filter Data
    # Use simple returns for risk estimation
    simple_rets = {t: np.expm1(returns_dict[t]) for t in tickers if t in returns_dict}
    returns_df = pd.DataFrame(simple_rets).tail(window).dropna(axis=1, how='all').fillna(0)
    
    valid_tickers = returns_df.columns.tolist()
    if len(valid_tickers) < 2:
        identity = pd.DataFrame(np.eye(n), index=tickers, columns=tickers)
        return identity, identity

    cov_matrix = _oas_covariance(returns_df, annualize=252)
    cov_denoised, evals_denoised = _spectral_denoise(
        cov_matrix, len(returns_df), len(valid_tickers)
    )

    cov_final = pd.DataFrame(np.eye(n) * np.mean(evals_denoised), index=tickers, columns=tickers)
    cov_final.loc[valid_tickers, valid_tickers] = cov_denoised
    
    # 5. Calculate Correlation Matrix from Denoised Covariance
    vols = np.sqrt(np.diag(cov_final.values))
    # Prevent division by zero
    vols[vols < 1e-8] = 1.0
    corr_matrix = cov_final.values / np.outer(vols, vols)
    corr_final = pd.DataFrame(corr_matrix, index=tickers, columns=tickers)

    return corr_final, cov_final

def _normalize_long_only_weights(values, tickers):
    weights = np.asarray(values, dtype=float)
    weights = np.where(np.isfinite(weights), weights, 0.0)
    weights = np.clip(weights, 0.0, None)
    total = weights.sum()
    if total <= 1e-6:
        return None
    return pd.Series(weights / total, index=tickers)


def _long_only_zero_exposure_feasible(beta_matrix, tol=1e-8):
    if beta_matrix.size == 0:
        return False
    mins = beta_matrix.min(axis=0)
    maxs = beta_matrix.max(axis=0)
    return bool(np.all((mins <= tol) & (maxs >= -tol)))


def calculate_weights(returns_df, method="equal", cov_matrix=None, factor_returns=None, betas=None):
    """
    Calculate portfolio weights with various methods.
    """
    n_assets = len(returns_df.columns)
    tickers = returns_df.columns
    
    if n_assets == 0: # Added robustness for empty returns_df
        return pd.Series(dtype=float)

    try:
        if method == "equal":
            return pd.Series(np.ones(n_assets) / n_assets, index=tickers)
        
        elif method == "inv_vol":
            vols = returns_df.std() * np.sqrt(252)
            # Handle zero or NaN volatilities
            inv_vols = 1 / vols.replace([0, np.nan], 1e-6) # Replace 0/NaN with small positive to avoid inf/nan
            if inv_vols.sum() == 0: # If all became 1e-6, ensure uniform distribution
                 return pd.Series(np.ones(n_assets) / n_assets, index=tickers)
            return inv_vols / inv_vols.sum()

        elif method == "log_log_sharpe":
            mu = returns_df.mean() * 252 # Annualized mean for objective
            if cov_matrix is None:
                cov_matrix = returns_df.cov() * 252
            cov_matrix = nearest_psd_matrix(cov_matrix)
            
            # Ensure cov_matrix is not singular for optimization
            if np.linalg.cond(cov_matrix) > 1e10: # Added singularity check
                logging.warning("Log Log Sharpe: Covariance matrix is ill-conditioned. Falling back to equal weights.")
                return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

            w = cp.Variable(n_assets)
            
            gamma = cp.Parameter(nonneg=True, value=0.5) # Risk aversion parameter
            max_weight = max(0.15, (1.0 / n_assets) + 1e-6) # Max individual stock weight
            
            # Objective: Maximize expected return minus risk penalty
            objective = cp.Maximize(mu.values @ w - gamma * cp.quad_form(w, cov_matrix))
            constraints = [cp.sum(w) == 1, w >= 0, w <= max_weight]
            
            problem = cp.Problem(objective, constraints)
            problem.solve(solver=cp.SCS)
            
            # Check for successful solution
            final_weights = _normalize_long_only_weights(w.value, tickers) if w.value is not None else None
            if problem.status in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) and final_weights is not None:
                 return final_weights

            logging.warning("Log Log Sharpe optimization failed or returned zero weights. Falling back to equal weights.")
            return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

        elif method == "fmp":
            if factor_returns is None or cov_matrix is None:
                raise ValueError("Factor returns and covariance matrix required for FMP.")
            weights = calculate_fmp_weights(returns_df, factor_returns, cov_matrix)
            return pd.Series(weights, index=tickers)

        elif method == "alpha_orthogonal":
            if betas is None or returns_df is None:
                raise ValueError("Betas and returns required for alpha_orthogonal.")
            
            alpha = returns_df.mean() * 252 # Annualized alpha for objective
            w = cp.Variable(n_assets)
            
            # Ensure betas DataFrame is aligned and numeric
            aligned_betas = betas.reindex(tickers).fillna(0.0)
            
            # Filter beta columns for non-zero variance before using in constraint
            valid_beta_cols = aligned_betas.loc[:, aligned_betas.std() > 1e-6].columns # Added filtering
            if valid_beta_cols.empty: # Added check for empty valid betas
                logging.warning("Alpha Orthogonal: All betas are zero or constant. Cannot enforce orthogonality. Falling back to equal weights.")
                return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

            beta_matrix = aligned_betas[valid_beta_cols].values
            if not _long_only_zero_exposure_feasible(beta_matrix):
                logging.warning("Alpha Orthogonal: long-only exact factor neutrality is infeasible for available betas. Falling back to equal weights.")
                return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

            objective = cp.Maximize(alpha.values @ w)
            # Ensure the constraint uses only valid beta columns
            constraints = [cp.sum(w) == 1, w >= 0, beta_matrix.T @ w == 0] # Used valid_beta_cols
            
            problem = cp.Problem(objective, constraints)
            problem.solve(solver=cp.SCS)
            
            final_weights = _normalize_long_only_weights(w.value, tickers) if w.value is not None else None
            if problem.status in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) and final_weights is not None:
                return final_weights

            logging.warning("Alpha Orthogonal optimization failed or returned zero weights. Falling back to equal weights.")
            return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

        else:
            raise ValueError(f"Unknown weighting method: {method}")
    except Exception as e:
        logging.error(f"Error in weight calculation for method '{method}': {e}")
        return pd.Series(np.ones(n_assets) / n_assets, index=tickers)

def display_ma_deviation(history):
    st.subheader("Price Deviation from Moving Averages")

    if history.empty or len(history) < 200: # Added history.empty check
        st.warning("Not enough data for Moving Average analysis (requires 200 days).")
        return

    try:
        price = history['Close'].iloc[-1]
        
        # Ensure enough data points for rolling windows
        if len(history) < 20: ma20 = np.nan # Added conditional checks
        else: ma20 = history['Close'].rolling(window=20).mean().iloc[-1]
        
        if len(history) < 50: ma50 = np.nan # Added conditional checks
        else: ma50 = history['Close'].rolling(window=50).mean().iloc[-1]
        
        if len(history) < 200: ma200 = np.nan # Added conditional checks
        else: ma200 = history['Close'].rolling(window=200).mean().iloc[-1]
        
        if len(history) < 20: std20 = np.nan # Added conditional checks
        else: std20 = history['Close'].rolling(window=20).std().iloc[-1]

        if pd.isna(ma20) or pd.isna(ma50) or pd.isna(ma200) or pd.isna(std20) or std20 == 0: # Added std20 == 0 check
             st.info("Could not calculate all moving average components or standard deviation is zero (constant price).") # Changed to info
             return

        upper_band = ma20 + 2 * std20
        lower_band = ma20 - 2 * std20

        if price > upper_band:
            status = "Overbought"
            status_color = "red"
        elif price < lower_band:
            status = "Oversold"
            status_color = "green"
        else:
            status = "Neutral"
            status_color = "darkgray"

        # Dynamically adjust range for gauge for better visualization
        min_range = min(ma200, lower_band, price) * 0.9 # Dynamic range adjustment
        max_range = max(ma200, upper_band, price) * 1.1 # Dynamic range adjustment

        fig = go.Figure(go.Indicator(
            mode="gauge+number", value=price,
            domain={'x': [0, 1], 'y': [0, 1]},
            title={'text': f"<b>{status}</b>", 'font': {'size': 20}},
            number={'prefix': "$", 'font': {'size': 16}},
            gauge={
                'axis': {'range': [min_range, max_range], 'tickwidth': 1, 'tickcolor': "darkblue"}, # Used dynamic range
                'bar': {'color': status_color, 'thickness': 0.3}, 'bgcolor': "white", 'borderwidth': 2, 'bordercolor': "gray",
                'steps': [{'range': [min_range, ma50], 'color': 'rgba(0, 255, 0, 0.2)'}, {'range': [ma50, max_range], 'color': 'rgba(255, 0, 0, 0.2)'}], # Used dynamic range
                'threshold': {'line': {'color': "black", 'width': 4}, 'thickness': 0.9, 'value': price}
            }
        ))
        # Add MA values as annotations
        fig.add_annotation( # Added annotations instead of trace
            x=0.05, y=0.05, text=f"MA20: ${ma20:.2f}", showarrow=False, font=dict(size=10, color="white"), align="left", xref="paper", yref="paper"
        )
        fig.add_annotation(
            x=0.35, y=0.05, text=f"MA50: ${ma50:.2f}", showarrow=False, font=dict(size=10, color="white"), align="left", xref="paper", yref="paper"
        )
        fig.add_annotation(
            x=0.65, y=0.05, text=f"MA200: ${ma200:.2f}", showarrow=False, font=dict(size=10, color="white"), align="left", xref="paper", yref="paper"
        )

        fig.update_layout(height=250, margin=dict(l=20, r=20, t=50, b=20), showlegend=False)
        st.plotly_chart(fig, use_container_width=True)
    except Exception as e:
        st.error(f"Error displaying MA deviation chart: {e}")

def get_regression_metrics(history, period=126):
    if history.empty or len(history) < period: return np.nan, "N/A" # Added history.empty check
    
    # Ensure prices are positive for log transformation
    if (history['Close'].iloc[-period:] <= 0).any(): # Added non-positive price check
        return np.nan, "N/A"

    y = np.log(history['Close'].iloc[-period:])
    x = np.arange(len(y))
    
    # Check for constant y values to avoid linregress errors
    if y.std() < 1e-6: # Added variance check
        return 0.0, "NEUTRAL"
        
    slope, intercept, _, p_value, _ = linregress(x, y)
    
    # Check for valid linregress output
    if not np.isfinite(slope) or not np.isfinite(p_value): # Added finite check
        return np.nan, "N/A"

    predicted_y = slope * x + intercept
    residuals = y - predicted_y
    std_dev_from_reg = np.std(residuals)
    
    trend_str = "NEUTRAL"
    if p_value < 0.05: # Statistical significance
        # Economic significance threshold (e.g. slope must be visibly non-zero)
        if slope > 0.0005: trend_str = "Positive" 
        elif slope < -0.0005: trend_str = "Negative"
    
    return std_dev_from_reg, trend_str

def get_daily_risk_range(history):
    if history.empty or len(history) < 15: return np.nan, np.nan, np.nan, np.nan
    
    last_close = history['Close'].iloc[-1]
    prev_close = history['Close'].iloc[-2] if len(history) >= 2 else last_close # Added check for prev_close
    
    high, low, close = history['High'], history['Low'], history['Close']
    
    # Ensure all series have enough data for calculation
    if len(high) < 2 or len(low) < 2 or len(close) < 2: # Added check for length of series
        return np.nan, np.nan, np.nan, np.nan

    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    
    tr_df = pd.concat([tr1, tr2, tr3], axis=1)
    tr = tr_df.max(axis=1).dropna() # Drop NaNs before EWMA

    if tr.empty: # Added check for empty tr
        return np.nan, np.nan, np.nan, np.nan

    atr = tr.ewm(span=14, adjust=False, min_periods=max(1, 14//2)).mean().iloc[-1] # Added min_periods for robustness
    
    if pd.isna(atr): # Added check for NaN atr
        return np.nan, np.nan, np.nan, np.nan

    risk_low, risk_high = last_close - atr, last_close + atr
    pct_change = (last_close - prev_close) / prev_close * 100 if prev_close != 0 else np.nan # Handled prev_close == 0
    return risk_low, risk_high, last_close, pct_change

def display_momentum_bar(ticker_symbol, history):
    st.subheader("Dual-Scale Momentum (14-Day | 14-Hour)")
    
    # --- 14-Day RSI ---
    rsi_14d = 50.0 # Default if not enough data
    if len(history) >= 15:
        delta_d = history['Close'].diff()
        gain_d = (delta_d.where(delta_d > 0, 0)).rolling(window=14, min_periods=1).mean() # Added min_periods=1
        loss_d = (-delta_d.where(delta_d < 0, 0)).rolling(window=14, min_periods=1).mean() # Added min_periods=1
        
        if not pd.isna(loss_d.iloc[-1]) and loss_d.iloc[-1] != 0:
            rs_d = gain_d.iloc[-1] / loss_d.iloc[-1]
            rsi_14d = 100 - (100 / (1 + rs_d))
        elif not pd.isna(loss_d.iloc[-1]) and loss_d.iloc[-1] == 0 and gain_d.iloc[-1] > 0:
            rsi_14d = 100 # Pure gains, RSI is 100
        elif not pd.isna(gain_d.iloc[-1]) and gain_d.iloc[-1] == 0 and loss_d.iloc[-1] > 0: # Added pure losses case
            rsi_14d = 0 # Pure losses, RSI is 0

    # --- 14-Hour RSI ---
    rsi_14h, has_hourly = 50.0, False
    try:
        hourly_hist = yf.Ticker(ticker_symbol).history(period="60d", interval="1h", auto_adjust=True).tz_localize(None) # Added tz_localize(None)
        if not hourly_hist.empty and len(hourly_hist) >= 15:
            delta_h = hourly_hist['Close'].diff()
            gain_h = (delta_h.where(delta_h > 0, 0)).rolling(window=14, min_periods=1).mean() # Added min_periods=1
            loss_h = (-delta_h.where(delta_h < 0, 0)).rolling(window=14, min_periods=1).mean() # Added min_periods=1
            if not pd.isna(loss_h.iloc[-1]) and loss_h.iloc[-1] != 0:
                rs_h = gain_h.iloc[-1] / loss_h.iloc[-1]
                rsi_14h = 100 - (100 / (1 + rs_h))
            elif not pd.isna(loss_h.iloc[-1]) and loss_h.iloc[-1] == 0 and gain_h.iloc[-1] > 0:
                rsi_14h = 100
            elif not pd.isna(gain_h.iloc[-1]) and gain_h.iloc[-1] == 0 and loss_h.iloc[-1] > 0: # Added pure losses case
                rsi_14h = 0
            has_hourly = True
    except Exception as e:
        logging.warning(f"Could not fetch hourly data for {ticker_symbol}: {e}")

    col1, col2 = st.columns(2)
    col1.metric("14-Day Trend (The Bar)", f"{rsi_14d:.1f}", help="RSI > 50 is bullish.")
    if has_hourly:
        col2.metric("14-Hour Pressure (The Marker)", f"{rsi_14h:.1f}", help="RSI > 50 indicates short-term upward pressure.")
    else:
        col2.info("Hourly data not available.")

    bar_color = "#04AA6D" if rsi_14d > 50 else "#FA3F46"
    fig = go.Figure()
    fig.add_trace(go.Bar(y=['RSI'], x=[rsi_14d], orientation='h', marker_color=bar_color, marker_line_width=0, width=0.5, hoverinfo='none'))
    fig.add_shape(type="line", x0=50, y0=-0.5, x1=50, y1=0.5, line=dict(color="rgba(255, 255, 255, 0.3)", width=1))
    fig.add_shape(type="line", x0=35, y0=-0.5, x1=35, y1=0.5, line=dict(color="rgba(255, 255, 255, 0.3)", width=1, dash="dash"))
    fig.add_shape(type="line", x0=65, y0=-0.5, x1=65, y1=0.5, line=dict(color="rgba(255, 255, 255, 0.3)", width=1, dash="dash"))
    if has_hourly:
        fig.add_shape(type="line", x0=rsi_14h, y0=-0.5, x1=rsi_14h, y1=0.5, line=dict(color="white", width=3))
    fig.update_layout(xaxis=dict(range=[0, 100], showticklabels=False, showgrid=False, zeroline=False), yaxis=dict(showticklabels=False, showgrid=False, zeroline=False), showlegend=False, plot_bgcolor='rgba(68, 68, 68, 0.5)', paper_bgcolor='rgba(0,0,0,0)', height=40, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Bar shows 14-day trend; white marker shows 14-hour pressure; dashed lines at RSI 35 and 65.")

def calculate_absolute_z_score_and_trend(daily_history):
    # This function is retained without modification as it's separate from `calculate_volatility_adjusted_z_score`
    # and its internal slicing (`.iloc[-252:]`, `.iloc[-126:]`) is specific to its definition of
    # "absolute" Z-score and trend, not to be confused with the relative Z-score's calculation logic.
    if daily_history.empty or len(daily_history) < 252: return np.nan, "NEUTRAL"
    
    # Ensure prices are positive for log transform
    if (daily_history['Close'].iloc[-252:] <= 0).any():
        return np.nan, "NEUTRAL"

    prices_log = np.log(daily_history['Close'].iloc[-252:])
    x = np.arange(len(prices_log))
    
    # Check for constant prices
    if prices_log.std() < 1e-6: # Added check for constant prices_log
        return 0.0, "NEUTRAL"

    slope, _, r_value, p_value, _ = linregress(x, prices_log)
    
    # Check for valid linregress output
    if not np.isfinite(slope) or not np.isfinite(p_value) or not np.isfinite(r_value): # Added check for finite output
        return np.nan, "NEUTRAL"

    trend_status = "NEUTRAL"
    if p_value < 0.05 and abs(r_value) > 0.4: # Statistical and economic significance for trend
        if slope > 0.0005: trend_status = "UP-TREND" # Threshold for "up"
        elif slope < -0.0005: trend_status = "DOWN-TREND" # Threshold for "down"
    
    # Absolute Z-score calculation (last 126 days)
    prices = daily_history['Close'].iloc[-126:]
    if len(prices) < 126: return np.nan, trend_status # Not enough for this part
    
    # Check for constant prices in this window
    if prices.std() < 1e-6: # Added check for constant prices
        return 0.0, trend_status # If constant, Z-score is 0

    m_trend = prices.rolling(window=126, min_periods=63).median().iloc[-1]
    mad = np.median(np.abs(prices - m_trend))
    
    if pd.isna(m_trend) or pd.isna(mad) or mad == 0: return np.nan, trend_status
    
    absolute_z_score = (prices.iloc[-1] - m_trend) / (mad / 0.6745)
    
    return absolute_z_score, trend_status

def display_signal_sigma_checklist(stock_data, daily_history):
    st.subheader("Signal Sigma Checklist")
    def display_checklist_item(label, is_passed, help_text=""):
        col1, col2 = st.columns([0.1, 0.9])
        with col1: st.markdown("✅" if is_passed else "❌")
        with col2: st.markdown(f"**{label}**", help=help_text)

    # Ensure daily_history is passed correctly for calculation
    absolute_z_score, trend_status = calculate_absolute_z_score_and_trend(daily_history)
    relative_z_score = stock_data.get('Relative_Z_Score')
    best_factor = stock_data.get('Best_Factor', 'its benchmark') # Default for display
    
    # Ensure returns are numeric and not NaN before comparison
    return_6m = pd.to_numeric(stock_data.get('Return_126d'), errors='coerce') # Added explicit numeric conversion
    return_1y = pd.to_numeric(stock_data.get('Return_252d'), errors='coerce') # Added explicit numeric conversion
    f_score = pd.to_numeric(stock_data.get('Piotroski_F-Score'), errors='coerce') # Added explicit numeric conversion
    op_leverage = pd.to_numeric(stock_data.get('Operating_Leverage'), errors='coerce') # Added explicit numeric conversion
    rd_ratio = pd.to_numeric(stock_data.get('RD_to_Gross_Profit_2Y_Avg', 0), errors='coerce') # Added explicit numeric conversion

    st.markdown(f"**Current Trend Status: `{trend_status}`**")
    st.markdown("---")
    st.markdown("#### Primary Rule (Internal Trend Timing)")
    if trend_status == "UP-TREND":
        is_above_lower_channel = pd.notna(absolute_z_score) and absolute_z_score >= -1.0
        display_checklist_item("Price is Above Lower Channel (Absolute Z > -1)", is_above_lower_channel, f"Current Absolute Z-Score: {absolute_z_score:.2f}" if pd.notna(absolute_z_score) else "N/A") # Added N/A help
    elif trend_status == "DOWN-TREND":
        is_above_m_trend = pd.notna(absolute_z_score) and absolute_z_score >= 0.0
        display_checklist_item("Price is Recovering Above M-Trend (Absolute Z > 0)", is_above_m_trend, f"Current Absolute Z-Score: {absolute_z_score:.2f}" if pd.notna(absolute_z_score) else "N/A") # Added N/A help
    else: st.info("The stock is in a NEUTRAL trend. The primary timing rules do not apply.")
    st.markdown("---")
    st.markdown("#### Universal Screening Rules (Strength & Quality)")
    is_outperforming = pd.notna(relative_z_score) and relative_z_score > 0
    display_checklist_item("Outperforming Benchmark (Relative Z > 0)", is_outperforming, f"Relative Z-Score vs {best_factor}: {relative_z_score:.2f}" if pd.notna(relative_z_score) else "N/A") # Added N/A help
    positive_6m_return = pd.notna(return_6m) and return_6m > 0
    display_checklist_item("6-Month Return is Positive", positive_6m_return, f"Current 6M Return: {return_6m:.1f}%" if pd.notna(return_6m) else "N/A") # Added N/A help
    positive_1y_return = pd.notna(return_1y) and return_1y > 0
    display_checklist_item("1-Year Return is Positive", positive_1y_return, f"Current 1Y Return: {return_1y:.1f}%" if pd.notna(return_1y) else "N/A") # Added N/A help
    strong_f_score = pd.notna(f_score) and f_score >= 5
    display_checklist_item("Piotroski F-Score >= 5", strong_f_score, f"Current: {f_score:.0f}" if pd.notna(f_score) else "N/A") # Added N/A help
    good_op_leverage = pd.notna(op_leverage) and op_leverage >= 1
    display_checklist_item("Operating Leverage >= 1", good_op_leverage, f"Current: {op_leverage:.2f}" if pd.notna(op_leverage) else "N/A") # Added N/A help
    high_rd_investment = pd.notna(rd_ratio) and rd_ratio > 0.25
    display_checklist_item("R&D / Gross Profit > 25%", high_rd_investment, f"Current: {rd_ratio*100:.1f}%" if pd.notna(rd_ratio) else "N/A") # Added N/A help
def valuation_wizard(ticker_symbol, revenue_growth_rate, gross_margin_rate, op_ex_as_percent_of_sales, share_count_growth_rate, ev_to_ebitda_multiple, tax_rate):
    try:
        ticker = yf.Ticker(ticker_symbol)
        info = ticker.info
        financials = ticker.financials
        balance_sheet = ticker.balance_sheet
        cashflow = ticker.cashflow
        
        last_revenue = get_value(financials, ['Total Revenue', 'TotalRevenue']) # Used get_value for robustness
        last_ebitda = info.get('ebitda') or (get_value(financials, ['EBIT']) + get_value(cashflow, ['Depreciation And Amortization', 'Depreciation'])) # Used get_value
        last_interest_expense = get_value(financials, ['Interest Expense', 'InterestExpense']) # Used get_value
        
        current_shares = info.get('sharesOutstanding')
        current_eps = info.get('trailingEps')
        
        total_debt = get_value(balance_sheet, ['Total Debt', 'TotalDebt']) or info.get('totalDebt', 0) # Used get_value
        cash = get_value(balance_sheet, ['Cash And Cash Equivalents', 'CashAndCashEquivalents']) or info.get('totalCash', 0) # Used get_value
        
        net_debt = total_debt - cash
        
        # Robustness for essential base data
        if not all(pd.notna(v) and v > 0 for v in [last_revenue, current_shares, last_ebitda]): # Check for notna and >0
            return np.nan, np.nan, "Error: Could not retrieve essential base data (revenue, shares, EBITDA)."
        if pd.isna(current_eps): return np.nan, np.nan, "Error: Could not retrieve Current EPS."
        
        debt_to_ebitda = net_debt / last_ebitda if last_ebitda > 0 else float('inf')
        if debt_to_ebitda > 10.0: # High debt to EBITDA as unreliability flag
            return np.nan, np.nan, f"Valuation Unreliable: Debt to EBITDA ratio ({debt_to_ebitda:.1f}x) is excessively high (>10x)."
        
        y5_revenue = last_revenue * ((1 + revenue_growth_rate) ** 5)
        y5_ebitda = last_ebitda * ((1 + revenue_growth_rate) ** 5)
        
        # Ensure depreciation value is safely retrieved and check for 0 for growth
        depreciation_base = info.get('depreciation', 0)
        y5_depreciation = depreciation_base * ((1 + revenue_growth_rate)**5) if depreciation_base != 0 else 0 # Avoid 0 * growth
        y5_ebit = y5_ebitda - y5_depreciation # Improved y5_ebit calculation
        
        y5_enterprise_value = y5_ebitda * ev_to_ebitda_multiple
        
        # Ensure interest expense is handled for growth and net debt for cash growth
        y5_interest_expense = (last_interest_expense * ((1 + revenue_growth_rate / 4)**5)) if last_interest_expense != 0 else 0
        y5_cash = cash * ((1 + revenue_growth_rate / 4)**5) # Assuming cash grows with a fraction of revenue growth
        y5_total_debt = total_debt # Assuming debt is not paid down in the model
        y5_net_debt = y5_total_debt - y5_cash # Recalculated net debt
        
        y5_equity_value = y5_enterprise_value - y5_net_debt
        if y5_equity_value <= 0:
            return np.nan, np.nan, "Valuation Failed: Model predicts equity value will be zero or negative (debt exceeds enterprise value)."
        
        y5_shares = current_shares * ((1 + share_count_growth_rate) ** 5)
        price_target = y5_equity_value / y5_shares if y5_shares > 0 else np.nan
        
        if price_target is np.nan:
            return np.nan, np.nan, "Valuation Failed: Share count is zero or invalid for year 5."
            
        if current_eps <= 0:
            return price_target, np.nan, "Current EPS is non-positive; Implied 5Y EPS CAGR cannot be calculated."
        else:
            y5_ebt = y5_ebit - y5_interest_expense # Used y5_interest_expense
            y5_net_income = y5_ebt * (1 - tax_rate)
            y5_eps = y5_net_income / y5_shares if y5_shares > 0 else np.nan
            if pd.notna(y5_eps) and y5_eps > 0 and current_eps > 0: # Ensure both are positive
                 eps_cagr = (y5_eps / current_eps)**(1/5) - 1
                 return price_target, eps_cagr, "Calculation successful."
            else:
                 return price_target, np.nan, "Model predicts negative or invalid EPS in Year 5."
    except Exception as e:
        return np.nan, np.nan, f"An error occurred during valuation: {e}" # More specific error message

def display_valuation_wizard(ticker_symbol):
    st.subheader("Valuation Wizard (5-Year Forecast)")
    try:
        ticker = yf.Ticker(ticker_symbol)
        history = ticker.history(period="3y", auto_adjust=True, interval="1d").tz_localize(None) # Added auto_adjust, interval, tz_localize
        financials = ticker.financials
        info = ticker.info

        # Corrected code to address the warning
        # Ensure 'Total Revenue' exists before calling pct_change or iloc
        total_revenue_series = financials.loc['Total Revenue'] if 'Total Revenue' in financials.index else pd.Series()
        
        rev_g = (total_revenue_series.pct_change(periods=-1, fill_method=None).mean()) * 100 if not total_revenue_series.empty else 5.0 # FIX: fill_method=None
        
        gross_profit_val = financials.loc['Gross Profit'].iloc[0] if 'Gross Profit' in financials.index else 0
        total_revenue_val = financials.loc['Total Revenue'].iloc[0] if 'Total Revenue' in financials.index else 0
        gm = (gross_profit_val / total_revenue_val) * 100 if total_revenue_val > 0 else 50.0
        
        op_inc = financials.loc['Operating Income'].iloc[0] if 'Operating Income' in financials.index else 0
        rev = financials.loc['Total Revenue'].iloc[0] if 'Total Revenue' in financials.index else 0
        opex_r = ((rev - op_inc) / rev) * 100 if rev > 0 else 30.0
        
        hist_ev_ebitda = info.get('enterpriseToEbitda', 15)
    except Exception as e:
        st.warning(f"Could not fetch historical data for context in Valuation Wizard: {e}.") # Specific error message
        rev_g, gm, opex_r, hist_ev_ebitda = 5.0, 50.0, 30.0, 15.0

    with st.expander("Step 1: Set Your Fundamental Assumptions", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            # Ensure float conversion and default values are robust
            rev_growth = st.slider("5Y Revenue Growth Rate (%)", -10.0, 40.0, round(float(rev_g or 5.0), 1), 0.5, key=f"rev_{ticker_symbol}")
            gross_margin = st.slider("5Y Gross Profit Margin (%)", 0.0, 100.0, round(float(gm or 50.0), 1), 0.5, key=f"gm_{ticker_symbol}")
            op_ex_ratio = st.slider("Operating Expenses as % of Sales", 0.0, 100.0, round(float(opex_r or 30.0), 1), 0.5, key=f"opex_{ticker_symbol}")
        with col2:
            ev_ebitda = st.slider("Terminal EV/EBITDA Multiple", 5.0, 40.0, round(float(hist_ev_ebitda or 15.0), 1), 0.5, key=f"ev_{ticker_symbol}")
            shares_growth = st.slider("Annual Share Count Growth (%)", -5.0, 5.0, -1.0, 0.1, key=f"shares_{ticker_symbol}")
            tax_rate_input = st.slider("Effective Tax Rate (%)", 15.0, 35.0, 21.0, 0.5, key=f"tax_{ticker_symbol}")

    if st.button("Calculate Fundamental Price Target", type="primary", key=f"calc_{ticker_symbol}"):
        with st.spinner("Running model..."):
            price_target, eps_cagr, commentary = valuation_wizard(ticker_symbol, rev_growth/100.0, gross_margin/100.0, op_ex_ratio/100.0, shares_growth/100.0, ev_ebitda, tax_rate_input/100.0)
        st.subheader("Model Results")
        if price_target and np.isfinite(price_target):
            current_price = history['Close'].iloc[-1]
            upside_pct = ((price_target - current_price) / current_price) * 100 if current_price > 0 else 0
            res_col1, res_col2, res_col3 = st.columns(3)
            res_col1.metric("Fundamental Price Target (5Y)", f"${price_target:,.2f}")
            res_col2.metric("Potential Upside", f"{upside_pct:.1f}%", delta=f"{upside_pct:.1f}%" if abs(upside_pct) > 0.1 else None)
            if eps_cagr and np.isfinite(eps_cagr):
                res_col3.metric("Implied 5Y EPS Growth (CAGR)", f"{eps_cagr:.2%}")
            else:
                res_col3.info(commentary)
        else:
            st.error(f"Valuation Failed. Reason: {commentary}")
# --- NEW FUNCTION: calculate_idio_variance_single_stock(...) ---
# --- NEW FUNCTION: calculate_idio_variance_single_stock(...) ---
# --- NEW FUNCTION: calculate_idio_variance_single_stock(...) ---
# --- NEW FUNCTION: calculate_idio_variance_single_stock(...) ---
def calculate_idio_variance_single_stock(returns_dict, benchmark_returns, common_window=252):
    """
    Calculates the average annualized idiosyncratic variance for single stocks in the universe.
    This is IVar_n=1 from the formulas.
    
    Args:
        returns_dict (dict): Dictionary where keys are tickers and values are pd.Series of log returns.
        benchmark_returns (pd.Series): Log returns of the benchmark (e.g., SPY).
        common_window (int): The lookback window for alignment and regression.

    Returns:
        float: Average annualized idiosyncratic variance across the universe, or np.nan.
    """
    idio_variances = []
    
    # Ensure benchmark_returns are valid and not empty
    if benchmark_returns.empty or benchmark_returns.isnull().all():
        logging.warning("Benchmark returns are empty or all NaN for idiosyncratic variance calculation. Skipping.")
        return np.nan

    # Get the index of the benchmark returns directly (should be DatetimeIndex from prior processing)
    benchmark_idx = benchmark_returns.index
    
    for ticker, stock_returns in returns_dict.items():
        # Ensure stock_returns are valid and not empty for the current ticker
        if stock_returns.empty or stock_returns.isnull().all() or len(stock_returns.dropna()) < common_window:
            logging.debug(f"Skipping {ticker}: Insufficient data for common_window ({len(stock_returns.dropna())} < {common_window}).")
            continue

        # Get the index of the stock returns directly (should be DatetimeIndex from prior processing)
        stock_idx = stock_returns.index

        # Find the intersection of indices
        intersected_idx = stock_idx.intersection(benchmark_idx)
        
        if intersected_idx.empty: # If no overlap, skip
            logging.debug(f"Skipping {ticker}: No common dates with benchmark after intersection.")
            continue
            
        # Ensure intersected_idx is sorted. Intersection usually returns sorted, but explicit sort can't hurt.
        if not intersected_idx.is_monotonic_increasing:
            intersected_idx = intersected_idx.sort_values()

        window_val = int(common_window) # Ensure window_val is integer

        # --- REPLACING .tail() WITH DIRECT SLICING AND ADDING DEBUG LOGGING ---
        logging.info(f"DEBUG: Before slicing for {ticker}. intersected_idx type: {type(intersected_idx)}. Length: {len(intersected_idx)}. Window_val: {window_val}. First 5: {intersected_idx[:5]}, Last 5: {intersected_idx[-5:]}")
        
        # Use slicing instead of .tail() - this is functionally equivalent for positive window_val
        # and more robust against potential obscure Pandas Index bugs.
        common_idx = intersected_idx[-window_val:] 

        logging.info(f"DEBUG: After slicing for {ticker}. common_idx type: {type(common_idx)}. Length: {len(common_idx)}. First 5: {common_idx[:5]}, Last 5: {common_idx[-5:]}")

        # Ensure common_idx has enough points for stable regression *after* taking the tail
        if len(common_idx) < 30: 
            logging.debug(f"Skipping {ticker}: Not enough common data points ({len(common_idx)}) after slicing for regression (min 30).")
            continue

        aligned_stock_returns = stock_returns.loc[common_idx]
        aligned_benchmark_returns = benchmark_returns.loc[common_idx].values.reshape(-1, 1)

        # Additional check for variance before regression
        if aligned_benchmark_returns.std() < 1e-6: # If benchmark returns are constant/zero
            logging.debug(f"Skipping {ticker}: Benchmark returns are constant for common_idx. Cannot regress.")
            # If benchmark is constant, residual variance is just stock's variance
            if aligned_stock_returns.std() > 1e-6:
                idio_variances.append(aligned_stock_returns.var() * 252) 
            continue

        try:
            model = LinearRegression().fit(aligned_benchmark_returns, aligned_stock_returns)
            residuals = aligned_stock_returns - model.predict(aligned_benchmark_returns)
            if np.isfinite(np.var(residuals)): # Ensure the calculated variance is finite
                idio_variances.append(np.var(residuals) * 252) # Annualize
            else:
                logging.warning(f"Idiosyncratic variance for {ticker} is non-finite after regression. Skipping.")
        except Exception as e:
            logging.warning(f"Failed to calculate idiosyncratic variance for {ticker} due to regression error: {e}. Skipping.")
            continue

    if idio_variances:
        return np.mean(idio_variances) # Return average IVar_n=1 across the universe
    logging.warning("No valid idiosyncratic variances calculated for any ticker in the universe. Returning NaN.")
    return np.nan
# --- NEW FUNCTION: calculate_terminal_wealth_metrics(...) ---
def calculate_terminal_wealth_metrics(
    portfolio_sharpe, benchmark_sharpe,
    port_idio_var_n1_avg, num_port_stocks,
    comparison_target_vol=0.20,
    benchmark_idio_var_n1_avg=None, num_bm_stocks=500,
    leverage_f=1.0, time_horizon_years=5, risk_free_rate=0.04
):
    """
    Calculates Terminal Wealth Ratio (TWR) and Probability of Losing (P(TP < TB))
    based on the provided formulas.

    Args:
        portfolio_sharpe (float): Sharpe Ratio of the portfolio.
        benchmark_sharpe (float): Sharpe Ratio of the benchmark.
        port_idio_var_n1_avg (float): Average annualized idiosyncratic variance of a single stock in the portfolio's universe.
        num_port_stocks (int): Number of stocks in the portfolio.
        comparison_target_vol (float, optional): The annualized volatility level at which both portfolios are compared for Sharpe-driven growth differences. Defaults to 0.15 (15%).
        benchmark_idio_var_n1_avg (float, optional): Average annualized idiosyncratic variance of a single stock in the benchmark's universe.
                                                     Defaults to port_idio_var_n1_avg if not provided.
        num_bm_stocks (int, optional): Number of stocks in the benchmark. Defaults to 500.
        leverage_f (float, optional): Effective leverage multiplier. Defaults to 1.0.
        time_horizon_years (int, optional): Time horizon in years. Defaults to 5.
        risk_free_rate (float, optional): Annualized risk-free rate. Defaults to 0.04.

    Returns:
        tuple: (twr, prob_losing) or (np.nan, np.nan) if inputs are invalid.
    """
    # --- Robustly convert all inputs to float/int and handle None/NaN explicitly ---
    p_sharpe = float(portfolio_sharpe) if pd.notna(portfolio_sharpe) else np.nan
    bm_sharpe = float(benchmark_sharpe) if pd.notna(benchmark_sharpe) else np.nan
    p_idio_var_n1_avg = float(port_idio_var_n1_avg) if pd.notna(port_idio_var_n1_avg) else np.nan
    n_p = int(num_port_stocks) if pd.notna(num_port_stocks) else 0 # num_port_stocks can be 0, but must be int
    comp_target_vol = float(comparison_target_vol) if pd.notna(comparison_target_vol) else np.nan
    bm_idio_var_n1_avg_final = float(benchmark_idio_var_n1_avg) if pd.notna(benchmark_idio_var_n1_avg) else p_idio_var_n1_avg
    n_bm = int(num_bm_stocks) if pd.notna(num_bm_stocks) else 500 # num_bm_stocks can be 0 or small, use 500 as safe default
    lev_f = float(leverage_f) if pd.notna(leverage_f) else np.nan
    time_h_years = int(time_horizon_years) if pd.notna(time_horizon_years) else np.nan
    rf_rate = float(risk_free_rate) if pd.notna(risk_free_rate) else np.nan

    # --- Primary Validation: Check for essential numeric inputs ---
    if not all(np.isfinite([p_sharpe, bm_sharpe, p_idio_var_n1_avg, comp_target_vol, lev_f, time_h_years])):
        logging.warning("TWR/Prob Losing: Essential numeric inputs are non-finite after conversion. Returning NaN.")
        return np.nan, np.nan
    if n_p == 0:
        logging.warning("TWR/Prob Losing: Number of portfolio stocks is zero. Returning NaN.")
        return np.nan, np.nan
    if n_bm == 0: # Avoid division by zero for benchmark stocks
        logging.warning("TWR/Prob Losing: Number of benchmark stocks is zero. Using default of 500 for calculation stability.")
        n_bm = 500
    
    # Calculate idiosyncratic variance drag difference term
    # IVar_p = (1/nP - 1/nBM) * IVar_n=1
    # Ensure n_p and n_bm are not 0 before division
    idio_variance_difference_term_unlevered = (1/n_p - 1/n_bm) * p_idio_var_n1_avg 
    
    # --- TWR Calculation ---
    # Component 1: Difference in growth rate from Sharpe Ratios at a common target volatility
    sharpe_driven_growth_diff_annual = comp_target_vol * (p_sharpe - bm_sharpe) * lev_f 
    
    # Component 2: Geometric drag difference from idiosyncratic variance
    diversification_drag_diff_term_annual = 0.5 * idio_variance_difference_term_unlevered * (lev_f**2)
    
    # Total annualized geometric growth rate difference (gp - gb)
    total_geometric_growth_diff_annual = sharpe_driven_growth_diff_annual - diversification_drag_diff_term_annual
    
    # Terminal Wealth Ratio (TWR)
    twr = np.exp(total_geometric_growth_diff_annual * time_h_years)

    # --- Probability of Losing Calculation ---
    # Prob(TW_P < TW_BM) = Φ( (1/sqrt(2)) * sqrt((1/nP - 1/nBM) * IVar_n=1 * f^2 * t) )
    prob_losing_var_term = idio_variance_difference_term_unlevered * (lev_f**2) * time_h_years
    
    if prob_losing_var_term <= 0:
        # If the diversification difference term is non-positive, it implies a diversification advantage or no penalty.
        # This means the portfolio is less likely to lose due to this specific component.
        prob_losing_z_score = -5.0 # A very low Z-score implying near-zero probability
    else:
        prob_losing_z_score = np.sqrt(prob_losing_var_term) / np.sqrt(2) 
    
    # Ensure norm is imported from scipy.stats
    prob_losing = norm.cdf(prob_losing_z_score)

    return twr, prob_losing
def get_correlated_stocks(selected_ticker, returns_dict, results_df, correlation_threshold=0.40):
    """
    Finds other tickers correlated with the selected ticker. 
    Guarantees the existence of 'Pairs_Score' to prevent KeyErrors.
    """
    # 1. Basic Safety Check
    if selected_ticker not in returns_dict or len(returns_dict) < 2:
        return pd.DataFrame(columns=['Correlation', 'Pairs_Score', 'Relative_Z_Score', 'PE_Ratio', 'Return_63d'])

    try:
        all_returns_df = pd.concat(returns_dict, axis=1)
        recent_returns = all_returns_df.tail(90).fillna(0.0)
        
        if selected_ticker not in recent_returns.columns:
            return pd.DataFrame(columns=['Correlation', 'Pairs_Score'])

        correlations_to_selected = recent_returns.corr()[selected_ticker].drop(selected_ticker, errors='ignore')
        
        # Filter by threshold if provided
        if correlation_threshold is not None:
            corr_df = correlations_to_selected[correlations_to_selected.abs() >= correlation_threshold].to_frame()
        else:
            corr_df = correlations_to_selected.to_frame()

        if corr_df.empty:
            return pd.DataFrame(columns=['Correlation', 'Pairs_Score'])

        corr_df = corr_df.rename(columns={selected_ticker: 'Correlation'})
        
        # --- CRITICAL FIX: Initialize columns so they ALWAYS exist ---
        corr_df['Pairs_Score'] = np.nan
        corr_df['Z_Score_Divergence'] = np.nan

        # 2. Enrich with additional data
        required_cols = ['Ticker', 'Relative_Z_Score', 'PE_Ratio', 'Return_63d']
        if all(col in results_df.columns for col in required_cols):
            additional_info = results_df[required_cols].set_index('Ticker')
            corr_df = corr_df.join(additional_info, how='left')

        # 3. Calculate Pairs Trade Score
        selected_stock_data = results_df[results_df['Ticker'] == selected_ticker].set_index('Ticker')
        
        if not selected_stock_data.empty and 'Relative_Z_Score' in selected_stock_data.columns:
            selected_stock_z = selected_stock_data.loc[selected_ticker, 'Relative_Z_Score']
            
            # Ensure Relative_Z_Score is present in the joined dataframe
            if 'Relative_Z_Score' in corr_df.columns:
                corr_df['Z_Score_Divergence'] = (corr_df['Relative_Z_Score'] - selected_stock_z).abs()
                corr_df['Pairs_Score'] = corr_df['Correlation'].abs() * corr_df['Z_Score_Divergence']

        return corr_df

    except Exception as e:
        logging.error(f"Error in get_correlated_stocks: {e}")
        return pd.DataFrame(columns=['Correlation', 'Pairs_Score'])
def calculate_covariance_matrix(tickers, returns_dict, window=90):
    """
    Sophisticated Covariance Estimation:
    - Lookback: 90 days (3 months)
    - Scale: 252 days (Annualized)
    """
    n = len(tickers)
    if n == 0 or not returns_dict:
        return pd.DataFrame(), pd.DataFrame()

    # 1. Align and Filter Data (using the 90-day window)
    simple_rets = {t: np.expm1(returns_dict[t]) for t in tickers if t in returns_dict}
    # .tail(window) correctly grabs only the last 3 months
    returns_df = pd.DataFrame(simple_rets).tail(window).dropna(axis=1, how='all').fillna(0)
    
    valid_tickers = returns_df.columns.tolist()
    if len(valid_tickers) < 2:
        identity = pd.DataFrame(np.eye(n), index=tickers, columns=tickers)
        return identity, identity

    cov_matrix = _oas_covariance(returns_df, annualize=252)
    cov_denoised, evals_denoised = _spectral_denoise(
        cov_matrix, len(returns_df), len(valid_tickers)
    )

    # 4. Final cleanup
    cov_final = pd.DataFrame(np.eye(n) * np.mean(evals_denoised), index=tickers, columns=tickers)
    cov_final.loc[valid_tickers, valid_tickers] = cov_denoised
    
    vols = np.sqrt(np.diag(cov_final.values))
    vols[vols < 1e-8] = 1.0
    corr_matrix = cov_final.values / np.outer(vols, vols)
    corr_final = pd.DataFrame(corr_matrix, index=tickers, columns=tickers)

    return corr_final, cov_final
@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=2, min=5, max=90),
    retry=retry_if_exception(_yf_retryable),
    reraise=True,
)
def safe_fetch_history(ticker_symbol):
    _yf_throttle()
    ticker_obj = yf.Ticker(ticker_symbol)
    df = ticker_obj.history(
        period="3y",
        auto_adjust=True,
        interval="1d"
    ).tz_localize(None)
    return df

def display_stock_dashboard(ticker_symbol, results_df, returns_dict, etf_histories):
    """
    Orchestrator function to display the entire individual stock dashboard.
    Robustly handles Peer Analysis and Sorting to prevent KeyErrors and
    handles upstream data errors gracefully.
    """
    st.header(f"🔬 Detailed Dashboard for {ticker_symbol}")

    # 1. Prefer cached log returns from the main run (no extra Yahoo call)
    daily_history = history_from_log_returns(ticker_symbol, returns_dict)
    if daily_history.empty:
        try:
            daily_history = safe_fetch_history(ticker_symbol)
        except Exception as e:
            if _is_yf_rate_limit_error(e):
                st.error(
                    "Yahoo Finance rate limit. Wait a few minutes, reduce **Max tickers per run**, "
                    "or click **Clear Cache & Re-run**."
                )
            else:
                st.error(f"Error fetching data for dashboard: {e}")
            return

    if daily_history.empty:
        st.warning("Could not load price history for this ticker.")
        return

    # 2. Pull processed fundamental/quant data from the results universe
    try:
        stock_data_row = results_df[results_df["Ticker"] == ticker_symbol]
        if stock_data_row.empty:
            st.error(f"Stock data for {ticker_symbol} not found in processed results.")
            return
        stock_data = stock_data_row.iloc[0].to_dict()
    except Exception as e:
        st.error(f"Error accessing processed stock data: {e}")
        return

    # 3. Timing and Quality Checklist
    if "display_signal_sigma_checklist" in globals():
        display_signal_sigma_checklist(stock_data, daily_history)
        st.divider()

    # 4. Layout: Left Column (Technicals) | Right Column (Peer Analysis)
    col1, col2 = st.columns([1.2, 0.8])

    # ----- LEFT: Technicals -----
    with col1:
        # Gauges and Technical Indicators
        display_ma_deviation(daily_history)

        c1_tech, c2_tech, c3_tech = st.columns(3)
        with c1_tech:
            std_dev_reg, trend_str = get_regression_metrics(daily_history)
            st.metric("Std Dev From Trend", f"{std_dev_reg:.4f}")
        with c2_tech:
            st.metric("Medium-Term Trend", trend_str)
        with c3_tech:
            hurst_val = stock_data.get("Hurst_Exponent")
            if pd.notna(hurst_val):
                if hurst_val > 0.55:
                    hurst_label = "Trending"
                elif hurst_val < 0.45:
                    hurst_label = "Mean-Reverting"
                else:
                    hurst_label = "Random"
                st.metric(
                    "Hurst Exponent",
                    f"{hurst_val:.3f}",
                    delta=hurst_label,
                    delta_color="off",
                )
            else:
                st.metric("Hurst Exponent", "N/A")

        st.subheader("Daily Risk Range (ATR-based)")
        risk_low, risk_high, last_p, pct_chg = get_daily_risk_range(daily_history)
        if pd.notna(risk_low):
            c1_atr, c2_atr, c3_atr = st.columns(3)
            c1_atr.metric("ATR Low", f"${risk_low:,.2f}")
            c2_atr.metric("Last", f"${last_p:,.2f}", f"{pct_chg:.2f}%")
            c3_atr.metric("ATR High", f"${risk_high:,.2f}")
        else:
            st.info("Insufficient data for ATR risk range.")

        display_momentum_bar(ticker_symbol, daily_history)

    # ----- RIGHT: Peer Analysis -----
    with col2:
        st.subheader("Actionable Peer Analysis (90d)")

        sort_by = st.radio(
            "Sort Peers By:",
            ("Pairs Score (Best Opportunities)", "Correlation (Truest Peers)"),
            horizontal=True,
            label_visibility="collapsed",
        )

        # Determine peer search mode
        if sort_by == "Pairs Score (Best Opportunities)":
            # Search whole market (threshold=None) for divergence opportunities
            correlated_stocks_df = get_correlated_stocks(
                ticker_symbol,
                returns_dict,
                results_df,
                correlation_threshold=None,
            )
            sort_key = "Pairs_Score"
        else:
            # Search for high-correlation (threshold=0.6) peers
            correlated_stocks_df = get_correlated_stocks(
                ticker_symbol,
                returns_dict,
                results_df,
                correlation_threshold=0.6,
            )
            sort_key = "Correlation"

        # --- SAFETY CHECK: Prevent KeyError 'Pairs_Score' ---
        if not correlated_stocks_df.empty and sort_key in correlated_stocks_df.columns:
            # Only sort if there are non-NaN values
            if correlated_stocks_df[sort_key].notna().any():
                final_df = correlated_stocks_df.sort_values(
                    sort_key, ascending=False
                ).head(15)
            else:
                final_df = correlated_stocks_df.head(15)

            display_cols = [
                "Correlation",
                "Relative_Z_Score",
                "PE_Ratio",
                "Return_63d",
                "Pairs_Score",
            ]
            # Filter display_cols to only those that exist in final_df
            valid_display_cols = [c for c in display_cols if c in final_df.columns]

            st.dataframe(
                final_df[valid_display_cols],
                use_container_width=True,
                column_config={
                    "Correlation": st.column_config.NumberColumn(format="%.2f"),
                    "Relative_Z_Score": st.column_config.NumberColumn(
                        "Z-Score", format="%.2f"
                    ),
                    "PE_Ratio": st.column_config.NumberColumn("P/E", format="%.1f"),
                    "Return_63d": st.column_config.NumberColumn(
                        "3M Ret", format="%.1f%%"
                    ),
                    "Pairs_Score": st.column_config.ProgressColumn(
                        "Pairs Score",
                        help=(
                            "Correlation * |Z-Score Divergence|. "
                            "Higher suggests a mean-reversion pairs trade opportunity."
                        ),
                        format="%.2f",
                        min_value=0,
                        max_value=(
                            max(final_df["Pairs_Score"].dropna().max(), 3)
                            if not final_df["Pairs_Score"].dropna().empty
                            else 3
                        ),
                    ),
                },
            )
        else:
            st.info("No significant peers or opportunities found for this ticker.")

# --- NEW FUNCTION: apply_regime_weights(...) ---
################################################################################
# SECTION 2: MAIN APPLICATION LOGIC (CORRECTED)
def main():
    st.title("Quantitative Portfolio Analysis")
    st.sidebar.header("Controls")
    if st.sidebar.button("Clear Cache & Re-run All", type="primary"):
        st.cache_data.clear()
        st.rerun()

    # --- 1. UI Controls ---
    st.sidebar.subheader("Portfolio Construction")
    weighting_method_ui = st.sidebar.selectbox(
        "Portfolio Weighting Method",
        ["Equal Weight", "Inverse Volatility", "Log Log Sharpe Optimized"]
    )
    corr_window = st.sidebar.slider("Correlation Window (days)", 30, 252, 90, 30)
    
    st.sidebar.subheader("🛡️ Portfolio Hedging")
    hedge_risks = st.sidebar.multiselect(
        "Select Risks to Hedge", options=etf_list, default=['SPY', 'QQQ']
    )
    target_net_exposure_ui = st.sidebar.slider(
        "Target Net Exposure (%)", -100.0, 100.0, 0.0, 5.0,
        help="Set your desired final market exposure. 0% is market-neutral."
    ) / 100.0
    lambda_uncertainty_ui = st.sidebar.slider(
        "Hedging Conservatism (Lambda)", 0.1, 5.0, 0.5, 0.1
    )

    st.sidebar.subheader("Data universe")
    use_full_universe = st.sidebar.checkbox(
        "Process full ticker list (slow — high rate-limit risk)", value=False
    )
    universe_cap = st.sidebar.slider("Max tickers per run", 20, 400, 60, 10)
    tickers_to_process = sorted(set(tickers))
    if not use_full_universe:
        tickers_to_process = tickers_to_process[:universe_cap]
    st.sidebar.caption(
        f"Running {len(tickers_to_process)} tickers. If Yahoo rate-limits, wait a few minutes, "
        "lower the cap, or click Clear Cache & Re-run."
    )

    # --- 2. Data Fetching and Initial Processing ---
    with st.spinner("Fetching histories and processing universe..."):
        etf_histories = fetch_all_etf_histories(etf_list)
        macro_data = fetch_macro_data(end_date=_analysis_end_datetime())
        results_df, failed_tickers, returns_dict = process_tickers(
            tickers_to_process, etf_histories, sector_etf_map
        )

    if results_df.empty:
        st.error("Fatal Error: No tickers could be processed.")
        st.stop()

    # NEW: apply factor weights on z-scored factors
    results_df = apply_weighted_score(results_df, default_weights)

    # --- 3. Data Cleaning & Advanced Signals ---
    with st.spinner("Applying Winsorization and Generating Advanced Signals..."):
        # Winsorize log returns for signal stability
        winsorized_returns_dict = winsorize_returns(
            returns_dict, lookback_T=126, d_max=7.0
        )
        
        # Calculate Carry (Yields)
        results_df = calculate_relative_carry(results_df)
        
        # Calculate Cross-Sectional Mean Reversion
        if winsorized_returns_dict:
            normalized_prices = get_all_prices_and_vols(
                list(winsorized_returns_dict.keys()),
                winsorized_returns_dict
            )
            results_df = calculate_cs_mean_reversion(results_df, normalized_prices)
        else:
            results_df["CS_Mean_Reversion"] = 0.0
    # --- 4. EXECUTE SOPHISTICATED FACTOR ANALYSIS (The Brain) ---
    st.sidebar.subheader("Factor Weighting")
    with st.spinner("Executing Sophisticated Factor Analysis..."):
        all_possible_metrics = list(default_weights.keys())
        
        # Call the Sophisticated engine (OAS + Bayesian Shrinkage)
        auto_weights, rationale_df, horizon_details = run_factor_stability_analysis(
            results_df, all_possible_metrics, REVERSE_METRIC_NAME_MAP
        )
        
        if not rationale_df.empty:
            # Map signal direction for UI
            rationale_df['Signal Direction'] = np.where(rationale_df['avg_ic'] >= 0, 'Positive ✅', 'Inverted 🔄')
            try:
                # Rank factors by Alpha Quality (Information Ratio of the IC)
                rationale_df['Alpha Quality'] = pd.qcut(rationale_df['ic_ir'].abs(), 3, labels=["Bronze", "Silver", "Gold"])
            except:
                rationale_df['Alpha Quality'] = "Gold"
                
            active_weights = auto_weights
            active_rationale = rationale_df
        else:
            active_weights = default_weights
            active_rationale = pd.DataFrame()

    # --- 5. SIDEBAR RATIONALE DISPLAY (Fixed KeyErrors) ---
    if not active_rationale.empty:
        with st.sidebar.expander("View Factor Model Rationale", expanded=True):
            try:
                # Columns produced by the Sophisticated Engine
                display_cols = ['ic_ir', 'consistency', 'Signal Direction', 'Alpha Quality']
                display_df = active_rationale[display_cols].copy()
                display_df.columns = ['Alpha Sharpe', 'Stability', 'Direction', 'Tier']
                display_df['Weight %'] = active_rationale['Final_Weight']
                
                st.dataframe(
                    display_df.loc[display_df['Weight %'] > 0.1].sort_values('Weight %', ascending=False).style.format({
                        'Alpha Sharpe': '{:.2f}',
                        'Stability': '{:.1%}',
                        'Weight %': '{:.1f}%'
                    }),
                    use_container_width=True
                )
            except KeyError as e:
                st.error(f"UI Column Error: Missing {e}")

    # --- 6. ALPHA SCORING (same Final_Weight table as factor rationale UI) ---
    results_df = apply_alpha_score_to_results_df(
        results_df,
        active_rationale,
        static_weights=default_weights if active_rationale.empty else None,
    )
    
    # Filter for the top 15 candidates
    top_15_df = results_df.sort_values('Score', ascending=False).head(15).copy()
    top_15_tickers = top_15_df['Ticker'].tolist()

    # --- 7. SOPHISTICATED PORTFOLIO CONSTRUCTION (Denoised Matrix) ---
    st.header("📈 Portfolio Overview & Hedging")
    if not top_15_tickers:
        st.warning("The strategy yielded no investable tickers."); st.stop()

    # Convert log returns back to simple returns for variance/covariance calculations
    simple_rets_dict = {t: np.expm1(rets) for t, rets in winsorized_returns_dict.items()}
    portfolio_returns_df = pd.DataFrame(simple_rets_dict).reindex(columns=top_15_tickers).dropna(how='all')

    # Apply Sophisticated Denoised Covariance Matrix (OAS + Spectral Denoising)
    _, cov_matrix = calculate_covariance_matrix(top_15_tickers, winsorized_returns_dict, window=corr_window)
    
    method_map = {"Equal Weight": "equal", "Inverse Volatility": "inv_vol", "Log Log Sharpe Optimized": "log_log_sharpe"}
    p_weights = calculate_weights(portfolio_returns_df, method=method_map.get(weighting_method_ui), cov_matrix=cov_matrix)
    
    if p_weights.empty:
        st.error("Weight optimization failed."); st.stop()

    weights_df = p_weights.reset_index()
    weights_df.columns = ['Ticker', 'Weight']
    weights_df = pd.merge(weights_df, top_15_df[['Ticker', 'Name', 'Sector']], on='Ticker', how='left')
    st.dataframe(weights_df[['Ticker', 'Name', 'Weight']].sort_values("Weight", ascending=False), use_container_width=True)

    # --- 8. SCALED ROBUST HEDGING ---
    hedge_weights = pd.Series(dtype=float)
    if hedge_risks and not portfolio_returns_df.empty:
        with st.spinner(f"Calculating robust hedge for {', '.join(hedge_risks)}..."):
            hedge_rets_dict = {
                etf: etf_histories[etf]['Close'].pct_change(fill_method=None).dropna() 
                for etf in hedge_risks if etf in etf_histories and not etf_histories[etf].empty
            }
            if hedge_rets_dict:
                hedge_rets_df = pd.DataFrame(hedge_rets_dict)
                common_idx = portfolio_returns_df.index.intersection(hedge_rets_df.index)
                
                if len(common_idx) > 30:
                    aligned_p_rets = (portfolio_returns_df.loc[common_idx] * p_weights).sum(axis=1)
                    aligned_hedge_rets = hedge_rets_df.loc[common_idx]
                    
                    # Call robust hedge weights
                    raw_hedge_weights = calculate_robust_hedge_weights(
                        aligned_p_rets.to_frame('Portfolio'), 
                        aligned_hedge_rets, 
                        lambda_uncertainty=lambda_uncertainty_ui
                    )
                    
                    # Scaling for target exposure: Net = Long + (HedgeSum * Scale)
                    long_exposure = 1.0
                    raw_hedge_sum = raw_hedge_weights.sum()
                    if abs(raw_hedge_sum) > 1e-5:
                        k_scale = (target_net_exposure_ui - long_exposure) / raw_hedge_sum
                        hedge_weights = raw_hedge_weights * k_scale
                    else:
                        hedge_weights = raw_hedge_weights

    if not hedge_weights.empty:
        st.subheader("Final Hedging Allocation")
        h_disp = hedge_weights.reset_index()
        h_disp.columns = ['Instrument', 'Weight']
        st.dataframe(h_disp[abs(h_disp['Weight']) > 1e-4].style.format({'Weight': '{:.2%}'}), use_container_width=True)
        
        c1, c2, c3 = st.columns(3)
        c1.metric("Long Exposure", "100.0%")
        c2.metric("Short Exposure (Hedge)", f"{abs(min(0, hedge_weights.sum())):.1%}")
        c3.metric("Net Exposure", f"{(1.0 + hedge_weights.sum()):.1%}")

    st.divider()

    # --- 9. QUANTITATIVE RISK & PERFORMANCE DASHBOARD ---
    spy_simple = etf_histories['SPY']['Close'].pct_change(fill_method=None).dropna()
    common_stats_idx = portfolio_returns_df.index.intersection(spy_simple.index)
    
    if not common_stats_idx.empty:
        p_rets = (portfolio_returns_df.loc[common_stats_idx] * p_weights).sum(axis=1)
        ic_val, ir_val = calculate_information_metrics(p_rets.shift(1), p_rets, spy_simple.loc[common_stats_idx])
        malv_val, _ = calculate_mahalanobis_metrics(portfolio_returns_df.loc[common_stats_idx], cov_matrix)
        
        # Benchmarking for TWR
        bench_stats = get_benchmark_metrics()
        avg_idio = calculate_idio_variance_single_stock(winsorized_returns_dict, np.log1p(spy_simple))
        
        st.subheader("🔬 Quantitative Strategy Dashboard")
        col1, col2, col3 = st.columns(3)
        col1.metric("Matrix Quality (MALV)", f"{malv_val:.4f}", help="Fixed by Spectral Denoising. Target > 0.05")
        col2.metric("Information Coefficient (IC)", f"{ic_val:.4f}")
        col3.metric("Information Ratio (IR)", f"{ir_val:.4f}")

        # TWR Wealth Projection
        if pd.notna(ir_val) and pd.notna(avg_idio):
            twr_val, prob_loss = calculate_terminal_wealth_metrics(
                portfolio_sharpe=ir_val,
                benchmark_sharpe=bench_stats.get('Sharpe Ratio', 0.5),
                port_idio_var_n1_avg=avg_idio,
                num_port_stocks=len(top_15_tickers),
                leverage_f=(1.0 + hedge_weights.sum())
            )
            st.write(f"**Expected Terminal Wealth (5Y):** {twr_val:.2f}x | **Prob. Underperforming:** {prob_loss:.1%}")

    # --- 10. FIVE-TAB INTERFACE ---
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "🔬 Stock Dashboard", 
        "🛄 Factor Analysis", 
        "🔥 Financial Turbulence", 
        "📜 Theoretical Background", 
        "📄 Full Data Table"
    ])

    with tab1:
        ticker_list = sorted(results_df['Ticker'].unique().tolist())
        sel_ticker = st.sidebar.selectbox("Deep Dive Ticker", options=ticker_list)
        display_stock_dashboard(sel_ticker, results_df, winsorized_returns_dict, etf_histories)
        display_deep_dive_data(sel_ticker)

    with tab2:
        st.subheader("Factor Stability Rationale")
        st.dataframe(active_rationale.style.format({'ic_ir': '{:.2f}', 'consistency': '{:.1%}', 'Final_Weight': '{:.1f}'}))
        for hor, h_df in horizon_details.items():
            with st.expander(f"Raw IC Data: {hor}"):
                st.dataframe(h_df)

    with tab3:
        display_turbulence_and_regime_analysis()

    with tab4:
        display_theoretical_background()

    with tab5:
        st.subheader("Processed Universe Snapshot")
        st.dataframe(results_df, use_container_width=True)

if __name__ == "__main__":
    raise SystemExit(
        "invest.quant.core is a headless pipeline library. "
        "The deprecated Streamlit app lives under apps/quant_portfolio and is not a production entry point."
    )
