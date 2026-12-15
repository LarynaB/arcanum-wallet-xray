"""Unit tests for Arcanum Wallet X-Ray exit liquidity, health score, warnings, and SVG escaping."""

import asyncio
import unittest
from unittest.mock import patch

import wallet_engine as we


class TestWalletEngine(unittest.TestCase):
    def test_exit_liquidity_classification(self) -> None:
        self.assertEqual(we.classify_exit_liquidity(500_000.0, 1_000_000.0), ("trapped", 50.0))
        self.assertEqual(we.classify_exit_liquidity(50_000.0, 1_000_000.0), ("slippage_risk", 5.0))
        self.assertEqual(we.classify_exit_liquidity(5_000.0, 1_000_000.0), ("liquid", 0.5))
        self.assertEqual(we.classify_exit_liquidity(100.0, 0.0), ("illiquid", 100.0))
        self.assertEqual(we.classify_exit_liquidity(0.0, 100_000.0), ("none", 0.0))

    def test_low_liquidity_trap_counted(self) -> None:
        holdings = [
            {"symbol": "USDC", "value_usd": 500.0, "exit_risk": "liquid"},
            {"symbol": "MICRO", "value_usd": 120.0, "exit_risk": "thin_trap", "thin_liquidity_trap": True},
        ]
        h = we.compute_wallet_health(holdings, 620.0)
        self.assertEqual(h["trapped_count"], 1)
        self.assertLess(h["score"], 85)

    def test_wallet_health_penalizes_traps_and_concentration(self) -> None:
        trapped_wallet = [
            {"symbol": "GOOGLX", "value_usd": 800_000.0, "exit_risk": "trapped"},
            {"symbol": "TSLAX", "value_usd": 200_000.0, "exit_risk": "trapped"},
        ]
        h = we.compute_wallet_health(trapped_wallet, 1_000_000.0)
        self.assertEqual(h["trapped_count"], 2)
        self.assertEqual(h["top_holding_pct"], 80.0)
        self.assertLess(h["score"], 60)

    def test_wallet_health_rewards_diversified_liquid_wallet(self) -> None:
        clean_wallet = [
            {"symbol": "SOL", "value_usd": 40_000.0, "exit_risk": "liquid"},
            {"symbol": "USDC", "value_usd": 30_000.0, "exit_risk": "liquid"},
            {"symbol": "NVDAX", "value_usd": 30_000.0, "exit_risk": "liquid"},
        ]
        h = we.compute_wallet_health(clean_wallet, 100_000.0)
        self.assertEqual(h["trapped_count"], 0)
        self.assertGreaterEqual(h["score"], 85)
        self.assertEqual(h["grade"], "A")

    def test_warnings_on_pnl_failure(self) -> None:
        async def fake_cg_get(client, headers, call_id, label, path, api_calls):
            if "/balances" in path:
                return 200, {"data": {"attributes": {"balances": []}}}
            if "/pnl" in path:
                return 500, None
            return 200, {}

        async def fake_rwa_index(client, headers, api_calls):
            return {"abc": {"issuer": "xStocks", "rwa_name": "Test"}}

        with patch.object(we, "_load_cg_cred", return_value="test_cred"), \
             patch.object(we, "_cg_get", side_effect=fake_cg_get), \
             patch.object(we, "_get_rwa_solana_index", side_effect=fake_rwa_index):
            res = asyncio.run(we.fetch_wallet_balances("4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs"))
        self.assertTrue(res["ok"])
        self.assertFalse(res["pnl_available"])
        self.assertIsNone(res["pnl"])
        self.assertTrue(any("PnL unavailable" in w for w in res.get("warnings", [])))

    def test_esc_not_needed_server_side(self) -> None:
        svg = we.render_xray_card_svg({
            "address": "4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs",
            "total_usd": 1234.0,
            "health": {"score": 50, "grade": "D", "trapped_count": 1},
            "holdings": [{"symbol": '<script>alert("xss")</script>', "exit_risk": "trapped", "bag_of_pool_pct": 88.0}],
        })
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)


if __name__ == "__main__":
    unittest.main()
