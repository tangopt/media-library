from dataclasses import dataclass
from datetime import date
from typing import Optional


def position_size(
    equity: float,
    risk_per_trade_pct: float,
    entry_price: float,
    stop_price: float,
    max_position_pct: float = 20.0,
) -> int:
    """Share quantity such that a stop-out risks about risk_per_trade_pct of
    equity, capped so a single position never exceeds max_position_pct of
    equity in notional terms."""
    if entry_price <= 0 or stop_price <= 0 or entry_price == stop_price:
        return 0

    risk_amount = equity * (risk_per_trade_pct / 100.0)
    per_share_risk = abs(entry_price - stop_price)
    qty_by_risk = risk_amount / per_share_risk

    max_notional = equity * (max_position_pct / 100.0)
    qty_by_cap = max_notional / entry_price

    return max(int(min(qty_by_risk, qty_by_cap)), 0)


@dataclass
class DailyLossGuard:
    """Halts new entries once realized losses for the day reach
    max_daily_loss_pct of that day's starting equity -- a mechanical
    stand-in for "stop trading for the day after a bad loss"."""

    max_daily_loss_pct: float
    _day: Optional[date] = None
    _starting_equity: Optional[float] = None
    _realized_pnl: float = 0.0

    def reset_if_new_day(self, equity: float) -> None:
        today = date.today()
        if self._day != today:
            self._day = today
            self._starting_equity = equity
            self._realized_pnl = 0.0

    def record_pnl(self, pnl: float) -> None:
        self._realized_pnl += pnl

    def is_halted(self) -> bool:
        if not self._starting_equity:
            return False
        loss_pct = -self._realized_pnl / self._starting_equity * 100
        return loss_pct >= self.max_daily_loss_pct
