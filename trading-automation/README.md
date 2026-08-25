# TradingView Automated Trading (Ross Cameron–style momentum, stocks)

Automates a momentum day-trading strategy end to end:

```
TradingView chart (Pine Script strategy)
        │  generates a buy/close signal, fires an alert
        ▼
TradingView alert  ──HTTPS webhook──▶  FastAPI service (this repo)
        │                                   │
        │                                   ├─ verifies shared secret
        │                                   ├─ sizes the position (risk %, daily loss guard)
        │                                   └─ places a bracket order (entry + stop + target)
        ▼                                   ▼
   trades.db (journal)              Broker API (Alpaca, paper by default)
```

**Start on paper trading.** Nothing here guarantees profitability — momentum
strategies like Ross Cameron's are discretionary in practice; this is a
mechanical approximation you should backtest and paper-trade before ever
pointing it at a live account. You are responsible for your own risk,
compliance with your broker's terms, and applicable regulations.

## What's included

- `pinescript/ross_cameron_momentum.pine` — Pine Script v5 strategy: EMA(9/20)
  trend filter, above-VWAP filter, relative-volume filter, opening-range
  breakout entry, ATR-based stop, fixed R-multiple target. Emits JSON alert
  payloads on entry and exit.
- `app/` — FastAPI webhook service:
  - `security.py` — constant-time shared-secret check (fails closed).
  - `risk.py` — position sizing from risk-per-trade %, plus a daily-loss
    circuit breaker that halts new entries for the rest of the day.
  - `brokers/` — a `Broker` interface (`base.py`) with one implementation
    today, `alpaca_broker.py` (US stocks, paper or live). Add crypto/forex
    later by implementing the same interface and registering it in
    `registry.py` — nothing else in the webhook needs to change.
  - `journal.py` — every order gets logged to a local SQLite file (`trades.db`).
  - `main.py` — the `/webhook` endpoint TradingView calls, plus `/health`
    and `/account`.
- `tests/` — unit tests for the risk math and secret verification (no
  network/broker calls; run with plain `pytest`).

## Setup

1. **Create an Alpaca paper account** at alpaca.markets and generate a
   paper API key/secret (Alpaca gives every account free real-time-ish
   paper trading with the same API as live).

2. **Install dependencies**

   ```bash
   cd trading-automation
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Configure environment**

   ```bash
   cp .env.example .env
   ```

   Fill in `ALPACA_API_KEY` / `ALPACA_SECRET_KEY`, and set `WEBHOOK_SECRET`
   to a long random string:

   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Tune `RISK_PER_TRADE_PCT`, `MAX_DAILY_LOSS_PCT`, `MAX_POSITION_PCT` to
   your own risk tolerance. Keep `ALPACA_PAPER=true` until you've watched it
   trade correctly for a while.

4. **Run the service**

   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

5. **Expose it to TradingView.** TradingView's alert webhooks need a public
   HTTPS URL — during development use a tunnel (e.g. `ngrok http 8000`), or
   deploy the service to a small always-on host for real use.

6. **Add the strategy to a TradingView chart** using
   `pinescript/ross_cameron_momentum.pine` (Pine Editor → paste → Add to
   Chart). Before deploying, replace `REPLACE_WITH_YOUR_WEBHOOK_SECRET` in
   the script with the same value you put in `WEBHOOK_SECRET`.

7. **Create the TradingView alert**: condition = the strategy itself,
   "Webhook URL" = `https://<your-tunnel-or-host>/webhook`, and the alert
   **Message** field must be exactly:

   ```
   {{strategy.order.alert_message}}
   ```

   This makes TradingView substitute the per-order JSON the Pine script
   built (secret, action, symbol, price, stop_loss, take_profit).

8. **Watch it trade on paper.** Check `/account` for equity/buying power,
   and inspect `trades.db` (a plain SQLite file) for the order journal.

## Extending to other markets

The webhook, risk sizing, and journal are broker-agnostic. To add crypto or
forex:

1. Implement `app/brokers/base.py`'s `Broker` interface for the new
   exchange/broker (e.g. `app/brokers/binance_broker.py`).
2. Register it in `app/brokers/registry.py`.
3. Point a TradingView chart/alert for that market at the same `/webhook`
   endpoint and set `BROKER=<your-new-name>` in `.env` (or run a second
   instance of the service per market if you want them running
   concurrently with independent risk limits).

## Safety notes

- The webhook rejects any request whose `secret` field doesn't match
  `WEBHOOK_SECRET` (HTTP 401). Never commit your real `.env`.
- A `close` action always executes (so you can always flatten a position)
  even after the daily loss guard has halted new entries.
- The daily loss guard is in-memory and resets when the process restarts —
  for continuous live use, back it with persistent storage (e.g. read
  realized P&L from the broker on startup) before relying on it unattended.
- Orders are placed as bracket orders (entry + stop-loss + take-profit) so a
  protective stop is attached atomically with every entry.

## Running the tests

```bash
pip install -r requirements.txt
pytest tests/
```
