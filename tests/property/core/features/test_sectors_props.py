"""Property tests: sector thirds, sector medians, cap tag (SPEC §5)."""

from __future__ import annotations

import math
import statistics
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.features.sectors import cap_tag, sector_for_sic, sector_medians, sector_thirds

median = st.floats(min_value=-100.0, max_value=500.0, allow_nan=False) | st.sampled_from(
    [0.0, 1.0, 5.0]
)
sector_names = st.text(alphabet="abcdefghij", min_size=1, max_size=6)
ORDER = {"top": 0, "middle": 1, "bottom": 2}


@given(st.dictionaries(sector_names, median, max_size=30))
def test_thirds_counts(medians: dict[str, float]) -> None:
    thirds = sector_thirds(medians)
    n = len(medians)
    assert set(thirds) == set(medians)
    values = list(thirds.values())
    assert values.count("top") == math.ceil(n / 3)
    assert values.count("bottom") == n // 3
    assert values.count("middle") == n - math.ceil(n / 3) - n // 3


@given(st.dictionaries(sector_names, median, min_size=1, max_size=30))
def test_thirds_monotone_in_median(medians: dict[str, float]) -> None:
    thirds = sector_thirds(medians)
    for a, ma in medians.items():
        for b, mb in medians.items():
            if ma > mb:
                assert ORDER[thirds[a]] <= ORDER[thirds[b]]


@given(st.dictionaries(sector_names, median, min_size=1, max_size=30))
def test_thirds_ties_by_name(medians: dict[str, float]) -> None:
    thirds = sector_thirds(medians)
    for a, ma in medians.items():
        for b, mb in medians.items():
            if ma == mb and a < b:
                assert ORDER[thirds[a]] <= ORDER[thirds[b]]


@given(
    st.dictionaries(
        st.text(alphabet="TUVWXYZ", min_size=1, max_size=3),
        st.tuples(median, st.sampled_from(["s1", "s2", "s3", None])),
        max_size=40,
    )
)
def test_sector_medians_definition(rows: dict[str, tuple[float, str | None]]) -> None:
    scores = {t: s for t, (s, _) in rows.items()}
    sectors = {t: sec for t, (_, sec) in rows.items()}
    got = sector_medians(scores, sectors)
    groups: dict[str, list[float]] = {}
    for s, sec in rows.values():
        if sec is not None:
            groups.setdefault(sec, []).append(s)
    assert set(got) == set(groups)
    for sec, vals in groups.items():
        assert math.isclose(got[sec], statistics.median(vals), rel_tol=1e-12, abs_tol=1e-12)


SMALL = Decimal("2000000000")
LARGE = Decimal("10000000000")


@given(st.decimals(min_value=0, max_value=Decimal("1e13"), allow_nan=False, places=2))
def test_cap_tag_partition(cap: Decimal) -> None:
    tag = cap_tag(cap, SMALL, LARGE)
    if cap < SMALL:
        assert tag == "SMALL"
    elif cap > LARGE:
        assert tag == "LARGE"
    else:
        assert tag == "MID"


TABLE = [
    {"from": 100, "to": 199, "sector": "A"},
    {"from": 150, "to": 300, "sector": "B"},
]


@given(st.integers(min_value=0, max_value=1000))
def test_sector_for_sic_first_inclusive_match(sic: int) -> None:
    expected = "A" if 100 <= sic <= 199 else ("B" if 150 <= sic <= 300 else None)
    assert sector_for_sic(sic, TABLE) == expected
    assert sector_for_sic(str(sic), TABLE) == expected
