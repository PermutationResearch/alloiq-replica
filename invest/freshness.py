"""Stamp build freshness metadata on published payloads."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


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
    return payload
