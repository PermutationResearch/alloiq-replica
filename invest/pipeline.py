from __future__ import annotations

import argparse
from pathlib import Path

from invest.env import configure_runtime_environment, load_env

configure_runtime_environment()

from invest.engine.builder import build_live_payload, publish
from invest.gw_sync import DEFAULT_GW_LATEST_PATH, sync_gw_portfolio

ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = ROOT / "data" / "latest.seed.json"


def run_pipeline(
    kind: str = "premarket",
    privacy: str = "public",
    mode: str = "live",
    scope: str = "all",
) -> Path:
    if mode == "seed":
        import json
        import shutil
        from datetime import date, datetime, timezone

        src = SEED_PATH if SEED_PATH.exists() else ROOT / "data" / "latest.json"
        with open(src) as f:
            payload = json.load(f)
        payload["as_of"] = date.today().isoformat()
        payload.setdefault("site", {})["built_at"] = datetime.now(timezone.utc).isoformat()
        payload["site"]["source_report"] = "seed_snapshot"
        return publish(payload)

    print(f"Building LIVE payload (kind={kind}, scope={scope})...")
    payload = build_live_payload(scope=scope, kind=kind)
    payload["session"] = kind
    payload["site"]["last_run_kind"] = kind
    payload["site"]["privacy"] = privacy
    payload.setdefault("methodology", {})["session"] = kind
    out = publish(payload)
    print(f"Published {len(payload['portfolio_benchmark']['action_queue'])} trade actions")
    return out


def main() -> None:
    load_env()
    parser = argparse.ArgumentParser(description="Thelma Finance pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    pipe = sub.add_parser("pipeline", help="Publish latest.json")
    pipe.add_argument("--kind", default="premarket", choices=["premarket", "postmarket", "weekly"])
    pipe.add_argument("--privacy", default="public", choices=["public", "private"])
    pipe.add_argument(
        "--mode",
        default="live",
        choices=["live", "seed"],
        help="live=rebuild from SEC+prices+engine; seed=copy seed snapshot only",
    )
    pipe.add_argument(
        "--scope",
        default="all",
        choices=["tier1", "all"],
        help="tier1=3 core funds; all=22 managers (recommended for peer avg + put detection)",
    )
    sync = sub.add_parser("sync-gw", help="Sync GW weights from a latest.json snapshot")
    sync.add_argument(
        "--url",
        default=None,
        help="Optional remote latest.json URL",
    )
    sync.add_argument(
        "--from-file",
        dest="from_file",
        default=str(DEFAULT_GW_LATEST_PATH),
        help=f"Local latest.json path (default: {DEFAULT_GW_LATEST_PATH})",
    )
    args = parser.parse_args()
    if args.command == "pipeline":
        run_pipeline(kind=args.kind, privacy=args.privacy, mode=args.mode, scope=args.scope)
    elif args.command == "sync-gw":
        if args.url:
            sync_gw_portfolio(url=args.url)
        else:
            sync_gw_portfolio(source_path=Path(args.from_file))


if __name__ == "__main__":
    main()
