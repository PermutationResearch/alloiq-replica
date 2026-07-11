"""Headless quant pipeline — scoring, validation gates, regimes (no Streamlit)."""
from __future__ import annotations

from invest.env import configure_runtime_environment

configure_runtime_environment()

import os
import warnings
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

warnings.filterwarnings(
    "ignore",
    category=RuntimeWarning,
    message=".*(divide by zero|overflow|invalid value).*",
    module=r"scipy\.linalg.*",
)
warnings.filterwarnings(
    "ignore",
    category=RuntimeWarning,
    message=".*(divide by zero|overflow|invalid value).*",
    module=r"sklearn\.cluster\._kmeans",
)
warnings.filterwarnings(
    "ignore",
    category=RuntimeWarning,
    message=".*(divide by zero|overflow|invalid value).*",
    module=r"numpy\.linalg\._linalg",
)

from invest.quant import core as _core
from invest.quant import research_metrics as _rm
from invest.quant.constants import DEFAULT_CORR_WINDOW_DAYS, TURBULENCE_YEARS
from invest.quant.data_cache import clear_run_cache, get_etf_histories
from invest.quant.deflated_sharpe import apply_deflated_sharpe_to_factor_rows
from invest.quant.regimes import (
    enrich_regime_table,
    hmm_collapse_diagnostic,
    label_vol_states_by_mean,
    turbulence_regime_label,
)
from invest.quant.risk import evaluate_malv_gate, max_risk_book_size, select_risk_book
from invest.quant.scoring import (
    apply_composite_scores,
    process_universe,
    run_factor_engine,
    sleeve_weight_table,
)
from invest.quant.factor_signs import direction_label, factor_ascending, factor_sleeve, oriented_ic
from invest.quant.fundamentals_cache import install_fundamentals_cache
from invest.data_feeder import build_data_feeder_snapshot, write_data_feeder_snapshot
from invest.quant.validation import (
    apply_score_gate_to_results_df,
    audit_score_sign_decay,
    evaluate_alpha_gate,
    evaluate_model_sizing_gate,
)


def _qa():
    return _core


