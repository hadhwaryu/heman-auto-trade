"""Property tests for the T4 breakout rules (SPEC §8, §11.3).

- zigzag: swings alternate, indices increase, prices are bar extremes, interior swings are
  the extreme between their neighbours, and every reversal after the first is >= min swing.
- evaluate_common: fixed rule order, missing inputs fail, passes are sound.
- BRK levels: stop = max(today_low, pivot x (1 - ADR%)), T1 = trigger + 2R, exact Decimals.
- mark_triggered: TRIGGERED iff today's high >= pivot, order preserved.
"""

from __future__ import annotations

import itertools
from decimal import Decimal
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from scanner.core.strategies.breakout import brk
from scanner.core.strategies.breakout.rules import evaluate_common, zigzag
from scanner.core.strategies.breakout.triggered import mark_triggered
from tests.fakes.breakout import CFG, brk_bars, context, feature_row, features, history

COMMON = ("contraction", "trend", "dry_up", "adr", "rs", "near_pivot", "not_extended")
cents = st.integers(min_value=1_000, max_value=20_000).map(lambda c: c / 100)


@st.composite
def walks(draw: Any) -> list[float]:
    steps = draw(st.lists(st.integers(-800, 800), min_size=2, max_size=60))
    price, out = 100.0, [100.0]
    for s in steps:
        price = round(max(1.0, price * (1 + s / 10_000)), 2)
        out.append(price)
    return out


@settings(max_examples=200, deadline=None)
@given(walks(), st.sampled_from([3.0, 5.0, 10.0]))
def test_zigzag_invariants(vals: list[float], m: float) -> None:
    swings = zigzag(vals, vals, m)
    idx = [s.index for s in swings]
    assert idx == sorted(set(idx))
    for a, b in itertools.pairwise(swings):
        assert a.kind != b.kind
    for s in swings:
        assert s.kind in ("H", "L") and s.price == vals[s.index]
    for k in range(2, len(swings) - 1):
        lo, hi = swings[k - 1].index, swings[k + 1].index
        window = vals[lo : hi + 1]
        expect = max(window) if swings[k].kind == "H" else min(window)
        assert swings[k].price == expect
    for a, b in itertools.pairwise(swings):
        if a.kind == "H":
            assert (a.price - b.price) / a.price * 100 >= m - 1e-9
        else:
            assert (b.price - a.price) / a.price * 100 >= m - 1e-9


maybe = st.one_of(st.none(), cents)


@settings(max_examples=200, deadline=None)
@given(
    close=cents, pivot=st.one_of(st.none(), cents), ema9=maybe, ema21=maybe, adr=maybe,
    rs=st.one_of(st.none(), st.integers(1, 99)), mrs=maybe, mrl=maybe, mvs=maybe, mvl=maybe,
    rising=st.sampled_from([True, False, None]),
)  # fmt: skip
def test_common_rules_order_missing_and_soundness(**kw: Any) -> None:
    row = feature_row(
        "AAA", close=kw["close"], ema9=kw["ema9"], ema21=kw["ema21"], adr_pct=kw["adr"],
        rs_rank=kw["rs"], mean_range_short=kw["mrs"], mean_range_long=kw["mrl"],
        mean_volume_short=kw["mvs"], mean_volume_long=kw["mvl"], ema21_rising=kw["rising"],
    )  # fmt: skip
    res = {r.code: r.passed for r in evaluate_common(row, kw["pivot"], CFG)}
    assert tuple(res) == COMMON
    assert all(isinstance(v, bool) for v in res.values())
    if kw["mrs"] is None or kw["mrl"] is None:
        assert not res["contraction"]
    if kw["mvs"] is None or kw["mvl"] is None:
        assert not res["dry_up"]
    if kw["adr"] is None:
        assert not res["adr"] and not res["near_pivot"] and not res["not_extended"]
    if kw["rs"] is None:
        assert not res["rs"]
    if kw["pivot"] is None:
        assert not res["near_pivot"]
    if res["near_pivot"]:
        assert kw["close"] < kw["pivot"]
    if res["not_extended"]:
        assert kw["close"] / kw["ema9"] - 1 <= 2 * kw["adr"] / 100 + 1e-9
    if res["adr"]:
        assert kw["adr"] >= 4
    if res["rs"]:
        assert kw["rs"] >= 70
    if res["trend"]:
        assert kw["rising"] is True


@settings(max_examples=25, deadline=None)
@given(
    adr=st.integers(400, 660).map(lambda c: Decimal(c) / 100),
    low=st.integers(7000, 7600).map(lambda c: Decimal(c) / 100),
)
def test_brk_levels_formula(adr: Decimal, low: Decimal) -> None:
    row = feature_row("AAA", adr_pct=float(adr))
    found = brk.PLUGIN.detect(
        features([row]), context("breakout.brk", history(brk_bars("AAA", today_low=float(low))))
    )
    assert len(found) == 1
    lv = brk.PLUGIN.levels(found[0])
    pivot = Decimal("80")
    stop = max(low, pivot * (1 - adr / 100))
    assert lv.trigger == pivot
    assert lv.stop_loss == stop
    assert lv.stop_loss < lv.trigger
    assert lv.t1 == pivot + 2 * (pivot - stop)
    assert lv.t2 == Decimal("95")


@settings(max_examples=100, deadline=None)
@given(st.lists(st.tuples(st.integers(1, 50_000), st.integers(1, 50_000)), min_size=0, max_size=8))
def test_mark_triggered_iff_high_at_or_above_pivot(pairs: list[tuple[int, int]]) -> None:
    pivots = [(f"T{i}", "breakout.brk", Decimal(p) / 100) for i, (p, _) in enumerate(pairs)]
    highs = {f"T{i}": h / 100 for i, (_, h) in enumerate(pairs)}
    out = mark_triggered(pivots, highs)
    assert [o[:3] for o in out] == pivots
    for t, _, pivot, flag in out:
        assert flag is (Decimal(str(highs[t])) >= pivot)
