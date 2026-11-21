"""SPEC §3 / §12.4–§12.5: preopen renewals and expiries at 09:25 ET by the broker clock.

expire_approvals(approvals, clock, ...) uses Clock.now() — preopen wires Alpaca's
/v2/clock (BrokerClock), not the system wall clock.

Done-when: preopen expires at 09:25 ET by the broker clock.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from scanner.app.config import load_config
from scanner.app.preopen import (
    BrokerClock,
    StoredApproval,
    expire_stored_approvals,
    load_approvals,
    run_preopen,
    save_approvals,
)
from scanner.core.execution import create_approval
from tests.fakes.t7 import NextSessionCalendar

CAL = NextSessionCalendar(
    {
        date(2026, 10, 9): date(2026, 10, 12),
    }
)
AT_0925 = datetime(2026, 10, 12, 13, 25, tzinfo=UTC)
AT_0924 = datetime(2026, 10, 12, 13, 24, tzinfo=UTC)


class _FakeBroker:
    def __init__(self, stamp: datetime) -> None:
        self._stamp = stamp
        self.clock_calls = 0

    def clock(self) -> datetime:
        self.clock_calls += 1
        return self._stamp


def _pending_entry() -> StoredApproval:
    cfg = load_config()
    core = create_approval(
        approval_id="A-1",
        kind="entry",
        created_on=date(2026, 10, 9),
        calendar=CAL,
        config=cfg,
    )
    return StoredApproval(
        approval_id=core.approval_id,
        state=core.state,
        kind=core.kind or "entry",
        expires_at=core.expires_at,
        strategy="breakout.brk",
        buy_stop=Decimal("52.50"),
        limit=Decimal("53.00"),
        stop_loss=Decimal("47.50"),
        renew_count=0,
        filled=False,
    )


def test_broker_clock_reads_alpaca_clock() -> None:
    broker = _FakeBroker(AT_0925)
    clock = BrokerClock(broker)
    assert clock.now() == AT_0925
    assert broker.clock_calls == 1


def test_expire_at_0925_uses_broker_clock_not_system(tmp_path: Path) -> None:
    path = tmp_path / "approvals.json"
    save_approvals(path, [_pending_entry()])
    broker = _FakeBroker(AT_0925)
    notices = expire_stored_approvals(path, BrokerClock(broker))
    assert broker.clock_calls >= 1
    loaded = load_approvals(path)
    assert loaded[0].state == "EXPIRED"
    assert notices == ["⌛ EXPIRED A-1"]


def test_one_minute_before_0925_stays_pending(tmp_path: Path) -> None:
    path = tmp_path / "approvals.json"
    save_approvals(path, [_pending_entry()])
    expire_stored_approvals(path, BrokerClock(_FakeBroker(AT_0924)))
    assert load_approvals(path)[0].state == "PENDING"


def test_run_preopen_skips_non_session_without_touching_broker(tmp_path: Path) -> None:
    # Saturday — holiday/weekend guard.
    class _Cal:
        def is_session(self, d: date) -> bool:
            return False

    broker = _FakeBroker(AT_0925)
    result = run_preopen(
        state_root=tmp_path,
        broker=broker,
        calendar=_Cal(),
        config=load_config(),
        now_utc=datetime(2026, 3, 14, 13, 0, tzinfo=UTC),
        force=False,
    )
    assert result.skipped_reason == "not_a_session"
    assert broker.clock_calls == 0


def test_run_preopen_force_bypasses_schedule_guard(tmp_path: Path) -> None:
    path = tmp_path / "approvals" / "pending.json"
    path.parent.mkdir(parents=True)
    save_approvals(path, [_pending_entry()])

    class _Cal:
        def is_session(self, d: date) -> bool:
            return True

    broker = _FakeBroker(AT_0925)
    result = run_preopen(
        state_root=tmp_path,
        broker=broker,
        calendar=_Cal(),
        config=load_config(),
        now_utc=datetime(2026, 3, 9, 12, 0, tzinfo=UTC),  # outside preopen windows
        force=True,
        approvals_path=path,
    )
    assert result.skipped_reason is None
    assert result.expired == 1
    assert load_approvals(path)[0].state == "EXPIRED"
