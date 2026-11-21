"""Weekly digest stats and TradingView / CSV export (SPEC §18.2–§18.4, §15, §27)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from tests.fakes.t11 import CFG, D, journal


@dataclass(frozen=True)
class _Trade:
    r_raw: Decimal
    r_haircut: Decimal
    reached_t1: bool
    reached_t2: bool
    filled: bool


def test_expectancy_is_mean_of_r() -> None:
    j = journal()
    # (1 + (−1) + 2) / 3 = 2/3
    assert j.expectancy([D("1"), D("-1"), D("2")]) == D("2") / D("3")
    assert j.expectancy([]) == D("0")


def test_digest_bucket_stats_hand_computed() -> None:
    """4 alerts, 3 fills: R haircut +1, +2, −1; two reached T1; one T2.

    trigger_rate = 3/4 = 0.75
    win_rate = 2/3
    avg_win = (1+2)/2 = 1.5; avg_loss = −1
    expectancy = (1+2−1)/3 = 2/3
    pct_t1 = 2/3; pct_t2 = 1/3
    """
    j = journal()
    trades = [
        _Trade(D("1.1"), D("1"), True, False, True),
        _Trade(D("2.1"), D("2"), True, True, True),
        _Trade(D("-0.9"), D("-1"), False, False, True),
        _Trade(D("0"), D("0"), False, False, False),
    ]
    got = j.digest_bucket_stats(trades)
    assert got.alerts == 4
    assert got.fills == 3
    assert got.trigger_rate == D("3") / D("4")
    assert got.win_rate == D("2") / D("3")
    assert got.avg_win_r == D("1.5")
    assert got.avg_loss_r == D("-1")
    assert got.expectancy == D("2") / D("3")
    assert got.pct_t1 == D("2") / D("3")
    assert got.pct_t2 == D("1") / D("3")


def test_tradingview_watchlist_sections_and_leaders_filter() -> None:
    j = journal()
    assert int(CFG["weekly_export"]["leaders_min_rs_rank"]) == 90
    text = j.tradingview_watchlist(
        focus=["QNEG", "QFAI"],
        forming=["QLSE"],
        longs=["QBRK"],
        movers=["QHOT"],
        leaders=[("LEAD1", 95), ("LEAD2", 89), ("LEAD3", 90)],
        config=CFG,
    )
    assert "### FOCUS" in text
    assert "### FORMING" in text
    assert "### LONGS" in text
    assert "### MOVERS" in text
    assert "### LEADERS" in text
    # Order: FOCUS before FORMING before LONGS before MOVERS before LEADERS
    idx = [text.index(f"### {s}") for s in ("FOCUS", "FORMING", "LONGS", "MOVERS", "LEADERS")]
    assert idx == sorted(idx)
    assert "QNEG" in text and "QFAI" in text
    assert "LEAD1" in text and "LEAD3" in text
    assert "LEAD2" not in text  # rs 89 < 90


def test_events_csv_has_required_columns() -> None:
    j = journal()
    rows = [
        {
            "event_id": "e1",
            "ts": "2026-09-28T20:00:00+00:00",
            "actor": "SYSTEM",
            "type": "SIGNAL",
            "ticker": "QBRK",
            "strategy": "breakout.brk",
            "approval_id": None,
        }
    ]
    csv = j.events_csv(rows)
    header = csv.splitlines()[0]
    for col in ("event_id", "ts", "actor", "type", "ticker", "strategy", "approval_id"):
        assert col in header
    assert "QBRK" in csv


def test_trades_csv_has_required_columns() -> None:
    j = journal()
    rows = [
        {
            "ticker": "QBRK",
            "strategy": "breakout.brk",
            "entry_session": date(2026, 9, 28),
            "exit_session": date(2026, 9, 29),
            "r_raw": D("-1.2"),
            "r_haircut": D("-1.24"),
            "exit_reason": "stop",
        }
    ]
    csv = j.trades_csv(rows)
    header = csv.splitlines()[0]
    for col in (
        "ticker",
        "strategy",
        "entry_session",
        "exit_session",
        "r_raw",
        "r_haircut",
        "exit_reason",
    ):
        assert col in header
    assert "QBRK" in csv
