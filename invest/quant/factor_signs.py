"""Economic sign priors and sleeve grouping for the factor model.

The legacy engine let each factor's *sign* float with its in-sample IC (so
momentum/growth could silently invert and value multiples could contradict each
other). That is data-snooping across 2^N sign combinations. Here we pin each
factor's direction by economic theory and only let the data set the *magnitude*:
a factor earns weight only when it works in its prior direction (positive
oriented IC). Wrongly-primed factors simply get zero weight — never a flipped
short — so a noisy sample can't make us trade momentum or quality backwards.

Sign convention (orientation for "higher rank = better"):
  +1  higher factor value is bullish (quality, growth, momentum, carry, yields)
  -1  lower factor value is bullish (valuation multiples, leverage, vol, beta, risk)
   0  no defensible prior — excluded from the composite
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Explicit economic priors keyed by factor short-name (column name).
FACTOR_SIGN: dict[str, int] = {
    # --- Value (cheap is good → lower multiple, higher yield) ---
    "PE_Ratio": -1,
    "PS_Ratio": -1,
    "Price_to_Book": -1,
    "Earnings_Yield": +1,
    "Earnings_Price_Ratio": +1,
    "FCF_Yield": +1,
    "Value_Factor": +1,
    "Sales_Per_Share": +1,
    "FCF_Per_Share": +1,
    "Tangible_Book_Value": +1,
    "Peter_Lynch_Fair_Value_Upside": +1,
    "Dividend_Yield": +1,
    # --- Carry ---
    "Carry": +1,
    "Relative_Carry": +1,
    # --- Quality / profitability ---
    "ROE": +1,
    "ROA": +1,
    "ROIC": +1,
    "Cash_ROIC": +1,
    "Gross_Profit_Margin": +1,
    "Net_Profit_Margin": +1,
    "Operating_Margin": +1,
    "Profitability_Factor": +1,
    "Piotroski_F-Score": +1,
    "Interest_Coverage": +1,
    "Current_Ratio": +1,
    "Quick_Ratio": +1,
    "FCF_to_Net_Income": +1,
    "Return_On_Tangible_Equity": +1,
    "Inventory_Turnover": +1,
    "Asset_Turnover": +1,
    "Share_Buyback_to_FCF": +1,
    "Operating_Leverage": +1,
    "EPS_Diluted": +1,
    "Institutional_Ownership_Ratio": +1,
    "Insider_Ownership_Ratio": +1,
    # --- Growth ---
    "Earnings_Growth_YOY": +1,
    "Earnings_Growth_TTM": +1,
    "Earnings_Growth_QOQ": +1,
    "Sales_Growth_YOY": +1,
    "Sales_Growth_TTM": +1,
    "Sales_Growth_QOQ": +1,
    "FCF_Growth_YOY": +1,
    "FCF_Growth_TTM": +1,
    "FCF_Growth_QOQ": +1,
    "Revenue_Growth_Rate_5y": +1,
    "Earnings_Growth_Rate_5y": +1,
    # --- Momentum / trend ---
    "Momentum": +1,
    "Trend": +1,
    "Relative_Z_Score": +1,
    "Sharpe_Ratio": +1,
    "Log_Log_Sharpe": +1,
    "Log_Log_Utility": +1,
    "CS_Mean_Reversion": +1,
    "Hurst_Exponent": +1,
    # --- Low-risk / defensive (lower is better) ---
    "Beta_to_SPY": -1,
    "Beta_Down_Market": -1,
    "Beta_Up_Market": +1,
    "GARCH_Vol": -1,
    "Vol_Autocorr": -1,
    "Debt_Ratio": -1,
    "Liabilities_to_Equity_Ratio": -1,
    "Stop_Loss_Impact": -1,
    "Market_Cap": -1,
    "Dividend_Payout_Ratio": -1,
    # --- No defensible directional prior → excluded ---
    "Correlation_Score": 0,
    "Rolling_Market_Correlation": 0,
    "AR_Coeff": 0,
    "Meets_Triple_Rule": 0,
    "Vision": 0,
    "Coverage_Score": 0,
    "Q_Score": 0,
}

# Sleeve buckets used for risk budgeting (equal budget per active sleeve).
FACTOR_SLEEVE: dict[str, str] = {}
_SLEEVES = {
    "value": [
        "PE_Ratio", "PS_Ratio", "Price_to_Book", "Earnings_Yield",
        "Earnings_Price_Ratio", "FCF_Yield", "Value_Factor", "Sales_Per_Share",
        "FCF_Per_Share", "Tangible_Book_Value", "Peter_Lynch_Fair_Value_Upside",
    ],
    "carry": ["Carry", "Relative_Carry", "Dividend_Yield"],
    "quality": [
        "ROE", "ROA", "ROIC", "Cash_ROIC", "Gross_Profit_Margin",
        "Net_Profit_Margin", "Operating_Margin", "Profitability_Factor",
        "Piotroski_F-Score", "Interest_Coverage", "Current_Ratio", "Quick_Ratio",
        "FCF_to_Net_Income", "Return_On_Tangible_Equity", "Inventory_Turnover",
        "Asset_Turnover", "Share_Buyback_to_FCF", "Operating_Leverage",
        "EPS_Diluted", "Institutional_Ownership_Ratio", "Insider_Ownership_Ratio",
    ],
    "growth": [
        "Earnings_Growth_YOY", "Earnings_Growth_TTM", "Earnings_Growth_QOQ",
        "Sales_Growth_YOY", "Sales_Growth_TTM", "Sales_Growth_QOQ",
        "FCF_Growth_YOY", "FCF_Growth_TTM", "FCF_Growth_QOQ",
        "Revenue_Growth_Rate_5y", "Earnings_Growth_Rate_5y",
    ],
    "momentum": [
        "Momentum", "Trend", "Relative_Z_Score", "Sharpe_Ratio",
        "Log_Log_Sharpe", "Log_Log_Utility", "CS_Mean_Reversion", "Hurst_Exponent",
    ],
    "low_risk": [
        "Beta_to_SPY", "Beta_Down_Market", "Beta_Up_Market", "GARCH_Vol",
        "Vol_Autocorr", "Debt_Ratio", "Liabilities_to_Equity_Ratio",
        "Stop_Loss_Impact", "Market_Cap",
    ],
}
for _sleeve, _members in _SLEEVES.items():
    for _m in _members:
        FACTOR_SLEEVE[_m] = _sleeve

_NEG_SUBSTRINGS = ("Risk", "Vol", "Beta", "Debt", "Liabilit", "Stop_Loss", "Payout")


def factor_sign(name: str) -> int:
    """Economic prior sign for a factor. Unknown names default to +1 unless the
    name clearly denotes risk/leverage/vol (those default to -1)."""
    if name in FACTOR_SIGN:
        return FACTOR_SIGN[name]
    if any(s in name for s in _NEG_SUBSTRINGS):
        return -1
    return +1


def factor_ascending(name: str) -> bool:
    """Rank direction so that 'higher rank = economically better'."""
    return factor_sign(name) >= 0


def factor_sleeve(name: str) -> str:
    if name in FACTOR_SLEEVE:
        return FACTOR_SLEEVE[name]
    if any(s in name for s in _NEG_SUBSTRINGS):
        return "low_risk"
    return "other"


def direction_label(name: str) -> str:
    """Fixed, economically-grounded direction shown in the UI."""
    sign = factor_sign(name)
    if sign > 0:
        return "Positive"
    if sign < 0:
        return "Inverted"
    return "Excluded"


def sleeve_budgeted_weights(signal: pd.Series) -> pd.Series:
    """Convert a non-negative per-factor signal into sleeve-balanced weights.

    Each sleeve with positive signal gets an equal risk budget; within a sleeve
    weight is proportional to signal. Prevents a single crowded sleeve (e.g. six
    value ratios) from dominating the book. Returns weights summing to 100.
    """
    sig = signal.clip(lower=0).fillna(0.0)
    if sig.sum() <= 0:
        return pd.Series(0.0, index=signal.index)
    sleeves = sig.index.to_series().map(factor_sleeve)
    active = sorted({s for s, v in zip(sleeves, sig) if v > 0})
    if not active:
        return pd.Series(0.0, index=signal.index)
    budget = 1.0 / len(active)
    out = pd.Series(0.0, index=signal.index)
    for sleeve in active:
        members = sleeves[sleeves == sleeve].index
        total = float(sig.loc[members].sum())
        if total <= 0:
            continue
        out.loc[members] = budget * (sig.loc[members] / total)
    return out * 100.0


# Orientation the legacy core.calculate_pure_returns used when it measured IC.
# We invert it to recover an orientation-free "higher value → return" IC, then
# re-orient by our economic prior.
_LEGACY_NEG = ("P/E", "PS_Ratio", "Debt", "Risk", "Stop_Loss", "Vol", "Beta", "Liabilities")


def legacy_heuristic_ascending(name: str) -> bool:
    return not any(v in name for v in _LEGACY_NEG)


def oriented_ic(name: str, avg_ic: float) -> float:
    """IC re-expressed in the factor's economic direction (>0 ⇒ works as theory says)."""
    if avg_ic is None or (isinstance(avg_ic, float) and np.isnan(avg_ic)):
        return 0.0
    raw_higher = avg_ic if legacy_heuristic_ascending(name) else -avg_ic
    return float(raw_higher) * factor_sign(name)


