"""T4 audit findings: float drift at exact thresholds, VCP/LBO edges, zigzag, checklist,
look-ahead and FORMING details (SPEC §8, §9; PROGRESS 2026-10-07 · T4)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from scanner.core.features.compare import at_least, at_most, below
from scanner.core.strategies.breakout import brk, lbo, vcp
from scanner.core.strategies.breakout.rules import (
    evaluate_brk,
    evaluate_common,
    evaluate_lbo,
    evaluate_vcp,
    zigzag,
)
from scanner.core.strategies.feeders import forming, movers
from tests.fakes.breakout import (
    AS_OF,
    CFG,
    LBO_ANCHORS,
    LBO_FAR_ANCHORS,
    UPCOMING,
    VCP_PASS,
    VCP_TREND,
    VCP_WIDE,
    bars,
    brk_bars,
    brk_shape,
    context,
    ema_row,
    feature_row,
    features,
    history,
    path,
    vcp_volumes,
)

TOL = float(CFG["features"]["compare_rel_tol"])


# ---------------------------------------------------------------- helpers in compare.py


def test_compare_helpers() -> None:
    assert at_least(29.999999999999982, 30.0, TOL) and not at_least(29.99, 30.0, TOL)
    assert at_most(20.000000000000004, 20.0, TOL) and not at_most(20.01, 20.0, TOL)
    assert below(0.69, 0.7, TOL) and not below(0.7, 0.7, TOL) and not below(0.71, 0.7, TOL)
    assert at_least(0.0, 0.0, TOL) and at_most(0.0, 0.0, TOL) and not below(0.0, 0.0, TOL)


# ---------------------------------------------------------------- float drift (cent prices)


def test_brk_move_exactly_30pct_with_cent_prices() -> None:
    # 13.52 / 10.40 - 1 is exactly 30% in cents but 29.999999999999982 in floats.
    shape = brk_shape("AAA", low=10.40, high=13.52, base_low=12.0, close=12.8)
    ev = evaluate_brk(feature_row("AAA", close=12.8, ema9=12.7), shape, CFG)
    assert "move" not in ev.failed


def test_brk_depth_exactly_20pct_with_cent_prices() -> None:
    # (10.30 - 8.24) / 10.30 = 20% exactly; float 20.000000000000004.
    shape = brk_shape("AAA", low=7.0, high=10.30, base_low=8.24, close=9.9)
    ev = evaluate_brk(feature_row("AAA", close=9.9, ema9=9.8), shape, CFG)
    assert "depth" not in ev.failed


def lbo_row(**over: Any) -> dict[str, Any]:
    base = {"close": 95.0, "prior_close": 94.5, "ema9": 93.0, "ema21": 90.0}
    base.update(over)
    return feature_row("LLL", **base)


def test_lbo_depth_exactly_30pct() -> None:
    closes = path([(0, 47.2), (128, 60.0), (254, 100.0), (270, 70.0), (299, 95.0)])
    assert "depth" not in evaluate_lbo(lbo_row(), bars("LLL", closes), CFG).failed


def test_lbo_prior_return_exactly_30pct_with_cent_prices() -> None:
    closes = path([(0, 9.0), (128, 10.40), (254, 13.52), (270, 11.0), (299, 12.9)])
    row = lbo_row(close=12.9, ema9=12.8, ema21=12.6)
    assert "prior_return" not in evaluate_lbo(row, bars("LLL", closes), CFG).failed


def test_lbo_near_high_with_cent_prices() -> None:
    # 0.85 x 11.80 = 10.03 exactly; float 10.030000000000001.
    closes = path([(0, 8.0), (128, 8.5), (254, 11.80), (270, 9.5), (299, 10.03)])
    ev = evaluate_lbo(lbo_row(close=10.03, ema9=10.0, ema21=9.9), bars("LLL", closes), CFG)
    assert "near_high" not in ev.failed


def test_near_pivot_low_bound_with_cent_prices() -> None:
    # 20 x (1 - 1.5 x 4.2/100) = 18.74 exactly.
    res = {r.code: r.passed for r in evaluate_common(
        feature_row("AAA", close=18.74, ema9=18.7, adr_pct=4.2), 20.0, CFG)}  # fmt: skip
    assert res["near_pivot"] is True


def test_not_extended_exactly_two_adr_with_round_numbers() -> None:
    # 55/50 - 1 = 10% = 2 x 5%; float 0.10000000000000009.
    res = {r.code: r.passed for r in evaluate_common(
        feature_row("AAA", close=55.0, ema9=50.0, adr_pct=5.0), 60.0, CFG)}  # fmt: skip
    assert res["not_extended"] is True


def test_movers_exactly_4pct_with_cent_prices() -> None:
    row = feature_row("MMM", close=16.90, prior_close=16.25, adv=1_000_000.0, rs_rank=70)
    frame = bars("MMM", [16.25, 16.90], volumes=[1_000_000.0, 2_000_000.0])
    found = movers.PLUGIN.detect(features([row]), context("feeders.movers", history(frame)))
    assert [c.ticker for c in found] == ["MMM"]


# ---------------------------------------------------------------- VCP edges


def vcp_eval(anchors: list[tuple[int, float]], volumes: list[float] | None = None,
             **over: Any):  # type: ignore[no-untyped-def]  # fmt: skip
    closes = path(anchors)
    frame = bars("VVV", closes, volumes=volumes if volumes is not None else vcp_volumes())
    row = ema_row("VVV", closes, **{"adr_pct": 3.0, "rs_rank": 90, **over})
    return evaluate_vcp(row, frame, CFG)


def test_vcp_contraction_ratio_exactly_075_passes() -> None:
    # depths 20 -> 15 -> 4: 15 = 0.75 x 20.
    ev = vcp_eval([*VCP_TREND, (262, 80.0), (272, 96.0), (280, 81.6), (287, 95.0),
                   (293, 91.2), (299, 93.5)])  # fmt: skip
    assert ev.values["depths"] == pytest.approx([20.0, 15.0, 4.0])
    assert "contractions" not in ev.failed


def test_vcp_first_contraction_exactly_35pct_passes() -> None:
    ev = vcp_eval([*VCP_TREND, (262, 65.0), (272, 97.0), (280, 85.36), (287, 95.0),
                   (293, 91.2), (299, 93.5)])  # fmt: skip
    assert ev.values["depths"][0] == pytest.approx(35.0)
    assert "first_depth" not in ev.failed


def test_vcp_final_contraction_exactly_10pct_passes() -> None:
    ev = vcp_eval([*VCP_TREND, (262, 80.0), (272, 97.0), (280, 82.45), (287, 95.0),
                   (293, 85.5), (299, 93.5)])  # fmt: skip
    assert ev.values["depths"][-1] == pytest.approx(10.0)
    assert "final_depth" not in ev.failed


def test_vcp_exactly_two_contractions_pass_the_count() -> None:
    ev = vcp_eval([*VCP_TREND, (262, 82.0), (287, 95.0), (293, 91.2), (299, 93.5)])
    assert len(ev.values["depths"]) == 2
    assert "contractions" not in ev.failed


@pytest.mark.parametrize(
    ("over", "passes"),
    [({}, True), ({"close": "ema50"}, False), ({"ema50": "ema150"}, False),
     ({"ema150": "ema200"}, False)],
)  # fmt: skip
def test_vcp_stage2_stacking_is_strict(over: dict[str, str], passes: bool) -> None:
    closes = path(VCP_PASS)
    row = ema_row("VVV", closes, adr_pct=3.0, rs_rank=90)
    for target, source in over.items():
        row[target] = row[source]
    ev = evaluate_vcp(row, bars("VVV", closes, volumes=vcp_volumes()), CFG)
    assert ("stage2_trend" not in ev.failed) is passes


def test_vcp_ema200_must_rise() -> None:
    closes = [100.0] * 300
    row = ema_row("VVV", closes, close=110.0, ema50=105.0, ema150=102.0, ema200=100.0,
                  adr_pct=3.0, rs_rank=90)  # fmt: skip
    assert "stage2_trend" in evaluate_vcp(row, bars("VVV", closes), CFG).failed


def test_vcp_zigzag_swing_uses_adr_when_larger() -> None:
    # ADR 5%: the 95 -> 91.2 dip (4%) is below the swing, so depths are [18, 9], pivot 97.
    ev = vcp_eval(VCP_PASS, adr_pct=5.0)
    assert ev.values["depths"] == pytest.approx([18.0, 9.0], abs=1e-6)
    assert ev.pivot == Decimal("97")


def test_vcp_final_volume_window_starts_at_final_high() -> None:
    # Quiet only from the final low (293): averaging from the final high (287) is louder.
    ev = vcp_eval(VCP_PASS, volumes=vcp_volumes(quiet_from=293))
    assert ev.values["final_volume_ratio"] == pytest.approx(0.69, abs=0.02)
    assert "final_volume" in ev.failed


def test_vcp_stop_cap_exactly_8pct_does_not_bind() -> None:
    closes = path([*VCP_TREND, (262, 76.0), (272, 97.0), (280, 82.45), (287, 95.0),
                   (293, 87.40), (299, 91.0)])  # fmt: skip
    row = ema_row("VVV", closes, adr_pct=3.0, rs_rank=90)
    found = vcp.PLUGIN.detect(features([row]), context(
        "breakout.vcp", history(bars("VVV", closes, volumes=vcp_volumes()))))  # fmt: skip
    assert [c.ticker for c in found] == ["VVV"]
    assert "VCP WIDE" not in found[0].data["tags"]
    assert vcp.PLUGIN.levels(found[0]).stop_loss == Decimal("87.4")


# ---------------------------------------------------------------- LBO window, base low


def test_lbo_h_is_limited_to_last_65_sessions() -> None:
    ev = evaluate_lbo(lbo_row(), bars("LLL", path(LBO_FAR_ANCHORS)), CFG)
    assert ev.pivot == Decimal("100") and ev.values["base_sessions"] == 45


def test_lbo_base_low_starts_after_h() -> None:
    closes = path(LBO_ANCHORS)
    lows = list(closes)
    lows[253] = 50.0  # before H: ignored
    ev = evaluate_lbo(lbo_row(), bars("LLL", closes, lows=lows), CFG)
    assert ev.values["depth_pct"] == pytest.approx(22.0)
    lows2 = list(closes)
    lows2[255] = 72.0  # first bar after H: counted
    ev2 = evaluate_lbo(lbo_row(), bars("LLL", closes, lows=lows2), CFG)
    assert ev2.values["depth_pct"] == pytest.approx(28.0)


# ---------------------------------------------------------------- zigzag


def test_zigzag_exact_drop_confirms_first_high() -> None:
    assert (0, 100.0, "H") in [
        (s.index, s.price, s.kind)
        for s in zigzag([100.0, 90.0, 75.0, 80.0], [100.0, 90.0, 75.0, 80.0], 25.0)
    ]


def test_zigzag_a_bar_cannot_confirm_itself() -> None:
    assert zigzag([100.0, 101.0], [100.0, 97.0], 3.0) == []


# ---------------------------------------------------------------- checklist


def one_brk(**over: Any):  # type: ignore[no-untyped-def]
    found = brk.PLUGIN.detect(features([feature_row("AAA", **over)]),
                              context("breakout.brk", history(brk_bars("AAA"))))  # fmt: skip
    assert len(found) == 1
    return found[0]


def test_checklist_range_rule_nearer_upper_bound() -> None:
    shape = brk_shape("AAA", h_idx=69 - 27)
    found = brk.PLUGIN.detect(features([feature_row("AAA")]),
                              context("breakout.brk", history(shape)))  # fmt: skip
    items = {i.rule: i for i in brk.PLUGIN.checklist(found[0])}
    assert items["base"].actual == 27 and items["base"].status == "WARN"  # |27-30| = 3 <= 3


def test_checklist_items_carry_values() -> None:
    items = {i.rule: i for i in brk.PLUGIN.checklist(one_brk())}
    assert items["not_extended"].actual == pytest.approx((76 / 75 - 1) * 100)
    assert items["not_extended"].threshold == pytest.approx(11.0)
    assert items["dry_up"].threshold == pytest.approx(1.0)


def test_vcp_checklist_works() -> None:
    closes = path(VCP_PASS)
    row = ema_row("VVV", closes, adr_pct=3.2, rs_rank=90)
    found = vcp.PLUGIN.detect(features([row]), context(
        "breakout.vcp", history(bars("VVV", closes, volumes=vcp_volumes()))))  # fmt: skip
    items = vcp.PLUGIN.checklist(found[0])
    assert [i.rule for i in items] == [
        "stage2_trend", "stage2_range", "rs", "adr", "base", "contractions", "first_depth",
        "final_depth", "final_volume", "near_pivot", "not_extended"]  # fmt: skip
    assert {i.rule: i.status for i in items}["adr"] == "WARN"


def test_lbo_checklist_near_high_warn() -> None:
    found = lbo.PLUGIN.detect(
        features([lbo_row(close=90.0, ema9=89.0, ema21=88.0, adr_pct=7.0)]),
        context("breakout.lbo", history(bars("LLL", path(LBO_ANCHORS)))),
    )
    items = {i.rule: i.status for i in lbo.PLUGIN.checklist(found[0])}
    # ADR 7%: near-pivot band 89.5-100 holds 90. near_high 90 vs 85: |5| <= 8.5 -> WARN
    assert items["near_high"] == "WARN"


# ---------------------------------------------------------------- detect_with / profile


def test_detect_skips_rows_without_stopping() -> None:
    rows = [feature_row("NON", in_universe=False), feature_row("NOB"),
            feature_row("BAD", rs_rank=10), feature_row("AAA")]  # fmt: skip
    found = brk.PLUGIN.detect(features(rows), context(
        "breakout.brk", history(brk_bars("BAD"), brk_bars("AAA"))))  # fmt: skip
    assert [c.ticker for c in found] == ["AAA"]


def test_vcp_extra_tags_are_added() -> None:
    closes = path(VCP_WIDE)
    row = ema_row("VVV", closes, adr_pct=3.0, rs_rank=90, leader="LEADER 1M·3M")
    found = vcp.PLUGIN.detect(features([row]), context(
        "breakout.vcp", history(bars("VVV", closes, volumes=vcp_volumes())),
        next_earnings={"VVV": UPCOMING[2]}))  # fmt: skip
    assert set(found[0].data["tags"]) == {"EARNINGS SOON", "LEADER 1M·3M", "VCP WIDE"}


@pytest.mark.parametrize("module", [brk, lbo, vcp])
def test_management_profile_values(module: Any) -> None:
    p = module.PLUGIN.management_profile()
    assert (p.trail, p.sell_half, p.renewable, p.max_sessions) == (
        "ADR_SPLIT", "DAY3_OR_T1", True, None)  # fmt: skip


def test_context_without_next_earnings() -> None:
    ctx = context("breakout.brk", history(brk_bars("AAA")))
    extra = {k: v for k, v in ctx.extra.items() if k != "next_earnings"}
    ctx2 = type(ctx)(ctx.as_of, ctx.market, ctx.history, ctx.cfg, extra)
    found = brk.PLUGIN.detect(features([feature_row("AAA")]), ctx2)
    assert "EARNINGS SOON" not in found[0].data["tags"]


# ---------------------------------------------------------------- look-ahead


def test_future_bars_are_ignored() -> None:
    frame = brk_bars("AAA")
    future = frame.iloc[[-1]].copy()
    future["date"] = AS_OF + timedelta(days=3)
    future[["low", "high", "close"]] = 1.0
    future["volume"] = 0.0
    base = one_brk()
    found = brk.PLUGIN.detect(features([feature_row("AAA")]),
                              context("breakout.brk", history(frame, future)))  # fmt: skip
    assert brk.PLUGIN.levels(found[0]) == brk.PLUGIN.levels(base)


# ---------------------------------------------------------------- FORMING report


def test_forming_report_fields() -> None:
    row = feature_row("A1", mean_range_short=4.62, mean_range_long=5.5)
    found = forming.PLUGIN.detect(
        features([row]), context("feeders.forming", history(brk_bars("A1")))
    )
    d = found[0].data
    assert d["route"] == "breakout.brk"
    assert d["days_in_base"] == 14
    assert d["depth_pct"] == pytest.approx(12.5)
    assert d["tightening_ratio"] == pytest.approx(0.84)
    assert d["volume_ratio"] == pytest.approx(0.5)
    assert d["pct_below_pivot"] == pytest.approx(5.0)


def test_forming_qualifies_via_another_route_when_brk_fails_elsewhere() -> None:
    # BRK route: run-up ok, 0 watched misses but fails depth (not an alert) -> still not FORMING
    # via BRK; LBO route with 1 missing would qualify. Here no LBO run-up exists, so nothing.
    shape = brk_shape("G0", base_low=60.0)  # depth 25% fails BRK
    found = forming.PLUGIN.detect(
        features([feature_row("G0")]), context("feeders.forming", history(shape))
    )
    assert found == []


# ---------------------------------------------------------------- review fixes (config-driven)


def test_t1_multiple_comes_from_config() -> None:
    import copy

    cfg = copy.deepcopy(CFG)
    cfg["risk"]["t1_r_mult"] = "3"
    found = brk.PLUGIN.detect(
        features([feature_row("AAA")]),
        context("breakout.brk", history(brk_bars("AAA")), config=cfg),
    )
    # pivot 80, stop 75.6: T1 = 80 + 3 x 4.4 = 93.2
    assert brk.PLUGIN.levels(found[0]).t1 == Decimal("93.2")


def test_forming_missing_bounds_come_from_config() -> None:
    import copy

    cfg = copy.deepcopy(CFG)
    cfg["feeders"]["forming"]["max_missing"] = 1
    row = feature_row(
        "B1", mean_range_short=4.95, mean_range_long=5.5, mean_volume_short=1_200_000.0
    )  # 2 missing
    found = forming.PLUGIN.detect(features([row]), context(
        "feeders.forming", history(brk_bars("B1")), config=cfg))  # fmt: skip
    assert found == []


def test_no_bar_today_means_no_alert_and_no_mover() -> None:
    frame = brk_bars("AAA").iloc[:-1]  # last bar is yesterday
    assert (
        brk.PLUGIN.detect(features([feature_row("AAA")]), context("breakout.brk", history(frame)))
        == []
    )
    row = feature_row("MMM", close=60.0, prior_close=50.0, adv=1_000_000.0, rs_rank=90)
    old = bars("MMM", [50.0, 60.0], volumes=[1_000_000.0, 3_000_000.0],
               as_of=AS_OF - timedelta(days=1))  # fmt: skip
    assert movers.PLUGIN.detect(features([row]), context("feeders.movers", history(old))) == []
