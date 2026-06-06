"""Headless scoring facade — delegates to core without Streamlit."""
from __future__ import annotations

from typing import Any

import pandas as pd

from invest.quant import core as _core
from invest.quant.factor_signs import (
    factor_ascending,
    sign_constrained_weights,
)


def process_universe(
    tickers: list[str],
    etf_histories: dict[str, Any],
) -> tuple[pd.DataFrame, set[str], dict[str, Any]]:
    return _core.process_tickers(tickers, etf_histories, _core.sector_etf_map)


def run_factor_engine(results_df: pd.DataFrame) -> tuple[dict, pd.DataFrame, dict]:
    return _core.run_factor_stability_analysis(results_df)


def _robust_z(series: pd.Series) -> pd.Series:
    med = float(series.median())
    mad = float((series - med).abs().median())
    denom = mad if mad > 0 else 1.0
    return 0.6745 * (series - med) / denom


def sleeve_weight_table(rationale_df: pd.DataFrame) -> pd.Series:
    """Sign-constrained, sleeve-balanced factor weights (0–100). Single source of
    truth for both scoring and the displayed factor-weights table."""
    return sign_constrained_weights(rationale_df)


def _oriented_score(results_df: pd.DataFrame, weights: pd.Series) -> pd.Series | None:
    """Composite = Σ rank(factor, economic direction) · weight. Each factor is
    ranked so that its economically-good end scores high, so weights stay positive
    and signs never flip on noise."""
    if weights is None or weights.empty:
        return None
    raw = pd.Series(0.0, index=results_df.index, dtype=float)
    used = 0.0
    for name, w in weights.items():
        if w is None or w <= 0 or name not in results_df.columns:
            continue
        ranks = results_df[name].rank(pct=True, ascending=factor_ascending(name)).fillna(0.5)
        raw += ranks * float(w)
        used += float(w)
    if used <= 0:
        return None
    return raw


def apply_composite_scores(
    results_df: pd.DataFrame,
    qv_rationale: pd.DataFrame,
    mom_rationale: pd.DataFrame,
    active_rationale: pd.DataFrame,
    static_weights: dict | None,
) -> pd.DataFrame:
    """Build Alpha_Score / Score with economic sign priors and sleeve budgeting.

    Replaces the legacy path, which ranked every factor ascending with a positive
    weight (ignoring direction) and let the sign float with in-sample IC.
    """
    out = results_df

    qv_score = _oriented_score(out, sleeve_weight_table(qv_rationale)) if qv_rationale is not None else None
    mom_score = _oriented_score(out, sleeve_weight_table(mom_rationale)) if mom_rationale is not None else None
    if qv_score is not None:
        out["Quality_Value_Score"] = _robust_z(qv_score)
    if mom_score is not None:
        out["Momentum_Score"] = _robust_z(mom_score)

    if qv_score is not None and mom_score is not None:
        composite = (qv_score + mom_score) / 2.0
    elif qv_score is not None:
        composite = qv_score
    elif mom_score is not None:
        composite = mom_score
    else:
        composite = _oriented_score(out, sleeve_weight_table(active_rationale))

    if composite is None:
        # Last-resort fallback to the legacy static-weight path.
        out = _core.apply_alpha_score_to_results_df(out, active_rationale, static_weights=static_weights)
        return out

    out["Alpha_Score"] = _robust_z(composite)
    out["Score"] = out["Alpha_Score"]
    return out
