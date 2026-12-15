# Arcanum Wallet X-Ray

**CoinGecko API × Superteam Solana "Long Tail" Hackathon — Track: Consumer Apps**  
**Live App:** [https://arcanumfleet.tech/xray](https://arcanumfleet.tech/xray) · **Demo Video:** [https://youtu.be/k-lSzaVQKn4](https://youtu.be/k-lSzaVQKn4) · Not financial advice. Data may be delayed. Powered by [CoinGecko API](https://www.coingecko.com/en/api).

Arcanum Wallet X-Ray is a Solana consumer portfolio & risk-clarity app built on Python 3.9+ / FastAPI. Connect Phantom or paste any Solana address to see a spam-filtered **Trusted Total**, all-time realized/unrealized **PnL**, exact-address **Tokenized Stock & Gold** tagging, **Safety Checks**, expandable **7-day OHLCV charts**, and our original **Exit Liquidity Reality Check** & **Wallet Health Score (0–100)**.

## Quickstart (Launch Locally in 60 Seconds)

Requires **Python 3.9+** and a **CoinGecko Analyst plan** (or higher) API credential for `/onchain/wallets/*` endpoints.

```bash
git clone https://github.com/LarynaB/arcanum-wallet-xray.git
cd arcanum-wallet-xray
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set COINGECKO_ANALYSTPLAN_KEY=<your_analyst_key> (COINGECKO_API_KEY also accepted; never commit .env)
PORT=8030 python3 server.py
# Open http://127.0.0.1:8030
```

## Screenshots

### 1. Trusted Portfolio Hero, Allocation Bar & Intelligence Strip (PnL, RWAs, Safety)
![Trusted Portfolio Hero and Intelligence Strip](docs/screenshots/01_wallet_hero.png)

### 2. Holdings Table with Exit Liquidity Reality Check & Expandable 7d OHLCV Drawer
![Holdings Table and Expandable 7d Chart](docs/screenshots/02_holdings_and_chart.png)

### 3. Filtered Low-Liquidity / Look-Alike Tokens & Server-Side API X-Ray
![Filtered Tokens and API X-Ray](docs/screenshots/03_filtered_and_xray.png)

---

## What's New vs the Builder Kit Recipe

The base `/onchain/wallets/*`, `/onchain/networks/solana/*`, and `/rwas/issuers/*` endpoint set follows CoinGecko's Builder Kit Consumer Wallet recipe (credited). On top of that foundation, Arcanum Wallet X-Ray adds:

1. **Exit Liquidity Reality Check (Arcanum Calculation):** Computes each holding's `bag_of_pool_pct = value_usd / total_reserve_in_usd` against all-pool Solana DEX liquidity and flags `Exit Trap` (`>=10%` of all-pool liquidity), `Slippage Risk` (`>=2%`), and `Exit Trap (thin liquidity)` for holdings with `<\$10K` reserves and `>=\$50` value. *(Arcanum calculation, not CoinGecko data.)*
2. **Wallet Health Score (`0–100` + Grade `A–D`, Arcanum Calculation):** Deterministic consumer score combining exit-liquidity traps (including thin-liquidity traps), single-asset concentration, and stablecoin buffer. *(Arcanum calculation, not CoinGecko data.)*
3. **Shareable SVG Card & Permalink (`GET /xray/card/{address}` & `/xray?w=<address>`):** Renders an escaped server-side SVG Wallet X-Ray card (Grade, Score, Trapped Count, Top Trap, truncated address, CoinGecko attribution), injects `og:image` on `/xray?w=<address>`, and copies the permalink + summary text in 1 click.

---

## How CoinGecko API Is Used

All CoinGecko calls run server-side in [`wallet_engine.py`](wallet_engine.py) with a 60s in-memory cache, concurrency semaphore, and strict 32-byte base58 address validation in [`server.py`](server.py). Zero silent fallbacks (covered by `tests/test_server.py`): if no Analyst credential is set or CoinGecko returns `401`, the UI shows a clear banner.

| Endpoint | Purpose |
| --- | --- |
| `GET /onchain/wallets/{address}/balances?networks=solana` | Live Solana balances, USD values, 24h change, and `total_reserve_in_usd` for the `$10K` trusted filter & Exit Liquidity Reality Check |
| `GET /onchain/wallets/{address}/pnl?networks=solana&per_page=300` | All-time realized & unrealized PnL, total assets traded, and per-holding avg buy/sell & trade counts |
| `GET /rwas/issuers/list` + `GET /rwas/issuers/{id}` | 24h-cached exact Solana contract address index to flag Tokenized Stocks & Gold without name guessing |
| `GET /onchain/networks/solana/tokens/multi/{addresses}` | Batch token logos for up to 30 holdings in 1 call |
| `GET /onchain/networks/solana/tokens/{address}/info` | GT Score, Top-10 holder share, holder count, and SPL Mint/Freeze authority |
| `GET /onchain/networks/solana/tokens/{address}/ohlcv/hour?aggregate=4&limit=42` | On-demand 7-day price chart when a holding row is expanded |

---

## How Solana Is Used

- **Phantom Wallet Connect:** One-click `window.solana` / `window.phantom.solana` connect plus paste-any-address support.
- **Solana Onchain Balances, PnL & Liquidity:** Native SPL & SOL balance pricing, Solana DEX pool liquidity (`total_reserve_in_usd`), and Solana-native Exit Liquidity Reality Checks.
- **Solana Token Safety & Links:** SPL Mint/Freeze authority, Top-10 holder concentration, GT Score, and direct Solscan + GeckoTerminal links.

### Run Unit Tests
```bash
python3 -m unittest discover -s tests -v
```

## License
MIT License — see [LICENSE](LICENSE).
