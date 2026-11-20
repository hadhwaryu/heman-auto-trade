"""T2 audit findings A1-A5 plus the trader's 'no breadth' decision (2026-10-07)."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from scanner.app.config import load_config
from scanner.app.features_table import build_features, build_market_row
from tests.unit.app.test_features_table import (
    AS_OF,
    HISTORY,
    REFERENCE,
    A,
    B,
    C,
    E,
    frame,
    missing,
    ref,
    row,
)

CFG = load_config()


def test_index_trend_reads_only_the_index_ticker() -> None:
    # A1: QQQ falls; the members (A, B, C rise; E rises) must not leak into the trend.
    falling = frame("QQQ", [200.0 - i for i in range(80)], [5e7] * 80)
    hist = pd.concat([A, B, C, E, falling], ignore_index=True)
    t = build_features(hist, AS_OF, REFERENCE, CFG)
    assert build_market_row(t, hist, AS_OF, None, CFG)["index_trend"] == "DOWN"


def test_renamed_key_uses_its_current_ticker() -> None:
    # A3: a key whose early rows traded as OLD and later as NEW takes NEW's reference.
    ren = frame("NEW", [20.0] * 63 + [24.0], [2e6] * 64)
    ren["key"] = "CIK9"
    ren.loc[ren.index[:63], "ticker"] = "OLD"
    hist = pd.concat([HISTORY, ren], ignore_index=True)
    t = build_features(hist, AS_OF, {**REFERENCE, "NEW": ref()}, CFG)
    r = row(t, "CIK9")
    assert r["ticker"] == "NEW"
    assert r["sector"] == "Technology"
    assert bool(r["in_universe"]) is True
    assert not missing(r["rs_rank"])


def test_single_bar_ticker() -> None:
    # A5: one bar on as_of: no prior close, no ADV$, no RS; rejected for price and ADV$.
    hist = pd.concat([HISTORY, frame("ONE", [30.0], [5e6])], ignore_index=True)
    t = build_features(hist, AS_OF, {**REFERENCE, "ONE": ref()}, CFG)
    r = row(t, "ONE")
    assert missing(r["prior_close"])
    assert missing(r["rs_score"])
    assert bool(r["in_universe"]) is False
    assert tuple(r["universe_reasons"]) == ("price", "adv_dollars")


def test_no_breadth_runs_defensive_with_breadth_na() -> None:
    # Trader decision: breadth50 not computable -> DEFENSIVE (multiplier 0.25) and the header
    # flag is 'breadth n/a' (not a BREADTH DISAGREE comparison against an unknown value).
    hist = pd.concat([E, frame("QQQ", [100.0 + i for i in range(80)], [5e7] * 80)])
    t = build_features(hist, AS_OF, REFERENCE, CFG)
    m = build_market_row(t, hist, AS_OF, Decimal("40"), CFG)
    assert m["breadth50"] is None
    assert m["level"] == "DEFENSIVE"
    assert m["multiplier"] == Decimal("0.25")
    assert m["breadth_flag"] == "breadth n/a"
    assert m["sector_thirds"] == {}


def test_rs_rank_is_an_int() -> None:
    t = build_features(HISTORY, AS_OF, REFERENCE, CFG)
    for _, r in t.iterrows():
        if not missing(r["rs_rank"]):
            assert type(r["rs_rank"]) is int
