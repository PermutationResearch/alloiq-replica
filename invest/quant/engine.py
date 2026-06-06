"""Headless quant pipeline — scoring, validation gates, regimes (no Streamlit)."""
from __future__ import annotations

import os
import warnings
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
from invest.quant.factor_signs import direction_label, factor_sleeve
from invest.quant.fundamentals_cache import install_fundamentals_cache
from invest.quant.validation import (
    apply_score_gate_to_results_df,
    audit_score_sign_decay,
    evaluate_alpha_gate,
)


def _qa():
    return _core


def _json_num(value: Any) -> Any:
    if value is None:
        return None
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


def _sector_panel_from_etfs(qa, etf_histories: dict) -> pd.DataFrame:
    cols: dict[str, pd.Series] = {}
    for sym in sorted(set(qa.sector_etf_map.values())):
        hist = etf_histories.get(sym) if etf_histories else None
        if hist is not None and not hist.empty and "Close" in hist.columns:
            cols[sym] = hist["Close"]
    if len(cols) < 4:
        return pd.DataFrame()
    return pd.DataFrame(cols)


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
    if results_df.empty:
        return {
            "status": "error",
            "reason": "No tickers processed",
            "failed_tickers": sorted(failed_tickers),
        }

    if "Name" in results_df.columns:
        bad = results_df["Name"].astype(str).str.contains(
            r"\(Processing Error\)|\(Failed to fetch",
            regex=True,
            na=False,
        )
        failed_tickers = sorted(
            set(failed_tickers) | set(results_df.loc[bad, "Ticker"].astype(str).tolist())
        )
        results_df = results_df.loc[~bad].copy()

    if results_df.empty:
        return {
            "status": "error",
            "reason": "No tickers scored after removing fetch/processing failures",
            "failed_tickers": sorted(failed_tickers),
        }

    rm = _rm
    results_df = qa.apply_weighted_score(results_df, qa.default_weights)
    results_df["Factor_Score"] = results_df["Score"]
    results_df = rm.filter_liquid_results_df(results_df)
    liquid_tickers = set(results_df["Ticker"].astype(str))
    returns_dict = {k: v for k, v in returns_dict.items() if k in liquid_tickers}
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
    if not alpha_gate.get("sizing_allowed"):
        strategy_metrics["sizing_blocked_reason"] = alpha_gate.get("reason")

    weights_rows: list[dict[str, Any]] = []
    malv_gate: dict[str, Any] = {"pass": False, "reason": "not_computed"}
    spy_simple = etf_histories["SPY"]["Close"].pct_change(fill_method=None).dropna()
    top_ir_book = rm.build_top_ir_book_rows(
        diagnostic_risk_tickers,
        ranked_for_book,
        winsorized_returns_dict,
        spy_simple,
        top_n=20,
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

        p_weights = pd.Series(dtype=float)
        if malv_gate.get("pass"):
            # Healthy matrix: inverse-vol weights using the conditioned covariance.
            p_weights = qa.calculate_weights(
                portfolio_returns_df, method="inv_vol", cov_matrix=cov_matrix
            )
            strategy_metrics["sizing_method"] = "inv_vol_conditioned"
        else:
            # Degenerate matrix (MALV below threshold): fall back to inverse-vol
            # risk parity. It ignores the noise-dominated off-diagonal correlations
            # and needs no matrix inversion, so it is well-conditioned by
            # construction (Ledoit–Wolf / Jagannathan–Ma / DeMiguel rationale).
            # This keeps the book producing sane weights instead of going dark.
            p_weights = qa.calculate_weights(portfolio_returns_df, method="inv_vol")
            strategy_metrics["sizing_method"] = "inverse_vol_fallback"
            strategy_metrics["weights_fallback"] = "inverse_vol_risk_parity"
            strategy_metrics["portfolio_weights_blocked"] = malv_gate.get("reason")
            malv_gate["fallback_method"] = "inverse_vol_risk_parity"
            malv_gate["weights_available"] = not p_weights.empty
            malv_gate["detail"] = (
                f"MALV {malv_gate.get('malv_raw')} < {malv_gate.get('malv_min_required')} — "
                "full-covariance optimizer disabled; using inverse-vol risk-parity fallback"
            )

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

    if gw_weights:
        spy_simple = etf_histories["SPY"]["Close"].pct_change(fill_method=None).dropna()
        gw_ir = rm.calculate_gw_overlay_information_ratio(
            gw_weights, winsorized_returns_dict, spy_simple
        )
        strategy_metrics["ir_gw_overlay"] = _json_num(gw_ir)

    ranking_cols = [
        "Ticker",
        "Name",
        "Sector",
        "Score",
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
    ranking_cols = [c for c in ranking_cols if c in results_df.columns]
    rankings = _df_records(results_df.sort_values("Score", ascending=False)[ranking_cols])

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
            factor_rows.append(
                {
                    "factor": str(idx),
                    "weight_pct": w,
                    "alpha_sharpe": _json_num(row.get("ic_ir") if hasattr(row, "get") else None),
                    "stability": _json_num(row.get("consistency") if hasattr(row, "get") else None),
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

    return {
        "status": "ok",
        "as_of": qa._analysis_end_str(),
        "deterministic": bool(getattr(qa, "DETERMINISTIC_MODE", True)),
        "universe_size": len(tickers),
        "processed_count": int(len(results_df)),
        "skipped_symbols": failed_tickers,
        "failed_tickers": sorted(failed_tickers),
        "strategy_metrics": strategy_metrics,
        "alpha_gate": alpha_gate,
        "sign_audit": sign_audit,
        "malv_gate": malv_gate,
        "rankings": rankings,
        "gw_holdings": gw_holdings,
        "factor_weights": factor_rows[:20],
        "portfolio_weights": weights_rows,
        "top_ir_book": top_ir_book,
        "vol_regime": _macro_vol_regime(qa, etf_histories),
        "turbulence": _turbulence_snapshot(qa, etf_histories),
    }
