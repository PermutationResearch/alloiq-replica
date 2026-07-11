from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invest.config import DATA_DIR, PUBLIC_DATA, ROOT
from invest.io import atomic_write_json
from invest.schemas import SCHEMA_VALIDATORS

AGENT_DIR = ROOT / "public" / "agent"
AGENT_SCHEMA_VERSION = "thelma-agent-api-v1"
PUBLIC_MANIFEST_SCHEMA_VERSION = "thelma-public-manifest-v2"
SCHEMA_DIR = ROOT / "schemas" / "finance"

AGENT_ENDPOINTS = (
    "freshness",
    "brief",
    "portfolio-ii",
    "quant-summary",
    "carver",
    "managers",
    "flow",
)


def load_latest_payload(path: str | Path | None = None) -> dict[str, Any]:
    candidates = [Path(path)] if path else [DATA_DIR / "latest.json", PUBLIC_DATA / "latest.json"]
    for candidate in candidates:
        if candidate.exists():
            payload = json.loads(candidate.read_text())
            if isinstance(payload, dict):
                return payload
            raise ValueError(f"{candidate} did not contain a JSON object")
    tried = ", ".join(str(candidate) for candidate in candidates)
    raise FileNotFoundError(f"No latest payload found. Tried: {tried}")


def build_agent_payloads(latest: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    payload = latest or load_latest_payload()
    return {
        "freshness": build_freshness_payload(payload),
        "brief": build_agent_brief_payload(payload),
        "portfolio-ii": build_portfolio_ii_payload(payload),
        "quant-summary": build_quant_summary_payload(payload),
        "carver": build_carver_payload(payload),
        "managers": build_manager_payload(payload),
        "flow": build_flow_payload(payload),
    }


def build_freshness_payload(latest: dict[str, Any]) -> dict[str, Any]:
    freshness = _as_dict(latest.get("freshness"))
    return _base_payload(
        latest,
        "freshness",
        freshness.get("status") or "unknown",
        {
            "freshness": freshness,
            "coverage": {
                "source_count": _source_count(freshness),
                "missing_input_count": len(_as_list(freshness.get("missing_inputs"))),
                "weak_source_count": _as_dict(freshness.get("source_health")).get("partial", 0),
            },
        },
    )


def build_agent_brief_payload(latest: dict[str, Any]) -> dict[str, Any]:
    quant = _as_dict(latest.get("quant"))
    portfolio_ii = _as_dict(quant.get("portfolio_ii"))
    carver = _as_dict(latest.get("carver"))
    manager_radar = _as_dict(latest.get("manager_radar"))
    flow = _as_dict(latest.get("institutional_flow"))
    market_read = _as_dict(carver.get("market_read"))
    freshness = _as_dict(latest.get("freshness"))
    return _base_payload(
        latest,
        "brief",
        _overall_status(
            [
                freshness.get("status"),
                quant.get("status"),
                portfolio_ii.get("status"),
                carver.get("status"),
                flow.get("status"),
            ]
        ),
        {
            "summary": {
                "freshness": freshness.get("summary"),
                "quant_status": quant.get("status"),
                "portfolio_ii_holdings": len(_as_list(portfolio_ii.get("holdings"))),
                "carver_headline": market_read.get("headline"),
                "manager_count": manager_radar.get("manager_count"),
                "flow_status": flow.get("status"),
            },
            "top_portfolio_ii": [_slim_holding(row) for row in _as_list(portfolio_ii.get("holdings"))[:10]],
            "carver_market_read": _select_keys(
                market_read,
                ("headline", "summary", "score", "equity_beta", "bond_beta", "vol_beta"),
            ),
            "top_manager_consensus": [
                _select_keys(row, ("symbol", "bucket", "common_manager_count", "net_change_pct", "market_value"))
                for row in _as_list(manager_radar.get("top_consensus"))[:10]
            ],
            "top_flow_positions": [
                _slim_flow_position(row) for row in _as_list(_as_dict(latest.get("flow_signal_portfolio")).get("positions"))[:10]
            ],
            "source_artifacts": _source_artifacts("latest", "quant", "managers", "flow", "market"),
        },
    )


def build_portfolio_ii_payload(latest: dict[str, Any]) -> dict[str, Any]:
    quant = _as_dict(latest.get("quant"))
    portfolio_ii = _as_dict(quant.get("portfolio_ii"))
    factor_weights = _as_list(portfolio_ii.get("factor_weights"))
    holdings = _as_list(portfolio_ii.get("holdings"))
    return _base_payload(
        latest,
        "portfolio_ii",
        str(portfolio_ii.get("status") or "missing"),
        {
            "portfolio_ii": {
                "status": portfolio_ii.get("status"),
                "method": portfolio_ii.get("method"),
                "top_n": portfolio_ii.get("top_n"),
                "available_factor_count": portfolio_ii.get("available_factor_count"),
                "factor_weight_count": portfolio_ii.get("factor_weight_count"),
                "missing_factors": _as_list(portfolio_ii.get("missing_factors")),
                "holdings": [_slim_holding(row) for row in holdings],
                "factor_weights": [_slim_factor_weight(row) for row in factor_weights],
            },
            "coverage": {
                "holding_count": len(holdings),
                "factor_weight_count": len(factor_weights),
                "available_factor_count": portfolio_ii.get("available_factor_count"),
                "missing_factor_count": len(_as_list(portfolio_ii.get("missing_factors"))),
                "ranked_quant_universe": quant.get("processed_count") or len(_as_list(quant.get("rankings"))),
            },
            "explain": _portfolio_ii_explain(quant, portfolio_ii),
            "source_artifacts": _source_artifacts("latest", "quant"),
        },
    )


def build_quant_summary_payload(latest: dict[str, Any]) -> dict[str, Any]:
    quant = _as_dict(latest.get("quant"))
    rankings = _as_list(quant.get("rankings"))
    top_ir_book = _as_list(quant.get("top_ir_book"))
    return _base_payload(
        latest,
        "quant_summary",
        str(quant.get("status") or "missing"),
        {
            "quant": {
                "status": quant.get("status"),
                "as_of": quant.get("as_of"),
                "built_on": quant.get("built_on"),
                "data_mode": quant.get("data_mode"),
                "universe_size": quant.get("universe_size"),
                "universe_requested": quant.get("universe_requested"),
                "processed_count": quant.get("processed_count"),
                "rankings": [_slim_quant_rank(row) for row in rankings[:30]],
                "top_ir_book": [_slim_top_ir_row(row) for row in top_ir_book[:20]],
                "top_ir_flow_coverage": quant.get("top_ir_flow_coverage"),
                "market_sentiment": quant.get("market_sentiment"),
                "strategy_metrics": quant.get("strategy_metrics"),
                "model_sizing_gate": quant.get("model_sizing_gate"),
                "alpha_gate": quant.get("alpha_gate"),
                "malv_gate": quant.get("malv_gate"),
                "data_quality": quant.get("data_quality"),
            },
            "portfolio_ii_status": _as_dict(quant.get("portfolio_ii")).get("status"),
            "coverage": {
                "ranking_count": len(rankings),
                "top_ir_count": len(top_ir_book),
                "portfolio_ii_holding_count": len(_as_list(_as_dict(quant.get("portfolio_ii")).get("holdings"))),
                "skipped_symbol_count": len(_as_list(quant.get("skipped_symbols"))),
                "failed_ticker_count": len(_as_list(quant.get("failed_tickers"))),
            },
            "explain": _quant_explain(quant),
            "source_artifacts": _source_artifacts("latest", "quant"),
        },
    )


def build_carver_payload(latest: dict[str, Any]) -> dict[str, Any]:
    carver = _as_dict(latest.get("carver"))
    positions = _as_list(carver.get("positions"))
    return _base_payload(
        latest,
        "carver",
        str(carver.get("status") or "missing"),
        {
            "carver": {
                "status": carver.get("status"),
                "as_of": carver.get("as_of"),
                "fetched_at": carver.get("fetched_at"),
                "totals": carver.get("totals"),
                "market_read": carver.get("market_read"),
                "by_asset_class": carver.get("by_asset_class"),
                "positions": [_slim_carver_position(row) for row in positions],
                "sources": carver.get("sources"),
            },
            "coverage": {
                "position_count": len(positions),
                "asset_class_count": len(_as_dict(carver.get("by_asset_class"))),
                "source_count": len(_as_list(carver.get("sources"))),
            },
            "explain": _carver_explain(carver),
            "source_artifacts": _source_artifacts("latest", "market"),
        },
    )


def build_manager_payload(latest: dict[str, Any]) -> dict[str, Any]:
    radar = _as_dict(latest.get("manager_radar"))
    status = "ok" if radar.get("manager_count") and _as_list(radar.get("manager_status")) else "partial"
    return _base_payload(
        latest,
        "manager_radar",
        status,
        {
            "manager_radar": {
                "status": status,
                "manager_count": radar.get("manager_count"),
                "stored_latest_count": radar.get("stored_latest_count"),
                "top_consensus": [_slim_manager_consensus(row) for row in _as_list(radar.get("top_consensus"))[:50]],
                "manager_status": _as_list(radar.get("manager_status"))[:150],
                "focus_managers": [_slim_focus_manager(row) for row in _as_list(radar.get("focus_managers"))[:50]],
                "focus_manager_groups": [
                    _slim_focus_manager_group(row) for row in _as_list(radar.get("focus_manager_groups"))[:20]
                ],
                "option_watch": _as_list(radar.get("option_watch"))[:50],
            },
            "coverage": {
                "manager_count": radar.get("manager_count"),
                "stored_latest_count": radar.get("stored_latest_count"),
                "top_consensus_count": len(_as_list(radar.get("top_consensus"))),
                "manager_status_count": len(_as_list(radar.get("manager_status"))),
            },
            "explain": {
                "summary": "Tracks SEC 13F manager filings, focus-manager positions, and consensus ownership pressure.",
                "primary_use": "Use as institutional sponsorship context, not as a standalone buy or sell signal.",
                "freshness_rule": "Manager filings are quarterly and should be interpreted with filing-date lag.",
            },
            "source_artifacts": _source_artifacts("latest", "managers"),
        },
    )


def build_flow_payload(latest: dict[str, Any]) -> dict[str, Any]:
    institutional = _as_dict(latest.get("institutional_flow"))
    flow_portfolio = _as_dict(latest.get("flow_signal_portfolio"))
    by_symbol = _as_dict(institutional.get("by_symbol"))
    positions = _as_list(flow_portfolio.get("positions"))
    status = _overall_status([institutional.get("status"), flow_portfolio.get("status")])
    return _base_payload(
        latest,
        "flow",
        status,
        {
            "institutional_flow": {
                "status": institutional.get("status"),
                "source": institutional.get("source"),
                "period_start": institutional.get("period_start"),
                "period_end": institutional.get("period_end"),
                "period_days": institutional.get("period_days"),
                "default_signal_mode": institutional.get("default_signal_mode"),
                "market_summary": institutional.get("market_summary"),
                "market_wide": institutional.get("market_wide"),
                "thematic": institutional.get("thematic"),
                "watchlist": _as_list(institutional.get("watchlist"))[:100],
            },
            "flow_signal_portfolio": {
                "status": flow_portfolio.get("status"),
                "title": flow_portfolio.get("title"),
                "position_count": flow_portfolio.get("position_count"),
                "candidate_count": flow_portfolio.get("candidate_count"),
                "flow_pressure": flow_portfolio.get("flow_pressure"),
                "positions": [_slim_flow_position(row) for row in positions],
            },
            "coverage": {
                "by_symbol_count": len(by_symbol),
                "watchlist_count": len(_as_list(institutional.get("watchlist"))),
                "flow_position_count": len(positions),
                "buy_signal_count": sum(1 for row in by_symbol.values() if _flow_signal(row) == "Buy"),
                "sell_signal_count": sum(1 for row in by_symbol.values() if _flow_signal(row) == "Sell"),
            },
            "explain": {
                "summary": "FINRA TRF/DPI flow measures off-exchange buy and sell pressure, then maps it to Buy/Sell/Neutral tags.",
                "primary_use": "Use as context around ranking and sizing diagnostics, not as direct execution permission.",
                "coverage_note": "The agent endpoint omits the full by_symbol map; ticker-specific access is available through the MCP get_ticker_context tool.",
            },
            "source_artifacts": _source_artifacts("latest", "flow"),
        },
    )


def write_agent_api_artifacts(
    latest: dict[str, Any] | None = None,
    *,
    latest_path: str | Path | None = None,
    agent_dir: Path = AGENT_DIR,
    public_data_dir: Path = PUBLIC_DATA,
) -> dict[str, Any]:
    payload = latest or load_latest_payload(latest_path)
    endpoint_payloads = build_agent_payloads(payload)
    agent_dir.mkdir(parents=True, exist_ok=True)
    for name, endpoint_payload in endpoint_payloads.items():
        atomic_write_json(agent_dir / f"{name}.json", _json_safe(endpoint_payload), indent=2, allow_nan=False)
    _write_public_schema_files()
    agent_manifest = build_agent_manifest(payload, agent_dir=agent_dir)
    atomic_write_json(agent_dir / "manifest.json", _json_safe(agent_manifest), indent=2, allow_nan=False)
    public_manifest = build_public_data_manifest(payload, agent_manifest=agent_manifest, public_data_dir=public_data_dir)
    atomic_write_json(public_data_dir / "manifest.json", _json_safe(public_manifest), indent=2, allow_nan=False)
    return public_manifest


def build_agent_manifest(latest: dict[str, Any] | None = None, *, agent_dir: Path = AGENT_DIR) -> dict[str, Any]:
    payload = latest or load_latest_payload()
    endpoints = {
        row["key"]: row
        for row in list_artifact_statuses(agent_dir, href_prefix="/agent", key_prefix="agent")
        if row["key"] != "agent/manifest"
    }
    return _base_payload(
        payload,
        "agent_manifest",
        _overall_status(row.get("status") for row in endpoints.values()),
        {
            "endpoints": endpoints,
            "endpoint_count": len(endpoints),
            "explain_blocks": ["portfolio_ii", "quant", "carver", "manager_radar", "flow"],
            "usage": {
                "preferred_base": "/agent",
                "full_payload": "/data/latest.json",
                "note": "Agents should prefer /agent/*.json for compact reads and use latest.json only for deep drilldowns.",
            },
        },
    )


def build_public_data_manifest(
    latest: dict[str, Any] | None = None,
    *,
    agent_manifest: dict[str, Any] | None = None,
    public_data_dir: Path = PUBLIC_DATA,
) -> dict[str, Any]:
    payload = latest or load_latest_payload()
    existing = _load_json_if_exists(public_data_dir / "manifest.json")
    data_artifacts = list_artifact_statuses(public_data_dir, href_prefix="/data", key_prefix="data")
    agent_artifacts = list_artifact_statuses(AGENT_DIR, href_prefix="/agent", key_prefix="agent")
    artifacts = {row["key"]: row for row in data_artifacts + agent_artifacts}
    lane_manifest = _load_json_if_exists(DATA_DIR / "artifacts" / "manifest.json")
    freshness = _as_dict(payload.get("freshness"))
    status = _overall_status([freshness.get("status"), *(row.get("status") for row in artifacts.values())])
    manifest = {
        "schema_version": PUBLIC_MANIFEST_SCHEMA_VERSION,
        "status": status,
        "as_of": payload.get("as_of"),
        "built_at": _built_at(payload),
        "freshness": freshness or None,
        "artifact_count": len(artifacts),
        "artifact_status_summary": _status_summary(artifacts.values()),
        "artifacts": artifacts,
        "agent": {
            "base_href": "/agent",
            "manifest_href": "/agent/manifest.json",
            "endpoints": (agent_manifest or _load_json_if_exists(AGENT_DIR / "manifest.json") or {}).get("endpoints", {}),
            "explain_blocks": ["portfolio_ii", "quant", "carver", "manager_radar", "flow"],
        },
        "schemas": _schema_manifest(),
        "lanes": _as_dict(lane_manifest.get("lanes")) if isinstance(lane_manifest, dict) else {},
        "lane_manifest": lane_manifest if isinstance(lane_manifest, dict) else None,
    }
    if isinstance(existing, dict):
        for key in ("access", "files", "views"):
            if key in existing:
                manifest[key] = existing[key]
    return manifest


def build_audit_report(latest: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = latest or load_latest_payload()
    quant = _as_dict(payload.get("quant"))
    portfolio_ii = _as_dict(quant.get("portfolio_ii"))
    manager_radar = _as_dict(payload.get("manager_radar"))
    carver = _as_dict(payload.get("carver"))
    flow_payload = {
        "institutional_flow": _as_dict(payload.get("institutional_flow")),
        "flow_signal_portfolio": _as_dict(payload.get("flow_signal_portfolio")),
    }
    schema_payloads = {
        "latest": payload,
        "quant": quant,
        "portfolio_ii": portfolio_ii,
        "manager_radar": manager_radar,
        "carver": carver,
        "flow": flow_payload,
    }
    schema_results = {
        name: {"status": "ok" if not errors else "failed", "errors": errors}
        for name, errors in ((name, validator(schema_payloads[name])) for name, validator in SCHEMA_VALIDATORS.items())
    }
    public_artifacts = list_artifact_statuses(PUBLIC_DATA, href_prefix="/data", key_prefix="data")
    agent_artifacts = list_artifact_statuses(AGENT_DIR, href_prefix="/agent", key_prefix="agent")
    freshness = _as_dict(payload.get("freshness"))
    report = {
        "schema_version": "thelma-audit-data-v1",
        "status": "ok",
        "as_of": payload.get("as_of"),
        "built_at": _built_at(payload),
        "freshness": {
            "status": freshness.get("status"),
            "summary": freshness.get("summary"),
            "missing_inputs": _as_list(freshness.get("missing_inputs")),
            "source_health": freshness.get("source_health"),
        },
        "coverage": {
            "quant_rankings": len(_as_list(quant.get("rankings"))),
            "quant_processed_count": quant.get("processed_count"),
            "portfolio_ii_holdings": len(_as_list(portfolio_ii.get("holdings"))),
            "portfolio_ii_factor_weights": len(_as_list(portfolio_ii.get("factor_weights"))),
            "portfolio_ii_missing_factors": len(_as_list(portfolio_ii.get("missing_factors"))),
            "manager_count": manager_radar.get("manager_count"),
            "manager_latest_filings": manager_radar.get("stored_latest_count"),
            "carver_positions": len(_as_list(carver.get("positions"))),
            "flow_symbols": len(_as_dict(flow_payload["institutional_flow"].get("by_symbol"))),
            "flow_portfolio_positions": len(_as_list(flow_payload["flow_signal_portfolio"].get("positions"))),
            "public_data_artifacts": len(public_artifacts),
            "agent_endpoints": len([row for row in agent_artifacts if row["key"] != "agent/manifest"]),
        },
        "schemas": schema_results,
        "artifacts": {
            "public_data": public_artifacts,
            "agent": agent_artifacts,
        },
    }
    if any(row["status"] == "failed" for row in schema_results.values()):
        report["status"] = "failed"
    elif freshness.get("status") not in (None, "ok") or any(
        row.get("status") in {"failed", "error", "missing"} for row in public_artifacts + agent_artifacts
    ):
        report["status"] = "partial"
    return report


def ticker_context(ticker: str, latest: dict[str, Any] | None = None) -> dict[str, Any]:
    symbol = ticker.upper().strip()
    payload = latest or load_latest_payload()
    quant = _as_dict(payload.get("quant"))
    portfolio_ii = _as_dict(quant.get("portfolio_ii"))
    radar = _as_dict(payload.get("manager_radar"))
    institutional = _as_dict(payload.get("institutional_flow"))
    flow_portfolio = _as_dict(payload.get("flow_signal_portfolio"))
    rankings = _as_list(quant.get("rankings"))
    return _base_payload(
        payload,
        "ticker_context",
        "ok",
        {
            "ticker": symbol,
            "quant_rank": _first_symbol_match(rankings, symbol, keys=("Ticker", "symbol")),
            "portfolio_ii_holding": _first_symbol_match(_as_list(portfolio_ii.get("holdings")), symbol),
            "manager_ownership": _as_dict(radar.get("by_symbol")).get(symbol),
            "flow": _as_dict(institutional.get("by_symbol")).get(symbol),
            "flow_portfolio_position": _first_symbol_match(_as_list(flow_portfolio.get("positions")), symbol),
        },
    )


def print_audit_report(report: dict[str, Any]) -> str:
    coverage = _as_dict(report.get("coverage"))
    freshness = _as_dict(report.get("freshness"))
    failed_schemas = [
        name for name, row in _as_dict(report.get("schemas")).items() if _as_dict(row).get("status") != "ok"
    ]
    lines = [
        f"status: {report.get('status')}",
        f"as_of: {report.get('as_of')}",
        f"freshness: {freshness.get('status')} - {freshness.get('summary')}",
        f"quant rankings: {coverage.get('quant_rankings')} processed={coverage.get('quant_processed_count')}",
        f"portfolio ii: {coverage.get('portfolio_ii_holdings')} holdings, {coverage.get('portfolio_ii_factor_weights')} factors, {coverage.get('portfolio_ii_missing_factors')} missing",
        f"managers: {coverage.get('manager_latest_filings')}/{coverage.get('manager_count')} latest filings",
        f"carver positions: {coverage.get('carver_positions')}",
        f"flow: {coverage.get('flow_symbols')} symbols, {coverage.get('flow_portfolio_positions')} flow portfolio positions",
        f"artifacts: {coverage.get('public_data_artifacts')} public data, {coverage.get('agent_endpoints')} agent endpoints",
        f"schemas: {'ok' if not failed_schemas else 'failed ' + ', '.join(failed_schemas)}",
    ]
    return "\n".join(lines)


def list_artifact_statuses(root: Path, *, href_prefix: str, key_prefix: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not root.exists():
        return rows
    for path in sorted(root.glob("*.json")):
        rel_key = f"{key_prefix}/{path.stem}"
        href = f"{href_prefix}/{path.name}"
        row: dict[str, Any] = {
            "key": rel_key,
            "href": href,
            "bytes": path.stat().st_size,
            "status": "ok",
            "schema": _schema_for_path(path),
        }
        try:
            payload = json.loads(path.read_text())
            if isinstance(payload, dict):
                row["status"] = _status_for_payload(path.name, payload)
                row["as_of"] = payload.get("as_of") or _nested(payload, "freshness", "as_of")
                row["built_at"] = payload.get("built_at") or _nested(payload, "site", "built_at") or _nested(payload, "freshness", "built_at")
                row["coverage"] = _artifact_coverage(path.name, payload)
        except Exception as exc:
            row["status"] = "failed"
            row["error"] = str(exc)
        rows.append(row)
    return rows


def _base_payload(latest: dict[str, Any], kind: str, status: str, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": AGENT_SCHEMA_VERSION,
        "kind": kind,
        "status": status,
        "as_of": latest.get("as_of"),
        "built_at": _built_at(latest),
        **body,
    }


def _portfolio_ii_explain(quant: dict[str, Any], portfolio_ii: dict[str, Any]) -> dict[str, Any]:
    weights = _as_list(portfolio_ii.get("factor_weights"))
    top_weights = sorted(
        [_slim_factor_weight(row) for row in weights if isinstance(row, dict)],
        key=lambda row: float(row.get("weight") or 0),
        reverse=True,
    )[:10]
    return {
        "model": "Alpha Vol Target Momentum",
        "summary": "Portfolio II ranks stocks with weighted fundamentals, quality, growth, value, Sharpe, and relative Z-score inputs.",
        "weighting_rule": "The factor_weights rows are the machine-readable source of the sheet weights, including Sharpe Ratio and Relative Z-Score at 20 each.",
        "sizing_rule": "Holdings are normalized from the ranked Portfolio II book; optimizer gates and portfolio constraints remain outside this factor score.",
        "coverage_rule": "A factor is accepted only when present in the quant dataframe and populated for the ranking universe.",
        "top_weighted_factors": top_weights,
        "available_factor_count": portfolio_ii.get("available_factor_count"),
        "factor_weight_count": portfolio_ii.get("factor_weight_count"),
        "missing_factors": _as_list(portfolio_ii.get("missing_factors")),
        "ranked_quant_universe": quant.get("processed_count"),
    }


def _quant_explain(quant: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": "Quant ranks the processed equity universe using factor scores, risk-adjusted diagnostics, flow context, and portfolio construction gates.",
        "ranking_contract": "Rankings are diagnostic scores unless the model_sizing_gate, alpha_gate, and MALV gate all permit sizing.",
        "optimizer_contract": "Expected return or action scores may inform construction, but max weight, vol target, sector/factor limits, turnover, and no-live-execution gates remain enforced by the optimizer layer.",
        "coverage": {
            "universe_requested": quant.get("universe_requested"),
            "universe_size": quant.get("universe_size"),
            "processed_count": quant.get("processed_count"),
            "skipped_symbols": len(_as_list(quant.get("skipped_symbols"))),
            "failed_tickers": len(_as_list(quant.get("failed_tickers"))),
        },
    }


def _carver_explain(carver: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": "Robert Carver positioning converts public futures trend-following reports into market regime, beta, and asset-class exposure context.",
        "primary_use": "Use as macro/positioning context for equity risk, duration, USD, and commodity tilts.",
        "not_a_signal": "This is not copied execution; it is a contextual market read from external futures positions.",
        "freshness": {
            "as_of": carver.get("as_of"),
            "fetched_at": carver.get("fetched_at"),
            "source_count": len(_as_list(carver.get("sources"))),
        },
    }


def _slim_holding(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "symbol",
            "name",
            "sector",
            "rank",
            "score",
            "weight",
            "sharpe",
            "relative_z_score",
            "piotroski_f_score",
            "fcf_yield",
            "return_63d",
        ),
    )


def _slim_factor_weight(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        ("factor", "label", "weight", "direction", "present", "available", "non_null_count", "coverage_pct"),
    )


def _slim_quant_rank(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "Ticker",
            "Name",
            "Sector",
            "Industry",
            "Rank_Overall",
            "Rank_In_Sector",
            "Rank_In_Portfolio",
            "Score",
            "Alpha_Score",
            "Factor_Score",
            "Portfolio_II_Score",
            "Portfolio_II_Rank",
            "Portfolio_II_Weight",
            "Top_Correlated_ETF",
            "Top_Correlated_ETF_Correlation",
            "Piotroski_F-Score",
            "Z_Score_Relative_2Y",
            "Return_63d",
            "FCF_Yield",
            "ROIC",
        ),
    )


def _slim_top_ir_row(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "rank",
            "symbol",
            "name",
            "ir_vs_spy",
            "alpha",
            "log_log_sharpe",
            "return_21d",
            "return_63d",
            "flow_signal",
            "flow_dpi_pct",
            "flow_buy_pressure_score",
            "flow_bought_volume",
        ),
    )


