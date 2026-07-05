from __future__ import annotations

import pandas as pd

from invest.data_feeder.builder import build_data_feeder_snapshot
from invest.data_feeder.registry import load_metric_registry
from invest.data_feeder.replacements import (
    ALLOWED_DUPLICATE_REPLACEMENTS,
    MIN_REPLACEMENT_DOLLAR_VOLUME_90D,
    UNUSABLE_TICKER_REPLACEMENTS,
    apply_ticker_replacements,
    replacement_policy_for,
    score_ticker_replacements,
)


def test_metric_registry_covers_yaml_and_extra_metrics_without_quant_core() -> None:
    registry = load_metric_registry(
        extra_metrics=["Custom_Test_Metric"],
        include_core=False,
    )
    keys = set(registry.keys)

    assert "Revenue" in keys
    assert "Cash_Ratio" in keys
    assert "ROCE" in keys
    assert "Z_Score_Relative_2Y" in keys
    assert "Custom_Test_Metric" in keys


def test_replacement_map_schema_covers_all_entries() -> None:
    allowed_themes = {"space", "robotics_automation", "compute_power_energy"}
    seen_replacements: set[str] = set()

    assert len(UNUSABLE_TICKER_REPLACEMENTS) == 17
    for source, meta in UNUSABLE_TICKER_REPLACEMENTS.items():
        replacement = str(meta.get("ticker") or "").upper().strip()
        theme = str(meta.get("theme") or "")
        reason = str(meta.get("reason") or "")
        policy = replacement_policy_for(meta)

        assert source == source.upper()
        assert replacement
        assert replacement != source
        if replacement in seen_replacements:
            assert replacement in ALLOWED_DUPLICATE_REPLACEMENTS
        seen_replacements.add(replacement)
        assert theme in allowed_themes
        assert reason
        assert policy["mode"]
        assert policy["source_reason"]
        assert policy["selection_rule"]
        assert policy["theme_bucket"] == theme
        assert policy["liquidity_check"]["metric"] == "Dollar_Volume_90D"
        assert policy["liquidity_check"]["operator"] == ">="
        assert policy["liquidity_check"]["minimum"] == MIN_REPLACEMENT_DOLLAR_VOLUME_90D
        assert policy["liquidity_check"]["history_metric"] == "Return_252d"


def test_replacement_scoring_requires_theme_liquidity_and_one_year_history() -> None:
    _, _, replacements = apply_ticker_replacements(
        pd.DataFrame({"Ticker": ["AL", "AMED", "ANSS"]}),
        ["AL", "AMED", "ANSS"],
    )
    price_frame = pd.DataFrame(
        [
            {"Ticker": "LUNR", "Dollar_Volume_90D": 2_000_000, "Return_252d": 12.0},
            {"Ticker": "ASTS", "Dollar_Volume_90D": 500_000, "Return_252d": 8.0},
            {"Ticker": "RDW", "Dollar_Volume_90D": 2_500_000, "Return_252d": None},
        ]
    )

    scored, rejected = score_ticker_replacements(replacements, price_frame)
    by_ticker = {item["replacement_ticker"]: item for item in scored}

    assert by_ticker["LUNR"]["substitute_score"]["accepted"] is True
    assert by_ticker["LUNR"]["substitute_score"]["score"] == 100
    assert by_ticker["ASTS"]["substitute_score"]["has_minimum_liquidity"] is False
    assert by_ticker["RDW"]["substitute_score"]["has_one_year_history"] is False
    assert rejected == {"ASTS", "RDW"}


