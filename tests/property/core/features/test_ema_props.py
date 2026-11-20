"""Property tests: SPEC §5 EMA vs reference (TASKS T2 Done-when, SPEC §20.2).

From index n-1 on, the SPEC EMA (SMA-seeded) equals pandas
`ewm(span=n, adjust=False).mean()` run on the series `[SMA of first n] + closes[n:]`.
"""

from __future__ import annotations

import math

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from scanner.core.features.indicators import ema, ema_status

prices = st.floats(min_value=0.5, max_value=5000.0, allow_nan=False, allow_infinity=False)


@st.composite
def series_and_period(draw: st.DrawFn) -> tuple[list[float], int]:
    n = draw(st.integers(min_value=1, max_value=40))
    extra = draw(st.integers(min_value=0, max_value=80))
    closes = draw(st.lists(prices, min_size=n + extra, max_size=n + extra))
    return closes, n


def rel_close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


@given(series_and_period())
def test_ema_matches_pandas_ewm_after_seeding(data: tuple[list[float], int]) -> None:
    closes, n = data
    out = ema(closes, n)
    seed = sum(closes[:n]) / n
    ref = pd.Series([seed, *closes[n:]]).ewm(span=n, adjust=False).mean().tolist()
    assert len(out) == len(closes)
    assert all(v is None for v in out[: n - 1])
    got = out[n - 1 :]
    assert len(got) == len(ref)
    for g, r in zip(got, ref, strict=True):
        assert g is not None
        assert rel_close(g, r)


@given(series_and_period())
def test_ema_seed_is_sma(data: tuple[list[float], int]) -> None:
    closes, n = data
    seeded = ema(closes, n)[n - 1]
    assert seeded is not None
    assert rel_close(seeded, sum(closes[:n]) / n)


@given(series_and_period())
def test_ema_bounded_by_min_max_close(data: tuple[list[float], int]) -> None:
    closes, n = data
    lo, hi = min(closes), max(closes)
    for v in ema(closes, n):
        if v is not None:
            assert lo - 1e-9 * hi <= v <= hi + 1e-9 * hi


@given(st.integers(min_value=1, max_value=30), st.integers(min_value=0, max_value=60), prices)
def test_ema_of_constant_is_constant(n: int, extra: int, c: float) -> None:
    out = ema([c] * (n + extra), n)
    assert all(rel_close(v, c) for v in out[n - 1 :] if v is not None)
    assert all(v is not None for v in out[n - 1 :])


@given(st.lists(prices, max_size=40), st.integers(min_value=1, max_value=40))
def test_ema_all_none_when_too_short(closes: list[float], n: int) -> None:
    out = ema(closes, n)
    assert len(out) == len(closes)
    if len(closes) < n:
        assert all(v is None for v in out)


@given(series_and_period(), st.lists(prices, min_size=1, max_size=10))
def test_ema_no_look_ahead(data: tuple[list[float], int], later: list[float]) -> None:
    # Appending future closes never changes earlier EMA values.
    closes, n = data
    before = ema(closes, n)
    after = ema(closes + later, n)[: len(closes)]
    for a, b in zip(before, after, strict=True):
        assert (a is None and b is None) or (a is not None and b is not None and rel_close(a, b))


@given(
    st.integers(min_value=0, max_value=2000),
    st.integers(min_value=1, max_value=200),
    st.integers(min_value=1, max_value=5),
)
def test_ema_status_partition(bars: int, n: int, mult: int) -> None:
    status = ema_status(bars, n, mult)
    if bars >= mult * n:
        assert status == "VALID"
    elif bars >= n:
        assert status == "SHORT"
    else:
        assert status == "NONE"
