"""Promotion and kill verdicts (SPEC §19). Recommendations only."""

from __future__ import annotations

from tests.fakes.t11 import CFG, D, journal


def test_promotion_promote_when_shadow_has_30_and_positive_expectancy() -> None:
    j = journal()
    got = j.promotion_verdict(
        strategy_state="SHADOW",
        alert_count=30,
        expectancy_haircut=D("0.1"),
        non_parked_strategy_count=5,
        out_of_sample_expectancy=None,
        config=CFG,
    )
    assert got == "promote"


def test_promotion_out_of_sample_hold_when_ten_strategies_and_oos_missing() -> None:
    j = journal()
    assert int(CFG["validation"]["out_of_sample_strategy_count"]) == 10
    assert int(CFG["validation"]["out_of_sample_alerts"]) == 20
    got = j.promotion_verdict(
        strategy_state="SHADOW",
        alert_count=30,
        expectancy_haircut=D("0.2"),
        non_parked_strategy_count=10,
        out_of_sample_expectancy=None,
        config=CFG,
    )
    assert got == "out_of_sample_hold"


def test_promotion_out_of_sample_hold_when_oos_non_positive() -> None:
    j = journal()
    got = j.promotion_verdict(
        strategy_state="SHADOW",
        alert_count=40,
        expectancy_haircut=D("0.2"),
        non_parked_strategy_count=12,
        out_of_sample_expectancy=D("0"),
        config=CFG,
    )
    assert got == "out_of_sample_hold"


def test_promotion_promote_when_oos_positive_with_ten_strategies() -> None:
    j = journal()
    got = j.promotion_verdict(
        strategy_state="SHADOW",
        alert_count=50,
        expectancy_haircut=D("0.3"),
        non_parked_strategy_count=10,
        out_of_sample_expectancy=D("0.05"),
        config=CFG,
    )
    assert got == "promote"


def test_promotion_hold_below_min_alerts_or_non_positive() -> None:
    j = journal()
    assert (
        j.promotion_verdict(
            strategy_state="SHADOW",
            alert_count=29,
            expectancy_haircut=D("1"),
            non_parked_strategy_count=3,
            config=CFG,
        )
        == "hold"
    )
    assert (
        j.promotion_verdict(
            strategy_state="SHADOW",
            alert_count=30,
            expectancy_haircut=D("0"),
            non_parked_strategy_count=3,
            config=CFG,
        )
        == "hold"
    )


def test_promotion_ignores_non_shadow() -> None:
    j = journal()
    for state in ("PAPER", "PARKED", "LIVE"):
        assert (
            j.promotion_verdict(
                strategy_state=state,
                alert_count=100,
                expectancy_haircut=D("1"),
                non_parked_strategy_count=3,
                config=CFG,
            )
            == "hold"
        )


def test_kill_keep_when_full_and_half_positive() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0.4"),
            expectancy_full=D("0.5"),
            expectancy_half=D("0.2"),
            config=CFG,
        )
        == "keep"
    )


def test_kill_full_only_when_half_non_positive() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0.1"),
            expectancy_full=D("0.3"),
            expectancy_half=D("0"),
            config=CFG,
        )
        == "full_only"
    )
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0.05"),
            expectancy_full=D("0.2"),
            expectancy_half=D("-0.1"),
            config=CFG,
        )
        == "full_only"
    )


def test_kill_park_when_overall_non_positive() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0"),
            expectancy_full=D("0.1"),
            expectancy_half=D("-0.2"),
            config=CFG,
        )
        == "park"
    )
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=50,
            expectancy_overall=D("-0.3"),
            expectancy_full=D("-0.1"),
            expectancy_half=D("-0.5"),
            config=CFG,
        )
        == "park"
    )


def test_kill_hold_before_min_alerts_or_non_paper() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=29,
            expectancy_overall=D("-1"),
            expectancy_full=D("-1"),
            expectancy_half=D("-1"),
            config=CFG,
        )
        == "hold"
    )
    assert (
        j.kill_verdict(
            strategy_state="SHADOW",
            alert_count=100,
            expectancy_overall=D("-1"),
            expectancy_full=D("-1"),
            expectancy_half=D("-1"),
            config=CFG,
        )
        == "hold"
    )


def test_confidence_simplify_when_high_does_not_beat_medium() -> None:
    j = journal()
    assert int(CFG["validation"]["confidence_check_alerts"]) == 60
    assert (
        j.confidence_simplify_verdict(
            alert_count=60,
            expectancy_high=D("0.2"),
            expectancy_medium=D("0.2"),
            config=CFG,
        )
        == "simplify_confidence"
    )
    assert (
        j.confidence_simplify_verdict(
            alert_count=60,
            expectancy_high=D("0.3"),
            expectancy_medium=D("0.2"),
            config=CFG,
        )
        == "hold"
    )


def test_l2_drop_when_skip_matches_confirm() -> None:
    j = journal()
    assert int(CFG["validation"]["l2_check_verdicts"]) == 30
    assert (
        j.l2_drop_verdict(
            verdict_count=30,
            expectancy_skip=D("0.5"),
            expectancy_confirm=D("0.5"),
            config=CFG,
        )
        == "drop_l2"
    )
    assert (
        j.l2_drop_verdict(
            verdict_count=30,
            expectancy_skip=D("0.4"),
            expectancy_confirm=D("0.5"),
            config=CFG,
        )
        == "hold"
    )


def test_defensive_loosen_when_defensive_breakouts_profitable() -> None:
    j = journal()
    assert j.defensive_loosen_verdict(defensive_breakout_expectancy=D("0.1")) == (
        "loosen_defensive"
    )
    assert j.defensive_loosen_verdict(defensive_breakout_expectancy=D("0")) == "hold"
