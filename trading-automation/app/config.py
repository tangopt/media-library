import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _bool_env(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    broker_name: str
    webhook_secret: str

    alpaca_api_key: str
    alpaca_secret_key: str
    alpaca_paper: bool

    risk_per_trade_pct: float
    max_daily_loss_pct: float
    max_position_pct: float

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            broker_name=os.getenv("BROKER", "alpaca"),
            webhook_secret=os.getenv("WEBHOOK_SECRET", ""),
            alpaca_api_key=os.getenv("ALPACA_API_KEY", ""),
            alpaca_secret_key=os.getenv("ALPACA_SECRET_KEY", ""),
            alpaca_paper=_bool_env("ALPACA_PAPER", "true"),
            risk_per_trade_pct=float(os.getenv("RISK_PER_TRADE_PCT", "1.0")),
            max_daily_loss_pct=float(os.getenv("MAX_DAILY_LOSS_PCT", "3.0")),
            max_position_pct=float(os.getenv("MAX_POSITION_PCT", "20.0")),
        )


settings = Settings.from_env()
