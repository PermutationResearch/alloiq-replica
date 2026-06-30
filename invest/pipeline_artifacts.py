from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invest.config import DATA_DIR
from invest.io import atomic_write_text

ARTIFACT_ROOT = DATA_DIR / "artifacts"
ARTIFACT_SCHEMA_VERSION = "2026-06-lane-artifacts-v1"

LANE_BLOCKS: dict[str, tuple[str, ...]] = {
    "prices": ("portfolio_benchmark", "market_overview", "macro"),
    "flow": ("institutional_flow", "flow_signal_portfolio"),
    "13f": ("manager_radar",),
    "insiders": ("insider_trading", "transactions"),
    "quant": ("quant", "commodity_cycle"),
    "research_alpha": ("research_alpha", "model_targets", "risk_model", "portfolio_construction"),
    "publish": ("site", "freshness", "data_health", "audit", "methodology"),
}


def lane_names() -> list[str]:
    return list(LANE_BLOCKS)


def write_lane_artifacts(payload: dict[str, Any], *, run_kind: str | None = None) -> dict[str, Any]:
    """Split a published payload into latest + timestamped lane artifacts."""
    built_at = _built_at(payload)
    stamp = _artifact_stamp(built_at)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, Any] = {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "status": "ok",
        "as_of": payload.get("as_of"),
        "built_at": built_at,
        "run_kind": run_kind or payload.get("session"),
        "lanes": {},
    }
    for lane, keys in LANE_BLOCKS.items():
        artifact = build_lane_artifact(payload, lane=lane, keys=keys, built_at=built_at, run_kind=run_kind)
        lane_dir = ARTIFACT_ROOT / lane
        lane_dir.mkdir(parents=True, exist_ok=True)
        version_path = lane_dir / f"{stamp}.json"
        latest_path = lane_dir / "latest.json"
        text = json.dumps(artifact, indent=2, allow_nan=False) + "\n"
        atomic_write_text(version_path, text)
        atomic_write_text(latest_path, text)
        manifest["lanes"][lane] = {
            "status": artifact["status"],
            "as_of": artifact["as_of"],
            "built_at": artifact["built_at"],
            "href": str(latest_path.relative_to(DATA_DIR)),
            "version": version_path.name,
            "bytes": len(text.encode("utf-8")),
            "blocks": list(artifact["payload"].keys()),
            "missing_blocks": artifact["missing_blocks"],
            "confidence": artifact["confidence"],
        }

    manifest["status"] = _manifest_status(manifest)
    report = build_artifact_run_report(manifest)
    atomic_write_text(ARTIFACT_ROOT / "manifest.json", json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    atomic_write_text(ARTIFACT_ROOT / "run-report.json", json.dumps(report, indent=2, allow_nan=False) + "\n")
    return manifest


def write_single_lane_artifact(
    payload: dict[str, Any],
    *,
    lane: str,
    run_kind: str | None = None,
) -> dict[str, Any]:
    """Write one lane artifact and update the shared artifact manifest."""
    if lane not in LANE_BLOCKS:
        raise ValueError(f"Unknown lane {lane!r}; expected one of {', '.join(lane_names())}")
    built_at = _built_at(payload) or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    stamp = _artifact_stamp(built_at)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)

    artifact = build_lane_artifact(
        payload,
        lane=lane,
        keys=LANE_BLOCKS[lane],
        built_at=built_at,
        run_kind=run_kind,
    )
    lane_dir = ARTIFACT_ROOT / lane
    lane_dir.mkdir(parents=True, exist_ok=True)
    version_path = lane_dir / f"{stamp}.json"
    latest_path = lane_dir / "latest.json"
    text = json.dumps(artifact, indent=2, allow_nan=False) + "\n"
    atomic_write_text(version_path, text)
    atomic_write_text(latest_path, text)

    manifest = load_artifact_manifest()
    if manifest.get("status") == "missing":
        manifest = {
            "schema_version": ARTIFACT_SCHEMA_VERSION,
            "status": "ok",
            "as_of": payload.get("as_of"),
            "built_at": built_at,
            "run_kind": run_kind or payload.get("session"),
            "lanes": {},
        }
    manifest.setdefault("lanes", {})[lane] = {
        "status": artifact["status"],
        "as_of": artifact["as_of"],
        "built_at": artifact["built_at"],
        "href": str(latest_path.relative_to(DATA_DIR)),
        "version": version_path.name,
        "bytes": len(text.encode("utf-8")),
        "blocks": list(artifact["payload"].keys()),
        "missing_blocks": artifact["missing_blocks"],
        "confidence": artifact["confidence"],
    }
    manifest["as_of"] = payload.get("as_of") or manifest.get("as_of")
    manifest["built_at"] = built_at
    manifest["run_kind"] = run_kind or payload.get("session") or manifest.get("run_kind")
    manifest["status"] = _manifest_status(manifest)
    report = build_artifact_run_report(manifest)
    atomic_write_text(ARTIFACT_ROOT / "manifest.json", json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    atomic_write_text(ARTIFACT_ROOT / "run-report.json", json.dumps(report, indent=2, allow_nan=False) + "\n")
    return artifact


def build_lane_artifact(
    payload: dict[str, Any],
    *,
    lane: str,
    keys: tuple[str, ...],
    built_at: str | None,
    run_kind: str | None = None,
) -> dict[str, Any]:
    lane_payload = {key: payload[key] for key in keys if key in payload}
    missing = [key for key in keys if key not in payload]
    status = _lane_status(lane_payload, missing)
    return {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "lane": lane,
        "status": status,
        "confidence": _confidence(status),
        "as_of": payload.get("as_of"),
        "built_at": built_at,
        "run_kind": run_kind or payload.get("session"),
        "source_health": _source_health_for_lane(payload, lane),
        "missing_blocks": missing,
        "payload": lane_payload,
    }


def compose_payload_from_lane_artifacts(*, base_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compose a payload from the latest healthy artifact in each lane."""
    payload: dict[str, Any] = dict(base_payload or {})
    manifest = load_artifact_manifest()
    source_rows: list[dict[str, Any]] = []
    for lane in lane_names():
        artifact = load_latest_lane_artifact(lane)
        if not artifact:
            continue
        for row in artifact.get("source_health") or []:
            if isinstance(row, dict):
                source_rows.append(dict(row))
        if artifact.get("status") == "failed":
            continue
        lane_payload = artifact.get("payload")
        if isinstance(lane_payload, dict):
            payload.update(lane_payload)
    if source_rows:
        data_health = payload.setdefault("data_health", {})
        if isinstance(data_health, dict):
            data_health["sources"] = source_rows
        freshness = payload.setdefault("freshness", {})
        if isinstance(freshness, dict):
            source_health = freshness.setdefault("source_health", {})
            if isinstance(source_health, dict):
                source_health["sources"] = source_rows
    site = payload.setdefault("site", {})
    if isinstance(site, dict) and manifest.get("built_at"):
        site["built_at"] = manifest["built_at"]
        if manifest.get("run_kind"):
            site["last_run_kind"] = manifest["run_kind"]
            site["report_session"] = manifest["run_kind"]
    payload["artifact_manifest"] = manifest
    return payload


def load_artifact_manifest() -> dict[str, Any]:
    path = ARTIFACT_ROOT / "manifest.json"
    if not path.exists():
        return {"status": "missing", "lanes": {}}
    return json.loads(path.read_text())


def load_latest_lane_artifact(lane: str) -> dict[str, Any] | None:
    path = ARTIFACT_ROOT / lane / "latest.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def build_artifact_run_report(manifest: dict[str, Any]) -> dict[str, Any]:
    lanes = manifest.get("lanes") if isinstance(manifest.get("lanes"), dict) else {}
    sizes = [int(row.get("bytes") or 0) for row in lanes.values() if isinstance(row, dict)]
    degraded = {
        lane: row
        for lane, row in lanes.items()
        if isinstance(row, dict) and str(row.get("status")) not in {"ok"}
    }
    return {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "status": "ok" if not degraded else "attention",
        "built_at": manifest.get("built_at"),
        "lane_count": len(lanes),
        "degraded_lane_count": len(degraded),
        "degraded_lanes": sorted(degraded),
        "artifact_bytes": sum(sizes),
        "largest_lanes": sorted(
            (
                {"lane": lane, "bytes": int(row.get("bytes") or 0), "status": row.get("status")}
                for lane, row in lanes.items()
                if isinstance(row, dict)
            ),
            key=lambda row: row["bytes"],
            reverse=True,
        )[:5],
    }


def _built_at(payload: dict[str, Any]) -> str | None:
    site = payload.get("site") if isinstance(payload.get("site"), dict) else {}
    freshness = payload.get("freshness") if isinstance(payload.get("freshness"), dict) else {}
    return site.get("built_at") or freshness.get("built_at")


def _artifact_stamp(built_at: str | None) -> str:
    raw = built_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except Exception:
        parsed = datetime.now(timezone.utc).replace(microsecond=0)
    return parsed.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _lane_status(lane_payload: dict[str, Any], missing: list[str]) -> str:
    if not lane_payload:
        return "failed"
    statuses = [_normalized_status(row.get("status")) for row in lane_payload.values() if isinstance(row, dict)]
    if any(status == "failed" for status in statuses):
        return "failed"
    if any(status == "stale" for status in statuses):
        return "stale"
    if missing or any(status == "partial" for status in statuses):
        return "partial"
    return "ok"


def _normalized_status(status: Any) -> str:
    value = str(status or "ok").strip().lower()
    if value in {"ok", "live", "current", "available"}:
        return "ok"
    if value in {"failed", "failure", "error", "missing"}:
        return "failed"
    if value in {"stale", "cached", "cached_missing"}:
        return "stale"
    if value in {"partial", "limited", "skipped", "degraded"}:
        return "partial"
    return "ok"


def _confidence(status: str) -> str:
    return {"ok": "high", "partial": "medium", "stale": "medium", "failed": "low"}.get(status, "low")


def _source_health_for_lane(payload: dict[str, Any], lane: str) -> list[dict[str, Any]]:
    freshness = payload.get("freshness") if isinstance(payload.get("freshness"), dict) else {}
    sources = (freshness.get("source_health") or {}).get("sources") if isinstance(freshness, dict) else None
    if not isinstance(sources, list):
        sources = (payload.get("data_health") or {}).get("sources") if isinstance(payload.get("data_health"), dict) else []
    keywords = {
        "prices": ("prices", "market", "macro"),
        "flow": ("flow", "finra"),
        "13f": ("13f", "manager"),
        "quant": ("quant",),
        "research_alpha": ("research", "alpha", "model"),
        "publish": ("broker", "calendar", "earnings", "news", "external"),
    }.get(lane, ())
    matched = []
    for row in sources or []:
        if not isinstance(row, dict):
            continue
        haystack = " ".join(str(row.get(key, "")) for key in ("label", "source", "detail")).lower()
        if any(keyword in haystack for keyword in keywords):
            matched.append(dict(row))
    return matched


def _manifest_status(manifest: dict[str, Any]) -> str:
    lanes = manifest.get("lanes") if isinstance(manifest.get("lanes"), dict) else {}
    statuses = {str(row.get("status")) for row in lanes.values() if isinstance(row, dict)}
    if "failed" in statuses:
        return "partial"
    if statuses & {"partial", "stale"}:
        return "partial"
    return "ok"
