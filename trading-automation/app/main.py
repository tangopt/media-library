import logging

from fastapi import FastAPI, HTTPException, Request

from app.brokers.registry import get_broker
from app.config import settings
from app.journal import log_trade
from app.models import AlertPayload
from app.risk import DailyLossGuard, position_size
from app.security import verify_secret

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("trading-webhook")

app = FastAPI(title="TradingView Automated Trading Webhook")
broker = get_broker(settings.broker_name, settings)
loss_guard = DailyLossGuard(settings.max_daily_loss_pct)


@app.get("/health")
def health():
    return {"status": "ok", "broker": settings.broker_name}


@app.get("/account")
def account():
    return broker.get_account()


@app.post("/webhook")
async def webhook(request: Request):
    raw = await request.json()
    try:
        payload = AlertPayload(**raw)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid alert payload: {exc}")

    if not verify_secret(payload.secret, settings.webhook_secret):
        logger.warning("Rejected webhook with invalid secret for symbol=%s", payload.symbol)
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    account_info = broker.get_account()
    equity = account_info["equity"]
    loss_guard.reset_if_new_day(equity)

    if payload.action == "close":
        result = broker.close_position(payload.symbol)
        log_trade(
            payload.symbol, "close", None, payload.price, None, None,
            payload.strategy, result.get("id"), result.get("status"),
        )
        return result

    if loss_guard.is_halted():
        logger.warning("Daily loss limit hit; rejecting new entry for %s", payload.symbol)
        raise HTTPException(status_code=423, detail="Daily loss limit reached; trading halted for today")

    if payload.stop_loss is None:
        raise HTTPException(status_code=422, detail="stop_loss is required to size and protect a new entry")

    qty = position_size(
        equity=equity,
        risk_per_trade_pct=settings.risk_per_trade_pct,
        entry_price=payload.price,
        stop_price=payload.stop_loss,
        max_position_pct=settings.max_position_pct,
    )
    if qty <= 0:
        logger.info("Computed qty=0 for %s; skipping order", payload.symbol)
        raise HTTPException(status_code=422, detail="Computed position size is 0; check risk settings and stop distance")

    take_profit = payload.take_profit or payload.price + (payload.price - payload.stop_loss) * 2

    result = broker.submit_bracket_order(
        symbol=payload.symbol,
        qty=qty,
        side=payload.action,
        stop_loss=payload.stop_loss,
        take_profit=take_profit,
    )
    log_trade(
        payload.symbol, payload.action, qty, payload.price, payload.stop_loss,
        take_profit, payload.strategy, result.get("id"), result.get("status"),
    )
    logger.info("Submitted %s order for %s qty=%s -> %s", payload.action, payload.symbol, qty, result)
    return result