def _slim_carver_position(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "code",
            "description",
            "asset_class",
            "region",
            "currency",
            "contracts",
            "direction",
            "annual_risk_perc_capital",
            "exposure_perc_capital",
            "annual_vol_perc",
            "changed",
        ),
    )


def _slim_manager_consensus(row: Any) -> dict[str, Any]:
    slim = _select_keys(
        _as_dict(row),
        (
            "symbol",
            "bucket",
            "common_manager_count",
            "common_managers",
            "market_value",
            "market_value_change",
            "shares",
            "share_change",
            "net_change_pct",
        ),
    )
    if isinstance(slim.get("common_managers"), list):
        slim["common_managers"] = slim["common_managers"][:25]
    return slim


def _slim_focus_manager_group(row: Any) -> dict[str, Any]:
    group = _as_dict(row)
    return {
        "key": group.get("key"),
        "label": group.get("label"),
        "description": group.get("description"),
        "managers": [_slim_focus_manager(manager) for manager in _as_list(group.get("managers"))[:20]],
    }


def _slim_focus_manager(row: Any) -> dict[str, Any]:
    manager = _as_dict(row)
    return {
        "manager_key": manager.get("manager_key"),
        "manager_name": manager.get("manager_name"),
        "manager_tier": manager.get("manager_tier"),
        "manager_group": manager.get("manager_group"),
        "latest_filing_date": manager.get("latest_filing_date"),
        "latest_report_date": manager.get("latest_report_date"),
        "position_count": manager.get("position_count"),
        "resolved_position_count": manager.get("resolved_position_count"),
        "filing_url": manager.get("filing_url"),
        "positions": [_slim_manager_position(position) for position in _as_list(manager.get("positions"))[:10]],
    }


