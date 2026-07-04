"""Portfolio-wide construction, execution-cost modeling, and learning ledger."""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import cvxpy as cp
import numpy as np

from invest.config import DATA_DIR, bucket_for
from invest.io import atomic_write_text
from invest.learning.contextual_bandit import load_contextual_bandit_artifact
from invest.learning.supervised_ranker import load_supervised_ranker_artifact
from invest.quant.validation import evaluate_model_sizing_gate

LEDGER_PATH = DATA_DIR / "state" / "decision_ledger.json"
HORIZONS = (21, 63, 126, 252)

DEFAULTS = {
    "risk_aversion": 5.0,
    "objective_mode": "maximum_information_ratio",
    "max_single_name_weight": 0.15,
    "max_bucket_weight": 0.45,
    "max_daily_turnover": 0.08,
    "max_one_ticket_delta": 0.03,
    "target_gross_weight": 1.0,
    "target_annual_volatility": 0.20,
    "minimum_leverage": 0.50,
    "maximum_leverage": 1.00,
}

FACTOR_LIMITS = {
    "MKTBETA": 0.35,
    "AIBETA": 0.45,
    "MOM11M": 0.35,
    "RESVOL": 0.35,
    "HFOWN": 0.45,
    "PASSOWN": 0.45,
    "QUALITY_VALUE": 0.45,
}


