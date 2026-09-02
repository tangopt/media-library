# Multi-Agent Trading Swarm — Spec

Extends `trading-automation/` (the TradingView webhook + Alpaca execution system
already in this repo) into a self-directed pipeline: a **Scanner** finds
candidates, a **News** agent judges the catalyst, a **Setup** agent confirms
the technical trigger, and an **Execution** agent (largely the code already
built) places and manages the trade. TradingView becomes optional — a
scanning swarm can't be driven by per-symbol TradingView alerts, since you'd
need a chart+alert for every candidate the scanner finds. The Pine script
stays useful as a fixed-watchlist strategy running in parallel if you want it.

**Design principle: LLM reasoning is expensive relative to arithmetic. Every
stage that can be answered with a filter, a formula, or a lookup is plain
Python. The model is only invoked at the two points that genuinely require
judgment — reading a news headline, and weighing several signals against
each other — and only for the handful of symbols that already survived the
cheap filters.** This is what keeps the whole swarm at low single-digit
dollars a month instead of hundreds.

## 1. Agent roles

| Agent | Question it answers | Runs | Cost driver |
|---|---|---|---|
| **Scanner** | Which symbols are moving right now? | Every 1–5 min pre-market and during market hours | Free market-data API calls only |
| **News** | Is there a real catalyst, and is it good or bad? | Once per new scanner candidate | 1 short Claude Haiku call per candidate |
| **Setup** | Has price actually formed a valid entry (ORB, VWAP, EMA alignment)? Rank the candidates. | Streaming, on every new bar for the shortlist | Pure computation, + 1 short Haiku call only when a technical trigger fires |
| **Execution** | Size it, protect it, place it, track it. | Triggered by an approved signal | No LLM — reuses `app/risk.py`, `app/brokers/`, `app/journal.py` already in this repo |

They don't call each other directly. They communicate through a shared
SQLite database — a **blackboard**: each agent reads rows another agent
wrote, and writes its own conclusion as a new row. This is the standard
low-cost pattern for cooperating agents and needs no message broker, no
pub/sub service, and no additional hosting.

```
                 ┌────────────┐
  market data →  │  SCANNER   │ → candidates table
                 └────────────┘        │
                                        ▼
                 ┌────────────┐   reads candidates
  news feed   →  │   NEWS     │ → news_scores table
                 └────────────┘        │
                                        ▼
                 ┌────────────┐   reads candidates + news_scores
  price stream →  │   SETUP    │ → signals table
                 └────────────┘        │
                                        ▼
                 ┌────────────┐   reads signals
                 │ EXECUTION  │ → orders via Alpaca, trades.db journal
                 └────────────┘
                                        │
                                        ▼
                                  Slack/Discord webhook (every decision, every fill)
```

## 2. Platform choices (optimized for cost)

| Need | Choice | Why | Cost |
|---|---|---|---|
| Market data (bars, snapshots, movers/most-actives) | **Alpaca Market Data API** | You already have this account for execution; no second data contract | Free (IEX feed) |
| News | **Alpaca News API** (Benzinga-powered, real-time, ticker-tagged) | Included with the same Alpaca account — zero incremental cost, no separate news vendor | Free |
| Fundamentals (shares outstanding / float proxy, sector) | **Finnhub free tier** | Only free source with basic company financials at the needed granularity | Free (60 calls/min limit) |
| Broker execution | **Alpaca Trading API** | Already built in `app/brokers/alpaca_broker.py` | Free, paper first |
| LLM reasoning | **Anthropic API, Claude Haiku 4.5** (`claude-haiku-4-5`) for the two judgment steps | Cheapest current model ($1/$5 per MTok); the judgment calls are short and don't need frontier reasoning | See §3 — pennies/day |
| State / inter-agent handoff | **SQLite** (same file family as the existing `trades.db`) | No server, no ops, already the pattern used in `app/journal.py` | Free |
| Scheduling | **APScheduler** inside one long-running Python process, or plain **cron** | No workflow-engine subscription needed at this scale | Free |
| Hosting | A single small always-on machine: **Oracle Cloud free-tier VM** (permanently free ARM instance) or a **Hetzner/DigitalOcean ~$5/mo box** if you want a paid SLA | Anything beefier is unnecessary — the whole swarm is a few lightweight Python processes | $0–6/mo |
| Human oversight / alerting | **Slack or Discord incoming webhook** | Every scan, catalyst read, signal, and fill gets posted so a human always sees what the swarm is doing | Free |

