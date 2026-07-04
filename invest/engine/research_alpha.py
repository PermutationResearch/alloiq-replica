"""Research / 3-12m alpha desk — scenarios and ranks from live public inputs."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from invest.config import bucket_for
from invest.engine.consensus import SymbolConsensus
from invest.engine.ideas import BUCKET_RESEARCH_QUESTIONS
from invest.engine.scoring import SymbolScore, score_symbol
from invest.engine.sizing import BUCKET_FALSIFIERS, BUCKET_RISKS, TradeAction, bucket_copy
from invest.finra_flow import resolve_flow_signal
from invest.quant.validation import evaluate_model_sizing_gate
from invest.thesis_buckets import AI_THESIS_BUCKETS, bucket_label, bucket_market_sector, normalize_bucket, thesis_bucket_taxonomy

ROOT = Path(__file__).resolve().parent.parent.parent

BASELINE_DRAWDOWN_RISK_RETURN_PENALTY = 0.18

BUCKET_THESIS = {
    "ai_platforms": (
        "Platform leaders can compound if AI usage converts into durable revenue, "
        "retention, and operating leverage."
    ),
    "semis_ai_hardware": (
        "AI hardware and networking names benefit when hyperscaler capex converts into "
        "orders, backlog, and pricing power."
    ),
    "ai_datacenter_compute": (
        "GPU cloud and data-center capacity can compound if utilization, customer quality, "
        "and financing terms hold."
    ),
    "ai_power_infrastructure": (
        "Datacenter power, thermal, and grid equipment names benefit when AI buildout "
        "converts into orders, backlog, and pricing power."
    ),
    "ai_utilities_generation": (
        "Utilities and power generators can re-rate when contracted AI-load demand "
        "converts into durable, regulated, or long-duration revenue."
    ),
    "ai_energy_services": (
        "Energy services and commodity-linked names are cyclical; size only when demand, "
        "pricing, and balance-sheet support the thesis."
    ),
    "ai_software": (
        "Software winners need AI features to show up in NRR, pricing power, or gross margin "
        "within two quarters."
    ),
    "ai_financials": (
        "Financials need AI efficiency to appear in unit economics or loss ratios, not only narrative."
    ),
    "disrupted_incumbents": (
        "Disrupted incumbents are short-duration trades unless a credible AI turnaround path appears."
    ),
    "unmapped": "Thesis bucket is unclear; map the name before sizing.",
}

MODEL_TARGET_CONSTRAINTS = {
    "weak_evidence": {
        "label": "Weak Evidence",
        "description": "Signal breadth or evidence score is too thin for unconstrained sizing.",
        "severity": "review_required",
    },
    "valuation_support_weak": {
        "label": "Valuation Support Weak",
        "description": "Valuation or price-action support does not justify a larger model target.",
        "severity": "size_cap",
    },
    "low_expected_return": {
        "label": "Low Expected Return",
        "description": "Risk-adjusted 3-12m expected return is below the sizing hurdle.",
        "severity": "hard_stop",
    },
    "bottom_up_evidence_floor": {
        "label": "Company/Price Evidence Gate",
        "description": "Fundamental company score or floor/ceiling price structure is below the gate for size increases.",
        "severity": "review_required",
    },
    "company_review_required": {
        "label": "Company Review Required",
        "description": "Company layer is not strong enough to pass without deeper review.",
        "severity": "review_required",
    },
    "company_deterioration": {
        "label": "Company Deterioration",
        "description": "Company score or trailing return profile shows deterioration.",
        "severity": "hard_stop",
    },
    "sector_headwind": {
        "label": "Sector Headwind",
        "description": "Sector setup is below the gate for normal risk-budget sizing.",
        "severity": "size_cap",
    },
    "flow_headwind": {
        "label": "Flow Headwind",
        "description": "FINRA TRF flow band is Sell or weak DPI; buy-side pressure does not support size increases.",
        "severity": "size_cap",
    },
    "flow_tailwind": {
        "label": "Flow Tailwind",
        "description": "FINRA TRF flow band is Buy with supportive DPI — mild positive overlay on scenarios and sizing.",
        "severity": "informational",
    },
}

CONSTRAINT_SEVERITY_LABELS = {
    "hard_stop": "Hard Stop",
    "size_cap": "Size Cap",
    "review_required": "Review Required",
    "informational": "Informational",
}


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _score_higher(value: float | None, low: float, high: float) -> float | None:
    if value is None:
        return None
    if high <= low:
        return None
    return _clip((value - low) / (high - low) * 100.0, 0.0, 100.0)


def _score_lower(value: float | None, good: float, bad: float) -> float | None:
    if value is None:
        return None
    if bad <= good:
        return None
    return _clip((bad - value) / (bad - good) * 100.0, 0.0, 100.0)


def _mean_present(values: list[float | None]) -> tuple[float, int]:
    present = [float(v) for v in values if v is not None]
    if not present:
        return 50.0, 0
    return sum(present) / len(present), len(present)


def _fundamental_underwriting(quant_row: dict[str, Any] | None) -> dict[str, Any]:
    """Build a real company-underwriting score from processed quant fundamentals."""
    if not quant_row:
        return {
            "status": "missing",
            "score": 50.0,
            "coverage": 0.0,
            "available_metric_count": 0,
            "max_metric_count": 26,
            "subscores": {},
            "metrics": {},
            "summary": "No processed quant fundamentals available for this name.",
        }

    metrics = {
        "sales_growth_ttm": _as_float(quant_row.get("Sales_Growth_TTM")),
        "sales_growth_yoy": _as_float(quant_row.get("Sales_Growth_YOY")),
        "revenue_growth_5y": _as_float(quant_row.get("Revenue_Growth_Rate_5y")),
        "earnings_growth_ttm": _as_float(quant_row.get("Earnings_Growth_TTM")),
        "fcf_growth_ttm": _as_float(quant_row.get("FCF_Growth_TTM")),
        "gross_margin": _as_float(quant_row.get("Gross_Profit_Margin")),
        "operating_margin": _as_float(quant_row.get("Operating_Margin")),
        "net_margin": _as_float(quant_row.get("Net_Profit_Margin")),
        "fcf_yield": _as_float(quant_row.get("FCF_Yield")),
        "fcf_to_net_income": _as_float(quant_row.get("FCF_to_Net_Income")),
        "roic": _as_float(quant_row.get("ROIC")),
        "cash_roic": _as_float(quant_row.get("Cash_ROIC")),
        "roa": _as_float(quant_row.get("ROA")),
        "roe": _as_float(quant_row.get("ROE")),
        "piotroski": _as_float(quant_row.get("Piotroski_F-Score")),
        "current_ratio": _as_float(quant_row.get("Current_Ratio")),
        "quick_ratio": _as_float(quant_row.get("Quick_Ratio")),
        "debt_ratio": _as_float(quant_row.get("Debt_Ratio")),
        "liabilities_to_equity": _as_float(quant_row.get("Liabilities_to_Equity")),
        "interest_coverage": _as_float(quant_row.get("Interest_Coverage")),
        "asset_turnover": _as_float(quant_row.get("Asset_Turnover")),
        "capex_to_dep_amor": _as_float(quant_row.get("CapEx_to_DepAmor")),
        "ps_ratio": _as_float(quant_row.get("PS_Ratio")),
        "pe_ratio": _as_float(quant_row.get("PE_Ratio")),
        "earnings_yield": _as_float(quant_row.get("Earnings_Yield")),
        "free_cash_flow": _as_float(quant_row.get("Free_Cash_Flow")),
    }

    growth_score, growth_n = _mean_present(
        [
            _score_higher(metrics["sales_growth_ttm"], -10, 30),
            _score_higher(metrics["sales_growth_yoy"], -10, 30),
            _score_higher(metrics["revenue_growth_5y"], -5, 25),
            _score_higher(metrics["earnings_growth_ttm"], -20, 35),
            _score_higher(metrics["fcf_growth_ttm"], -25, 40),
        ]
    )
    margin_score, margin_n = _mean_present(
        [
            _score_higher(metrics["gross_margin"], 20, 75),
            _score_higher(metrics["operating_margin"], 0, 35),
            _score_higher(metrics["net_margin"], -5, 25),
        ]
    )
    cash_score, cash_n = _mean_present(
        [
            _score_higher(metrics["fcf_yield"], -5, 8),
            _score_higher(metrics["fcf_to_net_income"], 0, 1.5),
            _score_higher(metrics["cash_roic"], -5, 25),
            _score_higher(metrics["free_cash_flow"], -1, 1),
        ]
    )
    balance_score, balance_n = _mean_present(
        [
            _score_higher(metrics["current_ratio"], 0.6, 2.5),
            _score_higher(metrics["quick_ratio"], 0.4, 2.0),
            _score_lower(metrics["debt_ratio"], 0.25, 0.85),
            _score_lower(metrics["liabilities_to_equity"], 0.4, 3.5),
            _score_higher(metrics["interest_coverage"], 0, 12),
        ]
    )
    capital_score, capital_n = _mean_present(
        [
            _score_higher(metrics["roic"], -5, 25),
            _score_higher(metrics["roa"], -2, 15),
            _score_higher(metrics["roe"], 0, 30),
            _score_higher(metrics["asset_turnover"], 0.1, 1.2),
            _score_higher(metrics["piotroski"], 2, 8),
            _score_lower(metrics["capex_to_dep_amor"], 0.5, 4.0),
        ]
    )
    valuation_score, valuation_n = _mean_present(
        [
            _score_higher(metrics["earnings_yield"], -3, 8),
            _score_higher(metrics["fcf_yield"], -5, 8),
            _score_lower(metrics["ps_ratio"], 2, 18),
            _score_lower(metrics["pe_ratio"], 12, 70),
        ]
    )

    subscores = {
        "growth": round(growth_score, 2),
        "margins": round(margin_score, 2),
        "cash_generation": round(cash_score, 2),
        "balance_sheet": round(balance_score, 2),
        "capital_efficiency": round(capital_score, 2),
        "valuation_support": round(valuation_score, 2),
    }
    score = (
        subscores["growth"] * 0.20
        + subscores["margins"] * 0.15
        + subscores["cash_generation"] * 0.20
        + subscores["balance_sheet"] * 0.15
        + subscores["capital_efficiency"] * 0.20
        + subscores["valuation_support"] * 0.10
    )
    available = growth_n + margin_n + cash_n + balance_n + capital_n + valuation_n
    max_metrics = 27
    coverage = available / max_metrics
    if coverage < 0.35:
        score = score * 0.65 + 50.0 * 0.35

    strongest = max(subscores.items(), key=lambda kv: kv[1])
    weakest = min(subscores.items(), key=lambda kv: kv[1])
    return {
        "status": "ok" if available else "missing",
        "score": round(_clip(score, 0, 100), 2),
        "coverage": round(coverage, 3),
        "available_metric_count": available,
        "max_metric_count": max_metrics,
        "subscores": subscores,
        "metrics": {k: round(v, 4) for k, v in metrics.items() if v is not None},
        "summary": (
            f"Fundamental score {score:.0f}/100 from {available}/{max_metrics} metrics; "
            f"strongest {strongest[0].replace('_', ' ')} ({strongest[1]:.0f}), "
            f"weakest {weakest[0].replace('_', ' ')} ({weakest[1]:.0f})."
        ),
    }


def _load_theme_symbols() -> set[str]:
    path = ROOT / "config" / "quant_theme_universe.yaml"
    if not path.exists():
        return set()
    data = yaml.safe_load(path.read_text()) or {}
    symbols: set[str] = set()
    for row in data.get("supplemental_by_bucket", {}).values():
        symbols.update(str(s).upper() for s in row or [])
    for row in data.get("datacenter_supply_chain", []) or []:
        symbols.add(str(row).upper())
    return symbols


def _quant_index(quant: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if quant.get("status") != "ok":
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in quant.get("rankings") or []:
        sym = str(row.get("Ticker") or row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _top_ir_index(quant: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if quant.get("status") != "ok":
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in quant.get("top_ir_book") or []:
        sym = str(row.get("symbol") or row.get("Ticker") or "").upper()
        if sym:
            out[sym] = row
    return out


def _quant_risk_adjusted_points(top_ir_row: dict[str, Any] | None) -> float:
    if not top_ir_row:
        return 0.0
    ir = _as_float(top_ir_row.get("ir"))
    if ir is None or ir <= 0:
        return 0.0
    rank = int(_as_float(top_ir_row.get("rank")) or 20)
    rank_points = _clip((21 - rank) / 20.0, 0.0, 1.0) * 4.0
    ir_points = _clip(ir * 1.6, 0.0, 4.0)
    weight = _as_float(top_ir_row.get("risk_book_weight"))
    weight_points = _clip(float(weight or 0.0) * 25.0, 0.0, 1.0)
    return round(_clip(rank_points + ir_points + weight_points, 0.0, 8.0), 2)


def _fetched_sector(quant_row: dict[str, Any] | None) -> str | None:
    if not quant_row:
        return None
    sector = quant_row.get("sector") or quant_row.get("Sector")
    if sector is None:
        return None
    sector = str(sector).strip()
    return sector or None


def _clip_return_pct(pct: float | None, *, low: float = -45.0, high: float = 85.0) -> float | None:
    if pct is None or math.isnan(float(pct)):
        return None
    return _clip(float(pct), low, high)


def _annualize_trailing(pct: float | None, trading_days: int) -> float | None:
    clipped = _clip_return_pct(pct, low=-50.0, high=80.0)
    if clipped is None or trading_days <= 0:
        return None
    r = clipped / 100.0
    try:
        return _clip((math.pow(1.0 + r, 252.0 / trading_days) - 1.0) * 100.0, -40.0, 90.0)
    except (ValueError, OverflowError):
        return None


def _bucket_sector_scores(scores: list[SymbolScore], macro: dict[str, Any]) -> dict[str, float]:
    macro_scores = macro.get("scores") or {}
    ai_mom = float(macro_scores.get("ai_momentum") or 0)
    risk_mom = float(macro_scores.get("risk_momentum") or 0)
    macro_tilt = _clip((ai_mom - risk_mom) * 2.5, -12, 12)

    by_bucket: dict[str, list[float]] = {}
    for s in scores:
        by_bucket.setdefault(normalize_bucket(s.bucket), []).append(s.score)

    sector: dict[str, float] = {}
    for bucket, vals in by_bucket.items():
        base = sum(vals) / len(vals) if vals else 45.0
        if bucket in AI_THESIS_BUCKETS:
            base += macro_tilt
        if bucket == "disrupted_incumbents":
            base -= 8.0
        if bucket == "unmapped":
            base -= 12.0
        sector[bucket] = round(_clip(base, 0, 100), 2)
    return sector


def _company_reason(score: SymbolScore, quant_row: dict[str, Any] | None) -> str:
    comps = score.score_components or {}
    weakest = min(comps.items(), key=lambda kv: kv[1], default=("signal", 0))
    weak_label = str(weakest[0]).replace("_", " ")
    events = ", ".join(score.event_types[:3]) if score.event_types else "no active catalyst tags"
    alpha = quant_row.get("Alpha_Score") if quant_row else None
    if score.score >= 62:
        lead = f"{score.symbol} company work is constructive; watch {weak_label} as the soft spot"
    else:
        lead = f"{score.symbol} needs more company proof; weakest area is {weak_label}"
    parts = [lead]
    if score.put_heavy:
        parts.append("put-heavy 13F positioning")
    if events:
        parts.append(f"while {events} is active")
    if alpha is not None:
        parts.append(f"(quant alpha score {float(alpha):.2f})")
    return "; ".join(parts) + "."


def _company_reason_with_fundamentals(
    score: SymbolScore,
    quant_row: dict[str, Any] | None,
    underwriting: dict[str, Any],
) -> str:
    base = _company_reason(score, quant_row)
    if underwriting.get("status") != "ok":
        return f"{base} Processed fundamental underwriting is not available yet."
    return f"{base} {underwriting.get('summary')}"


def _sector_setup(bucket: str, sector_score: float) -> str:
    bucket_id = normalize_bucket(bucket)
    theme = bucket_label(bucket_id)
    detail = bucket_copy(BUCKET_RISKS, bucket_id, default_key="unmapped")
    if sector_score >= 55:
        return (
            f"{theme} is a tailwind; sizing can use the normal risk budget subject to single-name and bucket caps. "
            f"{detail}"
        )
    if sector_score < 45:
        return (
            f"{theme} is a headwind, so target size is capped even if company work is constructive. "
            f"{detail}"
        )
    return f"{theme} has a mixed sector setup, so size should stay conservative until the bucket improves. {detail}"


def _catalyst_clock(score: SymbolScore) -> str:
    if not score.event_types:
        return "No active catalyst tags on the tape."
    return f"Active catalyst tape: {', '.join(score.event_types[:4])}"


def _valuation_setup(score: SymbolScore) -> str:
    if "valuation_reset" in score.event_types:
        return "Valuation reset events are on the tape; size only with clear catalyst quality."
    if score.five_day_pct is not None and score.five_day_pct > 15:
        return "Price has moved quickly; sizing should depend on catalyst quality and downside control."
    return "Valuation setup is neutral; sizing should depend on catalyst quality and downside control."


def _attach_research_sizing_notes(row: dict[str, Any]) -> None:
    delta = float(row.get("recommended_delta_weight") or 0.0)
    target = float(row.get("model_target_weight") or 0.0)
    risk_adj = float(row.get("risk_adjusted_return_pct") or 0.0)
    sector_gate = bool(row.get("sector_gate_active"))
    company_review = bool(row.get("company_review_required"))

    if target <= 0.0005 or row.get("verdict") == "avoid":
        row["sizing_note"] = "Model target is flat after constraints; no standalone allocation."
    elif abs(delta) < 0.0005:
        row["sizing_note"] = "Model target is inside the no-trade buffer from a zero book start."
    else:
        row["sizing_note"] = (
            f"Model-only target {target * 100:.1f}% from a zero book start; "
            "not compared to any live portfolio sleeve."
        )

    if delta > 0.0005:
        row["increase_size_if"] = (
            "Model target clears the no-trade buffer; add only if catalyst quality and downside control hold."
        )
    elif not sector_gate and not company_review and risk_adj > 12 and target > 0.0005:
        row["increase_size_if"] = "Company proof, sector setup, and risk-adjusted return remain constructive."
    else:
        row["increase_size_if"] = "No current note."

    row["decrease_size_if"] = "No current note."


def _quant_instrument_vol(quant_row: dict[str, Any] | None, risk: dict[str, Any]) -> float:
    params = risk.get("carver") or {}
    vol_floor = float(params.get("vol_floor", 0.08))
    vol = _as_float(quant_row.get("GARCH_Vol") if quant_row else None)
    if vol is None and quant_row:
        beta = _as_float(quant_row.get("Beta_to_SPY"))
        if beta is not None:
            vol = abs(beta) * 0.22
    if vol is None:
        vol = 0.30
    return max(vol, vol_floor)


def _combined_carver_model_forecast(
    *,
    carver_forecast: float,
    company_score: float,
    sector_score: float,
    risk_adj: float,
    quant_row: dict[str, Any] | None,
    risk: dict[str, Any],
    flow_row: dict[str, Any] | None = None,
) -> float:
    cap = float((risk.get("carver") or {}).get("forecast_cap", 20.0))
    components = [
        _clip(carver_forecast, -cap, cap),
        _clip((company_score - 50.0) / 2.5, -cap, cap),
        _clip((sector_score - 50.0) / 3.0, -cap, cap),
        _clip(risk_adj / 2.0, -cap, cap),
        _flow_carver_component(flow_row, cap),
    ]
    quant_quality = _as_float(quant_row.get("Quality_Value_Score") if quant_row else None)
    if quant_quality is not None:
        components.append(_clip(quant_quality * 5.0, -cap, cap))
    return round(_clip(sum(components) / len(components), -cap, cap), 2)


def _constraint_detail(key: str, trigger: str) -> dict[str, str]:
    meta = MODEL_TARGET_CONSTRAINTS[key]
    severity = str(meta.get("severity") or "informational")
    return {
        "key": key,
        "label": meta["label"],
        "description": meta["description"],
        "severity": severity,
        "severity_label": CONSTRAINT_SEVERITY_LABELS.get(severity, severity.replace("_", " ").title()),
        "trigger": trigger,
    }


def _first_constraint_by_severity(constraints: list[dict[str, str]]) -> str:
    order = {"hard_stop": 0, "size_cap": 1, "review_required": 2, "informational": 3}
    if not constraints:
        return "none"
    return min((c.get("severity") or "informational" for c in constraints), key=lambda s: order.get(s, 9))


def _attach_model_target_constraints(row: dict[str, Any]) -> None:
    constraints: list[dict[str, str]] = []
    evidence = float(row.get("evidence_score") or 0.0)
    signal_count = int(row.get("signal_family_count") or 0)
    risk_adj = float(row.get("risk_adjusted_return_pct") or 0.0)
    company = float(row.get("company_score") or 0.0)
    sector = float(row.get("sector_score") or 0.0)
    return_63d = row.get("return_63d_pct")
    return_1y = row.get("return_1y_pct")
    recent_63d = float(return_63d) if return_63d is not None else None
    recent_1y = float(return_1y) if return_1y is not None else None
    delta = float(row.get("recommended_delta_weight") or 0.0)
    target = float(row.get("model_target_weight") or 0.0)
    current = float(row.get("current_weight") or 0.0)
    structure = row.get("price_structure") or {}
    structure_regime = str(structure.get("regime") or "unknown")
    structure_ok = structure_regime == "bull"

    if evidence < 45 or signal_count < 2:
        constraints.append(
            _constraint_detail("weak_evidence", f"evidence {evidence:.0f}/100; signal families {signal_count}")
        )
    if delta > 0.0005 and ("neutral" in str(row.get("valuation_setup") or "").lower() or recent_63d and recent_63d > 20):
        constraints.append(
            _constraint_detail("valuation_support_weak", "size-up needs stronger valuation support")
        )
    if risk_adj < 8:
        constraints.append(
            _constraint_detail("low_expected_return", f"risk-adjusted expected return {risk_adj:.1f}%")
        )
    if company < 55 or not structure_ok:
        if structure.get("status") == "ok":
            trigger = f"company score {company:.0f}/100; floor/ceiling regime {structure_regime}"
        else:
            trigger = f"company score {company:.0f}/100; floor/ceiling regime unavailable"
        constraints.append(_constraint_detail("bottom_up_evidence_floor", trigger))
    if delta > 0.0005 and structure.get("status") == "ok" and structure_regime != "bull":
        constraints.append(
            _constraint_detail("bottom_up_evidence_floor", f"add blocked while floor/ceiling regime is {structure_regime}")
        )
    flow_ctx = row.get("flow_context") or {}
    flow_signal = str(flow_ctx.get("flow_signal") or "Neutral").strip().title()
    flow_strength = float(row.get("flow_strength") or 0.0)
    if flow_signal == "Sell" or flow_strength <= -0.35:
        dpi = flow_ctx.get("flow_dpi_pct")
        dpi_note = f"DPI {float(dpi):.1f}%" if dpi is not None else "weak TRF band"
        constraints.append(_constraint_detail("flow_headwind", f"TRF flow is {flow_signal} ({dpi_note})"))
    elif flow_signal == "Buy" and flow_strength >= 0.35:
        constraints.append(_constraint_detail("flow_tailwind", "TRF buy-side pressure supports the scenario overlay"))
    if bool(row.get("company_review_required")):
        constraints.append(
            _constraint_detail("company_review_required", f"company score {company:.0f}/100 is below review threshold")
        )
    if company < 50 or (recent_63d is not None and recent_63d < -15) or (recent_1y is not None and recent_1y < -25):
        constraints.append(_constraint_detail("company_deterioration", "company layer or trailing return profile is weakening"))
    if bool(row.get("sector_gate_active")) or sector < 48:
        constraints.append(_constraint_detail("sector_headwind", f"sector score {sector:.0f}/100"))

    row["constraints"] = [c["key"] for c in constraints]
    row["constraint_details"] = constraints
    row["constraint_count"] = len(constraints)
    row["constraint_severity"] = _first_constraint_by_severity(constraints)
    if constraints:
        row["constraint_summary"] = ", ".join(c["label"] for c in constraints[:3])
    elif target > current + 0.0005:
        row["constraint_summary"] = "No active constraint; target increase still requires execution discipline."
    else:
        row["constraint_summary"] = "No active constraint."


def _distance_to_level_pct(structure: dict[str, Any]) -> float | None:
    close = structure.get("last_close")
    if close is None:
        return None
    close_f = float(close)
    if close_f <= 0:
        return None
    regime = structure.get("regime")
    level = structure.get("floor") if regime == "bull" else structure.get("ceiling")
    if level is None:
        return None
    level_f = float(level)
    if level_f <= 0:
        return None
    return round(((close_f / level_f) - 1.0) * 100.0, 2)


def _recommendation_confidence_score(row: dict[str, Any], sources: list[str]) -> int:
    evidence = float(row.get("evidence_score") or 0.0)
    company = float(row.get("company_score") or 0.0)
    sector = float(row.get("sector_score") or 0.0)
    signal_count = int(row.get("signal_family_count") or 0)
    manager_count = int(row.get("manager_count") or 0)
    structure = row.get("price_structure") or {}
    score = (
        28.0
        + evidence * 0.22
        + company * 0.18
        + sector * 0.12
        + min(12.0, signal_count * 3.0)
        + min(10.0, manager_count * 1.5)
        + min(8.0, max(0, len(sources) - 1) * 2.0)
    )
    if structure.get("status") == "ok":
        score += 4.0
    if row.get("constraint_severity") == "hard_stop":
        score -= 10.0
    elif row.get("constraint_severity") == "size_cap":
        score -= 5.0
    elif row.get("constraint_severity") == "review_required":
        score -= 2.0
    return int(round(_clip(score, 15.0, 95.0)))


def _attach_investor_context(row: dict[str, Any], *, today: str, quant_sizing_ok: bool) -> None:
    current = float(row.get("current_weight") or 0.0)
    target = float(row.get("model_target_weight") or 0.0)
    max_allowed = float(row.get("max_allowed_weight") or 0.0)
    structure = row.get("price_structure") or {}
    floor_downside = None
    floor_impact = None
    impact_weight = target if current <= 0.0005 and target > 0 else current
    impact_basis = "model_target_weight" if impact_weight == target and target > 0 else "current_weight"
    distance_to_level = _distance_to_level_pct(structure)
    close = structure.get("last_close")
    floor = structure.get("floor")
    if close is not None and floor is not None and float(close) > 0:
        floor_downside = round(((float(floor) / float(close)) - 1.0) * 100.0, 2)
        floor_impact = round(impact_weight * floor_downside, 2)
        if abs(floor_impact) < 0.005:
            floor_impact = 0.0
    max_add = round(max(0.0, max_allowed - current), 6)
    constraints = row.get("constraint_details") or []
    if row.get("constraint_severity") == "hard_stop":
        why_not_larger = "Hard-stop constraint is active."
    elif row.get("constraint_severity") == "size_cap":
        why_not_larger = "Sizing is capped until sector, valuation, or risk controls improve."
    elif row.get("constraint_severity") == "review_required":
        why_not_larger = "Company evidence needs review before a larger target."
    elif target >= max_allowed and max_allowed > 0:
        why_not_larger = "Target is already at the current max allowed weight."
    else:
        why_not_larger = "No active cap beyond execution discipline and portfolio limits."

    sources = ["research-alpha"]
    if row.get("carver_forecast") is not None:
        sources.append("carver_sizing")
    if row.get("quant_alpha_score") is not None:
        sources.append("quant")
    if row.get("flow_context"):
        sources.append("flow")
    if int(row.get("manager_count") or 0) > 0:
        sources.append("13f_consensus")
    confidence = _recommendation_confidence_score(row, sources)

    row["investor_risk"] = {
        "downside_to_floor_pct": floor_downside,
        "portfolio_impact_to_floor_pct": floor_impact,
        "portfolio_impact_weight": round(impact_weight, 6),
        "portfolio_impact_basis": impact_basis,
        "downside_to_stop_pct": None,
        "portfolio_impact_to_stop_pct": None,
        "distance_to_floor_or_ceiling_pct": distance_to_level,
        "max_add_weight": max_add,
        "why_not_larger": why_not_larger,
        "active_constraint_severity": row.get("constraint_severity"),
        "constraint_count": len(constraints),
        "crowding": {
            "manager_count": row.get("manager_count"),
            "peer_avg_weight": row.get("peer_avg_weight"),
        },
    }
    row["recommendation_provenance"] = {
        "as_of": today,
        "model_version": "2026-05-research-alpha-v1",
        "target_model_version": "2026-05-model-targets-v1",
        "confidence_score": confidence,
        "sources": sources,
        "source_freshness": "current_snapshot",
        "source_freshness_detail": {
            "research_alpha": today,
            "price": "current_snapshot" if structure.get("status") == "ok" else "return_proxy_only",
            "flow": "current_snapshot" if row.get("flow_context") else "not_available",
            "quant": "current_snapshot" if row.get("quant_alpha_score") is not None else "not_available",
            "portfolio": "not_used_for_research_alpha",
        },
        "price_coverage": "ohlc" if structure.get("status") == "ok" else "return_proxy_only",
        "quant_sizing_allowed": quant_sizing_ok,
        "changed_since_last_run": {
            "status": "not_tracked",
            "target_delta_weight": round(target - current, 6),
            "detail": "Snapshot target delta is shown; prior-run target diff is not yet persisted.",
        },
    }


def _flow_context_index(flow_signal_portfolio: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(flow_signal_portfolio, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in flow_signal_portfolio.get("positions") or []:
        sym = str(row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _build_flow_index(
    flow_signal_portfolio: dict[str, Any] | None,
    institutional_flow: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Merge flow-sleeve rows with institutional TRF map for research-alpha overlays."""
    out = _flow_context_index(flow_signal_portfolio)
    inst = institutional_flow if isinstance(institutional_flow, dict) else {}
    for sym, row in (inst.get("by_symbol") or {}).items():
        if not isinstance(row, dict):
            continue
        sym_u = str(sym).upper()
        if sym_u in out:
            continue
        dpi = row.get("dpi_pct") if row.get("dpi_pct") is not None else row.get("pct_bot")
        signal = resolve_flow_signal(row, "squeeze_metrics")
        out[sym_u] = {
            "symbol": sym_u,
            "flow_signal": signal,
            "flow_impact_label": row.get("interpretation"),
            "flow_buy_ratio": row.get("buy_ratio"),
            "flow_dpi_pct": dpi,
            "flow_total_volume": row.get("total_volume"),
            "flow_buy_pressure_score": row.get("buy_pressure_score"),
        }
    return out