def _slim_manager_position(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "rank",
            "symbol",
            "issuer",
            "fund_weight",
            "bucket",
            "portfolio_weight",
            "reported_amount",
            "current_value_estimate",
            "value_change_since_report_pct",
            "valuation_confidence",
        ),
    )


def _slim_flow_position(row: Any) -> dict[str, Any]:
    return _select_keys(
        _as_dict(row),
        (
            "symbol",
            "name",
            "weight",
            "score",
            "flow_signal",
            "flow_signal_squeeze_metrics",
            "flow_dpi_pct",
            "flow_buy_pressure_score",
            "flow_bought_volume",
            "thesis_bucket",
        ),
    )


def _select_keys(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: row.get(key) for key in keys if key in row}


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _built_at(payload: dict[str, Any]) -> str:
    site = _as_dict(payload.get("site"))
    freshness = _as_dict(payload.get("freshness"))
    return str(site.get("built_at") or freshness.get("built_at") or datetime.now(timezone.utc).replace(microsecond=0).isoformat())


def _source_count(freshness: dict[str, Any]) -> int:
    source_health = _as_dict(freshness.get("source_health"))
    sources = _as_list(source_health.get("sources"))
    return len(sources) or int(source_health.get("total") or 0)


def _source_artifacts(*names: str) -> list[dict[str, str]]:
    return [{"name": name, "href": f"/data/{name}.json"} for name in names]


