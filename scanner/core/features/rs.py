"""RS score, IBD-style percentile ranks and LEADER tags (SPEC §5)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from scanner.core.features.indicators import pct_return


def rs_score(
    closes: Sequence[float], weights: Mapping[int, float], min_returns: int
) -> float | None:
    """Weighted N-session returns. Terms without enough history are dropped and the rest
    reweighted to sum to 1; fewer than min_returns returns (bars - 1) gives None."""
    if len(closes) - 1 < min_returns:
        return None
    terms = {n: pct_return(closes, int(n)) for n in weights}
    available = {n: r for n, r in terms.items() if r is not None}
    total = sum(float(weights[n]) for n in available)
    if not available or total <= 0:
        return None
    return sum(float(weights[n]) * r for n, r in available.items()) / total


def percentile_ranks(scores: Mapping[str, float], lo: int = 1, hi: int = 99) -> dict[str, int]:
    """IBD-style percentile in [lo, hi] (SPEC §5: 1-99, config features.rs_rank_min/max):
    rank r of n ascending (ties share the lowest rank);
    pct = lo + floor((hi - lo) x (r - 1) / (n - 1)); a single score gets hi."""
    n = len(scores)
    if n == 0:
        return {}
    if n == 1:
        return dict.fromkeys(scores, hi)
    ordered = sorted(scores.values())
    first_index: dict[float, int] = {}
    for i, value in enumerate(ordered):
        first_index.setdefault(value, i)
    return {
        key: lo + math.floor((hi - lo) * first_index[value] / (n - 1))
        for key, value in scores.items()
    }


def leader_tags(
    returns: Mapping[int, Mapping[str, float]],
    labels: Mapping[int, str],
    min_pct: int,
    lo: int = 1,
    hi: int = 99,
) -> dict[str, str]:
    """LEADER = percentile >= min_pct on any window; the tag lists the qualifying windows."""
    qualifying: dict[str, list[str]] = {}
    for window in sorted(returns):
        for key, pct in percentile_ranks(returns[window], lo, hi).items():
            if pct >= min_pct:
                qualifying.setdefault(key, []).append(labels[window])
    return {key: "LEADER " + "·".join(windows) for key, windows in qualifying.items()}
