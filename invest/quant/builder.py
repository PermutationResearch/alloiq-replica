"""Publish quant analysis into the live pipeline payload."""
from __future__ import annotations

import json
import traceback
from datetime import date, datetime, timezone
from typing import Any

from invest.config import DATA_DIR, PUBLIC_DATA
from invest.engine.flow_portfolio import flow_lookup_map
from invest.quant.engine import run_quant_snapshot
from invest.quant.metrics_history import append_quant_metrics
from invest.quant.universe import (
    DEFAULT_QUANT_MAX_TICKERS,
    build_quant_universe,
    consensus_symbols_from_payload,
    manager_symbols_from_payload,
)


def _attach_flow_fields(row: dict[str, Any], fr: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "flow_signal": fr.get("signal") or "Neutral",
        "flow_signal_squeeze_metrics": fr.get("signal_squeeze_metrics") or fr.get("signal"),
        "flow_signal_legacy": fr.get("signal_legacy"),
        "flow_buy_ratio": fr.get("buy_ratio"),
        "flow_buy_ratio_label": fr.get("buy_ratio_label"),
        "flow_buy_ratio_legacy": fr.get("buy_ratio_legacy"),
        "flow_buy_ratio_label_legacy": fr.get("buy_ratio_label_legacy"),
        "flow_pct_bot": fr.get("dpi_pct") or fr.get("pct_bot"),
        "flow_pct_bot_legacy": fr.get("pct_bot_legacy"),
        "flow_dpi_pct": fr.get("dpi_pct") or fr.get("pct_bot"),
        "flow_dix_dollar_pct": fr.get("dix_dollar_pct"),
        "flow_bought_volume": fr.get("bought_volume"),
        "flow_sold_volume": fr.get("sold_volume"),
        "flow_total_volume": fr.get("total_volume"),
        "flow_buy_pressure_score": fr.get("buy_pressure_score"),
    }


def _looks_like_institutional_flow(payload: dict[str, Any]) -> bool:
    return payload.get("status") == "ok" and any(
        key in payload for key in ("by_symbol", "watchlist", "market_wide", "period_end")
    )


def _ok_institutional_flow(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    nested = payload.get("institutional_flow")
    if isinstance(nested, dict) and _looks_like_institutional_flow(nested):
        return nested
    nested_payload = payload.get("payload")
    if isinstance(nested_payload, dict):
        nested = nested_payload.get("institutional_flow")
        if isinstance(nested, dict) and _looks_like_institutional_flow(nested):
            return nested
    if _looks_like_institutional_flow(payload):
        return payload
    return None


def _cached_institutional_flow() -> dict[str, Any] | None:
    """Load the freshest full flow artifact when latest.json is redacted by lane."""
    for path in (
        DATA_DIR / "artifacts" / "flow" / "latest.json",
        DATA_DIR / "flow.json",
        PUBLIC_DATA / "demo-pro-flow.json",
    ):
        try:
            payload = json.loads(path.read_text())
        except Exception:
            continue
        flow = _ok_institutional_flow(payload)
        if flow is not None:
            return flow
    return None


def enrich_quant_with_institutional_flow(
    quant: dict[str, Any],
    institutional_flow: dict[str, Any] | None,
    *,
    prices: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """Attach FINRA TRF buy ratio / DPI to top-IR risk-book rows (full map + on-demand supplement)."""
    if quant.get("status") != "ok":
        return quant
    top_ir = quant.get("top_ir_book") or []
    extra = [str(r.get("symbol") or "").upper() for r in top_ir if r.get("symbol")]
    flow_payload = _ok_institutional_flow(institutional_flow)
    flow_source = "institutional_flow"
    if flow_payload is None:
        flow_payload = _cached_institutional_flow()
        flow_source = "cached_flow_artifact" if flow_payload else "unavailable"
    by_symbol = flow_lookup_map(flow_payload, extra_symbols=extra, prices=prices)
    enriched: list[dict[str, Any]] = []
    with_flow = 0
    missing_symbols: list[str] = []
    for row in top_ir:
        sym = str(row.get("symbol") or "").upper().strip()
        fr = by_symbol.get(sym) or {}
        if fr.get("dpi_pct") is not None or fr.get("pct_bot") is not None or fr.get("total_volume"):
            with_flow += 1
        elif sym:
            missing_symbols.append(sym)
        enriched.append(_attach_flow_fields(row, fr))
    quant["top_ir_book"] = enriched
    quant["top_ir_flow_coverage"] = {
        "with_dpi": with_flow,
        "total": len(enriched),
        "source": flow_source,
        "period_end": flow_payload.get("period_end") if flow_payload else None,
        "missing_symbols": missing_symbols,
    }
    return quant


def build_quant_block(
    gw: dict[str, float],
    watchlist: list[str] | set[str],
    *,
    max_tickers: int = DEFAULT_QUANT_MAX_TICKERS,
    consensus_symbols: list[str] | set[str] | None = None,
    manager_symbols: list[str] | set[str] | None = None,
    extra_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    mgr = list(manager_symbols or [])
    if not mgr and extra_payload:
        mgr = manager_symbols_from_payload(extra_payload)
    consensus = list(consensus_symbols or [])
    if not consensus and extra_payload:
        consensus = consensus_symbols_from_payload(extra_payload)
    symbols = build_quant_universe(
        gw,
        watchlist,
        manager_symbols=mgr,
        consensus_symbols=consensus,
        max_tickers=max_tickers,
    )
    try:
        block = run_quant_snapshot(symbols, max_tickers=max_tickers, gw_weights=gw)
        block["universe_requested"] = len(symbols)
        block.setdefault("status", "ok")
        block["built_on"] = datetime.now(timezone.utc).isoformat()
        block["data_mode"] = "live_daily"
        if block.get("status") == "ok":
            hist = append_quant_metrics(block)
            block["metrics_history"] = hist
            if extra_payload is not None:
                block = enrich_quant_with_institutional_flow(
                    block,
                    extra_payload,
                )
        return block
    except Exception as exc:
        return {
            "status": "error",
            "reason": str(exc),
            "trace": traceback.format_exc(limit=6),
            "built_on": date.today().isoformat(),
        }


def cached_quant_block() -> dict[str, Any]:
    try:
        prior = json.loads((DATA_DIR / "latest.json").read_text())
        return prior.get("quant") or {"status": "cached_missing"}
    except Exception:
        return {"status": "cached_missing"}
