"""Standalone FastAPI server for Arcanum Wallet X-Ray (Consumer Apps Track)."""

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Tuple

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
import uvicorn

try:
    from wallet_engine import PRESET_WALLETS, fetch_asset_ohlcv_7d, fetch_wallet_balances, render_xray_card_svg
except ImportError:
    from .wallet_engine import PRESET_WALLETS, fetch_asset_ohlcv_7d, fetch_wallet_balances, render_xray_card_svg

app = FastAPI(title="Arcanum Wallet X-Ray — Solana Consumer Wallet", version="1.0.0")
INDEX_PATH = Path(__file__).resolve().parent / "index.html"

BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_MAP = {ch: idx for idx, ch in enumerate(_B58_ALPHABET)}


def is_valid_solana_address(addr: str) -> bool:
    """Fast regex pre-check + pure-Python Bitcoin base58 decode requiring exactly 32 bytes."""
    if not addr or not BASE58_RE.match(addr):
        return False
    num = 0
    for ch in addr:
        v = _B58_MAP.get(ch)
        if v is None:
            return False
        num = num * 58 + v
    raw_bytes = num.to_bytes((num.bit_length() + 7) // 8, "big") if num > 0 else b""
    leading_zeros = len(addr) - len(addr.lstrip("1"))
    decoded = (b"\x00" * leading_zeros) + raw_bytes
    return len(decoded) == 32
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
async def home(w: str = "") -> str:
    page = INDEX_PATH.read_text(encoding="utf-8")
    clean_w = (w or "").strip()
    if clean_w and is_valid_solana_address(clean_w):
        og_tag = f'<meta property="og:image" content="https://arcanumfleet.tech/xray/card/{clean_w}" />'
        page = page.replace("</head>", f"{og_tag}\n</head>", 1)
    return page


@app.get("/xray/card/{address}")
async def api_card_svg(address: str) -> Response:
    clean = (address or "").strip()
    if not is_valid_solana_address(clean):
        raise HTTPException(status_code=400, detail="Not a valid Solana address")
    data = await _cached_call(f"wallet:{clean}", CACHE_TTL_SEC, lambda: fetch_wallet_balances(clean))
    svg = render_xray_card_svg(data if data.get("ok") else {"address": clean, "health": {"score": 0, "grade": "N/A", "trapped_count": 0}, "total_usd": 0.0, "holdings": []})
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=60"})


@app.get("/api/xray/presets")
async def api_presets() -> Dict[str, Any]:
    return {"ok": True, "presets": PRESET_WALLETS}


@app.get("/api/xray/wallet/{address}")
async def api_wallet(address: str) -> Dict[str, Any]:
    clean = (address or "").strip()
    if not is_valid_solana_address(clean):
        raise HTTPException(status_code=400, detail="Not a valid Solana address")
    return await _cached_call(f"wallet:{clean}", CACHE_TTL_SEC, lambda: fetch_wallet_balances(clean))


@app.get("/api/xray/ohlcv/{mint}")
async def api_ohlcv(mint: str) -> Dict[str, Any]:
    clean = (mint or "").strip()
    if not is_valid_solana_address(clean):
        raise HTTPException(status_code=400, detail="Not a valid Solana address")
    return await _cached_call(f"ohlcv:{clean}", CACHE_TTL_SEC, lambda: fetch_asset_ohlcv_7d(clean))


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "service": "arcanum-wallet-xray"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8030")))
