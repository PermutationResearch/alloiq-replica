from __future__ import annotations

import json
from pathlib import Path

from invest.agent_api import (
    AGENT_ENDPOINTS,
    build_agent_payloads,
    build_audit_report,
    build_public_data_manifest,
    load_latest_payload,
    ticker_context,
)


ROOT = Path(__file__).resolve().parents[1]
FULL_LATEST_PATH = ROOT / "data" / "latest.json"


def test_agent_payloads_expose_compact_explain_blocks():
    latest = load_latest_payload()
    payloads = build_agent_payloads(latest)

    assert set(payloads) == set(AGENT_ENDPOINTS)
    assert payloads["portfolio-ii"]["explain"]["model"] == "Alpha Vol Target Momentum"
    assert payloads["quant-summary"]["explain"]["optimizer_contract"]
    assert payloads["carver"]["explain"]["summary"]
    assert payloads["managers"]["explain"]["freshness_rule"]
    assert payloads["flow"]["explain"]["coverage_note"]

    latest_size = FULL_LATEST_PATH.stat().st_size
    for name, payload in payloads.items():
        encoded = json.dumps(payload, allow_nan=False)
        assert len(encoded.encode("utf-8")) < latest_size, name


def test_public_manifest_tracks_data_and_agent_artifacts():
    latest = load_latest_payload()
    payloads = build_agent_payloads(latest)
    manifest = build_public_data_manifest(
        latest,
        agent_manifest={
            "endpoints": {
                f"agent/{name}": {"key": f"agent/{name}", "href": f"/agent/{name}.json", "status": payload["status"]}
                for name, payload in payloads.items()
            }
        },
    )

    assert manifest["schema_version"] == "thelma-public-manifest-v2"
    assert "data/latest" in manifest["artifacts"]
    assert manifest["agent"]["endpoints"]
    assert manifest["schemas"]["portfolio_ii"]["href"].endswith("/portfolio_ii.schema.json")


def test_audit_report_covers_core_blocks():
    latest = load_latest_payload()
    report = build_audit_report(latest)

    assert report["status"] in {"ok", "partial"}
    assert report["coverage"]["quant_rankings"] > 0
    assert report["coverage"]["portfolio_ii_holdings"] > 0
    assert report["coverage"]["manager_count"] > 0
    assert report["coverage"]["carver_positions"] > 0
    assert report["coverage"]["flow_symbols"] > 0
    assert all(row["status"] == "ok" for row in report["schemas"].values())


def test_ticker_context_joins_quant_manager_and_flow():
    latest = load_latest_payload()
    context = ticker_context("MU", latest=latest)

    assert context["ticker"] == "MU"
    assert any(
        context.get(key) is not None
        for key in ("quant_rank", "portfolio_ii_holding", "manager_ownership", "flow", "flow_portfolio_position")
    )
