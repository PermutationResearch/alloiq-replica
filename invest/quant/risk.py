"""Risk book sizing, covariance window, MALV hard gate."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from invest.quant.constants import (
    BOOK_SIZE_FRAC_OF_WINDOW,
    DEFAULT_CORR_WINDOW_DAYS,
    MALV_HEALTHY_MIN,
)


def max_risk_book_size(corr_window: int, *, hard_max: int = 150) -> int:
    """Cap names so N ≤ 0.5 × covariance lookback (well-conditioned T vs N)."""
    cap = max(10, int(corr_window * BOOK_SIZE_FRAC_OF_WINDOW))
    return min(hard_max, cap)


def evaluate_malv_gate(malv_raw: float | None) -> dict[str, Any]:
    """MALV below threshold blocks inv-vol weights and top-IR optimization."""
    if malv_raw is None or (isinstance(malv_raw, float) and np.isnan(malv_raw)):
        return {
            "pass": False,
            "malv_raw": None,
            "malv_health": "unknown",
            "reason": "malv_unavailable",
            "detail": "Need aligned return history for covariance health check",
        }
    f = float(malv_raw)
    healthy = f >= MALV_HEALTHY_MIN
    return {
        "pass": healthy,
        "malv_raw": round(f, 6),
        "malv_health": "healthy" if healthy else "low",
        "malv_min_required": MALV_HEALTHY_MIN,
        "reason": "ok" if healthy else "malv_below_threshold",
        "detail": (
            f"MALV {f:.4f} ≥ {MALV_HEALTHY_MIN} (healthy)"
            if healthy
            else f"MALV {f:.4f} < {MALV_HEALTHY_MIN} — portfolio weights blocked"
        ),
    }


def select_risk_book(
    ranked_df: pd.DataFrame,
    *,
    corr_window: int = DEFAULT_CORR_WINDOW_DAYS,
    min_size: int = 50,
    hard_max: int = 150,
) -> list[str]:
    """Top names by gated score with book size capped to covariance window."""
    from invest.quant import research_metrics as rm

    max_size = max(min_size, max_risk_book_size(corr_window, hard_max=hard_max))
    return rm.select_risk_book_tickers(ranked_df, min_size=min_size, max_size=max_size)