def test_data_feeder_snapshot_reports_missingness_and_cache(tmp_path) -> None:
    frame = pd.DataFrame(
        [
            {"Ticker": "AAPL", "Revenue": 100.0, "Cash_Ratio": 0.5, "ROCE": 12.0},
            {"Ticker": "MSFT", "Revenue": None, "Cash_Ratio": "", "ROCE": 15.0},
        ]
    )
    snapshot = build_data_feeder_snapshot(
        frame,
        as_of="2026-07-05",
        extra_metrics=["Revenue", "Cash_Ratio", "ROCE"],
        include_core_registry=False,
        cache_path=tmp_path / "value_cache.json",
    )

    assert snapshot["status"] == "ok"
    assert snapshot["ticker_count"] == 2
    assert snapshot["present_metric_count"] >= 3
    by_metric = {row["metric"]: row for row in snapshot["metric_coverage"]}
    assert by_metric["Revenue"]["coverage_pct"] == 50.0
    assert by_metric["Cash_Ratio"]["coverage_pct"] == 50.0
    assert by_metric["Revenue"]["fallback_available"] is True
    assert by_metric["Revenue"]["missing_reason"] == "partial_values_missing"
    assert snapshot["stocks_most_missing"][0]["ticker"] == "MSFT"
    assert snapshot["cache"]["values_written_this_run"] == 4


def test_data_feeder_replaces_unusable_tickers_before_fetch(tmp_path) -> None:
    frame = pd.DataFrame(
        [
            {"Ticker": "AL", "Revenue": 100.0},
            {"Ticker": "MSFT", "Revenue": 200.0},
        ]
    )

    snapshot = build_data_feeder_snapshot(
        frame,
        tickers=["AL", "MSFT"],
        as_of="2026-07-05",
        extra_metrics=["Revenue"],
        include_core_registry=False,
        cache_path=tmp_path / "value_cache.json",
    )

    assert snapshot["ticker_count"] == 2
    assert snapshot["coverage_universe_ticker_count"] == 2
    assert snapshot["ranked_quant_universe_count"] == 2
    assert snapshot["original_ticker_count"] == 2
    assert snapshot["replacement_count"] == 1
    assert snapshot["accepted_replacement_count"] == 0
    assert snapshot["net_added_count"] == 1
    assert snapshot["replacement_scoring_status"] == "not_scored_price_history_disabled"
    replacement = snapshot["ticker_replacements"][0]
    assert replacement["source_ticker"] == "AL"
    assert replacement["replacement_ticker"] == "LUNR"
    assert replacement["replacement_policy"]["mode"]
    assert replacement["replacement_policy"]["theme_bucket"] == "space"
    assert replacement["substitute_score"]["accepted"] is False
    assert {row["ticker"] for row in snapshot["stocks_most_missing"]} == {"LUNR", "MSFT"}


def test_yfinance_adapter_extracts_statement_and_derived_metrics() -> None:
    from invest.data_feeder.registry import MetricDefinition
    from invest.data_feeder.yfinance_adapter import YFinanceMetricAdapter

    adapter = YFinanceMetricAdapter()
    bundle = {
        "info": {"marketCap": 1_000.0},
        "financials": pd.DataFrame(
            {"2025": [250.0, 80.0, 20.0, 100.0], "2024": [200.0, 70.0, 10.0, 80.0]},
            index=["Total Revenue", "EBIT", "Research And Development", "Gross Profit"],
        ),
        "balance_sheet": pd.DataFrame(
            {"2025": [500.0, 140.0, 100.0, 220.0, 50.0, 20.0, 30.0]},
            index=[
                "Total Assets",
                "Total Liabilities Net Minority Interest",
                "Current Liabilities",
                "Stockholders Equity",
                "Cash And Cash Equivalents",
                "Intangible Assets",
                "Goodwill",
            ],
        ),
        "cashflow": pd.DataFrame({"2025": [40.0]}, index=["Free Cash Flow"]),
    }

    revenue = MetricDefinition(
        key="Revenue",
        label="Revenue",
        yfinance={"statement": "financials", "fields": ["Total Revenue"]},
    )
    cash_ratio = MetricDefinition(
        key="Cash_Ratio",
        label="Cash Ratio",
        yfinance={"derived": "cash_ratio"},
    )
    roce = MetricDefinition(
        key="ROCE",
        label="ROCE",
        yfinance={"derived": "roce"},
    )
    tangible_book = MetricDefinition(
        key="Tangible_Book_Value",
        label="Tangible Book Value",
        yfinance={"derived": "tangible_book_value"},
    )
    book_to_market = MetricDefinition(
        key="Book_to_Market_Ratio",
        label="Book-to-Market Ratio",
        yfinance={"derived": "book_to_market_ratio"},
    )
    rd_to_gross_profit = MetricDefinition(
        key="RD_to_Gross_Profit_2Y_Avg",
        label="R&D To Gross Profit 2Y Avg",
        yfinance={"derived": "rd_to_gross_profit_2y_avg"},
    )

    assert adapter.extract_metric(revenue, bundle) == 250.0
    assert adapter.extract_metric(cash_ratio, bundle) == 0.5
    assert round(adapter.extract_metric(roce, bundle), 2) == 20.0
    assert adapter.extract_metric(tangible_book, bundle) == 310.0
    assert adapter.extract_metric(book_to_market, bundle) == 0.22
    assert round(adapter.extract_metric(rd_to_gross_profit, bundle), 4) == 0.1625


