import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).resolve().parent.parent / "trades.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            symbol TEXT NOT NULL,
            action TEXT NOT NULL,
            qty REAL,
            price REAL,
            stop_loss REAL,
            take_profit REAL,
            strategy TEXT,
            order_id TEXT,
            status TEXT
        )
        """
    )
    return conn


def log_trade(
    symbol: str,
    action: str,
    qty: Optional[float],
    price: float,
    stop_loss: Optional[float],
    take_profit: Optional[float],
    strategy: Optional[str],
    order_id: Optional[str],
    status: Optional[str],
) -> None:
    conn = _connect()
    with conn:
        conn.execute(
            """
            INSERT INTO trades
                (timestamp, symbol, action, qty, price, stop_loss, take_profit, strategy, order_id, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                symbol,
                action,
                qty,
                price,
                stop_loss,
                take_profit,
                strategy,
                order_id,
                status,
            ),
        )
    conn.close()
