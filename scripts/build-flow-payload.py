#!/usr/bin/env python3
"""Build compact flow.json from the current latest.json snapshot."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invest.config import DATA_DIR, PUBLIC_DATA
from invest.brief import build_flow_payload


def main() -> None:
    source = PUBLIC_DATA / "latest.json"
    if not source.exists():
        source = DATA_DIR / "latest.json"
    payload = json.loads(source.read_text())
    flow = build_flow_payload(payload)
    for out in (PUBLIC_DATA / "flow.json", DATA_DIR / "flow.json"):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(flow, separators=(",", ":"), allow_nan=False))
        print(f"Wrote {out} ({out.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
