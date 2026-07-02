"""Stamp and normalize build freshness metadata on published payloads."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


SCREEN_BLOCKS: dict[str, str | None] = {
    "dashboard": None,
    "moves": "model_targets",
    "model-targets": "model_targets",
    "flow": "institutional_flow",
    "insiders": "insider_trading",
    "flow-portfolio": "flow_signal_portfolio",
    "research-alpha": "research_alpha",
    "commodity-cycle": "commodity_cycle",
    "quant": "quant",
    "market": "market_overview",
    "macro": "macro",
    "calendar": "calendars",
    "earnings": "earnings_events",
    "managers": "manager_radar",
    "research": "weekly_research",
    "news": "news",
    "audit": "audit",
    "method": "methodology",
    "engine": "engine",
}

ACCESS_GATED_SCREEN_BLOCKS = {
    "flow": "institutional_flow",
    "flow-portfolio": "flow_signal_portfolio",
    "commodity-cycle": "commodity_cycle",
    "quant": "quant",
    "earnings": "earnings_events",
    "managers": "manager_radar",
}


def stamp_payload_freshness(
    payload: dict[str, Any],
    *,
    kind: str = "postmarket",
    max_age_hours: int | None = None,
) -> dict[str, Any]:
    """Update site.built_at and stale_status after any publish or partial refresh."""
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    site = payload.setdefault("site", {})
    site["built_at"] = now
    if kind:
        site["last_run_kind"] = kind
        site["report_session"] = kind
    if max_age_hours is None:
        max_age_hours = 192 if kind == "weekly" else 20
    site["stale_status"] = {"is_stale_at_build": False, "max_age_hours": max_age_hours}
    payload["session"] = kind
    payload["freshness"] = build_freshness_contract(payload)
    return payload


def build_freshness_contract(
    payload: dict[str, Any],
    *,
    source_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return the normalized live/stale/partial envelope used by every screen."""
    site = payload.get("site") if isinstance(payload.get("site"), dict) else {}
    built_at = str(site.get("built_at") or "")
    max_age_hours = float(site.get("stale_status", {}).get("max_age_hours") or 192)
    source_rows = source_rows or _source_rows(payload)
    source_report = str(site.get("source_report") or "unknown")
    missing_inputs = _missing_inputs(source_rows) + _missing_block_inputs(payload)
    source_counts = _source_counts(source_rows)

    status = _overall_status(payload, source_counts, built_at, max_age_hours, missing_inputs)
    confidence = {
        "ok": "high",
        "partial": "medium",
        "stale": "medium",
        "failed": "low",
    }.get(status, "low")

    return {
        "status": status,
        "as_of": payload.get("as_of"),
        "built_at": built_at or None,
        "source_health": {
            **source_counts,
            "sources": source_rows,
        },
        "missing_inputs": missing_inputs,
        "confidence": confidence,
        "actionability": _actionability(status),
        "summary": _freshness_summary(status, source_counts, missing_inputs),
        "run_report": {
            "session": payload.get("session") or site.get("report_session"),
            "source_report": source_report,
            "data_mode": site.get("data_mode") or site.get("workflow"),
            "portfolio_rows": (site.get("portfolio_feed") or {}).get("row_count"),
            "quant_symbols_processed": (payload.get("quant") or {}).get("processed_count"),
            "weak_source_count": source_counts["partial"] + source_counts["stale"] + source_counts["failed"],
            "stale_blocks": [name for name, row in _screen_freshness(payload, status).items() if row["status"] == "stale"],
        },
        "screens": _screen_freshness(payload, status),
    }


def _source_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data_health = payload.get("data_health") if isinstance(payload.get("data_health"), dict) else {}
    rows = data_health.get("sources") if isinstance(data_health.get("sources"), list) else None
    if rows:
        return [dict(row) for row in rows if isinstance(row, dict)]
    methodology = payload.get("methodology") if isinstance(payload.get("methodology"), dict) else {}
    current = methodology.get("current_run") if isinstance(methodology.get("current_run"), dict) else {}
    rows = current.get("source_statuses") if isinstance(current.get("source_statuses"), list) else []
    return [dict(row) for row in rows if isinstance(row, dict)]


def _normalized_source_status(status: Any) -> str:
    value = str(status or "unknown").strip().lower()
    if value in {"ok", "live", "current", "available"}:
        return "ok"
    if value in {"stale", "cached", "cache", "cached_missing"}:
        return "stale"
    if value in {"failed", "failure", "error", "missing"}:
        return "failed"
    return "partial"


def _source_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"ok": 0, "partial": 0, "stale": 0, "failed": 0, "total": len(rows)}
    for row in rows:
        counts[_normalized_source_status(row.get("status"))] += 1
    return counts


