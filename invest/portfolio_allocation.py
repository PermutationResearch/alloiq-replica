from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
import yaml
import yfinance as yf
from scipy.stats import norm

from invest.config import CONFIG_DIR, bucket_for

logger = logging.getLogger(__name__)

TRADING_DAYS_PER_YEAR = 252
REWARD_TO_RISK_RATIO = 1.5
PRICE_FALLBACK_STOP_PCT = 0.10

FACTOR_ETF_TICKERS = ["QQQ", "IWM", "DIA", "EEM", "EFA", "IVE", "IVW", "MDY", "MTUM", "RSP"]
VARADI_SET1 = ["XLF", "XLI", "XLB"]
SPY_BENCHMARK = "SPY"
# Bond/low-vol sleeves: daily Varadi churn hides small moves; use inv-vol static weights.
INV_VOL_STATIC_SETS = frozenset({"Set 3 (Low Risk)", "Set 5 (Fixed Income)"})


def _load_config() -> dict[str, Any]:
    path = CONFIG_DIR / "portfolio_allocation.yaml"
    if path.exists():
        with open(path) as f:
            return yaml.safe_load(f) or {}
    return {}


def _fetch_ohlc(symbols: list[str], days: int = 365) -> dict[str, pd.DataFrame]:
    if not symbols:
        return {}
    end = datetime.now()
    start = end - timedelta(days=days)
    out: dict[str, pd.DataFrame] = {}
    try:
        data = yf.download(
            symbols,
            start=start.strftime("%Y-%m-%d"),
            end=(end + timedelta(days=1)).strftime("%Y-%m-%d"),
            auto_adjust=False,
            progress=False,
            group_by="ticker",
        )
        if data.empty:
            return out
        if isinstance(data.columns, pd.MultiIndex):
            for sym in symbols:
                try:
                    frame = data[sym].dropna(how="all")
                    if not frame.empty:
                        out[sym] = frame
                except (KeyError, TypeError):
                    continue
        elif len(symbols) == 1:
            out[symbols[0]] = data.dropna(how="all")
    except Exception as exc:
        logger.warning("OHLC fetch failed: %s", exc)
    return out


def _fetch_daily_closes(symbols: list[str], start: date, end: date) -> pd.DataFrame:
    if not symbols:
        return pd.DataFrame()
    yf_end = (end + timedelta(days=1)).isoformat()
    try:
        data = yf.download(
            list(dict.fromkeys(symbols)),
            start=start.isoformat(),
            end=yf_end,
            auto_adjust=True,
            progress=False,
        )
    except Exception as exc:
        logger.warning("Daily close fetch failed: %s", exc)
        return pd.DataFrame()
    if data.empty:
        return pd.DataFrame()
    if isinstance(data.columns, pd.MultiIndex):
        closes = data["Close"].copy()
    elif "Close" in data.columns and len(symbols) == 1:
        closes = data[["Close"]].rename(columns={"Close": symbols[0]})
    else:
        return pd.DataFrame()
    if isinstance(closes, pd.Series):
        closes = closes.to_frame()
    return closes.sort_index()


