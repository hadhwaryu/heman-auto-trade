"""Triggered check (SPEC §8.4): previous pivots vs today's high."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal


def mark_triggered(
    pivots: Sequence[tuple[str, str, Decimal]], highs: Mapping[str, float]
) -> list[tuple[str, str, Decimal, bool]]:
    """TRIGGERED iff today's high >= the pivot (compared exactly as Decimal)."""
    out = []
    for ticker, strategy, pivot in pivots:
        high = highs.get(ticker)
        hit = high is not None and Decimal(str(high)) >= pivot
        out.append((ticker, strategy, pivot, hit))
    return out
