#!/usr/bin/env python3
"""Build offline contextual-bandit diagnostics from the decision ledger."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from invest.learning.contextual_bandit import (
    CONTEXTUAL_BANDIT_PATH,
    DECISION_LEDGER_PATH,
    DEFAULT_MIN_BANDIT_OUTCOMES,
    DEFAULT_MIN_OFFLINE_RL_OUTCOMES,
    DEFAULT_MIN_OPE_OUTCOMES,
    build_and_write_contextual_bandit_diagnostics,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build offline add/trim/hold bandit diagnostics.")
    parser.add_argument("--ledger", type=Path, default=DECISION_LEDGER_PATH, help="Decision ledger JSON path.")
    parser.add_argument("--output", type=Path, default=CONTEXTUAL_BANDIT_PATH, help="Output JSON path.")
    parser.add_argument("--min-ope-outcomes", type=int, default=DEFAULT_MIN_OPE_OUTCOMES)
    parser.add_argument("--min-bandit-outcomes", type=int, default=DEFAULT_MIN_BANDIT_OUTCOMES)
    parser.add_argument("--min-offline-rl-outcomes", type=int, default=DEFAULT_MIN_OFFLINE_RL_OUTCOMES)
    args = parser.parse_args()
    artifact = build_and_write_contextual_bandit_diagnostics(
        ledger_path=args.ledger,
        output_path=args.output,
        min_ope_outcomes=args.min_ope_outcomes,
        min_bandit_outcomes=args.min_bandit_outcomes,
        min_offline_rl_outcomes=args.min_offline_rl_outcomes,
    )
    print(
        json.dumps(
            {
                "status": artifact.get("status"),
                "completed_outcome_count": (artifact.get("source") or {}).get("completed_outcome_count"),
                "ope_status": (artifact.get("off_policy_evaluation") or {}).get("status"),
                "offline_rl_status": (artifact.get("training_gate") or {}).get("offline_rl_status"),
                "artifact_path": artifact.get("artifact_path"),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
