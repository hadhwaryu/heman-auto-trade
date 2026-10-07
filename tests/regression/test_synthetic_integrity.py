"""Integrity of the synthetic fixture suite (TASKS.md T0; SPEC §4, §5, §7, §8, §20.2).

This test PASSES now. It does not import any scanner code: every value documented in
`expected.json["documented_values"]` is recomputed here from the raw CSV bars with small,
explicit helpers written straight from the SPEC formulas, and compared within the stated
tolerance. Where an entry carries `op`/`threshold`/`expect`, the recomputed value is also
checked against the SPEC threshold so the fixture keeps hitting its designed case.

Window conventions (SPEC is explicit only for ADV): see expected.json["conventions"].
Both readings ("incl" = window ends today, "excl" = window ends yesterday) are documented
for every window whose treatment of today is not spelled out, and both must give the same
pass/fail.
"""

from __future__ import annotations

import csv
import json
import operator
import re
import sys
from functools import cache
from pathlib import Path

import pytest

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
SCAN_DATE = "2026-09-25"
N_SESSIONS = 320
T = N_SESSIONS - 1

NAMED = [
    "QBRK",
    "QFAI",
    "QERN",
    "QLSE",
    "QVOL",
    "QMEG",
    "QTHN",
    "QEXT",
    "QNEG",
    "QHOT",
    "QSYM",
    "QUNX",
    "QSML",
    "QDEL",
    "QFLD",
]
EP_TODAY = ["QNEG", "QHOT", "QSYM", "QUNX", "QSML"]
BRK_CODES = [
    "move",
    "base",
    "depth",
    "contraction",
    "trend",
    "dry_up",
    "adr",
    "rs",
    "near_pivot",
    "not_extended",
]
UNIVERSE_CODES = ["price", "adv_dollars", "market_cap", "type"]
EP_CODES = ["gap", "hold", "volume", "catalyst"]
PRICE_RE = re.compile(r"^\d+\.\d{2}$")
OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq}


# --------------------------------------------------------------------------- loading
@cache
def load_json(name: str):
    return json.loads((FIX / name).read_text())


@cache
def raw_rows(ticker: str) -> tuple[list[str], tuple[tuple[str, ...], ...]]:
    with (FIX / "bars" / f"{ticker}.csv").open(newline="") as f:
        r = list(csv.reader(f))
    return r[0], tuple(tuple(x) for x in r[1:])


class B:
    """Bars as plain float lists: o, h, l, c, v (indices 0..319)."""

    def __init__(self, ticker: str):
        _, rows = raw_rows(ticker)
        self.dates = [r[0] for r in rows]
        self.o = [float(r[1]) for r in rows]
        self.h = [float(r[2]) for r in rows]
        self.l = [float(r[3]) for r in rows]
        self.c = [float(r[4]) for r in rows]
        self.v = [int(r[5]) for r in rows]


@cache
def bars(ticker: str) -> B:
    return B(ticker)


def bar_tickers() -> list[str]:
    return sorted(p.stem for p in (FIX / "bars").glob("*.csv"))


def universe() -> dict[str, dict]:
    return {u["ticker"]: u for u in load_json("universe.json")}


def expected() -> dict:
    return load_json("expected.json")


# --------------------------------------------------------------------------- helpers
def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs)


def rng_pct(b: B, i: int) -> float:
    """SPEC §5: Range% = high/low - 1, in percent."""
    return (b.h[i] / b.l[i] - 1) * 100


def adr(b: B, t: int, today: str) -> float:
    """SPEC §5: ADR% = mean Range% over 20 sessions."""
    rows = range(t - 19, t + 1) if today == "incl" else range(t - 20, t)
    return mean(rng_pct(b, i) for i in rows)


def adv(b: B, t: int) -> float:
    """SPEC §5: ADV = mean volume over the prior 20 sessions, excluding today."""
    return mean(b.v[t - 20 : t])


def adv_dollars(b: B, t: int) -> float:
    return mean(b.c[i] * b.v[i] for i in range(t - 20, t))


