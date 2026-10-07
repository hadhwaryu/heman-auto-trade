"""T2 features on the synthetic fixture suite (TASKS.md T0/T2; SPEC §4, §5, §7.2, §8.1).

Bars come from tests/fixtures/synthetic/bars/*.csv (key = ticker) and the reference from
universe.json (exchange converted to its MIC via config `universe.exchange_mics`, market
cap as a string, as T1 stores it). Values are checked against
expected.json["documented_values"] within each entry's stated tolerance.

The fixture documents both "incl" (window ends today) and "excl" readings. The trader
decided windows INCLUDE today except ADV/ADV$ (PROGRESS.md, T0 and T2), so only the "incl"
entries (and entries without a reading) are checked here.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from scanner.app.config import load_config
from scanner.app.features_table import build_features, build_market_row
from scanner.core.features.geometry import base_geometry
from scanner.core.features.indicators import mean_range_pct, mean_volume, pct_return
from scanner.core.features.neglect import NeglectSignals, is_neglected, neglect_signals

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
CFG = load_config()
EXPECTED = json.loads((FIX / "expected.json").read_text())
SCAN = date.fromisoformat(EXPECTED["scan_date"])
DOCS = EXPECTED["documented_values"]
BREAKOUT_SHAPED = ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT"]


@cache
def bars(ticker: str) -> pd.DataFrame:
    with (FIX / "bars" / f"{ticker}.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    return pd.DataFrame(
        {
            "date": [date.fromisoformat(r["date"]) for r in rows],
            "key": ticker,
            "ticker": ticker,
            "open": [float(r["open"]) for r in rows],
            "high": [float(r["high"]) for r in rows],
            "low": [float(r["low"]) for r in rows],
            "close": [float(r["close"]) for r in rows],
            "volume": [float(r["volume"]) for r in rows],
        }
    )


@cache
def history() -> pd.DataFrame:
    tickers = sorted(p.stem for p in (FIX / "bars").glob("*.csv"))
    return pd.concat([bars(t) for t in tickers], ignore_index=True)


@cache
def reference() -> dict[str, dict[str, Any]]:
    mic = {name: code for code, name in CFG["universe"]["exchange_mics"].items()}
    out: dict[str, dict[str, Any]] = {}
    for r in json.loads((FIX / "universe.json").read_text()):
        out[r["ticker"]] = {
            "cik": r["cik"],
            "type": r["type"],
            "exchange": mic[r["exchange"]],
            "sic": r["sic"],
            "market_cap": None if r["market_cap"] is None else str(r["market_cap"]),
        }
    return out


@cache
def table() -> pd.DataFrame:
    return build_features(history(), SCAN, reference(), CFG)


@cache
def prev_table() -> pd.DataFrame:
    prev = bars("QBRK")["date"].iloc[-2]
    return build_features(history(), prev, reference(), CFG)


def row(t: pd.DataFrame, key: str) -> pd.Series:
    rows = t[t["key"] == key]
    assert len(rows) == 1
    return rows.iloc[0]


def docs(metric: str, reading: str | None = "incl") -> list[dict[str, Any]]:
    out = []
    for d in DOCS:
        if d["metric"] != metric:
            continue
        today = d["params"].get("today")
        if today is not None and today != reading:
            continue
        out.append(d)
    assert out, f"no documented values for {metric}"
    return out


def ids(entries: list[dict[str, Any]]) -> list[str]:
    return [f"{d['ticker']}-{d['metric']}-{i}" for i, d in enumerate(entries)]


def close_to(got: float | None, d: dict[str, Any]) -> None:
    assert got is not None
    tol = float(d["tol"])
    assert abs(float(got) - float(d["value"])) <= tol + 1e-9, (d["ticker"], d["metric"], got)


# ---------------------------------------------------------------- universe


def test_table_has_a_row_per_fixture_ticker() -> None:
    tickers = {p.stem for p in (FIX / "bars").glob("*.csv")}
    assert set(table()["key"]) == tickers


def test_universe_members_match_fixture() -> None:
    t = table()
    members = set(t.loc[t["in_universe"].astype(bool), "key"])
    assert members == set(EXPECTED["universe_members"])


def test_qthn_rejected_for_price_only() -> None:
    q = row(table(), "QTHN")
    assert not bool(q["in_universe"])
    assert tuple(q["universe_reasons"]) == ("price",)


def test_qqq_excluded_as_etf() -> None:
    q = row(table(), "QQQ")
    assert not bool(q["in_universe"])
    assert "type" in tuple(q["universe_reasons"])
    assert q["rs_rank"] is None or bool(pd.isna(q["rs_rank"]))


@pytest.mark.parametrize("d", docs("prior_close", None), ids=ids(docs("prior_close", None)))
def test_prior_close(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])["prior_close"], d)


@pytest.mark.parametrize("d", docs("adv_dollars", None), ids=ids(docs("adv_dollars", None)))
def test_adv_dollars(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])["adv_dollars"], d)


@pytest.mark.parametrize("d", docs("adv_shares", None), ids=ids(docs("adv_shares", None)))
def test_adv_shares(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])["adv"], d)


@pytest.mark.parametrize("d", docs("market_cap", None), ids=ids(docs("market_cap", None)))
def test_market_cap(d: dict[str, Any]) -> None:
    got = row(table(), d["ticker"])["market_cap"]
    assert isinstance(got, Decimal)
    assert got == Decimal(str(int(d["value"])))


# ---------------------------------------------------------------- ADR%, EMAs, rising


@pytest.mark.parametrize("d", docs("adr_pct"), ids=ids(docs("adr_pct")))
def test_adr_pct_incl_today(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])["adr_pct"], d)


EMA_TODAY = [d for d in docs("ema", None) if d["params"]["offset"] == 0]
EMA_PREV = [d for d in docs("ema", None) if d["params"]["offset"] == -1]


@pytest.mark.parametrize("d", EMA_TODAY, ids=ids(EMA_TODAY))
def test_ema_today(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])[f"ema{d['params']['n']}"], d)


@pytest.mark.parametrize("d", EMA_PREV, ids=ids(EMA_PREV))
def test_ema_previous_session(d: dict[str, Any]) -> None:
    close_to(row(prev_table(), d["ticker"])[f"ema{d['params']['n']}"], d)


@pytest.mark.parametrize(
    "d", docs("ema21_rising_delta", None), ids=ids(docs("ema21_rising_delta", None))
)
def test_ema21_rising(d: dict[str, Any]) -> None:
    assert bool(row(table(), d["ticker"])["ema21_rising"]) is (d["value"] > 0)


@pytest.mark.parametrize("d", docs("ext_pct", None), ids=ids(docs("ext_pct", None)))
def test_ema9_extension(d: dict[str, Any]) -> None:
    r = row(table(), d["ticker"])
    close_to((r["close"] / r["ema9"] - 1) * 100, d)


def test_ema_flags_for_320_session_names() -> None:
    # 320 bars: EMA150 (needs 450) and EMA200 (needs 600) are SHORT; 9/21/50 VALID
    assert tuple(row(table(), "QBRK")["ema_flags"]) == (150, 200)


# ---------------------------------------------------------------- contraction and dry-up


def arrays(ticker: str) -> tuple[list[float], list[float], list[float], list[float]]:
    b = bars(ticker)
    return list(b["high"]), list(b["low"]), list(b["close"]), list(b["volume"])


@pytest.mark.parametrize("d", docs("brk_contraction_ratio"), ids=ids(docs("brk_contraction_ratio")))
def test_contraction_ratio(d: dict[str, Any]) -> None:
    highs, lows, _, _ = arrays(d["ticker"])
    short = mean_range_pct(highs, lows, 5)
    long_ = mean_range_pct(highs, lows, 20)
    assert short is not None and long_ is not None
    close_to(short / long_, d)


@pytest.mark.parametrize("d", docs("dryup_ratio"), ids=ids(docs("dryup_ratio")))
def test_dryup_ratio(d: dict[str, Any]) -> None:
    _, _, _, vols = arrays(d["ticker"])
    m5 = mean_volume(vols, 5)
    m50 = mean_volume(vols, 50)
    assert m5 is not None and m50 is not None
    close_to(m5 / m50, d)


# ---------------------------------------------------------------- base geometry (60 sessions)


@pytest.mark.parametrize("d", docs("brk_move_pct"), ids=ids(docs("brk_move_pct")))
def test_move_pct(d: dict[str, Any]) -> None:
    highs, lows, _, _ = arrays(d["ticker"])
    g = base_geometry(highs, lows, 60)
    assert g is not None
    close_to(g.move_pct, d)


@pytest.mark.parametrize("d", docs("brk_base_sessions"), ids=ids(docs("brk_base_sessions")))
def test_base_sessions(d: dict[str, Any]) -> None:
    highs, lows, _, _ = arrays(d["ticker"])
    g = base_geometry(highs, lows, 60)
    assert g is not None
    assert g.base_sessions == int(d["value"])


@pytest.mark.parametrize("d", docs("brk_pivot"), ids=ids(docs("brk_pivot")))
def test_pivot_is_h(d: dict[str, Any]) -> None:
    highs, lows, _, _ = arrays(d["ticker"])
    g = base_geometry(highs, lows, 60)
    assert g is not None
    close_to(g.high_h, d)


@pytest.mark.parametrize("d", docs("brk_depth_pct"), ids=ids(docs("brk_depth_pct")))
def test_depth_pct(d: dict[str, Any]) -> None:
    highs, lows, _, _ = arrays(d["ticker"])
    g = base_geometry(highs, lows, 60)
    assert g is not None
    close_to(g.depth_pct, d)


# ---------------------------------------------------------------- RS


@pytest.mark.parametrize("d", docs("rs_score", None), ids=ids(docs("rs_score", None)))
def test_rs_score(d: dict[str, Any]) -> None:
    close_to(row(table(), d["ticker"])["rs_score"], d)


@pytest.mark.parametrize("d", docs("rs_pct_below", None), ids=ids(docs("rs_pct_below", None)))
def test_rs_rank_from_fixture(d: dict[str, Any]) -> None:
    # rs_pct_below = 100 x (# members strictly lower) / n, n = 78 members.
    # IBD rank r = below + 1; pct = 1 + floor(98 x (r - 1)/(n - 1)).
    # e.g. QBRK: 92.307692% x 78 = 72 below -> 1 + floor(98 x 72/77) = 92.
    n = len(EXPECTED["universe_members"])
    below = round(d["value"] * n / 100)
    expected = 1 + (98 * below) // (n - 1)
    got = row(table(), d["ticker"])["rs_rank"]
    assert int(got) == expected


@pytest.mark.parametrize("ticker", BREAKOUT_SHAPED)
def test_breakout_shaped_rs_rank_at_least_70(ticker: str) -> None:
    assert int(row(table(), ticker)["rs_rank"]) >= int(CFG["breakout"]["brk"]["min_rs_rank"])


def test_rs_rank_only_for_members() -> None:
    t = table()
    for _, r in t.iterrows():
        if not bool(r["in_universe"]):
            assert r["rs_rank"] is None or bool(pd.isna(r["rs_rank"]))
        else:
            assert 1 <= int(r["rs_rank"]) <= 99


def test_leader_tags_on_fixture() -> None:
    # 78 members: pct >= 98 needs rank 78 (rank 77 gives 1 + floor(98 x 76/77) = 97),
    # so each window has exactly one leader (the best return; ties aside).
    t = table()
    members = t[t["in_universe"].astype(bool)]
    tagged = members[members["leader"].notna()]
    assert 1 <= len(tagged) <= 3
    assert all(str(v).startswith("LEADER ") for v in tagged["leader"])
    r21 = {k: pct_return(list(bars(k)["close"]), 21) for k in members["key"]}
    best = max(r21, key=lambda k: r21[k] or float("-inf"))
    assert "1M" in str(row(t, best)["leader"])


# ---------------------------------------------------------------- sectors and cap


def test_sector_matches_fixture() -> None:
    t = table()
    for r in json.loads((FIX / "universe.json").read_text()):
        got = row(t, r["ticker"])["sector"]
        if r["sector"] is None:
            assert got is None or bool(pd.isna(got))
        else:
            assert got == r["sector"]


def test_cap_tags() -> None:
    t = table()
    assert row(t, "QMEG")["cap_tag"] == "LARGE"  # $450B
    assert row(t, "QBRK")["cap_tag"] == "MID"  # $4.2B
    assert row(t, "QTHN")["cap_tag"] == "SMALL"  # $0.85B
    assert row(t, "QDEL")["cap_tag"] == "MID"  # $2.1B


# ---------------------------------------------------------------- market row


def test_market_row_on_fixture() -> None:
    t = table()
    m = build_market_row(t, history(), SCAN, None, CFG)
    members = t[t["in_universe"].astype(bool) & (t["bars"] >= 50)]
    above = sum(1 for _, r in members.iterrows() if r["close"] > r["ema50"])
    assert m["breadth50"] == pytest.approx(100.0 * above / len(members))
    assert m["breadth_flag"] == "uptrend n/a"
    assert m["index_trend"] in {"UP", "DOWN"}
    values = list(m["sector_thirds"].values())
    # 11 sectors among members -> 4 top, 4 middle, 3 bottom
    assert len(values) == 11
    assert (values.count("top"), values.count("middle"), values.count("bottom")) == (4, 4, 3)


# ---------------------------------------------------------------- NEGLECTED / EXTENDED inputs


def test_qneg_neglect_inputs_before_gap() -> None:
    _, _, closes, vols = arrays("QNEG")
    pre_c, pre_v = closes[:-1], vols[:-1]  # measured on t-1, before the gap
    ret = next(d for d in docs("ret_pct", None) if d["ticker"] == "QNEG")
    close_to(pct_return(pre_c, 126), ret)
    p = row(prev_table(), "QNEG")
    s = neglect_signals(pre_c, pre_v, p["ema50"], p["ema200"], CFG["catalyst"]["tags"])
    # documented: ret126 -5.70% in range; max vol/ADV 1.185 <= 2; close 40 < EMA50 40.918
    assert s == NeglectSignals(return_in_range=True, quiet_volume=True, below_trend=True)
    assert is_neglected(s, int(CFG["catalyst"]["tags"]["neglected_min_signals"])) is True


def test_qhot_extended_input() -> None:
    _, _, closes, _ = arrays("QHOT")
    d = next(x for x in docs("ret_pct", None) if x["ticker"] == "QHOT")
    close_to(pct_return(closes[:-1], 63), d)
