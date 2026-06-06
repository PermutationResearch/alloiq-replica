"""Multiple-testing haircut for auto-selected factor Sharpe / IC-IR ratios."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from invest.quant.constants import DEFLATED_SHARPE_TRIALS


def deflated_sharpe_haircut(
    observed_sr: float,
    *,
    n_trials: int = DEFLATED_SHARPE_TRIALS,
    t_obs: int = 252,
    skew: float = 0.0,
    kurtosis: float = 3.0,
) -> float:
    """
    Bailey–López de Prado style haircut: shrink observed Sharpe for selection bias.
    Returns multiplier in (0, 1] applied to factor ic_ir / Sharpe displays.
    """
    if not np.isfinite(observed_sr) or t_obs < 30 or n_trials < 2:
        return 1.0
    # Euler-Mascheroni approx for expected max SR under null across n_trials
    euler = 0.5772156649
    sr_star = math.sqrt(2.0 * math.log(max(n_trials, 2))) * (
        (1.0 - euler) / math.sqrt(max(t_obs - 1, 1))
        + euler / math.sqrt(max(t_obs - 1, 1) * max(n_trials, 2))
    )
    variance_sr = (
        1.0
        - skew * observed_sr
        + ((kurtosis - 1.0) / 4.0) * (observed_sr**2)
    ) / max(t_obs - 1, 1)
    if variance_sr <= 0:
        return 1.0
    z = (observed_sr - sr_star) / math.sqrt(variance_sr)
    # CDF of standard normal via erf
    prob = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    return float(np.clip(prob, 0.05, 1.0))


def apply_deflated_sharpe_to_factor_rows(
    factor_rows: list[dict[str, Any]],
    *,
    n_trials: int = DEFLATED_SHARPE_TRIALS,
    t_obs: int = 252,
) -> list[dict[str, Any]]:
    """Add alpha_sharpe_raw and deflated alpha_sharpe (haircut) to factor weight rows."""
    out: list[dict[str, Any]] = []
    for row in factor_rows:
        r = dict(row)
        raw = r.get("alpha_sharpe")
        if raw is not None:
            try:
                sr = float(raw)
                mult = deflated_sharpe_haircut(sr, n_trials=n_trials, t_obs=t_obs)
                r["alpha_sharpe_raw"] = round(sr, 4)
                r["alpha_sharpe"] = round(sr * mult, 4)
                r["deflated_sharpe_mult"] = round(mult, 4)
            except (TypeError, ValueError):
                pass
        out.append(r)
    return out
