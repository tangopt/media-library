# Paper trading go-live: step by step (December 2026)

Status on 1 Dec, 08:01 UTC: the latest code is deployed and the web app is up. IB Gateway was **not** installed
because the VM still has 1 GB RAM (the installer needs at least 3 GB). Work through the steps in order; each one
says how to check it worked.

Times: the engine trades 06:45–11:35 New York time = **11:45–16:35 UK**. Pre-market scanning starts 07:00 ET = 12:00 UK.

---

## Step 1 — Resize the VM to e2-medium (4 GB)

Google Cloud console → **Compute Engine → VM instances** → click the VM.

1. Click **Stop** and wait until the status is *Stopped* (about 1 minute).
2. Click **Edit**.
3. Under **Machine configuration**, choose series **E2**, machine type **e2-medium (2 vCPU, 4 GB memory)**.
4. Click **Save**, then **Start / Resume**.

Do this outside 11:40–16:40 UK. The disk, the external IP (if static), the app and the data stay as they are.

**Check:** open an SSH window on the VM and run `free -h`. *Mem total* should be about 3.8 Gi.

---

## Step 2 — Set up the GitHub Actions runner on the VM

GitHub Actions minutes are at $0 budget, so deploys and research jobs should run on the VM itself.

1. GitHub → repository **tangopt/tradingSwarm** → **Settings → Actions → Runners → New self-hosted runner**.
2. Choose **Linux**, **x64**. In the "Configure" box, copy **only the token** that follows `--token`
   (a long string). Do not run the commands GitHub shows; the script below does it. The token expires in 1 hour.
3. In the VM's SSH window run (paste the token in place of `<TOKEN>`):
   ```
   sudo bash /opt/tradingswarm/deploy/runner_setup.sh <TOKEN>
   ```
   It ends with *"Runner 'tradingswarm-vm' installed and started."*
4. GitHub → **Settings → Secrets and variables → Actions → Variables** tab → **New repository variable**:
   - Name: `RUNNER_LABEL`
   - Value: `tradingswarm-vm`

**Check:** Settings → Actions → Runners shows **tradingswarm-vm** as *Idle* (green).

To go back to GitHub-hosted machines later, delete the `RUNNER_LABEL` variable.

---

## Step 3 — IBKR: market data for the paper account

In IBKR **Client Portal** (log in to your *live* user, not the paper one):

1. **Settings → Account Settings → Paper Trading Account**: confirm *Share real-time market data with paper account*
   is **Yes** (it takes up to 24 h to apply after changing it).
2. **Settings → User Settings → Market Data Subscriptions → Configure**: subscribe as **Non-Professional** to
   - NYSE (Network A/CTA)
   - AMEX and regional exchanges (Network B)
   - NASDAQ (Network C/UTP)

   About $1.50 each per month (waived above a commission threshold). Accept the subscriber agreements.

Rule from now on: **don't log in to the live IBKR account between 12:00 and 16:30 UK** on trading days; the paper
account loses its shared market data while the live user is logged in elsewhere.

**Check:** Market Data Subscriptions lists the three networks as active.

---

## Step 4 — Add the credentials to the VM

Never paste these into chat, email or GitHub. Only into the file on the VM.

1. In the VM's SSH window:
   ```
   sudo nano /opt/tradingswarm/.env
   ```
2. Add these lines at the end (put the value in double quotes if it contains a space or `#`):
   ```
   IBKR_PAPER_USER=your-paper-username
   IBKR_PAPER_PASSWORD=your-paper-password
   ANTHROPIC_API_KEY=your-anthropic-key
   ```
   Optional:
   ```
   SLACK_WEBHOOK_URL=...       # or DISCORD_WEBHOOK_URL=...  (trade / halt / disconnect alerts)
   FINNHUB_API_KEY=...         # better float data
   ```
   The paper username is the one IBKR created for the paper account (often your live username with a suffix),
   not your live login.
3. Save: **Ctrl+O**, **Enter**, then **Ctrl+X**.

**Check:** after Step 5, the dashboard's **Systems & APIs → Configuration** shows each key as *set* (values are
never shown).

---

## Step 5 — Deploy again (installs IB Gateway)

1. GitHub → **Actions → Deploy to VM → Run workflow** (branch `main`) → **Run workflow**.
2. Wait for the green tick (2–5 minutes). Don't run it between 11:40 and 16:40 UK.
   (It also won't restart the engine in that window, by design.)
3. Open the run → job **deploy** and check:
   - *Runner* (in the "Set up job" step) says **tradingswarm-vm**, not a GitHub-hosted machine.
   - The log has an `ibgateway_install` line saying it **installed** IB Gateway and IBC (not *skipped*).
   - The last lines say **DEPLOY OK**.

If it says *skipped* again, the resize in Step 1 didn't take; re-check `free -h`.
Or just tell Claude "steps 1–4 done" and it will run and check the deploy for you.

---

## Step 6 — Switch on (before 12:00 UK on a trading day)

Open the command center → log in → **Trade** tab → **Command & control** panel.

1. Flip **1 · IB Gateway** on. Wait until its lamp is green. The first login of the week may send an approval
   request to **IBKR Mobile** on your phone — approve it.
2. Flip **2 · Engine** on. Its lamp goes green within a few seconds.
3. Check the lamps at the top:
   - **Paper account**: shows your `DU…` account id, equity and cash. If it ever says **NOT PAPER**, orders are
     blocked automatically; stop and investigate.
   - **Gateway**, **Engine**, **Market data**: green.
   - **Entries**: *open*.

Leave both on all week. The engine sleeps outside 11:45–16:35 UK and wakes by itself. After a VM reboot both stay
off until you switch them on again.

---

## Step 7 — First session checklist (watch the first morning)

Tick these off during the first trading session; none could be tested before live data.

- [ ] The gateway logs in by itself (Gateway lamp green, no repeated reconnects in the **Log** panel).
- [ ] The Paper account lamp shows the `DU…` account and "paper".
- [ ] 12:00–14:30 UK: the scanners list pre-market gainers, relative volume isn't zero, and the tape shows prints.
- [ ] The engine **Log** shows a "volume check" ratio of about 1 per watched stock.
- [ ] A pre-market order is accepted and its fill appears in **Orders**.
- [ ] News headlines appear with a Claude grade.
- [ ] Position sizes are about 25% of $2,500 (≈ $625), not of the paper account's full balance.
- [ ] If you set a webhook: a notification arrives on the first closed trade.

If something fails, the **Troubleshooting** section of `docs/TRADING_RUNBOOK.md` in the repo covers the common
cases, or send Claude a screenshot of the Command & control panel.

---

## Every trading day after that

- Nothing to do unless you want to: both levers stay on.
- Levers you may use: **Halt day** (no new entries today), **Flatten all** (close everything now), Aggression,
  Max position, Equity floor, Regime gate.
- In the evening: **Journal** tab → add a note, tags and a 1–5 rating to each trade.

## December vs January

December is a **trial run**: fix anything that breaks, nothing counts. The test that decides whether the strategy
works (at least 60 trades and profit factor ≥ 1.2 on strict fills) counts trades from **4 January 2027**
(parameter `gate_from`). The **Strict PF (gate)** gauge tracks it.
