from __future__ import annotations

from types import SimpleNamespace

import invest.pipeline_lanes as lanes


def test_prices_lane_preserves_cached_benchmark_when_price_coverage_zero(monkeypatch):
    latest = {
        "as_of": "2026-06-08",
        "session": "premarket",
        "site": {"built_at": "2026-06-08T12:00:00+00:00"},
        "portfolio_benchmark": {
            "primary_portfolio_return": 12.3,
            "primary_price_coverage_pct": 90.0,
            "horizon_returns": [{"key": "3m", "label": "3M", "portfolio_return": 12.3}],
            "benchmarks": [{"name": "Nasdaq 100", "portfolio_vs_benchmark": 4.2}],
            "action_queue": [{"symbol": "GOOG"}],
            "exposure_gaps": [{"bucket": "ai"}],
        },
        "market_overview": {"status": "ok", "cached": "market"},
        "macro": {"status": "ok", "cached": "macro"},
    }
    captured = {}

    monkeypatch.setattr(lanes, "_load_latest", lambda: latest)
    monkeypatch.setattr(lanes, "load_portfolio_snapshot", lambda: SimpleNamespace(weights={"GOOG": 0.6, "NVDA": 0.4}))
    monkeypatch.setattr(lanes, "load_risk", lambda: {"tier1_keys": []})
    monkeypatch.setattr(lanes, "_cached_managers", lambda: ([], []))
    monkeypatch.setattr(lanes, "build_consensus", lambda flat_holdings, tier1: {})
    monkeypatch.setattr(lanes, "macro_symbols", lambda: [])
    monkeypatch.setattr(lanes, "commodity_proxy_symbols", lambda: [])
    monkeypatch.setattr(
        lanes,
        "fetch_prices",
        lambda symbols: {symbol: {"last_price": None, "returns": {}} for symbol in symbols},
    )
    monkeypatch.setattr(lanes, "build_macro_block", lambda prices: {"status": "ok", "empty_prices": True})
    monkeypatch.setattr(
        lanes,
        "build_market_overview_block",
        lambda *args, **kwargs: {"status": "ok", "empty_prices": True},
    )

    def fail_benchmark_build(*args, **kwargs):
        raise AssertionError("zero price coverage should preserve cached benchmark")

    monkeypatch.setattr(lanes, "build_portfolio_benchmark", fail_benchmark_build)

    def fake_write(payload, *, lane, run_kind):
        captured["payload"] = payload
        return {"status": payload["portfolio_benchmark"]["status"], "built_at": payload["site"]["built_at"]}

    monkeypatch.setattr(lanes, "write_single_lane_artifact", fake_write)

    artifact = lanes.run_prices_lane(kind="premarket")
    payload = captured["payload"]

    assert artifact["status"] == "partial"
    assert payload["portfolio_benchmark"]["status"] == "partial"
    assert payload["portfolio_benchmark"]["primary_portfolio_return"] == 12.3
    assert payload["portfolio_benchmark"]["benchmarks"][0]["name"] == "Nasdaq 100"
    assert "0 current portfolio prices" in payload["portfolio_benchmark"]["reason"]
    assert payload["market_overview"]["status"] == "partial"
    assert payload["freshness"]["status"] == "partial"
