# Triangular Arbitrage Bot — Binance Testnet

A research framework that scans for **triangular arbitrage** opportunities on Binance and evaluates them the way a real trading desk would: net of fees, spread, slippage, and liquidity — not just raw price differences.

Built as the implementation behind my undergraduate scientific paper in Informatics at Universitas Gunadarma (2025). The bot runs against the **Binance Testnet**, reads live order books, and executes *simulated* three-leg trades against a virtual portfolio, so strategies can be measured honestly without risking real funds.

> **Status:** research / simulation. This bot places **no real orders** — execution is simulated against a virtual portfolio while market data is real (testnet order books).

## How it works

A triangular arbitrage cycle trades through three pairs that share three assets, starting and ending in the same currency, e.g.:

```
USDT → ETH → BTC → USDT
```

If the product of the three exchange rates (after costs) is greater than 1, the cycle is profitable. This bot monitors four triplets:

| Base asset | Leg 1 | Leg 2 | Leg 3 |
|---|---|---|---|
| ETH | ETH/USDT | BTC/USDT | BTC/ETH |
| BNB | BNB/USDT | BTC/USDT | BTC/BNB |
| LTC | LTC/USDT | BTC/USDT | BTC/LTC |
| ADA | ADA/USDT | BTC/USDT | BTC/ADA |

Every scan cycle (default: 2 seconds) the bot:

1. **Fetches order books** (top 5 levels) for all three legs via CCXT (async).
2. **Applies realism guards** before trusting any price:
   - minimum top-of-book volume (liquidity check),
   - maximum spread (default 0.5%) — wider spreads void the cycle,
   - slippage adjustment (default 0.5%) applied to effective bid/ask prices.
3. **Evaluates both directions** (forward and reverse) net of a 0.1% taker fee per leg.
4. If the best direction clears the minimum profit threshold (default 0.1% on a $100 test amount), it **executes a simulated 3-leg sequence** against the virtual portfolio (starting balance: 1,000 USDT) and appends profitable executions to `arbitrage_results.csv`.

A FastAPI backend runs the scanner as a background task and exposes a REST API; a single-file React dashboard visualizes the portfolio, results, and live logs, and can retune the scanner settings at runtime.

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/portfolio` | Current virtual portfolio balances |
| GET | `/results` | Executed (simulated) arbitrage results from the CSV log |
| GET | `/logs` | Last 100 in-memory log lines from the scanner |
| GET | `/settings` | Current scanner settings |
| POST | `/settings` | Update `scan_interval`, `max_spread`, `slippage_factor` at runtime |

## Tech stack

- **Python 3.13** — asyncio throughout
- **CCXT 4.4** (`ccxt.async_support`) — Binance Testnet connectivity
- **FastAPI + Uvicorn** — REST API and background scanner task
- **Pydantic v2** — settings validation
- **Frontend** — single-file React 18 + Tailwind CSS (CDN), Axios

## Getting started

### 1. Get Binance Testnet API keys

Create a free testnet account and API key at [testnet.binance.vision](https://testnet.binance.vision). Testnet funds are play money.

### 2. Configure credentials

```bash
cp .env.example .env
# fill in API_KEY and API_SECRET with your TESTNET keys
```

> ⚠️ Never commit your `.env` file, and never use mainnet keys with research code you have not audited.

### 3. Install and run

```bash
pip install -r requirements.txt
python backend_arbitrage.py
```

The API and scanner start on `http://localhost:8000`. Then open `frontend_arbitrage.html` in a browser to view the dashboard.

## Project structure

```
.
├── backend_arbitrage.py    # Scanner engine + FastAPI backend
├── frontend_arbitrage.html # React dashboard (single file, CDN)
├── requirements.txt
├── .env.example            # Template for testnet credentials
└── README.md
```

Runtime outputs (git-ignored): `arbitrage_testnet.log`, `arbitrage_results.csv`.

## Findings

The framework's main value is what it measures. Gross price discrepancies between the three legs appear frequently — but once the 0.1%-per-leg taker fee, slippage, and spread/liquidity guards are applied, **net-positive windows on a major exchange are rare and short-lived**: in the recorded testnet runs, no simulated execution cleared all guards, and the results log stayed empty. That gap between *apparent* and *executable* arbitrage — and how latency and fees erase it for retail participants — is the central conclusion of the accompanying paper.

## Disclaimer

Educational and research software. Not financial advice. Cryptocurrency trading carries substantial risk; this project trades nothing and simulates everything.

## Author

**Jethro Bharata** — B.Sc. Informatics, Universitas Gunadarma (2025)
GitHub: [@jethrobrt](https://github.com/jethrobrt)

## License

MIT — see [LICENSE](LICENSE).