Nothing here requires a paid agent-orchestration platform, a message queue
service, or a second market-data subscription. The only recurring cost in
this design is optional VM hosting and the LLM calls, both minimal.

## 3. LLM usage plan and cost estimate

Two call sites only:

1. **News classification** — one Haiku call per *new* scanner candidate
   (not per poll): headline + first paragraph in, a structured verdict out
   (`catalyst_type`, `quality: good/neutral/bad/dilutive`, `confidence`).
2. **Setup ranking** — one Haiku call only when the Setup agent's
   deterministic technical filter already fires (EMA alignment + above VWAP
   + relative volume + ORB breakout, computed in plain Python — see
   `pinescript/ross_cameron_momentum.pine` for the same logic already
   working in Pine). The call combines the technical trigger with the news
   verdict into a single conviction score and a go/no-go.

A realistic momentum-scanning day surfaces on the order of 10–30 candidates.
At roughly 500 input / 150 output tokens per call, two calls per candidate:

- 30 candidates × 2 calls × 500 input tokens = 30,000 input tokens/day → $0.03
- 30 candidates × 2 calls × 150 output tokens = 9,000 output tokens/day → $0.045
- **≈ $0.08/day, well under $3/month** at Haiku 4.5 rates ($1 / $5 per MTok)

Keep the system prompt for each call site fixed and put it first in the
request so repeated calls hit Anthropic's prompt cache — this cuts the
input-token cost further on busier days. Do **not** reach for Sonnet or
Opus for these two steps; they add cost without adding value on a
short, structured classification task. Reserve a larger model, if you want
one at all, for an optional end-of-day human-readable summary (one call/day,
negligible cost) — and even that can run through the Batch API at 50% off
since it isn't latency-sensitive.

Execution never calls an LLM. Once Setup approves a signal, sizing, stop
placement, and order submission are pure risk-engine logic — the same
`position_size()` / `DailyLossGuard` / `AlpacaBroker` already in this repo.
Keeping the model out of the money-moving step is a safety property, not
just a cost one: nothing non-deterministic is allowed to decide "how many
shares."

## 4. Data flow in detail

### Scanner (deterministic, no LLM)
- Pre-market (e.g. 7:00–9:30 ET): pull Alpaca's most-actives/movers
  screener (or, if unavailable on your data plan, compute gap % and
  relative volume yourself from free IEX bars against a maintained
  small/mid-cap watchlist).
- Filter: price $1–$20, gap ≥ 10%, premarket volume ≥ some multiple of the
  20-day average — the same "low float, high relative volume" profile
  Ross Cameron's approach targets.
- Cross-reference Finnhub for shares outstanding as a float proxy; discard
  anything obviously too large-cap to move like a momentum name.
- Write survivors to `candidates` (symbol, gap_pct, rel_volume, price,
  first_seen_at).

### News (1 Haiku call per new candidate)
- Pull Alpaca News API for each new row in `candidates`.
- If no news exists, mark `catalyst_type = none` and move on — no LLM call
  needed when there's nothing to read.
- If news exists, one Haiku call classifies it. Write the verdict to
  `news_scores` (symbol, catalyst_type, quality, confidence, headline,
  scored_at).

### Setup (deterministic technical filter, 1 Haiku call only on trigger)
- For every symbol with a `candidates` row and a non-bad `news_scores`
  verdict, subscribe to 1-minute bars (Alpaca websocket stream).
- Compute, in plain Python, the same conditions as the Pine strategy:
  EMA(9) > EMA(20), price > session VWAP, relative volume ≥ threshold,
  breakout above the opening-range high, ATR-based stop, R-multiple target.
- When all conditions align, make the one Haiku call: technical trigger +
  news verdict + gap/rel-volume stats in, a conviction score and go/no-go
  out. This is the one place a second opinion earns its cost — it's a
  judgment call weighing several independent signals, not a lookup.
