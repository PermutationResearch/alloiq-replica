from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from invest.learning.contextual_bandit import build_contextual_bandit_diagnostics


class ContextualBanditDiagnosticsTests(unittest.TestCase):
    def test_bandit_outputs_are_diagnostic_and_ope_gated(self) -> None:
        ledger = {
            "version": "test",
            "decisions": [
                {
                    "decision_id": "portfolio:2026-01-02:AAA",
                    "portfolio_id": "portfolio",
                    "as_of": "2026-01-02",
                    "symbol": "AAA",
                    "delta_weight": 0.02,
                    "predicted_return_pct": 4.0,
                    "outcomes": {"21": {"observed_on": "2026-02-03", "return_pct": 10.0}},
                },
                {
                    "decision_id": "portfolio:2026-01-02:BBB",
                    "portfolio_id": "portfolio",
                    "as_of": "2026-01-02",
                    "symbol": "BBB",
                    "delta_weight": -0.03,
                    "predicted_return_pct": -2.0,
                    "outcomes": {"21": {"observed_on": "2026-02-03", "return_pct": -5.0}},
                },
                {
                    "decision_id": "portfolio:2026-01-02:CCC",
                    "portfolio_id": "portfolio",
                    "as_of": "2026-01-02",
                    "symbol": "CCC",
                    "delta_weight": 0.0,
                    "predicted_return_pct": 1.0,
                    "outcomes": {"21": {"observed_on": "2026-02-03", "return_pct": 7.0}},
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            path.write_text(json.dumps(ledger))
            artifact = build_contextual_bandit_diagnostics(
                ledger_path=path,
                min_ope_outcomes=5,
                min_bandit_outcomes=10,
                min_offline_rl_outcomes=100,
            )

        self.assertEqual(artifact["status"], "collecting")
        self.assertFalse(artifact["live_execution"])
        self.assertFalse(artifact["policy_contract"]["direct_position_sizing"])
        self.assertEqual(artifact["policy_contract"]["allowed_outputs"], ["action_score", "expected_return_delta_pct"])
        self.assertEqual(artifact["off_policy_evaluation"]["status"], "insufficient_outcomes")
        self.assertTrue(artifact["off_policy_evaluation"]["required_before_trusting_policy"])
        self.assertFalse(artifact["off_policy_evaluation"]["ips_available"])
        self.assertEqual(artifact["training_gate"]["offline_rl_status"], "gated")
        action_rewards = {row["action"]: row for row in artifact["action_summary"]}
        self.assertEqual(action_rewards["add"]["mean_action_reward_pct"], 10.0)
        self.assertEqual(action_rewards["trim"]["mean_action_reward_pct"], 5.0)
        self.assertEqual(action_rewards["hold"]["mean_action_reward_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
