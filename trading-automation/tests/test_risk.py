from app.risk import DailyLossGuard, position_size


def test_position_size_basic():
    # $100 risk / $0.50 per-share risk = 200 shares
    qty = position_size(equity=10000, risk_per_trade_pct=1.0, entry_price=10.0, stop_price=9.5)
    assert qty == 200


def test_position_size_capped_by_max_position_pct():
    # Risk-based sizing would allow far more, but 5% notional cap = 50 shares
    qty = position_size(
        equity=10000, risk_per_trade_pct=10.0, entry_price=10.0, stop_price=9.9, max_position_pct=5.0
    )
    assert qty == 50


def test_position_size_zero_when_entry_equals_stop():
    assert position_size(equity=10000, risk_per_trade_pct=1.0, entry_price=10.0, stop_price=10.0) == 0


def test_position_size_zero_on_invalid_prices():
    assert position_size(equity=10000, risk_per_trade_pct=1.0, entry_price=0, stop_price=9.5) == 0


def test_daily_loss_guard_halts_after_limit():
    guard = DailyLossGuard(max_daily_loss_pct=2.0)
    guard.reset_if_new_day(equity=10000)
    guard.record_pnl(-250)
    assert guard.is_halted() is True


def test_daily_loss_guard_allows_within_limit():
    guard = DailyLossGuard(max_daily_loss_pct=2.0)
    guard.reset_if_new_day(equity=10000)
    guard.record_pnl(-100)
    assert guard.is_halted() is False


def test_daily_loss_guard_resets_on_new_day():
    guard = DailyLossGuard(max_daily_loss_pct=2.0)
    guard.reset_if_new_day(equity=10000)
    guard.record_pnl(-250)
    assert guard.is_halted() is True
    guard._day = None  # simulate a new day without waiting
    guard.reset_if_new_day(equity=9800)
    assert guard.is_halted() is False
