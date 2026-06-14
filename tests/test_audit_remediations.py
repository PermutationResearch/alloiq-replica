from __future__ import annotations

import json

import pytest

from invest.freshness import build_freshness_contract
from invest.gw_sync import sync_gw_portfolio
from invest.positions import _from_http
from invest.quant.universe import build_quant_universe
from invest.engine.risk_model import (
    PROVIDER_SCHEMA_VERSION,
    _load_provider_snapshots,
    _provider_paths,
    _validate_provider_snapshot,
)


def test_missing_required_blocks_downgrade_freshness() -> None:
    payload = {
        "as_of": "2026-06-14",
        "site": {"built_at": "2026-06-14T12:00:00+00:00", "stale_status": {"max_age_hours": 9999}},
        "data_health": {"sources": [{"source": "prices", "status": "ok"}]},
    }

    freshness = build_freshness_contract(payload)

    assert freshness["status"] == "partial"
    assert any(row["source"] == "market" for row in freshness["missing_inputs"])


def test_quant_universe_keeps_optional_symbols(monkeypatch) -> None:
    import invest.quant.core as qcore

    monkeypatch.setattr(qcore, "tickers", ["NVDA"])
    monkeypatch.setattr("invest.quant.universe.theme_supplemental_symbols", lambda: [])

    universe = build_quant_universe(
        {"AAPL": 1.0},
        ["MSFT"],
        consensus_symbols=["GOOG"],
        max_tickers=4,
    )

    assert universe == ["AAPL", "MSFT", "GOOG", "NVDA"]


def test_http_position_feed_refuses_token_over_plain_http(monkeypatch) -> None:
    monkeypatch.setenv("THELMA_POSITIONS_TOKEN", "secret")
    cfg = {"http": {"url": "http://example.com/positions", "token_env": "THELMA_POSITIONS_TOKEN"}}

    with pytest.raises(ValueError, match="non-HTTPS"):
        _from_http(cfg, normalize=True)


def test_sync_gw_validates_and_dry_runs_repo_local_payload(tmp_path, monkeypatch, capsys) -> None:
    import invest.gw_sync as gw_sync

    monkeypatch.setattr(gw_sync, "REPO_ROOT", tmp_path)
    source = tmp_path / "latest.json"
    source.write_text(
        json.dumps(
            {
                "portfolio": {
                    "by_symbol": [
                        {"symbol": "AAPL", "weight_pct": 60},
                        {"symbol": "AAPL", "weight_pct": 10},
                        {"symbol": "MSFT", "weight": 0.2},
                    ]
                }
            }
        )
    )
    target = tmp_path / "gw.yaml"

    sync_gw_portfolio(source_path=source, target_path=target, dry_run=True)

    assert not target.exists()
    out = capsys.readouterr().out
    assert "AAPL" in out
    assert "weight_pct: 70.0" in out


def test_risk_provider_validation_rejects_external_paths(tmp_path, monkeypatch) -> None:
    import invest.engine.risk_model as risk_model

    outside = tmp_path / "provider.json"
    outside.write_text(json.dumps({"provider": "toraniko"}))
    monkeypatch.setenv("THELMA_RISK_PROVIDER_FILE", str(outside))
    monkeypatch.setattr(risk_model, "DATA_DIR", tmp_path / "repo-data")

    snapshots, failures = _load_provider_snapshots({"AAPL", "MSFT"})

    assert snapshots == []
    assert failures
    assert failures[0]["reason"] == "path outside data/risk_model"


def test_risk_provider_validation_accepts_schema_checked_snapshot(tmp_path) -> None:
    snapshot = {
        "provider": "toraniko",
        "schema_version": PROVIDER_SCHEMA_VERSION,
        "as_of": "2026-06-14",
        "horizon": "1m",
        "sample_size": 40,
        "symbol_exposures": {
            "AAPL": {"MKTBETA": 0.1},
            "MSFT": {"MKTBETA": -0.2},
            "NVDA": {"MKTBETA": 0.3},
            "GOOG": {"MKTBETA": 0.4},
            "AMZN": {"MKTBETA": 0.5},
        },
        "regression": {"factor_returns": {"MKTBETA": 1.2}},
    }

    valid, reason = _validate_provider_snapshot(snapshot, path=tmp_path / "latest.json", universe=set(snapshot["symbol_exposures"]))

    assert reason is None
    assert valid is not None
    assert valid["_path"].endswith("latest.json")


def test_etf_issuer_holdings_not_schema_validated_as_provider(tmp_path, monkeypatch) -> None:
    import invest.engine.risk_model as risk_model

    monkeypatch.delenv("THELMA_RISK_PROVIDER_FILE", raising=False)
    monkeypatch.delenv("TORANIKO_RISK_SNAPSHOT", raising=False)
    monkeypatch.delenv("HSR_RISK_SNAPSHOT", raising=False)
    monkeypatch.setattr(risk_model, "DATA_DIR", tmp_path)

    provider_paths = [str(path) for path in _provider_paths()]

    assert str(tmp_path / "risk_model" / "etf_issuer_holdings" / "latest.json") not in provider_paths