def _flow_signal_label(flow_row: dict[str, Any] | None) -> str:
    if not flow_row:
        return "Neutral"
    explicit = flow_row.get("flow_signal")
    if explicit:
        return str(explicit).strip().title()
    return resolve_flow_signal(flow_row, "squeeze_metrics")


def _flow_strength(flow_row: dict[str, Any] | None) -> float:
    """Normalized TRF tilt in [-1, 1] from DPI band, with Buy/Sell fallback."""
    if not flow_row:
        return 0.0
    dpi = _as_float(flow_row.get("flow_dpi_pct") or flow_row.get("dpi_pct") or flow_row.get("pct_bot"))
    if dpi is not None:
        return round(_clip((dpi - 42.5) / 12.5, -1.0, 1.0), 3)
    signal = _flow_signal_label(flow_row).lower()
    if signal == "buy":
        return 0.65
    if signal == "sell":
        return -0.65
    return 0.0


def _flow_scenario_tilt(flow_row: dict[str, Any] | None) -> float:
    """Add/subtract percentage points on the base scenario from TRF buy/sell pressure."""
    return round(_flow_strength(flow_row) * 4.0, 2)


def _flow_company_points(flow_row: dict[str, Any] | None) -> float:
    return round(_flow_strength(flow_row) * 5.0, 2)


