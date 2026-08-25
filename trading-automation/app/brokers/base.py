from abc import ABC, abstractmethod
from typing import Optional


class Broker(ABC):
    """Interface every broker/exchange integration must implement. The
    webhook handler in app/main.py only talks to this interface, so adding
    a new market (crypto, forex, ...) means writing one new class here and
    registering it in registry.py -- nothing else changes."""

    @classmethod
    @abstractmethod
    def from_config(cls, settings) -> "Broker":
        """Build an instance from the app's Settings object."""

    @abstractmethod
    def get_account(self) -> dict:
        """Return at least {'equity': float, 'cash': float, 'buying_power': float}."""

    @abstractmethod
    def get_position(self, symbol: str) -> Optional[dict]:
        """Return the open position for symbol, or None if flat."""

    @abstractmethod
    def submit_bracket_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        stop_loss: float,
        take_profit: float,
    ) -> dict:
        """Submit an entry order with an attached stop-loss and take-profit.
        Return at least {'id': str, 'status': str}."""

    @abstractmethod
    def close_position(self, symbol: str) -> dict:
        """Flatten any open position in symbol. Return at least {'status': str}."""
