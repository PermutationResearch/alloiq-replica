from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from invest.learning.supervised_ranker import build_supervised_ranker


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


class SupervisedRankerTests(unittest.TestCase):
    def test_builds_forward_alpha_labels_without_trailing_return_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            quant_dir = root / "quant"
            price_dir = root / "prices"
            _write_json(
                quant_dir / "20260102T210000Z.json",
                {
                    "as_of": "2026-01-02",
                    "built_at": "2026-01-02T21:00:00Z",
                    "payload": {
                        "quant": {
                            "as_of": "2026-01-02",
                            "rankings": [
                                {
                                    "Ticker": "AAA",
                                    "Sector": "Technology",
                                    "Score": 80,
                                    "Quality_Value_Score": 70,
                                    "Return_21d": -99,
                                },
                                {
                                    "Ticker": "BBB",
                                    "Sector": "Utilities",
                                    "Score": 35,
                                    "Quality_Value_Score": 40,
                                    "Return_21d": 99,
                                },
                            ],
                        }
                    },
                },
            )
            _write_json(
                quant_dir / "20260204T210000Z.json",
                {
                    "as_of": "2026-02-04",
                    "built_at": "2026-02-04T21:00:00Z",
                    "payload": {
                        "quant": {
                            "as_of": "2026-02-04",
                            "rankings": [
                                {"Ticker": "AAA", "Sector": "Technology", "Score": 82, "Quality_Value_Score": 73},
                                {"Ticker": "BBB", "Sector": "Utilities", "Score": 38, "Quality_Value_Score": 41},
                            ],
                        }
                    },
                },
            )
            _write_json(
                price_dir / "20260102T210000Z.json",
                {
                    "as_of": "2026-01-02",
                    "built_at": "2026-01-02T21:00:00Z",
                    "payload": {
                        "prices": [
                            {"symbol": "AAA", "price": 100},
                            {"symbol": "BBB", "price": 100},
                            {"symbol": "SPY", "price": 100},
                        ]
                    },
                },
            )
            _write_json(
                price_dir / "20260203T210000Z.json",
                {
                    "as_of": "2026-02-03",
                    "built_at": "2026-02-03T21:00:00Z",
                    "payload": {
                        "prices": [
                            {"symbol": "AAA", "price": 120},
                            {"symbol": "BBB", "price": 95},
                            {"symbol": "SPY", "price": 105},
                        ]
                    },
                },
            )
            _write_json(
                price_dir / "20260204T210000Z.json",
                {
                    "as_of": "2026-02-04",
                    "built_at": "2026-02-04T21:00:00Z",
                    "payload": {
                        "prices": [
                            {"symbol": "AAA", "price": 121},
                            {"symbol": "BBB", "price": 96},
                            {"symbol": "SPY", "price": 106},
                        ]
                    },
                },
            )

            artifact, rows = build_supervised_ranker(
                quant_dir=quant_dir,
                price_dir=price_dir,
                min_training_rows=2,
                horizons=(21, 63, 126),
                use_yfinance_backfill=False,
            )

        self.assertEqual(artifact["status"], "trained")
        self.assertEqual(artifact["models"]["21"]["status"], "trained")
        self.assertEqual(artifact["models"]["63"]["status"], "insufficient_labels")
        self.assertNotIn("Return_21d", artifact["feature_columns"])
        aaa = next(row for row in rows if row["symbol"] == "AAA" and row["feature_as_of"] == "2026-01-02")
        self.assertEqual(aaa["labels"]["21"]["observed_on"], "2026-02-03")
        self.assertEqual(aaa["labels"]["21"]["basis"], "benchmark_relative")
        self.assertAlmostEqual(aaa["labels"]["21"]["forward_alpha_pct"], 15.0)
        self.assertEqual(len(artifact["predictions"]), 2)
        self.assertIn("learned_expected_return_pct_21d", artifact["predictions"][0])
        self.assertFalse(artifact["live_execution"])
        self.assertTrue(artifact["safety_layer"]["optimizer_remains_authoritative"])

    def test_yfinance_cache_backfills_forward_labels_with_qqq_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            quant_dir = root / "quant"
            price_dir = root / "prices"
            cache_path = root / "yfinance-cache.json"
            _write_json(
                quant_dir / "20260102T210000Z.json",
                {
                    "as_of": "2026-01-02",
                    "built_at": "2026-01-02T21:00:00Z",
                    "payload": {
                        "quant": {
                            "as_of": "2026-01-02",
                            "rankings": [
                                {"Ticker": "AAA", "Sector": "Technology", "Score": 80},
                                {"Ticker": "BBB", "Sector": "Utilities", "Score": 35},
                            ],
                        }
                    },
                },
            )
            _write_json(
                quant_dir / "20260204T210000Z.json",
                {
                    "as_of": "2026-02-04",
                    "built_at": "2026-02-04T21:00:00Z",
                    "payload": {
                        "quant": {
                            "as_of": "2026-02-04",
                            "rankings": [
                                {"Ticker": "AAA", "Sector": "Technology", "Score": 82},
                                {"Ticker": "BBB", "Sector": "Utilities", "Score": 38},
                            ],
                        }
                    },
                },
            )
            _write_json(
                cache_path,
                {
                    "version": "test-cache",
                    "fetched_at": "2026-02-12T21:00:00Z",
                    "start_date": "2025-12-20",
                    "end_date": "2026-03-20",
                    "symbols": ["AAA", "BBB", "SPY", "QQQ"],
                    "rows": [
                        {"as_of": "2026-01-02", "prices": {"AAA": 100, "BBB": 100, "QQQ": 100}},
                        {"as_of": "2026-02-03", "prices": {"AAA": 120, "BBB": 95, "QQQ": 110}},
                        {"as_of": "2026-02-04", "prices": {"AAA": 121, "BBB": 96, "QQQ": 111}},
                    ],
                },
            )

            artifact, rows = build_supervised_ranker(
                quant_dir=quant_dir,
                price_dir=price_dir,
                min_training_rows=2,
                horizons=(21,),
                benchmark_symbol="SPY",
                fallback_benchmark_symbols=("QQQ",),
                use_yfinance_backfill=True,
                yfinance_cache_path=cache_path,
            )

        aaa = next(row for row in rows if row["symbol"] == "AAA" and row["feature_as_of"] == "2026-01-02")
        self.assertEqual(artifact["yfinance_backfill"]["status"], "cache_hit")
        self.assertEqual(artifact["training"]["yfinance_price_snapshot_count"], 3)
        self.assertEqual(aaa["labels"]["21"]["basis"], "benchmark_relative")
        self.assertEqual(aaa["labels"]["21"]["benchmark_symbol"], "QQQ")
        self.assertAlmostEqual(aaa["labels"]["21"]["forward_alpha_pct"], 10.0)


if __name__ == "__main__":
    unittest.main()
