"""Unit tests for Arcanum Wallet X-Ray exit liquidity and wallet health scoring."""

import unittest

from wallet_engine import classify_exit_liquidity, compute_wallet_health


class TestWalletEngine(unittest.TestCase):
    def test_exit_liquidity_classification(self) -> None:
        self.assertEqual(classify_exit_liquidity(500_000.0, 1_000_000.0), ("trapped", 50.0))
        self.assertEqual(classify_exit_liquidity(50_000.0, 1_000_000.0), ("slippage_risk", 5.0))
        self.assertEqual(classify_exit_liquidity(5_000.0, 1_000_000.0), ("liquid", 0.5))
        self.assertEqual(classify_exit_liquidity(100.0, 0.0), ("illiquid", 100.0))
        self.assertEqual(classify_exit_liquidity(0.0, 100_000.0), ("none", 0.0))

    def test_wallet_health_penalizes_traps_and_concentration(self) -> None:
        trapped_wallet = [
            {"symbol": "GOOGLX", "value_usd": 800_000.0, "exit_risk": "trapped"},
            {"symbol": "TSLAX", "value_usd": 200_000.0, "exit_risk": "trapped"},
        ]
        h = compute_wallet_health(trapped_wallet, 1_000_000.0)
        self.assertEqual(h["trapped_count"], 2)
        self.assertEqual(h["top_holding_pct"], 80.0)
        self.assertLess(h["score"], 60)

    def test_wallet_health_rewards_diversified_liquid_wallet(self) -> None:
        clean_wallet = [
            {"symbol": "SOL", "value_usd": 40_000.0, "exit_risk": "liquid"},
            {"symbol": "USDC", "value_usd": 30_000.0, "exit_risk": "liquid"},
            {"symbol": "NVDAX", "value_usd": 30_000.0, "exit_risk": "liquid"},
        ]
        h = compute_wallet_health(clean_wallet, 100_000.0)
        self.assertEqual(h["trapped_count"], 0)
        self.assertGreaterEqual(h["score"], 85)
        self.assertEqual(h["grade"], "A")


if __name__ == "__main__":
    unittest.main()