def test_price_history_adapter_computes_hard_missing_metrics() -> None:
    from invest.data_feeder.price_history_adapter import build_price_history_metric_frame
    from invest.data_feeder.registry import MetricDefinition

    dates = pd.bdate_range("2025-01-01", periods=320)
    spy_close = pd.Series(100.0 + pd.Series(range(320), index=dates) * 0.12, index=dates)
    stock_close = spy_close * (1.0 + pd.Series(range(320), index=dates) / 2000.0)
    stock_history = pd.DataFrame({"Close": stock_close, "Volume": 1_000_000}, index=dates)
    spy_history = pd.DataFrame({"Close": spy_close, "Volume": 10_000_000}, index=dates)
    qqq_history = pd.DataFrame({"Close": stock_close * 0.9, "Volume": 8_000_000}, index=dates)
    base = pd.DataFrame(
        [
            {
                "Ticker": "AAPL",
                "Sector": "Technology",
                "PE_Ratio": 20.0,
                "PS_Ratio": 5.0,
                "ROE": 28.0,
                "ROIC": 19.0,
                "Net_Profit_Margin": 24.0,
                "Sales_Growth_TTM": 25.0,
                "Sales_Growth_YOY": 18.0,
                "EPS_Diluted": 5.0,
                "Dividend_Yield": 1.0,
                "Debt_Ratio": 0.3,
                "Carry": 8.0,
            }
        ]
    )
    metric_keys = [
        "Return_5d",
        "Return_10d",
        "Return_126d",
        "Return_252d",
        "Momentum",
        "Dollar_Volume_90D",
        "Beta_Down_Market",
        "Beta_Up_Market",
        "Rolling_Market_Correlation",
        "Best_Factor",
        "Correlation_Score",
        "Trend",
        "AR_Coeff",
        "Log_Log_Utility",
        "Vol_Autocorr",
        "Stop_Loss_Impact",
        "Hurst_Exponent",
        "Growth",
        "Value_Factor",
        "Profitability_Factor",
        "Vision",
        "Relative_Carry",
        "Risk_Flag",
        "Peter_Lynch_Fair_Value",
        "Peter_Lynch_Fair_Value_Upside",
        "Meets_Triple_Rule",
        "CS_Mean_Reversion",
    ]
    definitions = [
        MetricDefinition(key=key, label=key, source="price_history_derived")
        for key in metric_keys
    ]

    frame = build_price_history_metric_frame(
        ["AAPL"],
        histories={"AAPL": stock_history},
        etf_histories={"SPY": spy_history, "QQQ": qqq_history},
        base_frame=base,
        definitions=definitions,
    )

    assert frame.loc[0, "Return_5d"] > 0
    assert frame.loc[0, "Return_252d"] > 0
    assert frame.loc[0, "Momentum"] == frame.loc[0, "Return_252d"]
    assert frame.loc[0, "Dollar_Volume_90D"] > 0
    assert frame.loc[0, "Best_Factor"] in {"SPY", "QQQ"}
    assert frame.loc[0, "Growth"] == 18.0
    assert frame.loc[0, "Value_Factor"] > 0
    assert frame.loc[0, "Profitability_Factor"] > 0
    assert frame.loc[0, "Peter_Lynch_Fair_Value"] > 0
    assert frame.loc[0, "Risk_Flag"] in {"normal", "watch", "high"}
