from typing import Dict, Type

from .alpaca_broker import AlpacaBroker
from .base import Broker

# Add new markets/brokers by implementing Broker (see base.py) and
# registering the class here under a short lowercase name, e.g.:
#   from .binance_broker import BinanceBroker
#   _BROKERS["binance"] = BinanceBroker
_BROKERS: Dict[str, Type[Broker]] = {
    "alpaca": AlpacaBroker,
}


def get_broker(name: str, settings) -> Broker:
    try:
        broker_cls = _BROKERS[name.lower()]
    except KeyError as exc:
        raise ValueError(
            f"Unknown broker '{name}'. Available: {sorted(_BROKERS)}. "
            "Add a new implementation in app/brokers/ and register it in "
            "app/brokers/registry.py."
        ) from exc
    return broker_cls.from_config(settings)
