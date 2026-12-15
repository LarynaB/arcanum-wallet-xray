"""
Arcanum Wallet X-Ray — Solana Consumer Wallet Engine (Python 3.9 typing).
Built for CoinGecko API x Superteam Solana "Long Tail" Hackathon (Consumer Apps Track).
Data powered by CoinGecko API (server-side proxy; zero secrets in client code).
"""

import asyncio
import html
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

ATTRIBUTION = "Data powered by CoinGecko API"
PRO_API_ROOT = "https://pro-api.coingecko.com/api/v3"

_RWA_INDEX_CACHE: Tuple[float, Dict[str, Dict[str, str]]] = (0.0, {})
_RWA_INDEX_TTL = 86400.0

PRESET_WALLETS: List[Dict[str, str]] = [
    {"label": "xStocks Trader", "address": "4gtnFprfzM2CRtRZeh8BuscNFTKvkvF4Cfzb1uneuAJs", "tag": "RWA + DeFi"},
    {"label": "Airdrop Spam Magnet", "address": "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY", "tag": "Public toly.sol"},
    {"label": "Arcanum Treasury", "address": "BAmrEKjoF5HZjhWtkkMLtgGRQ4WXRKtn7YSxpDUpkh5y", "tag": "Fleet Wallet"},
]

NATIVE_SOL_MINT = "So11111111111111111111111111111111111111112"
SYSTEM_PROGRAM = "11111111111111111111111111111111"

STABLE_SYMBOLS = {"USDC", "USDT", "PYUSD", "USDS", "DAI", "USDG", "EURC", "FDUSD"}


def _load_cg_cred() -> str:
    val = os.getenv("COINGECKO_ANALYSTPLAN_KEY", "").strip() or os.getenv("COINGECKO_API_KEY", "").strip()
    if val:
        return val
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("COINGECKO_ANALYSTPLAN_KEY=") or s.startswith("COINGECKO_API_KEY="):
                out = s.split("=", 1)[1].strip().strip('"').strip("'")
                if out:
                    return out
    return ""


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def classify_exit_liquidity(value_usd: float, pool_liq_usd: float) -> Tuple[str, float]:
    """Compute bag-to-pool-liquidity ratio (%) and exit risk flag."""
    if value_usd <= 0:
        return "none", 0.0
    if pool_liq_usd <= 0:
        return "illiquid", 100.0
    pct = round((value_usd / pool_liq_usd) * 100.0, 2)
    if pct >= 10.0:
        return "trapped", pct
    if pct >= 2.0:
        return "slippage_risk", pct
    return "liquid", pct


def compute_wallet_health(
    holdings: List[Dict[str, Any]],
    total_usd: float,
    excluded_traps: int = 0,
) -> Dict[str, Any]:
    """Deterministic 0-100 Wallet Health & Exit Liquidity Score (Arcanum computed metric)."""
    if not holdings or total_usd <= 0:
        return {"score": 0, "grade": "N/A", "trapped_count": excluded_traps, "stable_pct": 0.0, "top_holding_pct": 0.0}
    stable_usd = sum(h["value_usd"] for h in holdings if h.get("symbol", "").upper() in STABLE_SYMBOLS)
    trapped_cnt = sum(1 for h in holdings if h.get("exit_risk") in ("trapped", "illiquid", "thin_trap") and h["value_usd"] >= 10.0) + excluded_traps
    top_pct = round((max(h["value_usd"] for h in holdings) / total_usd) * 100.0, 1)
    stable_pct = round((stable_usd / total_usd) * 100.0, 1)

    score = 85
    if trapped_cnt > 0:
        score -= min(35, trapped_cnt * 12)
    if top_pct > 75.0:
        score -= 15
    elif top_pct > 50.0:
        score -= 7
    if stable_pct >= 10.0:
        score += 10
    score = max(10, min(100, score))
    grade = "A" if score >= 85 else ("B" if score >= 70 else ("C" if score >= 55 else "D"))
    return {
        "score": score,
        "grade": grade,
        "trapped_count": trapped_cnt,
        "stable_pct": stable_pct,
        "top_holding_pct": top_pct,
    }


