"""FORMING and MOVERS feeder lists (SPEC §8.4; agent reading 2026-10-07 · T4 for FORMING).

FORMING = universe member passing the run-up + base-length rules of BRK, LBO or VCP and
failing 1-2 of {contraction, dry_up, near_pivot}; ranked by fewest missing, then
contraction ratio ascending; max 5. Tags are read from `candidate.data["tags"]`, the
"what's missing" lines from `candidate.data["missing"]`.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, FeederPlugin
from scanner.core.strategies.feeders import forming, movers
from tests.fakes.breakout import (
    LBO_ANCHORS,
    bars,
    brk_bars,
    brk_shape,
    context,
    feature_row,
    features,
    history,
    path,
)

# Reference BRK shape (move 60%, base 14, depth 12.5%); ADR 5.5 -> near-pivot band 73.4-80.
CONTRACTION_FAIL = {"mean_range_short": 4.62, "mean_range_long": 5.5}  # 0.84 >= 0.70
DRY_FAIL = {"mean_volume_short": 1_200_000.0}  # 1.2M vs 1M
PIVOT_FAIL = {"close": 72.0, "ema9": 71.0}  # 72 < 73.4


def ratio(r: float) -> dict[str, float]:
    return {"mean_range_short": round(r * 5.5, 4), "mean_range_long": 5.5}


def forming_detect(
    rows: list[dict[str, Any]], frames: list[pd.DataFrame] | None = None, **extra: Any
) -> list[Candidate]:
    frames = frames if frames is not None else [brk_bars(r["ticker"]) for r in rows]
    ctx = context("feeders.forming", history(*frames), **extra)
    return forming.PLUGIN.detect(features(rows), ctx)


def test_feeder_metadata() -> None:
    assert isinstance(forming.PLUGIN, FeederPlugin) and isinstance(movers.PLUGIN, FeederPlugin)
    assert (forming.PLUGIN.key, forming.PLUGIN.code) == ("feeders.forming", "FORMING")
    assert (movers.PLUGIN.key, movers.PLUGIN.code) == ("feeders.movers", "MOVERS")


def test_forming_ranking_and_max_5() -> None:
    rows = [
        feature_row("A1", **CONTRACTION_FAIL),  # 1 missing, ratio 0.84
        feature_row("A2", **DRY_FAIL),  # 1 missing, ratio 0.5
        feature_row("A3", **ratio(0.6), **PIVOT_FAIL),  # 1 missing, ratio 0.6
        feature_row("B1", **ratio(0.9), **DRY_FAIL),  # 2 missing, ratio 0.9
        feature_row("B2", **ratio(0.4), **DRY_FAIL, **PIVOT_FAIL),  # 2 missing, ratio 0.4
        feature_row("B3", **ratio(0.95), **PIVOT_FAIL),  # 2 missing, ratio 0.95 -> 6th, cut
        feature_row("C0", **ratio(0.9), **DRY_FAIL, **PIVOT_FAIL),  # 3 missing -> out
        feature_row("D0"),  # 0 missing (a full BRK) -> out
        feature_row("F0", in_universe=False, **CONTRACTION_FAIL),  # not a member -> out
    ]
    found = forming_detect(rows)
    assert [c.ticker for c in found] == ["A2", "A3", "A1", "B2", "B1"]
    assert all(c.strategy == "feeders.forming" for c in found)


def test_forming_requires_run_up() -> None:
    # L 70 -> H 80 = 14.3% < 30%: fails BRK move (and LBO/VCP base/run-up) -> not FORMING.
    shape = brk_shape("E0", low=70.0, high=80.0, base_low=72.0)
    assert forming_detect([feature_row("E0", **CONTRACTION_FAIL)], [shape]) == []


def test_forming_does_not_require_depth() -> None:
    # Base low 60: depth 25% > 20% fails BRK, but FORMING only needs run-up + base length.
    shape = brk_shape("G0", base_low=60.0)
    found = forming_detect([feature_row("G0", **CONTRACTION_FAIL)], [shape])
    assert [c.ticker for c in found] == ["G0"]


def test_forming_via_lbo_run_up() -> None:
    # LBO shape: BRK move only 21.8%, but LBO base (45) and prior return (+66.7%) pass.
    row = feature_row("LB0", close=95.0, ema9=93.0, ema21=90.0, **CONTRACTION_FAIL)
    found = forming_detect([row], [bars("LB0", path(LBO_ANCHORS))])
    assert [c.ticker for c in found] == ["LB0"]


def test_forming_missing_lines() -> None:
    found = {c.ticker: c for c in forming_detect(
        [feature_row("A1", **CONTRACTION_FAIL), feature_row("B1", **ratio(0.9), **DRY_FAIL)]
    )}  # fmt: skip
    missing = list(found["A1"].data["missing"])
    assert missing == ["needs tighter range: 0.84 vs 0.70"]
    assert len(found["B1"].data["missing"]) == 2


def test_forming_mover_tag() -> None:
    rows = [feature_row("A1", **CONTRACTION_FAIL), feature_row("A2", **DRY_FAIL)]
    found = {c.ticker: c for c in forming_detect(rows, recent_movers=frozenset({"A1"}))}
    assert "MOVER" in found["A1"].data.get("tags", [])
    assert "MOVER" not in found["A2"].data.get("tags", [])


# ================================================================ MOVERS


def mover(
    ticker: str,
    *,
    prior: float = 50.0,
    close: float = 60.0,
    volume: float = 3_000_000.0,
    rs: int = 90,
    **over: Any,
) -> tuple[dict[str, Any], pd.DataFrame]:
    row = feature_row(ticker, close=close, prior_close=prior, adv=1_000_000.0, rs_rank=rs, **over)
    frame = bars(ticker, [prior, close], volumes=[1_000_000.0, volume])
    return row, frame


def movers_detect(items: list[tuple[dict[str, Any], pd.DataFrame]], **extra: Any) -> list[str]:
    ctx = context("feeders.movers", history(*[f for _, f in items]), **extra)
    return [c.ticker for c in movers.PLUGIN.detect(features([r for r, _ in items]), ctx)]


def test_movers_boundaries() -> None:
    items = [
        mover("M1", close=52.0, volume=2_000_000.0, rs=70),  # exactly 4%, 2x ADV, RS 70: in
        mover("M2", close=51.99),  # 3.98%: out
        mover("M3", volume=1_999_999.0),  # just under 2x ADV: out
        mover("M4", rs=69),  # out
        mover("M5"),  # EP today: out
        mover("M6", in_universe=False),  # out
    ]
    assert movers_detect(items, ep_today=frozenset({"M5"})) == ["M1"]


def test_movers_ranked_by_rs_then_ticker_and_returns_all() -> None:
    items = [mover(t, rs=rs) for t, rs in
             [("N1", 80), ("ZED", 95), ("N3", 82), ("ABC", 95), ("N2", 81), ("N4", 83),
              ("M1", 70)]]  # fmt: skip
    assert movers_detect(items) == ["ABC", "ZED", "N4", "N3", "N2", "N1", "M1"]
