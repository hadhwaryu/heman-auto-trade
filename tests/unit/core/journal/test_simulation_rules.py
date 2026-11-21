"""Simulation rules from SPEC §18.1 (entry window, worst-case, day-3, trail, EP)."""

from __future__ import annotations

from datetime import date

from tests.fakes.t11 import CFG, D, journal


def _bar(day: date, o: str, h: str, low: str, c: str):
    j = journal()
    return j.Bar(date=day, open=D(o), high=D(h), low=D(low), close=D(c))


def _plan(**over: object):
    j = journal()
    fields = {
        "ticker": "TEST",
        "strategy": "breakout.brk",
        "buy_stop": D("50.00"),
        "limit": D("51.00"),
        "stop_loss": D("48.00"),
        "shares": 100,
        "renewable": True,
        "adr_pct": D("5.0"),
        "trail_ema": D("49.00"),
        "t2": D("60.00"),
    }
    fields.update(over)
    return j.AlertPlan(**fields)


def test_entry_fill_is_max_open_and_buy_stop_when_triggered() -> None:
    # Open below stop, high reaches buy_stop → fill at buy_stop.
    j = journal()
    bars = [_bar(date(2026, 10, 1), "49.50", "50.50", "49.00", "50.20")]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.entry_price == D("50.00")


def test_entry_at_open_when_open_above_buy_stop_and_at_or_under_limit() -> None:
    j = journal()
    bars = [_bar(date(2026, 10, 1), "50.40", "50.80", "50.10", "50.50")]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.entry_price == D("50.40")


def test_no_entry_when_open_gaps_above_limit() -> None:
    # Non-renewable: one eligible session. Open > limit → no fill, expired.
    j = journal()
    bars = [_bar(date(2026, 10, 1), "51.50", "52.00", "51.20", "51.80")]
    got = j.simulate(_plan(renewable=False), bars, config=CFG)
    assert got.filled is False
    assert got.expired is True
    assert got.r_raw is None


def test_no_entry_when_high_never_reaches_buy_stop() -> None:
    j = journal()
    bars = [_bar(date(2026, 10, 1), "49.00", "49.90", "48.50", "49.50")]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.filled is False


def test_renewable_gets_one_plus_renew_max_sessions() -> None:
    # renew_max_sessions = 3 → 4 eligible sessions. Miss first three, fill on 4th.
    assert int(CFG["execution"]["renew_max_sessions"]) == 3
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "49.00", "49.50", "48.50", "49.20"),
        _bar(date(2026, 10, 2), "49.10", "49.60", "48.60", "49.30"),
        _bar(date(2026, 10, 3), "49.20", "49.70", "48.70", "49.40"),
        _bar(date(2026, 10, 4), "50.00", "50.50", "49.80", "50.20"),
    ]
    got = j.simulate(_plan(renewable=True), bars, config=CFG)
    assert got.filled is True
    assert got.entry_session == date(2026, 10, 4)


def test_renewable_expires_after_window_without_fill() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, d), "49.00", "49.50", "48.50", "49.20")
        for d in range(1, 6)
    ]
    got = j.simulate(_plan(renewable=True), bars, config=CFG)
    assert got.filled is False
    assert got.expired is True


def test_non_renewable_ep_gets_one_session_only() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "49.00", "49.50", "48.50", "49.20"),
        _bar(date(2026, 10, 2), "50.00", "50.50", "49.80", "50.20"),
    ]
    got = j.simulate(_plan(renewable=False, strategy="catalyst.ep2"), bars, config=CFG)
    assert got.filled is False
    assert got.expired is True


def test_worst_case_same_bar_stop_before_t1() -> None:
    """One bar touches stop and T1 → stop first (worst case).

    Entry prior day at 50.00. R_real = 2.00. T1 = 50 + 4 = 54.00.
    Next bar: O=53 H=55 L=47 C=52 → both T1 and stop reachable.
    Worst case: full stop at min(53, 48) = 48, no T1.
    """
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "53.00", "55.00", "47.00", "52.00"),
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.reached_t1 is False
    assert got.exit_reason == "stop"
    assert got.fills[-1].kind == "stop"
    assert got.fills[-1].price == D("48.00")  # min(open 53, stop 48) wait: stop is 48
    # stop_loss is 48.00; min(53, 48) = 48


def test_worst_case_entry_and_stop_same_bar() -> None:
    """Entry and stop on the same bar → stop out (worst case).

    O=50.00 (= buy_stop), L=47.00 <= stop 48 → enter at 50, stop at min(50, 48)=48.
    """
    j = journal()
    bars = [_bar(date(2026, 10, 1), "50.00", "50.50", "47.00", "47.50")]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.exit_reason == "stop"
    assert [f.kind for f in got.fills] == ["entry", "stop"]
    assert got.fills[1].price == D("48.00")


def test_entry_day_t1_when_high_reaches_target() -> None:
    """SPEC §18.1 / §12.3: resting T1 can fill on the entry session.

    Entry 50, stop 48, R_real=2, T1=54. Entry bar O=50 H=55 L=49.50 C=54.50
    → fill entry at 50, then half at max(50, 54)=54 (stop not touched).
    """
    j = journal()
    bars = [_bar(date(2026, 10, 1), "50.00", "55.00", "49.50", "54.50")]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.reached_t1 is True
    assert got.half_sold is True
    assert [f.kind for f in got.fills] == ["entry", "t1"]
    assert got.fills[1].price == D("54.00")
    assert got.fills[1].qty == 50


