"""§11.1 properties. Prices are ≥ $1, the range the spec's $0.01 rule covers.

Up kinds ceiling to risk.price_tick. Limit floors. An on-tick price is
unchanged. round_levels either satisfies
stop_loss < buy_stop ≤ limit and buy_stop − stop_loss ≥ tick, or it is
INVALID LEVELS. Directions match round_price.
"""

from __future__ import annotations

from decimal import Decimal

from hypothesis import assume, given
from hypothesis import strategies as st

from tests.fakes.t7 import CFG, risk, tick

_MONEY = {"allow_nan": False, "allow_infinity": False}
_UP = ("buy_stop", "stop_loss", "t1", "breakeven")


def _price(places: int = 4) -> st.SearchStrategy[Decimal]:
    return st.decimals(
        min_value=Decimal("1"),
        max_value=Decimal("500"),
        places=places,
        **_MONEY,
    )


def _on_grid(price: Decimal, step: Decimal) -> bool:
    return price == price.quantize(step)


@given(price=_price(), kind=st.sampled_from(_UP))
def test_up_rounding_is_a_ceiling_to_the_tick(price: Decimal, kind: str) -> None:
    step = tick()
    got = risk().round_price(price, kind=kind, config=CFG)
    assert isinstance(got, Decimal)
    assert _on_grid(got, step)
    assert Decimal(0) <= got - price < step


@given(price=_price())
def test_limit_rounding_is_a_floor_to_the_tick(price: Decimal) -> None:
    step = tick()
    got = risk().round_price(price, kind="limit", config=CFG)
    assert isinstance(got, Decimal)
    assert _on_grid(got, step)
    assert Decimal(0) <= price - got < step


@given(price=_price(places=2), kind=st.sampled_from((*_UP, "limit")))
def test_on_cent_prices_do_not_move(price: Decimal, kind: str) -> None:
    got = risk().round_price(price, kind=kind, config=CFG)
    assert got == price


@given(lo=_price(), hi=_price(), kind=st.sampled_from((*_UP, "limit")))
def test_rounding_is_monotonic(lo: Decimal, hi: Decimal, kind: str) -> None:
    assume(lo <= hi)
    core = risk()
    low = core.round_price(lo, kind=kind, config=CFG)
    high = core.round_price(hi, kind=kind, config=CFG)
    assert low <= high


@given(
    pivot=_price(places=3),
    stop=_price(places=3),
    adr=st.decimals(min_value=Decimal("0"), max_value=Decimal("30"), places=2, **_MONEY),
    t1=_price(places=3),
)
def test_rounded_levels_match_directions_and_the_order_rule(
    pivot: Decimal,
    stop: Decimal,
    adr: Decimal,
    t1: Decimal,
) -> None:
    core = risk()
    step = tick()
    mult = Decimal(str(CFG["risk"]["limit_adr_mult"]))
    raw_limit = pivot * (1 + mult * adr / Decimal(100))
    got = core.round_levels(pivot=pivot, stop_loss=stop, adr_pct=adr, t1=t1, config=CFG)
    assert got.buy_stop == core.round_price(pivot, kind="buy_stop", config=CFG)
    assert got.stop_loss == core.round_price(stop, kind="stop_loss", config=CFG)
    assert got.limit == core.round_price(raw_limit, kind="limit", config=CFG)
    assert got.t1 == core.round_price(t1, kind="t1", config=CFG)
    for price in (got.buy_stop, got.limit, got.stop_loss, got.t1):
        assert isinstance(price, Decimal)
        assert _on_grid(price, step)
    ordered = got.stop_loss < got.buy_stop <= got.limit and got.buy_stop - got.stop_loss >= step
    if ordered:
        assert got.valid is True
        assert got.reason is None
    else:
        assert got.valid is False
        assert got.reason == "INVALID LEVELS"
