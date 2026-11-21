"""Edge paths the main T11 suites leave thin (export escape, filters, errors)."""

from __future__ import annotations

from datetime import date

import pytest

from tests.fakes.t11 import CFG, D, journal


def test_apply_haircut_rejects_bad_side_and_non_decimal() -> None:
    j = journal()
    with pytest.raises(ValueError):
        j.apply_haircut(D("10"), side="hold", config=CFG)
    with pytest.raises(TypeError):
        j.apply_haircut(10.0, side="buy", config=CFG)  # type: ignore[arg-type]


def test_plan_fill_price_rejects_unknown_kind() -> None:
    j = journal()
    with pytest.raises(ValueError):
        j.plan_fill_price("limit", open=D("1"), level=D("2"))


def test_events_csv_escapes_commas_and_quotes() -> None:
    j = journal()
    csv = j.events_csv(
        [
            {
                "event_id": 'a"b',
                "ts": "t",
                "actor": "SYSTEM",
                "type": "SIGNAL",
                "ticker": "Q,BRK",
                "strategy": "breakout.brk",
                "approval_id": None,
            }
        ]
    )
    assert '"a""b"' in csv
    assert '"Q,BRK"' in csv


def test_replay_filters_adv_and_market_cap() -> None:
    j = journal()
    report = j.replay_universe_report(
        session=date(2026, 9, 25),
        members=[
            {
                "ticker": "LOWADV",
                "prior_close": D("20"),
                "adv_dollars": D("1000"),
                "market_cap": D("500000000"),
                "delisted": False,
            },
            {
                "ticker": "LOWCAP",
                "prior_close": D("20"),
                "adv_dollars": D("25000000"),
                "market_cap": D("100000000"),
                "delisted": False,
            },
        ],
        config=CFG,
    )
    assert report["members"] == []


def test_digest_empty_trades() -> None:
    j = journal()
    got = j.digest_bucket_stats([])
    assert got.alerts == 0
    assert got.expectancy == D("0")


def test_confidence_and_l2_hold_below_threshold() -> None:
    j = journal()
    assert (
        j.confidence_simplify_verdict(
            alert_count=59,
            expectancy_high=D("0"),
            expectancy_medium=D("1"),
            config=CFG,
        )
        == "hold"
    )
    assert (
        j.l2_drop_verdict(
            verdict_count=29,
            expectancy_skip=D("1"),
            expectancy_confirm=D("0"),
            config=CFG,
        )
        == "hold"
    )


def test_kill_park_when_overall_positive_but_full_not() -> None:
    # overall > 0 yet FULL ≤ 0 → park (SPEC names keep/full_only/park only)
    j = journal()
    assert (
        j.kill_verdict(
            strategy_state="PAPER",
            alert_count=30,
            expectancy_overall=D("0.1"),
            expectancy_full=D("0"),
            expectancy_half=D("0.2"),
            config=CFG,
        )
        == "park"
    )


def _b(j, day: date, o: str, h: str, low: str, c: str):
    return j.Bar(date=day, open=D(o), high=D(h), low=D(low), close=D(c))


def test_day3_then_same_bar_stop_at_breakeven() -> None:
    j = journal()
    plan = j.AlertPlan(
        ticker="X",
        strategy="breakout.brk",
        buy_stop=D("50.00"),
        limit=D("51.00"),
        stop_loss=D("48.00"),
        shares=100,
        renewable=True,
        adr_pct=D("5"),
    )
    bars = [
        _b(j, date(2026, 10, 1), "50", "51", "49.5", "50.5"),
        _b(j, date(2026, 10, 2), "50.6", "51", "50.2", "50.8"),
        _b(j, date(2026, 10, 3), "50.7", "51", "50.3", "50.9"),
        _b(j, date(2026, 10, 4), "50.8", "51", "50.4", "51.0"),
        # day3 fill at open 51; low under BE 50 → stop remainder same bar
        _b(j, date(2026, 10, 5), "51.0", "51.2", "49.0", "49.5"),
    ]
    got = j.simulate(plan, bars, config=CFG)
    assert got.exit_reason == "day3_and_stop"
    assert [f.kind for f in got.fills] == ["entry", "day3", "stop"]


def test_day3_and_trail_exit_reason() -> None:
    j = journal()
    plan = j.AlertPlan(
        ticker="X",
        strategy="breakout.brk",
        buy_stop=D("50.00"),
        limit=D("51.00"),
        stop_loss=D("48.00"),
        shares=100,
        renewable=True,
        adr_pct=D("5"),
        trail_ema=D("49.00"),
    )
    bars = [
        _b(j, date(2026, 10, 1), "50", "51", "49.5", "50.5"),
        _b(j, date(2026, 10, 2), "50.6", "51", "50.2", "50.8"),
        _b(j, date(2026, 10, 3), "50.7", "51", "50.3", "50.9"),
        _b(j, date(2026, 10, 4), "50.8", "51", "50.4", "51.0"),
        _b(j, date(2026, 10, 5), "51.0", "51.5", "50.7", "51.2"),
        _b(j, date(2026, 10, 6), "51.0", "51.1", "50.5", "48.5"),
        _b(j, date(2026, 10, 7), "48.4", "48.8", "48.0", "48.2"),
    ]
    got = j.simulate(plan, bars, config=CFG)
    assert got.exit_reason == "day3_and_trail"
