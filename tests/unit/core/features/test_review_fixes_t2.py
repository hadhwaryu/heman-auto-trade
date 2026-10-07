"""T2 review fixes: NEGLECTED without EMA200 (trader decision), configurable RS rank range."""

from __future__ import annotations

from scanner.app.config import load_config
from scanner.core.features.neglect import is_neglected, neglect_signals
from scanner.core.features.rs import leader_tags, percentile_ranks

TAGS = load_config()["catalyst"]["tags"]


def _closes(end: float) -> list[float]:
    closes = [100.0] * 127
    closes[-1] = end
    return closes


def test_no_ema200_drops_the_trend_signal_even_when_close_is_below_ema50() -> None:
    # Return in range (-5%), loud volume (last session 10x), close 95 < EMA50 100, no EMA200.
    # Trader decision: the third signal is dropped -> only 1 of the remaining 2 -> not NEGLECTED.
    vols = [100.0] * 126 + [1000.0]
    s = neglect_signals(_closes(95.0), vols, 100.0, None, TAGS)
    assert s.below_trend is None
    assert s.return_in_range is True
    assert s.quiet_volume is False
    assert is_neglected(s, int(TAGS["neglected_min_signals"])) is False


def test_no_ema200_mirror_case() -> None:
    # Return out of range (+50%), quiet volume, close below EMA50, no EMA200 -> not NEGLECTED.
    s = neglect_signals(_closes(150.0), [100.0] * 127, 200.0, None, TAGS)
    assert s.below_trend is None
    assert s.return_in_range is False
    assert s.quiet_volume is True
    assert is_neglected(s, int(TAGS["neglected_min_signals"])) is False


def test_no_ema200_both_remaining_true_is_neglected() -> None:
    s = neglect_signals(_closes(95.0), [100.0] * 127, 100.0, None, TAGS)
    assert is_neglected(s, int(TAGS["neglected_min_signals"])) is True


def test_percentile_range_comes_from_arguments() -> None:
    # n = 3 on a 0-100 scale: 0, 50, 100
    assert percentile_ranks({"a": 1.0, "b": 2.0, "c": 3.0}, 0, 100) == {"a": 0, "b": 50, "c": 100}
    assert percentile_ranks({"a": 1.0}, 5, 95) == {"a": 95}


def test_leader_uses_the_given_range() -> None:
    # on a 1-9 scale the best of 3 scores 9, which is < 98 -> nobody is a leader
    assert leader_tags({21: {"a": 1.0, "b": 2.0, "c": 3.0}}, {21: "1M"}, 98, 1, 9) == {}
