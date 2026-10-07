#!/usr/bin/env python3
"""Deterministic generator for the synthetic fixture suite (TASKS.md T0, SPEC v4.3).

Fixture tooling, not a test. The committed CSV/JSON/MD files are the source of truth;
this script exists so the suite is reproducible and auditable. Re-running it must
produce byte-identical files (fixed seeds, no clock, no network).

Run:  uv run python "tests/fixtures/synthetic/generate.py"

Every named stock is designed against SPEC §4, §5, §7 and §8. The generator checks
each design under BOTH readings of every window whose "includes today?" is not spelled
out in the SPEC (ADR%, contraction, dry-up, move window, base-low start), and refuses to
write files if any named stock would hit anything other than its designed case, or if a
filler would qualify for anything.
"""

from __future__ import annotations

import json
import math
import zlib
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas_market_calendars as mcal

HERE = Path(__file__).resolve().parent
SCAN_DATE = "2026-09-25"
N = 320
T = N - 1  # index of the scan date

CENT = Decimal("0.01")


# --------------------------------------------------------------------------- calendar
def sessions() -> list[str]:
    cal = mcal.get_calendar("XNYS")
    sched = cal.schedule(start_date="2025-01-01", end_date=SCAN_DATE)
    days = [d.strftime("%Y-%m-%d") for d in sched.index]
    assert days[-1] == SCAN_DATE
    return days[-N:]


def future_sessions(n: int) -> list[str]:
    cal = mcal.get_calendar("XNYS")
    sched = cal.schedule(start_date="2026-09-26", end_date="2026-12-31")
    return [d.strftime("%Y-%m-%d") for d in sched.index][:n]


DATES = sessions()
FUTURE = future_sessions(40)


# --------------------------------------------------------------------------- rounding
def r2(x: float) -> float:
    return float(Decimal(repr(float(x))).quantize(CENT, rounding=ROUND_HALF_UP))


def up2(x: float) -> float:
    return float(Decimal(repr(round(float(x), 9))).quantize(CENT, rounding=ROUND_CEILING))


def dn2(x: float) -> float:
    return float(Decimal(repr(round(float(x), 9))).quantize(CENT, rounding=ROUND_FLOOR))


# --------------------------------------------------------------------------- bar building
class Bars:
    def __init__(self, o, h, l, c, v):  # noqa: E741
        self.o = np.asarray(o, float)
        self.h = np.asarray(h, float)
        self.l = np.asarray(l, float)
        self.c = np.asarray(c, float)
        self.v = np.asarray(v, np.int64)


def anchored_path(anchors, n, rng, noise):
    """Log-linear interpolation between (index, price) anchors with iid multiplicative
    noise that is zero on the anchors themselves."""
    idx = np.array([a[0] for a in anchors], float)
    lp = np.log(np.array([a[1] for a in anchors], float))
    x = np.interp(np.arange(n), idx, lp)
    eps = rng.normal(0.0, noise, n)
    for i, _ in anchors:
        eps[int(i)] = 0.0
    return np.exp(x + eps)


def build_bars(closes, ranges, rng, overrides=None, gaps=None, wick=None, gap_sd=0.0025):
    """closes: target closes; ranges: target Range% as fractions; overrides: {i: (o,h,l,c)}.
    Opens = prev close x (1 + gap). Range is widened around the body, split by `wick`
    (fraction of the extra range placed above the body)."""
    overrides = overrides or {}
    n = len(closes)
    c = np.array([r2(x) for x in closes])
    for i, (_, _, _, cc) in overrides.items():
        c[i] = cc
    o = np.zeros(n)
    h = np.zeros(n)
    lo = np.zeros(n)
    gap_draw = np.clip(rng.normal(0.0, gap_sd, n), -2.5 * gap_sd, 2.5 * gap_sd)
    wick_draw = rng.uniform(0.3, 0.7, n)
    for t in range(n):
        if t in overrides:
            o[t], h[t], lo[t], c[t] = overrides[t]
            continue
        prev = c[t - 1] if t > 0 else c[0]
        g = gaps[t] if (gaps is not None and not math.isnan(gaps[t])) else gap_draw[t]
        op = r2(prev * (1 + g))
        hb, lb = max(op, c[t]), min(op, c[t])
        body = hb / lb - 1
        r = ranges[t]
        w = wick[t] if (wick is not None and not math.isnan(wick[t])) else wick_draw[t]
        if r > body:
            extra = (1 + r) / (1 + body)
            hi, lw = hb * extra**w, lb / extra ** (1 - w)
        else:
            hi, lw = hb, lb
        o[t] = op
        h[t] = max(up2(hi), op, c[t])
        lo[t] = min(dn2(lw), op, c[t])
    return o, h, lo, c


def make_volume(base, mult, rng, sd=0.10, lo=0.85, hi=1.18):
    noise = np.clip(np.exp(rng.normal(0, sd, len(mult))), lo, hi)
    return np.array([int(round(base * m * z)) for m, z in zip(mult, noise, strict=True)], np.int64)


def jitter(rng, base, n, rel=0.12):
    return base * rng.uniform(1 - rel, 1 + rel, n)


def seed_for(name: str, attempt: int = 0) -> int:
    return (zlib.crc32(name.encode()) + 7919 * attempt) % (2**32)


# --------------------------------------------------------------------------- metrics
# All windows are index ranges over the 320-session arrays. t = index of the evaluated day.
def range_pct(b: Bars, i: int) -> float:
    return (b.h[i] / b.l[i] - 1) * 100


def mean_range(b: Bars, start: int, end_incl: int) -> float:
    return float(np.mean([range_pct(b, i) for i in range(start, end_incl + 1)]))


def ema(c, n):
    out = np.full(len(c), np.nan)
    k = 2 / (n + 1)
    out[n - 1] = float(np.mean(c[:n]))
    for i in range(n, len(c)):
        out[i] = c[i] * k + out[i - 1] * (1 - k)
    return out


def adr(b: Bars, t: int, incl: bool = True) -> float:
    return mean_range(b, t - 19, t) if incl else mean_range(b, t - 20, t - 1)


def adv(b: Bars, t: int) -> float:
    return float(np.mean(b.v[t - 20 : t]))


def adv_dollars(b: Bars, t: int) -> float:
    return float(np.mean(b.c[t - 20 : t] * b.v[t - 20 : t]))


def ret(b: Bars, n: int, end: int) -> float:
    return (b.c[end] / b.c[end - n] - 1) * 100


def rs_score(b: Bars, t: int = T) -> float:
    return 0.4 * ret(b, 63, t) + 0.2 * ret(b, 126, t) + 0.2 * ret(b, 189, t) + 0.2 * ret(b, 252, t)


def brk_metrics(b: Bars, t: int = T, incl: bool = True) -> dict:
    """BRK rules 1-10 (RS separately). incl=True: windows end today; False: end yesterday.
    Base low: incl -> from the H bar; False -> from the bar after H."""
    w0, w1 = (t - 59, t) if incl else (t - 60, t - 1)
    li = w0 + int(np.argmin(b.l[w0 : w1 + 1]))
    hi = li + int(np.argmax(b.h[li : t + 1]))
    pivot = b.h[hi]
    move = (pivot / b.l[li] - 1) * 100
    base_sessions = t - hi
    bl_start = hi if incl else hi + 1
    base_low = float(np.min(b.l[bl_start : t + 1])) if bl_start <= t else float("nan")
    depth = (pivot - base_low) / pivot * 100
    a = adr(b, t, incl)
    contraction = (mean_range(b, t - 4, t) if incl else mean_range(b, t - 5, t - 1)) / a
    e9, e21 = ema(b.c, 9), ema(b.c, 21)
    trend = (b.c[t] > e9[t] or b.c[t] > e21[t]) and e21[t] > e21[t - 5]
    if incl:
        dry = float(np.mean(b.v[t - 4 : t + 1]) / np.mean(b.v[t - 49 : t + 1]))
    else:
        dry = float(np.mean(b.v[t - 5 : t]) / np.mean(b.v[t - 50 : t]))
    lower = pivot * (1 - 1.5 * a / 100)
    ext = (b.c[t] / e9[t] - 1) * 100
    return {
        "L_idx": li, "H_idx": hi, "L": float(b.l[li]), "pivot": float(pivot), "move": move,
        "base_sessions": base_sessions, "base_low": base_low, "depth": depth,
        "adr": a, "contraction": contraction, "trend": bool(trend),
        "ema9": float(e9[t]), "ema21": float(e21[t]), "ema21_5ago": float(e21[t - 5]),
        "dry": dry, "near_lower": lower, "ext": ext, "ext_limit": 2 * a,
        "pass": {
            "move": move >= 30,
            "base": 5 <= base_sessions <= 30,
            "depth": depth <= 20,
            "contraction": contraction < 0.7,
            "trend": bool(trend),
            "dry_up": dry < 1.0,
            "adr": a >= 4,
            "near_pivot": lower <= b.c[t] < pivot,
            "not_extended": ext <= 2 * a,
        },
    }


BRK_ORDER = ["move", "base", "depth", "contraction", "trend", "dry_up", "adr", "rs",
             "near_pivot", "not_extended"]


def ep_metrics(b: Bars, t: int = T) -> dict:
    pc = b.c[t - 1]
    gap = (b.o[t] / pc - 1) * 100
    cir = (b.c[t] - b.l[t]) / (b.h[t] - b.l[t])
    a = adv(b, t)
    return {
        "prev_close": float(pc), "open": float(b.o[t]), "high": float(b.h[t]),
        "low": float(b.l[t]), "close": float(b.c[t]), "gap": gap, "cir": cir,
        "close_mult": float(b.c[t] / pc), "volume": int(b.v[t]), "adv": a,
        "vol_mult": b.v[t] / a,
        "pass": {
            "gap": gap >= 8,
            "hold": b.c[t] >= pc * 1.05 and cir >= 0.5,
            "volume": b.v[t] >= 9_000_000 or b.v[t] >= 3 * a,
        },
    }