def test_entry_day_t1_then_trail_on_same_close() -> None:
    """§13 trail: after half sold, close < trail EMA queues next-open exit.

    Entry+T1 same bar; close 48.50 < trail 49 → trail fills next open 48.40.
    """
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "55.00", "49.50", "48.50"),
        _bar(date(2026, 10, 2), "48.40", "48.80", "48.00", "48.20"),
    ]
    got = j.simulate(_plan(trail_ema=D("49.00")), bars, config=CFG)
    assert got.reached_t1 is True
    assert got.exit_reason == "t1_and_trail"
    assert [f.kind for f in got.fills] == ["entry", "t1", "trail"]
    trail = got.fills[-1]
    assert trail.session == date(2026, 10, 2)
    assert trail.price == D("48.40")


def test_stop_on_gap_down_fills_at_open() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "46.00", "47.00", "45.00", "46.50"),
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.fills[-1].price == D("46.00")  # min(open, stop) = open


def test_t1_half_then_breakeven_from_next_bar() -> None:
    """T1 fills; breakeven only on later bars.

    Entry 50. R=2. T1=54. T1 bar low 47 would stop at 48 if BE not yet on —
    but BE starts the bar AFTER T1, so on the T1 bar the stop stays 48 and
    worst-case would stop first. Use a T1 bar that does not touch the stop.
    """
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        # T1 touch, low above stop
        _bar(date(2026, 10, 2), "53.00", "55.00", "52.00", "54.50"),
        # After BE (50.00): gap through BE
        _bar(date(2026, 10, 3), "49.00", "49.50", "48.50", "49.20"),
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.reached_t1 is True
    assert got.half_sold is True
    assert got.exit_reason == "t1_and_stop"
    stop_fill = next(f for f in got.fills if f.kind == "stop")
    assert stop_fill.qty == 50
    assert stop_fill.price == D("49.00")  # min(49, BE 50)


def test_day3_sell_half_fills_at_next_open() -> None:
    """sell_half_close_number=3 closes AFTER entry; fill at the following open.

    Entry Oct 1. After-entry closes: Oct 2 (#1), Oct 3 (#2), Oct 4 (#3 > entry).
    Signal on Oct 4 close; market half at Oct 5 open = 51.00.
    """
    assert int(CFG["positions"]["sell_half_close_number"]) == 3
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),  # entry
        _bar(date(2026, 10, 2), "50.60", "51.20", "50.20", "50.80"),  # close 1
        _bar(date(2026, 10, 3), "50.70", "51.30", "50.30", "50.90"),  # close 2
        _bar(date(2026, 10, 4), "50.80", "51.40", "50.40", "51.00"),  # close 3 > 50
        _bar(date(2026, 10, 5), "51.00", "51.50", "50.70", "51.20"),  # day3 fill
        # then trail: close < trail_ema 49 → but first need half sold path
        _bar(date(2026, 10, 6), "50.90", "51.10", "48.50", "48.80"),  # close < EMA
        _bar(date(2026, 10, 7), "48.70", "49.00", "48.00", "48.50"),  # trail fill open
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    assert got.half_sold is True
    day3 = [f for f in got.fills if f.kind == "day3"]
    assert len(day3) == 1
    assert day3[0].session == date(2026, 10, 5)
    assert day3[0].price == D("51.00")
    assert day3[0].qty == 50


def test_trail_exit_fills_at_next_open_after_half_sold() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "53.00", "55.00", "52.00", "54.50"),  # T1
        _bar(date(2026, 10, 3), "54.00", "54.50", "53.50", "48.50"),  # close < trail 49
        _bar(date(2026, 10, 4), "48.40", "48.80", "48.00", "48.20"),  # trail fill
    ]
    got = j.simulate(_plan(trail_ema=D("49.00")), bars, config=CFG)
    assert got.exit_reason == "t1_and_trail"
    trail = next(f for f in got.fills if f.kind == "trail")
    assert trail.session == date(2026, 10, 4)
    assert trail.price == D("48.40")


def test_exit_before_earnings_fills_at_next_open() -> None:
    """sessions_to_earnings counts sessions from entry; within 2 → exit.

    Entry Oct 1 with sessions_to_earnings=2 → earnings within window on entry
    night evaluation uses remaining sessions. Signal when remaining <=
    exit_before_earnings_sessions (2) and half not sold (or stop < BE).
    Fill at next open.
    """
    assert int(CFG["positions"]["exit_before_earnings_sessions"]) == 2
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "50.60", "51.00", "50.20", "50.70"),  # exit fill
    ]
    got = j.simulate(_plan(sessions_to_earnings=2), bars, config=CFG)
    assert got.exit_reason == "exit_earnings"
    assert got.fills[-1].kind == "exit_earnings"
    assert got.fills[-1].price == D("50.60")


def test_plan_fill_price_oracle_matches_spec() -> None:
    j = journal()
    assert j.plan_fill_price("entry", open=D("49"), level=D("50")) == D("50")
    assert j.plan_fill_price("entry", open=D("51"), level=D("50")) == D("51")
    assert j.plan_fill_price("t1", open=D("53"), level=D("54")) == D("54")
    assert j.plan_fill_price("stop", open=D("47"), level=D("48")) == D("47")
    assert j.plan_fill_price("stop", open=D("49"), level=D("48")) == D("48")
    assert j.plan_fill_price("market", open=D("51"), level=D("0")) == D("51")


def test_reached_t2_when_high_touches_t2() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "53.00", "61.00", "52.00", "54.50"),  # T1 + T2
        _bar(date(2026, 10, 3), "54.00", "54.50", "53.50", "48.50"),
        _bar(date(2026, 10, 4), "48.40", "48.80", "48.00", "48.20"),
    ]
    got = j.simulate(_plan(t2=D("60.00"), trail_ema=D("49.00")), bars, config=CFG)
    assert got.reached_t1 is True
    assert got.reached_t2 is True
