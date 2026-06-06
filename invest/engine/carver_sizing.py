"""Robert Carver volatility-targeted / forecast / buffered sizing.

Re-sizes the Add/Trim action queue using the pysystemtrade approach:

1. A combined *forecast* (trend + cross-sectional alpha + composite score)
   centred on zero with an average absolute value near 10, capped at
   +/- ``forecast_cap``.
2. A *volatility target*: each name is sized so that, at an average
   forecast, it contributes an equal slice of the annualised risk budget
   (``sigma_target / max_names``). Higher-vol names get smaller weights.
3. A no-trade *buffer*: trades only fire when the current weight leaves a
   band around the target, and then only to the nearest band edge - the
   churn-control Carver uses instead of trading to the exact optimum.

The book is long-only, so target weights are floored at zero (a negative
forecast becomes "trim toward flat").
"""

from __future__ import annotations

from typing import Any

DEFAULTS = {
    "sigma_target": 0.25,
    "forecast_cap": 20.0,
    "buffer_fraction": 0.10,
    "max_names": 20,
    "vol_floor": 0.08,
    "respect_ticket_cap": True,
}

_TRADE_EPS = 0.0005


def _clip(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _num(value: Any) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
        if out != out:  # NaN
            return None
        return out
    except (TypeError, ValueError):
        return None


def _quant_index(quant: dict | None) -> dict[str, dict]:
    if not isinstance(quant, dict):
        return {}
    index: dict[str, dict] = {}
    for row in quant.get("rankings") or []:
        ticker = row.get("Ticker")
        if ticker:
            index[str(ticker).upper()] = row
    return index


def _forecast(row: dict, qrow: dict | None, price: dict | None, cap: float) -> float:
    """Combined Carver forecast, average abs ~10, capped at +/- cap."""
    components: list[float] = []

    alpha = _num(qrow.get("Alpha_Score")) if qrow else None
    if alpha is not None:
        components.append(_clip(alpha * 5.0, -20.0, 20.0))

    trend = _num(qrow.get("Return_63d")) if qrow else None
    if trend is None and price:
        pct_3m = _num((price.get("returns") or {}).get("3m"))
        if pct_3m is not None:
            trend = pct_3m / 100.0
    if trend is not None:
        components.append(_clip(trend * 100.0, -15.0, 15.0))

    score = _num(row.get("score"))
    if score is not None:
        components.append(_clip((score - 50.0) / 3.0, -15.0, 15.0))

    if not components:
        return 0.0
    raw = sum(components) / len(components)
    return _clip(raw, -cap, cap)


def _instrument_vol(qrow: dict | None, vol_floor: float) -> float:
    vol = _num(qrow.get("GARCH_Vol")) if qrow else None
    if vol is None and qrow:
        beta = _num(qrow.get("Beta_to_SPY"))
        if beta is not None:
            vol = abs(beta) * 0.22
    if vol is None:
        vol = 0.30
    return max(vol, vol_floor)


def apply_carver_sizing(
    action_queue: list[dict],
    scores_by_sym: dict | None,
    prices: dict | None,
    quant: dict | None,
    risk: dict,
) -> dict:
    """Re-size ``action_queue`` rows in place using Carver logic.

    Returns a small summary dict (counts + parameters) for diagnostics.
    """
    params = {**DEFAULTS, **(risk.get("carver") or {})}
    sigma_target = float(params["sigma_target"])
    forecast_cap = float(params["forecast_cap"])
    buffer_fraction = float(params["buffer_fraction"])
    max_names = max(int(params["max_names"]), 1)
    vol_floor = float(params["vol_floor"])
    respect_ticket_cap = bool(params["respect_ticket_cap"])

    limits = risk.get("limits") or {}
    max_single = float(limits.get("max_single_name_weight", 0.15))
    ticket_cap = float(limits.get("max_one_ticket_delta", 0.03))

    # Equal annualised risk budget per name at an average forecast (=10).
    risk_per_name = sigma_target / max_names

    qindex = _quant_index(quant)
    prices = prices or {}

    adds = trims = holds = 0
    for row in action_queue:
        sym = str(row.get("symbol") or "").upper()
        qrow = qindex.get(sym)
        price = prices.get(sym) or prices.get(row.get("symbol"))

        forecast = _forecast(row, qrow, price, forecast_cap)
        inst_vol = _instrument_vol(qrow, vol_floor)

        # Weight that delivers risk_per_name at the average forecast (=10).
        avg_weight = risk_per_name / inst_vol
        target = (forecast / 10.0) * avg_weight
        target = _clip(target, 0.0, max_single)  # long-only, single-name cap

        buffer_band = buffer_fraction * avg_weight

        current = _num(row.get("portfolio_weight"))
        if current is None:
            current = _num(row.get("current_weight")) or 0.0

        lower = max(0.0, target - buffer_band)
        upper = min(max_single, target + buffer_band)
        if lower <= current <= upper:
            required = current
        elif current < lower:
            required = lower
        else:
            required = upper

        delta = required - current

        notes = list(row.get("constraint_notes") or [])
        if respect_ticket_cap and abs(delta) > ticket_cap:
            delta = ticket_cap if delta > 0 else -ticket_cap
            required = current + delta
            if "carver_ticket_cap" not in notes:
                notes.append("carver_ticket_cap")

        if delta > _TRADE_EPS:
            verdict, trade_action = "Add", "add"
            adds += 1
        elif delta < -_TRADE_EPS:
            verdict, trade_action = "Trim", "trim"
            trims += 1
        else:
            verdict, trade_action = "Hold", "hold"
            delta = 0.0
            required = current
            holds += 1

        summary = (
            f"Carver forecast {forecast:+.1f}/{forecast_cap:.0f} at "
            f"{inst_vol * 100:.0f}% vol -> target {target * 100:.1f}%; "
            f"buffer +/-{buffer_band * 100:.1f}%."
        )

        row["carver_forecast"] = round(forecast, 1)
        row["instrument_vol"] = round(inst_vol, 3)
        row["carver_target_weight"] = round(target, 4)
        row["buffer_band"] = round(buffer_band, 4)
        row["carver_delta_weight"] = round(delta, 4)
        row["carver_verdict"] = verdict
        row["sizing_basis"] = "carver_vol_target_forecast_buffer"

        # Overwrite the shared fields the Add/Trim UI already reads so the
        # cockpit reflects Carver sizing without further UI plumbing.
        row["recommended_delta_weight"] = round(delta, 6)
        row["target_weight"] = round(target, 6)
        row["post_action_weight"] = round(required, 6)
        row["trade_action"] = trade_action
        row["constraint_notes"] = notes
        row["sizing_summary"] = summary

    return {
        "status": "ok",
        "names_sized": len(action_queue),
        "adds": adds,
        "trims": trims,
        "holds": holds,
        "params": {
            "sigma_target": sigma_target,
            "forecast_cap": forecast_cap,
            "buffer_fraction": buffer_fraction,
            "max_names": max_names,
            "risk_per_name": round(risk_per_name, 4),
        },
    }
