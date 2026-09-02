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

The four core agents are the minimum viable swarm. Three extension agents
add day-level context, cross-position risk, and a feedback loop — worth
adding once the core pipeline is proven, in the priority order noted below.

### Core pipeline

| Agent | Question it answers | Runs | Cost driver |
|---|---|---|---|
| **Scanner** | Which symbols are moving right now? | Every 1–5 min pre-market and during market hours | Free market-data API calls only |
| **News** | Is there a real catalyst, and is it good or bad? | Once per new scanner candidate | 1 short Claude Haiku call per candidate |
| **Setup** | Has price actually formed a valid entry (ORB, VWAP, EMA alignment)? Rank the candidates. | Streaming, on every new bar for the shortlist | Pure computation, + 1 short Haiku call only when a technical trigger fires |
| **Execution** | Size it, protect it, place it, track it. | Triggered by an approved signal | No LLM — reuses `app/risk.py`, `app/brokers/`, `app/journal.py` already in this repo |

### Extension agents

| Agent | Question it answers | Runs | Cost driver | Priority |
|---|---|---|---|---|
| **Market Regime** | Is today's overall tape worth trading momentum at all? | Once, pre-market | 1 short Haiku call/day, or pure computation off SPY/VIX data — negligible | **Add first** — highest value per dollar, gates the whole day |
| **Portfolio Risk Overseer** | Across everything currently open, is this new signal adding dangerous concentrated/correlated exposure? | Before every Execution order | Pure computation (position count, sector/correlation check) — no LLM | Add once you're regularly holding more than one position at a time |
| **Post-trade Review** | What worked, what didn't, where did News/Setup's read diverge from reality? | Once, after market close | 1 Haiku (or batched) call/day over the day's closed trades — negligible | Optional, later — tunes the system, doesn't gate it |

They don't call each other directly. They communicate through a shared
SQLite database — a **blackboard**: each agent reads rows another agent
wrote, and writes its own conclusion as a new row. This is the standard
low-cost pattern for cooperating agents and needs no message broker, no
pub/sub service, and no additional hosting.

```
                                  ┌────────────────┐
                    pre-market →  │ MARKET REGIME  │ → regime table (risk-on / risk-off / no-trade)
                                  └────────────────┘
                                          │ gates
                                          ▼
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
                                  ┌──────────────────┐   reads signals + open positions
                                  │ PORTFOLIO RISK    │ → approves / vetoes
                                  │   OVERSEER        │
                                  └──────────────────┘
                                          │
                                          ▼
                 ┌────────────┐   reads approved signals
                 │ EXECUTION  │ → orders via Alpaca, trades.db journal
                 └────────────┘
                                        │
                                        ▼
                                  Slack/Discord webhook (every decision, every fill)
                                        │
                                        ▼ (end of day)
                                  ┌────────────────┐
                                  │ POST-TRADE      │ → daily retro, tuning notes
                                  │   REVIEW        │
                                  └────────────────┘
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

The three extension agents add at most two more calls a day, not two more
per candidate:

- **Market Regime** — one call (or none, if you implement it as a pure
  threshold check on SPY trend/VIX) each morning. At most a few cents a
  month.
- **Portfolio Risk Overseer** — deliberately kept LLM-free. Correlation and
  concentration checks are arithmetic over the open-positions table, and
  this is a risk gate — it should be exactly as predictable and
  auditable as `DailyLossGuard`, not a judgment call.
- **Post-trade Review** — one call a day over the day's closed trades. Since
  it isn't latency-sensitive, route it through the Batch API for a further
  50% discount. Negligible either way.

So the swarm's LLM bill stays anchored to the ≈$1–3/month estimate above —
the extension agents add day-level and portfolio-level judgment without
multiplying cost by the number of candidates.

## 4. Data flow in detail

### Market Regime (extension — add first)
- Pre-market, once: pull SPY/QQQ trend (e.g. above/below key moving
  averages) and VIX level from the same free data sources.
- Either a pure threshold check, or one Haiku call if you want a written
  rationale ("risk-on: uptrend, VIX under 18, breadth healthy").
- Write one row to `regime` (date, state: risk-on/risk-off/no-trade,
  reasoning). Scanner and Setup both read this before doing anything —
  on `no-trade`, the pipeline still runs (so you can see what it *would*
  have flagged) but Execution refuses all new entries for the day.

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

### Portfolio Risk Overseer (extension — add once holding multiple positions)
- Sits between `signals` and Execution. For every new signal, reads current
  open positions from the broker (`AlpacaBroker.get_position()` per symbol,
  or a maintained `open_positions` table) and checks: max concurrent
  positions, sector/theme concentration (e.g. don't let three simultaneous
  biotech-catalyst longs count as "diversified"), and simple price
  correlation among currently-held names.
- Writes an approve/veto verdict back onto the `signals` row (or a
  `risk_review` table keyed to it) with a reason string ("vetoed: 3 of 4
  open positions already biotech catalyst plays").
- This subsumes the plain "max concurrent positions" guardrail described
  in §6 below — once this agent exists, that check lives here instead of
  as a bare constant in Execution.

### Execution (no LLM — reuses existing code)
- Poll `signals` for new rows (a few seconds is fine; this is a local
  SQLite read, not an API call).
- Check `regime` (must not be `no-trade`) and, once it exists, the
  Portfolio Risk Overseer's verdict — both must clear before proceeding.
- Run the existing `position_size()` and `DailyLossGuard` from
  `app/risk.py`.
- Submit via `AlpacaBroker.submit_bracket_order()` exactly as the webhook
  path already does.
- Log to `trades.db` via `app/journal.py`.
- Post the fill (or the rejection reason, e.g. "daily loss limit hit") to
  Slack/Discord.

### Post-trade Review (extension — optional, add later)
- After market close: read the day's closed trades from `trades.db`
  alongside the `news_scores` and `signals` rows that led to them.
- One Haiku call (or batched, end-of-day, non-latency-sensitive) produces a
  short retro: win rate, average R, which catalysts/setups performed vs.
  underperformed, and where a human would have called it differently than
  News or Setup did.
- Posts the retro to Slack/Discord. Any resulting threshold changes
  (relative-volume cutoff, conviction-score minimum, etc.) are a human
  decision made from reading the retro — this agent informs tuning, it
  doesn't self-modify the pipeline.

## 5. Proposed repo layout

```
trading-automation/
  app/                       # existing webhook + broker code, unchanged
  swarm/
    db.py                    # shared SQLite schema (candidates, news_scores, signals, regime, ...)
    scanner.py               # deterministic scanner loop
    news_agent.py             # Alpaca News fetch + Haiku classification
    setup_agent.py            # bar stream + technical filter + Haiku ranking
    market_regime.py          # extension: pre-market risk-on/off/no-trade gate
    portfolio_risk.py         # extension: cross-position concentration/correlation veto
    execution_agent.py         # polls signals, calls app.risk / app.brokers / app.journal
    review_agent.py            # extension: end-of-day retro over trades.db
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
  can't stack correlated small-cap longs into one large hidden bet. Starts
  as a bare constant in Execution; once the Portfolio Risk Overseer exists
  (§1, §4), this check — and the richer correlation/concentration logic
  around it — moves there.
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
8. Add `swarm/market_regime.py` — this is the first extension worth
   building, since it's cheap and directly protects the core strategy from
   trading into a bad tape.
