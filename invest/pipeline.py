from __future__ import annotations

import argparse
import json
from typing import Any

from invest.env import configure_runtime_environment, load_env

configure_runtime_environment()

from invest.config import DATA_DIR
from invest.agent_api import build_audit_report, load_latest_payload, print_audit_report, write_agent_api_artifacts
from invest.engine.builder import build_live_payload, publish
from invest.freshness import build_freshness_contract
from invest.pipeline_artifacts import (
    compose_payload_from_lane_artifacts,
    lane_names,
    load_artifact_manifest,
    write_lane_artifacts,
)
from invest.pipeline_lanes import run_flow_lane, run_prices_lane
from invest.gw_sync import sync_gw_portfolio


def run_pipeline(
    *,
    kind: str = "premarket",
    privacy: str = "public",
    mode: str = "live",
    scope: str = "all",
    write_artifacts: bool = True,
) -> None:
    if privacy != "public":
        raise ValueError("Only public privacy mode is supported in this replica.")
    if mode != "live":
        raise ValueError("Only live mode is supported.")

    load_env()
    payload = build_live_payload(scope=scope, kind=kind)
    if not isinstance(payload.get("freshness"), dict):
        payload["freshness"] = build_freshness_contract(payload)
    path = publish(payload)
    print(f"Published {path}")
    if write_artifacts:
        manifest = write_lane_artifacts(payload, run_kind=kind)
        print(
            "Wrote lane artifacts: "
            + ", ".join(f"{lane}={row.get('status')}" for lane, row in manifest.get("lanes", {}).items())
        )
    agent_manifest = write_agent_api_artifacts(payload)
    print(f"Wrote agent API artifacts: {agent_manifest.get('artifact_count')} tracked artifacts")


def write_artifacts_from_latest(*, kind: str | None = None) -> dict[str, Any]:
    latest_path = DATA_DIR / "latest.json"
    if not latest_path.exists():
        raise FileNotFoundError(f"No latest payload at {latest_path}")
    payload = json.loads(latest_path.read_text())
    if not isinstance(payload.get("freshness"), dict):
        payload["freshness"] = build_freshness_contract(payload)
    manifest = write_lane_artifacts(payload, run_kind=kind or payload.get("session"))
    print(json.dumps(manifest, indent=2, allow_nan=False))
    return manifest


def compose_latest_from_artifacts() -> dict[str, Any]:
    base_path = DATA_DIR / "latest.json"
    base = json.loads(base_path.read_text()) if base_path.exists() else {}
    payload = compose_payload_from_lane_artifacts(base_payload=base)
    payload["freshness"] = build_freshness_contract(payload)
    path = publish(payload)
    print(f"Composed and published {path}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Thelma Finance pipeline")
    sub = parser.add_subparsers(dest="command")

    pipe = sub.add_parser("pipeline", help="Publish latest.json")
    pipe.add_argument("--kind", choices=["premarket", "postmarket", "weekly"], default="premarket")
    pipe.add_argument("--privacy", choices=["public"], default="public")
    pipe.add_argument("--mode", choices=["live"], default="live")
    pipe.add_argument("--scope", choices=["all", "cached"], default="all")
    pipe.add_argument(
        "--no-artifacts",
        action="store_true",
        help="Skip writing versioned lane artifacts after the full payload publish.",
    )

    artifacts = sub.add_parser("artifacts", help="Inspect, write, or compose pipeline lane artifacts")
    artifacts.add_argument(
        "--write-from-latest",
        action="store_true",
        help="Split data/latest.json into versioned lane artifacts.",
    )
    artifacts.add_argument(
        "--compose",
        action="store_true",
        help="Compose latest healthy lane artifacts back into latest.json/public data.",
    )
    artifacts.add_argument("--kind", choices=["premarket", "postmarket", "weekly"], default=None)
    artifacts.add_argument("--list-lanes", action="store_true", help="Print configured lane names.")

    lane = sub.add_parser("lane", help="Run one independent pipeline lane job")
    lane.add_argument("lane", choices=["prices", "flow"])
    lane.add_argument("--kind", choices=["premarket", "postmarket", "weekly"], default="premarket")
    lane.add_argument(
        "--compose",
        action="store_true",
        help="Compose and publish latest.json from latest healthy lane artifacts after the lane finishes.",
    )

    agent_api = sub.add_parser("agent-api", help="Build compact public/agent payloads and public data manifest")
    agent_api.add_argument("--latest", default=None, help="Optional latest.json path; defaults to public/data/latest.json.")

    audit = sub.add_parser("audit-data", help="Audit freshness, coverage, schemas, and agent endpoint readiness")
    audit.add_argument("--latest", default=None, help="Optional latest.json path; defaults to public/data/latest.json.")
    audit.add_argument("--json", action="store_true", help="Print machine-readable JSON report.")
    audit.add_argument(
        "--write-agent-api",
        action="store_true",
        help="Rebuild public/agent payloads and public/data/manifest.json before reporting.",
    )

    sync = sub.add_parser("sync-gw", help="Sync config/gw_portfolio.yaml from a vetted latest.json source")
    sync_source = sync.add_mutually_exclusive_group()
    sync_source.add_argument("--url", default=None, help="HTTPS source URL for a Thelma latest.json payload.")
    sync_source.add_argument("--from-file", default=None, help="Repo-local source latest.json file.")
    sync.add_argument("--target", default=None, help="Output YAML path; defaults to config/gw_portfolio.yaml.")
    sync.add_argument("--dry-run", action="store_true", help="Print the proposed YAML without writing it.")

    args = parser.parse_args()
    if args.command in (None, "pipeline"):
        run_pipeline(
            kind=getattr(args, "kind", "premarket"),
            privacy=getattr(args, "privacy", "public"),
            mode=getattr(args, "mode", "live"),
            scope=getattr(args, "scope", "all"),
            write_artifacts=not getattr(args, "no_artifacts", False),
        )
        return

    if args.command == "artifacts":
        if args.list_lanes:
            print("\n".join(lane_names()))
            return
        if args.write_from_latest:
            write_artifacts_from_latest(kind=args.kind)
            return
        if args.compose:
            compose_latest_from_artifacts()
            return
        print(json.dumps(load_artifact_manifest(), indent=2, allow_nan=False))
        return

    if args.command == "lane":
        if args.lane == "prices":
            run_prices_lane(kind=args.kind)
        elif args.lane == "flow":
            run_flow_lane(kind=args.kind)
        if args.compose:
            compose_latest_from_artifacts()
        return

    if args.command == "agent-api":
        payload = load_latest_payload(args.latest)
        manifest = write_agent_api_artifacts(payload)
        print(json.dumps(manifest, indent=2, allow_nan=False))
        return

    if args.command == "audit-data":
        payload = load_latest_payload(args.latest)
        if args.write_agent_api:
            write_agent_api_artifacts(payload)
        report = build_audit_report(payload)
        if args.json:
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            print(print_audit_report(report))
        return

    if args.command == "sync-gw":
        from pathlib import Path

        sync_kwargs: dict[str, Any] = {
            "url": args.url,
            "source_path": Path(args.from_file) if args.from_file else None,
            "dry_run": args.dry_run,
        }
        if args.target:
            sync_kwargs["target_path"] = Path(args.target)
        sync_gw_portfolio(**sync_kwargs)
        return

    parser.error("unknown command")


if __name__ == "__main__":
    main()