def sign_constrained_weights(rationale_df: pd.DataFrame) -> pd.Series:
    """Sleeve-balanced factor weights (0–100) from a rationale table.

    A factor earns weight only when its IC is positive *in its economic
    direction*; mis-primed factors get zero, never a flipped short. If no factor
    clears the bar (uniformly noisy/negative ICs) we fall back to an equal-weight
    expression of the economic prior across all priced factors (smart-beta 1/N),
    so the model still tilts toward cheap/quality/low-vol rather than going flat.
    """
    if rationale_df is None or rationale_df.empty:
        return pd.Series(dtype=float)
    df = rationale_df
    names = list(df.index)
    avg_ic = df["avg_ic"] if "avg_ic" in df.columns else pd.Series(0.0, index=names)
    std_ic = df["std_ic"] if "std_ic" in df.columns else pd.Series(np.nan, index=names)
    consistency = df["consistency"] if "consistency" in df.columns else pd.Series(1.0, index=names)
    redundancy = (
        df["redundancy_multiplier"]
        if "redundancy_multiplier" in df.columns
        else pd.Series(1.0, index=names)
    )

    oriented = pd.Series({n: oriented_ic(n, float(avg_ic.get(n, 0.0))) for n in names})
    ir = (oriented / std_ic.replace(0, np.nan)).reindex(names).fillna(0.0)

    sig_var = float(avg_ic.var()) if len(names) > 1 else 0.0
    noise_var = float(std_ic.mean()) ** 2 if std_ic.notna().any() else 0.0
    denom = sig_var + noise_var
    shrink = float(np.clip(noise_var / denom if denom > 0 else 0.5, 0.1, 0.9))
    shrunk_ir = (1.0 - shrink) * ir

    signal = shrunk_ir.clip(lower=0.0) * consistency.reindex(names).fillna(1.0) * redundancy.reindex(
        names
    ).fillna(1.0)

    if float(signal.sum()) <= 0:
        # Smart-beta fallback: equal expression of the prior over priced factors.
        signal = pd.Series({n: 1.0 if factor_sign(n) != 0 else 0.0 for n in names})

    return sleeve_budgeted_weights(signal)
