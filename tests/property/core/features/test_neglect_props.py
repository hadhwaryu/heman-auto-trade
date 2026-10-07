"""Property tests: NEGLECTED signals (SPEC §7.2) — rolling-ADV volume signal, counting."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from scanner.app.config import load_config
from scanner.core.features.neglect import NeglectSignals, is_neglected, neglect_signals

TAGS = load_config()["catalyst"]["tags"]

vol = st.floats(min_value=1.0, max_value=1e7, allow_nan=False)


def reference_quiet(volumes: list[float]) -> bool | None:
    """No session among the last 60 has volume > 2 x its own prior-20 ADV."""
    checked = 0
    spike = False
    for i in range(max(0, len(volumes) - 60), len(volumes)):
        if i < 20:
            continue
        a = sum(volumes[i - 20 : i]) / 20
        checked += 1
        if volumes[i] > 2 * a:
            spike = True
    if checked < 60:
        return None
    return not spike


@given(st.lists(vol, min_size=1, max_size=130))
def test_quiet_volume_matches_reference(volumes: list[float]) -> None:
    closes = [50.0] * len(volumes)
    s = neglect_signals(closes, volumes, 50.0, 50.0, TAGS)
    assert s.quiet_volume == reference_quiet(volumes)


@given(st.lists(vol, min_size=80, max_size=130), st.floats(min_value=0.1, max_value=100.0))
def test_quiet_volume_scale_invariant(volumes: list[float], k: float) -> None:
    closes = [50.0] * len(volumes)
    a = neglect_signals(closes, volumes, 50.0, 50.0, TAGS).quiet_volume
    b = neglect_signals(closes, [v * k for v in volumes], 50.0, 50.0, TAGS).quiet_volume
    # scaling every volume scales every ADV identically; allow float noise only at the boundary
    ratios = []
    for i in range(len(volumes) - 60, len(volumes)):
        adv_i = sum(volumes[i - 20 : i]) / 20
        ratios.append(volumes[i] / adv_i)
    if all(abs(r - 2.0) > 1e-6 for r in ratios):
        assert a == b


sig = st.none() | st.booleans()


@given(sig, sig, sig, st.integers(min_value=1, max_value=3))
def test_is_neglected_counts_true_signals(
    a: bool | None, b: bool | None, c: bool | None, k: int
) -> None:
    s = NeglectSignals(return_in_range=a, quiet_volume=b, below_trend=c)
    assert is_neglected(s, k) is (sum(1 for x in (a, b, c) if x is True) >= k)
