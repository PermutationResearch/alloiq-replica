import unittest

from invest.engine.risk_model import _pick_attribution_horizon


class RiskModelAttributionHorizonTests(unittest.TestCase):
    def test_prefers_3m_when_book_has_coverage(self) -> None:
        gw = {"A": 0.15, "B": 0.15, "C": 0.15, "D": 0.15, "E": 0.15, "F": 0.05}
        returns_by_horizon = {
            "5d": {s: 1.0 for s in "ABCDEF"},
            "1m": {s: 1.0 for s in "ABCDEF"},
            "3m": {s: 2.0 for s in "ABCDEF"},
        }
        self.assertEqual(_pick_attribution_horizon(gw, returns_by_horizon), "3m")

    def test_falls_back_to_1m_when_3m_thin(self) -> None:
        gw = {"A": 0.5, "B": 0.5}
        returns_by_horizon = {
            "3m": {"A": 1.0},
            "1m": {"A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0, "E": 1.0},
            "5d": {"A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0, "E": 1.0},
        }
        self.assertEqual(_pick_attribution_horizon(gw, returns_by_horizon), "1m")


if __name__ == "__main__":
    unittest.main()
