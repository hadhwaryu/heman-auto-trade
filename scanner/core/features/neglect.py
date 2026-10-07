"""NEGLECTED signals (SPEC §7.2), measured before the gap: inputs end on the session before
the gap day."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from scanner.core.features.indicators import adv, pct_return


@dataclass(frozen=True)
class NeglectSignals:
    return_in_range: bool | None
    quiet_volume: bool | None
    below_trend: bool | None


def neglect_signals(
    closes: Sequence[float],
    volumes: Sequence[float],
    ema50: float | None,
    ema200: float | None,
    cfg_tags: Mapping[str, Any],
) -> NeglectSignals:
    ret = pct_return(closes, int(cfg_tags["neglected_return_sessions"]))
    return_in_range = (
        None
        if ret is None
        else float(cfg_tags["neglected_return_min_pct"])
        <= ret
        <= float(cfg_tags["neglected_return_max_pct"])
    )

    lookback = int(cfg_tags["neglected_volume_lookback_sessions"])
    mult = float(cfg_tags["neglected_volume_adv_mult"])
    adv_sessions = int(cfg_tags["neglected_adv_sessions"])
    vols = [float(v) for v in volumes]
    judged = 0
    loud = False
    for end in range(max(0, len(vols) - lookback), len(vols)):
        own_adv = adv(vols[: end + 1], adv_sessions)  # that session's ADV, excluding it
        if own_adv is None:
            continue
        judged += 1
        if vols[end] > mult * own_adv:
            loud = True
    quiet_volume = None if judged < lookback else not loud

    # Trader decision (T2): with no EMA200 the third signal is dropped entirely.
    if ema50 is None or ema200 is None:
        below_trend = None
    else:
        below_trend = float(closes[-1]) < ema50 or ema50 < ema200
    return NeglectSignals(return_in_range, quiet_volume, below_trend)


def is_neglected(signals: NeglectSignals, min_signals: int) -> bool:
    """At least min_signals of the available signals are True."""
    values = (signals.return_in_range, signals.quiet_volume, signals.below_trend)
    return sum(1 for v in values if v is True) >= min_signals
