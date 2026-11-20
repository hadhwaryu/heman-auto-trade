"""Property tests: RS score reweighting, IBD-style percentile ranks, LEADER (SPEC §5)."""

from __future__ import annotations

import math

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.features.rs import leader_tags, percentile_ranks, rs_score

WEIGHTS = {63: 0.4, 126: 0.2, 189: 0.2, 252: 0.2}
LABELS = {21: "1M", 63: "3M", 126: "6M"}

score = st.floats(min_value=-100.0, max_value=1000.0, allow_nan=False, allow_infinity=False)
# small pool of values so ties are common
tied_score = st.sampled_from([-5.0, 0.0, 1.0, 2.5, 7.0, 30.0])
names = st.text(alphabet="ABCDEFGHJK", min_size=1, max_size=4)


@given(st.dictionaries(names, score | tied_score, max_size=60))
def test_percentile_in_1_99_and_same_keys(scores: dict[str, float]) -> None:
    pct = percentile_ranks(scores)
    assert set(pct) == set(scores)
    assert all(isinstance(v, int) and 1 <= v <= 99 for v in pct.values())


@given(st.dictionaries(names, score | tied_score, min_size=1, max_size=60))
def test_percentile_order_preserving(scores: dict[str, float]) -> None:
    pct = percentile_ranks(scores)
    for a, sa in scores.items():
        for b, sb in scores.items():
            if sa < sb:
                assert pct[a] <= pct[b]
            if sa == sb:
                assert pct[a] == pct[b]


@given(st.dictionaries(names, score | tied_score, min_size=2, max_size=60))
def test_percentile_formula(scores: dict[str, float]) -> None:
    pct = percentile_ranks(scores)
    n = len(scores)
    values = sorted(scores.values())
    for k, s in scores.items():
        r = values.index(s) + 1  # lowest rank among ties
        assert pct[k] == 1 + math.floor(98 * (r - 1) / (n - 1))


@given(st.dictionaries(names, score, min_size=2, max_size=60))
def test_percentile_extremes(scores: dict[str, float]) -> None:
    pct = percentile_ranks(scores)
    lo = min(scores.values())
    hi = max(scores.values())
    for k, s in scores.items():
        if s == lo:
            assert pct[k] == 1
    tops = [k for k, s in scores.items() if s == hi]
    if len(tops) == 1:
        assert pct[tops[0]] == 99


@given(
    st.floats(min_value=-90.0, max_value=500.0, allow_nan=False),
    st.integers(min_value=64, max_value=300),
)
def test_rs_score_equal_returns_reweight_to_same_value(x: float, bars: int) -> None:
    # every available rN = x  ->  the renormalized weighted average is x for any history
    # length >= 64 bars (63 returns).
    closes = [1.0] * bars
    closes[-1] = 100.0
    for n in WEIGHTS:
        if bars >= n + 1:
            closes[-1 - n] = 100.0 / (1 + x / 100)
    s = rs_score(closes, WEIGHTS, 63)
    assert s is not None
    assert math.isclose(s, x, rel_tol=1e-9, abs_tol=1e-9)


@given(st.integers(min_value=0, max_value=300))
def test_rs_score_none_iff_fewer_than_63_returns(bars: int) -> None:
    closes = [10.0 + (i % 7) for i in range(bars)]
    s = rs_score(closes, WEIGHTS, 63)
    assert (s is None) is (bars - 1 < 63)


@given(st.lists(st.floats(min_value=1.0, max_value=500.0), min_size=253, max_size=300))
def test_rs_score_full_formula(closes: list[float]) -> None:
    def r(n: int) -> float:
        return (closes[-1] / closes[-1 - n] - 1) * 100

    expected = 0.4 * r(63) + 0.2 * r(126) + 0.2 * r(189) + 0.2 * r(252)
    s = rs_score(closes, WEIGHTS, 63)
    assert s is not None
    assert math.isclose(s, expected, rel_tol=1e-9, abs_tol=1e-9)


@given(
    st.dictionaries(
        st.sampled_from([21, 63, 126]),
        st.dictionaries(names, score | tied_score, max_size=40),
        max_size=3,
    ),
    st.integers(min_value=1, max_value=99),
)
def test_leader_tags_consistent_with_percentiles(
    rets: dict[int, dict[str, float]], min_pct: int
) -> None:
    tags = leader_tags(rets, LABELS, min_pct)
    for ticker in {t for window in rets.values() for t in window}:
        qualifying = [
            LABELS[w]
            for w in sorted(rets)
            if ticker in rets[w] and percentile_ranks(rets[w])[ticker] >= min_pct
        ]
        if qualifying:
            assert tags[ticker] == "LEADER " + "·".join(qualifying)
        else:
            assert ticker not in tags
    assert set(tags) <= {t for window in rets.values() for t in window}