def _overall_status(statuses: Any) -> str:
    values = [str(status).lower() for status in statuses if status is not None]
    if not values:
        return "unknown"
    if any(status in {"failed", "error", "missing"} for status in values):
        return "failed"
    if any(status in {"partial", "stale", "blocked", "limited", "attention"} for status in values):
        return "partial"
    return "ok"


def _status_summary(rows: Any) -> dict[str, int]:
    summary: dict[str, int] = {}
    for row in rows:
        status = str(_as_dict(row).get("status") or "unknown")
        summary[status] = summary.get(status, 0) + 1
    return summary


def _flow_signal(row: Any) -> str | None:
    if not isinstance(row, dict):
        return None
    return row.get("flow_signal") or row.get("signal") or row.get("flow_signal_squeeze_metrics")


def _schema_manifest() -> dict[str, dict[str, str]]:
    schemas: dict[str, dict[str, str]] = {}
    if SCHEMA_DIR.exists():
        for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
            key = path.name.replace(".schema.json", "")
            schemas[key] = {"href": f"/schemas/finance/{path.name}", "path": str(path.relative_to(ROOT))}
    return schemas


def _write_public_schema_files() -> None:
    public_schema_dir = ROOT / "public" / "schemas" / "finance"
    if not SCHEMA_DIR.exists():
        return
    public_schema_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
        payload = json.loads(path.read_text())
        atomic_write_json(public_schema_dir / path.name, payload, indent=2, allow_nan=False)