async def _cg_get(
    client: httpx.AsyncClient,
    headers: Dict[str, str],
    call_id: str,
    label: str,
    path: str,
    api_calls: List[Dict[str, Any]],
) -> Tuple[int, Any]:
    t0 = time.perf_counter()
    try:
        resp = await client.get(f"{PRO_API_ROOT}{path}", headers=headers)
        lat = int((time.perf_counter() - t0) * 1000)
        data = resp.json() if resp.status_code == 200 else None
        api_calls.append({"id": call_id, "label": label, "path": path, "status": resp.status_code, "latency_ms": lat})
        return resp.status_code, data
    except Exception as exc:
        api_calls.append({"id": call_id, "label": label, "path": path, "status": 0, "latency_ms": 0, "error": str(exc)})
        return 0, None


async def _get_rwa_solana_index(
    client: httpx.AsyncClient,
    headers: Dict[str, str],
    api_calls: List[Dict[str, Any]],
) -> Dict[str, Dict[str, str]]:
    """Build exact Solana mint -> RWA issuer map from /rwas/issuers/list + /rwas/issuers/{id} (24h cache)."""
    global _RWA_INDEX_CACHE
    now = time.monotonic()
    if _RWA_INDEX_CACHE[1] and (now - _RWA_INDEX_CACHE[0]) < _RWA_INDEX_TTL:
        return _RWA_INDEX_CACHE[1]
    st, raw_list = await _cg_get(client, headers, "w_rwa0", "RWA issuers list", "/rwas/issuers/list", api_calls)
    if st != 200 or not isinstance(raw_list, list):
        return _RWA_INDEX_CACHE[1]
    sem = asyncio.Semaphore(4)
    idx_map: Dict[str, Dict[str, str]] = {}

    async def _one(item: Dict[str, Any]) -> None:
        iid = str(item.get("id") or "")
        iname = str(item.get("name") or iid)
        if not iid:
            return
        async with sem:
            try:
                resp = await client.get(f"{PRO_API_ROOT}/rwas/issuers/{iid}", headers=headers)
                if resp.status_code != 200:
                    return
                d = resp.json()
                for tk in (d.get("tokens") or []):
                    plats = tk.get("platforms") if isinstance(tk, dict) else None
                    sol_m = plats.get("solana") if isinstance(plats, dict) else None
                    if sol_m:
                        idx_map[str(sol_m).lower()] = {"issuer": iname, "rwa_name": str(tk.get("name") or "")}
            except Exception:
                return

    await asyncio.gather(*[_one(it) for it in raw_list[:40]])
    if idx_map:
        _RWA_INDEX_CACHE = (time.monotonic(), idx_map)
    return idx_map