# --------------------------------------------------------------------------- designs
def run_series(rng, *, c_run0, c_h, run_len, n_base, pre_rel, run_noise=0.004, pre_noise=0.006):
    """Closes for indices 0..H (H = T - n_base): pre-history anchors relative to c_run0,
    then a geometric run from c_run0 (index H - run_len) to c_h (index H)."""
    h_idx = T - n_base
    r0 = h_idx - run_len
    anchors = [(i if i >= 0 else r0 + i, c_run0 * rel) for i, rel in pre_rel] + [(r0, c_run0)]
    pre = anchored_path(anchors, r0 + 1, rng, pre_noise)
    run = anchored_path([(0, c_run0), (run_len, c_h)], run_len + 1, rng, run_noise)
    return np.concatenate([pre[:-1], run]), r0, h_idx


def breakout(name, *, c_run0, c_h, run_len, base_rel, base_ranges, h_wick, pre_rel,
             pre_range, run_range, vol_base, vol_mult, run_noise=0.004, pre_noise=0.006,
             gap_sd=0.0025, base_gaps=None, base_wick=None):
    rng = np.random.default_rng(seed_for(name))
    n_base = len(base_rel)
    closes_to_h, r0, h_idx = run_series(rng, c_run0=c_run0, c_h=c_h, run_len=run_len,
                                        n_base=n_base, pre_rel=pre_rel, run_noise=run_noise,
                                        pre_noise=pre_noise)
    closes = np.concatenate([closes_to_h, c_h * np.array(base_rel)])
    ranges = np.concatenate([
        jitter(rng, pre_range, r0),
        jitter(rng, run_range, run_len),
        [h_wick * 2.2],
        np.array(base_ranges) / 100,
    ])
    gaps = np.full(N, np.nan)
    wick = np.full(N, np.nan)
    wick[h_idx] = 0.75  # most of the H bar's range is an upper wick: pivot sits above close
    if base_gaps is not None:
        for j, g in enumerate(base_gaps):
            if g is not None:
                gaps[h_idx + 1 + j] = g
    if base_wick is not None:
        for j, w in enumerate(base_wick):
            if w is not None:
                wick[h_idx + 1 + j] = w
    o, h, lo, c = build_bars(closes, ranges, rng, gaps=gaps, wick=wick, gap_sd=gap_sd)
    mult = np.concatenate([np.full(r0, vol_mult[0]), np.full(run_len + 1, vol_mult[1]),
                           np.full(n_base, vol_mult[2])])
    v = make_volume(vol_base, mult, rng)
    return Bars(o, h, lo, c, v)


def flat_then(name, *, anchors, noise, rng_range, vol_base, overrides_fn, vol_override_fn,
              gap_sd=0.0025):
    rng = np.random.default_rng(seed_for(name))
    closes = anchored_path(anchors, N, rng, noise)
    ranges = jitter(rng, rng_range, N)
    over = overrides_fn()
    o, h, lo, c = build_bars(closes, ranges, rng, overrides=over, gap_sd=gap_sd)
    v = make_volume(vol_base, np.ones(N), rng)
    b = Bars(o, h, lo, c, v)
    vol_override_fn(b)
    return b


PRE_STD = [(0, 0.86), (120, 0.92), (220, 0.97), (-15, 1.04)]


def design_named() -> dict[str, Bars]:
    bars: dict[str, Bars] = {}

    # QBRK: clean breakout, 10-session base, ~12.6% deep.
    bars["QBRK"] = breakout(
        "QBRK", c_run0=33.60, c_h=52.00, run_len=37, h_wick=0.019, pre_rel=PRE_STD,
        base_rel=[0.973, 0.944, 0.917, 0.904, 0.915, 0.933, 0.950, 0.962, 0.969, 0.979],
        base_ranges=[5.5, 5.5, 5.0, 4.5, 3.5, 3.0, 2.6, 2.4, 2.2, 2.0],
        pre_range=0.035, run_range=0.065, vol_base=1_500_000, vol_mult=(1.0, 1.5, 0.55))

    # QFAI: clean breakout, 12-session base, ~11% deep.
    bars["QFAI"] = breakout(
        "QFAI", c_run0=72.00, c_h=124.00, run_len=40, h_wick=0.015, pre_rel=PRE_STD,
        base_rel=[0.975, 0.950, 0.930, 0.915, 0.905, 0.910, 0.925, 0.940, 0.952, 0.960,
                  0.966, 0.972],
        base_ranges=[6.0, 5.5, 5.5, 5.0, 4.5, 4.0, 3.4, 3.0, 2.6, 2.4, 2.2, 2.1],
        pre_range=0.035, run_range=0.065, vol_base=900_000, vol_mult=(1.0, 1.4, 0.55))

    # QERN: clean breakout, 8-session base; earnings 4 sessions after the scan date.
    bars["QERN"] = breakout(
        "QERN", c_run0=46.00, c_h=74.00, run_len=34, h_wick=0.012, pre_rel=PRE_STD,
        base_rel=[0.970, 0.945, 0.930, 0.940, 0.952, 0.962, 0.968, 0.975],
        base_ranges=[5.5, 5.0, 4.5, 3.2, 2.6, 2.3, 2.1, 2.0],
        pre_range=0.035, run_range=0.065, vol_base=1_200_000, vol_mult=(1.0, 1.5, 0.55))

    # QLSE: loose, ~25%-deep base (fails depth and contraction).
    bars["QLSE"] = breakout(
        "QLSE", c_run0=30.00, c_h=48.00, run_len=36, h_wick=0.015, pre_rel=PRE_STD,
        base_rel=[0.950, 0.890, 0.830, 0.790, 0.775, 0.800, 0.835, 0.865, 0.890, 0.910,
                  0.925, 0.935],
        base_ranges=[7.0, 7.0, 7.0, 7.0, 7.0, 6.5, 6.5, 6.5, 6.5, 6.5, 6.5, 6.5],
        pre_range=0.035, run_range=0.065, vol_base=1_600_000, vol_mult=(1.0, 1.5, 0.6))

    # QVOL: tight base, but base volume above the 50-session mean (fails dry-up only).
    bars["QVOL"] = breakout(
        "QVOL", c_run0=40.00, c_h=64.00, run_len=37, h_wick=0.018, pre_rel=PRE_STD,
        base_rel=[0.972, 0.948, 0.930, 0.925, 0.935, 0.948, 0.958, 0.965, 0.970],
        base_ranges=[5.5, 5.0, 4.5, 4.0, 3.2, 2.7, 2.4, 2.2, 2.0],
        pre_range=0.035, run_range=0.065, vol_base=1_000_000, vol_mult=(0.9, 1.0, 1.6))

    # QMEG: mega cap, steady +35% advance with tiny ranges: ADR% < 2 (fails ADR only).
    bars["QMEG"] = breakout(
        "QMEG", c_run0=310.00, c_h=420.00, run_len=43, h_wick=0.004, pre_rel=PRE_STD,
        base_rel=[0.994, 0.985, 0.978, 0.976, 0.982, 0.988, 0.991, 0.994],
        base_ranges=[1.2, 1.1, 1.0, 0.9, 0.8, 0.75, 0.7, 0.65],
        pre_range=0.013, run_range=0.016, vol_base=6_000_000, vol_mult=(1.0, 1.3, 0.6),
        run_noise=0.0015, pre_noise=0.003, gap_sd=0.0008)

    # QTHN: QBRK's shape at ~$6 (fails universe price only).
    bars["QTHN"] = breakout(
        "QTHN", c_run0=4.03, c_h=6.24, run_len=37, h_wick=0.019, pre_rel=PRE_STD,
        base_rel=[0.973, 0.944, 0.917, 0.904, 0.915, 0.933, 0.950, 0.962, 0.969, 0.979],
        base_ranges=[5.5, 5.5, 5.0, 4.5, 3.5, 3.0, 2.6, 2.4, 2.2, 2.0],
        pre_range=0.035, run_range=0.065, vol_base=7_000_000, vol_mult=(1.0, 1.5, 0.55))

    # QEXT: valid base, then a 2-session low-volume ramp: close far above EMA9.
    #   base (13 sessions): 1 drop bar, 10 flat bars at ~0.85 x H close, 2 ramp bars.
    flat = [0.852, 0.849, 0.851, 0.848, 0.850, 0.852, 0.849, 0.851, 0.850, 0.850]
    bars["QEXT"] = breakout(
        "QEXT", c_run0=25.00, c_h=40.00, run_len=34, h_wick=0.010, pre_rel=PRE_STD,
        base_rel=[0.880, *flat, 0.920, 0.990],
        base_ranges=[6.0, 4.6, 4.6, 4.6, 4.6, 4.6, 4.6, 4.6, 2.2, 2.2, 2.2, 2.4, 4.3],
        base_gaps=[None] * 11 + [0.055, 0.035],
        base_wick=[None] + [0.75] * 10 + [None, None],
        pre_range=0.035, run_range=0.045, vol_base=1_400_000, vol_mult=(1.0, 1.4, 0.55))

    # ---------------------------------------------------------------- EP stocks (gap today)
    def ep_volume(mult):
        def f(b):
            b.v[T] = int(round(mult * adv(b, T)))
        return f

    # QNEG: slow decline then drift lower; gap +14% on earnings; 11 x ADV volume.
    bars["QNEG"] = flat_then(
        "QNEG", anchors=[(0, 52.0), (190, 42.6), (269, 42.0), (T - 1, 40.0)], noise=0.004,
        rng_range=0.025, vol_base=1_000_000,
        overrides_fn=lambda: {T: (45.60, 48.00, 45.00, 47.20)}, vol_override_fn=ep_volume(11.0))

    # QHOT: +85% in the 63 sessions before the gap; gap +10%, closes in the bottom 25%.
    def qhot():
        rng = np.random.default_rng(seed_for("QHOT"))
        closes = anchored_path([(0, 18.5), (T - 64, 20.0), (T - 1, 37.0)], N, rng, 0.004)
        ranges = jitter(rng, 0.04, N)
        o, h, lo, c = build_bars(closes, ranges, rng,
                                 overrides={T: (40.70, 41.50, 38.90, 39.30)})
        v = make_volume(1_500_000, np.ones(N), rng)
        b = Bars(o, h, lo, c, v)
        b.v[T] = int(round(4.0 * adv(b, T)))
        return b

    bars["QHOT"] = qhot()

    bars["QSYM"] = flat_then(
        "QSYM", anchors=[(0, 28.5), (160, 29.4), (T - 1, 30.0)], noise=0.005, rng_range=0.025,
        vol_base=1_200_000, overrides_fn=lambda: {T: (32.70, 33.60, 32.40, 33.30)},
        vol_override_fn=ep_volume(5.0))
    bars["QUNX"] = flat_then(
        "QUNX", anchors=[(0, 53.0), (160, 54.5), (T - 1, 55.0)], noise=0.005, rng_range=0.022,
        vol_base=800_000, overrides_fn=lambda: {T: (60.50, 62.00, 60.00, 61.40)},
        vol_override_fn=ep_volume(4.0))
    bars["QSML"] = flat_then(
        "QSML", anchors=[(0, 24.0), (160, 24.6), (T - 1, 25.0)], noise=0.005, rng_range=0.025,
        vol_base=1_500_000, overrides_fn=lambda: {T: (26.50, 27.40, 26.30, 27.10)},
        vol_override_fn=ep_volume(4.0))

    # ---------------------------------------------------------------- DEP stocks
    qdel_d = T - 9
    qdel_bars = [
        (33.00, 34.50, 32.60, 33.90),  # day 1 (gap +10%)
        (34.00, 34.90, 33.70, 34.30),
        (34.35, 35.30, 34.10, 34.80),
        (34.85, 35.70, 34.50, 35.20),
        (35.25, 36.00, 35.00, 35.60),  # post-gap high: highest close and highest high
        (35.50, 35.70, 35.00, 35.20),
        (35.20, 35.40, 34.90, 35.00),  # base low 34.90
        (35.05, 35.40, 34.95, 35.10),
        (35.15, 35.50, 35.05, 35.30),
        (35.30, 35.55, 35.10, 35.20),  # scan date
    ]
    qdel_vol = [None, 2.6, 2.0, 1.7, 1.5, 1.0, 0.9, 0.8, 0.8, 0.75]

    def qdel_vol_fn(b):
        b.v[qdel_d] = int(round(4.0 * adv(b, qdel_d)))
        base = adv(b, qdel_d)
        for j, m in enumerate(qdel_vol):
            if m is not None:
                b.v[qdel_d + j] = int(round(m * base))

    bars["QDEL"] = flat_then(
        "QDEL", anchors=[(0, 28.0), (200, 29.2), (qdel_d - 1, 30.0)], noise=0.004,
        rng_range=0.022, vol_base=1_500_000,
        overrides_fn=lambda: {qdel_d + j: x for j, x in enumerate(qdel_bars)},
        vol_override_fn=qdel_vol_fn)

    qfld_d = T - 8
    qfld_bars = [
        (49.50, 51.00, 48.80, 50.40),  # day 1 (gap +10%), low 48.80
        (50.50, 51.60, 50.10, 51.20),
        (51.30, 52.30, 51.00, 51.60),
        (51.40, 51.70, 50.40, 50.60),
        (50.50, 50.80, 49.80, 50.00),
        (49.90, 50.20, 49.30, 49.50),
        (49.50, 49.80, 48.90, 49.10),
        (49.10, 49.40, 48.70, 49.00),
        (48.90, 49.10, 48.00, 48.20),  # scan date: first close below the day-1 low
    ]
    qfld_vol = [None, 2.5, 1.8, 1.4, 1.2, 1.1, 1.0, 1.0, 1.3]

    def qfld_vol_fn(b):
        b.v[qfld_d] = int(round(4.0 * adv(b, qfld_d)))
        base = adv(b, qfld_d)
        for j, m in enumerate(qfld_vol):
            if m is not None:
                b.v[qfld_d + j] = int(round(m * base))

    bars["QFLD"] = flat_then(
        "QFLD", anchors=[(0, 42.0), (200, 43.8), (qfld_d - 1, 45.0)], noise=0.004,
        rng_range=0.022, vol_base=1_100_000,
        overrides_fn=lambda: {qfld_d + j: x for j, x in enumerate(qfld_bars)},
        vol_override_fn=qfld_vol_fn)

    # QQQ (ETF, index trend only): steady uptrend.
    rng = np.random.default_rng(seed_for("QQQ"))
    closes = anchored_path([(0, 440.0), (160, 470.0), (T, 525.0)], N, rng, 0.003)
    o, h, lo, c = build_bars(closes, jitter(rng, 0.011, N), rng, gap_sd=0.001)
    bars["QQQ"] = Bars(o, h, lo, c, make_volume(40_000_000, np.ones(N), rng))
    return bars


