"""Persist quant strategy_metrics over time for trend monitoring."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invest.config import DATA_DIR, ROOT
from invest.io import atomic_write_json

HISTORY_PATH = DATA_DIR / "quant_metrics_history.json"
PUBLIC_HISTORY_PATH = ROOT / "public" / "data" / "quant_metrics_history.json"
MAX_ENTRIES = 120


def _load_history() -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    try:
        raw = json.loads(HISTORY_PATH.read_text())
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def append_quant_metrics(
    quant_block: dict[str, Any],
    *,
    path: Path | None = None,
) -> dict[str, Any]:
    """Append one snapshot row; return summary {entries, latest_as_of}."""
    if quant_block.get("status") != "ok":
        return {"appended": False, "reason": quant_block.get("status")}
    target = path or HISTORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    metrics = dict(quant_block.get("strategy_metrics") or {})
    gate = quant_block.get("alpha_gate") or {}
    malv_gate = quant_block.get("malv_gate") or {}
    entry = {
        "as_of": quant_block.get("as_of"),
        "built_on": quant_block.get("built_on") or datetime.now(timezone.utc).isoformat(),
        "processed_count": quant_block.get("processed_count"),
        "alpha_gate_pass": gate.get("pass"),
        "alpha_gate_reason": gate.get("reason"),
        "malv_gate_pass": malv_gate.get("pass"),
        **{k: v for k, v in metrics.items() if v is not None},
    }
    history = _load_history() if target == HISTORY_PATH else []
    if target != HISTORY_PATH and target.exists():
        try:
            history = json.loads(target.read_text())
            if not isinstance(history, list):
                history = []
        except Exception:
            history = []
    # de-dupe same as_of
    history = [h for h in history if h.get("as_of") != entry.get("as_of")]
    history.append(entry)
    history = history[-MAX_ENTRIES:]
    atomic_write_json(target, history, indent=2)
    PUBLIC_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(PUBLIC_HISTORY_PATH, history, indent=2)
    return {"appended": True, "entries": len(history), "latest_as_of": entry.get("as_of")}