def _flow_carver_component(flow_row: dict[str, Any] | None, cap: float) -> float:
    return round(_clip(_flow_strength(flow_row) * cap * 0.35, -cap, cap), 2)


def _flow_drawdown_adjustment(flow_row: dict[str, Any] | None) -> int:
    strength = _flow_strength(flow_row)
    if strength >= 0.35:
        return -2
    if strength <= -0.35:
        return 6
    return int(round(-strength * 4.0))


def _flow_reason_line(flow_row: dict[str, Any] | None) -> str:
    if not flow_row:
        return "No TRF flow overlay in this snapshot."
    signal = _flow_signal_label(flow_row)
    dpi = flow_row.get("flow_dpi_pct") or flow_row.get("dpi_pct") or flow_row.get("pct_bot")
    strength = _flow_strength(flow_row)
    if dpi is not None:
        return (
            f"TRF flow band {signal} (DPI {float(dpi):.1f}%, tilt {strength:+.2f}) "
            f"adjusts scenario return, company score, and model sizing."
        )
    return f"TRF flow band {signal} (tilt {strength:+.2f}) adjusts scenario return, company score, and model sizing."


def _trim_flow_context(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    keys = [
        "rank",
        "flow_signal",
        "flow_impact_label",
        "flow_buy_ratio",
        "flow_dpi_pct",
        "flow_total_volume",
        "proposed_weight",
        "weight_delta_vs_gw",
        "gw_posture_label",
    ]
    return {key: row.get(key) for key in keys if row.get(key) is not None}


def _build_model_targets_block(rows: list[dict[str, Any]], *, today: str, quant_sizing_ok: bool) -> dict[str, Any]:
    constrained = [r for r in rows if r.get("constraints")]
    add_candidates = [r for r in rows if float(r.get("recommended_delta_weight") or 0.0) > 0.0005]
    trim_candidates = [r for r in rows if float(r.get("recommended_delta_weight") or 0.0) < -0.0005]
    constraint_counts: dict[str, int] = {key: 0 for key in MODEL_TARGET_CONSTRAINTS}
    severity_counts: dict[str, int] = {key: 0 for key in CONSTRAINT_SEVERITY_LABELS}
    for row in rows:
        for key in row.get("constraints") or []:
            constraint_counts[key] = constraint_counts.get(key, 0) + 1
        sev = row.get("constraint_severity") or "none"
        if sev != "none":
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

    target_rows = []
    for row in rows:
        target_rows.append(
            {
                "rank": row.get("rank"),
                "symbol": row.get("symbol"),
                "bucket": row.get("bucket"),
                "bucket_label": row.get("bucket_label"),
                "verdict": row.get("verdict"),
                "sizing_verdict": row.get("sizing_verdict"),
                "current_weight": row.get("current_weight"),
                "model_target_weight": row.get("model_target_weight"),
                "carver_seed_target_weight": row.get("carver_seed_target_weight"),
                "recommended_delta_weight": row.get("recommended_delta_weight"),
                "max_allowed_weight": row.get("max_allowed_weight"),
                "expected_return_pct": row.get("expected_return_pct"),
                "raw_expected_return_pct": row.get("raw_expected_return_pct"),
                "raw_risk_adjusted_return_pct": row.get("raw_risk_adjusted_return_pct"),
                "probability_weighted_return_pct": row.get("probability_weighted_return_pct"),
                "company_score": row.get("company_score"),
                "sector_score": row.get("sector_score"),
                "evidence_score": row.get("evidence_score"),
                "score_components": row.get("score_components") or {},
                "orthogonality_adjustment": row.get("orthogonality_adjustment") or {},
                "quant_top_ir_rank": row.get("quant_top_ir_rank"),
                "quant_top_ir": row.get("quant_top_ir"),
                "quant_top_ir_points": row.get("quant_top_ir_points"),
                "manager_count": row.get("manager_count"),
                "tier1_manager_count": row.get("tier1_manager_count"),
                "news_count": row.get("news_count"),
                "important_news_count": row.get("important_news_count"),
                "event_types": row.get("event_types") or [],
                "peer_avg_weight": row.get("peer_avg_weight"),
                "flow_context": row.get("flow_context"),
                "price_structure": row.get("price_structure"),
                "constraints": row.get("constraints") or [],
                "constraint_details": row.get("constraint_details") or [],
                "constraint_severity": row.get("constraint_severity"),
                "constraint_summary": row.get("constraint_summary") or "No active constraint.",
                "investor_risk": row.get("investor_risk"),
                "recommendation_provenance": row.get("recommendation_provenance"),
                "increase_size_if": row.get("increase_size_if"),
                "decrease_size_if": row.get("decrease_size_if"),
            }
        )

    return {
        "as_of": today,
        "version": "2026-05-model-targets-v1",
        "methodology": (
            "First-class model target rows join current weight, model target, expected-return rank, "
            "quant top-IR support, and explicit constraint flags. Constraint flags are deterministic gates over evidence, "
            "valuation support, expected return, fundamental company/price evidence, deterioration, review needs, "
            "and sector setup; they explain why a target is capped, held, or queued for review."
        ),
        "constraint_taxonomy": [
            {"key": key, **meta} for key, meta in MODEL_TARGET_CONSTRAINTS.items()
        ],
        "constraint_severity_taxonomy": [
            {"key": key, "label": label} for key, label in CONSTRAINT_SEVERITY_LABELS.items()
        ],
        "header_kpis": {
            "target_count": len(rows),
            "constrained_count": len(constrained),
            "unconstrained_count": len(rows) - len(constrained),
            "add_candidate_count": len(add_candidates),
            "trim_candidate_count": len(trim_candidates),
            "quant_sizing_allowed": quant_sizing_ok,
            "top_symbol": rows[0]["symbol"] if rows else None,
            "top_expected_return_pct": rows[0]["expected_return_pct"] if rows else None,
        },
        "constraint_counts": constraint_counts,
        "constraint_severity_counts": severity_counts,
        "rows": target_rows,
    }


def _manager_macro_line(sym: str, score: SymbolScore, consensus: SymbolConsensus | None, macro: dict[str, Any]) -> str:
    mgr_n = score.manager_count
    peer_w = score.peer_avg_weight
    tier = (consensus.tier1_manager_count if consensus else 0) or 0
    regime = macro.get("regime") or "mixed macro tape"
    peer_pct = f"{peer_w * 100:.1f}%" if peer_w else "n/a"
    return (
        f"13F: {tier} Tier 1 managers and {mgr_n} tracked managers own it; "
        f"peer average weight is {peer_pct}. Macro/timing: High AI beta; macro regime is {regime}, "
        f"so capex momentum and rates matter."
    )


def _scenario_returns(
    score: SymbolScore,
    quant_row: dict[str, Any] | None,
    prices: dict[str, Any],
    sector_score: float,
    underwriting: dict[str, Any] | None = None,
    flow_row: dict[str, Any] | None = None,
) -> tuple[float, float, float]:
    px = prices.get(score.symbol, {})
    rets = px.get("returns") or {}
    r3m = rets.get("3m")
    r1y = rets.get("1y")
    q63 = quant_row.get("Return_63d") if quant_row else None

    trail_parts: list[float] = []
    for raw in (r1y, r3m, q63):
        clipped = _clip_return_pct(raw)
        if clipped is not None:
            trail_parts.append(clipped)
    ann63 = _annualize_trailing(q63, 63) if q63 is not None else None
    if ann63 is not None:
        trail_parts.append(ann63)
    momentum = _clip(sum(trail_parts) / len(trail_parts) if trail_parts else 0.0, -20.0, 35.0)

    alpha = float(quant_row.get("Alpha_Score") or 0) if quant_row else 0.0
    alpha_tilt = _clip(alpha * 3.0, -6.0, 10.0)
    company_tilt = (score.score - 50.0) * 0.48
    sector_tilt = (sector_score - 50.0) * 0.22
    fundamental_score = float((underwriting or {}).get("score") or 50.0)
    fundamental_tilt = (fundamental_score - 50.0) * 0.30
    base = _clip(momentum * 0.38 + company_tilt + sector_tilt + alpha_tilt + fundamental_tilt, -28.0, 42.0)
    base += _flow_scenario_tilt(flow_row)
    if score.put_heavy:
        base -= 6.0
    if underwriting and underwriting.get("status") == "ok":
        subscores = underwriting.get("subscores") or {}
        if float(subscores.get("cash_generation") or 50) < 35:
            base -= 4.0
        if float(subscores.get("balance_sheet") or 50) < 35:
            base -= 3.0

    garch = quant_row.get("GARCH_Vol") if quant_row else None
    beta = quant_row.get("Beta_to_SPY") if quant_row else None
    vol = float(garch) if garch not in (None, "") else abs(float(beta or 1.2)) * 0.22
    vol_pct = _clip(vol * 55.0, 10.0, 38.0)

    bull = _clip(base + vol_pct * 0.62, -20.0, 88.0)
    bear = _clip(base - vol_pct * 0.78, -75.0, 30.0)
    base = _clip(base, -25.0, 55.0)
    return round(bull, 2), round(base, 2), round(bear, 2)


def _carver_forecast(score: SymbolScore, quant_row: dict[str, Any] | None, prices: dict[str, Any], risk: dict) -> float:
    """Carver-style combined forecast: quant alpha, medium-term trend, and company score."""
    forecast_cap = float((risk.get("carver") or {}).get("forecast_cap", 20.0))
    px = prices.get(score.symbol, {})
    rets = px.get("returns") or {}
    components: list[float] = []

    alpha = quant_row.get("Alpha_Score") if quant_row else None
    if alpha is not None:
        components.append(_clip(float(alpha) * 5.0, -20.0, 20.0))

    trend = quant_row.get("Return_63d") if quant_row else None
    if trend is None:
        trend = rets.get("3m")
    if trend is not None:
        trend = float(trend)
        if abs(trend) <= 1.5:
            trend *= 100.0
        components.append(_clip(trend, -15.0, 15.0))

    components.append(_clip((score.score - 50.0) / 3.0, -15.0, 15.0))

    if not components:
        return 0.0
    return round(_clip(sum(components) / len(components), -forecast_cap, forecast_cap), 2)


def _carver_company_points(forecast: float, risk: dict) -> float:
    forecast_cap = float((risk.get("carver") or {}).get("forecast_cap", 20.0))
    max_points = float((risk.get("scoring") or {}).get("carver_forecast_max", 8.0))
    if forecast_cap <= 0:
        return 0.0
    return round(_clip((forecast / forecast_cap) * max_points, -max_points, max_points), 2)


def _drawdown_penalty_per_point(learning: dict[str, Any] | None) -> float:
    completed = int((learning or {}).get("completed_outcome_count") or (learning or {}).get("outcome_count") or 0)
    minimum = int((learning or {}).get("minimum_outcomes_for_recalibration") or (learning or {}).get("minimum_required") or 20)
    calibration = (learning or {}).get("expected_return_calibration") or {}
    learned = calibration.get("drawdown_risk_return_penalty")
    if completed >= minimum and learned is not None:
        try:
            return round(_clip(float(learned), 0.05, 0.45), 4)
        except (TypeError, ValueError):
            pass
    return BASELINE_DRAWDOWN_RISK_RETURN_PENALTY


def _risk_adjusted_return(
    bull: float,
    base: float,
    bear: float,
    drawdown_risk: float,
    *,
    drawdown_penalty_per_point: float = BASELINE_DRAWDOWN_RISK_RETURN_PENALTY,
) -> float:
    raw = 0.22 * bull + 0.53 * base + 0.25 * bear
    penalty = drawdown_risk * drawdown_penalty_per_point
    return round(_clip(raw - penalty, -35.0, 55.0), 2)


def _drawdown_risk(
    score: SymbolScore,
    quant_row: dict[str, Any] | None,
    underwriting: dict[str, Any] | None = None,
    flow_row: dict[str, Any] | None = None,
) -> int:
    risk = 18
    risk += _flow_drawdown_adjustment(flow_row)
    if score.put_heavy:
        risk += 28
    garch = quant_row.get("GARCH_Vol") if quant_row else None
    if garch is not None and float(garch) > 0.35:
        risk += 18
    if score.five_day_pct is not None and score.five_day_pct < -10:
        risk += 10
    if score.manager_count <= 1:
        risk += 8
    if underwriting and underwriting.get("status") == "ok":
        subscores = underwriting.get("subscores") or {}
        if float(subscores.get("balance_sheet") or 50) < 35:
            risk += 12
        if float(subscores.get("cash_generation") or 50) < 35:
            risk += 10
        if float(subscores.get("valuation_support") or 50) < 30:
            risk += 6
        if float(underwriting.get("coverage") or 0) < 0.45:
            risk += 5
    return int(_clip(risk, 0, 100))


def _evidence_score(
    score: SymbolScore,
    consensus: SymbolConsensus | None,
    underwriting: dict[str, Any] | None = None,
) -> float:
    mgr = min(28.0, score.manager_count * 3.5)
    families = min(30.0, score.signal_family_count * 6.0)
    events = min(24.0, score.event_score * 1.1)
    news = min(12.0, score.news_count * 0.8)
    consensus_val = 0.0
    if consensus and consensus.common_value:
        consensus_val = min(6.0, math.log10(max(consensus.common_value, 1)) - 6.0)
    fundamental_val = 0.0
    if underwriting and underwriting.get("status") == "ok":
        fundamental_val = min(18.0, float(underwriting.get("coverage") or 0) * 18.0)
    return round(_clip(mgr + families + events + news + consensus_val + fundamental_val, 0, 100), 2)


def _decision_stack(
    company: float,
    sector: float,
    f13: float,
    macro_layer: float,
) -> dict[str, Any]:
    weights = {"company": 0.60, "sector": 0.20, "f13": 0.10, "macro": 0.10}
    blended = (
        company * weights["company"]
        + sector * weights["sector"]
        + f13 * weights["f13"]
        + macro_layer * weights["macro"]
    )
    return {
        "weights": weights,
        "layers": {
            "company": round(company, 2),
            "sector": round(sector, 2),
            "f13": round(f13, 2),
            "macro": round(macro_layer, 2),
        },
        "blended": round(blended, 2),
    }


def _research_verdict(
    risk_adj: float,
    score: SymbolScore,
    company_score: float,
    sector_score: float,
    flow_strength: float = 0.0,
) -> str:
    """Book-agnostic research verdict — not driven by GW holdings or trade feed."""
    if flow_strength <= -0.75 and risk_adj < 12:
        return "avoid"
    if risk_adj < 0 or (score.put_heavy and company_score < 52):
        return "avoid"
    if company_score >= 62 and sector_score >= 48 and risk_adj >= 12:
        return "study"
    if risk_adj >= 8 and company_score >= 55 and sector_score >= 40:
        return "study"
    if risk_adj > 0:
        return "study"
    return "avoid"


def _research_score(
    sym: str,
    *,
    score_by_sym: dict[str, SymbolScore],
    consensus: dict[str, SymbolConsensus],
    prices: dict[str, dict],
    risk: dict,
) -> SymbolScore | None:
    """Re-score without GW portfolio_weight so research alpha stays book-agnostic."""
    base = score_by_sym.get(sym)
    c = consensus.get(sym)
    if not c and not base:
        return None
    px = prices.get(sym, {})
    return score_symbol(
        sym,
        c,
        0.0,
        px.get("five_day_pct") if px.get("five_day_pct") is not None else (base.five_day_pct if base else None),
        px.get("last_price") if px.get("last_price") is not None else (base.last_price if base else None),
        base.news_count if base else 0,
        base.event_types if base else [],
        risk,
        important_news_count=base.important_news_count if base else 0,
        alpha_news_sentiment=base.alpha_news_sentiment if base else None,
    )


def _research_sizing_verdict(row: dict[str, Any]) -> str:
    if row.get("verdict") == "avoid" or row.get("constraint_severity") == "hard_stop":
        return "No Trade"
    target = float(row.get("model_target_weight") or 0.0)
    delta = float(row.get("recommended_delta_weight") or 0.0)
    if target <= 0.0005:
        return "No Trade"
    if delta > 0.0005:
        return "Add"
    return "Study"


def _factor_raw_exposure_value(row: dict[str, Any], key: str) -> float | None:
    comps = row.get("score_components") or {}
    if key == "research_alpha":
        return _as_float(row.get("raw_expected_return_pct") or row.get("risk_adjusted_return_pct"))
    if key == "flow":
        return _as_float(comps.get("flow_overlay") or row.get("flow_company_points"))
    if key == "ownership":
        return _as_float(comps.get("manager") or row.get("manager_count"))
    if key == "quant_ir":
        return _as_float(row.get("quant_top_ir_points") or comps.get("quant_risk_adjusted_leaderboard"))
    if key == "carver":
        return _as_float(comps.get("carver_forecast") or row.get("carver_company_points"))
    if key == "price_structure":
        structure = row.get("price_structure") or {}
        distance = _as_float(structure.get("material_distance_pct"))
        regime = 1.0 if structure.get("regime") == "bull" else -1.0 if structure.get("regime") == "bear" else 0.0
        if distance is not None:
            return regime * distance
        return _as_float(comps.get("price_action"))
    if key == "quality":
        return _as_float(comps.get("fundamental_underwriting") or row.get("company_score"))
    if key == "value_growth":
        return _as_float(comps.get("quant_quality_value") or row.get("quant_quality_value_score"))
    if key == "momentum":
        return _as_float(row.get("return_63d_pct") or comps.get("price_action"))
    if key == "volatility":
        return _as_float(row.get("drawdown_risk"))
    return None


def _percentile(sorted_values: list[float], pct: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    pct = _clip(pct, 0.0, 1.0)
    pos = pct * (len(sorted_values) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_values[lo]
    weight = pos - lo
    return sorted_values[lo] * (1.0 - weight) + sorted_values[hi] * weight


def _winsorized_cross_sectional_zscore(
    values: list[float | None],
    *,
    lower_pct: float = 0.05,
    upper_pct: float = 0.95,
    z_clip: float = 3.0,
) -> list[float | None]:
    finite_values = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if len(finite_values) < 4:
        return [None if v is None else 0.0 for v in values]

    sorted_values = sorted(finite_values)
    low = _percentile(sorted_values, lower_pct)
    high = _percentile(sorted_values, upper_pct)
    if low is None or high is None:
        return [None if v is None else 0.0 for v in values]
    if high < low:
        low, high = high, low

    clipped = [_clip(v, low, high) for v in finite_values]
    mean = sum(clipped) / len(clipped)
    variance = sum((v - mean) ** 2 for v in clipped) / len(clipped)
    std = math.sqrt(variance)
    if std <= 1e-12:
        return [None if v is None else 0.0 for v in values]

    normalized: list[float | None] = []
    for value in values:
        if value is None or not math.isfinite(float(value)):
            normalized.append(None)
            continue
        z = (_clip(float(value), low, high) - mean) / std
        normalized.append(_clip(z, -z_clip, z_clip) / z_clip)
    return normalized


def _pearson_corr(xs: list[Any], ys: list[Any]) -> float | None:
    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys)
        if x is not None and y is not None and math.isfinite(float(x)) and math.isfinite(float(y))
    ]
    if len(pairs) < 4:
        return None
    mean_x = sum(x for x, _ in pairs) / len(pairs)
    mean_y = sum(y for _, y in pairs) / len(pairs)
    num = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    den_x = sum((x - mean_x) ** 2 for x, _ in pairs)
    den_y = sum((y - mean_y) ** 2 for _, y in pairs)
    den = math.sqrt(den_x * den_y)
    if den <= 1e-12:
        return None
    return num / den


def _factor_dot(xs: list[float], ys: list[float]) -> float:
    return sum(x * y for x, y in zip(xs, ys))


def _zero_fill_vector(values: list[float | None]) -> list[float]:
    return [float(v) if v is not None and math.isfinite(float(v)) else 0.0 for v in values]


def _residualize_factor_vectors(vectors: dict[str, list[float | None]], factor_keys: list[str]) -> dict[str, list[float]]:
    """Build independent factor components by projecting each vector off earlier basis vectors."""
    basis: list[tuple[str, list[float]]] = []
    residuals: dict[str, list[float]] = {}
    for key in factor_keys:
        residual = _zero_fill_vector(vectors[key])
        for _, base in basis:
            denom = _factor_dot(base, base)
            if denom <= 1e-12:
                continue
            scale = _factor_dot(residual, base) / denom
            residual = [value - scale * base_value for value, base_value in zip(residual, base)]
        residuals[key] = residual
        if _factor_dot(residual, residual) > 1e-8:
            basis.append((key, residual))
    return residuals


def _factor_validation_summary(
    rows: list[dict[str, Any]],
    vectors: dict[str, list[float | None]],
    residuals: dict[str, list[float]],
    factor_keys: list[str],
) -> list[dict[str, Any]]:
    overall = [
        float(row.get("raw_expected_return_pct") or row.get("risk_adjusted_return_pct") or 0.0)
        for row in rows
    ]
    overall_avg = sum(overall) / len(overall) if overall else 0.0
    out: list[dict[str, Any]] = []
    for key in factor_keys:
        raw = _zero_fill_vector(vectors[key])
        residual = residuals.get(key) or [0.0 for _ in rows]
        raw_norm = math.sqrt(_factor_dot(raw, raw))
        residual_norm = math.sqrt(_factor_dot(residual, residual))
        retained = residual_norm / raw_norm if raw_norm > 1e-12 else 0.0
        ranked = sorted(
            [
                (residual[idx], overall[idx])
                for idx in range(len(rows))
                if math.isfinite(residual[idx]) and math.isfinite(overall[idx])
            ],
            key=lambda pair: pair[0],
        )
        n = len(ranked)
        q = max(1, n // 5) if n else 0
        bottom = ranked[:q] if q else []
        top = ranked[-q:] if q else []
        top_avg = sum(v for _, v in top) / len(top) if top else None
        bottom_avg = sum(v for _, v in bottom) / len(bottom) if bottom else None
        spread = None if top_avg is None or bottom_avg is None else top_avg - bottom_avg
        active = [
            overall[idx]
            for idx, value in enumerate(residual)
            if math.isfinite(value) and abs(value) > 1e-9
        ]
        premium = None if not active else (sum(active) / len(active)) - overall_avg
        out.append(
            {
                "factor": key,
                "coverage": round(sum(1 for v in vectors[key] if v is not None) / len(rows), 4) if rows else 0.0,
                "raw_norm": round(raw_norm, 4),
                "residual_norm": round(residual_norm, 4),
                "independent_retained_pct": round(_clip(retained, 0.0, 1.0) * 100.0, 2),
                "top_quintile_return_pct": None if top_avg is None else round(top_avg, 4),
                "bottom_quintile_return_pct": None if bottom_avg is None else round(bottom_avg, 4),
                "q5_q1_spread_pct": None if spread is None else round(spread, 4),
                "current_residual_premium_pct": None if premium is None else round(premium, 4),
                "ic": None,
                "rank_ic": None,
                "hit_rate": None,
                "turnover": None,
                "validation_status": "needs_forward_return_history",
            }
        )
    return out


def _orthogonality_adjustment(rows: list[dict[str, Any]], risk: dict[str, Any]) -> dict[str, Any]:
    """Score only independent factor contribution after residualizing overlapping vectors."""
    if len(rows) < 4:
        return {"status": "skipped", "reason": "too_few_rows", "row_count": len(rows)}
    params = (risk.get("research_alpha_book") or {}).get("orthogonality") or {}
    enabled = bool(params.get("enabled", True))
    if not enabled:
        return {"status": "disabled", "row_count": len(rows)}
    corr_threshold = float(params.get("correlation_threshold", 0.55))
    max_discount = float(params.get("max_expected_return_discount", 0.28))
    factor_keys = [
        "research_alpha",
        "quality",
        "value_growth",
        "momentum",
        "price_structure",
        "flow",
        "ownership",
        "quant_ir",
        "carver",
        "volatility",
    ]
    raw_vectors = {key: [_factor_raw_exposure_value(row, key) for row in rows] for key in factor_keys}
    vectors = {key: _winsorized_cross_sectional_zscore(values) for key, values in raw_vectors.items()}
    residuals = _residualize_factor_vectors(vectors, factor_keys)
    correlations: dict[tuple[str, str], float] = {}
    for i, left in enumerate(factor_keys):
        for right in factor_keys[i + 1:]:
            corr = _pearson_corr(vectors[left], vectors[right])
            if corr is not None:
                correlations[(left, right)] = corr
                correlations[(right, left)] = corr

    adjusted = 0
    total_discount = 0.0
    total_retained = 0.0
    for idx, row in enumerate(rows):
        raw_exposures = {
            key: float(vectors[key][idx])
            for key in factor_keys
            if vectors[key][idx] is not None and math.isfinite(float(vectors[key][idx])) and abs(float(vectors[key][idx])) > 1e-9
        }
        residual_exposures = {
            key: float(residuals[key][idx])
            for key in factor_keys
            if abs(float(residuals[key][idx])) > 1e-9
        }
        raw_expected = float(row.get("risk_adjusted_return_pct") or 0.0)
        row["raw_expected_return_pct"] = round(raw_expected, 4)
        row["raw_risk_adjusted_return_pct"] = round(raw_expected, 4)
        raw_strength = sum(abs(v) for v in raw_exposures.values())
        residual_strength = sum(abs(v) for v in residual_exposures.values())
        retained_ratio = _clip(residual_strength / raw_strength, 0.0, 1.0) if raw_strength > 1e-12 else 1.0
        residual_discount = 1.0 - retained_ratio
        if raw_expected <= 0 or len(raw_exposures) < 2:
            row["orthogonality_adjustment"] = {
                "status": "not_applied",
                "normalization": "winsorized_cross_sectional_zscore",
                "method": "orthogonal_residual_factor_contribution",
                "discount_pct": 0.0,
                "multiplier": 1.0,
                "independent_retained_pct": round(retained_ratio * 100.0, 2),
                "reason": "non_positive_expected_return_or_single_factor",
            }
            continue
        weighted_corr = 0.0
        weight_total = 0.0
        redundant_corr = 0.0
        redundant_weight = 0.0
        redundant_pairs: list[dict[str, Any]] = []
        keys = list(raw_exposures)
        for i, left in enumerate(keys):
            for right in keys[i + 1:]:
                corr = correlations.get((left, right))
                if corr is None:
                    continue
                abs_corr = abs(corr)
                pair_weight = min(abs(raw_exposures[left]), abs(raw_exposures[right]))
                weighted_corr += abs_corr * pair_weight
                weight_total += pair_weight
                if abs_corr >= corr_threshold:
                    redundant_corr += abs_corr * pair_weight
                    redundant_weight += pair_weight
                    redundant_pairs.append(
                        {
                            "left": left,
                            "right": right,
                            "correlation": round(corr, 4),
                        }
                    )
        redundancy = weighted_corr / weight_total if weight_total > 1e-12 else 0.0
        redundant_pressure = redundant_corr / redundant_weight if redundant_weight > 1e-12 else 0.0
        exposure_total = sum(abs(v) for v in raw_exposures.values())
        redundant_coverage = redundant_weight / exposure_total if exposure_total > 1e-12 else 0.0
        corr_discount = 0.0
        if redundant_pressure > corr_threshold and redundant_coverage > 0:
            excess_corr = (redundant_pressure - corr_threshold) / max(1e-9, 1.0 - corr_threshold)
            coverage_scale = min(1.0, redundant_coverage * 2.0)
            corr_discount = min(max_discount, max_discount * excess_corr * coverage_scale)
        discount = min(max_discount, max(residual_discount, corr_discount))
        multiplier = 1.0 - discount
        total_retained += retained_ratio
        if discount > 0:
            adjusted += 1
            total_discount += discount
            discounted = round(_clip(raw_expected * multiplier, -35.0, 60.0), 2)
            row["risk_adjusted_return_pct"] = discounted
            row["expected_return_pct"] = discounted
            for key in ("model_target_weight", "recommended_delta_weight", "post_action_weight", "carver_target_weight"):
                if row.get(key) is not None:
                    row[key] = round(float(row.get(key) or 0.0) * multiplier, 6)
        row["orthogonality_adjustment"] = {
            "status": "applied" if discount > 0 else "not_applied",
            "normalization": "winsorized_cross_sectional_zscore",
            "method": "orthogonal_residual_factor_contribution",
            "redundancy_score": round(redundancy, 4),
            "redundant_pressure": round(redundant_pressure, 4),
            "redundant_coverage": round(redundant_coverage, 4),
            "raw_factor_strength": round(raw_strength, 4),
            "independent_factor_strength": round(residual_strength, 4),
            "independent_retained_pct": round(retained_ratio * 100.0, 2),
            "residual_discount_pct": round(residual_discount * 100.0, 2),
            "correlation_discount_pct": round(corr_discount * 100.0, 2),
            "discount_pct": round(discount * 100.0, 2),
            "multiplier": round(multiplier, 4),
            "threshold": corr_threshold,
            "max_discount_pct": round(max_discount * 100.0, 2),
            "redundant_pairs": redundant_pairs[:8],
            "independent_components": sorted(
                [
                    {
                        "factor": key,
                        "raw": round(raw_exposures.get(key, 0.0), 4),
                        "residual": round(residual_exposures.get(key, 0.0), 4),
                    }
                    for key in factor_keys
                    if key in raw_exposures or key in residual_exposures
                ],
                key=lambda item: abs(float(item["residual"])),
                reverse=True,
            )[:8],
        }
    factor_validation = _factor_validation_summary(rows, vectors, residuals, factor_keys)
    return {
        "status": "ok",
        "method": "orthogonal_residual_factor_contribution",
        "row_count": len(rows),
        "adjusted_count": adjusted,
        "avg_discount_pct": round((total_discount / adjusted) * 100.0, 4) if adjusted else 0.0,
        "avg_independent_retained_pct": round((total_retained / len(rows)) * 100.0, 4) if rows else 0.0,
        "correlation_threshold": corr_threshold,
        "max_expected_return_discount_pct": round(max_discount * 100.0, 2),
        "normalization": {
            "method": "winsorized_cross_sectional_zscore",
            "winsor_percentiles": [5, 95],
            "z_clip": 3,
            "scale": "z_score_divided_by_clip_for_comparable_minus_1_to_plus_1_vectors",
        },
        "factor_order": factor_keys,
        "gram_matrix": [
            {
                "factor": left,
                "correlations": {
                    right: (1.0 if left == right else round(correlations.get((left, right), 0.0), 4))
                    for right in factor_keys
                },
            }
            for left in factor_keys
        ],
        "residual_factor_validation": factor_validation,
        "meaning": "Factors are treated as cross-sectional vectors, normalized, residualized to remove overlap, and model expected return/target sizing are driven by the retained independent contribution.",
    }


def _apply_model_sizing(
    row: dict[str, Any],
    *,
    quant_row: dict[str, Any] | None,
    carver_forecast: float,
    company_score: float,
    sector_score: float,
    risk_adj: float,
    risk: dict[str, Any],
    max_allowed: float,
    flow_row: dict[str, Any] | None = None,
) -> None:
    """Carver model target from a zero book start — independent of GW portfolio."""
    current_w = 0.0
    carver_overrides = (risk.get("research_alpha_book") or {}).get("carver") or {}
    params = {**{
        "sigma_target": 0.25,
        "forecast_cap": 20.0,
        "buffer_fraction": 0.10,
        "max_names": 20,
    }, **(risk.get("carver") or {}), **carver_overrides}
    limits = risk.get("limits") or {}
    max_single = float(limits.get("max_single_name_weight", 0.15))
    ticket_cap = float(limits.get("max_one_ticket_delta", 0.03))
    risk_per_name = float(params["sigma_target"]) / max(int(params["max_names"]), 1)
    instrument_vol = _quant_instrument_vol(quant_row, risk)
    combined_forecast = _combined_carver_model_forecast(
        carver_forecast=carver_forecast,
        company_score=company_score,
        sector_score=sector_score,
        risk_adj=risk_adj,
        quant_row=quant_row,
        risk=risk,
        flow_row=flow_row,
    )
    raw_target = (combined_forecast / 10.0) * (risk_per_name / instrument_vol)
    target_w = _clip(raw_target, 0.0, min(max_single, max_allowed))
    buffer_band = float(params["buffer_fraction"]) * (risk_per_name / instrument_vol)
    lower = max(0.0, target_w - buffer_band)
    upper = min(min(max_single, max_allowed), target_w + buffer_band)
    if lower <= current_w <= upper:
        post_action_w = current_w
    elif current_w < lower:
        post_action_w = lower
    else:
        post_action_w = upper
    delta_w = post_action_w - current_w
    notes = list(row.get("constraint_notes") or [])
    if abs(delta_w) > ticket_cap:
        delta_w = ticket_cap if delta_w > 0 else -ticket_cap
        post_action_w = current_w + delta_w
        if "carver_ticket_cap" not in notes:
            notes.append("carver_ticket_cap")
    if abs(delta_w) < 0.0005:
        delta_w = 0.0
        post_action_w = current_w

    row["strategy_name"] = None
    row["strategy_risk"] = None
    row["strategy_allocation"] = None
    row["sizing_source"] = "model_only_zero_book"
    row["current_weight"] = round(current_w, 6)
    row["model_target_weight"] = round(float(target_w), 6)
    row["recommended_delta_weight"] = round(float(delta_w), 6)
    row["post_action_weight"] = round(float(post_action_w), 6)
    row["max_allowed_weight"] = max_allowed
    row["carver_model_forecast"] = combined_forecast
    row["carver_target_weight"] = round(float(target_w), 6)
    row["carver_buffer_band"] = round(float(buffer_band), 6)
    row["instrument_vol"] = round(float(instrument_vol), 6)
    row["risk_budget_per_name"] = round(float(risk_per_name), 6)
    row["sizing_basis"] = "carver_forecast_vol_target_buffer_with_constraints"
    row["constraint_notes"] = notes
    row["sizing_summary"] = (
        f"Model-only Carver forecast {combined_forecast:+.1f}/{float(params['forecast_cap']):.0f} "
        f"at {instrument_vol * 100:.0f}% vol -> target {target_w * 100:.1f}% from zero book; "
        f"buffer +/-{buffer_band * 100:.1f}%, capped by constraints."
    )


def _allocation_score(row: dict[str, Any]) -> float:
    seed = float(row.get("model_target_weight") or 0.0)
    if seed > 0:
        return seed
    risk_adj = float(row.get("risk_adjusted_return_pct") or 0.0)
    if risk_adj > 0:
        return max(0.0001, risk_adj / 100.0 * 0.02)
    forecast = abs(float(row.get("carver_model_forecast") or row.get("carver_forecast") or 0.0))
    if forecast > 0:
        return max(0.0001, forecast / 2000.0)
    return 0.0


def _row_weight_cap(row: dict[str, Any], max_single: float) -> float:
    return min(max_single, float(row.get("max_allowed_weight") or max_single))


def _split_bucket_budget(
    symbols: list[str],
    bucket_budget: float,
    scores: dict[str, float],
    caps: dict[str, float],
) -> dict[str, float]:
    if bucket_budget <= 1e-12 or not symbols:
        return {}
    local_scores = {sym: max(scores.get(sym, 0.0), 1e-8) for sym in symbols}
    total = sum(local_scores.values())
    weights = {sym: (local_scores[sym] / total) * bucket_budget for sym in symbols}
    for _ in range(64):
        excess = 0.0
        frozen: set[str] = set()
        for sym, weight in weights.items():
            cap = caps[sym]
            if weight > cap + 1e-9:
                excess += weight - cap
                weights[sym] = cap
                frozen.add(sym)
        if excess <= 1e-9:
            break
        free = [sym for sym in weights if sym not in frozen]
        free_sum = sum(weights[sym] for sym in free)
        if free_sum <= 1e-12:
            break
        for sym in free:
            weights[sym] += excess * (weights[sym] / free_sum)
    return weights


def _book_deploy_config(risk: dict[str, Any]) -> dict[str, Any]:
    book = risk.get("research_alpha_book") or {}
    opt = risk.get("optimizer") or {}
    return {
        "enabled": bool(book.get("deploy_to_target_gross", True)),
        "target_gross_weight": float(book.get("target_gross_weight") or opt.get("target_gross_weight") or 1.0),
        "cash_remainder_proxy": book.get("cash_remainder_proxy"),
        "expand_study_names": bool(book.get("expand_study_names_when_under_invested", True)),
        "min_study_seed_weight": float(book.get("min_study_seed_weight", 0.005)),
    }


def _deploy_model_book_to_target_gross(rows: list[dict[str, Any]], risk: dict[str, Any]) -> dict[str, Any]:
    """Scale eligible model targets to target_gross_weight with single-name and bucket caps."""
    book_cfg = _book_deploy_config(risk)
    if not book_cfg["enabled"]:
        invested = round(sum(float(r.get("model_target_weight") or 0) for r in rows), 6)
        return {
            "target_gross_weight": book_cfg["target_gross_weight"],
            "invested_weight": invested,
            "cash_weight": round(max(0.0, book_cfg["target_gross_weight"] - invested), 6),
            "deployed_names": sum(1 for r in rows if float(r.get("model_target_weight") or 0) > 0.0005),
            "mode": "carver_seed_only",
            "cash_remainder_proxy": book_cfg["cash_remainder_proxy"],
        }

    opt = risk.get("optimizer") or {}
    limits = risk.get("limits") or {}
    target_gross = float(book_cfg["target_gross_weight"])
    max_single = float(limits.get("max_single_name_weight", 0.15))
    max_bucket = float(limits.get("max_bucket_weight", 0.45))

    eligible = [
        r
        for r in rows
        if r.get("verdict") != "avoid" and float(r.get("max_allowed_weight") or 0) > 0.0005
    ]
    if not eligible:
        for row in rows:
            row["model_target_weight"] = 0.0
            row["recommended_delta_weight"] = 0.0
            row["post_action_weight"] = 0.0
        return {
            "target_gross_weight": target_gross,
            "invested_weight": 0.0,
            "cash_weight": target_gross,
            "deployed_names": 0,
            "mode": "no_eligible_names",
        }

    scores = {str(r["symbol"]).upper(): _allocation_score(r) for r in eligible}
    total_score = sum(scores.values())
    if total_score <= 1e-12:
        for row in rows:
            row["model_target_weight"] = 0.0
            row["recommended_delta_weight"] = 0.0
            row["post_action_weight"] = 0.0
        return {
            "target_gross_weight": target_gross,
            "invested_weight": 0.0,
            "cash_weight": target_gross,
            "deployed_names": 0,
            "mode": "no_positive_scores",
        }

    seed_invested = sum(float(r.get("model_target_weight") or 0) for r in eligible)
    caps = {str(r["symbol"]).upper(): _row_weight_cap(r, max_single) for r in eligible}
    buckets = {
        str(r["symbol"]).upper(): normalize_bucket(r.get("bucket") or bucket_for(str(r["symbol"])))
        for r in eligible
    }
    by_bucket: dict[str, list[str]] = {}
    bucket_scores: dict[str, float] = {}
    for sym in scores:
        bucket = buckets[sym]
        by_bucket.setdefault(bucket, []).append(sym)
        bucket_scores[bucket] = bucket_scores.get(bucket, 0.0) + scores[sym]

    bucket_budgets = {
        bucket: (bucket_scores[bucket] / total_score) * target_gross for bucket in bucket_scores
    }
    for _ in range(64):
        for bucket, budget in list(bucket_budgets.items()):
            bucket_budgets[bucket] = min(budget, max_bucket)
        gross_budget = sum(bucket_budgets.values())
        if gross_budget >= target_gross - 1e-6:
            break
        slack_buckets = [
            bucket
            for bucket, budget in bucket_budgets.items()
            if budget < max_bucket - 1e-9
        ]
        if not slack_buckets:
            break
        need = target_gross - gross_budget
        slack_total = sum(bucket_scores[bucket] for bucket in slack_buckets)
        for bucket in slack_buckets:
            share = bucket_scores[bucket] / slack_total if slack_total > 0 else 1.0 / len(slack_buckets)
            bucket_budgets[bucket] = min(max_bucket, bucket_budgets[bucket] + need * share)

    weights: dict[str, float] = {}
    for bucket, syms in by_bucket.items():
        weights.update(
            _split_bucket_budget(syms, bucket_budgets.get(bucket, 0.0), scores, caps),
        )

    ranked_study = sorted(
        [r for r in rows if r.get("verdict") == "study"],
        key=lambda row: float(row.get("risk_adjusted_return_pct") or 0.0),
        reverse=True,
    ) if book_cfg["expand_study_names"] else []
    min_study_seed = float(book_cfg["min_study_seed_weight"])
    for row in ranked_study:
        gross = sum(weights.values())
        if gross >= target_gross - 1e-5:
            break
        sym = str(row.get("symbol") or "").upper()
        if sym in weights and weights[sym] > 0.0005:
            continue
        cap = _row_weight_cap(row, max_single)
        if cap <= 1e-9:
            continue
        bucket = normalize_bucket(row.get("bucket") or bucket_for(sym))
        bucket_used = sum(weights[s] for s in weights if buckets.get(s) == bucket)
        bucket_room = max_bucket - bucket_used
        if bucket_room <= 1e-9:
            continue
        seed = min(cap, bucket_room, max(min_study_seed, _allocation_score(row)))
        if seed <= 1e-9:
            continue
        weights[sym] = seed
        scores[sym] = seed
        caps[sym] = cap
        buckets[sym] = bucket

    for _ in range(256):
        gross = sum(weights.values())
        if gross >= target_gross - 1e-5:
            break
        need = target_gross - gross
        bucket_used: dict[str, float] = {}
        for sym, weight in weights.items():
            bucket_used[buckets[sym]] = bucket_used.get(buckets[sym], 0.0) + weight
        candidates: list[tuple[str, float, float]] = []
        for sym, weight in weights.items():
            bucket = buckets[sym]
            room = min(caps[sym] - weight, max_bucket - bucket_used.get(bucket, 0.0))
            if room > 1e-9:
                candidates.append((sym, room, scores[sym]))
        if not candidates:
            break
        score_total = sum(score for _, _, score in candidates) or float(len(candidates))
        for sym, room, score in candidates:
            add = min(room, need * (score / score_total))
            weights[sym] += add
            need -= add
            bucket_used[buckets[sym]] = bucket_used.get(buckets[sym], 0.0) + add
            if need <= 1e-9:
                break

    for row in rows:
        sym = str(row.get("symbol") or "").upper()
        if sym not in weights:
            row["carver_seed_target_weight"] = round(float(row.get("model_target_weight") or 0), 6)
            row["model_target_weight"] = 0.0
            row["recommended_delta_weight"] = 0.0
            row["post_action_weight"] = 0.0
            continue
        if "carver_seed_target_weight" not in row:
            row["carver_seed_target_weight"] = round(float(row.get("model_target_weight") or 0), 6)
        current = float(row.get("current_weight") or 0.0)
        target = round(weights[sym], 6)
        row["model_target_weight"] = target
        row["recommended_delta_weight"] = round(target - current, 6)
        row["post_action_weight"] = target
        notes = list(row.get("constraint_notes") or [])
        if "book_deploy_to_target_gross" not in notes:
            notes.append("book_deploy_to_target_gross")
        row["constraint_notes"] = notes
        row["sizing_basis"] = "carver_seed_then_cap_aware_book_deploy"
        row["sizing_summary"] = (
            f"Carver seed {float(row.get('carver_seed_target_weight') or 0) * 100:.1f}% -> "
            f"deployed {target * 100:.1f}% of {target_gross * 100:.0f}% target gross "
            f"({len(eligible)} eligible names, single-name/bucket caps)."
        )

    invested = round(sum(weights.values()), 6)
    cash_weight = round(max(0.0, target_gross - invested), 6)
    scale_factor = round(invested / seed_invested, 4) if seed_invested > 1e-9 else None
    return {
        "target_gross_weight": target_gross,
        "invested_weight": invested,
        "cash_weight": cash_weight,
        "deployed_names": sum(1 for value in weights.values() if value > 0.0005),
        "eligible_names": len(eligible),
        "seed_invested_weight": round(seed_invested, 6),
        "deploy_scale_factor": scale_factor,
        "mode": "cap_aware_proportional_fill",
        "cash_remainder_proxy": book_cfg["cash_remainder_proxy"],
        "cash_remainder_policy": (
            f"Unallocated {cash_weight * 100:.1f}% of target gross is implicit cash"
            + (
                f"; benchmark vs {book_cfg['cash_remainder_proxy']} for drag tracking."
                if book_cfg["cash_remainder_proxy"]
                else " (set research_alpha_book.cash_remainder_proxy for index benchmark)."
            )
        ),
    }


def _max_allowed_weight(sector_score: float, risk: dict, verdict: str) -> float:
    limits = risk.get("limits", {})
    cap = float(limits.get("max_single_name_weight", 0.15))
    if verdict == "avoid":
        return 0.0
    if sector_score < 35:
        return 0.0
    if sector_score < 40:
        return round(min(cap, 0.02), 4)
    if sector_score < 48:
        return round(min(cap, 0.04), 4)
    if sector_score < 55:
        return round(min(cap, 0.08), 4)
    return round(cap, 4)


def build_research_alpha_block(
    *,
    scores: list[SymbolScore],
    gw: dict[str, float],
    consensus: dict[str, SymbolConsensus],
    actions: list[TradeAction],
    prices: dict[str, dict],
    macro: dict[str, Any],
    quant: dict[str, Any],
    calendars: dict[str, Any],
    risk: dict,
    today: str,
    learning: dict[str, Any] | None = None,
    paper_portfolio: dict[str, Any] | None = None,
    portfolio_allocation: dict[str, Any] | None = None,
    market_overview: dict[str, Any] | None = None,
    flow_signal_portfolio: dict[str, Any] | None = None,
    institutional_flow: dict[str, Any] | None = None,
    max_names: int = 64,
) -> dict[str, Any]:
    theme = _load_theme_symbols()
    score_by_sym = {s.symbol: s for s in scores}
    q_index = _quant_index(quant)
    top_ir_index = _top_ir_index(quant)
    alpha_gate = quant.get("alpha_gate") or {}
    model_sizing_gate = quant.get("model_sizing_gate") or {}
    if "sizing_allowed" not in model_sizing_gate:
        model_sizing_gate = evaluate_model_sizing_gate(
            alpha_gate,
            top_bottom_spread_pct=(quant.get("strategy_metrics") or {}).get("quintile_spread_21d"),
            malv_gate=quant.get("malv_gate") or {},
        )
    quant_sizing_ok = (
        bool(model_sizing_gate.get("sizing_allowed"))
        if "sizing_allowed" in model_sizing_gate
        else bool(alpha_gate.get("sizing_allowed"))
    )
    sector_by_bucket = _bucket_sector_scores(scores, macro)
    macro_scores = macro.get("scores") or {}
    macro_layer_base = _clip(
        50 + float(macro_scores.get("ai_momentum") or 0) * 1.4 - float(macro_scores.get("risk_momentum") or 0) * 0.8,
        25,
        90,
    )
    drawdown_penalty_per_point = _drawdown_penalty_per_point(learning)

    earnings_days: dict[str, int] = {}
    for ev in (calendars.get("earnings") or {}).get("events") or []:
        sym = str(ev.get("symbol") or "").upper()
        days = ev.get("days_until")
        if sym and days is not None:
            try:
                d = int(days)
            except (TypeError, ValueError):
                continue
            if d >= 0:
                earnings_days[sym] = min(earnings_days.get(sym, 10_000), d)

    flow_index = _build_flow_index(flow_signal_portfolio, institutional_flow)
    inst_by = (institutional_flow or {}).get("by_symbol") or {}
    universe: set[str] = set(theme)
    for s in scores:
        if s.bucket in AI_THESIS_BUCKETS or s.score >= 28:
            universe.add(s.symbol)
    for sym in q_index:
        if bucket_for(sym) in AI_THESIS_BUCKETS:
            universe.add(sym)
    for sym in top_ir_index:
        if bucket_for(sym) in AI_THESIS_BUCKETS or sym in q_index:
            universe.add(sym)
    for sym, flow_row in flow_index.items():
        if _flow_signal_label(flow_row) in {"Buy", "Sell"}:
            universe.add(sym)
    for sym, flow_row in inst_by.items():
        if isinstance(flow_row, dict) and flow_row.get("in_watchlist") and resolve_flow_signal(flow_row) == "Buy":
            universe.add(str(sym).upper())

    rows: list[dict[str, Any]] = []
    for sym in sorted(universe):
        score = _research_score(
            sym,
            score_by_sym=score_by_sym,
            consensus=consensus,
            prices=prices,
            risk=risk,
        )
        if not score:
            c = consensus.get(sym)
            if not c and sym not in q_index:
                continue
            px = prices.get(sym, {})
            score = score_symbol(
                sym,
                c,
                0.0,
                px.get("five_day_pct"),
                px.get("last_price"),
                0,
                [],
                risk,
                alpha_news_sentiment=None,
            )
        quant_row = q_index.get(sym)
        top_ir_row = top_ir_index.get(sym)
        quant_ir_points = _quant_risk_adjusted_points(top_ir_row)
        top_ir_ai_candidate = quant_ir_points > 0 and bucket_for(sym) in AI_THESIS_BUCKETS
        flow_row = flow_index.get(sym)
        flow_strength = _flow_strength(flow_row)
        flow_points = _flow_company_points(flow_row)
        has_card = sym in score_by_sym
        if not has_card and score.score < 32 and not top_ir_ai_candidate:
            continue
        if not quant_row and score.score < 40 and not top_ir_ai_candidate:
            continue
        if not prices.get(sym, {}).get("last_price") and not quant_row and not top_ir_ai_candidate:
            continue

        bucket = normalize_bucket(score.bucket or bucket_for(sym))
        sector_score = sector_by_bucket.get(bucket, 45.0)
        underwriting = _fundamental_underwriting(quant_row)
        carver_forecast = _carver_forecast(score, quant_row, prices, risk)
        carver_points = _carver_company_points(carver_forecast, risk)
        fundamental_score = float(underwriting.get("score") or 50.0)
        quant_quality = _as_float(quant_row.get("Quality_Value_Score") if quant_row else None)
        quant_quality_points = _clip(float(quant_quality or 0.0) * 4.0, -6.0, 6.0)
        company_score = round(
            _clip(
                score.score * 0.38
                + fundamental_score * 0.52
                + 10.0
                + carver_points
                + quant_quality_points
                + quant_ir_points
                + flow_points,
                0,
                100,
            ),
            2,
        )
        bull, base, bear = _scenario_returns(score, quant_row, prices, sector_score, underwriting, flow_row)
        dd_risk = _drawdown_risk(score, quant_row, underwriting, flow_row)
        risk_adj = round(
            _clip(
                _risk_adjusted_return(
                    bull,
                    base,
                    bear,
                    dd_risk,
                    drawdown_penalty_per_point=drawdown_penalty_per_point,
                )
                + quant_ir_points * 0.9,
                -35.0,
                60.0,
            ),
            2,
        )
        pw_return = round(_clip(0.22 * bull + 0.53 * base + 0.25 * bear, -35.0, 55.0), 2)
        evidence = _evidence_score(score, consensus.get(sym), underwriting)
        verdict = _research_verdict(risk_adj, score, company_score, sector_score, flow_strength)
        f13_layer = _clip((score.score_components or {}).get("manager", 0) * 3.2, 0, 100)
        stack = _decision_stack(company_score, sector_score, f13_layer, macro_layer_base)
        max_allowed = _max_allowed_weight(sector_score, risk, verdict)

        row: dict[str, Any] = {
                "symbol": sym,
                "bucket": bucket,
                "bucket_label": bucket_label(bucket),
                "market_sector": bucket_market_sector(bucket),
                "fetched_sector": _fetched_sector(quant_row) or bucket_market_sector(bucket),
                "rank": 0,
                "risk_adjusted_return_pct": risk_adj,
                "expected_return_pct": risk_adj,
                "probability_weighted_return_pct": pw_return,
                "scenario_returns_pct": {"bull": bull, "base": base, "bear": bear},
                "company_score": company_score,
                "sector_score": sector_score,
                "evidence_score": evidence,
                "drawdown_risk": dd_risk,
                "verdict": verdict,
                "company_reason": _company_reason_with_fundamentals(score, quant_row, underwriting)
                + f" Carver-style forecast contributes {carver_points:+.2f} points ({carver_forecast:+.1f}/20); "
                + f"quant quality contributes {quant_quality_points:+.2f}; top-IR quant rank contributes {quant_ir_points:+.2f}. "
                + _flow_reason_line(flow_row),
                "sector_setup": _sector_setup(bucket, sector_score),
                "catalyst_clock": _catalyst_clock(score),
                "valuation_setup": _valuation_setup(score),
                "manager_macro": _manager_macro_line(sym, score, consensus.get(sym), macro),
                "company_thesis": bucket_copy(BUCKET_THESIS, bucket, default_key="unmapped"),
                "falsifier": bucket_copy(BUCKET_FALSIFIERS, bucket, default_key="unmapped"),
                "risk_note": bucket_copy(BUCKET_RISKS, bucket, default_key="unmapped"),
                "research_questions": BUCKET_RESEARCH_QUESTIONS.get(
                    bucket,
                    BUCKET_RESEARCH_QUESTIONS.get(
                        normalize_bucket(bucket),
                        BUCKET_RESEARCH_QUESTIONS["ai_datacenter_compute"],
                    ),
                ),
                "decision_stack": stack,
                "score_components": {
                    **(score.score_components or {}),
                    "fundamental_underwriting": round(fundamental_score, 2),
                    "carver_forecast": carver_points,
                    "quant_quality_value": round(quant_quality_points, 2),
                    "quant_risk_adjusted_leaderboard": round(quant_ir_points, 2),
                    "flow_overlay": round(flow_points, 2),
                },
                "flow_signal": _flow_signal_label(flow_row),
                "flow_strength": flow_strength,
                "flow_scenario_tilt_pct": _flow_scenario_tilt(flow_row),
                "flow_company_points": flow_points,
                "fundamental_underwriting": underwriting,
                "carver_forecast": carver_forecast,
                "carver_company_points": carver_points,
                "trade_action": "avoid" if verdict == "avoid" else "study",
                "catalyst_days": earnings_days.get(sym),
                "signal_family_count": score.signal_family_count,
                "manager_count": score.manager_count,
                "tier1_manager_count": int(
                    (consensus.get(sym).tier1_manager_count if consensus.get(sym) else 0) or 0
                ),
                "news_count": int(score.news_count or 0),
                "important_news_count": int(score.important_news_count or 0),
                "event_types": score.event_types,
                "event_score": score.event_score,
                "peer_avg_weight": score.peer_avg_weight,
                "flow_context": _trim_flow_context(flow_index.get(sym)),
                "quant_alpha_score": quant_row.get("Alpha_Score") if quant_row else None,
                "quant_quality_value_score": quant_row.get("Quality_Value_Score") if quant_row else None,
                "quant_top_ir_rank": top_ir_row.get("rank") if top_ir_row else None,
                "quant_top_ir": top_ir_row.get("ir") if top_ir_row else None,
                "quant_top_ir_points": quant_ir_points,
                "return_63d_pct": quant_row.get("Return_63d") if quant_row else (prices.get(sym, {}).get("returns") or {}).get("3m"),
                "return_1y_pct": (prices.get(sym, {}).get("returns") or {}).get("1y"),
                "price_structure": (prices.get(sym, {}) or {}).get("price_structure"),
                "company_review_required": company_score < 62,
                "sector_gate_active": sector_score < 48,
        }
        _apply_model_sizing(
            row,
            quant_row=quant_row,
            carver_forecast=carver_forecast,
            company_score=company_score,
            sector_score=sector_score,
            risk_adj=risk_adj,
            risk=risk,
            max_allowed=max_allowed,
            flow_row=flow_row,
        )
        row["sizing_verdict"] = _research_sizing_verdict(row)
        _attach_model_target_constraints(row)
        _attach_investor_context(row, today=today, quant_sizing_ok=quant_sizing_ok)
        rows.append(row)

    orthogonality = _orthogonality_adjustment(rows, risk)
    for row in rows:
        row["sizing_verdict"] = _research_sizing_verdict(row)
        _attach_model_target_constraints(row)

    book_deployment = _deploy_model_book_to_target_gross(rows, risk)
    for row in rows:
        row["sizing_verdict"] = _research_sizing_verdict(row)
        _attach_model_target_constraints(row)
        _attach_investor_context(row, today=today, quant_sizing_ok=quant_sizing_ok)
        _attach_research_sizing_notes(row)

    # Keep this screen company-first. ETF/model-portfolio sleeves belong in Market Overview,
    # where strategy risk rows have allocation/risk context instead of company evidence.
    seen = {r["symbol"] for r in rows}

    rows.sort(key=lambda r: r["risk_adjusted_return_pct"], reverse=True)
    for i, row in enumerate(rows, start=1):
        row["rank"] = i
    ranked = rows[:max_names]

    company_review = sum(1 for r in rows if r["company_review_required"])
    sector_gates = sum(1 for r in rows if r["sector_gate_active"])
    sizing_targets = sum(1 for r in rows if r["model_target_weight"] is not None)
    active_resize = sum(1 for r in rows if abs(r["recommended_delta_weight"]) >= 0.0005)
    paper = paper_portfolio or {}
    training_count = int((learning or {}).get("outcome_count") or 0)
    paper_count = int((paper.get("metrics") or {}).get("paper_trade_count") or 0)
    flow_tailwind = sum(1 for r in rows if str(r.get("flow_signal") or "").title() == "Buy")
    flow_headwind = sum(1 for r in rows if str(r.get("flow_signal") or "").title() == "Sell")
    model_targets = _build_model_targets_block(ranked, today=today, quant_sizing_ok=quant_sizing_ok)

    return {
        "as_of": today,
        "version": "2026-05-research-alpha-v1",
        "horizons": ["3m", "6m", "12m"],
        "methodology": (
            "Company-first 3-12m scenarios built from live prices (yfinance horizons), "
            "processed quant fundamentals (growth, margins, cash flow, balance sheet, ROIC/Cash ROIC, valuation, and Piotroski), "
            "quant factor returns/volatility when available, 13F consensus, catalyst/news scoring, "
            "FINRA TRF buy/sell flow (DPI band and squeeze-metrics signal) as a scenario/company/sizing overlay, "
            "Carver-style forecast/trend overlay, and macro regime tilt. Model target sizing uses a Carver-style "
            "forecast x volatility-target x no-trade-buffer framework from a zero book start, then cap-aware deployment "
            "to the configured target gross weight (risk.yaml optimizer.target_gross_weight) across eligible names, "
            "with single-name caps, bucket caps, sector gates, company evidence gates, and floor/ceiling constraints. "
            "This screen is book-agnostic: Geoffrey Woo portfolio weights, trade-feed actions, and Market Overview "
            "trailing-stop rows do not affect who enters the rank list, the expected-return order, verdict tags, or model targets. "
            "Use Market Overview for live sleeve sizing and stop context. ETF/model sleeves stay in "
            "Market Overview rather than this company-alpha rank list. Risk-adjusted return is a "
            "probability-weighted bull/base/bear blend minus drawdown penalties — not a guaranteed forecast."
            + (
                ""
                if quant_sizing_ok
                else " Quant risk-book sizing is gated off (IC sample or MALV failed validation)."
            )
        ),
        "quant_alpha_gate": {
            "pass": alpha_gate.get("pass"),
            "sizing_allowed": quant_sizing_ok,
            "reason": alpha_gate.get("reason"),
            "detail": alpha_gate.get("detail"),
            "model_sizing_gate": model_sizing_gate,
        },
        "expected_return_calibration": {
            "drawdown_risk_return_penalty": drawdown_penalty_per_point,
            "baseline_drawdown_risk_return_penalty": BASELINE_DRAWDOWN_RISK_RETURN_PENALTY,
            "source": (
                "learned_from_completed_outcomes"
                if drawdown_penalty_per_point != BASELINE_DRAWDOWN_RISK_RETURN_PENALTY
                else "baseline_until_completed_outcomes"
            ),
            "minimum_outcomes_for_recalibration": int(
                (learning or {}).get("minimum_outcomes_for_recalibration")
                or (learning or {}).get("minimum_required")
                or 20
            ),
            "completed_outcome_count": int(
                (learning or {}).get("completed_outcome_count")
                or (learning or {}).get("outcome_count")
                or 0
            ),
        },
        "orthogonality_adjustment": orthogonality,
        "sizing_strategies": {
            "mode": "carver_seed_then_target_gross_deploy",
            "note": "Carver seeds from zero, then eligible names fill to target_gross_weight. Live GW sizing lives in Market Overview.",
        },
        "book_deployment": book_deployment,
        "summary": {
            "research_names": len(rows),
            "ranked_names": len(ranked),
            "company_layer_count": len(rows),
            "company_review_required": company_review,
            "sector_layer_count": len({r["bucket"] for r in rows}),
            "sector_gate_count": sector_gates,
            "flow_buy_count": flow_tailwind,
            "flow_sell_count": flow_headwind,
            "top_symbol": ranked[0]["symbol"] if ranked else None,
            "top_risk_adjusted_return_pct": ranked[0]["risk_adjusted_return_pct"] if ranked else None,
            "sizing_target_count": sizing_targets,
            "active_add_trim_count": active_resize,
            "training_examples": training_count,
            "paper_examples": paper_count,
            "learning_status": (learning or {}).get("status") or "baseline_fallback",
            "book_invested_weight": book_deployment.get("invested_weight"),
            "book_cash_weight": book_deployment.get("cash_weight"),
            "book_deployed_names": book_deployment.get("deployed_names"),
        },
        "model_targets": model_targets,
        "thesis_buckets": thesis_bucket_taxonomy(),
        "ranks": ranked,
        "deep_dives": {r["symbol"]: r for r in ranked},
    }


def label_verdict(verdict: str) -> str:
    return {"study": "Study", "hold": "Hold", "trim": "Trim", "avoid": "Avoid"}.get(verdict, verdict.title())
