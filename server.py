"""Standalone FastAPI server for Arcanum Wallet X-Ray (Consumer Apps Track)."""

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
import uvicorn

try:
    from wallet_engine import PRESET_WALLETS, fetch_asset_ohlcv_7d, fetch_wallet_balances
except ImportError:
    from .wallet_engine import PRESET_WALLETS, fetch_asset_ohlcv_7d, fetch_wallet_balances

app = FastAPI(title="Arcanum Wallet X-Ray — Solana Consumer Wallet", version="1.0.0")
INDEX_PATH = Path(__file__).resolve().parent / "index.html"

BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
CACHE_TTL_SEC = 60.0
_CACHE: Dict[str, Tuple[float, Any]] = {}
_CONCURRENCY = asyncio.Semaphore(6)


async def _cached_call(cache_id: str, ttl: float, fn: Callable[[], Awaitable[Dict[str, Any]]]) -> Dict[str, Any]:
    now = time.monotonic()
    hit = _CACHE.get(cache_id)
    if hit and (now - hit[0]) < ttl:
        return hit[1]
    async with _CONCURRENCY:
        now = time.monotonic()
        hit = _CACHE.get(cache_id)
        if hit and (now - hit[0]) < ttl:
            return hit[1]
        res = await fn()
        if isinstance(res, dict) and res.get("ok"):
            _CACHE[cache_id] = (time.monotonic(), res)
        return res


@app.get("/", response_class=HTMLResponse)
async def home() -> str:
    return INDEX_PATH.read_text(encoding="utf-8")


@app.get("/api/xray/presets")
async def api_presets() -> Dict[str, Any]:
    return {"ok": True, "presets": PRESET_WALLETS}


@app.get("/api/xray/wallet/{address}")
async def api_wallet(address: str) -> Dict[str, Any]:
    clean = (address or "").strip()
    if not BASE58_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid Solana wallet address (expected base58, 32-44 chars).")
    return await _cached_call(f"wallet:{clean}", CACHE_TTL_SEC, lambda: fetch_wallet_balances(clean))


@app.get("/api/xray/ohlcv/{mint}")
async def api_ohlcv(mint: str) -> Dict[str, Any]:
    clean = (mint or "").strip()
    if not BASE58_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid Solana mint address.")
    return await _cached_call(f"ohlcv:{clean}", CACHE_TTL_SEC, lambda: fetch_asset_ohlcv_7d(clean))


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "service": "arcanum-wallet-xray"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8030")))
