from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from invest.engine.portfolio_construction import build_portfolio_construction_block


class PortfolioConstructionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gw = {"AAA": 0.60, "BBB": 0.40}
        self.targets = {
            "rows": [
                {
                    "symbol": "AAA",
                    "bucket": "bucket_a",
                    "current_weight": 0.60,
                    "expected_return_pct": -5.0,
                    "company_score": 40,
                    "evidence_score": 45,
                    "max_allowed_weight": 0.60,
                    "constraint_severity": "hard_stop",
                    "price_structure": {"status": "ok", "regime": "bear", "ceiling": 100},
                },
                {
                    "symbol": "BBB",
                    "bucket": "bucket_b",
                    "current_weight": 0.40,
                    "expected_return_pct": 18.0,
                    "company_score": 75,
                    "evidence_score": 72,
                    "max_allowed_weight": 0.60,
                    "constraint_severity": "none",
                    "price_structure": {"status": "ok", "regime": "bull", "floor": 50},
                },
            ]
        }
        self.risk_model = {
            "symbols": [
                {"symbol": "AAA", "exposures": {"MKTBETA": 1.0, "AIBETA": 1.2}},
                {"symbol": "BBB", "exposures": {"MKTBETA": 0.2, "AIBETA": 0.1}},
            ]
        }
        self.quant = {
            "alpha_gate": {"ic_walk_forward_oos": 0.06, "score_sign_corrected": False},
            "rankings": [
                {"Ticker": "AAA", "GARCH_Vol": 0.30, "Beta_to_SPY": 1.3},
                {"Ticker": "BBB", "GARCH_Vol": 0.22, "Beta_to_SPY": 0.9},
            ],
        }
        self.risk = {
            "limits": {
                "max_single_name_weight": 0.70,
                "max_bucket_weight": 0.70,
                "max_daily_turnover": 0.20,
                "max_one_ticket_delta": 0.10,
            },
            "optimizer": {"risk_aversion": 1.0, "target_gross_weight": 1.0},
        }

    def test_optimizer_respects_hard_stop_and_publishes_portfolio_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("invest.engine.portfolio_construction.LEDGER_PATH", Path(tmp) / "ledger.json"):
                block = build_portfolio_construction_block(
                    gw=self.gw,
                    model_targets=self.targets,
                    risk_model=self.risk_model,
                    quant=self.quant,
                    prices={"AAA": {"last_price": 100}, "BBB": {"last_price": 100}},
                    risk=self.risk,
                    today="2026-06-04",
                )
        self.assertEqual(block["status"], "ok")
        optimizer = block["optimizer"]
        self.assertLessEqual(optimizer["optimized_weights"]["AAA"], self.gw["AAA"] + 1e-6)
        self.assertNotIn("estimated_total_cost_bps", optimizer)
        self.assertEqual(optimizer["transaction_cost_assumption"], "ignored_for_small_portfolio")
        self.assertTrue(optimizer["constraints"]["factor_neutrality_inside_optimizer"])
        self.assertIn("volatility_and_leverage", optimizer)
        self.assertIn("backlog", optimizer)
        self.assertIn("hedges", optimizer)
        self.assertEqual(block["portfolio_id"], "portfolio")
        self.assertAlmostEqual(block["portfolio_weight"], 1.0)

    def test_ledger_collects_decisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            with patch("invest.engine.portfolio_construction.LEDGER_PATH", ledger):
                block = build_portfolio_construction_block(
                    gw=self.gw,
                    model_targets=self.targets,
                    risk_model=self.risk_model,
                    quant=self.quant,
                    prices={"AAA": {"last_price": 100}, "BBB": {"last_price": 100}},
                    risk=self.risk,
                    today="2026-06-04",
                )
                self.assertTrue(ledger.exists())
                self.assertGreaterEqual(block["learning"]["decision_count"], 1)
                self.assertEqual(block["learning"]["backlog_history_count"], 1)

    def test_selectable_objective_and_realized_attribution(self) -> None:
        self.risk["optimizer"]["objective_mode"] = "kelly"
        self.risk_model["attribution"] = {
            "horizon": "1m",
            "actual_return_pct": 3.0,
            "factor_contribution_pct": 1.0,
            "residual_contribution_pct": 1.5,
            "unexplained_pct": 0.5,
            "coverage_weight": 1.0,
            "factors": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            with patch("invest.engine.portfolio_construction.LEDGER_PATH", Path(tmp) / "ledger.json"):
                block = build_portfolio_construction_block(
                    gw=self.gw,
                    model_targets=self.targets,
                    risk_model=self.risk_model,
                    quant=self.quant,
                    prices={"AAA": {"last_price": 100}, "BBB": {"last_price": 100}},
                    risk=self.risk,
                    today="2026-06-04",
                )
        self.assertEqual(block["optimizer"]["objective_mode"], "kelly")
        self.assertEqual(block["realized_attribution"]["status"], "available")
        self.assertEqual(block["realized_attribution"]["idiosyncratic_pnl_pct"], 1.5)

    def test_later_run_backfills_missing_entry_price(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            ledger.write_text(
                '{"version":"test","decisions":[{"decision_id":"2026-06-04:AAA","as_of":"2026-06-04","symbol":"AAA","entry_price":null,"outcomes":{}}]}'
            )
            with patch("invest.engine.portfolio_construction.LEDGER_PATH", ledger):
                build_portfolio_construction_block(
                    gw=self.gw,
                    model_targets=self.targets,
                    risk_model=self.risk_model,
                    quant=self.quant,
                    prices={"AAA": {"last_price": 101}, "BBB": {"last_price": 100}},
                    risk=self.risk,
                    today="2026-06-05",
                )
            stored = __import__("json").loads(ledger.read_text())
            prior = next(row for row in stored["decisions"] if row["decision_id"] == "2026-06-04:AAA")
            self.assertEqual(prior["entry_price"], 101)
            self.assertEqual(prior["entry_price_observed_on"], "2026-06-05")


if __name__ == "__main__":
    unittest.main()
