from typing import Optional

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
from alpaca.trading.requests import (
    MarketOrderRequest,
    StopLossRequest,
    TakeProfitRequest,
)

from .base import Broker


class AlpacaBroker(Broker):
    """Stocks broker backed by Alpaca. Defaults to paper trading; switch to
    live only by setting ALPACA_PAPER=false with a live-account API key."""

    def __init__(self, api_key: str, secret_key: str, paper: bool):
        if not api_key or not secret_key:
            raise ValueError("ALPACA_API_KEY and ALPACA_SECRET_KEY must be set")
        self.client = TradingClient(api_key, secret_key, paper=paper)

    @classmethod
    def from_config(cls, settings) -> "AlpacaBroker":
        return cls(
            api_key=settings.alpaca_api_key,
            secret_key=settings.alpaca_secret_key,
            paper=settings.alpaca_paper,
        )

    def get_account(self) -> dict:
        account = self.client.get_account()
        return {
            "equity": float(account.equity),
            "cash": float(account.cash),
            "buying_power": float(account.buying_power),
        }

    def get_position(self, symbol: str) -> Optional[dict]:
        try:
            position = self.client.get_open_position(symbol)
        except Exception:
            return None
        return {
            "symbol": position.symbol,
            "qty": float(position.qty),
            "avg_entry_price": float(position.avg_entry_price),
        }

    def submit_bracket_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        stop_loss: float,
        take_profit: float,
    ) -> dict:
        order_side = OrderSide.BUY if side == "buy" else OrderSide.SELL
        order_request = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            time_in_force=TimeInForce.DAY,
            order_class=OrderClass.BRACKET,
            take_profit=TakeProfitRequest(limit_price=round(take_profit, 2)),
            stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
        )
        order = self.client.submit_order(order_request)
        return {"id": str(order.id), "status": str(order.status)}

    def close_position(self, symbol: str) -> dict:
        self.client.close_position(symbol)
        return {"symbol": symbol, "status": "close_submitted"}
