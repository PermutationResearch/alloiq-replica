from __future__ import annotations

import json
from pathlib import Path

from invest.agent_api import load_latest_payload
from invest.schemas import (
    SCHEMA_VALIDATORS,
    validate_carver,
    validate_flow,
    validate_latest,
    validate_manager_radar,
    validate_portfolio_ii,
    validate_quant,
)


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas" / "finance"


def test_json_schema_files_are_present_and_parseable():
    expected = {f"{name}.schema.json" for name in SCHEMA_VALIDATORS}
    actual = {path.name for path in SCHEMA_DIR.glob("*.schema.json")}

    assert expected <= actual
    for path in SCHEMA_DIR.glob("*.schema.json"):
        schema = json.loads(path.read_text())
        assert schema["$schema"].startswith("https://json-schema.org/")
        assert schema["type"] == "object"
        assert schema["required"]


def test_current_latest_satisfies_python_schema_contracts():
    latest = load_latest_payload()
    quant = latest["quant"]
    flow = {
        "institutional_flow": latest["institutional_flow"],
        "flow_signal_portfolio": latest["flow_signal_portfolio"],
    }

    assert validate_latest(latest) == []
    assert validate_quant(quant) == []
    assert validate_portfolio_ii(quant["portfolio_ii"]) == []
    assert validate_manager_radar(latest["manager_radar"]) == []
    assert validate_carver(latest["carver"]) == []
    assert validate_flow(flow) == []