def ema(b: B, n: int) -> list[float | None]:
    """SPEC §5: EMA = close*k + prev*(1-k), k = 2/(n+1), seeded with SMA of first n."""
    k = 2 / (n + 1)
    out: list[float | None] = [None] * len(b.c)
    prev = mean(b.c[:n])
    out[n - 1] = prev
    for i in range(n, len(b.c)):
        prev = b.c[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def ret(b: B, n: int, end: int) -> float:
    return (b.c[end] / b.c[end - n] - 1) * 100


def rs_score(b: B) -> float:
    """SPEC §5: 0.4 r63 + 0.2 r126 + 0.2 r189 + 0.2 r252."""
    return 0.4 * ret(b, 63, T) + 0.2 * ret(b, 126, T) + 0.2 * ret(b, 189, T) + 0.2 * ret(b, 252, T)


def first_argmin(xs, start: int, end_incl: int) -> int:
    best = start
    for i in range(start, end_incl + 1):
        if xs[i] < xs[best]:
            best = i
    return best


def first_argmax(xs, start: int, end_incl: int) -> int:
    best = start
    for i in range(start, end_incl + 1):
        if xs[i] > xs[best]:
            best = i
    return best


def brk_points(b: B, today: str) -> tuple[int, int]:
    """SPEC §8.1 rule 1: L = lowest low in the last 60 sessions; H = highest high after L."""
    w0, w1 = (T - 59, T) if today == "incl" else (T - 60, T - 1)
    li = first_argmin(b.l, w0, w1)
    hi = first_argmax(b.h, li, T)
    return li, hi


def brk_base_low(b: B, today: str) -> float:
    _, hi = brk_points(b, today)
    start = hi if today == "incl" else hi + 1
    return min(b.l[start : T + 1])


def brk_contraction(b: B, today: str) -> float:
    last5 = range(T - 4, T + 1) if today == "incl" else range(T - 5, T)
    return mean(rng_pct(b, i) for i in last5) / adr(b, T, today)


def dryup(b: B, today: str) -> float:
    if today == "incl":
        return mean(b.v[T - 4 : T + 1]) / mean(b.v[T - 49 : T + 1])
    return mean(b.v[T - 5 : T]) / mean(b.v[T - 50 : T])


def near_lower(b: B, today: str) -> float:
    """SPEC §8.1 rule 9: pivot x (1 - 1.5 x ADR%)."""
    pivot = b.h[brk_points(b, today)[1]]
    return pivot * (1 - 1.5 * adr(b, T, today) / 100)


def ext_pct(b: B) -> float:
    """SPEC §8.1 rule 10: close/EMA9 - 1."""
    return (b.c[T] / ema(b, 9)[T] - 1) * 100


def is_universe_member(ticker: str) -> bool:
    """SPEC §4 with the documented convention: prior close = close on t-1."""
    u = universe()[ticker]
    b = bars(ticker)
    return (
        u["type"] in ("CS", "ADRC")
        and u["exchange"] in ("NYSE", "NASDAQ")
        and b.c[T - 1] >= 10
        and adv_dollars(b, T) >= 20_000_000
        and u["market_cap"] is not None
        and u["market_cap"] >= 300_000_000
    )


@cache
def rs_scores() -> dict[str, float]:
    return {t: rs_score(bars(t)) for t in universe() if is_universe_member(t)}


def dep_points(b: B, day1_offset: int) -> tuple[int, int]:
    """SPEC §7.4: base = bars since the highest close after day 1."""
    d = T + day1_offset
    p = first_argmax(b.c, d + 1, T)
    return d, p


def compute(entry: dict) -> float:
    t, m, p = entry["ticker"], entry["metric"], entry["params"]
    b = bars(t)
    today = p.get("today", "incl")
    off = p.get("offset", 0)
    i = T + off
    if m == "prior_close":
        return b.c[T - 1]
    if m == "close":
        return b.c[i]
    if m == "market_cap":
        return universe()[t]["market_cap"]
    if m == "adv_dollars":
        return adv_dollars(b, T)
    if m == "adv_shares":
        return adv(b, T)
    if m == "gap_pct":
        return (b.o[i] / b.c[i - 1] - 1) * 100
    if m == "close_vs_prev_mult":
        return b.c[i] / b.c[i - 1]
    if m == "close_in_range":
        return (b.c[i] - b.l[i]) / (b.h[i] - b.l[i])
    if m == "volume":
        return b.v[i]
    if m == "volume_adv_mult":
        return b.v[i] / adv(b, i)
    if m == "gap_day_is_70_session_high":
        return 1.0 if b.h[T] > max(b.h[T - 70 : T]) else 0.0
    if m == "adr_pct":
        return adr(b, T, today)
    if m == "brk_move_pct":
        li, hi = brk_points(b, today)
        return (b.h[hi] / b.l[li] - 1) * 100
    if m == "brk_base_sessions":
        return T - brk_points(b, today)[1]
    if m == "brk_pivot":
        return b.h[brk_points(b, today)[1]]
    if m == "brk_depth_pct":
        pivot = b.h[brk_points(b, today)[1]]
        return (pivot - brk_base_low(b, today)) / pivot * 100
    if m == "brk_contraction_ratio":
        return brk_contraction(b, today)
    if m == "dryup_ratio":
        return dryup(b, today)
    if m == "near_pivot_margin_pct":
        return (b.c[T] / near_lower(b, today) - 1) * 100
    if m == "pct_below_pivot":
        return (1 - b.c[T] / b.h[brk_points(b, today)[1]]) * 100
    if m == "ext_pct":
        return ext_pct(b)
    if m == "ext_minus_limit_pct":
        return ext_pct(b) - 2 * adr(b, T, today)
    if m == "ema":
        return ema(b, p["n"])[i]
    if m == "ema21_rising_delta":
        e = ema(b, 21)
        return e[T] - e[T - 5]
    if m == "rs_score":
        return rs_score(b)
    if m == "rs_pct_below":
        s = rs_scores()
        return 100 * sum(1 for u in s if s[u] < s[t]) / len(s)
    if m == "ret_pct":
        return ret(b, p["n"], T + p["end_offset"])
    if m == "max_vol_adv_ratio":
        end = T + p["end_offset"]
        return max(b.v[j] / adv(b, j) for j in range(end - p["lookback"] + 1, end + 1))
    if m.startswith("dep_"):
        d, q = dep_points(b, p["day1_offset"])
        base_high = b.h[q]
        base_low = min(b.l[q + 1 : T + 1])
        if m == "dep_sessions_since_day1":
            return T - d
        if m == "dep_day1_low":
            return b.l[d]
        if m == "dep_base_high":
            return base_high
        if m == "dep_base_low":
            return base_low
        if m == "dep_depth_pct":
            return (base_high - base_low) / base_high * 100
        if m == "dep_last3_range":
            return mean(rng_pct(b, j) for j in range(T - 2, T + 1))
        if m == "dep_ref_range":
            return mean(rng_pct(b, j) for j in range(d, q + 1))
        if m == "dep_contraction_ratio":
            return mean(rng_pct(b, j) for j in range(T - 2, T + 1)) / mean(
                rng_pct(b, j) for j in range(d, q + 1)
            )
        if m == "dep_min_close_minus_day1_low":
            return min(b.c[d + 1 : T + 1]) - b.l[d]
        if m == "dep_min_close_minus_day1_low_before_today":
            return min(b.c[d + 1 : T]) - b.l[d]
    raise AssertionError(f"unknown metric {m}")


# --------------------------------------------------------------------------- structure
def test_fixture_files_exist():
    for name in [
        "generate.py",
        "universe.json",
        "earnings.json",
        "financials.json",
        "news.json",
        "filings_8k.json",
        "classifier.json",
        "expected.json",
    ]:
        assert (FIX / name).is_file(), name
    for t in [*NAMED, "FILLERS"]:
        assert (FIX / "cases" / f"{t}.md").is_file(), t


@pytest.mark.parametrize("ticker", bar_tickers())
def test_csv_structure_and_ohlc_sanity(ticker):
    header, rows = raw_rows(ticker)
    assert header == ["date", "open", "high", "low", "close", "volume"]
    assert len(rows) == N_SESSIONS
    for r in rows:
        assert len(r) == 6
        for x in r[1:5]:
            assert PRICE_RE.match(x), (ticker, r)  # $0.01 grid, 2 dp
        assert r[5].isdigit() and int(r[5]) > 0, (ticker, r)
        o, h, lo, c = (float(x) for x in r[1:5])
        assert lo > 0
        assert lo <= min(o, c), (ticker, r)
        assert h >= max(o, c), (ticker, r)


def test_dates_are_the_320_xnys_sessions_ending_on_the_scan_date():
    import pandas_market_calendars as mcal

    sched = mcal.get_calendar("XNYS").schedule(start_date="2025-01-01", end_date=SCAN_DATE)
    want = [d.strftime("%Y-%m-%d") for d in sched.index][-N_SESSIONS:]
    assert want[-1] == SCAN_DATE
    for t in bar_tickers():
        assert bars(t).dates == want, t


def test_every_bar_file_has_a_universe_entry_and_vice_versa():
    assert set(bar_tickers()) == set(universe())
    assert len(load_json("universe.json")) == len(universe())  # no duplicates


def test_universe_entry_shape():
    for u in load_json("universe.json"):
        assert set(u) == {
            "ticker",
            "cik",
            "name",
            "type",
            "exchange",
            "market_cap",
            "sic",
            "sector",
        }
        assert re.fullmatch(r"\d{10}", u["cik"])
        assert u["exchange"] in ("NYSE", "NASDAQ")
        if u["type"] == "ETF":
            assert u["ticker"] == "QQQ"
        else:
            assert u["type"] in ("CS", "ADRC")
            assert isinstance(u["market_cap"], int) and u["market_cap"] > 0
            assert u["sic"] and u["sector"]
    ciks = [u["cik"] for u in load_json("universe.json")]
    assert len(set(ciks)) == len(ciks)


def test_named_stocks_and_fillers_are_listed():
    exp = expected()
    assert exp["named"] == NAMED
    assert set(NAMED) <= set(universe())
    fillers = exp["fillers"]
    assert len(fillers) >= 60
    assert set(fillers) | set(NAMED) | {"QQQ"} == set(universe())
    assert not set(fillers) & set(NAMED)


def test_qqq_is_an_etf_and_not_a_universe_member():
    assert universe()["QQQ"]["type"] == "ETF"
    assert not is_universe_member("QQQ")


def test_universe_membership_matches_the_designed_cases():
    members = {t for t in universe() if is_universe_member(t)}
    assert members == set(expected()["universe_members"])
    assert members == (set(universe()) - {"QQQ", "QTHN"})
    # QTHN fails only the price rule.
    u, b = universe()["QTHN"], bars("QTHN")
    assert b.c[T - 1] < 10 and b.c[T] < 10
    assert adv_dollars(b, T) >= 20_000_000 and u["market_cap"] >= 300_000_000
    assert u["type"] == "CS"


# --------------------------------------------------------------------------- documented values
DOCUMENTED = expected()["documented_values"]


@pytest.mark.parametrize(
    "entry",
    DOCUMENTED,
    ids=[
        f"{d['ticker']}-{d['metric']}-{'-'.join(f'{k}={v}' for k, v in d['params'].items())}-{i}"
        for i, d in enumerate(DOCUMENTED)
    ],
)
def test_documented_value_recomputes(entry):
    got = compute(entry)
    assert abs(got - entry["value"]) <= entry["tol"] + 1e-9, (got, entry)
    if "op" in entry:
        assert OPS[entry["op"]](got, entry["threshold"]) is entry["expect"], (got, entry)


def test_every_breakout_shaped_stock_has_both_window_readings_documented():
    for t in ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT", "QTHN"]:
        for metric in [
            "brk_move_pct",
            "brk_depth_pct",
            "adr_pct",
            "brk_contraction_ratio",
            "dryup_ratio",
            "near_pivot_margin_pct",
            "ext_minus_limit_pct",
        ]:
            readings = {
                d["params"].get("today")
                for d in DOCUMENTED
                if d["ticker"] == t and d["metric"] == metric
            }
            assert readings == {"incl", "excl"}, (t, metric)


# --------------------------------------------------------------------------- designed cases
def brk_failures(ticker: str, today: str) -> list[str]:
    """Independent BRK rule evaluation (SPEC §8.1) returning failed codes in SPEC order."""
    b = bars(ticker)
    li, hi = brk_points(b, today)
    pivot = b.h[hi]
    a = adr(b, T, today)
    e9, e21 = ema(b, 9), ema(b, 21)
    s = rs_scores()
    rs_ok = ticker not in s or 100 * sum(1 for u in s if s[u] < s[ticker]) / len(s) >= 85
    ok = {
        "move": pivot / b.l[li] - 1 >= 0.30,
        "base": 5 <= T - hi <= 30,
        "depth": (pivot - brk_base_low(b, today)) / pivot <= 0.20,
        "contraction": brk_contraction(b, today) < 0.7,
        "trend": (b.c[T] > e9[T] or b.c[T] > e21[T]) and e21[T] > e21[T - 5],
        "dry_up": dryup(b, today) < 1.0,
        "adr": a >= 4,
        "rs": rs_ok,
        "near_pivot": pivot * (1 - 1.5 * a / 100) <= b.c[T] < pivot,
        "not_extended": b.c[T] / e9[T] - 1 <= 2 * a / 100,
    }
    return [k for k in BRK_CODES if not ok[k]]


@pytest.mark.parametrize("today", ["incl", "excl"])
@pytest.mark.parametrize(
    "ticker,want",
    [
        ("QBRK", []),
        ("QFAI", []),
        ("QERN", []),
        ("QTHN", []),
        ("QVOL", ["dry_up"]),
        ("QMEG", ["adr"]),
        ("QEXT", ["not_extended"]),
        ("QLSE", ["depth", "contraction"]),
    ],
)
def test_breakout_shaped_stock_fails_exactly_its_designed_rules(ticker, want, today):
    assert brk_failures(ticker, today) == want


@pytest.mark.parametrize("today", ["incl", "excl"])
@pytest.mark.parametrize("ticker", ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT"])
def test_breakout_bases_stay_out_of_vcp_and_lbo_ranges(ticker, today):
    # BRK base 5-30; VCP needs >= 15 sessions in base, LBO 31-65. Keep <= 13 so a +1
    # counting difference still cannot reach 15.
    base = T - brk_points(bars(ticker), today)[1]
    assert 6 <= base <= 13


def test_qmeg_is_mega_cap():
    assert universe()["QMEG"]["market_cap"] >= 200_000_000_000


def test_qlse_and_qvol_qualify_for_forming_and_the_others_do_not():
    # SPEC §8.4: passes run-up + base length, fails 1 or 2 of contraction/dry-up/near-pivot.
    for t, n_missing in [
        ("QLSE", 1),
        ("QVOL", 1),
        ("QBRK", 0),
        ("QFAI", 0),
        ("QERN", 0),
        ("QMEG", 0),
        ("QEXT", 0),
    ]:
        for today in ("incl", "excl"):
            f = brk_failures(t, today)
            assert "move" not in f and "base" not in f
            assert len([k for k in f if k in ("contraction", "dry_up", "near_pivot")]) == (
                n_missing
            ), (t, today, f)


def test_breakout_rs_scores_are_far_above_every_filler():
    s = rs_scores()
    top_filler = max(s[f] for f in expected()["fillers"])
    for t in ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT"]:
        assert s[t] > top_filler + 20, (t, s[t], top_filler)


@pytest.mark.parametrize("ticker", EP_TODAY)
def test_ep_stock_gap_day_rules(ticker):
    b = bars(ticker)
    gap = b.o[T] / b.c[T - 1] - 1
    hold = b.c[T] >= b.c[T - 1] * 1.05 and (b.c[T] - b.l[T]) / (b.h[T] - b.l[T]) >= 0.5
    vol = b.v[T] >= 9_000_000 or b.v[T] >= 3 * adv(b, T)
    got = [k for k, ok in [("gap", gap >= 0.08), ("hold", hold), ("volume", vol)] if not ok]
    want = {"QNEG": [], "QHOT": ["hold"], "QSYM": [], "QUNX": [], "QSML": ["gap"]}[ticker]
    assert got == want
    assert b.h[T] > max(b.h[T - 70 : T])  # H = today: no breakout/FORMING base


def test_qneg_hand_values():
    b = bars("QNEG")
    # gap = 45.60/40.00 - 1 = 14.0%; volume = 11.0 x ADV and >= 9M shares
    assert (b.c[T - 1], b.o[T], b.h[T], b.l[T], b.c[T]) == (40.00, 45.60, 48.00, 45.00, 47.20)
    assert abs((45.60 / 40.00 - 1) - 0.14) < 1e-12
    assert abs(b.v[T] / adv(b, T) - 11.0) < 0.001
    assert b.v[T] >= 9_000_000
    # close-in-range = (47.20 - 45.00)/(48.00 - 45.00) = 2.20/3.00 = 0.7333
    assert abs((b.c[T] - b.l[T]) / (b.h[T] - b.l[T]) - 2.20 / 3.00) < 1e-9


def test_qneg_all_three_neglect_signals_hold_before_the_gap():
    b = bars("QNEG")
    r126 = ret(b, 126, T - 1)
    assert -30 <= r126 <= 20
    assert -30 <= ret(b, 127, T - 1) <= 20
    assert all(b.v[i] <= 2 * adv(b, i) for i in range(T - 60, T))
    assert all(b.v[i] <= 2 * adv(b, T) for i in range(T - 60, T))
    e50, e200 = ema(b, 50), ema(b, 200)
    assert b.c[T - 1] < e50[T - 1]
    assert e50[T - 1] < e200[T - 1]


def test_qhot_hand_values():
    b = bars("QHOT")
    # gap = 40.70/37.00 - 1 = 10.0%; close 39.30 >= 37.00 x 1.05 = 38.85;
    # close-in-range = (39.30 - 38.90)/(41.50 - 38.90) = 0.40/2.60 = 0.1538 < 0.25
    assert (b.c[T - 1], b.o[T], b.h[T], b.l[T], b.c[T]) == (37.00, 40.70, 41.50, 38.90, 39.30)
    assert (b.c[T] - b.l[T]) / (b.h[T] - b.l[T]) < 0.25
    assert ret(b, 63, T - 1) > 50  # EXTENDED
    assert b.v[T] >= 3 * adv(b, T)


def test_qsml_gap_is_six_percent():
    b = bars("QSML")
    # gap = 26.50/25.00 - 1 = 6.0% < 8%
    assert (b.c[T - 1], b.o[T]) == (25.00, 26.50)
    assert abs(b.o[T] / b.c[T - 1] - 1.06) < 1e-12


def test_dep_day1_eps_are_confirmed_earnings_eps():
    earn = {e["symbol"]: e for e in load_json("earnings.json")}
    for t, off in [("QDEL", -9), ("QFLD", -8)]:
        b, d = bars(t), T + off
        assert b.o[d] / b.c[d - 1] - 1 >= 0.08
        assert b.c[d] >= 1.05 * b.c[d - 1]
        assert (b.c[d] - b.l[d]) / (b.h[d] - b.l[d]) >= 0.5
        assert b.v[d] >= 3 * adv(b, d)
        assert earn[t]["date"] == b.dates[d] and earn[t]["hour"] == "bmo"
        assert earn[t]["epsActual"] > earn[t]["epsEstimate"]
        assert 3 <= T - d <= 15


def test_qdel_base_ready_and_qfld_failed():
    b = bars("QDEL")
    d, p = dep_points(b, -9)
    assert b.h[p] == max(b.h[d : T + 1])  # post-gap high bar also has the highest high
    assert b.l[p] > min(b.l[p + 1 : T + 1])  # base low is the same with or without bar p
    depth = (b.h[p] - min(b.l[p + 1 : T + 1])) / b.h[p]
    assert 0.02 <= depth <= 0.04  # "tight ~3%-deep base"
    assert min(b.c[d + 1 :]) >= b.l[d]
    assert b.c[T] < b.c[p] < b.h[p]
    f = bars("QFLD")
    fd = T - 8
    assert min(f.c[fd + 1 : T]) >= f.l[fd] > f.c[T]  # first close below day-1 low is today


def test_dep_stocks_have_no_breakout_run_up_and_no_gap_today():
    for t in ("QDEL", "QFLD"):
        b = bars(t)
        for today in ("incl", "excl"):
            li, hi = brk_points(b, today)
            assert b.h[hi] / b.l[li] - 1 < 0.27
        assert b.o[T] / b.c[T - 1] - 1 < 0.04


def test_no_unintended_gaps_on_named_stocks():
    allowed = {(t, T) for t in EP_TODAY} | {("QDEL", T - 9), ("QFLD", T - 8), ("QEXT", T - 1)}
    for t in NAMED:
        b = bars(t)
        for i in range(1, N_SESSIONS):
            if (t, i) not in allowed:
                assert b.o[i] / b.c[i - 1] - 1 < 0.08, (t, i)
                if t not in ("QEXT",):
                    assert b.o[i] / b.c[i - 1] - 1 < 0.04, (t, i)


def test_non_ep_named_stocks_are_not_movers_today():
    for t in ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT", "QDEL", "QFLD"]:
        b = bars(t)
        assert b.v[T] < 2 * adv(b, T), t


# --------------------------------------------------------------------------- fillers
FILLERS = expected()["fillers"]


@pytest.mark.parametrize("ticker", FILLERS)
def test_filler_cannot_qualify_for_anything(ticker):
    b = bars(ticker)
    u = universe()[ticker]
    assert is_universe_member(ticker)
    assert 12 <= b.c[T - 1] <= 400
    for i in range(1, N_SESSIONS):
        assert abs(b.c[i] / b.c[i - 1] - 1) < 0.04  # no MOVERS day, no 4% move
        assert abs(b.o[i] / b.c[i - 1] - 1) < 0.04  # no gap >= 4% (EP needs 8%)
    for i in range(20, N_SESSIONS):
        assert b.v[i] < 2 * adv(b, i)
    # BRK/FORMING run-up: H/L over the last 61 rows < 30% (bound covers both windows).
    assert max(b.h[T - 60 :]) / min(b.l[T - 60 :]) - 1 < 0.30
    # LBO run-up: 126-session return measured at any candidate H in the last 66 rows < 30%.
    for i in range(T - 65, T + 1):
        assert max(b.h[i], b.c[i]) / min(b.c[i - 126], b.c[i - 127]) - 1 < 0.30
    # VCP Stage 2 needs close >= 1.30 x 52-week low.
    assert b.c[T] < 1.30 * min(b.l[T - 252 :])
    assert u["sector"] and u["type"] in ("CS", "ADRC")


def test_fillers_span_several_sectors_and_prices():
    u = universe()
    assert len({u[f]["sector"] for f in FILLERS}) >= 8
    closes = [bars(f).c[T] for f in FILLERS]
    assert min(closes) < 30 and max(closes) > 150


def test_fillers_have_no_catalyst_data():
    f = set(FILLERS)
    assert not f & {e["symbol"] for e in load_json("earnings.json")}
    assert not f & set(load_json("financials.json"))
    assert not f & {t for n in load_json("news.json") for t in n["tickers"]}
    assert not f & {t for x in load_json("filings_8k.json") for t in x["tickers"]}


# --------------------------------------------------------------------------- catalyst files
def test_earnings_entries_shape():
    keys = {
        "symbol",
        "date",
        "hour",
        "epsActual",
        "epsEstimate",
        "revenueActual",
        "revenueEstimate",
        "quarter",
        "year",
    }
    for e in load_json("earnings.json"):
        assert set(e) == keys
        assert e["hour"] in ("bmo", "amc")
        if e["date"] > SCAN_DATE:
            assert e["epsActual"] is None and e["revenueActual"] is None


def test_qern_earnings_are_four_sessions_after_the_scan_date():
    import pandas_market_calendars as mcal

    sched = mcal.get_calendar("XNYS").schedule(start_date="2026-09-26", end_date="2026-10-31")
    after = [d.strftime("%Y-%m-%d") for d in sched.index]
    qern = [e for e in load_json("earnings.json") if e["symbol"] == "QERN"]
    assert len(qern) == 1
    assert after.index(qern[0]["date"]) + 1 == 4  # 4 <= earnings_soon_sessions (10)


def test_other_breakouts_have_no_earnings_within_ten_sessions():
    import pandas_market_calendars as mcal

    sched = mcal.get_calendar("XNYS").schedule(start_date="2026-09-26", end_date="2026-12-31")
    after = [d.strftime("%Y-%m-%d") for d in sched.index]
    for e in load_json("earnings.json"):
        if e["symbol"] in ("QBRK", "QFAI", "QLSE", "QVOL", "QMEG", "QEXT"):
            assert after.index(e["date"]) + 1 > 10


def test_qneg_catalyst_data():
    earn = [e for e in load_json("earnings.json") if e["symbol"] == "QNEG"]
    assert len(earn) == 1 and earn[0]["date"] == SCAN_DATE and earn[0]["hour"] == "bmo"
    assert earn[0]["epsActual"] > earn[0]["epsEstimate"]
    fin = load_json("financials.json")["QNEG"]
    assert fin["epsGrowthQuarterlyYoy"] >= 100 or fin["revenueGrowthQuarterlyYoy"] >= 25
    cls = load_json("classifier.json")
    k8 = [x for x in load_json("filings_8k.json") if "QNEG" in x["tickers"]]
    assert k8 and all(cls[x["accession_number"]]["guidance"] == "raised" for x in k8)


def test_qsym_and_qunx_have_no_catalyst_and_sectors_are_as_designed():
    u = universe()
    for t in ("QSYM", "QUNX"):
        assert t not in {e["symbol"] for e in load_json("earnings.json")}
        assert t not in {x for n in load_json("news.json") for x in n["tickers"]}
        assert t not in {x for f in load_json("filings_8k.json") for x in f["tickers"]}
    assert u["QSYM"]["sector"] == u["QNEG"]["sector"]
    # No other universe member in QUNX's sector gaps >= 8% today.
    peers = [t for t in u if t != "QUNX" and u[t]["sector"] == u["QUNX"]["sector"]]
    assert peers
    for t in peers:
        b = bars(t)
        assert b.o[T] / b.c[T - 1] - 1 < 0.08, t


def test_qhot_and_qsml_have_news_today():
    news = load_json("news.json")
    for t in ("QHOT", "QSML"):
        items = [n for n in news if t in n["tickers"]]
        assert items and all(n["published_utc"].startswith(SCAN_DATE) for n in items)


def test_news_filings_and_classifier_shapes():
    labels = {"guidance", "fda", "contract", "m_and_a", "analyst", "other"}
    news = load_json("news.json")
    filings = load_json("filings_8k.json")
    cls = load_json("classifier.json")
    for n in news:
        assert set(n) == {"id", "tickers", "published_utc", "title", "description", "insights"}
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", n["published_utc"])
        for ins in n["insights"]:
            assert set(ins) == {"ticker", "sentiment", "sentiment_reasoning"}
    for f in filings:
        assert set(f) == {
            "accession_number",
            "cik",
            "tickers",
            "filing_date",
            "items",
            "primary_category",
            "supporting_text",
        }
        assert f["cik"] == universe()[f["tickers"][0]]["cik"]
    ids = {n["id"] for n in news} | {f["accession_number"] for f in filings}
    assert set(cls) <= ids
    for v in cls.values():
        assert set(v) == {"label", "guidance", "numbers"}
        assert v["label"] in labels
        assert v["guidance"] in ("raised", "lowered", "maintained", None)


# --------------------------------------------------------------------------- expected.json
def test_expected_dry_run_shape_and_codes():
    exp = expected()["expected_dry_run"]
    assert exp["scan_date"] == SCAN_DATE
    for a in exp["alerts"]:
        assert a["strategy"] in ("BRK", "LBO", "VCP", "EP2", "DEP")
        assert a["state"] in ("PAPER", "SHADOW")
        assert a["ticker"] in NAMED
    for t, by in exp["rejected"].items():
        for k, codes in by.items():
            allowed = UNIVERSE_CODES if k == "UNIVERSE" else BRK_CODES
            assert codes and set(codes) <= set(allowed), (t, k)
            assert codes == [c for c in allowed if c in codes]  # SPEC order
    for v in exp["ep"].values():
        assert v["status"] in ("CONFIRMED", "LISTED", "REJECTED")
        assert v["failed_rule"] in (None, *EP_CODES)
    assert set(exp["dep"].values()) <= {"TRACKING", "BASE READY", "FAILED"}
    order = [a["ticker"] for a in exp["alerts"]]
    assert order.index("QERN") > max(order.index("QBRK"), order.index("QFAI"))


def test_generator_reproduces_the_committed_files_byte_for_byte(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("synthetic_generate", FIX / "generate.py")
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # keep tests/fixtures free of __pycache__
    try:
        spec.loader.exec_module(gen)
    finally:
        sys.dont_write_bytecode = old
    gen.main(tmp_path)
    committed = sorted(
        p.relative_to(FIX)
        for p in FIX.rglob("*")
        if p.is_file() and p.suffix in (".csv", ".json", ".md")
    )
    produced = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file())
    assert committed == produced
    for rel in committed:
        assert (FIX / rel).read_bytes() == (tmp_path / rel).read_bytes(), rel