DEP_DAY1 = {"QDEL": T - 9, "QFLD": T - 8}


# --------------------------------------------------------------------------- fillers
SECTORS = [
    ("Technology", "7372"), ("Health Care", "2834"), ("Financials", "6022"),
    ("Industrials", "3560"), ("Consumer Discretionary", "5651"), ("Consumer Staples", "2080"),
    ("Energy", "1311"), ("Utilities", "4911"), ("Materials", "2800"),
    ("Communication Services", "4813"), ("Real Estate", "6798"),
]
N_FILLERS = 64
FILLER_RS_MAX = 12.0  # every filler RS score stays below this (breakouts are far above)


def filler_ticker(i: int) -> str:
    a = "ABCDEFGHJKLMNPRSTUVWXYZ"
    return "F" + a[i // (len(a) ** 2) % len(a)] + a[i // len(a) % len(a)] + a[i % len(a)]


def filler_checks(b: Bars) -> dict:
    """Independent checks that a filler cannot qualify for anything (bounds are stricter
    than the SPEC thresholds and cover both window readings)."""
    day = [abs(b.c[i] / b.c[i - 1] - 1) * 100 for i in range(1, N)]
    gap = [abs(b.o[i] / b.c[i - 1] - 1) * 100 for i in range(1, N)]
    hl60 = (np.max(b.h[T - 60 :]) / np.min(b.l[T - 60 :]) - 1) * 100
    ret_at_h = max(
        (max(b.h[i], b.c[i]) / min(b.c[i - 126], b.c[i - 127]) - 1) * 100
        for i in range(T - 65, T + 1)
    )
    vs_52w_low = b.c[T] / np.min(b.l[T - 252 :])
    vol_adv = max(b.v[i] / adv(b, i) for i in range(20, N))
    return {
        "max_abs_day_change_pct": max(day),
        "max_abs_gap_pct": max(gap),
        "hl_move_61_pct": hl60,
        "max_ret126_at_high_pct": ret_at_h,
        "close_vs_52w_low": vs_52w_low,
        "max_vol_adv": vol_adv,
        "rs_score": rs_score(b),
        "prior_close": float(b.c[T - 1]),
        "adv_dollars": adv_dollars(b, T),
    }


FILLER_LIMITS = {
    "max_abs_day_change_pct": 3.5,
    "max_abs_gap_pct": 3.5,
    "hl_move_61_pct": 22.0,
    "max_ret126_at_high_pct": 22.0,
    "close_vs_52w_low": 1.25,
    "max_vol_adv": 1.8,
    "rs_score": FILLER_RS_MAX,
}


def filler_ok(m: dict) -> bool:
    return (all(m[k] < v for k, v in FILLER_LIMITS.items())
            and m["prior_close"] >= 12 and m["adv_dollars"] >= 25e6)


def make_filler(i: int) -> tuple[Bars, int, dict]:
    name = filler_ticker(i)
    for attempt in range(200):
        rng = np.random.default_rng(seed_for(name, attempt))
        p0 = float(np.exp(rng.uniform(np.log(15), np.log(300))))
        sigma = rng.uniform(0.006, 0.010)
        phi = 0.965
        drift = rng.uniform(-0.0001, 0.0004)
        x = 0.0
        lp = []
        for t in range(N):
            x = phi * x + float(np.clip(rng.normal(0, sigma), -0.025, 0.025))
            lp.append(math.log(p0) + drift * t + x)
        closes = np.exp(np.array(lp))
        ranges = jitter(rng, rng.uniform(0.016, 0.028), N, rel=0.25)
        o, h, lo, c = build_bars(closes, ranges, rng, gap_sd=0.003)
        adv_target = rng.uniform(30e6, 150e6)
        v = make_volume(adv_target / p0, np.ones(N), rng, sd=0.12, lo=0.75, hi=1.30)
        b = Bars(o, h, lo, c, v)
        m = filler_checks(b)
        if filler_ok(m):
            return b, attempt, m
    raise RuntimeError(f"no valid filler for {name}")


# --------------------------------------------------------------------------- metadata
NAMED_META = {
    "QBRK": ("QBRK Robotics Inc", "NASDAQ", 4_200_000_000, "3559", "Industrials", "CS"),
    "QFAI": ("QFAI Semiconductor Corp", "NASDAQ", 18_500_000_000, "3674", "Technology", "CS"),
    "QERN": ("QERN Software Inc", "NYSE", 7_800_000_000, "7372", "Technology", "CS"),
    "QLSE": ("QLSE Apparel Group", "NYSE", 2_300_000_000, "5651", "Consumer Discretionary",
             "CS"),
    "QVOL": ("QVOL Energy Systems", "NYSE", 5_100_000_000, "1311", "Energy", "CS"),
    "QMEG": ("QMEG Platforms Inc", "NASDAQ", 450_000_000_000, "7370",
             "Communication Services", "CS"),
    "QTHN": ("QTHN Biosciences Inc", "NASDAQ", 850_000_000, "2836", "Health Care", "CS"),
    "QEXT": ("QEXT Materials Corp", "NYSE", 3_400_000_000, "2800", "Materials", "CS"),
    "QNEG": ("QNEG Data Systems Inc", "NASDAQ", 1_600_000_000, "7372", "Technology", "CS"),
    "QHOT": ("QHOT Therapeutics Inc", "NASDAQ", 2_900_000_000, "2834", "Health Care", "CS"),
    "QSYM": ("QSYM Cloud Corp", "NASDAQ", 1_100_000_000, "7372", "Technology", "CS"),
    "QUNX": ("QUNX Power & Light Co", "NYSE", 4_400_000_000, "4911", "Utilities", "CS"),
    "QSML": ("QSML Machinery Inc", "NYSE", 1_300_000_000, "3560", "Industrials", "CS"),
    "QDEL": ("QDEL Consumer Brands Inc", "NYSE", 2_100_000_000, "2080", "Consumer Staples",
             "CS"),
    "QFLD": ("QFLD Financial Corp", "NYSE", 3_000_000_000, "6022", "Financials", "CS"),
}
NAMED = list(NAMED_META)
BRK_SHAPED = ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT"]
EP_TODAY = ["QNEG", "QHOT", "QSYM", "QUNX", "QSML"]


def cik_for(ticker: str) -> str:
    return f"{(zlib.crc32(ticker.encode()) % 9_000_000) + 1_000_000:010d}"


# --------------------------------------------------------------------------- design checks
def designed_brk_failures(b: Bars, rs_ok: bool) -> list[list[str]]:
    out = []
    for incl in (True, False):
        m = brk_metrics(b, T, incl)
        p = dict(m["pass"])
        p["rs"] = rs_ok
        out.append([k for k in BRK_ORDER if not p[k]])
    return out


def universe_pass(b: Bars, meta) -> dict:
    return {
        "price": b.c[T - 1] >= 10 and b.c[T] >= 10,
        "adv_dollars": adv_dollars(b, T) >= 20e6,
        "market_cap": meta[2] >= 300e6,
        "type": meta[5] in ("CS", "ADRC"),
    }


def check_designs(bars, fillers, rs_pct_below):
    problems = []
    expect_brk = {
        "QBRK": [], "QFAI": [], "QERN": [], "QVOL": ["dry_up"], "QMEG": ["adr"],
        "QEXT": ["not_extended"], "QTHN": [], "QLSE": ["depth", "contraction"],
    }
    for tkr, exp in expect_brk.items():
        rs_ok = True if tkr == "QTHN" else rs_pct_below[tkr] >= 85
        for got in designed_brk_failures(bars[tkr], rs_ok):
            if got != exp:
                problems.append(f"{tkr}: BRK failures {got} != {exp}")
        for incl in (True, False):
            m = brk_metrics(bars[tkr], T, incl)
            if not 6 <= m["base_sessions"] <= 13:
                problems.append(f"{tkr}: base sessions {m['base_sessions']} (VCP/LBO guard)")
    for tkr in NAMED:
        up = universe_pass(bars[tkr], NAMED_META[tkr])
        want = {k: not (tkr == "QTHN" and k == "price") for k in up}
        if up != want:
            problems.append(f"{tkr}: universe {up}")
    # EP stocks today.
    exp_ep = {"QNEG": [], "QHOT": ["hold"], "QSYM": [], "QUNX": [], "QSML": ["gap"]}
    for tkr, exp in exp_ep.items():
        m = ep_metrics(bars[tkr], T)
        got = [k for k in ("gap", "hold", "volume") if not m["pass"][k]]
        if got != exp:
            problems.append(f"{tkr}: EP failures {got} != {exp}")
        b = bars[tkr]
        if b.h[T] <= np.max(b.h[T - 70 : T]):
            problems.append(f"{tkr}: gap-day high is not the 70-session high")
    # QHOT close-in-range in the bottom quarter, and close still >= 1.05 x prev.
    mh = ep_metrics(bars["QHOT"])
    if not (mh["cir"] < 0.25 and mh["close_mult"] >= 1.05):
        problems.append("QHOT hold design")
    if not (ret(bars["QHOT"], 63, T - 1) > 50 and ret(bars["QHOT"], 62, T - 1) > 50):
        problems.append("QHOT not EXTENDED")
    # QNEG neglect + volume.
    nb = bars["QNEG"]
    if not (-30 <= ret(nb, 126, T - 1) <= 20 and -30 <= ret(nb, 127, T - 1) <= 20):
        problems.append("QNEG neglect r126")
    if max(nb.v[i] / adv(nb, i) for i in range(T - 60, T)) >= 1.6:
        problems.append("QNEG neglect volume")
    if max(nb.v[T - 60 : T]) >= 1.6 * adv(nb, T):
        problems.append("QNEG neglect volume vs ADV(T)")
    e50, e200 = ema(nb.c, 50), ema(nb.c, 200)
    if not (nb.c[T - 1] < e50[T - 1] and e50[T - 1] < e200[T - 1]):
        problems.append("QNEG neglect EMA")
    m = ep_metrics(nb)
    if not (m["volume"] >= 9_000_000 and abs(m["vol_mult"] - 11) < 0.01):
        problems.append("QNEG volume")
    # No unintended gaps >= 8% anywhere (only designed EP days); DEP day-1 gaps only.
    allowed = {(t, T) for t in EP_TODAY} | {(t, d) for t, d in DEP_DAY1.items()}
    for tkr in NAMED:
        b = bars[tkr]
        for i in range(1, N):
            if b.o[i] / b.c[i - 1] - 1 >= 0.04 and (tkr, i) not in allowed and not (
                tkr == "QEXT" and i in (T - 1, T)
            ):
                problems.append(f"{tkr}: unexpected gap {b.o[i] / b.c[i - 1] - 1:.3f} at {i}")
    # DEP stocks.
    for tkr, d in DEP_DAY1.items():
        b = bars[tkr]
        m = ep_metrics(b, d)
        if any(not v for v in m["pass"].values()):
            problems.append(f"{tkr}: day-1 EP fails {m['pass']}")
        for incl in (True, False):
            if brk_metrics(b, T, incl)["move"] >= 27:
                problems.append(f"{tkr}: BRK move too close to 30%")
    q = dep_metrics(bars["QDEL"], DEP_DAY1["QDEL"])
    if not (q["depth"] <= 15 and q["last3"] < 0.7 * q["ref"] and q["last3"] < 0.7 * q["ref_ex1"]
            and bars["QDEL"].c[T] < q["base_high"] and q["min_close_after"] >= q["day1_low"]
            and q["base_low"] == q["base_low_incl_p"]):
        problems.append(f"QDEL dep {q}")
    f = bars["QFLD"]
    d = DEP_DAY1["QFLD"]
    if not (f.c[T] < f.l[d] and min(f.c[d + 1 : T]) >= f.l[d]):
        problems.append("QFLD failure design")
    # Movers guard for non-EP named stocks today.
    for tkr in [*BRK_SHAPED, "QDEL", "QFLD"]:
        b = bars[tkr]
        if b.v[T] >= 2 * adv(b, T):
            problems.append(f"{tkr}: volume >= 2 x ADV today")
    for tkr, (_, _, m) in fillers.items():
        if not filler_ok(m):
            problems.append(f"filler {tkr} {m}")
    return problems


def dep_metrics(b: Bars, d: int) -> dict:
    p = d + 1 + int(np.argmax(b.c[d + 1 : T + 1]))
    base_high = float(b.h[p])
    base_low = float(np.min(b.l[p + 1 : T + 1]))
    return {
        "day1": d, "p": p, "sessions_since_day1": T - d, "base_sessions": T - p,
        "base_high": base_high, "highest_close": float(b.c[p]),
        "max_high_since_day1": float(np.max(b.h[d : T + 1])),
        "base_low": base_low, "base_low_incl_p": float(np.min(b.l[p : T + 1])),
        "depth": (base_high - base_low) / base_high * 100,
        "last3": mean_range(b, T - 2, T),
        "ref": mean_range(b, d, p), "ref_ex1": mean_range(b, d + 1, p),
        "day1_low": float(b.l[d]), "day1_high": float(b.h[d]),
        "min_close_after": float(np.min(b.c[d + 1 : T + 1])),
    }


# --------------------------------------------------------------------------- outputs
def fmt(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}"


def write_csv(path: Path, b: Bars):
    lines = ["date,open,high,low,close,volume"]
    for i in range(N):
        lines.append(f"{DATES[i]},{b.o[i]:.2f},{b.h[i]:.2f},{b.l[i]:.2f},{b.c[i]:.2f},"
                     f"{int(b.v[i])}")
    path.write_text("\n".join(lines) + "\n")


def dv(entries, ticker, metric, value, params=None, tol=0.005, op=None, threshold=None,
       expect=None, note=""):
    e = {"ticker": ticker, "metric": metric, "params": params or {},
         "value": round(float(value), 6), "tol": tol}
    if op is not None:
        thr = float(threshold) if not float(threshold).is_integer() else int(threshold)
        e |= {"op": op, "threshold": thr, "expect": bool(expect)}
    if note:
        e["note"] = note
    entries.append(e)


def main(out: Path = HERE) -> None:
    bars = design_named()
    fillers = {}
    for i in range(N_FILLERS):
        b, attempt, m = make_filler(i)
        fillers[filler_ticker(i)] = (b, attempt, m)

    # Universe metadata.
    universe = []
    for tkr in NAMED:
        name, exch, cap, sic, sector, typ = NAMED_META[tkr]
        universe.append({"ticker": tkr, "cik": cik_for(tkr), "name": name, "type": typ,
                         "exchange": exch, "market_cap": cap, "sic": sic, "sector": sector})
    universe.append({"ticker": "QQQ", "cik": cik_for("QQQ"), "name": "Invesco QQQ Trust",
                     "type": "ETF", "exchange": "NASDAQ", "market_cap": None, "sic": None,
                     "sector": None})
    filler_meta = {}
    for i, tkr in enumerate(fillers):
        sector, sic = SECTORS[i % len(SECTORS)]
        rng = np.random.default_rng(seed_for(tkr + "-meta"))
        cap = int(round(float(np.exp(rng.uniform(np.log(1.0e9), np.log(60e9)))), -6))
        typ = "ADRC" if i % 16 == 5 else "CS"
        exch = "NYSE" if i % 2 else "NASDAQ"
        filler_meta[tkr] = (f"Filler {tkr} Holdings", exch, cap, sic, sector, typ)
        universe.append({"ticker": tkr, "cik": cik_for(tkr), "name": f"Filler {tkr} Holdings",
                         "type": typ, "exchange": exch, "market_cap": cap, "sic": sic,
                         "sector": sector})

    # RS within the universe (everything that passes §4).
    all_bars = {**bars, **{k: v[0] for k, v in fillers.items()}}
    meta_all = {**NAMED_META, **filler_meta}
    members = [t for t in all_bars if t != "QQQ" and all(universe_pass(all_bars[t],
                                                                       meta_all[t]).values())]
    scores = {t: rs_score(all_bars[t]) for t in members}
    rs_pct_below = {t: 100 * sum(1 for u in members if scores[u] < scores[t]) / len(members)
                    for t in members}

    problems = check_designs(bars, fillers, rs_pct_below)
    if problems:
        for p in problems:
            print("DESIGN PROBLEM:", p)
        raise SystemExit(1)

    (out / "bars").mkdir(parents=True, exist_ok=True)
    (out / "cases").mkdir(parents=True, exist_ok=True)
    for tkr, b in all_bars.items():
        write_csv(out / "bars" / f"{tkr}.csv", b)

    def dump(name, obj):
        (out / name).write_text(json.dumps(obj, indent=2, sort_keys=False) + "\n")

    dump("universe.json", universe)
    dump("earnings.json", earnings_entries())
    dump("financials.json", FINANCIALS)
    dump("news.json", NEWS)
    dump("filings_8k.json", filings())
    dump("classifier.json", CLASSIFIER)

    documented, cases = document(bars, fillers, scores, rs_pct_below, members)
    expected = {
        "schema_version": 1,
        "scan_date": SCAN_DATE,
        "sessions": N,
        "conventions": CONVENTIONS,
        "named": NAMED,
        "fillers": list(fillers),
        "index_etf": "QQQ",
        "universe_members": sorted(members),
        "expected_dry_run": EXPECTED_DRY_RUN,
        "documented_values": documented,
    }
    dump("expected.json", expected)
    for tkr, text in cases.items():
        (out / "cases" / f"{tkr}.md").write_text(text)
    print(f"wrote {len(all_bars)} bar files, {len(fillers)} fillers, "
          f"{len(documented)} documented values, {len(members)} universe members")


# --------------------------------------------------------------------------- catalysts
def earnings_entries():
    d = {t: DATES[i] for t, i in DEP_DAY1.items()}
    return [
        {"symbol": "QNEG", "date": SCAN_DATE, "hour": "bmo", "epsActual": 0.62,
         "epsEstimate": 0.45, "revenueActual": 412_000_000, "revenueEstimate": 385_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QDEL", "date": d["QDEL"], "hour": "bmo", "epsActual": 0.88,
         "epsEstimate": 0.71, "revenueActual": 640_000_000, "revenueEstimate": 602_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QFLD", "date": d["QFLD"], "hour": "bmo", "epsActual": 1.41,
         "epsEstimate": 1.22, "revenueActual": 515_000_000, "revenueEstimate": 498_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QERN", "date": FUTURE[3], "hour": "amc", "epsActual": None,
         "epsEstimate": 1.10, "revenueActual": None, "revenueEstimate": 905_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QBRK", "date": FUTURE[27], "hour": "amc", "epsActual": None,
         "epsEstimate": 0.54, "revenueActual": None, "revenueEstimate": 310_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QFAI", "date": FUTURE[28], "hour": "bmo", "epsActual": None,
         "epsEstimate": 2.05, "revenueActual": None, "revenueEstimate": 1_450_000_000,
         "quarter": 3, "year": 2026},
        {"symbol": "QMEG", "date": FUTURE[21], "hour": "amc", "epsActual": None,
         "epsEstimate": 4.80, "revenueActual": None, "revenueEstimate": 61_000_000_000,
         "quarter": 3, "year": 2026},
    ]


FINANCIALS = {
    "QNEG": {"epsGrowthQuarterlyYoy": 150.0, "revenueGrowthQuarterlyYoy": 40.0},
    "QDEL": {"epsGrowthQuarterlyYoy": 45.0, "revenueGrowthQuarterlyYoy": 18.0},
    "QFLD": {"epsGrowthQuarterlyYoy": 12.0, "revenueGrowthQuarterlyYoy": 8.0},
    "QHOT": {"epsGrowthQuarterlyYoy": 20.0, "revenueGrowthQuarterlyYoy": 10.0},
    "QSYM": {"epsGrowthQuarterlyYoy": 5.0, "revenueGrowthQuarterlyYoy": 3.0},
    "QUNX": {"epsGrowthQuarterlyYoy": 4.0, "revenueGrowthQuarterlyYoy": 2.0},
    "QSML": {"epsGrowthQuarterlyYoy": 8.0, "revenueGrowthQuarterlyYoy": 6.0},
}

NEWS = [
    {"id": "news-qneg-20260925", "tickers": ["QNEG"], "published_utc": "2026-09-25T11:05:00Z",
     "title": "QNEG Data Systems beats third-quarter estimates and raises full-year outlook",
     "description": "QNEG reported Q3 EPS of $0.62 versus $0.45 expected and raised its "
                    "fiscal 2026 revenue guidance to $1.60-$1.65 billion from $1.45-$1.50 "
                    "billion.",
     "insights": [{"ticker": "QNEG", "sentiment": "positive",
                   "sentiment_reasoning": "Earnings beat and raised guidance."}]},
    {"id": "news-qhot-20260925", "tickers": ["QHOT"], "published_utc": "2026-09-25T12:10:00Z",
     "title": "QHOT Therapeutics receives FDA approval for lead oncology drug",
     "description": "The FDA approved QHOT-101 for second-line treatment.",
     "insights": [{"ticker": "QHOT", "sentiment": "positive",
                   "sentiment_reasoning": "Regulatory approval of the lead product."}]},
    {"id": "news-qsml-20260925", "tickers": ["QSML"], "published_utc": "2026-09-25T11:45:00Z",
     "title": "QSML Machinery wins $120 million multi-year equipment contract",
     "description": "QSML was awarded a $120 million contract over three years.",
     "insights": [{"ticker": "QSML", "sentiment": "positive",
                   "sentiment_reasoning": "Large new contract."}]},
]


def filings():
    d = {t: DATES[i] for t, i in DEP_DAY1.items()}
    return [
        {"accession_number": "0001900001-26-000101", "cik": cik_for("QNEG"),
         "tickers": ["QNEG"], "filing_date": SCAN_DATE, "items": ["2.02", "7.01", "9.01"],
         "primary_category": "Results of Operations and Financial Condition",
         "supporting_text": "QNEG Data Systems reported third-quarter revenue of $412 million "
                            "and diluted EPS of $0.62. The company raises its fiscal 2026 "
                            "revenue guidance to $1.60-$1.65 billion from $1.45-$1.50 "
                            "billion."},
        {"accession_number": "0001900002-26-000057", "cik": cik_for("QDEL"),
         "tickers": ["QDEL"], "filing_date": d["QDEL"], "items": ["2.02", "9.01"],
         "primary_category": "Results of Operations and Financial Condition",
         "supporting_text": "QDEL Consumer Brands reported third-quarter revenue of $640 "
                            "million and diluted EPS of $0.88. Full-year outlook is "
                            "reaffirmed."},
        {"accession_number": "0001900003-26-000088", "cik": cik_for("QFLD"),
         "tickers": ["QFLD"], "filing_date": d["QFLD"], "items": ["2.02", "9.01"],
         "primary_category": "Results of Operations and Financial Condition",
         "supporting_text": "QFLD Financial reported third-quarter revenue of $515 million "
                            "and diluted EPS of $1.41. Full-year outlook is reaffirmed."},
    ]


CLASSIFIER = {
    "news-qneg-20260925": {"label": "guidance", "guidance": "raised",
                           "numbers": {"eps_actual": 0.62, "eps_estimate": 0.45,
                                       "fy_revenue_guidance_low": 1_600_000_000,
                                       "fy_revenue_guidance_high": 1_650_000_000}},
    "0001900001-26-000101": {"label": "guidance", "guidance": "raised",
                             "numbers": {"revenue": 412_000_000, "eps": 0.62,
                                         "fy_revenue_guidance_low": 1_600_000_000,
                                         "fy_revenue_guidance_high": 1_650_000_000}},
    "news-qhot-20260925": {"label": "fda", "guidance": None, "numbers": {}},
    "news-qsml-20260925": {"label": "contract", "guidance": None,
                           "numbers": {"contract_value": 120_000_000}},
    "0001900002-26-000057": {"label": "guidance", "guidance": "maintained",
                             "numbers": {"revenue": 640_000_000, "eps": 0.88}},
    "0001900003-26-000088": {"label": "guidance", "guidance": "maintained",
                             "numbers": {"revenue": 515_000_000, "eps": 1.41}},
}

CONVENTIONS = {
    "index": "t = scan-date index (319, the last row). Offsets are relative to t.",
    "range_pct": "high/low - 1, in percent",
    "adv": "mean volume over rows t-20..t-1 (prior 20 sessions, excluding today); "
           "adv_dollars = mean(close*volume) over the same rows",
    "adr_pct": "params.today=incl: mean range_pct over t-19..t; excl: over t-20..t-1",
    "brk_move_pct": "L = lowest low (first occurrence) in t-59..t (incl) or t-60..t-1 "
                    "(excl); H = highest high (first occurrence) from L through t; H/L - 1",
    "brk_base_sessions": "t - index(H)",
    "brk_depth_pct": "pivot = high[H]; base_low = min low over H..t (incl) or H+1..t "
                     "(excl); (pivot - base_low)/pivot",
    "brk_contraction_ratio": "mean range_pct over the last 5 / ADR (both incl or both excl)",
    "dryup_ratio": "mean volume last 5 / mean volume last 50 (incl: ending t; excl: ending "
                   "t-1)",
    "ema": "k = 2/(n+1), seeded with the SMA of the first n closes of the file",
    "ema21_rising_delta": "EMA21[t] - EMA21[t-5] (> 0 = rising)",
    "near_pivot_lower": "pivot * (1 - 1.5 * ADR%/100)",
    "ext_pct": "(close/EMA9 - 1) in percent; limit = 2 * ADR%",
    "rs_score": "0.4 r63 + 0.2 r126 + 0.2 r189 + 0.2 r252, rN = close[t]/close[t-N] - 1 (%)",
    "rs_pct_below": "100 * (# universe members with a strictly lower RS score) / "
                    "(# universe members). >= 85 means RS rank >= 70 under any percentile "
                    "convention",
    "gap_pct": "open[t]/close[t-1] - 1 (%)",
    "close_in_range": "(close - low)/(high - low)",
    "volume_adv_mult": "volume[t] / ADV(t)",
    "neglect": "measured on t-1 (before the gap): ret126 = close[t-1]/close[t-127] - 1; "
               "max_vol_adv_ratio = max over rows t-60..t-1 of volume[i]/ADV(i)",
    "dep": "day1 = gap day; p = row of the highest close after day1; base = rows p+1..t; "
           "base_high = high[p]; depth = (base_high - min low over p+1..t)/base_high; "
           "last3 = mean range_pct over t-2..t; ref = mean range_pct over day1..p",
}

EXPECTED_DRY_RUN = {
    "scan_date": SCAN_DATE,
    "alerts": [
        {"ticker": "QBRK", "strategy": "BRK", "state": "PAPER", "tags": []},
        {"ticker": "QFAI", "strategy": "BRK", "state": "PAPER", "tags": []},
        {"ticker": "QNEG", "strategy": "EP2", "state": "PAPER",
         "tags": ["9M", "BIG GROWTH", "NEGLECTED"]},
        {"ticker": "QDEL", "strategy": "DEP", "state": "PAPER", "tags": []},
        {"ticker": "QERN", "strategy": "BRK", "state": "PAPER", "tags": ["EARNINGS SOON"]},
    ],
    "rejected": {
        "QLSE": {"BRK": ["depth", "contraction"]},
        "QVOL": {"BRK": ["dry_up"]},
        "QMEG": {"BRK": ["adr"]},
        "QEXT": {"BRK": ["not_extended"]},
        "QTHN": {"UNIVERSE": ["price"]},
    },
    "forming": ["QVOL", "QLSE"],
    "movers": None,
    "ep": {
        "QNEG": {"status": "CONFIRMED", "catalyst": "EARNINGS",
                 "tags": ["9M", "BIG GROWTH", "NEGLECTED"], "failed_rule": None},
        "QHOT": {"status": "REJECTED", "catalyst": None, "tags": ["EXTENDED"],
                 "failed_rule": "hold"},
        "QSYM": {"status": "LISTED", "catalyst": "SYMPATHY", "tags": [], "failed_rule": None},
        "QUNX": {"status": "LISTED", "catalyst": "UNEXPLAINED", "tags": [],
                 "failed_rule": None},
        "QSML": {"status": "REJECTED", "catalyst": None, "tags": [], "failed_rule": "gap"},
    },
    "dep": {"QDEL": "BASE READY", "QFLD": "FAILED"},
    "notes": {
        "alerts": "Asserted: QBRK, QFAI, QERN have PAPER BRK alerts, QERN after QBRK and "
                  "QFAI, QERN tagged EARNINGS SOON; QNEG has an EP2 alert; QDEL has a DEP "
                  "alert; QFLD has no DEP alert; QTHN has no alert; every alert ticker is a "
                  "named stock. Relative order of the other alerts is not asserted. Whether "
                  "QSYM/QUNX (SYMPATHY/UNEXPLAINED, 'listed, not tracked') also appear as "
                  "blocked EP2 alerts is not asserted.",
        "rejected": "Asserted exactly: QVOL ['dry_up'], QMEG ['adr'], QEXT ['not_extended'], "
                    "QTHN {'UNIVERSE': ['price']}. QLSE: 'depth' in the BRK list (its design "
                    "also fails contraction).",
        "forming": "Asserted: QLSE in forming. QVOL also qualifies (passes run-up and base, "
                   "fails only dry-up). Order not asserted.",
        "movers": "Not asserted for EP-shaped stocks (QHOT, QSML, QSYM, QUNX, QNEG may be "
                  "MOVERS depending on the 'not an EP today' reading). No filler and no "
                  "breakout/DEP-shaped stock is a mover.",
        "ep": "Asserted: status, catalyst (QNEG, QSYM, QUNX), failed_rule, and the listed "
              "tags as a subset. 'catalyst': null means not asserted.",
        "dep": "Asserted: QDEL BASE READY, QFLD FAILED. QNEG (confirmed EP today) may also "
               "appear as TRACKING; not asserted.",
    },
}


# --------------------------------------------------------------------------- documentation
def document(bars, fillers, scores, rs_pct_below, members):
    E: list = []
    cases: dict[str, str] = {}
    n_members = len(members)

    def universe_lines(tkr, b):
        meta = NAMED_META[tkr]
        pc = b.c[T - 1]
        ad = adv_dollars(b, T)
        dv(E, tkr, "prior_close", pc, op=">=", threshold=10, expect=tkr != "QTHN")
        dv(E, tkr, "adv_dollars", ad, tol=1.0, op=">=", threshold=20e6, expect=True)
        return [
            "## Universe (§4)",
            f"- prior close = {pc:.2f} {'≥' if pc >= 10 else '<'} $10 → "
            f"{'pass' if pc >= 10 else 'FAIL (price)'}",
            f"- ADV$ (rows t-20..t-1, excl. today) = ${ad / 1e6:,.2f}M ≥ $20M → pass",
            f"- market cap = ${meta[2] / 1e9:,.2f}B ≥ $0.30B → pass; type {meta[5]}; "
            f"exchange {meta[1]}; sector {meta[4]} (SIC {meta[3]})",
        ]

    for tkr in [*BRK_SHAPED, "QTHN"]:
        b = bars[tkr]
        lines = [f"# {tkr} — synthetic fixture", ""]
        lines += [CASE_TEXT[tkr], ""]
        lines += universe_lines(tkr, b)
        lines += ["", "## BRK rules on the scan date (§8.1)",
                  "Values for the `incl` reading (windows end today); the `excl` reading "
                  "(windows end yesterday, base low from the bar after H) gives the same "
                  "pass/fail and is listed in expected.json.", ""]
        for incl in (True, False):
            tag = "incl" if incl else "excl"
            m = brk_metrics(b, T, incl)
            p = {"today": tag}
            dv(E, tkr, "brk_move_pct", m["move"], p, op=">=", threshold=30,
               expect=m["pass"]["move"])
            dv(E, tkr, "brk_base_sessions", m["base_sessions"], p, tol=0, op=">=",
               threshold=5, expect=True)
            dv(E, tkr, "brk_base_sessions", m["base_sessions"], p, tol=0, op="<=",
               threshold=13, expect=True,
               note="<= 13 keeps VCP (base >= 15) and LBO (31-65) out under either count")
            dv(E, tkr, "brk_pivot", m["pivot"], p)
            dv(E, tkr, "brk_depth_pct", m["depth"], p, op="<=", threshold=20,
               expect=m["pass"]["depth"])
            dv(E, tkr, "adr_pct", m["adr"], p, op=">=", threshold=4, expect=m["pass"]["adr"])
            dv(E, tkr, "brk_contraction_ratio", m["contraction"], p, tol=0.0005, op="<",
               threshold=0.7, expect=m["pass"]["contraction"])
            dv(E, tkr, "dryup_ratio", m["dry"], p, tol=0.0005, op="<", threshold=1.0,
               expect=m["pass"]["dry_up"])
            dv(E, tkr, "near_pivot_margin_pct", (b.c[T] / m["near_lower"] - 1) * 100, p,
               op=">=", threshold=0, expect=True)
            dv(E, tkr, "pct_below_pivot", (1 - b.c[T] / m["pivot"]) * 100, p, op=">",
               threshold=0, expect=True)
            dv(E, tkr, "ext_minus_limit_pct", m["ext"] - m["ext_limit"], p, op="<=",
               threshold=0, expect=m["pass"]["not_extended"])
            if incl:
                dv(E, tkr, "ext_pct", m["ext"])
                dv(E, tkr, "ema", m["ema9"], {"n": 9, "offset": 0})
                dv(E, tkr, "ema", m["ema21"], {"n": 21, "offset": 0})
                dv(E, tkr, "ema21_rising_delta", m["ema21"] - m["ema21_5ago"], op=">",
                   threshold=0, expect=True)
                c = b.c[T]
                lines += [
                    f"1. **move**: L = low {m['L']:.2f} on {DATES[m['L_idx']]} (row "
                    f"{m['L_idx']}), H = high {m['pivot']:.2f} on {DATES[m['H_idx']]} (row "
                    f"{m['H_idx']}); {m['pivot']:.2f}/{m['L']:.2f} − 1 = {m['move']:.2f}% "
                    f"{'≥' if m['move'] >= 30 else '<'} 30% → {pf(m['pass']['move'])}",
                    f"2. **base**: t − H = {T} − {m['H_idx']} = {m['base_sessions']} sessions, "
                    f"in 5–30 → pass",
                    f"3. **depth**: base low {m['base_low']:.2f}; ({m['pivot']:.2f} − "
                    f"{m['base_low']:.2f})/{m['pivot']:.2f} = {m['depth']:.2f}% "
                    f"{'≤' if m['depth'] <= 20 else '>'} 20% → {pf(m['pass']['depth'])}",
                    f"4. **contraction**: mean Range% last 5 = "
                    f"{mean_range(b, T - 4, T):.3f}% / ADR {m['adr']:.3f}% = "
                    f"{m['contraction']:.3f} {'<' if m['contraction'] < 0.7 else '≥'} 0.70 → "
                    f"{pf(m['pass']['contraction'])}",
                    f"5. **trend**: close {c:.2f} vs EMA9 {m['ema9']:.3f} / EMA21 "
                    f"{m['ema21']:.3f}; EMA21 {m['ema21']:.3f} vs 5 sessions ago "
                    f"{m['ema21_5ago']:.3f} (Δ {m['ema21'] - m['ema21_5ago']:+.3f}) → "
                    f"{pf(m['pass']['trend'])}",
                    f"6. **dry-up**: mean vol 5 / mean vol 50 = {m['dry']:.3f} "
                    f"{'<' if m['dry'] < 1 else '≥'} 1.00 → {pf(m['pass']['dry_up'])}",
                    f"7. **ADR%** = {m['adr']:.3f}% {'≥' if m['adr'] >= 4 else '<'} 4 → "
                    f"{pf(m['pass']['adr'])}",
                ]
                if tkr != "QTHN":
                    lines.append(
                        f"8. **RS**: score {scores[tkr]:.2f}; {rs_pct_below[tkr]:.1f}% of the "
                        f"{n_members} universe members score lower → rank ≥ 70 → pass")
                else:
                    lines.append("8. **RS**: not ranked (not in the universe)")
                lines += [
                    f"9. **near pivot**: {m['pivot']:.2f} × (1 − 1.5 × {m['adr']:.3f}%) = "
                    f"{m['near_lower']:.3f} ≤ close {c:.2f} < pivot {m['pivot']:.2f} → "
                    f"{pf(m['pass']['near_pivot'])} ({(1 - c / m['pivot']) * 100:.2f}% "
                    "below pivot)",
                    f"10. **not extended**: {c:.2f}/{m['ema9']:.3f} − 1 = {m['ext']:.2f}% "
                    f"{'≤' if m['pass']['not_extended'] else '>'} 2 × ADR = "
                    f"{m['ext_limit']:.2f}% → {pf(m['pass']['not_extended'])}",
                ]
        if tkr != "QTHN":
            dv(E, tkr, "rs_score", scores[tkr], tol=0.01)
            dv(E, tkr, "rs_pct_below", rs_pct_below[tkr], tol=0.01, op=">=", threshold=85,
               expect=True)
        lines += ["", "## Other strategies", OTHER_TEXT_BRK, ""]
        if tkr == "QERN":
            lines += [f"## Earnings\nFinnhub entry {FUTURE[3]} (amc) = session +4 after "
                      f"{SCAN_DATE} ({', '.join(FUTURE[:4])}); 4 ≤ 10 → `EARNINGS SOON`; "
                      "sorted last among the breakout alerts.", ""]
        cases[tkr] = "\n".join(lines) + "\n"

    # EP stocks.
    for tkr in EP_TODAY:
        b = bars[tkr]
        m = ep_metrics(b, T)
        dv(E, tkr, "gap_pct", m["gap"], op=">=", threshold=8, expect=m["pass"]["gap"])
        dv(E, tkr, "close_vs_prev_mult", m["close_mult"], tol=0.0001, op=">=", threshold=1.05,
           expect=True)
        dv(E, tkr, "close_in_range", m["cir"], tol=0.0005, op=">=", threshold=0.5,
           expect=tkr != "QHOT")
        dv(E, tkr, "adv_shares", m["adv"], tol=0.5)
        dv(E, tkr, "volume_adv_mult", m["vol_mult"], tol=0.0005, op=">=", threshold=3,
           expect=True)
        dv(E, tkr, "volume", m["volume"], tol=0, op=">=", threshold=9_000_000,
           expect=m["volume"] >= 9_000_000)
        dv(E, tkr, "gap_day_is_70_session_high", 1.0, tol=0)
        lines = [f"# {tkr} — synthetic fixture", "", CASE_TEXT[tkr], ""]
        lines += universe_lines(tkr, b)
        lines += [
            "", "## EP rules on the scan date (§7.1)",
            f"1. **gap** = {m['open']:.2f}/{m['prev_close']:.2f} − 1 = {m['gap']:.2f}% "
            f"{'≥' if m['pass']['gap'] else '<'} 8% → {pf(m['pass']['gap'])}",
            f"2. **hold**: close {m['close']:.2f} vs {m['prev_close']:.2f} × 1.05 = "
            f"{m['prev_close'] * 1.05:.4f} → {'≥' if m['close_mult'] >= 1.05 else '<'}; "
            f"({m['close']:.2f} − {m['low']:.2f})/({m['high']:.2f} − {m['low']:.2f}) = "
            f"{m['cir']:.4f} {'≥' if m['cir'] >= 0.5 else '<'} 0.5 → {pf(m['pass']['hold'])}",
            f"3. **volume** = {m['volume']:,} = {m['vol_mult']:.3f} × ADV {m['adv']:,.1f} "
            f"(≥ 3 × ADV); {'≥' if m['volume'] >= 9e6 else '<'} 9M shares → "
            f"{pf(m['pass']['volume'])}{' (tag 9M)' if m['volume'] >= 9e6 else ''}",
            f"4. **catalyst**: {CATALYST_TEXT[tkr]}",
            "",
            f"Gap-day high {m['high']:.2f} is above every high of the prior 70 sessions, so "
            "H = today for BRK/LBO/VCP (base length 0): no breakout or FORMING entry.",
        ]
        if tkr == "QNEG":
            r126 = ret(b, 126, T - 1)
            mv = max(b.v[i] / adv(b, i) for i in range(T - 60, T))
            mv_t = max(b.v[T - 60 : T]) / adv(b, T)
            e50, e200 = ema(b.c, 50), ema(b.c, 200)
            dv(E, tkr, "ret_pct", r126, {"n": 126, "end_offset": -1}, op=">=", threshold=-30,
               expect=True)
            dv(E, tkr, "ret_pct", r126, {"n": 126, "end_offset": -1}, op="<=", threshold=20,
               expect=True)
            dv(E, tkr, "max_vol_adv_ratio", mv, {"lookback": 60, "end_offset": -1},
               tol=0.0005, op="<=", threshold=2, expect=True)
            dv(E, tkr, "ema", e50[T - 1], {"n": 50, "offset": -1})
            dv(E, tkr, "ema", e200[T - 1], {"n": 200, "offset": -1})
            dv(E, tkr, "close", b.c[T - 1], {"offset": -1})
            lines += [
                "", "## Tags (§7.2)",
                f"- **9M**: {m['volume']:,} ≥ 9,000,000",
                "- **BIG GROWTH**: financials.json epsGrowthQuarterlyYoy 150 ≥ 100 (and "
                "revenueGrowthQuarterlyYoy 40 ≥ 25)",
                "- **NEGLECTED** (all three signals true, measured on t−1, so the tag holds "
                "whether or not EMA200 counts as available):",
                f"  - 126-session return = {b.c[T - 1]:.2f}/{b.c[T - 127]:.2f} − 1 = "
                f"{r126:.2f}% in [−30%, +20%]",
                f"  - max volume/ADV over the prior 60 sessions = {mv:.3f} ≤ 2 (vs today's "
                f"ADV: {mv_t:.3f})",
                f"  - close {b.c[T - 1]:.2f} < EMA50 {e50[T - 1]:.3f}, and EMA50 "
                f"{e50[T - 1]:.3f} < EMA200 {e200[T - 1]:.3f}",
                "- Earnings: Finnhub bmo on the scan date, EPS 0.62 > estimate 0.45 (beat); "
                "8-K 0001900001-26-000101 (Items 2.02/7.01) → classifier guidance = raised",
                "- EP2 levels: trigger = day-1 high 48.00, stop = day-1 low 45.00, distance "
                "= 1 − 45.00/48.00 = 6.25% ≤ 10% → no WIDE STOP",
            ]
        if tkr == "QHOT":
            r63 = ret(b, 63, T - 1)
            dv(E, tkr, "ret_pct", r63, {"n": 63, "end_offset": -1}, op=">", threshold=50,
               expect=True)
            dv(E, tkr, "close_in_range", m["cir"], tol=0.0005, op="<", threshold=0.25,
               expect=True, note="bottom quarter of the day range")
            lines += ["", "## Tags (§7.2)",
                      f"- **EXTENDED**: 63-session return before the gap = "
                      f"{b.c[T - 1]:.2f}/{b.c[T - 64]:.2f} − 1 = {r63:.2f}% > 50%"]
        cases[tkr] = "\n".join(lines) + "\n"

    # DEP stocks.
    for tkr, d in DEP_DAY1.items():
        b = bars[tkr]
        m = ep_metrics(b, d)
        q = dep_metrics(b, d)
        off = d - T
        dv(E, tkr, "gap_pct", m["gap"], {"offset": off}, op=">=", threshold=8, expect=True)
        dv(E, tkr, "close_vs_prev_mult", m["close_mult"], {"offset": off}, tol=0.0001,
           op=">=", threshold=1.05, expect=True)
        dv(E, tkr, "close_in_range", m["cir"], {"offset": off}, tol=0.0005, op=">=",
           threshold=0.5, expect=True)
        dv(E, tkr, "volume_adv_mult", m["vol_mult"], {"offset": off}, tol=0.0005, op=">=",
           threshold=3, expect=True)
        dv(E, tkr, "dep_sessions_since_day1", T - d, {"day1_offset": off}, tol=0, op="<=",
           threshold=15, expect=True)
        dv(E, tkr, "dep_day1_low", q["day1_low"], {"day1_offset": off})
        for incl in (True, False):
            dv(E, tkr, "brk_move_pct", brk_metrics(b, T, incl)["move"],
               {"today": "incl" if incl else "excl"}, op=">=", threshold=30, expect=False)
        lines = [f"# {tkr} — synthetic fixture", "", CASE_TEXT[tkr], ""]
        lines += universe_lines(tkr, b)
        lines += [
            "", f"## Day 1 = {DATES[d]} (row {d}, t{off}) — confirmed EARNINGS EP (§7.1)",
            f"- gap = {m['open']:.2f}/{m['prev_close']:.2f} − 1 = {m['gap']:.2f}% ≥ 8%",
            f"- hold: close {m['close']:.2f} ≥ {m['prev_close']:.2f} × 1.05 = "
            f"{m['prev_close'] * 1.05:.4f}; ({m['close']:.2f} − {m['low']:.2f})/"
            f"({m['high']:.2f} − {m['low']:.2f}) = {m['cir']:.4f} ≥ 0.5",
            f"- volume {m['volume']:,} = {m['vol_mult']:.3f} × ADV {m['adv']:,.1f} ≥ 3 × ADV",
            f"- catalyst: Finnhub earnings bmo on {DATES[d]} (beat) → EARNINGS",
            f"- {T - d} sessions since day 1 (≤ 15: still tracked)",
        ]
        if tkr == "QDEL":
            dv(E, tkr, "dep_base_high", q["base_high"], {"day1_offset": off})
            dv(E, tkr, "dep_base_low", q["base_low"], {"day1_offset": off})
            dv(E, tkr, "dep_depth_pct", q["depth"], {"day1_offset": off}, op="<=",
               threshold=15, expect=True)
            dv(E, tkr, "dep_last3_range", q["last3"], {"day1_offset": off})
            dv(E, tkr, "dep_ref_range", q["ref"], {"day1_offset": off})
            dv(E, tkr, "dep_contraction_ratio", q["last3"] / q["ref"], {"day1_offset": off},
               tol=0.0005, op="<", threshold=0.7, expect=True)
            dv(E, tkr, "dep_min_close_minus_day1_low", q["min_close_after"] - q["day1_low"],
               {"day1_offset": off}, op=">=", threshold=0, expect=True)
            dv(E, tkr, "close", b.c[T], {"offset": 0})
            lines += [
                "", "## BASE READY on the scan date (§7.4)",
                f"- sessions since day 1 = {T - d} ≥ 3",
                f"- highest close after day 1 = {q['highest_close']:.2f} on {DATES[q['p']]} "
                f"(row {q['p']}); that bar's high {q['base_high']:.2f} is also the highest "
                f"high since day 1 ({q['max_high_since_day1']:.2f})",
                f"- base = rows {q['p'] + 1}..{T} ({q['base_sessions']} sessions); base low "
                f"= {q['base_low']:.2f} (the post-gap-high bar's own low is "
                f"{float(b.l[q['p']]):.2f}, so including it changes nothing)",
                f"- depth = ({q['base_high']:.2f} − {q['base_low']:.2f})/{q['base_high']:.2f}"
                f" = {q['depth']:.2f}% ≤ 15% (with base high = highest close "
                f"{q['highest_close']:.2f}: "
                f"{(q['highest_close'] - q['base_low']) / q['highest_close'] * 100:.2f}%)",
                f"- mean Range% last 3 = {q['last3']:.3f}% < 0.7 × mean Range% day 1..post-gap"
                f" high {q['ref']:.3f}% = {0.7 * q['ref']:.3f}% (excluding day 1: "
                f"0.7 × {q['ref_ex1']:.3f}% = {0.7 * q['ref_ex1']:.3f}%)",
                f"- close {b.c[T]:.2f} < base high {q['base_high']:.2f} (and < highest close "
                f"{q['highest_close']:.2f})",
                f"- never closed below the day-1 low {q['day1_low']:.2f} (lowest close since: "
                f"{q['min_close_after']:.2f})",
                f"- DEP levels: pivot = {q['base_high']:.2f}; stop-loss = max(today low "
                f"{b.l[T]:.2f}, {q['base_high']:.2f} × (1 − ADR%))",
            ]
        else:
            first_below = [i for i in range(d + 1, T + 1) if b.c[i] < q["day1_low"]][0]
            dv(E, tkr, "close", b.c[T], {"offset": 0}, op="<", threshold=q["day1_low"],
               expect=True)
            dv(E, tkr, "dep_min_close_minus_day1_low_before_today",
               float(np.min(b.c[d + 1 : T])) - q["day1_low"], {"day1_offset": off}, op=">=",
               threshold=0, expect=True)
            lines += [
                "", "## FAILED on the scan date (§7.4)",
                f"- day-1 low = {q['day1_low']:.2f}; closes after day 1 stay ≥ "
                f"{float(np.min(b.c[d + 1 : T])):.2f} until the scan date",
                f"- first close below the day-1 low: {b.c[first_below]:.2f} < "
                f"{q['day1_low']:.2f} on {DATES[first_below]} (the scan date) → FAILED, "
                "dropped, no DEP alert",
            ]
        mm = brk_metrics(b, T, True)
        lines += ["", "## Other strategies",
                  f"BRK move: {mm['pivot']:.2f}/{mm['L']:.2f} − 1 = {mm['move']:.2f}% < 30% "
                  "(fails run-up, so neither BRK nor FORMING); LBO needs 31–65 sessions "
                  f"since H (here {mm['base_sessions']}); VCP needs a 15–65-session base. "
                  "Today's day change is small and volume < 2 × ADV: not a MOVER. No gap "
                  "today: not an EP."]
        cases[tkr] = "\n".join(lines) + "\n"

    # Universe for every named stock (EP and DEP get theirs above).
    for tkr in NAMED:
        dv(E, tkr, "market_cap", NAMED_META[tkr][2], tol=0, op=">=", threshold=300_000_000,
           expect=True)

    # Fillers summary.
    lines = ["# FILLERS — synthetic fixture", "",
             f"{len(fillers)} filler stocks (`F???`). Each is a deterministic mean-reverting "
             "random walk (AR(1) on log price, phi 0.965, daily shock sd 0.6–1.0% clipped at "
             "±2.5%, small drift), prices $15–$300, ADV$ $30M–$150M, spread over 11 sectors. "
             "They must produce zero alerts and appear in no FORMING, MOVERS, EP or DEP "
             "output.", "",
             "The generator checks each filler with these independent bounds and reseeds "
             "deterministically (seed = crc32(ticker) + 7919 × attempt) until all hold:", ""]
    lims = {
        "max_abs_day_change_pct": "max |close/prev close − 1| < 3.5% (MOVERS needs ≥ 4%)",
        "max_abs_gap_pct": "max |open/prev close − 1| < 3.5% (EP needs ≥ 8%; no DEP day 1)",
        "hl_move_61_pct": "max high / min low over the last 61 rows − 1 < 22% (BRK/FORMING "
                          "run-up needs ≥ 30%)",
        "max_ret126_at_high_pct": "for every row i in the last 66: max(high, close)[i] / "
                                  "min(close[i−126], close[i−127]) − 1 < 22% (LBO run-up "
                                  "needs ≥ 30%)",
        "close_vs_52w_low": "close / min low of the last 253 rows < 1.25 (VCP Stage 2 needs "
                            "≥ 1.30)",
        "max_vol_adv": "max volume / ADV over all rows < 1.8 (MOVERS needs ≥ 2 × ADV)",
        "rs_score": f"RS score < {FILLER_RS_MAX} (breakout-shaped stocks score far higher)",
    }
    for k, txt in lims.items():
        lines.append(f"- `{k}`: {txt}")
    lines += ["- prior close ≥ $12 and ADV$ ≥ $25M (universe members)", "",
              "| ticker | sector | type | attempt | prior close | ADV$ (M) | max day % | "
              "max gap % | H/L 61 % | ret126@H % | close/52w low | max vol/ADV | RS score |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, (tkr, (_, att, m)) in enumerate(fillers.items()):
        sector = SECTORS[i % len(SECTORS)][0]
        typ = "ADRC" if i % 16 == 5 else "CS"
        lines.append(
            f"| {tkr} | {sector} | {typ} | {att} | {m['prior_close']:.2f} | "
            f"{m['adv_dollars'] / 1e6:.1f} | {m['max_abs_day_change_pct']:.2f} | "
            f"{m['max_abs_gap_pct']:.2f} | {m['hl_move_61_pct']:.2f} | "
            f"{m['max_ret126_at_high_pct']:.2f} | {m['close_vs_52w_low']:.3f} | "
            f"{m['max_vol_adv']:.3f} | {m['rs_score']:.2f} |")
    lines += ["", "No filler has news, 8-K filings, earnings entries or financials, so no "
              "filler can be a catalyst EP. QQQ is an ETF (index trend only) and is excluded "
              "from the universe."]
    cases["FILLERS"] = "\n".join(lines) + "\n"
    return E, cases


def pf(ok: bool) -> str:
    return "pass" if ok else "**FAIL**"


OTHER_TEXT_BRK = (
    "- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single "
    "pullback, not a 2–4 step contraction sequence) → does not qualify.\n"
    "- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the "
    "same H) → does not qualify.\n"
    "- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.\n"
    "- **MOVERS**: today's volume < 2 × ADV → not a mover."
)

CASE_TEXT = {
    "QBRK": "**Designed case:** clean momentum breakout. **Expected:** PAPER BRK alert.",
    "QFAI": "**Designed case:** clean momentum breakout. **Expected:** PAPER BRK alert.",
    "QERN": "**Designed case:** clean breakout with earnings 4 sessions after the scan date. "
            "**Expected:** PAPER BRK alert tagged `EARNINGS SOON`, sorted after QBRK and QFAI.",
    "QLSE": "**Designed case:** loose ~25%-deep base. **Expected:** BRK rejected (depth; it "
            "also fails contraction) → listed in FORMING (passes run-up and base length, fails "
            "one of contraction/dry-up/near-pivot).",
    "QVOL": "**Designed case:** tight base but base volume above the 50-session mean. "
            "**Expected:** BRK rejected for exactly `dry_up` (it also appears in FORMING: one "
            "missing rule).",
    "QMEG": "**Designed case:** mega cap ($450B) with a steady +35% advance and tiny daily "
            "ranges. **Expected:** BRK rejected for exactly `adr` (ADR% < 2).",
    "QTHN": "**Designed case:** perfect breakout shape at ~$6. **Expected:** rejected by the "
            "universe for exactly `price`; no alert. ADV$ and market cap pass.",
    "QEXT": "**Designed case:** valid base, then a 2-session low-volume ramp that puts the "
            "close far above EMA9 while still below the pivot. **Expected:** BRK rejected for "
            "exactly `not_extended`.",
    "QNEG": "**Designed case:** neglected stock; earnings gap +14% on 11 × ADV volume; EPS "
            "beat; guidance raised. **Expected:** EP CONFIRMED, catalyst EARNINGS, tags "
            "NEGLECTED + BIG GROWTH + 9M; EP2 alert.",
    "QHOT": "**Designed case:** extended stock (+> 50% in 63 sessions) gaps on FDA news but "
            "closes in the bottom 25% of the day range. **Expected:** EP REJECTED, failed rule "
            "`hold`, tag EXTENDED.",
    "QSYM": "**Designed case:** gap with no news/8-K/earnings; same sector (Technology, SIC "
            "7372) as QNEG, an EARNINGS EP today. **Expected:** EP LISTED, catalyst SYMPATHY.",
    "QUNX": "**Designed case:** gap with no news/8-K/earnings in a sector (Utilities) with no "
            "other EP today. **Expected:** EP LISTED, catalyst UNEXPLAINED.",
    "QSML": "**Designed case:** 6% gap with a news catalyst, passes hold and volume. "
            "**Expected:** EP REJECTED, failed rule `gap`.",
    "QDEL": "**Designed case:** earnings EP 9 sessions ago, then a tight ~3%-deep base. "
            "**Expected:** DEP BASE READY with a PAPER DEP alert.",
    "QFLD": "**Designed case:** earnings EP 8 sessions ago, then the scan-date close falls "
            "below the day-1 low. **Expected:** DEP FAILED, no DEP alert.",
}

CATALYST_TEXT = {
    "QNEG": "Finnhub earnings `bmo` on the scan date, epsActual 0.62 > epsEstimate 0.45 → "
            "EARNINGS (beat); guidance raised per classifier.json",
    "QHOT": "Massive news `news-qhot-20260925` published 2026-09-25T12:10Z (FDA approval) → "
            "NEWS (classifier label fda)",
    "QSYM": "no earnings entry, no 8-K, no news → SYMPATHY via QNEG (same sector, EARNINGS EP "
            "today)",
    "QUNX": "no earnings entry, no 8-K, no news; no other Utilities stock is an EP today → "
            "UNEXPLAINED",
    "QSML": "Massive news `news-qsml-20260925` published 2026-09-25T11:45Z ($120M contract) → "
            "NEWS (classifier label contract)",
}


if __name__ == "__main__":
    main()
