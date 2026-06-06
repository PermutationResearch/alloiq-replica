import unittest

from invest.engine.research_alpha import _deploy_model_book_to_target_gross, _quant_risk_adjusted_points


class ResearchAlphaDeploymentTests(unittest.TestCase):
    def test_deploys_to_target_gross_with_caps(self):
        rows = [
            {
                "symbol": "AAA",
                "bucket": "ai_platforms",
                "verdict": "study",
                "max_allowed_weight": 0.40,
                "current_weight": 0.0,
                "model_target_weight": 0.02,
                "risk_adjusted_return_pct": 18.0,
            },
            {
                "symbol": "BBB",
                "bucket": "semis_ai_hardware",
                "verdict": "study",
                "max_allowed_weight": 0.40,
                "current_weight": 0.0,
                "model_target_weight": 0.01,
                "risk_adjusted_return_pct": 12.0,
            },
            {
                "symbol": "DDD",
                "bucket": "ai_utilities_generation",
                "verdict": "study",
                "max_allowed_weight": 0.40,
                "current_weight": 0.0,
                "model_target_weight": 0.015,
                "risk_adjusted_return_pct": 10.0,
            },
            {
                "symbol": "CCC",
                "bucket": "semis_ai_hardware",
                "verdict": "avoid",
                "max_allowed_weight": 0.0,
                "current_weight": 0.0,
                "model_target_weight": 0.05,
                "risk_adjusted_return_pct": 25.0,
            },
        ]
        risk = {
            "limits": {"max_single_name_weight": 0.40, "max_bucket_weight": 1.0},
            "optimizer": {"target_gross_weight": 1.0},
        }
        meta = _deploy_model_book_to_target_gross(rows, risk)
        invested = sum(float(r["model_target_weight"] or 0) for r in rows)
        self.assertGreaterEqual(invested, 0.95)
        self.assertLessEqual(invested, 1.0)
        self.assertEqual(meta["deployed_names"], 3)
        self.assertEqual(float(rows[3]["model_target_weight"] or 0), 0.0)
        self.assertGreater(float(rows[0]["recommended_delta_weight"] or 0), 0.0)

    def test_sector_gate_allows_starter_slot(self):
        from invest.engine.research_alpha import _max_allowed_weight

        self.assertEqual(_max_allowed_weight(38.0, {"limits": {"max_single_name_weight": 0.15}}, "study"), 0.02)

    def test_top_ir_leaderboard_points_are_bounded_and_positive_only(self):
        leader = _quant_risk_adjusted_points({"rank": 1, "ir": 2.0, "risk_book_weight": 0.06})
        tail = _quant_risk_adjusted_points({"rank": 20, "ir": 0.2, "risk_book_weight": 0.0})
        negative = _quant_risk_adjusted_points({"rank": 1, "ir": -0.5})

        self.assertGreater(leader, tail)
        self.assertLessEqual(leader, 8.0)
        self.assertEqual(negative, 0.0)


if __name__ == "__main__":
    unittest.main()
