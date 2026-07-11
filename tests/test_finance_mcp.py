from __future__ import annotations

import json

from invest.mcp.finance_server import handle_rpc


def test_finance_mcp_lists_agent_data_tools():
    response = handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})

    assert response is not None
    tools = response["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert "get_portfolio_ii" in names
    assert "get_ticker_context" in names


def test_finance_mcp_returns_portfolio_ii_payload():
    response = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "get_portfolio_ii", "arguments": {}},
        }
    )

    assert response is not None
    assert "error" not in response
    text = response["result"]["content"][0]["text"]
    payload = json.loads(text)
    assert payload["portfolio_ii"]["holdings"]
    assert payload["explain"]["model"] == "Alpha Vol Target Momentum"