def _json_num(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            return None
        return value.isoformat()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            return None
        return pd.Timestamp(value).isoformat()
    if isinstance(value, (np.floating, float)):
        if np.isnan(value) or np.isnan(float(value)):
            return None
        return round(float(value), 6)
    if isinstance(value, (np.integer, int)):
        return int(value)
    return value


def _df_records(df: pd.DataFrame | None, limit: int | None = None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    out = df.replace({np.nan: None}).to_dict(orient="records")
    if limit is not None:
        out = out[:limit]
    return [{str(k): _json_num(v) for k, v in row.items()} for row in out]


def _weighted_rank_score(
    results_df: pd.DataFrame,
    weights: dict[str, float],
) -> tuple[pd.Series | None, list[dict[str, Any]]]:
    score = pd.Series(0.0, index=results_df.index, dtype=float)
    total_weight = 0.0
    factor_rows: list[dict[str, Any]] = []
    row_count = int(len(results_df.index))
    for factor, raw_weight in weights.items():
        try:
            weight = float(raw_weight)
        except (TypeError, ValueError):
            weight = 0.0
        present = factor in results_df.columns
        series = pd.Series(dtype=float)
        non_null_count = 0
        if present:
            series = pd.to_numeric(results_df[factor], errors="coerce").replace([np.inf, -np.inf], np.nan)
            non_null_count = int(series.notna().sum())
        coverage_pct = round((non_null_count / row_count) * 100.0, 2) if row_count else 0.0
        available = present and non_null_count > 0
        factor_rows.append(
            {
                "factor": factor,
                "label": _core.METRIC_NAME_MAP.get(factor, factor),
                "weight": weight,
                "direction": direction_label(factor),
                "present": present,
                "available": available,
                "non_null_count": non_null_count,
                "coverage_pct": coverage_pct,
            }
        )
        if weight <= 0 or not available:
            continue
        ranks = series.rank(pct=True, ascending=factor_ascending(factor)).fillna(0.5)
        score += ranks * weight
        total_weight += weight
    if total_weight <= 0:
        return None, factor_rows
    return (score / total_weight) * 100.0, factor_rows


def _score_weight_fallback(rows: pd.DataFrame, score_col: str) -> pd.Series:
    scores = pd.to_numeric(rows[score_col], errors="coerce").clip(lower=0)
    if scores.sum() > 0:
        return scores / scores.sum()
    return pd.Series(1.0 / len(rows), index=rows.index, dtype=float) if len(rows) else pd.Series(dtype=float)


def _portfolio_ii_block(
    qa,
    results_df: pd.DataFrame,
    winsorized_returns_dict: dict[str, pd.Series],
    top_n: int = 20,
) -> dict[str, Any]:
    weights = getattr(qa, "portfolio_ii_weights", {})
    score, factor_rows = _weighted_rank_score(results_df, weights)
    profile = dict(getattr(qa, "portfolio_ii_profile", {}) or {})
    profile.setdefault("name", "Portfolio II")
    profile.setdefault("style", "Alpha Vol Target Momentum")
    if score is None:
        return {
            "status": "unavailable",
            "profile": profile,
            "reason": "No Portfolio II factors were available in this quant run.",
            "factor_weights": factor_rows,
            "holdings": [],
        }

    results_df["Portfolio_II_Score"] = score
    results_df["Portfolio_II_Rank"] = score.rank(ascending=False, method="min").astype(int)
    eligible = results_df[results_df["Ticker"].astype(str).isin(winsorized_returns_dict)].copy()
    if eligible.empty:
        eligible = results_df.copy()
    eligible = eligible.sort_values("Portfolio_II_Score", ascending=False).head(top_n)

    p2_weights = pd.Series(dtype=float)
    tickers = eligible["Ticker"].astype(str).tolist()
    simple_rets_dict = {
        ticker: np.expm1(returns)
        for ticker, returns in winsorized_returns_dict.items()
        if ticker in tickers
    }
    if simple_rets_dict:
        returns_df = pd.DataFrame(simple_rets_dict).reindex(columns=tickers).dropna(how="all")
        if not returns_df.empty:
            try:
                p2_weights = qa.calculate_weights(returns_df, method="inv_vol")
            except Exception:
                p2_weights = pd.Series(dtype=float)
    if p2_weights.empty:
        p2_weights = _score_weight_fallback(eligible, "Portfolio_II_Score")
        p2_weights.index = eligible["Ticker"].astype(str).to_list()

    results_df["Portfolio_II_Weight"] = results_df["Ticker"].astype(str).map(p2_weights).fillna(0.0)
    holdings = []
    for _, row in eligible.iterrows():
        ticker = str(row.get("Ticker") or "")
        holdings.append(
            {
                "symbol": ticker,
                "name": row.get("Name"),
                "sector": row.get("Sector"),
                "rank": _json_num(row.get("Portfolio_II_Rank")),
                "score": _json_num(row.get("Portfolio_II_Score")),
                "weight": _json_num(float(p2_weights.get(ticker, 0.0))),
                "sharpe": _json_num(row.get("Sharpe_Ratio")),
                "relative_z_score": _json_num(row.get("Relative_Z_Score")),
                "piotroski_f_score": _json_num(row.get("Piotroski_F-Score")),
                "fcf_yield": _json_num(row.get("FCF_Yield")),
                "return_63d": _json_num(row.get("Return_63d")),
            }
        )

    return {
        "status": "ok",
        "profile": profile,
        "method": "weighted_economic_rank_plus_inverse_vol",
        "top_n": int(top_n),
        "factor_weight_count": int(len([r for r in factor_rows if r["weight"] > 0])),
        "available_factor_count": int(len([r for r in factor_rows if r["weight"] > 0 and r["available"]])),
        "missing_factors": [r for r in factor_rows if r["weight"] > 0 and not r["available"]],
        "factor_weights": factor_rows,
        "holdings": holdings,
    }


QUANT_FRONT_COLUMNS = [
    "Ticker", "Name", "Sector", "Industry", "Exchange", "Currency",
    "Rank_Overall", "Universe_Rank_Count", "Rank_In_Sector", "Sector_Rank_Count",
    "Rank_In_Industry", "Industry_Rank_Count", "Rank_In_Peer_Group", "Peer_Group_Rank_Count",
    "Rank_In_Portfolio", "Portfolio_Rank_Count", "Portfolio_Weight",
    "Portfolio_II_Score", "Portfolio_II_Rank", "Portfolio_II_Weight",
    "Score", "Alpha_Score", "Factor_Score", "Quality_Value_Score", "Momentum_Score", "Risk_Flag",
    "Best_Factor", "Top_Correlated_ETF", "Top_Correlated_ETF_Correlation",
    "Analyst_Recommendation_Label", "Analyst_Recommendation_Mean", "Analyst_Opinion_Count",
    "Analyst_Price_Target", "Analyst_Target_Median_Price", "Analyst_Target_High_Price",
    "Analyst_Target_Low_Price", "Analyst_Price_Target_Distance_Pct",
    "Piotroski_F-Score", "Z_Score_Absolute_2Y", "Z_Score_Relative_2Y",
    "Z_Score_Absolute_3M", "Z_Score_Relative_3M", "Regression_Z_Score_2Y",
    "Medium_Term_Trend_CAGR", "Medium_Term_Trend_Label",
    "Return_1d", "Return_Relative_1d", "Return_1w", "Return_3m", "Return_Relative_3m",
    "Return_6m", "Return_Relative_6m", "Return_1y", "Return_Relative_1y",
    "Return_2y", "Return_Relative_2y", "Return_YTD",
    "Sales_Growth_TTM", "Assets_Growth_TTM", "Earnings_Growth_TTM", "FCF_Growth_TTM",
    "Cash_Ratio", "Equity_to_Total_Assets", "ROCE",
    "Revenue_Growth_2Y_Avg", "Gross_Profit_Margin_2Y_Avg",
    "Operating_Expenses_To_Revenue_2Y_Avg", "Latest_Share_Count", "Share_Count_Growth_YOY",
    "EPS_Growth_5Y_Avg", "Long_Term_EPS_Growth_Rate", "EPS_Growth_Target_PE",
    "EPS_Growth_Price_Target", "EPS_Growth_Price_Target_Distance_Pct",
    "PS_Ratio", "Price_To_Sales_Median_5Y", "Price_To_Sales_Trend_Midpoint_5Y",
    "EV_Sales", "EV_Sales_Median_Proxy", "EV_Sales_Lower_Trend_5Y",
    "EV_Sales_Trend_Midpoint_5Y", "EV_Sales_Upper_Trend_5Y", "EV_Sales_Implied_Target_Line",
    "EV_EBITDA", "EV_EBITDA_Median_Proxy", "EV_EBITDA_Lower_Trend_5Y",
    "EV_EBITDA_Trend_Midpoint_5Y", "EV_EBITDA_Upper_Trend_5Y", "EV_EBITDA_Implied_Target_Line",
    "PE_Ratio", "EV_FCF",
    "Current_Drawdown_2Y", "Max_Drawdown_2Y", "Average_Drawdown_Days_2Y",
    "Current_Drawdown_Days_2Y", "Median_Drawdown_5Y",
    "SPY_Correlation_200D", "SPY_Correlation_90D", "SPY_Correlation_60D",
    "SPY_Correlation_20D", "SPY_Correlation_5D",
    "GLD_Correlation_200D", "TLT_Correlation_200D", "DBC_Correlation_200D",
]

EPOCH_COLUMN_HINTS = ("date", "time", "timestamp", "epoch")


def _semantic_reorder(df: pd.DataFrame) -> pd.DataFrame:
    front = [c for c in QUANT_FRONT_COLUMNS if c in df.columns]
    return df[front + [c for c in df.columns if c not in front]]


def _protected_published_columns() -> set[str]:
    protected = set(QUANT_FRONT_COLUMNS)
    protected.update(getattr(_core, "IMPLEMENTED_METRIC_COLUMNS", []) or [])
    protected.update(getattr(_core, "REQUESTED_METRIC_COLUMNS", []) or [])
    protected.update((getattr(_core, "portfolio_ii_weights", {}) or {}).keys())
    return protected


def _series_missing_mask(series: pd.Series | pd.DataFrame) -> pd.Series:
    if isinstance(series, pd.DataFrame):
        if series.empty:
            return pd.Series(False, index=series.index)
        masks = [_series_missing_mask(series.iloc[:, idx]) for idx in range(series.shape[1])]
        return pd.concat(masks, axis=1).all(axis=1)

    mask = series.isna()
    if series.dtype == object:
        stripped = series.astype(str).str.strip()
        mask = mask | stripped.isin({"", "None", "nan", "NaN", "N/A", "—"})
    return mask


def _missing_ratio(series: pd.Series | pd.DataFrame) -> float:
    if series.empty:
        return 0.0
    return float(_series_missing_mask(series).mean())


def _convert_epoch_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    out = df.copy()
    converted: list[str] = []
    for col in out.columns:
        if not any(hint in str(col).lower() for hint in EPOCH_COLUMN_HINTS):
            continue
        numeric = pd.to_numeric(out[col], errors="coerce")
        valid = numeric.dropna()
        if valid.empty:
            continue
        median_abs = abs(float(valid.median()))
        if 1e8 <= median_abs < 1e11:
            unit = "s"
        elif 1e11 <= median_abs < 1e14:
            unit = "ms"
        elif 1e14 <= median_abs < 1e18:
            unit = "ns"
        else:
            continue
        dt = pd.to_datetime(numeric, unit=unit, errors="coerce", utc=True)
        plausible = dt.dropna()
        if plausible.empty:
            continue
        years = plausible.dt.year
        if ((years >= 1990) & (years <= 2035)).mean() < 0.8:
            continue
        out[col] = dt.dt.strftime("%Y-%m-%dT%H:%M:%SZ").where(dt.notna(), None)
        converted.append(str(col))
    return out, converted


def _prepare_published_rankings(
    results_df: pd.DataFrame,
    ranking_cols: list[str],
    *,
    sparse_threshold: float,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    protected_all = _protected_published_columns()
    source = results_df.copy()
    synthetic_missing_columns: list[str] = []
    for col in dict.fromkeys(ranking_cols):
        if col not in source.columns and col in protected_all:
            source[col] = np.nan
            synthetic_missing_columns.append(str(col))
    ordered_cols = list(dict.fromkeys(c for c in ranking_cols if c in source.columns))
    publish = source[ordered_cols].copy()
    publish, converted_epoch_columns = _convert_epoch_columns(publish)
    if publish.columns.duplicated().any():
        publish = publish.loc[:, ~publish.columns.duplicated()].copy()

    raw_column_missing = results_df.attrs.get("missingness_by_column", {})
    protected = {c for c in protected_all if c in publish.columns}
    sparse_columns: list[dict[str, Any]] = []
    drop_columns: list[str] = []
    for col in publish.columns:
        ratio = _missing_ratio(publish[col])
        if ratio >= sparse_threshold and col not in protected:
            drop_columns.append(col)
            sparse_columns.append({"column": col, "missing_pct": round(ratio * 100, 2)})
    if drop_columns:
        publish = publish.drop(columns=drop_columns)

    publish = _semantic_reorder(publish)
    stock_missing = results_df.attrs.get("missingness_by_stock", [])
    column_missing = sorted(
        (
            {"column": str(col), "missing_pct": round(float(_missing_ratio(publish[col])) * 100, 2)}
            for col in publish.columns
        ),
        key=lambda row: row["missing_pct"],
        reverse=True,
    )
    audit = {
        "source": "yfinance",
        "column_order": "semantic_front_loaded",
        "sparse_column_threshold_pct": round(sparse_threshold * 100, 2),
        "dropped_sparse_columns": sparse_columns,
        "synthetic_missing_columns": synthetic_missing_columns,
        "epoch_columns_converted": converted_epoch_columns,
        "stocks_most_missing": stock_missing[:20],
        "columns_most_missing": column_missing[:30],
        "published_column_count": int(len(publish.columns)),
        "dropped_column_count": int(len(drop_columns)),
    }
    return publish, audit


def _sector_panel_from_etfs(qa, etf_histories: dict) -> pd.DataFrame:
    cols: dict[str, pd.Series] = {}
    for sym in sorted(set(qa.sector_etf_map.values())):
        hist = etf_histories.get(sym) if etf_histories else None
        if hist is not None and not hist.empty and "Close" in hist.columns:
            cols[sym] = hist["Close"]
    if len(cols) < 4:
        return pd.DataFrame()
    return pd.DataFrame(cols)


def _benchmark_simple_returns(etf_histories: dict | None, symbol: str = "SPY") -> pd.Series:
    hist = etf_histories.get(symbol) if etf_histories else None
    if hist is None or hist.empty or "Close" not in hist.columns:
        return pd.Series(dtype=float)
    close = pd.to_numeric(hist["Close"], errors="coerce").dropna()
    if close.empty:
        return pd.Series(dtype=float)
    return close.pct_change(fill_method=None).dropna()


def _macro_vol_regime(qa, etf_histories: dict | None = None) -> dict[str, Any]:
    sp500 = qa.get_macro_data("^GSPC", "2007-01-01", qa._analysis_end_str())
    if (sp500 is None or sp500.empty) and etf_histories:
        spy = etf_histories.get("SPY")
        if spy is not None and not spy.empty:
            sp500 = spy
    if sp500 is None or sp500.empty:
        return {"status": "error", "reason": "No S&P 500 / SPY price data"}
    rt = qa.calculate_returns(sp500)
    if rt is None or rt.empty:
        return {"status": "error", "reason": "No S&P 500 returns"}

    garch_results, _ = qa.fit_garch_model(rt)
    garch_vol = garch_results.conditional_volatility if garch_results else None
    hmm_means_arr = None
    hmm_post_probs_df = None
    hmm_results = (None, None, None, None, None, None)
    if garch_vol is not None and not garch_vol.empty and not garch_vol.isnull().all():
        hmm_results, _ = qa.fit_hmm_gaussian(garch_vol, 3)
    hmm_states, hmm_means, hmm_sigmas, _, hmm_post_probs_df, _ = hmm_results
    if hmm_means is not None:
        hmm_means_arr = np.asarray(hmm_means).flatten()

    msar_results, _ = qa.fit_msar_model(rt, k_reg=3, order_ar=1, trend_msar="n")
    msar_post_probs_df, msar_states = None, None
    if msar_results and hasattr(msar_results, "smoothed_marginal_probabilities"):
        msar_post_probs_df = msar_results.smoothed_marginal_probabilities
        if msar_post_probs_df is not None:
            msar_states = msar_post_probs_df.idxmax(axis=1).values

    table = qa.create_regime_table(
        hmm_states,
        hmm_means,
        hmm_sigmas,
        hmm_post_probs_df,
        msar_states,
        msar_post_probs_df,
        rt,
    )
    collapse = hmm_collapse_diagnostic(hmm_post_probs_df)
    regimes = enrich_regime_table(_df_records(table), hmm_means=hmm_means_arr, collapse=collapse)
    vol20 = float(rt.tail(20).std())
    vol252 = float(rt.tail(min(252, len(rt))).std()) or vol20
    if not regimes:
        if vol20 > vol252 * 1.15:
            label = "High vol"
        elif vol20 < vol252 * 0.85:
            label = "Low vol"
        else:
            label = "Normal vol"
        regimes = [
            {
                "Model": "Realized vol (20d vs 1y)",
                "Current Regime": label,
                "Regime Probability": 1.0,
            }
        ]
    return {
        "status": "ok",
        "as_of": qa._analysis_end_str(),
        "regimes": regimes,
        "vol_20d": _json_num(vol20),
        "hmm_collapse": collapse,
        "state_labels": label_vol_states_by_mean(hmm_means_arr),
    }


def _turbulence_snapshot(qa, etf_histories: dict | None = None) -> dict[str, Any]:
    sector_prices = pd.DataFrame()
    try:
        _, _, sector_prices, _currency = qa.fetch_turbulence_data()
    except Exception:
        sector_prices = pd.DataFrame()
    if sector_prices.empty and etf_histories:
        sector_prices = _sector_panel_from_etfs(qa, etf_histories)
    if sector_prices.empty:
        return {"status": "error", "reason": "Missing sector ETF prices for turbulence"}

    sector_turb = qa.compute_turbulence(sector_prices, years=TURBULENCE_YEARS)
    if sector_turb.empty:
        return {"status": "error", "reason": "Insufficient history for turbulence window"}
    sector_monthly = qa.data_smoothing(sector_turb)
    hmm_df, event_regime, normal_regime, _fig = qa.fit_hmm_and_plot(
        sector_monthly.copy(), "Equity Turbulence (HMM)"
    )
    event_prob = None
    collapse = {"collapsed": False, "reason": "no_hmm"}
    if hmm_df is not None and not hmm_df.empty and "Event" in hmm_df.columns:
        event_prob = _json_num(float(hmm_df["Event"].iloc[-1]))
        collapse = hmm_collapse_diagnostic(hmm_df[["Event"]].rename(columns={"Event": 0}))
    regime_label = turbulence_regime_label(
        float(event_prob) if event_prob is not None else None,
        collapse=collapse,
    )
    return {
        "status": "ok",
        "event_probability": event_prob,
        "event_regime": [_json_num(x) for x in (event_regime or [])],
        "normal_regime": [_json_num(x) for x in (normal_regime or [])],
        "regime_label": regime_label,
        "hmm_collapse": collapse,
        "turbulence_years": TURBULENCE_YEARS,
    }


def run_quant_snapshot(
    symbols: list[str],
    *,
    max_tickers: int = 50,
    corr_window: int = DEFAULT_CORR_WINDOW_DAYS,
    gw_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    clear_run_cache()
    qa = _qa()
    # yfinance fetch tuning. The library defaults (2 workers, 0.55s between
    # requests) make the daily 300+ ticker sweep the slowest pipeline stage.
    # Bump parallelism so the I/O-bound fetch finishes faster; back off via
    # QUANT_YF_WORKERS / QUANT_YF_INTERVAL if Yahoo starts returning 429s.
    qa.YF_MAX_WORKERS = int(os.environ.get("QUANT_YF_WORKERS", "5"))
    qa.YF_MIN_REQUEST_INTERVAL = float(os.environ.get("QUANT_YF_INTERVAL", "0.2"))
    # Cache quarterly fundamentals (info/financials/balance sheet/cashflow) on
    # disk so cache-hit runs make one yfinance call per ticker (history) instead
    # of nine. TTL in days via QUANT_FUNDAMENTALS_TTL_DAYS (0 disables).
    install_fundamentals_cache(
        qa, ttl_days=float(os.environ.get("QUANT_FUNDAMENTALS_TTL_DAYS", "7"))
    )
    tickers = sorted({s.upper().strip() for s in symbols if s})
    if not tickers:
        return {"status": "error", "reason": "No symbols to analyze"}

    etf_histories = get_etf_histories(qa, tuple(sorted(qa.etf_list)))
    results_df, failed_tickers, returns_dict = process_universe(tickers, etf_histories)
    failed_ticker_reasons = dict(results_df.attrs.get("failed_ticker_reasons", {}))
    if results_df.empty:
        return {
            "status": "error",
            "reason": "No tickers processed",
            "failed_tickers": sorted(failed_tickers),
            "failed_ticker_reasons": failed_ticker_reasons,
        }
    fetch_missingness_by_stock = list(results_df.attrs.get("missingness_by_stock", []))
    fetch_missingness_by_column = dict(results_df.attrs.get("missingness_by_column", {}))

    if "Name" in results_df.columns:
        bad = results_df["Name"].astype(str).str.contains(
            r"\(Processing Error\)|\(Failed to fetch",
            regex=True,
            na=False,
        )
        for ticker in results_df.loc[bad, "Ticker"].astype(str).tolist():
            failed_ticker_reasons.setdefault(ticker, "failed_name")
        failed_tickers = sorted(
            set(failed_tickers) | set(results_df.loc[bad, "Ticker"].astype(str).tolist())
        )
        results_df = results_df.loc[~bad].copy()

    if results_df.empty:
        return {
            "status": "error",
            "reason": "No tickers scored after removing fetch/processing failures",
            "failed_tickers": sorted(failed_tickers),
            "failed_ticker_reasons": failed_ticker_reasons,
        }

    rm = _rm
    results_df = qa.apply_weighted_score(results_df, qa.default_weights)
    results_df["Factor_Score"] = results_df["Score"]
    results_df = rm.filter_liquid_results_df(results_df)
    liquid_tickers = set(results_df["Ticker"].astype(str))
    returns_dict = {k: v for k, v in returns_dict.items() if k in liquid_tickers}
    sentiment_target_names = 750
    sentiment_tickers = liquid_tickers
    if "Dollar_Volume_90D" in results_df.columns:
        volume_ranked = (
            results_df.assign(_sentiment_volume=pd.to_numeric(results_df["Dollar_Volume_90D"], errors="coerce"))
            .sort_values("_sentiment_volume", ascending=False, na_position="last")["Ticker"]
            .astype(str)
            .head(sentiment_target_names)
            .tolist()
        )
        if volume_ranked:
            sentiment_tickers = set(volume_ranked)
    sentiment_returns_dict = {k: v for k, v in returns_dict.items() if k in sentiment_tickers}
    market_sentiment = qa.calculate_market_sentiment_from_returns(
        sentiment_returns_dict,
        target_names=sentiment_target_names,
    )
    winsorized_returns_dict = qa.winsorize_returns(returns_dict, lookback_T=126, d_max=7.0)
    results_df = qa.calculate_relative_carry(results_df)
    if winsorized_returns_dict:
        normalized_prices = qa.get_all_prices_and_vols(
            list(winsorized_returns_dict.keys()), winsorized_returns_dict
        )
        results_df = qa.calculate_cs_mean_reversion(results_df, normalized_prices)
    else:
        results_df["CS_Mean_Reversion"] = 0.0

    _auto_weights, rationale_df, _horizon_details = run_factor_engine(results_df)
    active_rationale = rationale_df if rationale_df is not None and not rationale_df.empty else pd.DataFrame()
    static = qa.default_weights if active_rationale.empty else None

    qv_rationale = rm.filter_rationale_to_factors(active_rationale, rm.QUALITY_VALUE_FACTORS)
    mom_rationale = rm.filter_rationale_to_factors(active_rationale, rm.MOMENTUM_FACTORS)
    results_df = apply_composite_scores(
        results_df, qv_rationale, mom_rationale, active_rationale, static
    )

    sector_map = (
        results_df.drop_duplicates("Ticker")
        .set_index("Ticker")["Sector"]
        .astype(str)
        .to_dict()
        if "Sector" in results_df.columns
        else {}
    )
    wf_ic = rm.walk_forward_monthly_oos_ic(
        winsorized_returns_dict,
        results_df["Ticker"].tolist(),
        train_months=24,
        sector_map=sector_map,
    )
    ic_sn = rm.calculate_cross_sectional_alpha_ic(
        results_df,
        winsorized_returns_dict,
        score_col="Alpha_Score",
        forward_days=21,
        sector_neutral=True,
    )
    ic_qv = rm.calculate_cross_sectional_alpha_ic(
        results_df,
        winsorized_returns_dict,
        score_col="Quality_Value_Score",
        forward_days=63,
        sector_neutral=True,
    )
    ic_mom = rm.calculate_cross_sectional_alpha_ic(
        results_df,
        winsorized_returns_dict,
        score_col="Momentum_Score",
        forward_days=21,
        sector_neutral=True,
    )
    q_ic = rm.calculate_quintile_long_short_ic(
        results_df,
        winsorized_returns_dict,
        score_col="Alpha_Score",
        forward_days=21,
        sector_neutral=True,
    )

    alpha_gate = evaluate_alpha_gate(wf_ic)
    sign_audit = audit_score_sign_decay(wf_ic, ic_sn, ic_qv, ic_mom)
    results_df = apply_score_gate_to_results_df(results_df, alpha_gate)

    has_returns = results_df["Ticker"].isin(winsorized_returns_dict)
    ranked_for_book = results_df.loc[has_returns].sort_values("Score", ascending=False)
    diagnostic_risk_tickers = select_risk_book(ranked_for_book, corr_window=corr_window)
    risk_tickers = (
        diagnostic_risk_tickers
        if alpha_gate.get("sizing_allowed")
        else []
    )
    top_ir_book_mode = (
        "sizing_approved"
        if alpha_gate.get("sizing_allowed")
        else "diagnostic_when_sizing_gated"
    )

    strategy_metrics: dict[str, Any] = {
        "ic": alpha_gate.get("ic_publishable"),
        "ic_insufficient_sample": not bool(alpha_gate.get("ic_oos_obs", 0) >= alpha_gate.get("ic_oos_min_required", 12)),
        "ic_sector_neutral": _json_num(ic_sn.get("ic")),
        "ic_walk_forward_oos": alpha_gate.get("ic_walk_forward_oos"),
        "ic_walk_forward_std": _json_num(wf_ic.get("ic_oos_std")),
        "ic_walk_forward_obs": int(wf_ic.get("ic_oos_obs") or 0),
        "ic_walk_forward_min_obs": int(alpha_gate.get("ic_oos_min_required") or 12),
        "ic_quality_value_63d": _json_num(ic_qv.get("ic")),
        "ic_momentum_21d": _json_num(ic_mom.get("ic")),
        "ic_quintile_ls": _json_num(q_ic.get("ic")),
        "quintile_spread_21d": _json_num(q_ic.get("mean_spread_21d")),
        "ic_horizon_days": 21,
        "risk_book_size": len(risk_tickers),
        "diagnostic_risk_book_size": len(diagnostic_risk_tickers),
        "corr_window_days": corr_window,
        "risk_book_cap": max_risk_book_size(corr_window),
        "alpha_gate_pass": alpha_gate.get("pass"),
        "score_sign_corrected": alpha_gate.get("score_sign_corrected"),
        "top_ir_book_mode": top_ir_book_mode,
    }
    if market_sentiment.get("status") == "ok":
        strategy_metrics["market_sentiment_latest"] = _json_num(market_sentiment.get("latest"))
        strategy_metrics["market_sentiment_upper_limit"] = _json_num(market_sentiment.get("upper_limit"))
        strategy_metrics["market_sentiment_lower_limit"] = _json_num(market_sentiment.get("lower_limit"))
        strategy_metrics["market_sentiment_z_score"] = _json_num(market_sentiment.get("z_score"))
        strategy_metrics["market_sentiment_sample_size"] = int(market_sentiment.get("sample_size") or 0)
        strategy_metrics["market_sentiment_target_sample_size"] = int(market_sentiment.get("target_sample_size") or 0)
    if not alpha_gate.get("sizing_allowed"):
        strategy_metrics["sizing_blocked_reason"] = alpha_gate.get("reason")

    weights_rows: list[dict[str, Any]] = []
    malv_gate: dict[str, Any] = {"pass": False, "reason": "not_computed"}
    model_sizing_gate = evaluate_model_sizing_gate(
        alpha_gate,
        top_bottom_spread_pct=q_ic.get("mean_spread_21d"),
        malv_gate=malv_gate,
    )
    spy_simple = _benchmark_simple_returns(etf_histories)
    if spy_simple.empty:
        strategy_metrics["benchmark_history_status"] = "missing"
        strategy_metrics["benchmark_history_reason"] = (
            "SPY close history unavailable; benchmark-relative IR diagnostics disabled."
        )
    top_ir_book = rm.build_top_ir_book_rows(
        diagnostic_risk_tickers,
        ranked_for_book,
        winsorized_returns_dict,
        spy_simple,
        top_n=40,
    )
    for row in top_ir_book:
        row["mode"] = top_ir_book_mode
        if not alpha_gate.get("sizing_allowed"):
            row["sizing_blocked_reason"] = alpha_gate.get("reason")

    if risk_tickers and alpha_gate.get("sizing_allowed"):
        simple_rets_dict = {
            t: np.expm1(rets)
            for t, rets in winsorized_returns_dict.items()
            if t in risk_tickers
        }
        portfolio_returns_df = (
            pd.DataFrame(simple_rets_dict).reindex(columns=risk_tickers).dropna(how="all")
        )
        _, cov_matrix = qa.calculate_covariance_matrix(
            risk_tickers, winsorized_returns_dict, window=corr_window
        )
        malv_val, _ = qa.calculate_mahalanobis_metrics(
            portfolio_returns_df.tail(min(corr_window, len(portfolio_returns_df))),
            cov_matrix,
        )
        malv_gate = evaluate_malv_gate(float(malv_val) if malv_val is not None else None)
        strategy_metrics["malv"] = malv_gate.get("malv_raw")
        strategy_metrics["malv_raw"] = malv_gate.get("malv_raw")
        strategy_metrics["malv_health"] = malv_gate.get("malv_health")
        strategy_metrics["malv_gate_pass"] = malv_gate.get("pass")
        model_sizing_gate = evaluate_model_sizing_gate(
            alpha_gate,
            top_bottom_spread_pct=q_ic.get("mean_spread_21d"),
            malv_gate=malv_gate,
        )

        p_weights = pd.Series(dtype=float)
        if model_sizing_gate.get("sizing_allowed"):
            # Healthy matrix: inverse-vol weights using the conditioned covariance.
            p_weights = qa.calculate_weights(
                portfolio_returns_df, method="inv_vol", cov_matrix=cov_matrix
            )
            strategy_metrics["sizing_method"] = "inv_vol_conditioned"
        else:
            strategy_metrics["sizing_method"] = "diagnostic_only"
            strategy_metrics["portfolio_weights_blocked"] = model_sizing_gate.get("reason")

        if not p_weights.empty:
            risk_meta = ranked_for_book.set_index("Ticker").loc[risk_tickers]
            weights_df = p_weights.reset_index()
            weights_df.columns = ["Ticker", "Weight"]
            weights_df = pd.merge(
                weights_df,
                risk_meta.reset_index()[["Ticker", "Name", "Sector"]],
                on="Ticker",
                how="left",
            )
            weights_rows = _df_records(
                weights_df[["Ticker", "Name", "Sector", "Weight"]].sort_values(
                    "Weight", ascending=False
                )[:15]
            )

        weight_map = (
            {t: float(p_weights[t]) for t in p_weights.index}
            if not p_weights.empty
            else {}
        )
        if weight_map:
            for row in top_ir_book:
                sym = str(row.get("symbol") or "")
                if sym in weight_map:
                    row["risk_book_weight"] = round(float(weight_map[sym]), 6)
        common_stats_idx = portfolio_returns_df.index.intersection(spy_simple.index)
        if not common_stats_idx.empty and not p_weights.empty:
            p_rets = (portfolio_returns_df.loc[common_stats_idx] * p_weights).sum(axis=1)
            ir_val = qa.calculate_portfolio_information_ratio(
                p_rets, spy_simple.loc[common_stats_idx]
            )
            strategy_metrics["ir"] = _json_num(ir_val)
    elif not alpha_gate.get("sizing_allowed"):
        strategy_metrics["portfolio_weights_blocked"] = alpha_gate.get("reason")
        malv_gate = {"pass": False, "reason": "alpha_gate_blocked", "detail": alpha_gate.get("detail")}
        model_sizing_gate = evaluate_model_sizing_gate(
            alpha_gate,
            top_bottom_spread_pct=q_ic.get("mean_spread_21d"),
            malv_gate=malv_gate,
        )

    top_ir_book_mode = (
        "sizing_approved"
        if model_sizing_gate.get("sizing_allowed")
        else "diagnostic_when_sizing_gated"
    )
    strategy_metrics["model_sizing_gate_pass"] = model_sizing_gate.get("pass")
    strategy_metrics["model_sizing_gate_reason"] = model_sizing_gate.get("reason")
    strategy_metrics["model_sizing_gate_detail"] = model_sizing_gate.get("detail")
    strategy_metrics["top_ir_book_mode"] = top_ir_book_mode
    if not model_sizing_gate.get("sizing_allowed"):
        strategy_metrics["sizing_blocked_reason"] = model_sizing_gate.get("reason")
    for row in top_ir_book:
        row["mode"] = top_ir_book_mode
        if not model_sizing_gate.get("sizing_allowed"):
            row["sizing_blocked_reason"] = model_sizing_gate.get("reason")

    if gw_weights:
        gw_ir = rm.calculate_gw_overlay_information_ratio(
            gw_weights, winsorized_returns_dict, spy_simple
        )
        strategy_metrics["ir_gw_overlay"] = _json_num(gw_ir)

    portfolio_ii = _portfolio_ii_block(qa, results_df, winsorized_returns_dict, top_n=20)

    results_df["Rank_Overall"] = results_df["Score"].rank(ascending=False, method="min").astype(int)
    results_df["Universe_Rank_Count"] = int(len(results_df))
    if "Sector" in results_df.columns:
        results_df["Rank_In_Sector"] = results_df.groupby("Sector")["Score"].rank(ascending=False, method="min").astype(int)
        results_df["Sector_Rank_Count"] = results_df.groupby("Sector")["Ticker"].transform("count").astype(int)
    if "Industry" in results_df.columns:
        industry_group = results_df["Industry"].fillna("Unknown")
        results_df["Rank_In_Industry"] = results_df.groupby(industry_group)["Score"].rank(ascending=False, method="min").astype(int)
        results_df["Industry_Rank_Count"] = results_df.groupby(industry_group)["Ticker"].transform("count").astype(int)
        results_df["Rank_In_Peer_Group"] = results_df["Rank_In_Industry"]
        results_df["Peer_Group_Rank_Count"] = results_df["Industry_Rank_Count"]
    if gw_weights and "Ticker" in results_df.columns:
        portfolio_weights = results_df["Ticker"].astype(str).map(lambda sym: float(gw_weights.get(sym, 0.0)))
        portfolio_mask = portfolio_weights > 0
        portfolio_count = int(portfolio_mask.sum())
        results_df["Portfolio_Weight"] = portfolio_weights
        results_df["Portfolio_Rank_Count"] = np.where(portfolio_mask, portfolio_count, np.nan)
        results_df["Rank_In_Portfolio"] = np.nan
        if portfolio_count:
            results_df.loc[portfolio_mask, "Rank_In_Portfolio"] = (
                results_df.loc[portfolio_mask, "Score"].rank(ascending=False, method="min").astype(int)
            )
    current_tickers = set(results_df["Ticker"].astype(str)) if "Ticker" in results_df.columns else set()
    results_df.attrs["missingness_by_stock"] = [
        row for row in fetch_missingness_by_stock
        if not current_tickers or str(row.get("ticker") or "") in current_tickers
    ]
    results_df.attrs["missingness_by_column"] = fetch_missingness_by_column

    ranking_cols = [
        "Ticker",
        "Name",
        "Sector",
        "Score",
        "Portfolio_II_Score",
        "Portfolio_II_Rank",
        "Portfolio_II_Weight",
        "Alpha_Score",
        "Quality_Value_Score",
        "Momentum_Score",
        "Factor_Score",
        "Sales_Growth_TTM",
        "Sales_Growth_YOY",
        "Revenue_Growth_Rate_5y",
        "Earnings_Growth_TTM",
        "FCF_Growth_TTM",
        "Gross_Profit_Margin",
        "Operating_Margin",
        "Net_Profit_Margin",
        "FCF_Yield",
        "FCF_to_Net_Income",
        "ROIC",
        "Cash_ROIC",
        "ROA",
        "ROE",
        "Piotroski_F-Score",
        "Current_Ratio",
        "Quick_Ratio",
        "Debt_Ratio",
        "Liabilities_to_Equity",
        "Interest_Coverage",
        "Asset_Turnover",
        "CapEx_to_DepAmor",
        "PS_Ratio",
        "PE_Ratio",
        "Earnings_Yield",
        "Free_Cash_Flow",
        "Sharpe_Ratio",
        "Log_Log_Sharpe",
        "Beta_to_SPY",
        "GARCH_Vol",
        "Return_21d",
        "Return_63d",
    ]
    ranking_cols.extend((getattr(qa, "portfolio_ii_weights", {}) or {}).keys())
    ranking_cols.extend(["Rank_In_Portfolio", "Portfolio_Rank_Count", "Portfolio_Weight"])
    ranking_cols.extend(getattr(qa, "columns", []))
    ranking_cols.extend(getattr(qa, "IMPLEMENTED_METRIC_COLUMNS", []))
    ranking_cols.extend(getattr(qa, "REQUESTED_METRIC_COLUMNS", []))
    ranking_cols = list(dict.fromkeys(ranking_cols))
    try:
        sparse_threshold = float(os.environ.get("QUANT_DROP_MISSING_COL_THRESHOLD", "0.92"))
    except ValueError:
        sparse_threshold = 0.92
    sparse_threshold = min(max(sparse_threshold, 0.5), 1.0)
    rankings_df, data_quality = _prepare_published_rankings(
        results_df.sort_values("Score", ascending=False),
        ranking_cols,
        sparse_threshold=sparse_threshold,
    )
    rankings = _df_records(rankings_df)

    gw_holdings: list[dict[str, Any]] = []
    if gw_weights:
        score_by_ticker = {
            str(row["Ticker"]): row
            for _, row in results_df.iterrows()
            if pd.notna(row.get("Ticker"))
        }
        for sym in sorted(gw_weights.keys()):
            weight_pct = round(float(gw_weights[sym]) * 100, 2)
            row = score_by_ticker.get(sym)
            if row is None:
                gw_holdings.append(
                    {
                        "symbol": sym,
                        "portfolio_weight_pct": weight_pct,
                        "score": None,
                        "sector": None,
                        "return_21d": None,
                        "status": "not_processed",
                    }
                )
                continue
            gw_holdings.append(
                {
                    "symbol": sym,
                    "portfolio_weight_pct": weight_pct,
                    "score": _json_num(row.get("Score")),
                    "sector": str(row.get("Sector") or ""),
                    "return_21d": _json_num(row.get("Return_21d")),
                    "log_log_sharpe": _json_num(row.get("Log_Log_Sharpe")),
                    "status": "ok",
                }
            )

    factor_rows: list[dict[str, Any]] = []
    if not active_rationale.empty:
        sleeve_weights = sleeve_weight_table(active_rationale)
        for idx, weight in sleeve_weights.items():
            w = _json_num(weight)
            if w is None or (isinstance(w, (int, float)) and w <= 0.1):
                continue
            row = active_rationale.loc[idx] if idx in active_rationale.index else {}
            raw_avg_ic = _json_num(row.get("avg_ic") if hasattr(row, "get") else None)
            oriented_avg_ic = (
                _json_num(oriented_ic(str(idx), float(raw_avg_ic)))
                if raw_avg_ic is not None
                else None
            )
            factor_rows.append(
                {
                    "factor": str(idx),
                    "weight_pct": w,
                    "alpha_sharpe": _json_num(row.get("ic_ir") if hasattr(row, "get") else None),
                    "stability": _json_num(row.get("consistency") if hasattr(row, "get") else None),
                    "raw_avg_ic": raw_avg_ic,
                    "oriented_avg_ic": oriented_avg_ic,
                    "sign_calibration": (
                        "positive_economic_direction"
                        if oriented_avg_ic is not None and oriented_avg_ic > 0
                        else "zero_or_negative_economic_direction"
                    ),
                    "direction": direction_label(str(idx)),
                    "sleeve": factor_sleeve(str(idx)),
                }
            )
        factor_rows.sort(key=lambda r: -(r.get("weight_pct") or 0))
    elif _auto_weights:
        for name, weight in sorted(_auto_weights.items(), key=lambda item: -(item[1] or 0))[:20]:
            if weight is None or weight <= 0.1:
                continue
            factor_rows.append(
                {
                    "factor": str(name),
                    "weight_pct": _json_num(weight),
                    "alpha_sharpe": None,
                    "stability": None,
                    "direction": "default model",
                }
            )
    factor_rows = apply_deflated_sharpe_to_factor_rows(factor_rows)

    try:
        data_feeder = build_data_feeder_snapshot(
            results_df,
            as_of=qa._analysis_end_str(),
            extra_metrics=ranking_cols,
            metric_labels=getattr(qa, "METRIC_NAME_MAP", {}),
            refresh_yfinance=False,
            write_cache=True,
        )
        write_data_feeder_snapshot(data_feeder)
    except Exception as exc:
        data_feeder = {
            "status": "error",
            "reason": str(exc),
            "as_of": qa._analysis_end_str(),
        }

    return {
        "status": "ok",
        "as_of": qa._analysis_end_str(),
        "deterministic": bool(getattr(qa, "DETERMINISTIC_MODE", True)),
        "universe_size": len(tickers),
        "processed_count": int(len(results_df)),
        "skipped_symbols": failed_tickers,
        "failed_tickers": sorted(failed_tickers),
        "failed_ticker_reasons": {
            str(ticker): str(reason)
            for ticker, reason in sorted(failed_ticker_reasons.items())
            if ticker in set(failed_tickers)
        },
        "strategy_metrics": strategy_metrics,
        "alpha_gate": alpha_gate,
        "sign_audit": sign_audit,
        "malv_gate": malv_gate,
        "model_sizing_gate": model_sizing_gate,
        "data_quality": data_quality,
        "data_feeder": data_feeder,
        "rankings": rankings,
        "portfolio_ii": portfolio_ii,
        "gw_holdings": gw_holdings,
        "factor_weights": factor_rows[:20],
        "portfolio_weights": weights_rows,
        "top_ir_book": top_ir_book,
        "market_sentiment": market_sentiment,
        "vol_regime": _macro_vol_regime(qa, etf_histories),
        "turbulence": _turbulence_snapshot(qa, etf_histories),
    }