def _schema_for_path(path: Path) -> str | None:
    name = path.name
    if name == "latest.json":
        return "latest"
    if name in {"quant.json", "quant-summary.json"}:
        return "quant"
    if name == "portfolio-ii.json":
        return "portfolio_ii"
    if name in {"managers.json"}:
        return "manager_radar"
    if name == "carver.json":
        return "carver"
    if name == "flow.json":
        return "flow"
    return None


def _status_for_payload(filename: str, payload: dict[str, Any]) -> str:
    if filename == "latest.json":
        return str(_nested(payload, "freshness", "status") or payload.get("status") or "ok")
    if filename == "quant.json":
        return str(_nested(payload, "quant", "status") or payload.get("status") or "unknown")
    if filename == "managers.json":
        radar = _as_dict(payload.get("manager_radar"))
        return "ok" if radar.get("manager_count") and _as_list(radar.get("manager_status")) else str(payload.get("status") or "partial")
    if filename == "flow.json":
        return _overall_status(
            [
                _nested(payload, "institutional_flow", "status"),
                _nested(payload, "flow_signal_portfolio", "status"),
                payload.get("status"),
            ]
        )
    if filename in {"market.json", "macro.json"} and isinstance(payload.get("carver"), dict):
        return _overall_status([payload.get("status"), _nested(payload, "carver", "status")])
    return str(payload.get("status") or _nested(payload, "freshness", "status") or "ok")


