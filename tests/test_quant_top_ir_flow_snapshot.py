from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEMO_PRO_QUANT = ROOT / "public" / "data" / "demo-pro-quant.json"


def test_demo_pro_quant_top_ir_rows_publish_flow_context():
    payload = json.loads(DEMO_PRO_QUANT.read_text())
    quant = payload["quant"]
    rows = quant["top_ir_book"]
    coverage = quant["top_ir_flow_coverage"]

    assert len(rows) == 20
    assert coverage["total"] == len(rows)
    assert coverage["with_dpi"] == coverage["total"]
    assert coverage["missing_symbols"] == []
    assert coverage["source"] in {"institutional_flow", "cached_flow_artifact"}
    assert coverage["period_end"]

    rows_with_flow = [
        row
        for row in rows
        if row.get("flow_dpi_pct") is not None
        or row.get("flow_pct_bot") is not None
        or row.get("flow_total_volume")
    ]
    assert len(rows_with_flow) == coverage["with_dpi"]
    assert all(row.get("flow_signal") in {"Buy", "Sell", "Neutral"} for row in rows_with_flow)
    assert any(row.get("flow_signal") in {"Buy", "Sell"} for row in rows_with_flow)
    assert all(row.get("flow_buy_pressure_score") is not None for row in rows_with_flow)
    assert all(row.get("flow_bought_volume") is not None for row in rows_with_flow)


def test_demo_pro_quant_top_ir_missing_flow_is_explicit():
    payload = json.loads(DEMO_PRO_QUANT.read_text())
    quant = payload["quant"]
    rows_by_symbol = {row["symbol"]: row for row in quant["top_ir_book"]}
    missing = quant["top_ir_flow_coverage"]["missing_symbols"]

    assert set(missing).issubset(rows_by_symbol)
    if not missing:
        assert quant["top_ir_flow_coverage"]["with_dpi"] == quant["top_ir_flow_coverage"]["total"]
    for symbol in missing:
        row = rows_by_symbol[symbol]
        assert row["flow_signal"] == "Neutral"
        assert row["flow_dpi_pct"] is None
        assert row["flow_buy_pressure_score"] is None
