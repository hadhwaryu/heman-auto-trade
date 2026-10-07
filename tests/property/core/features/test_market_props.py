"""Property tests: breadth50, exposure level, BREADTH DISAGREE (SPEC §5)."""

from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from scanner.app.config import load_config
from scanner.core.features.market import BreadthInput, breadth50, breadth_flag, exposure_level

MARKET = load_config()["market"]
LEVELS = ["DEFENSIVE", "HALF", "FULL"]

price = st.floats(min_value=1.0, max_value=1000.0, allow_nan=False)


@st.composite
def breadth_row(draw: st.DrawFn) -> BreadthInput:
    bars = draw(st.integers(min_value=0, max_value=700))
    close = draw(price)
    ema50 = draw(price) if bars >= 50 else draw(st.none() | price)
    return BreadthInput(bars=bars, close=close, ema50=ema50)


@given(st.lists(breadth_row(), max_size=60))
def test_breadth50_definition(rows: list[BreadthInput]) -> None:
    eligible = [r for r in rows if r.bars >= 50]
    got = breadth50(rows, min_history=50)
    if not eligible:
        assert got is None
        return
    above = sum(1 for r in eligible if r.ema50 is not None and r.close > r.ema50)
    assert got is not None
    assert abs(got - 100.0 * above / len(eligible)) < 1e-9
    assert 0.0 <= got <= 100.0


@given(st.lists(breadth_row(), max_size=40), st.lists(breadth_row(), max_size=20))
def test_breadth50_ignores_short_history_rows(
    rows: list[BreadthInput], extra: list[BreadthInput]
) -> None:
    short = [BreadthInput(bars=min(r.bars, 49), close=r.close, ema50=r.ema50) for r in extra]
    assert breadth50(rows + short, min_history=50) == breadth50(rows, min_history=50)


@given(
    st.floats(min_value=0.0, max_value=100.0, allow_nan=False),
    st.floats(min_value=0.0, max_value=100.0, allow_nan=False),
)
def test_exposure_level_monotone(a: float, b: float) -> None:
    lo, hi = min(a, b), max(a, b)
    la, ma = exposure_level(lo, MARKET)
    lb, mb = exposure_level(hi, MARKET)
    assert LEVELS.index(la) <= LEVELS.index(lb)
    assert ma <= mb
    assert isinstance(ma, Decimal)


@given(st.floats(min_value=0.0, max_value=100.0, allow_nan=False))
def test_exposure_level_partition(b: float) -> None:
    level, mult = exposure_level(b, MARKET)
    if b > 50:
        assert (level, mult) == ("FULL", Decimal("1.0"))
    elif b >= 30:
        assert (level, mult) == ("HALF", Decimal("0.5"))
    else:
        assert (level, mult) == ("DEFENSIVE", Decimal("0.25"))


@given(
    st.sampled_from(LEVELS),
    st.none() | st.decimals(min_value=0, max_value=100, places=2, allow_nan=False),
)
def test_breadth_flag_partition(level: str, uptrend: Decimal | None) -> None:
    flag = breadth_flag(level, uptrend, MARKET)
    if uptrend is None:
        assert flag == "uptrend n/a"
    elif (level == "FULL" and uptrend < 15) or (level == "DEFENSIVE" and uptrend > 35):
        assert flag == "BREADTH DISAGREE"
    else:
        assert flag is None