def _num(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None or value == "":
            return default
        out = float(value)
        if not math.isfinite(out):
            return default
        return out
    except (TypeError, ValueError):
        return default


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _load_ledger() -> dict[str, Any]:
    if not LEDGER_PATH.exists():
        return {"version": "2026-06-decision-ledger-v1", "decisions": []}
    try:
        return json.loads(LEDGER_PATH.read_text())
    except Exception:
        return {"version": "2026-06-decision-ledger-v1", "decisions": []}


def _save_ledger(ledger: dict[str, Any]) -> None:
    ledger["updated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    atomic_write_text(LEDGER_PATH, json.dumps(ledger, indent=2, allow_nan=False) + "\n")


def _quant_index(quant: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in (quant or {}).get("rankings") or []:
        sym = str(row.get("Ticker") or row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _learning_prediction_index(learning_ranker: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(learning_ranker, dict):
        return out
    for row in learning_ranker.get("predictions") or []:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _learning_ranker_summary(
    learning_ranker: dict[str, Any] | None,
    predictions: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not isinstance(learning_ranker, dict):
        return {
            "status": "not_built",
            "model_family": "supervised_ranker",
            "live_execution": False,
            "optimizer_remains_authoritative": True,
        }
    training = learning_ranker.get("training") or {}
    return {
        "status": learning_ranker.get("status") or "unknown",
        "model_family": "supervised_ranker",
        "version": learning_ranker.get("version"),
        "trained_horizons": training.get("trained_horizons") or [],
        "feature_rows": training.get("feature_rows"),
        "labeled_rows_by_horizon": training.get("labeled_rows_by_horizon") or {},
        "prediction_count": len(predictions if predictions is not None else learning_ranker.get("predictions") or []),
        "live_execution": False,
        "optimizer_remains_authoritative": True,
        "next": "contextual_bandit_from_paper_trades_and_decision_ledger",
        "offline_rl_gate": "CQL_IQL_BCQ_only_after_enough_completed_outcomes",
    }


def _optimizer_sizing_gate(quant: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(quant, dict):
        return {
            "pass": False,
            "sizing_allowed": False,
            "reason": "quant_unavailable",
            "detail": "Need quant IC, top/bottom, and MALV gates before optimizer sizing",
        }
    published = quant.get("model_sizing_gate")
    if isinstance(published, dict) and "sizing_allowed" in published:
        return published
    metrics = quant.get("strategy_metrics") or {}
    return evaluate_model_sizing_gate(
        quant.get("alpha_gate") or {},
        top_bottom_spread_pct=metrics.get("quintile_spread_21d"),
        malv_gate=quant.get("malv_gate") or {},
    )


def _contextual_bandit_summary(contextual_bandit: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(contextual_bandit, dict):
        return {
            "status": "not_built",
            "model_family": "offline_contextual_bandit",
            "live_execution": False,
            "direct_position_sizing": False,
            "optimizer_remains_authoritative": True,
        }
    source = contextual_bandit.get("source") or {}
    ope = contextual_bandit.get("off_policy_evaluation") or {}
    gate = contextual_bandit.get("training_gate") or {}
    contract = contextual_bandit.get("policy_contract") or {}
    return {
        "status": contextual_bandit.get("status") or "unknown",
        "model_family": "offline_contextual_bandit",
        "version": contextual_bandit.get("version"),
        "completed_outcome_count": source.get("completed_outcome_count"),
        "off_policy_evaluation_status": ope.get("status"),
        "off_policy_evaluation_required_before_trust": bool(ope.get("required_before_trusting_policy", True)),
        "allowed_outputs": contract.get("allowed_outputs") or ["action_score", "expected_return_delta_pct"],
        "direct_position_sizing": bool(contract.get("direct_position_sizing", False)),
        "offline_rl_status": gate.get("offline_rl_status"),
        "offline_rl_algorithms_allowed_later": gate.get("offline_rl_algorithms_allowed_later") or ["CQL", "IQL", "BCQ"],
        "live_execution": False,
        "optimizer_remains_authoritative": True,
    }


def _risk_symbol_index(risk_model: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    return {
        str(row.get("symbol") or "").upper(): row
        for row in (risk_model or {}).get("symbols") or []
        if row.get("symbol")
    }


def _target_rows(model_targets: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [dict(row) for row in (model_targets or {}).get("rows") or [] if row.get("symbol")]


def _learned_expected_return(forecast: dict[str, Any] | None) -> float | None:
    if not isinstance(forecast, dict):
        return None
    direct = _num(forecast.get("learned_expected_return_pct"), None)
    if direct is not None:
        return direct
    weighted = 0.0
    total = 0.0
    weights = {21: 0.25, 63: 0.35, 126: 0.40}
    for horizon, weight in weights.items():
        value = _num(forecast.get(f"learned_expected_return_pct_{horizon}d"), None)
        if value is None:
            continue
        weighted += value * weight
        total += weight
    return weighted / total if total > 0 else None


def _score_to_forecast(
    row: dict[str, Any],
    ic: float,
    qrow: dict[str, Any] | None,
    learned_forecast: dict[str, Any] | None = None,
) -> dict[str, float | str | None]:
    raw_expected = _num(row.get("expected_return_pct"), 0.0) or 0.0
    company = _num(row.get("company_score"), 50.0) or 50.0
    evidence = _num(row.get("evidence_score"), 50.0) or 50.0
    score = ((company - 50.0) / 50.0) * 0.65 + ((evidence - 50.0) / 50.0) * 0.35
    vol = _num((qrow or {}).get("GARCH_Vol"), None)
    if vol is None:
        beta = abs(_num((qrow or {}).get("Beta_to_SPY"), 1.0) or 1.0)
        vol = beta * 0.22
    vol = _clip(vol, 0.08, 1.25)
    calibrated_residual = vol * abs(ic) * score * 100.0
    if ic < 0:
        calibrated_residual *= -1.0
    coverage = _num((row.get("fundamental_underwriting") or {}).get("coverage"), 0.0) or 0.0
    confidence = _clip(0.25 + coverage * 0.35 + min(0.35, abs(ic) * 3.0), 0.20, 0.90)
    baseline_expected = raw_expected * (1.0 - confidence) + calibrated_residual * confidence
    learned_expected = _learned_expected_return(learned_forecast)
    learned_confidence = _clip(_num((learned_forecast or {}).get("model_confidence"), 0.0) or 0.0, 0.0, 0.65)
    if learned_expected is not None and learned_confidence > 0:
        expected = baseline_expected * (1.0 - learned_confidence) + learned_expected * learned_confidence
        forecast_source = "supervised_ranker_blend"
    else:
        expected = baseline_expected
        forecast_source = "deterministic_calibrated"
    return {
        "raw_expected_return_pct": round(raw_expected, 4),
        "calibrated_residual_return_pct": round(calibrated_residual, 4),
        "calibration_confidence": round(confidence, 4),
        "baseline_expected_return_pct": round(baseline_expected, 4),
        "learning_forecast_pct": round(learned_expected, 4) if learned_expected is not None else None,
        "learning_confidence": round(learned_confidence, 4),
        "forecast_source": forecast_source,
        "expected_return_pct": round(expected, 4),
        "instrument_vol": round(vol, 6),
    }


def _covariance(
    symbols: list[str],
    risk_rows: dict[str, dict[str, Any]],
    quant_rows: dict[str, dict[str, Any]],
) -> np.ndarray:
    factors = sorted(
        {
            factor
            for sym in symbols
            for factor in ((risk_rows.get(sym) or {}).get("exposures") or {})
        }
    )
    if not factors:
        return np.diag([(_num((quant_rows.get(sym) or {}).get("GARCH_Vol"), 0.35) or 0.35) ** 2 for sym in symbols])
    b = np.array(
        [
            [
                _clip(_num(((risk_rows.get(sym) or {}).get("exposures") or {}).get(f), 0.0) or 0.0, -8.0, 8.0)
                for f in factors
            ]
            for sym in symbols
        ],
        dtype=float,
    )
    b = np.nan_to_num(b, nan=0.0, posinf=8.0, neginf=-8.0)
    factor_var = np.diag([0.12**2 for _ in factors])
    specific = np.diag(
        [
            _clip(_num((quant_rows.get(sym) or {}).get("GARCH_Vol"), 0.35) or 0.35, 0.08, 1.25) ** 2
            for sym in symbols
        ]
    )
    with np.errstate(all="ignore"):
        sigma = b @ factor_var @ b.T + specific
    sigma = np.nan_to_num(sigma, nan=0.0, posinf=10.0, neginf=-10.0)
    sigma = (sigma + sigma.T) / 2.0
    min_eig = float(np.linalg.eigvalsh(sigma).min())
    if min_eig < 1e-7:
        sigma += np.eye(len(symbols)) * (1e-7 - min_eig)
    return sigma


def _factor_matrix(
    symbols: list[str],
    risk_rows: dict[str, dict[str, Any]],
) -> tuple[list[str], np.ndarray]:
    factors = [factor for factor in FACTOR_LIMITS if any(factor in ((risk_rows.get(sym) or {}).get("exposures") or {}) for sym in symbols)]
    matrix = np.array(
        [
            [
                _clip(_num(((risk_rows.get(sym) or {}).get("exposures") or {}).get(factor), 0.0) or 0.0, -8.0, 8.0)
                for sym in symbols
            ]
            for factor in factors
        ],
        dtype=float,
    )
    return factors, np.nan_to_num(matrix, nan=0.0, posinf=8.0, neginf=-8.0)


def _objective_expression(
    mode: str,
    alpha: np.ndarray,
    w: cp.Variable,
    current: np.ndarray,
    sigma: np.ndarray,
    risk_aversion: float,
) -> tuple[Any, str]:
    variance = cp.quad_form(w, sigma)
    active_variance = cp.quad_form(w - current, sigma)
    if mode == "kelly":
        return alpha @ w - 0.5 * variance, "kelly_growth_surrogate"
    if mode == "maximum_sharpe":
        return alpha @ w - risk_aversion * variance, "maximum_sharpe_convex_surrogate"
    if mode == "maximum_information_ratio":
        return alpha @ w - risk_aversion * active_variance, "maximum_information_ratio_convex_surrogate"
    return alpha @ w - risk_aversion * variance, "expected_alpha_minus_risk_penalty"


def _volatility_and_leverage(
    current: np.ndarray,
    sigma: np.ndarray,
    params: dict[str, Any],
) -> dict[str, Any]:
    with np.errstate(all="ignore"):
        variance = float(current @ sigma @ current) if len(current) else 0.0
    if not math.isfinite(variance):
        variance = 0.0
    current_vol = math.sqrt(max(0.0, variance))
    target_vol = float(params["target_annual_volatility"])
    raw_leverage = target_vol / current_vol if current_vol > 0 else 1.0
    leverage = _clip(raw_leverage, float(params["minimum_leverage"]), float(params["maximum_leverage"]))
    target_gross_limit = float(params["target_gross_weight"]) * leverage
    current_gross = float(current.sum())
    staged_floor = max(0.0, current_gross - float(params["max_daily_turnover"]))
    gross_limit = max(target_gross_limit, staged_floor)
    return {
        "current_annual_volatility": round(current_vol, 6),
        "target_annual_volatility": round(target_vol, 6),
        "raw_target_leverage": round(raw_leverage, 6),
        "applied_leverage": round(leverage, 6),
        "minimum_leverage": params["minimum_leverage"],
        "maximum_leverage": params["maximum_leverage"],
        "gross_weight_limit": round(gross_limit, 6),
        "target_gross_weight_limit": round(target_gross_limit, 6),
        "staged_by_turnover_limit": gross_limit > target_gross_limit,
        "policy": "Scale gross exposure toward target volatility within leverage bounds, staging the move when the daily turnover limit prevents immediate adjustment.",
    }


def _constraint_cap(row: dict[str, Any], current: float, default_cap: float) -> float:
    cap = min(default_cap, _num(row.get("max_allowed_weight"), default_cap) or default_cap)
    severity = str(row.get("constraint_severity") or "none")
    structure = row.get("price_structure") or {}
    if severity == "hard_stop":
        return current
    if severity == "size_cap":
        cap = max(current, min(cap, 0.04))
    if structure.get("status") == "ok" and structure.get("regime") != "bull":
        cap = current
    # Existing over-cap holdings are allowed to remain while the optimizer
    # recommends a buffered trim; forcing the entire breach into one solve can
    # make turnover/ticket constraints infeasible.
    return max(0.0, cap, current)


def _factor_hedges(
    optimized: dict[str, float],
    risk_rows: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    exposure: dict[str, float] = {}
    for sym, weight in optimized.items():
        for factor, value in ((risk_rows.get(sym) or {}).get("exposures") or {}).items():
            exposure[factor] = exposure.get(factor, 0.0) + weight * float(value or 0.0)
    hedge_map = {
        "MKTBETA": ("SPY", -1.0),
        "AIBETA": ("QQQ", -1.0),
        "MOM11M": ("MTUM", -1.0),
        "QUALITY_VALUE": ("QUAL", -1.0),
        "RESVOL": ("USMV", 1.0),
    }
    rows = []
    for factor, limit in FACTOR_LIMITS.items():
        value = exposure.get(factor, 0.0)
        if abs(value) <= limit or factor not in hedge_map:
            continue
        instrument, direction = hedge_map[factor]
        hedge_weight = min(0.15, abs(value) - limit)
        rows.append(
            {
                "factor": factor,
                "exposure_before": round(value, 4),
                "limit": limit,
                "instrument": instrument,
                "hedge_weight": round(direction * hedge_weight, 6),
                "purpose": f"Reduce {factor} exposure toward its configured budget.",
            }
        )
    return rows


def _optimize(
    *,
    gw: dict[str, float],
    rows: list[dict[str, Any]],
    risk_rows: dict[str, dict[str, Any]],
    quant_rows: dict[str, dict[str, Any]],
    alpha_gate: dict[str, Any],
    sizing_gate: dict[str, Any],
    learning_ranker: dict[str, Any] | None,
    limits: dict[str, Any],
) -> dict[str, Any]:
    candidates = [row for row in rows if row.get("symbol")]
    candidates.sort(key=lambda row: float(row.get("expected_return_pct") or -999), reverse=True)
    symbols = list(dict.fromkeys([*gw.keys(), *[str(r["symbol"]).upper() for r in candidates[:80]]]))
    rows_by_symbol = {str(row["symbol"]).upper(): row for row in candidates}
    n = len(symbols)
    if not n:
        return {"status": "unavailable", "reason": "no_symbols"}

    params = {**DEFAULTS, **limits}
    ic = _num(alpha_gate.get("ic_walk_forward_oos"), 0.0) or 0.0
    learning_forecasts = _learning_prediction_index(learning_ranker)
    calibrated = {
        sym: _score_to_forecast(
            rows_by_symbol.get(sym) or {},
            ic,
            quant_rows.get(sym),
            learning_forecasts.get(sym),
        )
        for sym in symbols
    }
    alpha = np.array([calibrated[sym]["expected_return_pct"] / 100.0 for sym in symbols])
    current = np.array([max(0.0, float(gw.get(sym) or 0.0)) for sym in symbols])
    current_weights = {sym: round(float(current[i]), 6) for i, sym in enumerate(symbols)}
    if not bool((sizing_gate or {}).get("sizing_allowed")):
        return {
            "status": "blocked",
            "reason": (sizing_gate or {}).get("reason") or "model_sizing_gate_blocked",
            "detail": (sizing_gate or {}).get("detail"),
            "sizing_gate": sizing_gate,
            "calibration": {
                "walk_forward_ic": round(ic, 6),
                "score_sign_corrected": bool(alpha_gate.get("score_sign_corrected")),
                "formula": "expected returns are diagnostic until IC, top/bottom, and MALV gates pass together",
                "supervised_ranker": _learning_ranker_summary(learning_ranker, learning_forecasts),
            },
            "constraints": {
                "long_only": True,
                "optimizer_sizing_gate": True,
                "model_sizing_requires": ["raw_ic_positive", "top_bottom_positive", "malv_healthy"],
            },
            "optimized_weights": current_weights,
            "calibrated_forecasts": calibrated,
            "actions": [],
            "proposed_trade_count": 0,
            "candidate_actions": [],
            "backlog": {
                "active_trade_count": 0,
                "total_absolute_gap_weight": 0.0,
                "adds": 0,
                "trims": 0,
                "law_of_motion": "Sizing is blocked; forecasts remain diagnostic until validation gates pass.",
            },
            "hedges": [],
            "hedge_suggestions": [],
        }
    sigma = _covariance(symbols, risk_rows, quant_rows)
    factors, factor_matrix = _factor_matrix(symbols, risk_rows)
    leverage = _volatility_and_leverage(current, sigma, params)
    caps = np.array(
        [
            _constraint_cap(
                rows_by_symbol.get(sym) or {},
                current[i],
                float(params["max_single_name_weight"]),
            )
            for i, sym in enumerate(symbols)
        ]
    )

    w = cp.Variable(n)
    trade = w - current
    objective_expression, objective_label = _objective_expression(
        str(params["objective_mode"]),
        alpha,
        w,
        current,
        sigma,
        float(params["risk_aversion"]),
    )
    objective = cp.Maximize(objective_expression)
    constraints = [
        w >= 0,
        w <= caps,
        cp.sum(w) <= float(leverage["gross_weight_limit"]),
        cp.norm1(trade) <= float(params["max_daily_turnover"]),
        trade <= float(params["max_one_ticket_delta"]),
        trade >= -float(params["max_one_ticket_delta"]),
    ]
    bucket_groups: dict[str, list[int]] = {}
    for i, sym in enumerate(symbols):
        bucket_groups.setdefault(str((rows_by_symbol.get(sym) or {}).get("bucket") or bucket_for(sym)), []).append(i)
    for indices in bucket_groups.values():
        constraints.append(cp.sum(w[indices]) <= float(params["max_bucket_weight"]))
    factor_constraint_rows = []
    for index, factor in enumerate(factors):
        current_exposure = float(factor_matrix[index] @ current)
        configured_limit = float(FACTOR_LIMITS[factor])
        feasible_limit = max(configured_limit, abs(current_exposure))
        constraints.extend(
            [
                factor_matrix[index] @ w <= feasible_limit,
                factor_matrix[index] @ w >= -feasible_limit,
            ]
        )
        factor_constraint_rows.append(
            {
                "factor": factor,
                "current_exposure": round(current_exposure, 6),
                "configured_limit": configured_limit,
                "solve_limit": round(feasible_limit, 6),
                "existing_breach_grandfathered": abs(current_exposure) > configured_limit,
            }
        )

    problem = cp.Problem(objective, constraints)
    solver_used = None
    for solver in ("CLARABEL", "OSQP", "SCS"):
        try:
            problem.solve(solver=solver, warm_start=True)
            if w.value is not None and problem.status in {"optimal", "optimal_inaccurate"}:
                solver_used = solver
                break
        except Exception:
            continue
    if w.value is None:
        return {"status": "error", "reason": f"solver_failed:{problem.status}"}

    optimized = {sym: round(max(0.0, float(w.value[i])), 6) for i, sym in enumerate(symbols)}
    actions = []
    for i, sym in enumerate(symbols):
        delta = optimized[sym] - current[i]
        if abs(delta) < 0.0005:
            continue
        actions.append(
            {
                "symbol": sym,
                "current_weight": round(float(current[i]), 6),
                "optimized_weight": optimized[sym],
                "delta_weight": round(float(delta), 6),
                "calibrated_expected_return_pct": calibrated[sym]["expected_return_pct"],
                "learning_forecast_pct": calibrated[sym].get("learning_forecast_pct"),
                "forecast_source": calibrated[sym].get("forecast_source"),
                "constraint_severity": (rows_by_symbol.get(sym) or {}).get("constraint_severity"),
            }
        )
    actions.sort(key=lambda row: abs(row["delta_weight"]), reverse=True)
    hedges = _factor_hedges(optimized, risk_rows)
    candidate_actions = [
        {
            "symbol": row["symbol"],
            "delta_weight": row["delta_weight"],
            "expected_return_pct": row["calibrated_expected_return_pct"],
            "forecast_source": row.get("forecast_source"),
            "constraint_severity": row.get("constraint_severity"),
        }
        for row in actions
    ]
    hedge_suggestions = [
        {
            "factor": row["factor"],
            "severity": "size_cap",
            "suggestion": f"{row['instrument']} hedge {row['hedge_weight']:+.2%}: {row['purpose']}",
            "top_contributors": [],
        }
        for row in hedges
    ]
    return {
        "status": "ok",
        "solver": solver_used,
        "objective": objective_label,
        "objective_mode": params["objective_mode"],
        "available_objective_modes": ["maximum_information_ratio", "maximum_sharpe", "kelly", "utility"],
        "objective_value": round(float(problem.value), 8) if problem.value is not None else None,
        "calibration": {
            "walk_forward_ic": round(ic, 6),
            "score_sign_corrected": bool(alpha_gate.get("score_sign_corrected")),
            "sizing_gate": sizing_gate,
            "formula": "expected residual return = volatility x validated IC x standardized company/evidence score, blended with scenario return",
            "supervised_ranker": _learning_ranker_summary(learning_ranker, learning_forecasts),
        },
        "constraints": {
            "long_only": True,
            "target_gross_weight": params["target_gross_weight"],
            "max_single_name_weight": params["max_single_name_weight"],
            "max_bucket_weight": params["max_bucket_weight"],
            "max_daily_turnover": params["max_daily_turnover"],
            "max_one_ticket_delta": params["max_one_ticket_delta"],
            "floor_ceiling_add_gate": True,
            "hard_stop_no_add": True,
            "optimizer_sizing_gate": True,
            "factor_neutrality_inside_optimizer": True,
            "factor_constraints": factor_constraint_rows,
        },
        "transaction_cost_assumption": "ignored_for_small_portfolio",
        "volatility_and_leverage": leverage,
        "optimized_weights": optimized,
        "calibrated_forecasts": calibrated,
        "actions": actions,
        "proposed_trade_count": len(actions),
        "candidate_actions": candidate_actions,
        "backlog": {
            "active_trade_count": len(actions),
            "total_absolute_gap_weight": round(sum(abs(row["delta_weight"]) for row in actions), 6),
            "adds": sum(1 for row in actions if row["delta_weight"] > 0),
            "trims": sum(1 for row in actions if row["delta_weight"] < 0),
            "law_of_motion": "Move from current to optimized weights subject to daily turnover, per-ticket limits, factor limits, and hard constraint gates.",
        },
        "hedges": hedges,
        "hedge_suggestions": hedge_suggestions,
        "covariance": {
            "method": "factor covariance plus symbol-specific volatility with PSD ridge",
            "symbol_count": n,
        },
    }


def _update_ledger(
    *,
    ledger: dict[str, Any],
    today: str,
    decisions: list[dict[str, Any]],
    prices: dict[str, Any],
    backlog: dict[str, Any],
    portfolio_id: str,
) -> dict[str, Any]:
    today_date = date.fromisoformat(today)
    existing = ledger.setdefault("decisions", [])
    by_id = {str(row.get("decision_id")): row for row in existing}
    for row in existing:
        created = row.get("as_of")
        sym = str(row.get("symbol") or "").upper()
        price = _num((prices.get(sym) or {}).get("last_price"), None)
        entry = _num(row.get("entry_price"), None)
        if entry is None and price is not None:
            row["entry_price"] = price
            row["entry_price_observed_on"] = today
            entry = price
        if not created or price is None or entry is None or entry <= 0:
            continue
        age = (today_date - date.fromisoformat(created)).days
        outcomes = row.setdefault("outcomes", {})
        for horizon in HORIZONS:
            if age >= horizon and str(horizon) not in outcomes:
                outcomes[str(horizon)] = {
                    "observed_on": today,
                    "return_pct": round((price / entry - 1.0) * 100.0, 4),
                }
    for decision in decisions:
        sym = str(decision.get("symbol") or "").upper()
        decision_id = f"{portfolio_id}:{today}:{sym}"
        price = _num((prices.get(sym) or {}).get("last_price"), None)
        if decision_id in by_id:
            prior = by_id[decision_id]
            if prior.get("entry_price") is None and price is not None:
                prior["entry_price"] = price
            continue
        existing.append(
            {
                "decision_id": decision_id,
                "portfolio_id": portfolio_id,
                "as_of": today,
                "symbol": sym,
                "entry_price": price,
                "entry_price_observed_on": today if price is not None else None,
                "current_weight": decision.get("current_weight"),
                "target_weight": decision.get("optimized_weight"),
                "delta_weight": decision.get("delta_weight"),
                "predicted_return_pct": decision.get("calibrated_expected_return_pct"),
                "outcomes": {},
            }
        )
    backlog_history = ledger.setdefault("backlog_history", [])
    backlog_snapshot = {
        "portfolio_id": portfolio_id,
        "as_of": today,
        "active_trade_count": backlog.get("active_trade_count"),
        "total_absolute_gap_weight": backlog.get("total_absolute_gap_weight"),
        "adds": backlog.get("adds"),
        "trims": backlog.get("trims"),
    }
    prior_backlog = next(
        (row for row in backlog_history if row.get("as_of") == today and row.get("portfolio_id") == portfolio_id),
        None,
    )
    if prior_backlog:
        prior_backlog.update(backlog_snapshot)
    else:
        backlog_history.append(backlog_snapshot)
    backlog_history.sort(key=lambda row: str(row.get("as_of") or ""))
    _save_ledger(ledger)
    portfolio_decisions = [row for row in existing if row.get("portfolio_id") == portfolio_id]
    portfolio_backlog_history = [row for row in backlog_history if row.get("portfolio_id") == portfolio_id]
    completed = [
        (row, outcome)
        for row in portfolio_decisions
        for outcome in (row.get("outcomes") or {}).values()
        if outcome.get("return_pct") is not None
    ]
    errors = [
        float(outcome["return_pct"]) - float(row.get("predicted_return_pct") or 0.0)
        for row, outcome in completed
    ]
    selection_hits = [
        1.0
        for row, outcome in completed
        if float(row.get("predicted_return_pct") or 0.0) * float(outcome["return_pct"]) > 0
    ]
    sizing_values = [
        abs(float(row.get("delta_weight") or 0.0)) * float(outcome["return_pct"])
        for row, outcome in completed
    ]
    hindsight = _hindsight_analysis(completed)
    return {
        "status": "learning" if completed else "collecting",
        "portfolio_id": portfolio_id,
        "decision_count": len(portfolio_decisions),
        "completed_outcome_count": len(completed),
        "selection_hit_rate": round(len(selection_hits) / len(completed), 4) if completed else None,
        "mean_forecast_error_pct": round(sum(errors) / len(errors), 4) if errors else None,
        "sizing_skill_contribution_pct": round(sum(sizing_values), 4) if sizing_values else None,
        "hindsight_portfolio": hindsight,
        "backlog_history_count": len(portfolio_backlog_history),
        "backlog_history": portfolio_backlog_history[-20:],
        "minimum_outcomes_for_recalibration": 20,
        "constraint_calibration": (
            "empirical_ready" if len(completed) >= 20 else "baseline_thresholds_until_20_completed_outcomes"
        ),
        "ledger_path": str(LEDGER_PATH),
    }


def _hindsight_analysis(completed: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    if not completed:
        return {
            "status": "collecting",
            "completed_observations": 0,
            "interpretation": "Needs realized decision outcomes before sizing skill can be separated from selection luck.",
        }
    predicted = np.array([float(row.get("predicted_return_pct") or 0.0) for row, _ in completed])
    realized = np.array([float(outcome.get("return_pct") or 0.0) for _, outcome in completed])
    sizes = np.array([abs(float(row.get("delta_weight") or 0.0)) for row, _ in completed])
    equal_weight_return = float(realized.mean())
    sized_return = float(np.average(realized, weights=sizes)) if float(sizes.sum()) > 0 else equal_weight_return
    perfect_weights = np.maximum(realized, 0.0)
    hindsight_return = float(np.average(realized, weights=perfect_weights)) if float(perfect_weights.sum()) > 0 else equal_weight_return
    sizing_edge = sized_return - equal_weight_return
    normalized_sizes = sizes / sizes.sum() if float(sizes.sum()) > 0 else np.repeat(1.0 / len(sizes), len(sizes))
    edge_contributions = (normalized_sizes - (1.0 / len(sizes))) * realized
    edge_standard_error = float(np.std(edge_contributions, ddof=1) / math.sqrt(len(edge_contributions))) if len(edge_contributions) >= 3 else None
    sizing_edge_z = sizing_edge / edge_standard_error if edge_standard_error and edge_standard_error > 0 else None
    luck_probability = math.erfc(abs(sizing_edge_z) / math.sqrt(2.0)) if sizing_edge_z is not None else None
    forecast_correlation = (
        float(np.corrcoef(predicted, realized)[0, 1])
        if len(completed) >= 3 and np.std(predicted) > 0 and np.std(realized) > 0
        else None
    )
    return {
        "status": "measured",
        "completed_observations": len(completed),
        "equal_weight_selection_return_pct": round(equal_weight_return, 4),
        "actual_sized_return_pct": round(sized_return, 4),
        "perfect_hindsight_return_pct": round(hindsight_return, 4),
        "sizing_edge_vs_equal_weight_pct": round(sizing_edge, 4),
        "sizing_edge_z_score": round(sizing_edge_z, 4) if sizing_edge_z is not None else None,
        "luck_probability_proxy": round(luck_probability, 4) if luck_probability is not None else None,
        "forecast_realized_correlation": round(forecast_correlation, 4) if forecast_correlation is not None else None,
        "skill_assessment": (
            "positive_sizing_evidence" if len(completed) >= 20 and sizing_edge > 0 and (forecast_correlation or 0) > 0 and (luck_probability or 1.0) <= 0.10
            else "negative_sizing_evidence" if len(completed) >= 20 and sizing_edge < 0 and (luck_probability or 1.0) <= 0.10
            else "insufficient_sample"
        ),
    }


def _realized_attribution(risk_model: dict[str, Any] | None) -> dict[str, Any]:
    attribution = dict((risk_model or {}).get("attribution") or {})
    if not attribution:
        return {"status": "unavailable", "reason": "no_factor_return_attribution"}
    actual = _num(attribution.get("actual_return_pct"), 0.0) or 0.0
    factor = _num(attribution.get("factor_contribution_pct"), 0.0) or 0.0
    residual = _num(attribution.get("residual_contribution_pct"), 0.0) or 0.0
    return {
        "status": "available",
        "horizon": attribution.get("horizon"),
        "actual_return_pct": round(actual, 4),
        "factor_pnl_pct": round(factor, 4),
        "idiosyncratic_pnl_pct": round(residual, 4),
        "unexplained_pnl_pct": round(_num(attribution.get("unexplained_pct"), 0.0) or 0.0, 4),
        "factor_share_of_explained_pct": round((abs(factor) / (abs(factor) + abs(residual))) * 100.0, 2) if factor or residual else None,
        "idiosyncratic_share_of_explained_pct": round((abs(residual) / (abs(factor) + abs(residual))) * 100.0, 2) if factor or residual else None,
        "factor_pnl_direction": "positive" if factor > 0 else "negative" if factor < 0 else "flat",
        "idiosyncratic_pnl_direction": "positive" if residual > 0 else "negative" if residual < 0 else "flat",
        "factors": attribution.get("factors") or [],
        "coverage_weight": attribution.get("coverage_weight"),
        "return_basis": attribution.get("return_basis") or "model_book_static_weights",
        "is_realized_pnl": bool(attribution.get("is_realized_pnl", False)),
        "horizon_label": attribution.get("horizon_label"),
        "interpretation": "Model book split: factors vs stock-specific. Not account P&L.",
    }


def build_portfolio_construction_block(
    *,
    gw: dict[str, float],
    model_targets: dict[str, Any] | None,
    risk_model: dict[str, Any] | None,
    quant: dict[str, Any] | None,
    prices: dict[str, Any],
    risk: dict[str, Any],
    today: str,
    portfolio_id: str = "portfolio",
    portfolio_label: str = "Portfolio",
    learning_ranker: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = _target_rows(model_targets)
    risk_rows = _risk_symbol_index(risk_model)
    qrows = _quant_index(quant)
    active_learning_ranker = learning_ranker if learning_ranker is not None else load_supervised_ranker_artifact()
    active_contextual_bandit = load_contextual_bandit_artifact()
    limits = {**DEFAULTS, **(risk.get("limits") or {}), **(risk.get("optimizer") or {})}
    sizing_gate = _optimizer_sizing_gate(quant)
    optimizer = _optimize(
        gw=gw,
        rows=rows,
        risk_rows=risk_rows,
        quant_rows=qrows,
        alpha_gate=(quant or {}).get("alpha_gate") or {},
        sizing_gate=sizing_gate,
        learning_ranker=active_learning_ranker,
        limits=limits,
    )
    ledger = _load_ledger()
    row_index = {str(row.get("symbol") or "").upper(): row for row in rows}
    decisions = list(optimizer.get("actions") or [])
    if not decisions and optimizer.get("status") != "blocked":
        decisions = [
            {
                "symbol": sym,
                "current_weight": 0.0,
                "optimized_weight": round(float(gw.get(sym) or 0.0), 6),
                "delta_weight": round(float(gw.get(sym) or 0.0), 6),
                "calibrated_expected_return_pct": _num(row_index.get(sym, {}).get("expected_return_pct"), 0.0) or 0.0,
            }
            for sym in gw
            if float(gw.get(sym) or 0.0) > 0.0005
        ]
    for decision in decisions:
        sym = str(decision.get("symbol") or "").upper()
        if decision.get("calibrated_expected_return_pct") is None:
            decision["calibrated_expected_return_pct"] = _num(
                row_index.get(sym, {}).get("expected_return_pct"),
                0.0,
            ) or 0.0

    learning = _update_ledger(
        ledger=ledger,
        today=today,
        decisions=decisions,
        prices=prices,
        backlog=optimizer.get("backlog") or {},
        portfolio_id=portfolio_id,
    )
    learning = dict(learning)
    learning["supervised_ranker"] = _learning_ranker_summary(
        active_learning_ranker,
        _learning_prediction_index(active_learning_ranker),
    )
    learning["contextual_bandit"] = _contextual_bandit_summary(active_contextual_bandit)
    attribution = _realized_attribution(risk_model)
    return {
        "as_of": today,
        "version": "2026-06-portfolio-construction-v1",
        "portfolio_id": portfolio_id,
        "portfolio_label": portfolio_label,
        "portfolio_weight": round(sum(gw.values()), 6),
        "cash_weight": round(max(0.0, 1.0 - sum(gw.values())), 6),
        "status": optimizer.get("status"),
        "optimizer": optimizer,
        "learning": learning,
        "realized_attribution": attribution,
        "implementation": {
            "centralized_signal_aggregation": True,
            "transaction_cost_proxies": False,
            "transaction_cost_policy": "ignored_for_small_portfolio",
            "dynamic_trade_backlog": True,
            "persistent_backlog_history": True,
            "factor_hedge_weights": True,
            "factor_neutrality_inside_optimizer": True,
            "selection_vs_sizing_outcome_tracking": True,
            "factor_vs_idiosyncratic_pnl_attribution": attribution.get("status") == "available",
            "live_market_impact_model": False,
            "hindsight_portfolio_analysis": True,
            "alternate_objectives_sharpe_ir_kelly": True,
            "intertemporal_volatility_and_leverage": True,
            "live_execution": False,
        },
    }
