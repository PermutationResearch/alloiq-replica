from __future__ import annotations

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CORE_PATH = ROOT / "invest" / "quant" / "core.py"
SNAPSHOT_PATH = ROOT / "public" / "data" / "demo-pro-quant.json"


EXPECTED_PORTFOLIO_II_METRIC_WEIGHTS = {
    "(Dividends + Share Buyback) / FCF": 5.5,
    "Asset Turnover": 5.0,
    "CapEx / (Depr + Amor)": 5.0,
    "Current Ratio": 6.5,
    "Debt Ratio": 6.5,
    "Dividends / FCF": 6.0,
    "Gross Profit Margin": 8.0,
    "Interest Coverage": 3.0,
    "Inventory Turnover": 5.0,
    "Net Profit Margin": 7.0,
    "Quick Ratio": 5.0,
    "Return on Assets": 6.5,
    "Return on Equity": 7.5,
    "Share Buyback / FCF": 6.0,
    "Assets Growth TTM": 6.0,
    "Earnings Growth TTM": 6.0,
    "Assets Growth QOQ": 7.5,
    "Earnings Growth QOQ": 7.0,
    "Assets Growth YOY": 6.0,
    "Earnings Growth YOY": 7.0,
    "FCF Growth TTM": 5.5,
    "Sales Growth TTM": 6.0,
    "FCF Growth QOQ": 6.5,
    "Sales Growth QOQ": 6.0,
    "FCF Growth YOY": 6.5,
    "Sales Growth YOY": 7.0,
    "Dividend Yield": 4.5,
    "Earnings Yield": 7.0,
    "FCF Yield": 7.0,
    "Market-Cap": 5.0,
    "P/E": 5.0,
    "P/Sales": 5.0,
    "Free Cash Flow": 4.0,
    "Operating Margin": 5.0,
    "Free Cash Flow to Net Income": 6.0,
    "Liabilities to Equity Ratio": 5.0,
    "Earnings Per Share, Diluted": 5.0,
    "Sales Per Share": 5.0,
    "Piotroski F-Score": 7.0,
    "Free Cash Flow Per Share": 6.0,
    "Dividend Payout Ratio": 0.0,
    "Operating Leverage": 6.0,
    "Sharpe Ratio": 20.0,
    "Relative Z-Score": 20.0,
    "Cash Return On Invested Capital": 6.5,
    "Return On Invested Capital": 6.5,
}

EXPECTED_PORTFOLIO_II_COLUMNS = {
    "Dividends_Plus_Buyback_to_FCF": 5.5,
    "Asset_Turnover": 5.0,
    "CapEx_to_DepAmor": 5.0,
    "Current_Ratio": 6.5,
    "Debt_Ratio": 6.5,
    "Dividends_to_FCF": 6.0,
    "Gross_Profit_Margin": 8.0,
    "Interest_Coverage": 3.0,
    "Inventory_Turnover": 5.0,
    "Net_Profit_Margin": 7.0,
    "Quick_Ratio": 5.0,
    "ROA": 6.5,
    "ROE": 7.5,
    "Share_Buyback_to_FCF": 6.0,
    "Assets_Growth_TTM": 6.0,
    "Earnings_Growth_TTM": 6.0,
    "Assets_Growth_QOQ": 7.5,
    "Earnings_Growth_QOQ": 7.0,
    "Assets_Growth_YOY": 6.0,
    "Earnings_Growth_YOY": 7.0,
    "FCF_Growth_TTM": 5.5,
    "Sales_Growth_TTM": 6.0,
    "FCF_Growth_QOQ": 6.5,
    "Sales_Growth_QOQ": 6.0,
    "FCF_Growth_YOY": 6.5,
    "Sales_Growth_YOY": 7.0,
    "Dividend_Yield": 4.5,
    "Earnings_Yield": 7.0,
    "FCF_Yield": 7.0,
    "Market_Cap": 5.0,
    "PE_Ratio": 5.0,
    "PS_Ratio": 5.0,
    "Free_Cash_Flow": 4.0,
    "Operating_Margin": 5.0,
    "FCF_to_Net_Income": 6.0,
    "Liabilities_to_Equity": 5.0,
    "EPS_Diluted": 5.0,
    "Sales_Per_Share": 5.0,
    "Piotroski_F-Score": 7.0,
    "FCF_Per_Share": 6.0,
    "Dividend_Payout_Ratio": 0.0,
    "Operating_Leverage": 6.0,
    "Sharpe_Ratio": 20.0,
    "Relative_Z_Score": 20.0,
    "Cash_ROIC": 6.5,
    "ROIC": 6.5,
}


def _core_tree() -> ast.Module:
    return ast.parse(CORE_PATH.read_text())


def _literal_assign(tree: ast.Module, name: str):
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"Could not find literal assignment for {name}")


def _metric_name_map(tree: ast.Module) -> dict[str, str]:
    metric_map = _literal_assign(tree, "METRIC_NAME_MAP")
    for node in tree.body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if not isinstance(call.func, ast.Attribute) or call.func.attr != "update":
            continue
        if not isinstance(call.func.value, ast.Name) or call.func.value.id != "METRIC_NAME_MAP":
            continue
        if call.args:
            metric_map.update(ast.literal_eval(call.args[0]))
    return metric_map


def test_portfolio_ii_metric_weights_match_alpha_vol_target_momentum_sheet():
    tree = _core_tree()
    actual = _literal_assign(tree, "portfolio_ii_metric_weights")

    assert actual == EXPECTED_PORTFOLIO_II_METRIC_WEIGHTS
    assert len(actual) == 46
    assert sum(1 for weight in actual.values() if weight > 0) == 45
    assert actual["Dividend Payout Ratio"] == 0.0


def test_portfolio_ii_labels_map_to_quant_columns():
    tree = _core_tree()
    reverse_metric_map = {label: key for key, label in _metric_name_map(tree).items()}
    mapped = {
        reverse_metric_map.get(label, label): weight
        for label, weight in EXPECTED_PORTFOLIO_II_METRIC_WEIGHTS.items()
    }

    assert mapped == EXPECTED_PORTFOLIO_II_COLUMNS


def test_published_quant_snapshot_exposes_portfolio_ii_sheet():
    payload = json.loads(SNAPSHOT_PATH.read_text())
    portfolio_ii = payload["quant"]["portfolio_ii"]
    factor_rows = portfolio_ii["factor_weights"]
    rows_by_label = {row["label"]: row for row in factor_rows}
    weighted_rows = [row for row in factor_rows if row["weight"] > 0]
    available_rows = [row for row in weighted_rows if row["available"]]
    missing_rows = [row for row in weighted_rows if not row["available"]]

    assert portfolio_ii["status"] == "ok"
    assert portfolio_ii["factor_weight_count"] == 45
    assert portfolio_ii["available_factor_count"] == len(available_rows)
    assert len(factor_rows) == 46
    assert set(rows_by_label) == set(EXPECTED_PORTFOLIO_II_METRIC_WEIGHTS)
    assert portfolio_ii["missing_factors"] == missing_rows

    for label, expected_weight in EXPECTED_PORTFOLIO_II_METRIC_WEIGHTS.items():
        row = rows_by_label[label]
        assert row["weight"] == expected_weight
        assert isinstance(row["present"], bool)
        assert isinstance(row["available"], bool)
        assert isinstance(row["non_null_count"], int)
        assert row["non_null_count"] >= 0
        assert 0.0 <= row["coverage_pct"] <= 100.0
        assert row["available"] is (row["present"] and row["non_null_count"] > 0)
