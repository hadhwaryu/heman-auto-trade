"""Base breakout rules: BRK (§8.1), LBO (§8.2), VCP (§8.3). Pure.

`cfg` is always the FULL config. Rows are feature-table rows (Mapping or pandas Series);
`bars` are one key's bars (`date, high, low, close, volume`), oldest first, ending today.
Trader decisions and readings: PROGRESS.md 2026-10-07 · T2/T4.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from scanner.core.features.compare import at_least, at_most, below
from scanner.core.features.geometry import base_geometry
from scanner.core.features.indicators import ema


@dataclass(frozen=True)
class RuleResult:
    code: str
    passed: bool
    actual: float | None
    threshold: float | tuple[float, float] | None


@dataclass(frozen=True)
class Evaluation:
    strategy: str
    passed: bool
    rules: tuple[RuleResult, ...]
    pivot: Decimal | None
    values: Mapping[str, Any] = field(default_factory=dict)

    @property
    def failed(self) -> tuple[str, ...]:
        return tuple(r.code for r in self.rules if not r.passed)


@dataclass(frozen=True)
class Swing:
    index: int
    price: float
    kind: str  # "H" or "L"


def _num(row: Mapping[str, Any] | pd.Series, name: str) -> float | None:
    value = row.get(name) if hasattr(row, "get") else None
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def _tol(cfg: Mapping[str, Any]) -> float:
    return float(cfg["features"]["compare_rel_tol"])


def _dec(value: float) -> Decimal:
    return Decimal(str(value))


def _evaluation(
    strategy: str, rules: list[RuleResult], pivot: float | None, values: dict[str, Any]
) -> Evaluation:
    return Evaluation(
        strategy=strategy,
        passed=all(r.passed for r in rules),
        rules=tuple(rules),
        pivot=None if pivot is None else _dec(pivot),
        values=values,
    )


def _series(bars: pd.DataFrame) -> tuple[list[float], list[float], list[float], list[float]]:
    ordered = bars.sort_values("date") if "date" in bars else bars
    return (
        ordered["high"].astype(float).tolist(),
        ordered["low"].astype(float).tolist(),
        ordered["close"].astype(float).tolist(),
        ordered["volume"].astype(float).tolist(),
    )


# ---------------------------------------------------------------- BRK rules 4-10


def evaluate_common(
    row: Mapping[str, Any] | pd.Series, pivot: float | None, cfg: Mapping[str, Any]
) -> list[RuleResult]:
    b = cfg["breakout"]["brk"]
    tol = _tol(cfg)
    close = _num(row, "close")
    adr = _num(row, "adr_pct")
    results: list[RuleResult] = []

    mrs, mrl = _num(row, "mean_range_short"), _num(row, "mean_range_long")
    mult = float(b["contraction_mult"])
    ratio = None if mrs is None or not mrl else mrs / mrl
    results.append(
        RuleResult("contraction", ratio is not None and below(ratio, mult, tol), ratio, mult)
    )

    e9, e21 = _num(row, "ema9"), _num(row, "ema21")
    above = close is not None and (
        (e9 is not None and close > e9) or (e21 is not None and close > e21)
    )
    flag = row.get("ema21_rising")
    rising = isinstance(flag, bool | np.bool_) and bool(flag)
    results.append(RuleResult("trend", bool(above and rising), None, None))

    mvs, mvl = _num(row, "mean_volume_short"), _num(row, "mean_volume_long")
    vratio = None if mvs is None or not mvl else mvs / mvl
    results.append(
        RuleResult("dry_up", vratio is not None and below(vratio, 1.0, tol), vratio, 1.0)
    )

    min_adr = float(b["min_adr_pct"])
    results.append(RuleResult("adr", adr is not None and at_least(adr, min_adr, tol), adr, min_adr))

    rs = _num(row, "rs_rank")
    min_rs = float(b["min_rs_rank"])
    results.append(RuleResult("rs", rs is not None and rs >= min_rs, rs, min_rs))

    if pivot is None or adr is None or close is None:
        results.append(RuleResult("near_pivot", False, close, None))
    else:
        low_bound = pivot * (1 - float(b["near_pivot_adr_mult"]) * adr / 100)
        ok = at_least(close, low_bound, tol) and below(close, pivot, tol)
        results.append(RuleResult("near_pivot", ok, close, (low_bound, pivot)))

    if close is None or e9 is None or adr is None or not e9:
        results.append(RuleResult("not_extended", False, None, None))
    else:
        extension = close / e9 - 1
        limit = float(b["max_ext_adr"]) * adr / 100
        results.append(
            RuleResult("not_extended", at_most(extension, limit, tol), extension * 100, limit * 100)
        )
    return results


# ---------------------------------------------------------------- BRK (§8.1)


def evaluate_brk(
    row: Mapping[str, Any] | pd.Series, bars: pd.DataFrame, cfg: Mapping[str, Any]
) -> Evaluation:
    b = cfg["breakout"]["brk"]
    tol = _tol(cfg)
    highs, lows, _closes, _vols = _series(bars)
    geo = base_geometry(highs, lows, int(b["move_lookback_sessions"]))
    rules: list[RuleResult] = []
    values: dict[str, Any] = {"today_low": lows[-1] if lows else None}
    pivot: float | None = None
    if geo is None:
        rules += [
            RuleResult("move", False, None, float(b["min_move_pct"])),
            RuleResult("base", False, None, (b["base_min_sessions"], b["base_max_sessions"])),
            RuleResult("depth", False, None, float(b["max_depth_pct"])),
        ]
    else:
        pivot = geo.high_h
        lo_b, hi_b = int(b["base_min_sessions"]), int(b["base_max_sessions"])
        rules += [
            RuleResult(
                "move", at_least(geo.move_pct, float(b["min_move_pct"]), tol), geo.move_pct,
                float(b["min_move_pct"]),
            ),
            RuleResult(
                "base", lo_b <= geo.base_sessions <= hi_b, float(geo.base_sessions),
                (float(lo_b), float(hi_b)),
            ),
            RuleResult(
                "depth", at_most(geo.depth_pct, float(b["max_depth_pct"]), tol), geo.depth_pct,
                float(b["max_depth_pct"]),
            ),
        ]  # fmt: skip
        values.update(
            H=geo.high_h,
            L=geo.low_l,
            base_sessions=geo.base_sessions,
            depth_pct=geo.depth_pct,
            move_pct=geo.move_pct,
            base_low=geo.base_low,
        )
    rules += evaluate_common(row, pivot, cfg)
    return _evaluation("breakout.brk", rules, pivot, values)


# ---------------------------------------------------------------- LBO (§8.2)


def _high_index(highs: Sequence[float], lookback: int) -> int | None:
    if len(highs) < 1:
        return None
    start = max(0, len(highs) - lookback)
    return max(range(start, len(highs)), key=lambda i: (highs[i], -i))


def _low_before(lows: Sequence[float], h_index: int, count: int) -> float | None:
    window = lows[max(0, h_index - count) : h_index]
    return min(window) if window else None


def evaluate_lbo(
    row: Mapping[str, Any] | pd.Series, bars: pd.DataFrame, cfg: Mapping[str, Any]
) -> Evaluation:
    lb = cfg["breakout"]["lbo"]
    tol = _tol(cfg)
    highs, lows, closes, _vols = _series(bars)
    rules: list[RuleResult] = []
    values: dict[str, Any] = {"today_low": lows[-1] if lows else None}
    h_index = _high_index(highs, int(lb["high_lookback_sessions"]))
    pivot: float | None = None
    lo_b, hi_b = float(lb["base_min_sessions"]), float(lb["base_max_sessions"])
    if h_index is None:
        rules += [
            RuleResult("base", False, None, (lo_b, hi_b)),
            RuleResult("depth", False, None, float(lb["max_depth_pct"])),
        ]
    else:
        pivot = highs[h_index]
        base_sessions = len(highs) - 1 - h_index
        base_low = min(lows[h_index + 1 :]) if base_sessions > 0 else lows[h_index]
        depth = (pivot - base_low) / pivot * 100
        rules += [
            RuleResult("base", lo_b <= base_sessions <= hi_b, float(base_sessions), (lo_b, hi_b)),
            RuleResult("depth", at_most(depth, float(lb["max_depth_pct"]), tol), depth,
                       float(lb["max_depth_pct"])),
        ]  # fmt: skip
        values.update(
            H=pivot,
            base_sessions=base_sessions,
            depth_pct=depth,
            base_low=base_low,
            L126=_low_before(lows, h_index, int(lb["prior_return_sessions"])),
        )

    week = int(cfg["features"]["week52_sessions"])
    close = _num(row, "close")
    high52 = max(highs[-week:]) if highs else None
    near_mult = float(lb["near_52w_high_mult"])
    near_ok = close is not None and high52 is not None and at_least(close, near_mult * high52, tol)
    rules.append(RuleResult("near_high", near_ok, close, None if high52 is None else
                            near_mult * high52))  # fmt: skip

    back = int(lb["prior_return_sessions"])
    min_ret = float(lb["min_prior_return_pct"])
    if h_index is None or h_index - back < 0:
        rules.append(RuleResult("prior_return", False, None, min_ret))
    else:
        ret = (closes[h_index] / closes[h_index - back] - 1) * 100
        rules.append(RuleResult("prior_return", at_least(ret, min_ret, tol), ret, min_ret))

    rules += evaluate_common(row, pivot, cfg)
    return _evaluation("breakout.lbo", rules, pivot, values)


# ---------------------------------------------------------------- zigzag (§8.3 rule 4)


def zigzag(highs: Sequence[float], lows: Sequence[float], min_swing_pct: float) -> list[Swing]:
    """Percent zigzag: a swing high is confirmed once a low falls >= min_swing_pct below it,
    a swing low once a high rises >= min_swing_pct above it. Only confirmed swings return."""
    h, lo = [float(x) for x in highs], [float(x) for x in lows]
    if not h:
        return []
    down, up = 1 - min_swing_pct / 100, 1 + min_swing_pct / 100
    swings: list[Swing] = []
    trend: str | None = None
    hi_i = lo_i = 0
    for i in range(1, len(h)):
        if trend is None:
            if h[i] > h[hi_i]:
                hi_i = i
            if lo[i] < lo[lo_i]:
                lo_i = i
            if lo[i] <= h[hi_i] * down and hi_i < i:
                swings.append(Swing(hi_i, h[hi_i], "H"))
                trend, lo_i = "down", i
            elif h[i] >= lo[lo_i] * up and lo_i < i:
                swings.append(Swing(lo_i, lo[lo_i], "L"))
                trend, hi_i = "up", i
        elif trend == "up":
            if h[i] > h[hi_i]:
                hi_i = i
            elif lo[i] <= h[hi_i] * down:
                swings.append(Swing(hi_i, h[hi_i], "H"))
                trend, lo_i = "down", i
        else:
            if lo[i] < lo[lo_i]:
                lo_i = i
            elif h[i] >= lo[lo_i] * up:
                swings.append(Swing(lo_i, lo[lo_i], "L"))
                trend, hi_i = "up", i
    return swings


def vcp_contractions(
    highs: Sequence[float], lows: Sequence[float], start: int, min_swing_pct: float
) -> list[tuple[float, float, int, int]]:
    """Contractions from index `start` (H) to today: each swing high -> next swing low. If the
    last confirmed swing is a high, the final contraction is still forming: that high -> the
    lowest low since (trader decision, T4)."""
    h, lo = list(highs)[start:], list(lows)[start:]
    swings = [s for s in zigzag(h, lo, min_swing_pct)]
    while swings and swings[0].kind == "L":
        swings.pop(0)
    out: list[tuple[float, float, int, int]] = []
    i = 0
    while i < len(swings):
        top = swings[i]
        if i + 1 < len(swings):
            bottom = swings[i + 1]
            out.append((top.price, bottom.price, top.index + start, bottom.index + start))
            i += 2
        else:
            after = lo[top.index + 1 :]
            if after:
                rel = min(range(len(after)), key=lambda k: (after[k], k))
                low_i = top.index + 1 + rel
                out.append((top.price, lo[low_i], top.index + start, low_i + start))
            i += 1
    return out


# ---------------------------------------------------------------- VCP (§8.3)


def evaluate_vcp(
    row: Mapping[str, Any] | pd.Series, bars: pd.DataFrame, cfg: Mapping[str, Any]
) -> Evaluation:
    v = cfg["breakout"]["vcp"]
    tol = _tol(cfg)
    highs, lows, closes, vols = _series(bars)
    close = _num(row, "close")
    adr = _num(row, "adr_pct")
    fast, mid, slow = (int(p) for p in v["ema_stack"])  # §8.3 rule 1: EMA50 > EMA150 > EMA200
    e50, e150, e200 = _num(row, f"ema{fast}"), _num(row, f"ema{mid}"), _num(row, f"ema{slow}")
    rules: list[RuleResult] = []
    values: dict[str, Any] = {"today_low": lows[-1] if lows else None}

    look = int(v["ema200_rising_lookback_sessions"])
    series200 = ema(closes, slow)
    rising200 = (
        len(series200) > look
        and series200[-1] is not None
        and series200[-1 - look] is not None
        and series200[-1] > series200[-1 - look]  # type: ignore[operator]
    )
    stacked = None not in (close, e50, e150, e200) and (
        close > e50 > e150 > e200  # type: ignore[operator]
    )
    rules.append(RuleResult("stage2_trend", bool(stacked and rising200), close, None))

    week = int(cfg["features"]["week52_sessions"])
    low52 = min(lows[-week:]) if lows else None
    high52 = max(highs[-week:]) if highs else None
    range_ok = (
        close is not None
        and low52 is not None
        and high52 is not None
        and at_least(close, float(v["min_above_52w_low_mult"]) * low52, tol)
        and at_least(close, float(v["min_vs_52w_high_mult"]) * high52, tol)
    )
    rules.append(RuleResult("stage2_range", range_ok, close, None))

    rs = _num(row, "rs_rank")
    rules.append(RuleResult("rs", rs is not None and rs >= float(v["min_rs_rank"]), rs,
                            float(v["min_rs_rank"])))  # fmt: skip
    min_adr = float(v["min_adr_pct"])
    adr_ok = adr is not None and at_least(adr, min_adr, tol)
    rules.append(RuleResult("adr", adr_ok, adr, min_adr))

    h_index = _high_index(highs, int(v["base_max_sessions"]))
    lo_b, hi_b = float(v["base_min_sessions"]), float(v["base_max_sessions"])
    pivot: float | None = None
    depths: list[float] = []
    if h_index is None:
        rules.append(RuleResult("base", False, None, (lo_b, hi_b)))
        contractions: list[tuple[float, float, int, int]] = []
    else:
        base_sessions = len(highs) - 1 - h_index
        rules.append(
            RuleResult("base", lo_b <= base_sessions <= hi_b, float(base_sessions), (lo_b, hi_b))
        )
        swing = max(float(v["zigzag_min_swing_pct"]), float(v["zigzag_adr_mult"]) * (adr or 0))
        contractions = vcp_contractions(highs, lows, h_index, swing)
        depths = [(top - bottom) / top * 100 for top, bottom, _, _ in contractions]
        values.update(
            H=highs[h_index],
            base_sessions=base_sessions,
            L126=_low_before(lows, h_index, int(v["t2_low_lookback_sessions"])),
        )

    ratio_max = float(v["contraction_ratio_max"])
    count_ok = int(v["min_contractions"]) <= len(depths) <= int(v["max_contractions"])
    shrinking = all(at_most(b, ratio_max * a, tol) for a, b in itertools.pairwise(depths))
    rules.append(RuleResult("contractions", count_ok and shrinking, float(len(depths)), None))
    first_max = float(v["first_contraction_max_pct"])
    rules.append(RuleResult("first_depth", bool(depths) and at_most(depths[0], first_max, tol),
                            depths[0] if depths else None, first_max))  # fmt: skip
    final_max = float(v["final_contraction_max_pct"])
    rules.append(RuleResult("final_depth", bool(depths) and at_most(depths[-1], final_max, tol),
                            depths[-1] if depths else None, final_max))  # fmt: skip

    long_n = int(v["final_volume_long_sessions"])
    vol_ratio: float | None = None
    if contractions and len(vols) >= long_n:
        final_high_i = contractions[-1][2]
        final_vols = vols[final_high_i:]
        long_mean = sum(vols[-long_n:]) / long_n
        if final_vols and long_mean:
            vol_ratio = (sum(final_vols) / len(final_vols)) / long_mean
    vol_max = float(v["final_volume_mult"])
    vol_ok = vol_ratio is not None and below(vol_ratio, vol_max, tol)
    rules.append(RuleResult("final_volume", vol_ok, vol_ratio, vol_max))

    if contractions:
        pivot = contractions[-1][0]
        values.update(final_low=contractions[-1][1], final_volume_ratio=vol_ratio)
    values["depths"] = depths
    common = {r.code: r for r in evaluate_common(row, pivot, cfg)}
    rules += [common["near_pivot"], common["not_extended"]]
    return _evaluation("breakout.vcp", rules, pivot, values)