- On go, write to `signals` (symbol, entry_price, stop_loss, take_profit,
  conviction_score, reasoning, triggered_at).

### Execution (no LLM — reuses existing code)
- Poll `signals` for new rows (a few seconds is fine; this is a local
  SQLite read, not an API call).
- Run the existing `position_size()` and `DailyLossGuard` from
  `app/risk.py`.
- Submit via `AlpacaBroker.submit_bracket_order()` exactly as the webhook
  path already does.
- Log to `trades.db` via `app/journal.py`.
- Post the fill (or the rejection reason, e.g. "daily loss limit hit") to
  Slack/Discord.

## 5. Proposed repo layout

```
trading-automation/
  app/                       # existing webhook + broker code, unchanged
  swarm/
    db.py                    # shared SQLite schema (candidates, news_scores, signals)
    scanner.py               # deterministic scanner loop
    news_agent.py             # Alpaca News fetch + Haiku classification
    setup_agent.py            # bar stream + technical filter + Haiku ranking
    execution_agent.py         # polls signals, calls app.risk / app.brokers / app.journal
    notify.py                 # Slack/Discord webhook helper
    run_swarm.py               # process supervisor / APScheduler entrypoint
  pinescript/                # existing, optional parallel strategy
```

`execution_agent.py` is deliberately thin: it imports `app.risk`,
`app.brokers.registry`, and `app.journal` rather than duplicating logic, so
the swarm and the TradingView webhook path share one execution/risk engine
and one trade journal.

## 6. Guardrails (swarm-specific, on top of what `app/risk.py` already does)

- **Max concurrent positions** — cap how many symbols Execution can hold
  open at once, independent of the per-trade risk %, so a noisy scanner day
  can't stack correlated small-cap longs into one large hidden bet.
- **Per-symbol cooldown** — once Execution closes a position in a symbol,
  block Setup from re-signaling it for the rest of the session, so a
  choppy stock can't churn commissions/slippage on repeated false triggers.
- **Kill switch** — a single row/flag (or env var) checked by Execution
  before every order; flipping it halts new entries immediately without
  stopping the Scanner/News/Setup pipeline, so you can pause trading while
  still watching what the swarm *would* have done.
- **Everything is visible** — every stage's output lands in SQLite and in
  Slack/Discord, so a human can audit *why* a trade happened, not just
  that it happened.
- **Paper first, and stay there until the full pipeline — not just
  execution — has been watched for at least a few weeks.** The riskiest
  new component here isn't the broker call, it's the Scanner/News/Setup
  chain deciding *what* to trade without a human in the loop.

## 7. Build order

1. `swarm/db.py` — schema for `candidates`, `news_scores`, `signals`
   (SQLite, same conventions as `app/journal.py`).
2. `swarm/scanner.py` standalone, printing candidates to stdout — verify
   the filter thresholds against real pre-market data before wiring
   anything downstream.
3. `swarm/news_agent.py` — wire the Haiku classification call once
   candidates are flowing; log every verdict for a few days and eyeball it
   before trusting it.
4. `swarm/setup_agent.py` — port the Pine script's technical conditions to
   Python (they're the same math), then add the Haiku ranking call.
5. `swarm/execution_agent.py` — thin wrapper around the existing
   `app.risk` / `app.brokers` / `app.journal` modules, reading `signals`
   instead of a TradingView webhook payload.
6. `swarm/notify.py` + Slack/Discord webhook — add this *before* step 5
   goes live, not after, so you see the first real signals before any
   order is placed.
7. Run the full pipeline on paper for several weeks. Track win rate,
   average R, and — importantly — how often News/Setup disagree with what
   you'd have judged by eye, before ever considering live capital.

## 8. Total cost summary

| Item | Monthly cost |
|---|---|
| Alpaca (data + news + execution) | $0 |
| Finnhub free tier | $0 |
| Claude Haiku 4.5 calls | ≈ $1–3 |
| Slack/Discord webhook | $0 |
| VM hosting (Oracle free tier) or small paid box | $0–6 |
| **Total** | **roughly $0–10/month** |
