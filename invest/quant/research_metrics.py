"""Research-grade validation metrics: walk-forward IC, sector-neutral IC, book splits."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

# Short column names in results_df
QUALITY_VALUE_FACTORS = frozenset(
    {
        "ROE",
        "ROA",
        "ROIC",
        "Cash_ROIC",
        "Gross_Profit_Margin",
        "Net_Profit_Margin",
        "Operating_Margin",
        "FCF_Yield",
        "Earnings_Yield",
        "Piotroski_F-Score",
        "Current_Ratio",
        "Quick_Ratio",
        "Debt_Ratio",
        "Value_Factor",
        "Profitability_Factor",
        "PE_Ratio",
        "PS_Ratio",
        "Relative_Carry",
        "Carry",
        "Tangible_Book_Value",
        "Return_On_Tangible_Equity",
        "Interest_Coverage",
        "Asset_Turnover",
        "FCF_to_Net_Income",
        "Institutional_Ownership_Ratio",
        "Earnings_Growth_YOY",
        "Sales_Growth_YOY",
        "FCF_Growth_YOY",
    }
)

MOMENTUM_FACTORS = frozenset(
    {
        "Return_5d",
        "Return_10d",
        "Return_21d",
        "Return_63d",
        "Return_126d",
        "Return_252d",
        "Relative_Z_Score",
        "Sharpe_Ratio",
        "Log_Log_Sharpe",
        "Trend",
        "Momentum",
        "CS_Mean_Reversion",
        "Beta_to_SPY",
        "GARCH_Vol",
        "Hurst_Exponent",
        "Vol_Autocorr",
        "AR_Coeff",
        "Beta_Down_Market",
        "Beta_Up_Market",
        "Rolling_Market_Correlation",
        "Correlation_Score",
    }
)

PRICE_WALK_FORWARD_FEATURES = ("mom_21", "mom_63", "mom_126", "vol_21")

RISK_BOOK_MIN = 50
RISK_BOOK_MAX = 150
DEFAULT_MIN_DOLLAR_VOLUME = 5_000_000.0
DEFAULT_MIN_MARKET_CAP = 300_000_000.0


def filter_liquid_results_df(
    results_df: pd.DataFrame,
    *,
    min_dollar_volume: float = DEFAULT_MIN_DOLLAR_VOLUME,
    min_market_cap: float = DEFAULT_MIN_MARKET_CAP,
) -> pd.DataFrame:
    """Drop illiquid / micro-cap names before scoring and IC."""
    if results_df is None or results_df.empty:
        return results_df
    out = results_df.copy()
    if "Dollar_Volume_90D" in out.columns:
        dv = pd.to_numeric(out["Dollar_Volume_90D"], errors="coerce")
        out = out.loc[dv.isna() | (dv >= min_dollar_volume)]
    if "Market_Cap" in out.columns:
        mc = pd.to_numeric(out["Market_Cap"], errors="coerce")
        out = out.loc[mc.isna() | (mc >= min_market_cap)]
    return out.reset_index(drop=True)


def filter_rationale_to_factors(rationale_df: pd.DataFrame, factors: frozenset[str]) -> pd.DataFrame:
    if rationale_df is None or rationale_df.empty:
        return pd.DataFrame()
    idx = [i for i in rationale_df.index if str(i) in factors]
    if not idx:
        return pd.DataFrame()
    sub = rationale_df.loc[idx].copy()
    if sub["Final_Weight"].sum() > 0:
        sub["Final_Weight"] = sub["Final_Weight"] / sub["Final_Weight"].sum() * 100.0
    return sub


def sector_neutral_rank(
    scores: pd.Series,
    sectors: pd.Series,
) -> pd.Series:
    """Percentile rank within sector (0–1); fallback to global rank."""
    panel = pd.DataFrame({"score": scores.astype(float), "sector": sectors})
    panel = panel.replace([np.inf, -np.inf], np.nan).dropna(subset=["score"])
    if panel.empty:
        return scores * np.nan
    if panel["sector"].nunique() < 2:
        return panel["score"].rank(pct=True, method="average")
    return panel.groupby("sector", group_keys=False)["score"].rank(pct=True, method="average")


def _build_returns_panel(returns_dict: dict, tickers: pd.Index) -> pd.DataFrame:
    simple = {}
    for t in tickers:
        log_r = returns_dict.get(t)
        if log_r is None or len(log_r) < 60:
            continue
        s = np.expm1(pd.Series(log_r).astype(float))
        if not s.empty:
            simple[str(t)] = s
    if not simple:
        return pd.DataFrame()
    return pd.DataFrame(simple).sort_index()


def _features_at(rets: pd.DataFrame, end_pos: int) -> pd.DataFrame:
    """Price-only features knowable at ``end_pos`` (no lookahead)."""
    rows = {}
    for ticker in rets.columns:
        col = rets[ticker].iloc[: end_pos + 1]
        if len(col) < 22:
            continue
        mom_21 = (1.0 + col.iloc[-21:]).prod() - 1.0 if len(col) >= 21 else np.nan
        mom_63 = (1.0 + col.iloc[-63:]).prod() - 1.0 if len(col) >= 63 else np.nan
        mom_126 = (1.0 + col.iloc[-126:]).prod() - 1.0 if len(col) >= 126 else np.nan
        vol_21 = col.iloc[-21:].std() if len(col) >= 21 else np.nan
        rows[ticker] = {
            "mom_21": mom_21,
            "mom_63": mom_63,
            "mom_126": mom_126,
            "vol_21": vol_21,
        }
    return pd.DataFrame(rows).T


def _forward_return_between(rets: pd.DataFrame, start_pos: int, end_pos: int) -> pd.Series:
    if end_pos <= start_pos:
        return pd.Series(dtype=float)
    window = rets.iloc[start_pos + 1 : end_pos + 1]
    return (1.0 + window).prod(axis=0) - 1.0


def _month_end_positions(index: pd.DatetimeIndex) -> list[int]:
    if len(index) < 2:
        return []
    s = pd.Series(np.arange(len(index)), index=index)
    grouped = s.groupby(pd.Grouper(freq="ME"))
    return [int(grp.iloc[-1]) for _, grp in grouped if len(grp) > 0]


def calculate_cross_sectional_alpha_ic(
    results_df: pd.DataFrame,
    returns_dict: dict,
    score_col: str = "Alpha_Score",
    forward_days: int = 21,
    min_names: int = 40,
    lookback_days: int = 252,
    step: int = 5,
    sector_neutral: bool = False,
) -> dict[str, Any]:
    """CS Spearman IC; optional sector-neutral ranks."""
    empty = {
        "ic": np.nan,
        "ic_mean": np.nan,
        "ic_std": np.nan,
        "ic_obs": 0,
        "ic_snapshot": np.nan,
        "ic_horizon_days": int(forward_days),
        "sector_neutral": bool(sector_neutral),
    }
    if results_df is None or results_df.empty or not returns_dict or "Ticker" not in results_df.columns:
        return empty.copy()
    col = score_col if score_col in results_df.columns else None
    if col is None and "Score" in results_df.columns:
        col = "Score"
    if col is None:
        return empty.copy()

    meta = (
        results_df.dropna(subset=["Ticker"])
        .drop_duplicates(subset=["Ticker"], keep="first")
        .set_index("Ticker")
    )
    scores = meta[col].astype(float)
    sectors = meta["Sector"] if "Sector" in meta.columns else None

    rets = _build_returns_panel(returns_dict, scores.index)
    if rets.empty:
        return empty.copy()
    tickers = scores.index.intersection(rets.columns)
    if len(tickers) < min_names:
        return empty.copy()
    scores = scores.loc[tickers]
    rets = rets[tickers]
    if sector_neutral and sectors is not None:
        sec = sectors.reindex(tickers).fillna("Unknown")

    def _cs_ic_at(pos: int) -> float:
        fwd = _forward_return_between(rets, pos, pos + forward_days)
        sc = scores
        if sector_neutral and sectors is not None:
            sc = sector_neutral_rank(sc, sec)
        panel = pd.DataFrame({"score": sc, "fwd": fwd}).replace([np.inf, -np.inf], np.nan).dropna()
        if len(panel) < min_names:
            return np.nan
        if panel["score"].std() < 1e-12 or panel["fwd"].std() < 1e-12:
            return np.nan
        return float(panel["score"].corr(panel["fwd"], method="spearman"))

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


def calculate_quintile_long_short_ic(
    results_df: pd.DataFrame,
    returns_dict: dict,
    score_col: str = "Alpha_Score",
    forward_days: int = 21,
    min_names: int = 50,
    lookback_days: int = 252,
    step: int = 5,
    sector_neutral: bool = True,
) -> dict[str, Any]:
    """Long Q5 / short Q1 spread return; mean spread and Spearman IC on anchors."""
    empty = {
        "ic": np.nan,
        "mean_spread_21d": np.nan,
        "ic_obs": 0,
        "sector_neutral": sector_neutral,
    }
    if results_df is None or results_df.empty or "Ticker" not in results_df.columns:
        return empty.copy()
    col = score_col if score_col in results_df.columns else "Score"
    meta = results_df.drop_duplicates("Ticker").set_index("Ticker")
    if col not in meta.columns:
        return empty.copy()
    scores = meta[col].astype(float)
    sectors = meta["Sector"] if "Sector" in meta.columns else None
    rets = _build_returns_panel(returns_dict, scores.index)
    if rets.empty:
        return empty.copy()
    tickers = scores.index.intersection(rets.columns)
    if len(tickers) < min_names:
        return empty.copy()
    scores, rets = scores.loc[tickers], rets[tickers]
    sec = sectors.reindex(tickers).fillna("Unknown") if sectors is not None else None

    last_pos = len(rets) - forward_days - 1
    if last_pos < 0:
        return empty.copy()
    start_pos = max(0, last_pos - lookback_days)
    spreads = []
    ic_list = []
    for pos in range(start_pos, last_pos + 1, max(1, step)):
        fwd = _forward_return_between(rets, pos, pos + forward_days)
        sc = scores
        if sector_neutral and sec is not None:
            sc = sector_neutral_rank(sc, sec)
        panel = pd.DataFrame({"score": sc, "fwd": fwd}).dropna()
        if len(panel) < min_names:
            continue
        try:
            panel["q"] = pd.qcut(panel["score"].rank(method="first"), 5, labels=False, duplicates="drop")
        except ValueError:
            continue
        if panel["q"].nunique() < 2:
            continue
        spread = panel.groupby("q")["fwd"].mean().get(4, np.nan) - panel.groupby("q")["fwd"].mean().get(0, np.nan)
        if pd.notna(spread):
            spreads.append(float(spread))
        ic = panel["score"].corr(panel["fwd"], method="spearman")
        if pd.notna(ic):
            ic_list.append(float(ic))

    out = empty.copy()
    out["mean_spread_21d"] = float(np.mean(spreads)) if spreads else np.nan
    out["ic"] = float(np.mean(ic_list)) if ic_list else np.nan
    out["ic_obs"] = len(ic_list)
    return out


def walk_forward_monthly_oos_ic(
    returns_dict: dict,
    tickers: list[str] | pd.Index,
    *,
    train_months: int = 24,
    min_names: int = 40,
    sector_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Monthly walk-forward on price-only features (3–5y train): fit weights on trailing
    months, score at month-end, measure sector-neutral CS IC on **next month only**.
    """
    empty = {
        "ic_oos_mean": np.nan,
        "ic_oos_std": np.nan,
        "ic_oos_obs": 0,
        "train_months": int(train_months),
    }
    rets = _build_returns_panel(returns_dict, pd.Index([str(t) for t in tickers]))
    if rets.empty:
        return empty.copy()
    positions = _month_end_positions(rets.index)
    min_train = min(train_months, max(12, len(positions) - 4))
    if len(positions) < min_train + 3:
        return empty.copy()

    oos_ics = []
    for i in range(min_train, len(positions) - 1):
        # Pooled training: factor IC vs next-month return
        factor_ics: dict[str, list[float]] = {f: [] for f in PRICE_WALK_FORWARD_FEATURES}
        for j in range(i - min_train, i):
            if j + 1 >= len(positions):
                break
            p0 = positions[j]
            p1 = positions[j + 1]
            feat = _features_at(rets, p0)
            fwd = _forward_return_between(rets, p0, p1)
            panel = feat.join(fwd.rename("fwd"), how="inner").dropna()
            if len(panel) < min_names:
                continue
            for f in PRICE_WALK_FORWARD_FEATURES:
                if f not in panel.columns:
                    continue
                ic = panel[f].corr(panel["fwd"], method="spearman")
                if pd.notna(ic):
                    factor_ics[f].append(float(ic))

        weights = {}
        for f, vals in factor_ics.items():
            if vals:
                weights[f] = abs(float(np.mean(vals)))
        if not weights:
            continue
        total_w = sum(weights.values())
        weights = {f: w / total_w for f, w in weights.items()}

        test_start_idx = positions[i]
        test_end_idx = positions[i + 1]
        feat_test = _features_at(rets, test_start_idx)
        fwd_test = _forward_return_between(rets, test_start_idx, test_end_idx)
        panel = feat_test.join(fwd_test.rename("fwd"), how="inner").dropna()
        if len(panel) < min_names:
            continue

        score = pd.Series(0.0, index=panel.index)
        for f, w in weights.items():
            if f not in panel.columns:
                continue
            ascending = f == "vol_21"
            score = score + panel[f].rank(pct=True, ascending=ascending).fillna(0.5) * w

        if sector_map:
            sec = pd.Series({k: sector_map.get(k, "Unknown") for k in score.index})
            score = sector_neutral_rank(score, sec)
        else:
            score = score.rank(pct=True)

        oos = pd.DataFrame({"score": score, "fwd": panel["fwd"]}).dropna()
        if len(oos) < min_names or oos["score"].std() < 1e-12:
            continue
        ic = oos["score"].corr(oos["fwd"], method="spearman")
        if pd.notna(ic):
            oos_ics.append(float(ic))

    out = empty.copy()
    out["ic_oos_mean"] = float(np.mean(oos_ics)) if oos_ics else np.nan
    out["ic_oos_std"] = float(np.std(oos_ics, ddof=1)) if len(oos_ics) > 1 else np.nan
    out["ic_oos_obs"] = len(oos_ics)
    return out