async def fetch_wallet_balances(address: str) -> Dict[str, Any]:
    """Steps 1-3: Balances, trusted total, PnL, exact RWA address index, and safety checks."""
    addr = (address or "").strip()
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /onchain/wallets endpoints", "code": 401, "api_calls": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=20.0) as client:
        (st, raw), (st_pnl, pnl_raw), rwa_index = await asyncio.gather(
            _cg_get(client, headers, "w1", "Wallet balances", f"/onchain/wallets/{addr}/balances?networks=solana", api_calls),
            _cg_get(client, headers, "w2", "Wallet PnL", f"/onchain/wallets/{addr}/pnl?networks=solana&per_page=300", api_calls),
            _get_rwa_solana_index(client, headers, api_calls),
        )
        if st in (401, 403):
            return {"ok": False, "error": "CoinGecko Analyst key required for /onchain/wallets endpoints", "code": st, "api_calls": api_calls}
        if st != 200 or not isinstance(raw, dict):
            return {"ok": False, "error": f"Unable to fetch wallet balances (HTTP {st})", "code": st, "api_calls": api_calls}

        # Parse PnL summary + per-mint stats (no silent $0 fallback on failure)
        warnings: List[str] = []
        pnl_ok = (st_pnl == 200) and isinstance(pnl_raw, dict)
        pnl_attrs = ((pnl_raw or {}).get("data") or {}).get("attributes") or {}
        pnl_summary: Optional[Dict[str, Any]] = None
        if pnl_ok:
            pnl_summary = {
                "realized_usd": round(_safe_float(pnl_attrs.get("total_realized_pnl_usd")), 2),
                "unrealized_usd": round(_safe_float(pnl_attrs.get("total_unrealized_pnl_usd")), 2),
                "total_assets_traded": int(pnl_attrs.get("total_tokens") or 0),
            }
        else:
            warnings.append(f"PnL unavailable (HTTP {st_pnl})")
        rwa_index_ok = bool(rwa_index)
        if not rwa_index_ok:
            warnings.append("RWA issuer index unavailable")
        pnl_by_mint: Dict[str, Dict[str, Optional[float]]] = {}
        for ps in (pnl_attrs.get("token_stats") or []):
            m_l = str(ps.get("address") or "").lower()
            if m_l:
                pnl_by_mint[m_l] = {
                    "realized_usd": round(_safe_float(ps.get("realized_pnl_usd")), 2) if ps.get("realized_pnl_usd") is not None else None,
                    "unrealized_usd": round(_safe_float(ps.get("unrealized_pnl_usd")), 2) if ps.get("unrealized_pnl_usd") is not None else None,
                    "avg_buy_usd": round(_safe_float(ps.get("average_buy_price_usd")), 4) if _safe_float(ps.get("average_buy_price_usd")) > 0 else None,
                    "avg_sell_usd": round(_safe_float(ps.get("average_sell_price_usd")), 4) if _safe_float(ps.get("average_sell_price_usd")) > 0 else None,
                    "buys": int(ps.get("buys_count") or ps.get("buy_count") or 0),
                    "sells": int(ps.get("sells_count") or ps.get("sell_count") or 0),
                }

        data_node = raw.get("data") or {}
        if isinstance(data_node, dict):
            attrs = data_node.get("attributes") if isinstance(data_node.get("attributes"), dict) else data_node
            items = attrs.get("balances") or attrs.get("tokens") or []
        elif isinstance(data_node, list):
            items = data_node
        else:
            items = []

        trusted_mints = {
            "so11111111111111111111111111111111111111112",
            "epjfwdd5aufqssqem2qn1xzybapc8g4weggkzwytdt1v",
            "es9vmfrzacermjfrf4h2fyd4kconky11mcce8benwnyb",
        }
        holdings: List[Dict[str, Any]] = []
        excluded_items: List[Dict[str, Any]] = []
        for it in items:
            a = it.get("attributes") if isinstance(it, dict) and isinstance(it.get("attributes"), dict) else it
            if not isinstance(a, dict):
                continue
            val_usd = _safe_float(a.get("value_usd") or a.get("usd_value") or a.get("balance_usd"))
            px_usd = _safe_float(a.get("price_usd") or a.get("usd_price"))
            bal = _safe_float(a.get("balance") or a.get("amount"))
            if val_usd <= 0 and px_usd > 0 and bal > 0:
                val_usd = px_usd * bal
            liq_usd = _safe_float(a.get("total_reserve_in_usd") or a.get("pool_liquidity_usd") or a.get("liquidity_usd"))
            chg_24h = round(_safe_float(a.get("h24_price_change_percentage") or a.get("price_change_percentage_24h")), 2)
            mint_addr = str(a.get("address") or a.get("token_address") or it.get("id") or "")
            if mint_addr == SYSTEM_PROGRAM:
                mint_addr = NATIVE_SOL_MINT
            sym = str(a.get("symbol") or "ASSET").upper()
            is_trusted = (liq_usd >= 10_000.0) or (mint_addr.lower() in trusted_mints)
            if liq_usd > 0:
                exit_risk, bag_pct = classify_exit_liquidity(val_usd, liq_usd)
            elif mint_addr.lower() in trusted_mints:
                exit_risk, bag_pct = "unknown", 0.0
            else:
                exit_risk, bag_pct = "illiquid", 100.0
            rwa_hit = rwa_index.get(mint_addr.lower())
            p_hit = pnl_by_mint.get(mint_addr.lower()) or {}
            row = {
                "address": mint_addr,
                "coingecko_coin_id": str(a.get("coingecko_coin_id") or ""),
                "symbol": sym,
                "name": str(a.get("name") or sym),
                "image_url": str(a.get("image_url") or a.get("logo") or ""),
                "balance": round(bal, 6),
                "price_usd": round(px_usd, 6),
                "value_usd": round(val_usd, 2),
                "change_24h_pct": chg_24h,
                "pool_liquidity_usd": round(liq_usd, 2),
                "trusted": is_trusted,
                "exit_risk": exit_risk,
                "bag_of_pool_pct": bag_pct,
                "is_rwa": bool(rwa_hit),
                "rwa_issuer": rwa_hit["issuer"] if rwa_hit else None,
                "realized_pnl_usd": p_hit.get("realized_usd"),
                "unrealized_pnl_usd": p_hit.get("unrealized_usd"),
                "avg_buy_usd": p_hit.get("avg_buy_usd"),
                "avg_sell_usd": p_hit.get("avg_sell_usd"),
                "buys": p_hit.get("buys", 0),
                "sells": p_hit.get("sells", 0),
                "safety_checked": False,
                "safety_status": "not_checked",
                "safety_flags": [],
                "gt_score": None,
                "top_10_pct": None,
                "holder_count": None,
                "mint_authority": None,
                "freeze_authority": None,
            }
            if is_trusted and val_usd >= 0.01:
                holdings.append(row)
            elif liq_usd > 0 and liq_usd < 10_000.0 and val_usd >= 50.0:
                row["exit_risk"] = "thin_trap"
                row["thin_liquidity_trap"] = True
                holdings.append(row)
            else:
                excluded_items.append(row)

        holdings.sort(key=lambda x: x["value_usd"], reverse=True)

        # Multi-token call for logos (up to 30 holdings in 1 call)
        mints_30 = [h["address"] for h in holdings[:30] if h.get("address")]
        if mints_30:
            st_m, multi_raw = await _cg_get(
                client, headers, "w_multi", "Multi-token logos",
                f"/onchain/networks/solana/tokens/multi/{','.join(mints_30)}", api_calls,
            )
            if st_m == 200 and isinstance(multi_raw, dict):
                img_map: Dict[str, str] = {}
                for mt in (multi_raw.get("data") or []):
                    ma = mt.get("attributes") or {}
                    m_a = str(ma.get("address") or "").lower()
                    if m_a and ma.get("image_url"):
                        img_map[m_a] = str(ma["image_url"])
                for h in holdings:
                    if not h["image_url"] and h["address"].lower() in img_map:
                        h["image_url"] = img_map[h["address"].lower()]

        # Safety checks for top 8 trusted holdings (4 concurrent)
        sem = asyncio.Semaphore(4)

        async def _check_safety(h: Dict[str, Any]) -> None:
            m = h.get("address") or ""
            if not m:
                return
            async with sem:
                st_i, info_raw = await _cg_get(
                    client, headers, f"w_s_{h['symbol']}", f"Safety {h['symbol']}",
                    f"/onchain/networks/solana/tokens/{m}/info", api_calls,
                )
                if st_i != 200 or not isinstance(info_raw, dict):
                    h["safety_status"] = f"error_{st_i}"
                    return
                ia = ((info_raw.get("data") or {}).get("attributes")) or {}
                h["safety_checked"] = True
                h["safety_status"] = "ok"
                gt = _safe_float(ia.get("gt_score"), -1.0)
                h["gt_score"] = round(gt, 1) if gt >= 0 else None
                holders_obj = ia.get("holders") or {}
                top10 = _safe_float(((holders_obj.get("distribution_percentage")) or {}).get("top_10"), 0.0)
                h["top_10_pct"] = round(top10, 1) if top10 > 0 else None
                h["holder_count"] = holders_obj.get("count")
                h["mint_authority"] = ia.get("mint_authority")
                h["freeze_authority"] = ia.get("freeze_authority")
                flags: List[str] = []
                if ia.get("mint_authority"):
                    flags.append("Mint Auth")
                if ia.get("freeze_authority"):
                    flags.append("Freeze Auth")
                if top10 > 50.0:
                    flags.append(f"Top-10 {top10:.0f}%")
                if 0 <= gt < 40.0:
                    flags.append(f"GT {gt:.0f}")
                h["safety_flags"] = flags

        await asyncio.gather(*[_check_safety(h) for h in holdings[:8]])

    trusted_holdings = [h for h in holdings if not h.get("thin_liquidity_trap")]
    trusted_total_usd = round(sum(h["value_usd"] for h in trusted_holdings), 2)
    prev_total = 0.0
    for h in trusted_holdings:
        denom = 1.0 + (h["change_24h_pct"] / 100.0)
        prev_total += (h["value_usd"] / denom) if denom > 0.05 else h["value_usd"]
    chg_24h_usd = round(trusted_total_usd - prev_total, 2)
    chg_24h_pct = round(((trusted_total_usd - prev_total) / prev_total) * 100.0, 2) if prev_total > 0 else 0.0
    for h in holdings:
        h["alloc_pct"] = round((h["value_usd"] / trusted_total_usd) * 100.0, 1) if (trusted_total_usd > 0 and not h.get("thin_liquidity_trap")) else 0.0

    rwa_holdings = [h for h in trusted_holdings if h["is_rwa"]]
    rwa_usd = round(sum(h["value_usd"] for h in rwa_holdings), 2)
    rwa_summary = {
        "available": rwa_index_ok,
        "value_usd": rwa_usd,
        "count": len(rwa_holdings),
        "wallet_pct": round((rwa_usd / trusted_total_usd) * 100.0, 1) if trusted_total_usd > 0 else 0.0,
        "issuers": sorted({h["rwa_issuer"] for h in rwa_holdings if h.get("rwa_issuer")}),
    }
    checked_cnt = sum(1 for h in holdings if h["safety_checked"])
    failed_cnt = sum(1 for h in holdings if str(h.get("safety_status", "")).startswith("error_"))
    if failed_cnt > 0:
        warnings.append(f"Safety check failed for {failed_cnt} asset(s)")
    flagged_cnt = sum(1 for h in holdings if h["safety_checked"] and h["safety_flags"])
    safety_summary = {"checked": checked_cnt, "failed": failed_cnt, "with_flags": flagged_cnt}
    excluded_traps = sum(1 for x in excluded_items if x["value_usd"] >= 10.0 and x["pool_liquidity_usd"] > 0)
    health = compute_wallet_health(holdings, trusted_total_usd, excluded_traps=excluded_traps)
    return {
        "ok": True,
        "attribution": ATTRIBUTION,
        "computed_metrics_note": "Exit Liquidity, Wallet Health Score and risk flags are Arcanum calculations, not CoinGecko data.",
        "warnings": warnings,
        "scanned_at": _utc_now(),
        "address": addr,
        "total_usd": trusted_total_usd,
        "change_24h_usd": chg_24h_usd,
        "change_24h_pct": chg_24h_pct,
        "holding_count": len(holdings),
        "excluded_count": len(excluded_items),
        "excluded_holdings": excluded_items[:25],
        "pnl_available": pnl_ok,
        "pnl": pnl_summary,
        "rwa": rwa_summary,
        "safety": safety_summary,
        "health": health,
        "holdings": holdings[:50],
        "api_calls": api_calls,
    }


