"""Scenario suite: simulation fills match the execution-plan fill oracle before haircut.

SPEC §18.1 Done-when: same trades → same fills before haircut. The oracle is
`plan_fill_price`; simulation must use it for entry/stop/T1/market exits.
"""

from __future__ import annotations

from datetime import date

from tests.fakes.t11 import CFG, D, journal


def _bar(day: date, o: str, h: str, low: str, c: str):
    j = journal()
    return j.Bar(date=day, open=D(o), high=D(h), low=D(low), close=D(c))


def _plan(**over: object):
    j = journal()
    fields = {
        "ticker": "SCEN",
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


def _assert_fill_matches_oracle(fill, oracle_kind: str, open_px, level) -> None:
    j = journal()
    expected = j.plan_fill_price(oracle_kind, open=open_px, level=level)
    assert fill.price == expected
    # Haircut on market and stop fills only (not T1 limit).
    if fill.kind == "t1":
        assert fill.price_haircut == expected
    else:
        side = "buy" if fill.kind == "entry" else "sell"
        assert fill.price_haircut == j.apply_haircut(expected, side=side, config=CFG)


def test_scenario_stop_out_fills_agree() -> None:
    j = journal()
    entry_bar = _bar(date(2026, 10, 1), "50.20", "50.80", "49.80", "50.40")
    stop_bar = _bar(date(2026, 10, 2), "47.50", "48.00", "46.00", "47.00")
    got = j.simulate(_plan(), [entry_bar, stop_bar], config=CFG)
    assert [f.kind for f in got.fills] == ["entry", "stop"]
    _assert_fill_matches_oracle(got.fills[0], "entry", entry_bar.open, D("50.00"))
    _assert_fill_matches_oracle(got.fills[1], "stop", stop_bar.open, D("48.00"))


def test_scenario_t1_then_trail_fills_agree() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "53.50", "55.00", "52.50", "54.50"),
        _bar(date(2026, 10, 3), "54.00", "54.20", "53.00", "48.50"),
        _bar(date(2026, 10, 4), "48.25", "48.50", "47.80", "48.00"),
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    assert [f.kind for f in got.fills] == ["entry", "t1", "trail"]
    # T1 after fill: entry 50, R=2, T1=54
    _assert_fill_matches_oracle(got.fills[0], "entry", bars[0].open, D("50.00"))
    _assert_fill_matches_oracle(got.fills[1], "t1", bars[1].open, D("54.00"))
    _assert_fill_matches_oracle(got.fills[2], "market", bars[3].open, D("0"))


def test_scenario_day3_market_fill_agrees() -> None:
    j = journal()
    bars = [
        _bar(date(2026, 10, 1), "50.00", "51.00", "49.50", "50.50"),
        _bar(date(2026, 10, 2), "50.60", "51.20", "50.20", "50.80"),
        _bar(date(2026, 10, 3), "50.70", "51.30", "50.30", "50.90"),
        _bar(date(2026, 10, 4), "50.80", "51.40", "50.40", "51.00"),
        _bar(date(2026, 10, 5), "51.10", "51.50", "50.80", "51.20"),
        _bar(date(2026, 10, 6), "51.00", "51.20", "48.00", "48.50"),
        _bar(date(2026, 10, 7), "48.30", "48.60", "47.90", "48.10"),
    ]
    got = j.simulate(_plan(), bars, config=CFG)
    day3 = next(f for f in got.fills if f.kind == "day3")
    _assert_fill_matches_oracle(day3, "market", bars[4].open, D("0"))


def test_scenario_qfai_levels_agree_with_oracle() -> None:
    """QFAI fixture levels through the same oracle path."""
    j = journal()
    plan = j.AlertPlan(
        ticker="QFAI",
        strategy="breakout.brk",
        buy_stop=D("126.32"),
        limit=D("129.28"),
        stop_loss=D("120.40"),
        shares=100,
        renewable=True,
        adr_pct=D("4.691688"),
    )
    bars = [
        _bar(date(2026, 9, 28), "126.32", "128.00", "125.00", "127.00"),
        _bar(date(2026, 9, 29), "137.00", "140.00", "136.00", "139.00"),
        _bar(date(2026, 9, 30), "125.00", "126.00", "124.00", "125.00"),
    ]
    got = j.simulate(plan, bars, config=CFG)
    _assert_fill_matches_oracle(got.fills[0], "entry", bars[0].open, D("126.32"))
    # T1 after fill = 138.16
    _assert_fill_matches_oracle(got.fills[1], "t1", bars[1].open, D("138.16"))
    # breakeven stop = entry 126.32
    _assert_fill_matches_oracle(got.fills[2], "stop", bars[2].open, D("126.32"))
