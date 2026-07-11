from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from invest.agent_api import (
    build_audit_report,
    build_public_data_manifest,
    load_latest_payload,
    ticker_context,
)


TOOLS: dict[str, dict[str, Any]] = {
    "get_latest_manifest": {
        "description": "Return public data and agent endpoint statuses, schemas, freshness, and artifact coverage.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_freshness_report": {
        "description": "Return freshness, source-health, schema, and coverage diagnostics.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_portfolio_ii": {
        "description": "Return compact Portfolio II holdings, factor weights, coverage, and explain block.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_quant_summary": {
        "description": "Return compact quant rankings, gates, top IR table, flow coverage, and explain block.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_carver_positioning": {
        "description": "Return Robert Carver positioning, market read, asset-class coverage, and explain block.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_manager_radar": {
        "description": "Return compact 13F manager radar, consensus ownership, filing status, and explain block.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_flow_summary": {
        "description": "Return compact FINRA TRF/DPI flow summary and flow portfolio context.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_ticker_context": {
        "description": "Return agent-readable quant, Portfolio II, manager, and flow context for one ticker.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
}


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    latest = load_latest_payload()
    if name == "get_latest_manifest":
        return build_public_data_manifest(latest)
    if name == "get_freshness_report":
        return build_audit_report(latest)
    if name == "get_portfolio_ii":
        from invest.agent_api import build_portfolio_ii_payload

        return build_portfolio_ii_payload(latest)
    if name == "get_quant_summary":
        from invest.agent_api import build_quant_summary_payload

        return build_quant_summary_payload(latest)
    if name == "get_carver_positioning":
        from invest.agent_api import build_carver_payload

        return build_carver_payload(latest)
    if name == "get_manager_radar":
        from invest.agent_api import build_manager_payload

        return build_manager_payload(latest)
    if name == "get_flow_summary":
        from invest.agent_api import build_flow_payload

        return build_flow_payload(latest)
    if name == "get_ticker_context":
        return ticker_context(str(arguments["ticker"]), latest=latest)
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
                    "serverInfo": {"name": "thelma-finance-data", "version": "0.1.0"},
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
    parser = argparse.ArgumentParser(description="Thelma finance data MCP server")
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