def _artifact_coverage(filename: str, payload: dict[str, Any]) -> dict[str, Any]:
    if filename == "latest.json":
        quant = _as_dict(payload.get("quant"))
        return {
            "top_level_keys": len(payload),
            "quant_rankings": len(_as_list(quant.get("rankings"))),
            "manager_count": _nested(payload, "manager_radar", "manager_count"),
        }
    if filename == "quant.json":
        quant = _as_dict(payload.get("quant"))
        return {
            "rankings": len(_as_list(quant.get("rankings"))),
            "portfolio_ii_holdings": len(_as_list(_as_dict(quant.get("portfolio_ii")).get("holdings"))),
        }
    if filename == "portfolio-ii.json":
        portfolio_ii = _as_dict(payload.get("portfolio_ii"))
        return {
            "holdings": len(_as_list(portfolio_ii.get("holdings"))),
            "factor_weights": len(_as_list(portfolio_ii.get("factor_weights"))),
        }
    if filename == "carver.json":
        carver = _as_dict(payload.get("carver"))
        return {"positions": len(_as_list(carver.get("positions")))}
    if filename == "flow.json":
        institutional = _as_dict(payload.get("institutional_flow"))
        flow_portfolio = _as_dict(payload.get("flow_signal_portfolio"))
        return {
            "symbols": len(_as_dict(institutional.get("by_symbol"))),
            "positions": len(_as_list(flow_portfolio.get("positions"))),
        }
    if filename == "managers.json":
        radar = _as_dict(payload.get("manager_radar"))
        return {
            "manager_count": radar.get("manager_count"),
            "top_consensus": len(_as_list(radar.get("top_consensus"))),
        }
    return {}


def _nested(payload: dict[str, Any], *keys: str) -> Any:
    value: Any = payload
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _first_symbol_match(rows: list[Any], symbol: str, *, keys: tuple[str, ...] = ("symbol", "Ticker")) -> dict[str, Any] | None:
    for row in rows:
        if not isinstance(row, dict):
            continue
        if any(str(row.get(key) or "").upper() == symbol for key in keys):
            return row
    return None


def _load_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(row) for key, row in value.items()}
    if isinstance(value, list):
        return [_json_safe(row) for row in value]
    if isinstance(value, tuple):
        return [_json_safe(row) for row in value]
    if isinstance(value, float) and (value != value or value in {float("inf"), float("-inf")}):
        return None
    return value