def _fetch_latest_prices(symbols: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    if not symbols:
        return out
    try:
        data = yf.download(
            symbols,
            period="5d",
            auto_adjust=True,
            progress=False,
        )
        if data.empty:
            return out
        if isinstance(data.columns, pd.MultiIndex):
            for sym in symbols:
                try:
                    series = data["Close"][sym].dropna()
                    if not series.empty:
                        out[sym] = float(series.iloc[-1])
                except (KeyError, TypeError):
                    continue
        elif "Close" in data.columns and len(symbols) == 1:
            out[symbols[0]] = float(data["Close"].dropna().iloc[-1])
    except Exception as exc:
        logger.warning("Latest price fetch failed: %s", exc)
    return out


def calculate_dynamic_trail_stop(ohlc: pd.DataFrame) -> float | None:
    if ohlc is None or len(ohlc) < 100:
        return None
    if not all(c in ohlc.columns for c in ("High", "Low", "Close")):
        return None
    high_low = ohlc["High"].sub(ohlc["Low"]).abs()
    atr_fast = high_low.rolling(14).mean()
    atr_slow = high_low.rolling(50).mean().replace(0, np.nan)
    atr_ratio = (atr_fast / atr_slow).fillna(1.0)
    trail_state_1, b_1, z_1, trail_c_1, l_1, s_1 = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    trail_state_2, b_2, z_2, trail_c_2, l_2, s_2 = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    for i in range(1, len(ohlc)):
        prev_trail_state_1, prev_b_1, prev_z_1, prev_trail_c_1, prev_l_1, prev_s_1 = (
            trail_state_1,
            b_1,
            z_1,
            trail_c_1,
            l_1,
            s_1,
        )
        prev_trail_state_2, prev_b_2, prev_z_2, prev_trail_c_2, prev_l_2, prev_s_2 = (
            trail_state_2,
            b_2,
            z_2,
            trail_c_2,
            l_2,
            s_2,
        )
        vf1 = float(atr_ratio.iloc[i]) if pd.notna(atr_ratio.iloc[i]) and atr_ratio.iloc[i] > 0 else 0.1
        trail_length_1 = max(1, min(3, round(3 * vf1)))
        if i >= trail_length_1:
            window = ohlc.iloc[i - trail_length_1 + 1 : i + 1]
            lx_1, hx_1, lm_1, hm_1 = (
                window["Low"].min(),
                window["High"].max(),
                window["Low"].mean(),
                window["High"].mean(),
            )
        else:
            lx_1 = hx_1 = lm_1 = hm_1 = float(ohlc["Close"].iloc[i])
        if prev_trail_state_1 == 1:
            b_1 = max(lx_1, prev_b_1)
            if hm_1 < prev_b_1 and ohlc["Close"].iloc[i] < ohlc["Low"].iloc[i - 1]:
                z_1, trail_state_1, trail_c_1 = 1, 0, hx_1
            else:
                z_1, trail_state_1, trail_c_1 = prev_z_1, prev_trail_state_1, prev_trail_c_1
        else:
            trail_c_1 = min(hx_1, prev_trail_c_1 if prev_trail_c_1 > 0 else hx_1)
            if lm_1 > prev_trail_c_1 and ohlc["Close"].iloc[i] > ohlc["High"].iloc[i - 1]:
                z_1, trail_state_1, b_1 = 0, 1, lx_1
            else:
                z_1, trail_state_1, b_1 = prev_z_1, prev_trail_state_1, prev_b_1
        if z_1 == 0:
            l_1, s_1 = (prev_s_1 if prev_z_1 != 0 else max(prev_b_1, prev_l_1)), 0
        elif z_1 == 1:
            s_1, l_1 = (
                prev_l_1
                if prev_z_1 != 1
                else min(trail_c_1, prev_s_1 if prev_s_1 > 0 else trail_c_1)
            ), 0
        vf2 = float(atr_ratio.iloc[i]) if pd.notna(atr_ratio.iloc[i]) and atr_ratio.iloc[i] > 0 else 0.1
        trail_length_2 = max(1, min(3, round(3 * vf2)))
        if i >= trail_length_2:
            window = ohlc.iloc[i - trail_length_2 + 1 : i + 1]
            lx_2, hx_2, lm_2, hm_2 = (
                window["Low"].min(),
                window["High"].max(),
                window["Low"].mean(),
                window["High"].mean(),
            )
        else:
            lx_2 = hx_2 = lm_2 = hm_2 = float(ohlc["Close"].iloc[i])
        if prev_trail_state_2 == 1:
            b_2 = max(lx_2, prev_b_2)
            if hm_2 < prev_b_2 and ohlc["Close"].iloc[i] < ohlc["Low"].iloc[i - 1]:
                z_2, trail_state_2, trail_c_2 = 1, 0, hx_2
            else:
                z_2, trail_state_2, trail_c_2 = prev_z_2, prev_trail_state_2, prev_trail_c_2
        else:
            trail_c_2 = min(hx_2, prev_trail_c_2 if prev_trail_c_2 > 0 else hx_2)
            if lm_2 > prev_trail_c_2 and ohlc["Close"].iloc[i] > ohlc["High"].iloc[i - 1]:
                z_2, trail_state_2, b_2 = 0, 1, lx_2
            else:
                z_2, trail_state_2, b_2 = prev_z_2, prev_trail_state_2, prev_b_2
        if z_2 == 0:
            l_2, s_2 = (prev_s_2 if prev_z_2 != 0 else max(prev_b_2, prev_l_2)), 0
        elif z_2 == 1:
            s_2, l_2 = (
                prev_l_2
                if prev_z_2 != 1
                else min(trail_c_2, prev_s_2 if prev_s_2 > 0 else trail_c_2)
            ), 0
    trail_1 = l_1 if l_1 > 0 else s_1
    trail_2 = l_2 if l_2 > 0 else s_2
    final_stop = max(trail_1, trail_2)
    return float(final_stop) if final_stop > 0 else None


def _effective_long_stop(ohlc: pd.DataFrame, trail_stop: float | None) -> tuple[float | None, str]:
    """Long-only stop must sit below last close; fall back to ATR when trail is above price."""
    if ohlc is None or ohlc.empty or "Close" not in ohlc.columns:
        return None, "missing"
    close = float(ohlc["Close"].iloc[-1])
    if close <= 0:
        return None, "missing"
    if trail_stop is not None and trail_stop > 0 and trail_stop < close:
        return float(trail_stop), "trail"
    hl = ohlc["High"].sub(ohlc["Low"]).abs()
    atr = float(hl.tail(14).mean()) if len(hl) >= 14 else close * 0.04
    floor_stop = close - max(atr * 1.25, close * 0.025)
    return float(max(floor_stop, close * 0.5)), "atr_fallback"


def _integer_shares_for_portion(portion: float, price: float) -> int:
    """Whole shares for a cash sleeve; round half-up so a >=0.5-share weight buys 1 share."""
    if not price or price <= 0 or abs(portion) < 1e-6:
        return 0
    raw = portion / price
    if portion > 0:
        whole = int(np.floor(raw))
        return 1 if whole == 0 and raw >= 0.5 else whole
    whole = int(np.ceil(raw))
    return -1 if whole == 0 and raw <= -0.5 else whole


def create_allocation_rows(
    weights: dict[str, float],
    available_cash: float,
    prices: dict[str, float],
    *,
    cash_ticker: str | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol, weight in weights.items():
        if symbol == cash_ticker:
            portion = weight * available_cash
            rows.append(
                {
                    "symbol": symbol,
                    "bucket": "cash",
                    "allocation_pct": round(weight * 100, 2),
                    "price": 1.0,
                    "portion_usd": round(portion, 2),
                    "shares": int(round(portion)),
                    "cost_basis": round(portion, 2),
                }
            )
            continue
        price = prices.get(symbol)
        portion = weight * available_cash
        shares = 0.0
        if price and price > 0 and abs(portion) > 1e-6:
            shares = _integer_shares_for_portion(portion, price)
        cost = float(shares * price) if price else 0.0
        rows.append(
            {
                "symbol": symbol,
                "bucket": bucket_for(symbol),
                "allocation_pct": round(weight * 100, 2),
                "price": round(price, 2) if price else None,
                "portion_usd": round(portion, 2),
                "shares": int(shares),
                "cost_basis": round(cost, 2),
            }
        )
    rows.sort(key=lambda r: (-r["allocation_pct"], r["symbol"]))
    return rows


def create_risk_rows(
    allocation_rows: list[dict[str, Any]],
    ohlc_by_symbol: dict[str, pd.DataFrame],
    reward_to_risk: float = REWARD_TO_RISK_RATIO,
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    for row in allocation_rows:
        sym = row["symbol"]
        if sym in ("CASH",):
            continue
        alloc_shares = float(row.get("shares") or 0)
        if alloc_shares == 0 and float(row.get("allocation_pct") or 0) <= 0:
            continue
        ohlc = ohlc_by_symbol.get(sym)
        if ohlc is None or ohlc.empty:
            fallback = _price_fallback_risk_row(row, reward_to_risk)
            if fallback:
                risks.append(fallback)
            continue
        current_price = float(ohlc["Close"].iloc[-1])
        trail_stop = calculate_dynamic_trail_stop(ohlc.copy())
        stop_loss, stop_source = _effective_long_stop(ohlc, trail_stop)
        if stop_loss is None or stop_loss <= 0:
            continue
        risk_per_share = current_price - stop_loss
        if risk_per_share <= 0:
            continue
        shares = alloc_shares
        if shares <= 0:
            portion = float(row.get("portion_usd") or 0)
            if portion <= 0 or current_price <= 0:
                continue
            shares = portion / current_price
        price_target = current_price + risk_per_share * reward_to_risk
        risks.append(
            {
                "symbol": sym,
                "shares": int(alloc_shares) if alloc_shares >= 1 else round(shares, 4),
                "allocation_pct": row["allocation_pct"],
                "cost_basis": row["cost_basis"],
                "price_target": round(price_target, 2),
                "percent_to_target": round((price_target / current_price - 1) * 100, 2),
                "stop_loss": round(stop_loss, 2),
                "percent_to_stop": round((stop_loss / current_price - 1) * 100, 2),
                "risk_to_target_usd": round((price_target - current_price) * shares, 2),
                "risk_to_stop_usd": round((stop_loss - current_price) * shares, 2),
                "reward_to_risk": reward_to_risk,
                "stop_source": stop_source,
            }
        )
    return risks


def _price_fallback_risk_row(
    row: dict[str, Any],
    reward_to_risk: float,
) -> dict[str, Any] | None:
    """Fallback risk row when OHLC history is unavailable but a live price exists."""
    price = float(row.get("price") or 0)
    if price <= 0:
        return None
    alloc_shares = float(row.get("shares") or 0)
    portion = float(row.get("portion_usd") or 0)
    if alloc_shares <= 0 and portion <= 0:
        return None
    shares = alloc_shares if alloc_shares > 0 else portion / price
    if shares <= 0:
        return None

    stop_loss = price * (1 - PRICE_FALLBACK_STOP_PCT)
    risk_per_share = price - stop_loss
    price_target = price + risk_per_share * reward_to_risk
    return {
        "symbol": row["symbol"],
        "shares": int(alloc_shares) if alloc_shares >= 1 else round(shares, 4),
        "allocation_pct": row["allocation_pct"],
        "cost_basis": row["cost_basis"],
        "price_target": round(price_target, 2),
        "percent_to_target": round((price_target / price - 1) * 100, 2),
        "stop_loss": round(stop_loss, 2),
        "percent_to_stop": round((stop_loss / price - 1) * 100, 2),
        "risk_to_target_usd": round((price_target - price) * shares, 2),
        "risk_to_stop_usd": round((stop_loss - price) * shares, 2),
        "reward_to_risk": reward_to_risk,
        "stop_source": "price_fallback",
    }


def _monthly_stats(
    tickers: list[str],
    end_date: date,
    lookback_months: int,
) -> tuple[pd.DataFrame | None, pd.Series | None, list[str]]:
    if not tickers:
        return None, None, []
    start = end_date - timedelta(days=int(lookback_months * 31 + 60))
    try:
        data = yf.download(
            tickers,
            start=start.isoformat(),
            end=(end_date + timedelta(days=1)).isoformat(),
            auto_adjust=True,
            progress=False,
        )
    except Exception:
        return None, None, tickers
    if data.empty:
        return None, None, tickers
    if isinstance(data.columns, pd.MultiIndex):
        closes = data["Close"]
    else:
        closes = data[["Close"]].rename(columns={"Close": tickers[0]})
    if isinstance(closes, pd.Series):
        closes = closes.to_frame()
    monthly = closes.resample("ME").last().pct_change().dropna(how="all")
    valid = [c for c in monthly.columns if monthly[c].dropna().shape[0] >= max(6, lookback_months // 2)]
    if not valid:
        return None, None, []
    subset = monthly[valid].tail(lookback_months)
    vol = subset.std().clip(lower=1e-9)
    corr = subset.corr().fillna(0)
    return corr, vol, valid


def compute_varadi_weights(corr: pd.DataFrame, vol: pd.Series, tickers: list[str]) -> dict[str, float]:
    if not tickers:
        return {}
    if len(tickers) == 1:
        return {tickers[0]: 1.0}
    vol = vol.reindex(tickers).clip(lower=1e-9)
    if len(tickers) == 2:
        inv = 1 / vol
        w = inv / inv.sum()
        return w.to_dict()
    cor = corr.reindex(index=tickers, columns=tickers).fillna(0).values
    triu = np.triu_indices_from(cor, k=1)
    cor_mu = float(np.mean(cor[triu])) if len(triu[0]) else 0.0
    cor_sd = max(float(np.std(cor[triu])), 1e-9) if len(triu[0]) else 1e-9
    norm_dist = 1.0 - norm.cdf(cor, loc=cor_mu, scale=cor_sd)
    norm_avg = pd.Series(norm_dist.mean(axis=1), index=tickers)
    rank = norm_avg.rank(method="min", ascending=False)
    intermediate = rank / rank.sum()
    weights = intermediate / vol
    weights = weights / weights.sum()
    return weights.fillna(0).to_dict()


def _strategy_block(
    name: str,
    weights: dict[str, float],
    available_cash: float,
    prices: dict[str, float],
) -> dict[str, Any]:
    rows = create_allocation_rows(weights, available_cash, prices)
    cost_basis = sum(r["cost_basis"] for r in rows if r["symbol"] != "CASH")
    return {
        "name": name,
        "allocation": rows,
        "cost_basis": round(cost_basis, 2),
        "remaining_cash": round(available_cash - cost_basis, 2),
        "position_count": len([r for r in rows if r["shares"] and r["symbol"] != "CASH"]),
    }


def _varadi_weights_as_of(
    tickers: list[str],
    as_of: pd.Timestamp,
    lookback_months: int,
    daily_closes: pd.DataFrame,
) -> dict[str, float]:
    prices = daily_closes[daily_closes.index <= as_of]
    if prices.empty or len(prices) < 30:
        return {}
    monthly = prices[tickers].resample("ME").last().pct_change().dropna(how="all")
    valid = [c for c in tickers if c in monthly.columns and monthly[c].dropna().shape[0] >= 6]
    if not valid:
        return {}
    subset = monthly[valid].tail(lookback_months)
    if subset.empty:
        return {}
    vol = subset.std().clip(lower=1e-9)
    corr = subset.corr().fillna(0)
    return compute_varadi_weights(corr, vol, valid)


def _backtest_dynamic_varadi(
    tickers: list[str],
    daily_returns: pd.DataFrame,
    daily_closes: pd.DataFrame,
    lookback_months: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Series:
    dates = daily_returns.index[(daily_returns.index >= start) & (daily_returns.index <= end)]
    if len(dates) < 2:
        return pd.Series([1.0], index=dates if len(dates) else [start])
    perf = pd.Series(index=dates, dtype=float)
    perf.iloc[0] = 1.0
    weights = pd.Series(dtype=float)
    for i in range(1, len(dates)):
        prev_date = dates[i - 1]
        try:
            w_dict = _varadi_weights_as_of(tickers, prev_date, lookback_months, daily_closes)
            if w_dict:
                weights = pd.Series(w_dict)
        except Exception:
            pass
        day_ret = 0.0
        if not weights.empty:
            row = daily_returns.loc[dates[i]]
            common = weights.index.intersection(row.index)
            if len(common):
                day_ret = float((weights[common] * row[common]).sum())
                if not np.isfinite(day_ret):
                    day_ret = 0.0
        perf.iloc[i] = perf.iloc[i - 1] * (1.0 + day_ret)
    return perf.dropna()


def _backtest_inv_vol_static(
    tickers: list[str],
    daily_returns: pd.DataFrame,
    daily_closes: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    lookback_months: int = 36,
) -> pd.Series:
    """Hold inverse-volatility weights fixed over the window (better for bond sleeves)."""
    valid = [t for t in tickers if t in daily_closes.columns]
    if not valid:
        return pd.Series(dtype=float)
    hist = daily_closes[valid].loc[daily_closes.index < start].tail(lookback_months * 22)
    if hist.empty or len(hist) < 20:
        hist = daily_closes[valid].loc[:start].tail(lookback_months * 22)
    if hist.empty:
        weights = {t: 1.0 / len(valid) for t in valid}
    else:
        vol = hist.pct_change(fill_method=None).std().clip(lower=1e-9)
        inv = 1.0 / vol
        weights = (inv / inv.sum()).to_dict()
    return _backtest_static_weights(weights, daily_returns, start, end)


def _backtest_static_weights(
    weights: dict[str, float],
    daily_returns: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Series:
    dates = daily_returns.index[(daily_returns.index >= start) & (daily_returns.index <= end)]
    if len(dates) < 2:
        return pd.Series([1.0], index=dates if len(dates) else [start])
    w = pd.Series(weights)
    aligned = daily_returns.loc[dates, w.index.intersection(daily_returns.columns)]
    port_rets = (aligned * w.reindex(aligned.columns, fill_value=0.0)).sum(axis=1).fillna(0.0)
    return (1.0 + port_rets).cumprod()


def _performance_summary(series: pd.Series, period_years: float) -> dict[str, Any]:
    if series.empty or len(series) < 2:
        return {}
    total_return = float(series.iloc[-1] - 1.0)
    cagr = float(series.iloc[-1] ** (1 / period_years) - 1.0) if period_years > 0 else 0.0
    daily = series.pct_change().dropna()
    ann_vol = float(daily.std() * np.sqrt(TRADING_DAYS_PER_YEAR)) if len(daily) > 1 else 0.0
    sharpe = float(cagr / ann_vol) if ann_vol > 1e-9 else 0.0
    dd = ((series - series.cummax()) / series.cummax()).min()
    return {
        "total_return_pct": round(total_return * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "volatility_pct": round(ann_vol * 100, 2),
        "sharpe_ratio": round(sharpe, 2),
        "max_drawdown_pct": round(float(dd) * 100, 2),
        "final_value": round(float(series.iloc[-1]), 4),
    }


def _series_to_points(series: pd.Series) -> list[dict[str, Any]]:
    return [
        {"date": idx.strftime("%Y-%m-%d"), "value": round(float(val), 4)}
        for idx, val in series.items()
        if np.isfinite(val)
    ]


def _compute_strategy_allocations(
    cfg: dict[str, Any],
    available_cash: float,
    prices: dict[str, float],
    today: date,
    lookback: int,
) -> dict[str, dict[str, Any]]:
    strategies: dict[str, dict[str, Any]] = {}

    etf_cfg = cfg.get("factor_etf") or {}
    etf_name = etf_cfg.get("name") or "Factor ETF Portfolio"
    etf_tickers = etf_cfg.get("tickers") or FACTOR_ETF_TICKERS
    w_each = float(etf_cfg.get("weight_each") or 0.10)
    etf_weights = {t: w_each for t in etf_tickers}
    etf_prices = {s: prices.get(s) for s in etf_tickers if prices.get(s)}
    if len(etf_prices) < len(etf_tickers):
        etf_prices.update(_fetch_latest_prices([t for t in etf_tickers if t not in etf_prices]))
    strategies[etf_name] = _strategy_block(etf_name, etf_weights, available_cash, etf_prices)

    for set_name, set_cfg in (cfg.get("varadi_sets") or {}).items():
        tickers = set_cfg if isinstance(set_cfg, list) else set_cfg.get("tickers", [])
        if not tickers:
            continue
        corr, vol, valid = _monthly_stats(tickers, today, lookback)
        if corr is None or vol is None or not valid:
            continue
        varadi_w = compute_varadi_weights(corr, vol, valid)
        set_prices = {s: prices.get(s) for s in valid if prices.get(s)}
        if len(set_prices) < len(valid):
            set_prices.update(_fetch_latest_prices([t for t in valid if t not in set_prices]))
        strategies[set_name] = _strategy_block(set_name, varadi_w, available_cash, set_prices)

    set6 = cfg.get("set6_fixed") or {}
    set6_name = set6.get("name") or "Set 6 (Platinum Focus)"
    set6_tickers = set6.get("tickers") or ["URA", "PPLT", "PLTM"]
    set6_weights = set6.get("weights") or {"URA": 0.165, "PPLT": 0.466, "PLTM": 0.350}
    set6_prices = {s: prices.get(s) for s in set6_tickers if prices.get(s)}
    if len(set6_prices) < len(set6_tickers):
        set6_prices.update(_fetch_latest_prices([t for t in set6_tickers if t not in set6_prices]))
    strategies[set6_name] = _strategy_block(set6_name, set6_weights, available_cash, set6_prices)

    return strategies


def _run_backtests(
    strategies: dict[str, dict[str, Any]],
    cfg: dict[str, Any],
    gw_weights: dict[str, float],
    today: date,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], float | None]:
    lookback = int(cfg.get("varadi_lookback_months") or 36)
    backtest_months = int(cfg.get("backtest_months") or 6)
    end = today
    start = end - timedelta(days=int(backtest_months * 31 + 14))
    history_start = end - timedelta(days=int(lookback * 31 + backtest_months * 31 + 90))

    all_tickers: set[str] = {SPY_BENCHMARK}
    for block in strategies.values():
        for row in block.get("allocation") or []:
            sym = row.get("symbol")
            if sym and sym != "CASH":
                all_tickers.add(sym)
    for _name, set_cfg in (cfg.get("varadi_sets") or {}).items():
        tickers = set_cfg if isinstance(set_cfg, list) else set_cfg.get("tickers", [])
        all_tickers.update(tickers)
    set6 = cfg.get("set6_fixed") or {}
    all_tickers.update(set6.get("tickers") or [])
    all_tickers.update(gw_weights.keys())

    closes = _fetch_daily_closes(sorted(all_tickers), history_start, end)
    if closes.empty:
        return {}, [], None
    daily_returns = closes.pct_change(fill_method=None).fillna(0.0)
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)

    series_out: dict[str, list[dict[str, Any]]] = {}
    summaries: list[dict[str, Any]] = []
    period_years = max((end_ts - start_ts).days / 365.25, 1 / 365.25)

    if SPY_BENCHMARK in closes.columns:
        spy_perf = _backtest_static_weights({SPY_BENCHMARK: 1.0}, daily_returns, start_ts, end_ts)
        series_out["S&P 500"] = _series_to_points(spy_perf)
        spy_summary = _performance_summary(spy_perf, period_years)
        spy_total = spy_summary.get("total_return_pct")
    else:
        spy_total = None

    for set_name, set_cfg in (cfg.get("varadi_sets") or {}).items():
        tickers = set_cfg if isinstance(set_cfg, list) else set_cfg.get("tickers", [])
        valid = [t for t in tickers if t in closes.columns]
        if len(valid) < 2:
            continue
        if set_name in INV_VOL_STATIC_SETS:
            perf = _backtest_inv_vol_static(
                valid, daily_returns, closes, start_ts, end_ts, lookback_months=lookback
            )
        else:
            perf = _backtest_dynamic_varadi(valid, daily_returns, closes, lookback, start_ts, end_ts)
        series_out[set_name] = _series_to_points(perf)
        summary = _performance_summary(perf, period_years)
        if summary:
            summaries.append({"strategy": set_name, **summary})

    set6 = cfg.get("set6_fixed") or {}
    set6_name = set6.get("name") or "Set 6 (Platinum Focus)"
    set6_weights = set6.get("weights") or {}
    if set6_weights:
        perf = _backtest_static_weights(set6_weights, daily_returns, start_ts, end_ts)
        series_out[set6_name] = _series_to_points(perf)
        summary = _performance_summary(perf, period_years)
        if summary:
            summaries.append({"strategy": set6_name, **summary})

    etf_cfg = cfg.get("factor_etf") or {}
    etf_name = etf_cfg.get("name") or "Factor ETF Portfolio"
    w_each = float(etf_cfg.get("weight_each") or 0.10)
    etf_tickers = etf_cfg.get("tickers") or FACTOR_ETF_TICKERS
    etf_weights = {t: w_each for t in etf_tickers if t in closes.columns}
    if etf_weights:
        perf = _backtest_static_weights(etf_weights, daily_returns, start_ts, end_ts)
        series_out[etf_name] = _series_to_points(perf)
        summary = _performance_summary(perf, period_years)
        if summary:
            summaries.append({"strategy": etf_name, **summary})

    if gw_weights:
        gw_valid = {s: w for s, w in gw_weights.items() if s in closes.columns}
        if gw_valid:
            perf = _backtest_static_weights(gw_valid, daily_returns, start_ts, end_ts)
            series_out["Geoffrey Woo Portfolio"] = _series_to_points(perf)
            summary = _performance_summary(perf, period_years)
            if summary:
                summaries.append({"strategy": "Geoffrey Woo Portfolio", **summary})

    summaries.sort(key=lambda r: r.get("sharpe_ratio") or 0, reverse=True)
    return series_out, summaries, spy_total


def _risk_for_strategy(strategy: dict[str, Any], reward_rr: float) -> list[dict[str, Any]]:
    rows = strategy.get("allocation") or []
    symbols = [
        r["symbol"]
        for r in rows
        if r.get("symbol") not in ("CASH",)
        and (r.get("shares") or float(r.get("allocation_pct") or 0) > 0)
    ]
    ohlc = _fetch_ohlc(symbols, days=365)
    return create_risk_rows(rows, ohlc, reward_to_risk=reward_rr)


GW_PORTFOLIO_NAME = "Geoffrey Woo Portfolio"
FLOW_PORTFOLIO_NAME = "Flow + Signals Portfolio"
PORTFOLIO_II_NAME = "Portfolio II"


def append_portfolio_ii_strategy(
    market_overview: dict[str, Any],
    portfolio_ii: dict[str, Any],
    prices: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Add quant Portfolio II as a selectable market strategy."""
    if market_overview.get("status") != "ok":
        return market_overview
    if isinstance(portfolio_ii.get("portfolio_ii"), dict):
        portfolio_ii = portfolio_ii.get("portfolio_ii") or {}
    if portfolio_ii.get("status") not in (None, "ok"):
        return market_overview

    holdings = portfolio_ii.get("holdings") or []
    raw_weights: dict[str, float] = {}
    for row in holdings:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or row.get("Ticker") or "").upper().strip()
        try:
            weight = float(row.get("weight") or row.get("Portfolio_II_Weight") or 0.0)
        except (TypeError, ValueError):
            weight = 0.0
        if sym and weight > 0:
            raw_weights[sym] = raw_weights.get(sym, 0.0) + weight
    total = sum(raw_weights.values())
    if total <= 0:
        return market_overview

    weights = {sym: weight / total for sym, weight in raw_weights.items()}
    price_map = {sym: float(px) for sym, px in (prices or {}).items() if sym in weights and px}
    missing = [sym for sym in weights if sym not in price_map]
    if missing:
        price_map.update(_fetch_latest_prices(missing))

    cfg = _load_config()
    available_cash = float(market_overview.get("available_cash") or cfg.get("available_cash") or 25000.0)
    reward_rr = float(cfg.get("reward_to_risk_ratio") or REWARD_TO_RISK_RATIO)
    strategy = _strategy_block(PORTFOLIO_II_NAME, weights, available_cash, price_map)
    strategy["source"] = "quant.portfolio_ii.holdings"
    strategy["method"] = portfolio_ii.get("method")

    strategies = dict(market_overview.get("strategies") or {})
    strategies[PORTFOLIO_II_NAME] = strategy

    portfolio_names = [name for name in (market_overview.get("portfolio_names") or []) if name != PORTFOLIO_II_NAME]
    if GW_PORTFOLIO_NAME in portfolio_names:
        portfolio_names.insert(portfolio_names.index(GW_PORTFOLIO_NAME) + 1, PORTFOLIO_II_NAME)
    elif FLOW_PORTFOLIO_NAME in portfolio_names:
        portfolio_names.insert(portfolio_names.index(FLOW_PORTFOLIO_NAME), PORTFOLIO_II_NAME)
    elif "Best Performing" in portfolio_names:
        portfolio_names.insert(portfolio_names.index("Best Performing"), PORTFOLIO_II_NAME)
    else:
        portfolio_names.append(PORTFOLIO_II_NAME)

    risk_by_strategy = dict(market_overview.get("risk_by_strategy") or {})
    risk_by_strategy[PORTFOLIO_II_NAME] = _risk_for_strategy(strategy, reward_rr)
    _append_portfolio_ii_proxy_summary(market_overview, holdings)

    market_overview["strategies"] = strategies
    market_overview["portfolio_names"] = portfolio_names
    market_overview["risk_by_strategy"] = risk_by_strategy
    return market_overview


def _append_portfolio_ii_proxy_summary(market_overview: dict[str, Any], holdings: list[dict[str, Any]]) -> None:
    backtest = market_overview.get("backtest")
    if not isinstance(backtest, dict):
        return
    summary = list(backtest.get("summary") or [])
    if any(row.get("strategy") == PORTFOLIO_II_NAME for row in summary if isinstance(row, dict)):
        return
    weights = []
    for row in holdings:
        if not isinstance(row, dict):
            continue
        try:
            weight = max(0.0, float(row.get("weight") or 0.0))
            ret = float(row.get("return_63d") or 0.0)
        except (TypeError, ValueError):
            continue
        if weight > 0:
            weights.append((weight, ret))
    total_weight = sum(weight for weight, _ret in weights)
    if total_weight <= 0:
        return
    total_return_pct = sum((weight / total_weight) * ret for weight, ret in weights)
    if not np.isfinite(total_return_pct) or abs(total_return_pct) < 0.0001:
        return
    final_value = 1 + total_return_pct / 100
    cagr_pct = (final_value ** 4 - 1) * 100 if final_value > 0 else total_return_pct
    summary.append(
        {
            "strategy": PORTFOLIO_II_NAME,
            "total_return_pct": round(total_return_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "volatility_pct": None,
            "sharpe_ratio": None,
            "max_drawdown_pct": None,
            "final_value": round(final_value, 4),
            "proxy_horizon": "63d",
            "proxy_source": "quant.portfolio_ii.holdings",
        }
    )
    backtest["summary"] = summary


def append_flow_sleeve_backtest(
    market_overview: dict[str, Any],
    flow_signal_portfolio: dict[str, Any],
) -> dict[str, Any]:
    """Add 6-month static-weight backtest for today's flow sleeve to market overview chart data."""
    if market_overview.get("status") != "ok" or flow_signal_portfolio.get("status") != "ok":
        return market_overview
    positions = flow_signal_portfolio.get("positions") or []
    if not positions:
        return market_overview

    raw_weights: dict[str, float] = {}
    for row in positions:
        sym = str(row.get("symbol") or "").upper().strip()
        w = float(row.get("proposed_weight") or 0.0)
        if sym and w > 0:
            raw_weights[sym] = raw_weights.get(sym, 0.0) + w
    total = sum(raw_weights.values())
    if total <= 0:
        return market_overview
    weights = {sym: w / total for sym, w in raw_weights.items()}

    backtest = market_overview.get("backtest") or {}
    cfg = _load_config()
    backtest_months = int(backtest.get("period_months") or cfg.get("backtest_months") or 6)
    today = date.today()
    end = today
    start = end - timedelta(days=int(backtest_months * 31 + 14))
    history_start = end - timedelta(days=int(backtest_months * 31 + 90))
    tickers = sorted(set(weights.keys()) | {SPY_BENCHMARK})
    closes = _fetch_daily_closes(tickers, history_start, end)
    if closes.empty:
        return market_overview
    daily_returns = closes.pct_change(fill_method=None).fillna(0.0)
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    valid = {s: w for s, w in weights.items() if s in closes.columns}
    if not valid:
        return market_overview
    perf = _backtest_static_weights(valid, daily_returns, start_ts, end_ts)
    if perf.empty or len(perf) < 2:
        return market_overview

    period_years = max((end_ts - start_ts).days / 365.25, 1 / 365.25)
    flow_name = str(flow_signal_portfolio.get("title") or FLOW_PORTFOLIO_NAME)
    latest_prices = {
        sym: float(closes[sym].dropna().iloc[-1])
        for sym in valid
        if sym in closes.columns and not closes[sym].dropna().empty
    }
    available_cash = float(market_overview.get("available_cash") or cfg.get("available_cash") or 25000.0)
    flow_strategy = _strategy_block(flow_name, valid, available_cash, latest_prices)

    strategies = dict(market_overview.get("strategies") or {})
    strategies[flow_name] = flow_strategy

    portfolio_names = [name for name in (market_overview.get("portfolio_names") or []) if name != flow_name]
    if "Best Performing" in portfolio_names:
        best_index = portfolio_names.index("Best Performing")
        portfolio_names.insert(best_index, flow_name)
    else:
        portfolio_names.append(flow_name)

    risk_by_strategy = dict(market_overview.get("risk_by_strategy") or {})
    risk_by_strategy[flow_name] = _risk_for_strategy(flow_strategy, float(cfg.get("reward_to_risk_ratio") or REWARD_TO_RISK_RATIO))

    series_out = dict(backtest.get("series") or {})
    series_out[flow_name] = _series_to_points(perf)
    summaries = list(backtest.get("summary") or [])
    summaries = [s for s in summaries if s.get("strategy") != flow_name]
    summary = _performance_summary(perf, period_years)
    if summary:
        summaries.append({"strategy": flow_name, **summary})
    summaries.sort(key=lambda r: r.get("sharpe_ratio") or 0, reverse=True)
    market_overview["backtest"] = {
        **backtest,
        "series": series_out,
        "summary": summaries,
    }
    market_overview["strategies"] = strategies
    market_overview["portfolio_names"] = portfolio_names
    market_overview["risk_by_strategy"] = risk_by_strategy
    return market_overview


def build_market_overview_block(
    gw_weights: dict[str, float],
    prices: dict[str, float],
    *,
    include_backtests: bool = True,
    compute_all_risks: bool = True,
) -> dict[str, Any]:
    cfg = _load_config()
    available_cash = float(cfg.get("available_cash") or 25000.0)
    reward_rr = float(cfg.get("reward_to_risk_ratio") or REWARD_TO_RISK_RATIO)
    lookback = int(cfg.get("varadi_lookback_months") or 36)
    today = date.today()
    calc_date = today.isoformat()

    gw_prices = {s: prices[s] for s in gw_weights if s in prices and prices[s]}
    gw_block = _strategy_block(GW_PORTFOLIO_NAME, gw_weights, available_cash, gw_prices)
    strategies = _compute_strategy_allocations(cfg, available_cash, prices, today, lookback)
    strategies[GW_PORTFOLIO_NAME] = gw_block

    portfolio_names = list(strategies.keys())
    best_name = None
    backtest_series: dict[str, list[dict[str, Any]]] = {}
    backtest_summary: list[dict[str, Any]] = []
    spy_total_return_pct = None

    if include_backtests:
        backtest_series, backtest_summary, spy_total_return_pct = _run_backtests(
            strategies, cfg, gw_weights, today
        )
        if backtest_summary:
            best_name = backtest_summary[0]["strategy"]

    highlighted = cfg.get("highlighted_strategy") or "Set 4 (Mixed Assets)"
    if highlighted not in strategies and best_name:
        highlighted = best_name
    elif highlighted not in strategies:
        highlighted = portfolio_names[0] if portfolio_names else GW_PORTFOLIO_NAME

    if compute_all_risks:
        risk_by_strategy = {
            name: _risk_for_strategy(block, reward_rr) for name, block in strategies.items()
        }
    else:
        highlighted_block = strategies.get(highlighted, gw_block)
        risk_by_strategy = {highlighted: _risk_for_strategy(highlighted_block, reward_rr)}

    return {
        "status": "ok",
        "as_of": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "calculation_end_date": calc_date,
        "available_cash": available_cash,
        "highlighted_strategy": highlighted,
        "best_performing_strategy": best_name,
        "portfolio_names": portfolio_names + (["Best Performing"] if best_name else []),
        "methodology": (
            "Varadi MinCorr sets rebalance daily in the 6-month backtest using rolling monthly correlation. "
            "Risk rows use volatility-adjusted trailing stops with a 1.5× reward-to-risk target."
        ),
        "strategies": strategies,
        "risk_by_strategy": risk_by_strategy,
        "backtest": {
            "start_date": (today - timedelta(days=int((cfg.get("backtest_months") or 6) * 31))).isoformat(),
            "end_date": calc_date,
            "period_months": int(cfg.get("backtest_months") or 6),
            "series": backtest_series,
            "summary": backtest_summary,
            "spy_total_return_pct": spy_total_return_pct,
        },
        "notes": [
            "Select a portfolio to view allocation, performance, and strategy risks.",
            "Best Performing highlights the strategy with the highest Sharpe ratio over the backtest window.",
        ],
    }


def build_portfolio_allocation_block(
    gw_weights: dict[str, float],
    prices: dict[str, float],
    *,
    full_strategies: bool = True,
) -> dict[str, Any]:
    """Backward-compatible GW allocation tab payload."""
    cfg = _load_config()
    reward_rr = float(cfg.get("reward_to_risk_ratio") or REWARD_TO_RISK_RATIO)
    overview = build_market_overview_block(
        gw_weights,
        prices,
        include_backtests=full_strategies,
        compute_all_risks=full_strategies,
    )

    strategies_dict = overview.get("strategies") or {}
    current = strategies_dict.get(GW_PORTFOLIO_NAME)
    if current is None:
        available_cash = float(cfg.get("available_cash") or 25000.0)
        gw_prices = {s: prices[s] for s in gw_weights if s in prices and prices[s]}
        current = _strategy_block(GW_PORTFOLIO_NAME, gw_weights, available_cash, gw_prices)

    risk_by = overview.get("risk_by_strategy") or {}
    risk_rows = risk_by.get(GW_PORTFOLIO_NAME)
    if risk_rows is None:
        risk_rows = _risk_for_strategy(current, reward_rr)

    by_bucket: dict[str, float] = {}
    for sym, wt in gw_weights.items():
        bucket = bucket_for(sym)
        by_bucket[bucket] = by_bucket.get(bucket, 0.0) + wt

    alt_strategies: list[dict[str, Any]] = []
    if full_strategies:
        alt_strategies = [
            block for name, block in strategies_dict.items() if name != GW_PORTFOLIO_NAME
        ]

    return {
        "status": overview.get("status", "ok"),
        "as_of": overview["as_of"],
        "available_cash": overview["available_cash"],
        "default_strategy": cfg.get("default_strategy") or GW_PORTFOLIO_NAME,
        "methodology": (
            "Allocations translate model weights into share counts at configured cash. "
            "Risk rows use volatility-adjusted trailing stops with a configurable reward-to-risk target."
        ),
        "current": current,
        "by_bucket": [
            {"bucket": b, "weight_pct": round(w * 100, 2)}
            for b, w in sorted(by_bucket.items(), key=lambda x: -x[1])
        ],
        "risk": risk_rows,
        "strategies": alt_strategies,
        "notes": [
            "Geoffrey Woo Portfolio uses live weights from the position feed.",
            "Factor ETF and Varadi sets are alternate model portfolios for comparison.",
            "Full Streamlit strategy suite (KDA, Skew, GEM-MSCI, etc.) can run via tools/portfolio_allocation_app.py.",
        ],
    }


# Alias for callers that use the overrides naming from the market overview spec.
build_market_overrides_block = build_market_overview_block