def _missing_inputs(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    missing = []
    for row in rows:
        status = _normalized_source_status(row.get("status"))
        if status == "ok":
            continue
        missing.append(
            {
                "source": str(row.get("source") or row.get("label") or "unknown"),
                "status": status,
                "detail": str(row.get("detail") or "Source did not report a clean ok state."),
            }
        )
    return missing


def _missing_block_inputs(payload: dict[str, Any]) -> list[dict[str, str]]:
    missing: list[dict[str, str]] = []
    for screen, row in _screen_freshness(payload, "ok").items():
        status = str(row.get("status") or "ok")
        if status == "ok":
            continue
        missing.append(
            {
                "source": screen,
                "status": status,
                "detail": f"{screen} screen is {status}; verify this screen before acting.",
            }
        )
    return missing


def _overall_status(
    payload: dict[str, Any],
    source_counts: dict[str, int],
    built_at: str,
    max_age_hours: int,
    missing_inputs: list[dict[str, str]] | None = None,
) -> str:
    if not built_at:
        return "failed"
    if source_counts["total"] == 0:
        return "partial"
    if (payload.get("site") or {}).get("stale_status", {}).get("is_stale_at_build"):
        return "stale"
    try:
        built = datetime.fromisoformat(built_at.replace("Z", "+00:00"))
        age_hours = (datetime.now(timezone.utc) - built).total_seconds() / 3600
        if age_hours > max_age_hours:
            return "stale"
    except Exception:
        return "failed"
    if source_counts["failed"] and source_counts["ok"] == 0:
        return "failed"
    if source_counts["failed"] or source_counts["partial"] or source_counts["stale"]:
        return "partial"
    block_statuses = _block_statuses_for_overall(payload)
    if missing_inputs:
        return "partial"
    if "failed" in block_statuses or "partial" in block_statuses or "stale" in block_statuses:
        return "partial"
    return "ok"


def _actionability(status: str) -> str:
    if status == "ok":
        return "actionable"
    if status in {"partial", "stale"}:
        return "verify_before_action"
    return "do_not_act"


def _freshness_summary(status: str, counts: dict[str, int], missing: list[dict[str, str]]) -> str:
    if status == "ok":
        return f"{counts['ok']}/{counts['total'] or counts['ok']} sources are live/ok."
    if counts["total"] == 0:
        return "No source-health rows were published; verify source coverage before acting."
    if status == "stale":
        return "Snapshot is stale; refresh before using it for today's decisions."
    if status == "failed":
        return "Snapshot failed freshness checks; do not act on this build."
    first = missing[0]["source"] if missing else "one source"
    return f"Partial snapshot: {first} is degraded; verify before acting."


def _block_status(block: Any) -> str:
    if block is None:
        return "failed"
    if isinstance(block, dict):
        value = str(block.get("status") or "ok").strip().lower()
        if value in {"failed", "failure", "error", "missing"}:
            return "failed"
        if value in {"stale", "cached", "cached_missing"}:
            return "stale"
        if value in {"partial", "limited", "skipped", "degraded"}:
            return "partial"
        return "ok"
    return "ok"


def _block_statuses_for_overall(payload: dict[str, Any]) -> list[str]:
    statuses: list[str] = []
    for screen, key in SCREEN_BLOCKS.items():
        if key is None:
            continue
        statuses.append(_screen_block_status(payload, screen, key))
    return statuses


def _screen_freshness(payload: dict[str, Any], overall_status: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for screen, key in SCREEN_BLOCKS.items():
        block = payload if key is None else payload.get(key)
        status = overall_status if key is None else _screen_block_status(payload, screen, key)
        if overall_status in {"stale", "failed"}:
            status = overall_status
        out[screen] = {
            "status": status,
            "as_of": _block_as_of(block) or payload.get("as_of"),
            "built_at": (payload.get("site") or {}).get("built_at"),
            "confidence": {"ok": "high", "partial": "medium", "stale": "medium", "failed": "low"}.get(status, "low"),
        }
    return out


def _screen_block_status(payload: dict[str, Any], screen: str, key: str) -> str:
    block = payload.get(key)
    if block is None and _is_access_gated_block(payload, screen, key):
        return "ok"
    return _block_status(block)


def _is_access_gated_block(payload: dict[str, Any], screen: str, key: str) -> bool:
    if ACCESS_GATED_SCREEN_BLOCKS.get(screen) != key:
        return False
    access = payload.get("access") if isinstance(payload.get("access"), dict) else {}
    tier = str(access.get("tier") or "").strip().lower()
    features = access.get("premium_features")
    return tier in {"free", "public", "teaser"} and isinstance(features, list)


def _block_as_of(block: Any) -> Any:
    if isinstance(block, dict):
        return block.get("as_of") or block.get("built_on") or block.get("latest_as_of")
    return None
