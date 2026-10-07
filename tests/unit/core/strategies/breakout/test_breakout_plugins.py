"""BRK / LBO / VCP plugins: detect, tags, levels, checklist, score inputs, profile
(SPEC §6.1, §8.1-§8.3, §9, §11.3; trader decisions 2026-10-07 · T4).

Levels are exact Decimals (PROGRESS T4: rounding happens later in core/risk), so every
expected value below is a Decimal computed by hand from the cents in the test bars.
Tags are read from `candidate.data["tags"]`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from scanner.core.strategies.base import Candidate, StrategyPlugin
from scanner.core.strategies.breakout import brk, lbo, vcp
from scanner.core.strategies.breakout.triggered import mark_triggered
from scanner.core.strategies.placeholder import PLACEHOLDER_VERSION
from tests.fakes.breakout import (
    AS_OF,
    BOTH_ANCHORS,
    LBO_ANCHORS,
    UPCOMING,
    VCP_PASS,
    VCP_WIDE,
    bars,
    brk_bars,
    context,
    ema_row,
    feature_row,
    features,
    history,
    path,
    vcp_volumes,
)

BRK_CODES = [
    "move", "base", "depth", "contraction", "trend", "dry_up", "adr", "rs", "near_pivot",
    "not_extended",
]  # fmt: skip


def tags(c: Candidate) -> list[str]:
    return list(c.data.get("tags", []))


def detect_brk(
    rows: list[dict[str, Any]], frames: list[pd.DataFrame] | None = None, **extra: Any
) -> list[Candidate]:
    frames = frames if frames is not None else [brk_bars(r["ticker"]) for r in rows]
    return brk.PLUGIN.detect(features(rows), context("breakout.brk", history(*frames), **extra))


def one_brk(**over: Any) -> Candidate:
    today_low = over.pop("today_low", 75.0)
    close = over.get("close", 76.0)
    found = detect_brk(
        [feature_row("AAA", **over)], [brk_bars("AAA", today_low=today_low, close=close)]
    )
    assert [c.ticker for c in found] == ["AAA"]
    return found[0]


# ================================================================ metadata


@pytest.mark.parametrize(
    ("module", "key", "code"),
    [(brk, "breakout.brk", "BRK"), (lbo, "breakout.lbo", "LBO"), (vcp, "breakout.vcp", "VCP")],
)
def test_plugin_metadata(module: Any, key: str, code: str) -> None:
    plugin = module.PLUGIN
    assert isinstance(plugin, StrategyPlugin)
    assert (plugin.key, plugin.code, plugin.pack) == (key, code, "Base Breakout")
    assert plugin.version and plugin.version != PLACEHOLDER_VERSION


@pytest.mark.parametrize("module", [brk, lbo, vcp])
def test_breakouts_are_renewable(module: Any) -> None:
    assert module.PLUGIN.management_profile().renewable is True


# ================================================================ BRK detect + tags


def test_brk_detects_a_passing_universe_member() -> None:
    c = one_brk()
    assert (c.strategy, c.as_of) == ("breakout.brk", AS_OF)
    assert "EARNINGS SOON" not in tags(c)


def test_brk_ignores_non_universe_members() -> None:
    assert detect_brk([feature_row("AAA", in_universe=False)]) == []


def test_brk_ignores_failing_stocks() -> None:
    assert detect_brk([feature_row("AAA", rs_rank=69)]) == []


@pytest.mark.parametrize(
    ("when", "soon"),
    [
        (AS_OF, True),  # today = session 0
        (UPCOMING[0], True),  # session 1
        (UPCOMING[9], True),  # session 10: in
        (UPCOMING[10], False),  # session 11: out
    ],
)
def test_earnings_soon_in_at_10_sessions_out_at_11(when: date, soon: bool) -> None:
    found = detect_brk([feature_row("AAA")], next_earnings={"AAA": when})
    assert ("EARNINGS SOON" in tags(found[0])) is soon
    assert bool(brk.PLUGIN.score_inputs(found[0]).values["earnings_soon"]) is soon


def test_earnings_soon_candidates_sort_last_else_ticker_order() -> None:
    rows = [feature_row(t) for t in ("CCC", "AAA", "BBB")]
    found = detect_brk(rows, next_earnings={"AAA": UPCOMING[3], "CCC": UPCOMING[14]})
    # CCC's earnings are session 15: not soon. AAA is soon -> last.
    assert [c.ticker for c in found] == ["BBB", "CCC", "AAA"]


def test_leader_tag_passes_through() -> None:
    c = one_brk(leader="LEADER 1M·3M")
    assert "LEADER 1M·3M" in tags(c)
    assert brk.PLUGIN.score_inputs(c).values["leader"]
    assert not brk.PLUGIN.score_inputs(one_brk()).values["leader"]


# ================================================================ BRK levels (§8.1, §11.3)


def test_brk_levels_adr_cap_binds() -> None:
    # pivot = H = 80; stop = max(today_low 75, 80 x (1 - 5.5/100) = 75.6) = 75.6;
    # T1 = 80 + 2 x (80 - 75.6) = 88.8; T2 = 80 + 0.5 x (80 - 50) = 95; expiry = next session.
    lv = brk.PLUGIN.levels(one_brk())
    assert lv.trigger == Decimal("80")
    assert lv.stop_loss == Decimal("75.6")
    assert lv.t1 == Decimal("88.8")
    assert lv.t2 == Decimal("95")
    assert lv.expiry == UPCOMING[0]
    for v in (lv.trigger, lv.stop_loss, lv.t1, lv.t2):
        assert isinstance(v, Decimal)


def test_brk_levels_today_low_binds() -> None:
    # today low 77 > 75.6 -> stop 77; T1 = 80 + 2 x 3 = 86; T2 unchanged 95.
    lv = brk.PLUGIN.levels(one_brk(today_low=77.0, close=78.0, ema9=77.5))
    assert lv.stop_loss == Decimal("77")
    assert lv.t1 == Decimal("86")
    assert lv.t2 == Decimal("95")


def test_brk_levels_exact_decimal_with_awkward_adr() -> None:
    # ADR 4.37: stop = 80 x (1 - 0.0437) = 76.504 (exact; float would give 76.50399...).
    # today low 75 < 76.504. T1 = 80 + 2 x 3.496 = 86.992.
    lv = brk.PLUGIN.levels(one_brk(adr_pct=4.37))
    assert lv.stop_loss == Decimal("76.504")
    assert lv.t1 == Decimal("86.992")


# ================================================================ checklist (§9)


def statuses(c: Candidate) -> dict[str, str]:
    return {i.rule: i.status for i in brk.PLUGIN.checklist(c)}


def test_checklist_one_item_per_rule_in_order() -> None:
    items = brk.PLUGIN.checklist(one_brk())
    assert [i.rule for i in items] == BRK_CODES
    assert {i.status for i in items} <= {"PASS", "WARN"}


@pytest.mark.parametrize(("rs", "status"), [(77, "WARN"), (78, "PASS"), (70, "WARN")])
def test_checklist_warn_at_exactly_10pct_of_threshold(rs: int, status: str) -> None:
    # threshold 70: |77 - 70| = 7 = 10% x 70 -> WARN; |78 - 70| = 8 > 7 -> PASS.
    assert statuses(one_brk(rs_rank=rs))["rs"] == status


@pytest.mark.parametrize(("adr", "status"), [(4.25, "WARN"), (4.5, "PASS")])
def test_checklist_adr_margin(adr: float, status: str) -> None:
    # threshold 4: 0.25 <= 0.4 -> WARN; 0.5 > 0.4 -> PASS.
    assert statuses(one_brk(adr_pct=adr))["adr"] == status


@pytest.mark.parametrize(("short", "status"), [(3.25, "WARN"), (2.75, "PASS")])
def test_checklist_contraction_margin(short: float, status: str) -> None:
    # ratio 3.25/5 = 0.65: |0.65 - 0.7| = 0.05 <= 0.07 -> WARN; 2.75/5 = 0.55 -> PASS.
    c = one_brk(mean_range_short=short, mean_range_long=5.0)
    assert statuses(c)["contraction"] == status


def test_checklist_range_rules_use_the_nearer_bound() -> None:
    # base 14 in (5, 30): nearer bound 5, |14 - 5| = 9 > 0.5 -> PASS.
    # near pivot: band (73.4, 80); close 76 is 2.6 above 73.4 <= 7.34 -> WARN.
    s = statuses(one_brk())
    assert s["base"] == "PASS"
    assert s["near_pivot"] == "WARN"
    assert s["move"] == "PASS"  # 60% vs 30


# ================================================================ score inputs (§9)


def test_score_inputs_values() -> None:
    c = one_brk(sector_third="middle")
    v = brk.PLUGIN.score_inputs(c).values
    assert {"checks", "stop_distance_pct", "leader", "sector_third", "index_trend",
            "earnings_soon"} <= set(v)  # fmt: skip
    assert float(v["stop_distance_pct"]) == pytest.approx(5.5)  # (80 - 75.6)/80
    assert v["sector_third"] == "middle"
    assert v["index_trend"] == "UP"
    assert not v["earnings_soon"]


# ================================================================ LBO plugin


def lbo_row(ticker: str = "LLL", **over: Any) -> dict[str, Any]:
    base = {"close": 95.0, "prior_close": 94.5, "ema9": 93.0, "ema21": 90.0}
    base.update(over)
    return feature_row(ticker, **base)


def detect(module: Any, key: str, row: dict[str, Any], frame: pd.DataFrame) -> list[Candidate]:
    return module.PLUGIN.detect(features([row]), context(key, history(frame)))


def test_lbo_detects_and_levels() -> None:
    found = detect(lbo, "breakout.lbo", lbo_row(), bars("LLL", path(LBO_ANCHORS)))
    assert [c.ticker for c in found] == ["LLL"]
    lv = lbo.PLUGIN.levels(found[0])
    # pivot = H = 100; stop = max(today low 95, 100 x 0.945 = 94.5) = 95; T1 = 100 + 2 x 5;
    # T2 = 100 + 0.5 x (100 - L126 60) = 120.
    assert (lv.trigger, lv.stop_loss, lv.t1, lv.t2) == (
        Decimal("100"), Decimal("95"), Decimal("110"), Decimal("120"),
    )  # fmt: skip
    assert lv.expiry == UPCOMING[0]


def test_stock_meeting_brk_and_lbo_is_reported_once_as_brk() -> None:
    frame = bars("LLL", path(BOTH_ANCHORS))
    assert [c.ticker for c in detect(brk, "breakout.brk", lbo_row(), frame)] == ["LLL"]
    assert detect(lbo, "breakout.lbo", lbo_row(), frame) == []


# ================================================================ VCP plugin


def vcp_detect(anchors: list[tuple[int, float]]) -> list[Candidate]:
    closes = path(anchors)
    row = ema_row("VVV", closes, adr_pct=3.0, rs_rank=90)
    return detect(vcp, "breakout.vcp", row, bars("VVV", closes, volumes=vcp_volumes()))


def test_vcp_detects_with_pivot_and_levels() -> None:
    found = vcp_detect(VCP_PASS)
    assert [c.ticker for c in found] == ["VVV"]
    c = found[0]
    assert c.data["depths"] == "18→9→4%"
    assert "VCP WIDE" not in tags(c)
    lv = vcp.PLUGIN.levels(c)
    # pivot 95; stop = max(final low 91.2, 95 x 0.92 = 87.4) = 91.2; T1 = 95 + 2 x 3.8 = 102.6;
    # T2 = 95 + 0.5 x (100 - L126 69.76) = 110.12.
    assert lv.trigger == Decimal("95")
    assert lv.stop_loss == Decimal("91.2")
    assert lv.t1 == Decimal("102.6")
    assert lv.t2 == Decimal("110.12")
    assert lv.expiry == UPCOMING[0]


def test_vcp_wide_when_8pct_cap_binds() -> None:
    # 24 -> 15 -> 9%: final low 86.45 < 95 x 0.92 = 87.4 -> stop 87.4, tag VCP WIDE;
    # T1 = 95 + 2 x 7.6 = 110.2.
    found = vcp_detect(VCP_WIDE)
    assert [c.ticker for c in found] == ["VVV"]
    assert "VCP WIDE" in tags(found[0])
    assert found[0].data["depths"] == "24→15→9%"
    lv = vcp.PLUGIN.levels(found[0])
    assert lv.stop_loss == Decimal("87.4")
    assert lv.t1 == Decimal("110.2")


# ================================================================ triggered check (§8.4)


def test_mark_triggered_high_at_or_above_pivot() -> None:
    pivots = [
        ("AAA", "breakout.brk", Decimal("50.10")),
        ("BBB", "breakout.vcp", Decimal("80.3")),
        ("CCC", "breakout.lbo", Decimal("20.00")),
    ]
    highs = {"AAA": 50.1, "BBB": 80.3, "CCC": 19.99}
    assert mark_triggered(pivots, highs) == [
        ("AAA", "breakout.brk", Decimal("50.10"), True),  # equal -> TRIGGERED
        ("BBB", "breakout.vcp", Decimal("80.3"), True),  # 80.3 float is below 80.3 exactly
        ("CCC", "breakout.lbo", Decimal("20.00"), False),
    ]


def test_mark_triggered_above() -> None:
    assert mark_triggered([("AAA", "breakout.brk", Decimal("10"))], {"AAA": 10.01}) == [
        ("AAA", "breakout.brk", Decimal("10"), True)
    ]