def symbol_information_ratio_vs_benchmark(
    log_returns: pd.Series | np.ndarray | list,
    benchmark_simple: pd.Series,
    *,
    min_obs: int = 60,
) -> float:
    """Annualized IR of a single name vs benchmark (active return / tracking error)."""
    if benchmark_simple is None or benchmark_simple.empty:
        return np.nan
    stock_simple = np.expm1(pd.Series(log_returns).astype(float))
    aligned = pd.concat(
        [stock_simple.rename("s"), benchmark_simple.rename("b")],
        axis=1,
    ).dropna()
    if len(aligned) < min_obs:
        return np.nan
    active = aligned["s"] - aligned["b"]
    te = float(active.std())
    if te < 1e-12:
        return 0.0
    return float((active.mean() * 252) / (te * np.sqrt(252)))


def build_top_ir_book_rows(
    risk_tickers: list[str],
    ranked_df: pd.DataFrame,
    returns_dict: dict[str, Any],
    benchmark_simple: pd.Series,
    *,
    top_n: int = 20,
    weight_by_ticker: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Top names in the risk book by trailing IR vs SPY."""
    if not risk_tickers or benchmark_simple is None or benchmark_simple.empty:
        return []
    meta = (
        ranked_df.set_index("Ticker")
        if ranked_df is not None and not ranked_df.empty and "Ticker" in ranked_df.columns
        else pd.DataFrame()
    )
    scored: list[dict[str, Any]] = []
    for sym in risk_tickers:
        log_r = returns_dict.get(sym)
        if log_r is None:
            continue
        ir = symbol_information_ratio_vs_benchmark(log_r, benchmark_simple)
        if ir is None or (isinstance(ir, float) and np.isnan(ir)):
            continue
        row = meta.loc[sym] if sym in meta.index else None
        scored.append(
            {
                "symbol": sym,
                "name": str(row["Name"]) if row is not None and pd.notna(row.get("Name")) else "",
                "sector": str(row["Sector"]) if row is not None and pd.notna(row.get("Sector")) else "",
                "ir": round(float(ir), 4),
                "alpha_score": round(float(row["Alpha_Score"]), 4)
                if row is not None and pd.notna(row.get("Alpha_Score"))
                else None,
                "composite_score": round(float(row["Score"]), 4)
                if row is not None and pd.notna(row.get("Score"))
                else None,
                "log_log_sharpe": round(float(row["Log_Log_Sharpe"]), 4)
                if row is not None and pd.notna(row.get("Log_Log_Sharpe"))
                else None,
                "return_21d": round(float(row["Return_21d"]), 4)
                if row is not None and pd.notna(row.get("Return_21d"))
                else None,
                "return_63d": round(float(row["Return_63d"]), 4)
                if row is not None and pd.notna(row.get("Return_63d"))
                else None,
                "risk_book_weight": round(float(weight_by_ticker.get(sym, 0.0)), 6)
                if weight_by_ticker and sym in weight_by_ticker
                else None,
            }
        )
    scored.sort(key=lambda item: (-(item["ir"] or 0), item["symbol"]))
    for idx, item in enumerate(scored[:top_n]):
        item["rank"] = idx + 1
    return scored[:top_n]


def calculate_gw_overlay_information_ratio(
    gw_weights: dict[str, float],
    returns_dict: dict,
    benchmark_simple: pd.Series,
    *,
    min_weight: float = 1e-6,
) -> float:
    """Long-only GW-weighted portfolio IR vs benchmark (separate from quant top book)."""
    if not gw_weights or not returns_dict or benchmark_simple is None or benchmark_simple.empty:
        return np.nan
    cols = {}
    for sym, w in gw_weights.items():
        if w < min_weight:
            continue
        log_r = returns_dict.get(sym)
        if log_r is None:
            continue
        cols[sym] = np.expm1(pd.Series(log_r).astype(float))
    if not cols:
        return np.nan
    rets = pd.DataFrame(cols)
    w = pd.Series({k: float(v) for k, v in gw_weights.items() if k in rets.columns})
    w = w / w.sum()
    port = (rets * w).sum(axis=1)
    aligned = pd.concat([port.rename("p"), benchmark_simple.rename("b")], axis=1).dropna()
    if len(aligned) < 20:
        return np.nan
    active = aligned["p"] - aligned["b"]
    if active.std() < 1e-12:
        return 0.0
    return float((active.mean() * 252) / (active.std() * np.sqrt(252)))


def select_risk_book_tickers(
    ranked_df: pd.DataFrame,
    *,
    min_size: int = RISK_BOOK_MIN,
    max_size: int = RISK_BOOK_MAX,
) -> list[str]:
    if ranked_df is None or ranked_df.empty or "Ticker" not in ranked_df.columns:
        return []
    n = min(max_size, max(min_size, len(ranked_df)))
    return ranked_df.head(n)["Ticker"].astype(str).tolist()
