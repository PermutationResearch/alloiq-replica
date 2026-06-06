from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable

from invest.mcp.yfinance_provider import YFinanceProvider

PROVIDER = YFinanceProvider()


TOOLS: dict[str, dict[str, Any]] = {
    "get_valuation_snapshot": {
        "description": "Return price, valuation, quality, growth, balance-sheet risk, and factor-ready inputs for one ticker.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    "compare_fundamentals": {
        "description": "Return yfinance snapshots plus cross-sectional 0-100 rank scores for multiple tickers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tickers": {"type": "array", "items": {"type": "string"}, "minItems": 1}
            },
            "required": ["tickers"],
        },
    },
}


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "get_valuation_snapshot":
        return PROVIDER.snapshot(str(arguments["ticker"]))
    if name == "compare_fundamentals":
        tickers = [str(ticker) for ticker in arguments["tickers"]]
        return PROVIDER.compare(tickers)
    raise ValueError(f"unknown tool: {name}")


def _tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "description": spec["description"],
            "inputSchema": spec["inputSchema"],
        }
        for name, spec in TOOLS.items()
    ]


def _response(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_rpc(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}
    try:
        if method == "initialize":
            return _response(
                request_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "thelma-yfinance", "version": "0.1.0"},
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return _response(request_id, {"tools": _tool_list()})
        if method == "tools/call":
            result = _call_tool(str(params.get("name")), params.get("arguments") or {})
            return _response(
                request_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, indent=2, sort_keys=True),
                        }
                    ],
                    "isError": False,
                },
            )
        return _error(request_id, -32601, f"method not found: {method}")
    except Exception as exc:
        return _error(request_id, -32000, str(exc))


def serve_stdio() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
            response = handle_rpc(message)
        except Exception as exc:
            response = _error(None, -32700, str(exc))
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="Thelma yfinance MCP server")
    parser.add_argument("--list-tools", action="store_true", help="Print tool metadata and exit")
    parser.add_argument("--call", choices=sorted(TOOLS), help="Call one tool directly for local testing")
    parser.add_argument("--args", default="{}", help="JSON arguments for --call")
    args = parser.parse_args()
    if args.list_tools:
        print(json.dumps({"tools": _tool_list()}, indent=2))
        return
    if args.call:
        print(json.dumps(_call_tool(args.call, json.loads(args.args)), indent=2, sort_keys=True))
        return
    serve_stdio()


if __name__ == "__main__":
    main()
