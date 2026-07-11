from __future__ import annotations

from typing import Any


class SchemaValidationError(ValueError):
    """Raised when a finance artifact is missing its agent-facing contract."""


def validate_latest(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "", errors)
    for key in ("as_of", "freshness", "quant", "manager_radar", "institutional_flow", "flow_signal_portfolio", "carver"):
        if key not in payload:
            errors.append(f"latest.{key} is required")
    _require_dict(payload.get("freshness"), "latest.freshness", errors)
    _require_dict(payload.get("quant"), "latest.quant", errors)
    _require_dict(payload.get("manager_radar"), "latest.manager_radar", errors)
    _require_dict(payload.get("institutional_flow"), "latest.institutional_flow", errors)
    _require_dict(payload.get("flow_signal_portfolio"), "latest.flow_signal_portfolio", errors)
    _require_dict(payload.get("carver"), "latest.carver", errors)
    return errors


def validate_quant(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "quant", errors)
    _require_string(payload.get("status"), "quant.status", errors)
    _require_list(payload.get("rankings"), "quant.rankings", errors)
    _require_dict(payload.get("portfolio_ii"), "quant.portfolio_ii", errors)
    if isinstance(payload.get("rankings"), list) and payload["rankings"]:
        first = payload["rankings"][0]
        if not isinstance(first, dict) or not (first.get("Ticker") or first.get("symbol")):
            errors.append("quant.rankings[0].Ticker is required")
    return errors


def validate_portfolio_ii(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "portfolio_ii", errors)
    _require_string(payload.get("status"), "portfolio_ii.status", errors)
    _require_list(payload.get("holdings"), "portfolio_ii.holdings", errors)
    _require_list(payload.get("factor_weights"), "portfolio_ii.factor_weights", errors)
    for index, row in enumerate((payload.get("holdings") or [])[:5]):
        if not isinstance(row, dict):
            errors.append(f"portfolio_ii.holdings[{index}] must be an object")
            continue
        _require_string(row.get("symbol"), f"portfolio_ii.holdings[{index}].symbol", errors)
        _require_number(row.get("weight"), f"portfolio_ii.holdings[{index}].weight", errors)
    return errors


def validate_manager_radar(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "manager_radar", errors)
    _require_number(payload.get("manager_count"), "manager_radar.manager_count", errors)
    _require_number(payload.get("stored_latest_count"), "manager_radar.stored_latest_count", errors)
    _require_list(payload.get("manager_status"), "manager_radar.manager_status", errors)
    _require_list(payload.get("top_consensus"), "manager_radar.top_consensus", errors)
    return errors


def validate_carver(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "carver", errors)
    _require_string(payload.get("status"), "carver.status", errors)
    _require_list(payload.get("positions"), "carver.positions", errors)
    _require_dict(payload.get("market_read"), "carver.market_read", errors)
    _require_dict(payload.get("totals"), "carver.totals", errors)
    return errors


def validate_flow(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    _require_dict(payload, "flow", errors)
    institutional = payload.get("institutional_flow")
    portfolio = payload.get("flow_signal_portfolio")
    _require_dict(institutional, "flow.institutional_flow", errors)
    _require_dict(portfolio, "flow.flow_signal_portfolio", errors)
    if isinstance(institutional, dict):
        _require_string(institutional.get("status"), "flow.institutional_flow.status", errors)
        _require_dict(institutional.get("by_symbol"), "flow.institutional_flow.by_symbol", errors)
    if isinstance(portfolio, dict):
        _require_string(portfolio.get("status"), "flow.flow_signal_portfolio.status", errors)
        _require_list(portfolio.get("positions"), "flow.flow_signal_portfolio.positions", errors)
    return errors


SCHEMA_VALIDATORS = {
    "latest": validate_latest,
    "quant": validate_quant,
    "portfolio_ii": validate_portfolio_ii,
    "manager_radar": validate_manager_radar,
    "carver": validate_carver,
    "flow": validate_flow,
}


def validate_schema(name: str, payload: dict[str, Any]) -> list[str]:
    validator = SCHEMA_VALIDATORS.get(name)
    if validator is None:
        raise SchemaValidationError(f"unknown schema: {name}")
    return validator(payload)


def _require_dict(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, dict):
        errors.append(f"{path or 'payload'} must be an object")


def _require_list(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append(f"{path} must be an array")


def _require_string(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not value:
        errors.append(f"{path} must be a non-empty string")


def _require_number(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        errors.append(f"{path} must be a number")
