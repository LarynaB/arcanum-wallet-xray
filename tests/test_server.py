"""Server-layer honesty and strict 32-byte base58 validation tests."""

import asyncio
import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import server as srv
import wallet_engine as we


class TestServerHonestyAndValidation(unittest.TestCase):
    def setUp(self) -> None:
        srv._CACHE.clear()

    def test_missing_cred_returns_401_no_fakes(self) -> None:
        with patch.dict(os.environ, {"COINGECKO_ANALYSTPLAN_KEY": "", "COINGECKO_API_KEY": ""}, clear=False), \
             patch.object(we, "_load_cg_cred", return_value=""):
            res = asyncio.run(srv.api_wallet("4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs"))
        self.assertIs(res["ok"], False)
        self.assertEqual(res["code"], 401)
        self.assertNotIn("holdings", res)
        self.assertNotIn("pnl", res)

    def test_pnl_failure_warns_and_not_zero(self) -> None:
        async def fake_cg_get(client, headers, call_id, label, path, api_calls):
            if "/balances" in path:
                return 200, {"data": {"attributes": {"balances": []}}}
            if "/pnl" in path:
                return 503, None
            return 200, {}

        async def fake_rwa_index(client, headers, api_calls):
            return {"abc": {"issuer": "xStocks", "rwa_name": "Test"}}

        with patch.object(we, "_load_cg_cred", return_value="test_cred"), \
             patch.object(we, "_cg_get", side_effect=fake_cg_get), \
             patch.object(we, "_get_rwa_solana_index", side_effect=fake_rwa_index):
            res = asyncio.run(srv.api_wallet("4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs"))
        self.assertTrue(res["ok"])
        self.assertTrue(any("PnL" in w for w in res.get("warnings", [])))
        self.assertIsNone(res["pnl"])

    def test_strict_base58_valid_address_passes(self) -> None:
        self.assertTrue(srv.is_valid_solana_address("4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs"))
        self.assertTrue(srv.is_valid_solana_address("86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY"))

    def test_strict_base58_33_byte_overflow_fails(self) -> None:
        # 44 'z' chars decode to 33 bytes (> 32 bytes) -> must fail with 400
        overflow_44 = "z" * 44
        self.assertFalse(srv.is_valid_solana_address(overflow_44))
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(srv.api_wallet(overflow_44))
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.detail, "Not a valid Solana address")

    def test_strict_base58_forbidden_chars_fail(self) -> None:
        for bad_ch in ("0", "O", "I", "l"):
            bad_addr = bad_ch + "gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs"
            self.assertFalse(srv.is_valid_solana_address(bad_addr))
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(srv.api_wallet(bad_addr))
            self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