async def fetch_asset_ohlcv_7d(mint: str) -> Dict[str, Any]:
    """Step 4: 7-day 4h OHLCV candles for an expanded holding row."""
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required", "candles": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        st, raw = await _cg_get(
            client, headers, "w_ohlcv", "7d OHLCV",
            f"/onchain/networks/solana/tokens/{mint}/ohlcv/hour?aggregate=4&limit=42", api_calls,
        )
    if st != 200 or not isinstance(raw, dict):
        return {"ok": False, "error": f"No 7d OHLCV returned (HTTP {st})", "candles": []}
    ohlcv = (((raw.get("data") or {}).get("attributes")) or {}).get("ohlcv_list") or []
    pts = [[int(c[0]) * 1000, round(_safe_float(c[4]), 6)] for c in reversed(ohlcv) if len(c) >= 5 and _safe_float(c[4]) > 0]
    return {"ok": True, "mint": mint, "points": pts, "scanned_at": _utc_now()}


def render_xray_card_svg(data: Dict[str, Any]) -> str:
    """Render an escaped, shareable SVG Wallet X-Ray card for /xray/card/{address}."""
    addr = str(data.get("address") or "")
    short_addr = html.escape(f"{addr[:4]}...{addr[-4:]}" if len(addr) >= 8 else addr)
    health = data.get("health") or {}
    score = int(health.get("score") or 0)
    grade = html.escape(str(health.get("grade") or "N/A"))
    trapped_cnt = int(health.get("trapped_count") or 0)
    total_usd = _safe_float(data.get("total_usd"))
    traps = [h for h in (data.get("holdings") or []) if h.get("exit_risk") in ("trapped", "thin_trap", "illiquid")]
    if traps:
        top_t = traps[0]
        top_trap_txt = html.escape(f"{top_t.get('symbol', 'ASSET')} ({top_t.get('bag_of_pool_pct', 0)}% of reserves)")
    else:
        top_trap_txt = "None detected"
    grade_col = "#34d399" if score >= 70 else ("#fbbf24" if score >= 55 else "#fb7185")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="800" height="420" viewBox="0 0 800 420">
  <rect width="800" height="420" rx="18" fill="#060a14"/>
  <rect x="16" y="16" width="768" height="388" rx="14" fill="#0d1424" stroke="#1e2c48" stroke-width="2"/>
  <text x="44" y="66" fill="#e6edf7" font-family="Inter, sans-serif" font-size="26" font-weight="800">Arcanum <tspan fill="#38bdf8">Wallet X-Ray</tspan></text>
  <text x="44" y="96" fill="#8ea2c2" font-family="monospace" font-size="15">SOLANA · {short_addr}</text>
  <rect x="590" y="40" width="166" height="84" rx="12" fill="#111a2e" stroke="{grade_col}" stroke-width="2"/>
  <text x="673" y="72" text-anchor="middle" fill="#8ea2c2" font-family="Inter, sans-serif" font-size="12" font-weight="700">HEALTH GRADE</text>
  <text x="673" y="108" text-anchor="middle" fill="{grade_col}" font-family="monospace" font-size="30" font-weight="800">{grade} ({score}/100)</text>
  <rect x="44" y="148" width="224" height="110" rx="10" fill="#111a2e" stroke="#1e2c48"/>
  <text x="62" y="178" fill="#8ea2c2" font-family="Inter, sans-serif" font-size="12" font-weight="700">TRUSTED TOTAL</text>
  <text x="62" y="222" fill="#ffffff" font-family="monospace" font-size="24" font-weight="800">${total_usd:,.0f}</text>
  <rect x="288" y="148" width="224" height="110" rx="10" fill="#111a2e" stroke="#1e2c48"/>
  <text x="306" y="178" fill="#8ea2c2" font-family="Inter, sans-serif" font-size="12" font-weight="700">EXIT LIQUIDITY TRAPS</text>
  <text x="306" y="222" fill="{'#fb7185' if trapped_cnt > 0 else '#34d399'}" font-family="monospace" font-size="28" font-weight="800">{trapped_cnt}</text>
  <rect x="532" y="148" width="224" height="110" rx="10" fill="#111a2e" stroke="#1e2c48"/>
  <text x="550" y="178" fill="#8ea2c2" font-family="Inter, sans-serif" font-size="12" font-weight="700">TOP EXIT TRAP</text>
  <text x="550" y="218" fill="#e6edf7" font-family="monospace" font-size="14" font-weight="700">{top_trap_txt}</text>
  <text x="44" y="320" fill="#8ea2c2" font-family="Inter, sans-serif" font-size="13">Exit Liquidity, Wallet Health Score and risk flags are Arcanum calculations, not CoinGecko data.</text>
  <text x="44" y="368" fill="#8dc63f" font-family="Inter, sans-serif" font-size="14" font-weight="700">Data powered by CoinGecko API · arcanumfleet.tech/xray</text>
</svg>"""