9. Add `swarm/portfolio_risk.py` once you're routinely holding more than
   one concurrent position — before that point there's nothing for it to
   check.
10. Add `swarm/review_agent.py` whenever you want a standing daily retro
    instead of manually reviewing `trades.db`. Purely additive — nothing
    downstream depends on it.

## 8. Scaling

The blackboard pattern is what makes this scale cheaply in two directions:

**More symbols and markets.** Nothing about the schema or the agent
boundaries is stock-specific. To add crypto or forex, run additional
Scanner/News/Setup instances for that market, writing into the same tables
with a `market` column, all funneling into the single Execution agent via
`app/brokers/registry.py` — which was already built to be broker-agnostic
for exactly this reason. Each market's agents are stateless readers/writers
against the shared DB, so you can run several in parallel without them
knowing about each other. If watching many symbols' 1-minute bars
concurrently becomes too much for one Setup process, shard the watchlist
across several Setup worker processes the same way — more instances of the
same agent, not a different architecture.

**More reasoning depth without multiplying cost.** Rather than upgrading
every News/Setup call to a stronger model, add a "second opinion" call —
Sonnet or Opus — that fires only when Setup's conviction score lands in a
borderline band. Cost stays bounded because it scales with the number of
close calls, not the number of candidates, and it's exactly the case where
the extra reasoning is most likely to change the outcome.

**Where this stops being free: the database.** SQLite is single-writer.
That's a non-issue at today's volume (tens of candidates/day, a handful of
agents), but once you're running several parallel Setup workers or
multiple markets concurrently, concurrent writes will start to contend.
The fix is a small managed Postgres (Supabase's free tier is enough for
this workload) — a schema-compatible move since the tables are already
simple rows, not a redesign. Treat "am I hitting SQLite write contention"
as the signal to make that move, not something to pre-optimize for now.

## 9. Total cost summary

| Item | Monthly cost |
|---|---|
| Alpaca (data + news + execution) | $0 |
| Finnhub free tier | $0 |
| Claude Haiku 4.5 calls (core pipeline + extension agents) | ≈ $1–3 |
| Slack/Discord webhook | $0 |
| VM hosting (Oracle free tier) or small paid box | $0–6 |
| **Total** | **roughly $0–10/month** |
| *If scaled to multiple markets/workers:* managed Postgres (Supabase free tier) | $0 |
