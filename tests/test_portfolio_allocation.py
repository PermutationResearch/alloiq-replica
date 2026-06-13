from __future__ import annotations

from datetime import date

import pandas as pd

from invest.portfolio_allocation import append_flow_sleeve_backtest


def test_append_flow_sleeve_backtest_adds_selectable_market_strategy(monkeypatch):
    dates = pd.bdate_range(end=date.today(), periods=160)
    closes = pd.DataFrame(
        {
            "AAA": [100 + i * 0.10 for i in range(len(dates))],
            "BBB": [80 + i * 0.06 for i in range(len(dates))],
            "SPY": [400 + i * 0.08 for i in range(len(dates))],
        },
        index=dates,
    )

    monkeypatch.setattr("invest.portfolio_allocation._fetch_daily_closes", lambda *args, **kwargs: closes)
    monkeypatch.setattr("invest.portfolio_allocation._fetch_ohlc", lambda *args, **kwargs: {})

    market = {
        "status": "ok",
        "available_cash": 25000,
        "portfolio_names": ["Set 1", "Best Performing"],
        "strategies": {"Set 1": {"name": "Set 1", "allocation": []}},
        "risk_by_strategy": {"Set 1": []},
        "backtest": {
            "period_months": 6,
            "series": {"Set 1": []},
            "summary": [{"strategy": "Set 1", "sharpe_ratio": 1.0}],
        },
    }
    flow = {
        "status": "ok",
        "title": "Flow + Signals Portfolio",
        "positions": [
            {"symbol": "AAA", "proposed_weight": 0.6},
            {"symbol": "BBB", "proposed_weight": 0.4},
        ],
    }

    result = append_flow_sleeve_backtest(market, flow)

    assert result["portfolio_names"] == ["Set 1", "Flow + Signals Portfolio", "Best Performing"]
    assert "Flow + Signals Portfolio" in result["strategies"]
    assert "Flow + Signals Portfolio" in result["risk_by_strategy"]
    assert "Flow + Signals Portfolio" in result["backtest"]["series"]
    assert any(row["strategy"] == "Flow + Signals Portfolio" for row in result["backtest"]["summary"])

    flow_strategy = result["strategies"]["Flow + Signals Portfolio"]
    assert flow_strategy["position_count"] == 2
    assert [row["symbol"] for row in flow_strategy["allocation"]] == ["AAA", "BBB"]
