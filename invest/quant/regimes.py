"""Regime semantics: labels, collapse tests, enriched tables for headless UI."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from invest.quant.constants import (
    REGIME_COLLAPSE_FRAC,
    REGIME_COLLAPSE_PROB,
    REGIME_LOOKBACK_MONTHS,
)


def label_vol_states_by_mean(means: np.ndarray | list[float] | None) -> dict[int, str]:
    """Map HMM state index → Low / Normal / High vol from state means."""
    if means is None or len(means) == 0:
        return {0: "Low vol", 1: "Normal vol", 2: "High vol"}
    arr = np.asarray(means, dtype=float).flatten()
    order = np.argsort(arr)
    if len(order) == 2:
        return {int(order[0]): "Normal vol", int(order[1]): "High vol"}
    if len(order) >= 3:
        return {
            int(order[0]): "Low vol",
            int(order[1]): "Normal vol",
            int(order[2]): "High vol",
        }
    return {int(order[0]): "Normal vol"}


def label_return_states() -> dict[int, str]:
    return {0: "Bearish", 1: "Neutral", 2: "Bullish"}


def hmm_collapse_diagnostic(
    post_probs: pd.DataFrame | None,
    *,
    prob_threshold: float = REGIME_COLLAPSE_PROB,
    collapse_frac: float = REGIME_COLLAPSE_FRAC,
    lookback_months: int = REGIME_LOOKBACK_MONTHS,
) -> dict[str, Any]:
    """
    Detect HMM collapse: one state dominates recent posterior mass.
    Returns informative flag for UI / risk overlays.
    """
    if post_probs is None or post_probs.empty:
        return {"collapsed": False, "reason": "no_posteriors", "dominant_state": None, "pinned_frac": None}
    tail = post_probs.tail(lookback_months)
    if tail.empty:
        return {"collapsed": False, "reason": "short_history", "dominant_state": None, "pinned_frac": None}
    max_prob = tail.max(axis=1)
    pinned = (max_prob >= prob_threshold).mean()
    col_means = tail.mean(axis=0)
    try:
        dominant = int(col_means.idxmax())
    except Exception:
        try:
            dominant = int(np.argmax(col_means.values))
        except Exception:
            dominant = None
    collapsed = float(pinned) >= collapse_frac
    return {
        "collapsed": bool(collapsed),
        "reason": "pinned_state" if collapsed else "ok",
        "dominant_state": dominant,
        "pinned_frac": round(float(pinned), 4),
        "prob_threshold": prob_threshold,
        "lookback_months": lookback_months,
    }


def enrich_regime_table(
    regimes: list[dict[str, Any]],
    *,
    hmm_means: np.ndarray | list[float] | None = None,
    collapse: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Replace raw state indices with semantic labels; attach collapse metadata."""
    vol_labels = label_vol_states_by_mean(hmm_means)
    ret_labels = label_return_states()
    out: list[dict[str, Any]] = []
    for row in regimes or []:
        r = dict(row)
        model = str(r.get("Model") or "")
        regime = r.get("Current Regime")
        if isinstance(regime, (int, np.integer)) or (isinstance(regime, float) and regime == int(regime)):
            idx = int(regime)
            if "HMM" in model and "vol" in model.lower():
                r["Current Regime"] = vol_labels.get(idx, f"State {idx}")
            elif "MSAR" in model or "return" in model.lower():
                r["Current Regime"] = ret_labels.get(idx, f"State {idx}")
            else:
                r["Current Regime"] = vol_labels.get(idx, f"State {idx}")
            r["state_index"] = idx
        if collapse and "HMM" in model:
            r["hmm_collapsed"] = collapse.get("collapsed")
            r["hmm_pinned_frac"] = collapse.get("pinned_frac")
        out.append(r)
    return out


def turbulence_regime_label(
    event_prob: float | None,
    *,
    threshold: float = 0.5,
    collapse: dict[str, Any] | None = None,
) -> str:
    if collapse and collapse.get("collapsed"):
        return "Pinned (low information)"
    if event_prob is None:
        return "Unknown"
    return "Elevated turbulence" if float(event_prob) >= threshold else "Normal turbulence"
