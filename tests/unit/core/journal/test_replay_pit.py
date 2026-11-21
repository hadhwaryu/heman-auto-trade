"""Point-in-time replay universe labeling (SPEC §18.3)."""

from __future__ import annotations

from datetime import date

from tests.fakes.t11 import CFG, D, journal


def test_market_cap_filter_is_labeled_non_point_in_time() -> None:
    j = journal()
    report = j.replay_universe_report(
        session=date(2026, 9, 25),
        members=[
            {
                "ticker": "QBRK",
                "prior_close": D("50.39"),
                "adv_dollars": D("76782549.559"),
                "market_cap": D("4200000000"),
                "delisted": False,
            },
            {
                "ticker": "OLDX",
                "prior_close": D("12.00"),
                "adv_dollars": D("25000000"),
                "market_cap": D("500000000"),
                "delisted": True,  # still in that day's grouped data
            },
            {
                "ticker": "CHEAP",
                "prior_close": D("5.00"),  # below $10
                "adv_dollars": D("30000000"),
                "market_cap": D("400000000"),
                "delisted": False,
            },
        ],
        config=CFG,
    )
    tickers = {m["ticker"] for m in report["members"]}
    assert "QBRK" in tickers
    assert "OLDX" in tickers  # delisted names still eligible from that day's data
    assert "CHEAP" not in tickers
    assert report["market_cap_filter"] == "non-point-in-time"
    assert report["session"] == date(2026, 9, 25)
