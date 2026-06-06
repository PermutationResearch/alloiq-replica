"""Alpha validation: IC publish rules, sign audit, sizing gate."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from invest.quant.constants import (
    MIN_OOS_IC_MONTHS,
    MIN_PUBLISHABLE_IC,
    SIGN_FLIP_IC_THRESHOLD,
)


def _finite_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def audit_score_sign_decay(
    wf_ic: dict[str, Any],
    ic_sn: dict[str, Any],
    ic_qv: dict[str, Any],
    ic_mom: dict[str, Any],
) -> dict[str, Any]:
    """Compare composite IC across horizons for sign consistency / decay."""
    composite_wf = _finite_float(wf_ic.get("ic_oos_mean"))
    composite_cs = _finite_float(ic_sn.get("ic"))
    qv = _finite_float(ic_qv.get("ic"))
    mom = _finite_float(ic_mom.get("ic"))
    horizons = {"wf_oos_21d": composite_wf, "cs_21d": composite_cs, "qv_63d": qv, "mom_21d": mom}
    valid = {k: v for k, v in horizons.items() if v is not None}
    if not valid:
        return {
            "composite_sign": "unknown",
            "decay_note": "No IC horizons available",
            "horizons": horizons,
        }
    signs = {k: (1 if v > 0 else -1 if v < 0 else 0) for k, v in valid.items()}
    pos = sum(1 for s in signs.values() if s > 0)
    neg = sum(1 for s in signs.values() if s < 0)
    if neg >= 2 and pos == 0:
        sign = "negative"
    elif pos >= 2 and neg == 0:
        sign = "positive"
    elif neg > pos:
        sign = "mixed_negative"
    elif pos > neg:
        sign = "mixed_positive"
    else:
        sign = "mixed"
    decay_parts = []
    if composite_wf is not None and composite_cs is not None:
        if abs(composite_cs) < abs(composite_wf) * 0.5:
            decay_parts.append("CS IC weaker than WF (possible decay)")
    if qv is not None and mom is not None and np.sign(qv) != np.sign(mom):
        decay_parts.append("Q/V and momentum IC disagree on sign")
    return {
        "composite_sign": sign,
        "decay_note": "; ".join(decay_parts) if decay_parts else "No strong decay pattern",
        "horizons": {k: round(v, 6) if v is not None else None for k, v in horizons.items()},
    }


def evaluate_alpha_gate(
    wf_ic: dict[str, Any],
    *,
    min_oos_months: int = MIN_OOS_IC_MONTHS,
    min_ic: float = MIN_PUBLISHABLE_IC,
) -> dict[str, Any]:
    """
    Gate quant-driven sizing on walk-forward OOS IC with enough monthly observations.
    Headline IC is only publishable when obs >= min_oos_months.
    """
    obs = int(wf_ic.get("ic_oos_obs") or 0)
    ic_raw = _finite_float(wf_ic.get("ic_oos_mean"))
    ic_std = _finite_float(wf_ic.get("ic_oos_std"))

    insufficient = obs < min_oos_months
    ic_publishable = None if insufficient else ic_raw

    if insufficient:
        return {
            "pass": False,
            "reason": "insufficient_oos_months",
            "ic_oos_obs": obs,
            "ic_oos_min_required": min_oos_months,
            "ic_publishable": None,
            "ic_walk_forward_oos": None,
            "ic_walk_forward_std": ic_std,
            "score_sign_corrected": False,
            "sizing_allowed": False,
            "detail": f"Need ≥{min_oos_months} OOS months; have {obs}",
        }

    if ic_raw is None:
        return {
            "pass": False,
            "reason": "ic_unavailable",
            "ic_oos_obs": obs,
            "ic_oos_min_required": min_oos_months,
            "ic_publishable": None,
            "ic_walk_forward_oos": None,
            "ic_walk_forward_std": ic_std,
            "score_sign_corrected": False,
            "sizing_allowed": False,
            "detail": "Walk-forward IC could not be computed",
        }

    sign_corrected = False
    effective_ic = ic_raw
    if ic_raw < SIGN_FLIP_IC_THRESHOLD:
        sign_corrected = True
        effective_ic = -ic_raw

    pass_gate = effective_ic > min_ic
    reason = "ok" if pass_gate else "ic_not_positive"
    if sign_corrected and pass_gate:
        reason = "ok_sign_corrected"

    return {
        "pass": pass_gate,
        "reason": reason,
        "ic_oos_obs": obs,
        "ic_oos_min_required": min_oos_months,
        "ic_publishable": round(ic_publishable, 6) if ic_publishable is not None else None,
        "ic_walk_forward_oos": round(ic_publishable, 6) if ic_publishable is not None else None,
        "ic_walk_forward_std": ic_std,
        "ic_raw_before_flip": round(ic_raw, 6),
        "score_sign_corrected": sign_corrected,
        "sizing_allowed": pass_gate,
        "detail": (
            f"OOS IC {ic_raw:+.4f} over {obs} months"
            + (" — composite sign inverted for ranking" if sign_corrected else "")
            + ("" if pass_gate else " — sizing blocked")
        ),
    }


def apply_score_gate_to_results_df(
    results_df: pd.DataFrame,
    gate: dict[str, Any],
) -> pd.DataFrame:
    """Adjust Score column when gate requests sign correction; mark gated scores."""
    if results_df is None or results_df.empty:
        return results_df
    out = results_df.copy()
    if gate.get("score_sign_corrected") and "Alpha_Score" in out.columns:
        out["Alpha_Score"] = -out["Alpha_Score"]
        med = out["Alpha_Score"].median()
        mad = (out["Alpha_Score"] - med).abs().median()
        denom = mad if mad > 0 else 1.0
        out["Alpha_Score"] = 0.6745 * (out["Alpha_Score"] - med) / denom
    out["Score"] = out["Alpha_Score"] if "Alpha_Score" in out.columns else out.get("Score", 0)
    return out
