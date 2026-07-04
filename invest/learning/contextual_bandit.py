"""Offline contextual-bandit diagnostics from the decision ledger.

This module is intentionally conservative. It does not train a live policy or
produce weights; it summarizes logged add/trim/hold rewards and reports whether
off-policy evaluation is mature enough to trust a future bandit.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invest.config import DATA_DIR
from invest.io import atomic_write_json

VERSION = "2026-07-contextual-bandit-diagnostics-v1"
CONTEXTUAL_BANDIT_PATH = DATA_DIR / "learning" / "contextual_bandit.json"
DECISION_LEDGER_PATH = DATA_DIR / "state" / "decision_ledger.json"
DEFAULT_MIN_OPE_OUTCOMES = 50
DEFAULT_MIN_BANDIT_OUTCOMES = 100
DEFAULT_MIN_OFFLINE_RL_OUTCOMES = 1000
ACTION_EPSILON = 0.0005


def load_contextual_bandit_artifact(path: Path | None = None) -> dict[str, Any] | None:
    artifact_path = path or CONTEXTUAL_BANDIT_PATH
    if not artifact_path.exists():
        return None
    try:
        payload = json.loads(artifact_path.read_text())
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def build_and_write_contextual_bandit_diagnostics(
    *,
    ledger_path: Path | None = None,
    output_path: Path | None = None,
    min_ope_outcomes: int = DEFAULT_MIN_OPE_OUTCOMES,
    min_bandit_outcomes: int = DEFAULT_MIN_BANDIT_OUTCOMES,
    min_offline_rl_outcomes: int = DEFAULT_MIN_OFFLINE_RL_OUTCOMES,
) -> dict[str, Any]:
    artifact = build_contextual_bandit_diagnostics(
        ledger_path=ledger_path or DECISION_LEDGER_PATH,
        min_ope_outcomes=min_ope_outcomes,
        min_bandit_outcomes=min_bandit_outcomes,
        min_offline_rl_outcomes=min_offline_rl_outcomes,
    )
    output = output_path or CONTEXTUAL_BANDIT_PATH
    artifact["artifact_path"] = str(output)
    atomic_write_json(output, artifact, indent=2)
    return artifact


def build_contextual_bandit_diagnostics(
    *,
    ledger_path: Path,
    min_ope_outcomes: int = DEFAULT_MIN_OPE_OUTCOMES,
    min_bandit_outcomes: int = DEFAULT_MIN_BANDIT_OUTCOMES,
    min_offline_rl_outcomes: int = DEFAULT_MIN_OFFLINE_RL_OUTCOMES,
) -> dict[str, Any]:
    ledger = _load_ledger(ledger_path)
    decisions = [row for row in ledger.get("decisions") or [] if isinstance(row, dict)]
    outcome_rows = _completed_outcome_rows(decisions)
    action_summary = _action_summary(outcome_rows)
    horizon_summary = _horizon_summary(outcome_rows)
    completed = len(outcome_rows)
    ope_status = "diagnostic_ready" if completed >= min_ope_outcomes else "insufficient_outcomes"
    bandit_status = "trainable_offline" if completed >= min_bandit_outcomes else "collecting"
    offline_rl_status = "eligible_for_research" if completed >= min_offline_rl_outcomes else "gated"
    return {
        "version": VERSION,
        "built_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": bandit_status,
        "mode": "offline_contextual_bandit_diagnostic",
        "live_execution": False,
        "source": {
            "decision_ledger_path": str(ledger_path),
            "decision_count": len(decisions),
            "completed_outcome_count": completed,
        },
        "policy_contract": {
            "allowed_outputs": ["action_score", "expected_return_delta_pct"],
            "direct_position_sizing": False,
            "live_exploration": False,
            "optimizer_remains_authoritative": True,
            "optimizer_enforces": [
                "max_weight",
                "vol_target",
                "sector_bucket_limits",
                "factor_limits",
                "turnover",
                "no_live_execution",
            ],
        },
        "reward_definition": {
            "add": "+realized_return_pct for the selected horizon",
            "trim": "-realized_return_pct for the selected horizon",
            "hold": "0 diagnostic reward until explicit hold opportunity costs are modeled",
            "sizing_weighted_reward_pct": "abs(delta_weight) * action_reward_pct",
        },
        "off_policy_evaluation": {
            "status": ope_status,
            "required_before_trusting_policy": True,
            "min_completed_outcomes": min_ope_outcomes,
            "method_available_now": "logged_policy_direct_method",
            "ips_available": False,
            "doubly_robust_available": False,
            "missing_for_ips_or_dr": ["logged_action_propensity", "candidate_action_set", "counterfactual_reward_model"],
            "logged_policy_value_pct": _mean(row["sizing_weighted_reward_pct"] for row in outcome_rows),
            "interpretation": (
                "Historical logged-policy diagnostic only; no counterfactual policy should be trusted without propensities or a validated reward model."
            ),
        },
        "training_gate": {
            "contextual_bandit_min_completed_outcomes": min_bandit_outcomes,
            "contextual_bandit_status": bandit_status,
            "offline_rl_min_completed_outcomes": min_offline_rl_outcomes,
            "offline_rl_status": offline_rl_status,
            "offline_rl_algorithms_allowed_later": ["CQL", "IQL", "BCQ"],
            "offline_rl_live_exploration": False,
        },
        "action_summary": action_summary,
        "horizon_summary": horizon_summary,
        "sample_rows": outcome_rows[:50],
    }


def _completed_outcome_rows(decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for decision in decisions:
        action = _action_from_delta(_num(decision.get("delta_weight"), 0.0) or 0.0)
        direction = {"add": 1.0, "trim": -1.0, "hold": 0.0}[action]
        delta = abs(_num(decision.get("delta_weight"), 0.0) or 0.0)
        for horizon, outcome in sorted((decision.get("outcomes") or {}).items(), key=lambda item: str(item[0])):
            if not isinstance(outcome, dict):
                continue
            realized = _num(outcome.get("return_pct"), None)
            if realized is None:
                continue
            reward = direction * realized
            rows.append(
                {
                    "decision_id": decision.get("decision_id"),
                    "portfolio_id": decision.get("portfolio_id"),
                    "as_of": decision.get("as_of"),
                    "symbol": str(decision.get("symbol") or "").upper(),
                    "horizon": str(horizon),
                    "action": action,
                    "delta_weight": _rounded(decision.get("delta_weight"), 6),
                    "predicted_return_pct": _rounded(decision.get("predicted_return_pct"), 4),
                    "realized_return_pct": round(realized, 4),
                    "action_reward_pct": round(reward, 4),
                    "sizing_weighted_reward_pct": round(delta * reward, 6),
                    "observed_on": outcome.get("observed_on"),
                }
            )
    rows.sort(key=lambda row: (str(row.get("as_of") or ""), str(row.get("symbol") or ""), str(row.get("horizon") or "")))
    return rows


def _action_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for action in ("add", "trim", "hold"):
        subset = [row for row in rows if row.get("action") == action]
        out.append(
            {
                "action": action,
                "completed_outcomes": len(subset),
                "mean_action_reward_pct": _mean(row["action_reward_pct"] for row in subset),
                "mean_sizing_weighted_reward_pct": _mean(row["sizing_weighted_reward_pct"] for row in subset),
                "hit_rate": _hit_rate(subset),
            }
        )
    return out


def _horizon_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    horizons = sorted({str(row.get("horizon")) for row in rows if row.get("horizon") is not None})
    return [
        {
            "horizon": horizon,
            "completed_outcomes": len(subset := [row for row in rows if str(row.get("horizon")) == horizon]),
            "mean_action_reward_pct": _mean(row["action_reward_pct"] for row in subset),
            "mean_sizing_weighted_reward_pct": _mean(row["sizing_weighted_reward_pct"] for row in subset),
            "hit_rate": _hit_rate(subset),
        }
        for horizon in horizons
    ]


def _action_from_delta(delta: float) -> str:
    if delta > ACTION_EPSILON:
        return "add"
    if delta < -ACTION_EPSILON:
        return "trim"
    return "hold"


def _hit_rate(rows: list[dict[str, Any]]) -> float | None:
    if not rows:
        return None
    return round(sum(1 for row in rows if float(row.get("action_reward_pct") or 0.0) > 0) / len(rows), 4)


def _mean(values: Any) -> float | None:
    clean = [float(value) for value in values if _num(value, None) is not None]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 6)


def _rounded(value: Any, digits: int) -> float | None:
    numeric = _num(value, None)
    return round(numeric, digits) if numeric is not None else None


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


def _load_ledger(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": "missing", "decisions": []}
    try:
        payload = json.loads(path.read_text())
    except Exception:
        return {"version": "unreadable", "decisions": []}
    return payload if isinstance(payload, dict) else {"version": "invalid", "decisions": []}
