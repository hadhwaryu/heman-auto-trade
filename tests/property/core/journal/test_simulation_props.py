"""Property tests for journal money math (SPEC §18.1, §20)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from tests.fakes.t11 import CFG, D, journal

money = st.decimals(
    min_value=D("1"),
    max_value=D("500"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)


@given(price=money)
@settings(max_examples=50)
def test_haircut_buy_raises_sell_lowers(price: Decimal) -> None:
    j = journal()
    bought = j.apply_haircut(price, side="buy", config=CFG)
    sold = j.apply_haircut(price, side="sell", config=CFG)
    assert bought >= price
    assert sold <= price
    assert isinstance(bought, Decimal) and isinstance(sold, Decimal)


@given(
    open_px=money,
    level=money,
)
@settings(max_examples=40)
def test_plan_fill_entry_is_max_stop_is_min(open_px: Decimal, level: Decimal) -> None:
    j = journal()
    assert j.plan_fill_price("entry", open=open_px, level=level) == max(open_px, level)
    assert j.plan_fill_price("t1", open=open_px, level=level) == max(open_px, level)
    assert j.plan_fill_price("stop", open=open_px, level=level) == min(open_px, level)
    assert j.plan_fill_price("market", open=open_px, level=level) == open_px


@given(data=st.data())
@settings(max_examples=30)
def test_simulate_r_none_iff_unfilled(data) -> None:
    j = journal()
    buy = data.draw(st.decimals(min_value=D("20"), max_value=D("80"), places=2,
                                allow_nan=False, allow_infinity=False))
    stop = buy - D("2.00")
    limit = buy + D("1.00")
    # Bar that cannot trigger (high < buy_stop)
    high = buy - D("0.50")
    bar = j.Bar(
        date=date(2026, 10, 1),
        open=high - D("0.20"),
        high=high,
        low=high - D("1.00"),
        close=high - D("0.10"),
    )
    plan = j.AlertPlan(
        ticker="P",
        strategy="breakout.brk",
        buy_stop=buy,
        limit=limit,
        stop_loss=stop,
        shares=10,
        renewable=False,
        adr_pct=D("5"),
    )
    got = j.simulate(plan, [bar], config=CFG)
    assert got.filled is False
    assert got.r_raw is None and got.r_haircut is None


@given(rs=st.lists(st.decimals(min_value=D("-5"), max_value=D("5"), places=4,
                               allow_nan=False, allow_infinity=False), min_size=1, max_size=40))
@settings(max_examples=40)
def test_expectancy_equals_sum_over_n(rs: list[Decimal]) -> None:
    j = journal()
    assert j.expectancy(rs) == sum(rs, D("0")) / D(len(rs))
