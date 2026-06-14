from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invest.config import DATA_DIR, managers
from invest.engine.consensus import ManagerHolding
from invest.io import atomic_write_json

STATE_DIR = DATA_DIR / "state"
CACHE_PATH = STATE_DIR / "pipeline_cache.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def holding_to_dict(h: ManagerHolding) -> dict[str, Any]:
    return asdict(h)


def holding_from_dict(row: dict[str, Any]) -> ManagerHolding:
    return ManagerHolding(**row)


def load_cache() -> dict[str, Any]:
    if not CACHE_PATH.exists():
        return {}
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(
    *,
    kind: str,
    manager_payloads: list[dict[str, Any]],
    flat_holdings: list[ManagerHolding],
    study_ideas: list[dict[str, Any]] | None = None,
    news_items: list[dict[str, Any]] | None = None,
    manager_scope: str = "all",
) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    cache = load_cache()
    cache.update(
        {
            "updated_at": _now_iso(),
            "last_kind": kind,
            "manager_scope": manager_scope,
            "manager_payload_count": len(manager_payloads),
            "manager_payloads": manager_payloads,
            "flat_holdings": [holding_to_dict(h) for h in flat_holdings],
        }
    )
    if study_ideas is not None:
        cache["study_ideas"] = study_ideas
        cache["weekly_research_as_of"] = datetime.now(timezone.utc).date().isoformat()
    if news_items is not None:
        cache["news_items"] = news_items
    atomic_write_json(CACHE_PATH, cache, indent=2)


def cached_manager_data(*, require_full: bool = False) -> tuple[list[dict[str, Any]], list[ManagerHolding]] | None:
    cache = load_cache()
    payloads = cache.get("manager_payloads")
    holdings_raw = cache.get("flat_holdings")
    if not payloads or not holdings_raw:
        return None
    configured = len(managers())
    cached_count = len(payloads)
    scope = cache.get("manager_scope", "all")
    if require_full:
        if scope != "all" or cached_count < max(8, int(configured * 0.5)):
            return None
    holdings = [holding_from_dict(row) for row in holdings_raw]
    return payloads, holdings


def cached_study_ideas() -> list[dict[str, Any]]:
    return load_cache().get("study_ideas") or []


def cached_news_items() -> list[dict[str, Any]]:
    return load_cache().get("news_items") or []


def cached_weekly_as_of() -> str | None:
    return load_cache().get("weekly_research_as_of")


def merge_from_previous_payload(previous: dict[str, Any], current: dict[str, Any], profile_kind: str) -> dict[str, Any]:
    """Carry forward weekly artifacts on daily runs when cache is empty."""
    if profile_kind == "weekly":
        return current
    ideas = current.get("ideas") or cached_study_ideas()
    if not ideas:
        ideas = (previous.get("weekly_research") or {}).get("ideas") or previous.get("ideas") or []
    if ideas:
        current["ideas"] = ideas
        current["weekly_research"] = {
            "as_of": cached_weekly_as_of() or (previous.get("weekly_research") or {}).get("as_of") or current["as_of"],
            "ideas": ideas,
            "refreshed_on_daily": True,
        }
    news = current.get("news")
    if not news:
        news = cached_news_items() or previous.get("news") or []
        current["news"] = news
    return current
