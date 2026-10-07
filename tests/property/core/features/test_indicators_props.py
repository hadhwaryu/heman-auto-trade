"""Property tests: SPEC §5 window definitions (ADV excludes today; ADR includes today)."""

from __future__ import annotations

import math

from hypothesis import assume, given
from hypothesis import strategies as st

from scanner.core.features.indicators import (
    adr_pct,
    adv,
    adv_dollars,
    mean_volume,
    pct_return,
    prior_close,
    range_pct,
    rising,
)

vol = st.floats(min_value=0.0, max_value=1e9, allow_nan=False, allow_infinity=False)
price = st.floats(min_value=0.5, max_value=5000.0, allow_nan=False, allow_infinity=False)


@st.composite
def bars(draw: st.DrawFn, min_size: int = 1, max_size: int = 60) -> tuple[list[float], list[float]]:
    lows = draw(st.lists(price, min_size=min_size, max_size=max_size))
    ups = draw(
        st.lists(st.floats(min_value=0.0, max_value=0.5), min_size=len(lows), max_size=len(lows))
    )
    highs = [lo * (1 + u) for lo, u in zip(lows, ups, strict=True)]
    return highs, lows


@given(st.lists(vol, min_size=2, max_size=60), vol, st.integers(min_value=1, max_value=40))
def test_adv_never_reads_today(volumes: list[float], other_today: float, n: int) -> None:
    a = adv(volumes, n)
    b = adv([*volumes[:-1], other_today], n)
    assert a == b


@given(st.lists(vol, min_size=1, max_size=60), st.integers(min_value=1, max_value=40))
def test_adv_none_iff_fewer_than_n_prior(volumes: list[float], n: int) -> None:
    a = adv(volumes, n)
    if len(volumes) - 1 < n:
        assert a is None
    else:
        assert a is not None
        expected = sum(volumes[-1 - n : -1]) / n
        assert math.isclose(a, expected, rel_tol=1e-9, abs_tol=1e-6)


@given(st.lists(vol, min_size=1, max_size=60), st.integers(min_value=1, max_value=40))
def test_mean_volume_includes_today(volumes: list[float], n: int) -> None:
    m = mean_volume(volumes, n)
    if len(volumes) < n:
        assert m is None
    else:
        assert m is not None
        assert math.isclose(m, sum(volumes[-n:]) / n, rel_tol=1e-9, abs_tol=1e-6)


@given(
    st.lists(st.tuples(price, vol), min_size=2, max_size=60),
    st.tuples(price, vol),
    st.integers(min_value=1, max_value=40),
)
def test_adv_dollars_never_reads_today(
    rows: list[tuple[float, float]], today: tuple[float, float], n: int
) -> None:
    closes = [c for c, _ in rows]
    vols = [v for _, v in rows]
    a = adv_dollars(closes, vols, n)
    b = adv_dollars([*closes[:-1], today[0]], [*vols[:-1], today[1]], n)
    assert a == b
    if a is not None:
        expected = sum(c * v for c, v in rows[-1 - n : -1]) / n
        assert math.isclose(a, expected, rel_tol=1e-9, abs_tol=1e-3)


@given(bars(), st.integers(min_value=1, max_value=30))
def test_adr_is_mean_of_last_n_ranges_incl_today(
    hl: tuple[list[float], list[float]], n: int
) -> None:
    highs, lows = hl
    a = adr_pct(highs, lows, n)
    if len(highs) < n:
        assert a is None
        return
    assert a is not None
    expected = sum((h / lo - 1) * 100 for h, lo in zip(highs[-n:], lows[-n:], strict=True)) / n
    assert math.isclose(a, expected, rel_tol=1e-9, abs_tol=1e-9)
    assert a >= 0


@given(bars(min_size=2), price, st.integers(min_value=1, max_value=30))
def test_adr_ignores_bars_older_than_window(
    hl: tuple[list[float], list[float]], older: float, n: int
) -> None:
    highs, lows = hl
    assume(len(highs) >= n)
    a = adr_pct(highs, lows, n)
    b = adr_pct([older * 3, *highs], [older, *lows], n)
    assert a is not None and b is not None
    assert math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


@given(price, st.floats(min_value=0.0, max_value=2.0))
def test_range_pct_non_negative(low: float, up: float) -> None:
    assert range_pct(low * (1 + up), low) >= 0


@given(st.lists(price, min_size=1, max_size=40), st.integers(min_value=1, max_value=30))
def test_pct_return_definition(closes: list[float], n: int) -> None:
    r = pct_return(closes, n)
    if len(closes) < n + 1:
        assert r is None
    else:
        assert r is not None
        assert math.isclose(r, (closes[-1] / closes[-1 - n] - 1) * 100, rel_tol=1e-9, abs_tol=1e-9)
        assert r > -100


@given(st.lists(price, max_size=10))
def test_prior_close(closes: list[float]) -> None:
    p = prior_close(closes)
    assert p == (closes[-2] if len(closes) >= 2 else None)


@given(st.lists(price, min_size=0, max_size=20), st.integers(min_value=1, max_value=8))
def test_rising_definition(values: list[float], lookback: int) -> None:
    r = rising(values, lookback)
    if len(values) < lookback + 1:
        assert r is None
    else:
        assert r is (values[-1] > values[-1 - lookback])
