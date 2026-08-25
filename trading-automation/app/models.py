from typing import Literal, Optional

from pydantic import BaseModel


class AlertPayload(BaseModel):
    """Shape of the JSON body TradingView posts to /webhook. Produced by the
    alert_message strings in pinescript/ross_cameron_momentum.pine."""

    secret: str
    action: Literal["buy", "sell", "close"]
    symbol: str
    price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    strategy: Optional[str] = None
