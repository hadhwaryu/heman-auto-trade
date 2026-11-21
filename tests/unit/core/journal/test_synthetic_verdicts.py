"""Verdicts on synthetic journals (TASKS T11 Done-when).

Builds small in-memory journals that exercise keep / FULL only / park /
promote / out-of-sample hold without touching tests/fixtures/.
"""

from __future__ import annotations

from tests.fakes.t11 import CFG, D, journal


def test_synthetic_journal_keep() -> None:
    j = journal()
    # 30 PAPER fills, overall/FULL/HALF all positive → keep
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0.25"),
            expectancy_full=D("0.40"),
            expectancy_half=D("0.10"),
            config=CFG,
        )
        == "keep"
    )


def test_synthetic_journal_full_only() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=35,
            expectancy_overall=D("0.05"),
            expectancy_full=D("0.20"),
            expectancy_half=D("-0.05"),
            config=CFG,
        )
        == "full_only"
    )


def test_synthetic_journal_park() -> None:
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=40,
            expectancy_overall=D("-0.15"),
            expectancy_full=D("-0.05"),
            expectancy_half=D("-0.25"),
            config=CFG,
        )
        == "park"
    )


def test_synthetic_journal_promote() -> None:
    j = journal()
    assert (
        j.promotion_verdict(
            strategy_state="SHADOW",
            alert_count=30,
            expectancy_haircut=D("0.12"),
            non_parked_strategy_count=4,
            config=CFG,
        )
        == "promote"
    )


def test_synthetic_journal_out_of_sample_hold() -> None:
    j = journal()
    assert (
        j.promotion_verdict(
            strategy_state="SHADOW",
            alert_count=30,
            expectancy_haircut=D("0.20"),
            non_parked_strategy_count=10,
            out_of_sample_expectancy=D("-0.01"),
            config=CFG,
        )
        == "out_of_sample_hold"
    )
