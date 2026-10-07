"""T4 breakout plugins on the synthetic fixture suite (TASKS.md T4 Done-when; SPEC §8).

Bars, reference and features are built exactly as in test_features_on_synthetic.py
(key = ticker, MIC exchanges). Earnings come from earnings.json (next date on/after the scan
date), upcoming sessions from the XNYS calendar. No EP is passed in (EP is T5), so
`ep_today` is empty; fixture notes say no filler and no breakout/DEP-shaped stock is a mover.
"""

from __future__ import annotations

import json
from datetime import date
from functools import cache
from typing import Any

import pytest

from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.features_table import build_market_row
from scanner.app.strategy_loader import plugin_config
from scanner.core.strategies.base import Candidate, Context
from scanner.core.strategies.breakout import brk, lbo, vcp
from scanner.core.strategies.breakout.rules import evaluate_brk
from scanner.core.strategies.feeders import forming, movers
from tests.regression.test_features_on_synthetic import (
    CFG,
    EXPECTED,
    FIX,
    SCAN,
    history,
    row,
    table,
)

FILLERS = set(EXPECTED["fillers"])
BREAKOUT_SHAPED = {"QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT", "QDEL", "QFLD"}


@cache
def ctx_extra() -> dict[str, Any]:
    earnings: dict[str, date] = {}
    for e in json.loads((FIX / "earnings.json").read_text()):
        d = date.fromisoformat(e["date"])
        if d >= SCAN and (e["symbol"] not in earnings or d < earnings[e["symbol"]]):
            earnings[e["symbol"]] = d
    return {
        "config": CFG,
        "upcoming_sessions": XnysCalendar().next_sessions(SCAN, 15),
        "next_earnings": earnings,
        "ep_today": frozenset(),
        "recent_movers": frozenset(),
    }


def ctx(key: str) -> Context:
    market = build_market_row(table(), history(), SCAN, None, CFG)
    return Context(SCAN, market, history(), plugin_config(CFG, key), ctx_extra())


@cache
def run(key: str) -> tuple[Candidate, ...]:
    plugin = {
        "breakout.brk": brk.PLUGIN,
        "breakout.lbo": lbo.PLUGIN,
        "breakout.vcp": vcp.PLUGIN,
        "feeders.forming": forming.PLUGIN,
        "feeders.movers": movers.PLUGIN,
    }[key]
    return tuple(plugin.detect(table(), ctx(key)))


def tickers(key: str) -> list[str]:
    return [c.ticker for c in run(key)]


def brk_failed(ticker: str) -> tuple[str, ...]:
    bars = history()[history()["key"] == ticker]
    return evaluate_brk(row(table(), ticker), bars, CFG).failed


def test_qbrk_qfai_qern_alert_as_brk_with_qern_last() -> None:
    assert tickers("breakout.brk") == ["QBRK", "QFAI", "QERN"]


def test_qern_tagged_earnings_soon_only() -> None:
    by = {c.ticker: list(c.data.get("tags", [])) for c in run("breakout.brk")}
    assert "EARNINGS SOON" in by["QERN"]  # earnings 2026-10-01 = session 4
    assert "EARNINGS SOON" not in by["QBRK"]  # 2026-11-04
    assert "EARNINGS SOON" not in by["QFAI"]  # 2026-11-05


@pytest.mark.parametrize(
    ("ticker", "failed"),
    [("QVOL", ("dry_up",)), ("QMEG", ("adr",)), ("QEXT", ("not_extended",))],
)
def test_rejected_for_exactly_the_designed_reason(ticker: str, failed: tuple[str, ...]) -> None:
    assert brk_failed(ticker) == failed


def test_qlse_fails_depth_and_is_forming() -> None:
    assert "depth" in brk_failed("QLSE")
    assert "QLSE" in tickers("feeders.forming")


def test_forming_is_qvol_and_qlse() -> None:
    assert set(tickers("feeders.forming")) == {"QVOL", "QLSE"}


@pytest.mark.parametrize(
    "key",
    ["breakout.brk", "breakout.lbo", "breakout.vcp", "feeders.forming", "feeders.movers"],
)
def test_qthn_and_fillers_never_listed(key: str) -> None:
    found = set(tickers(key))
    assert "QTHN" not in found
    assert not found & FILLERS


@pytest.mark.parametrize("key", ["breakout.lbo", "breakout.vcp"])
def test_no_lbo_or_vcp_alert_on_breakout_shaped_stocks(key: str) -> None:
    assert not set(tickers(key)) & BREAKOUT_SHAPED


def test_no_breakout_shaped_mover() -> None:
    assert not set(tickers("feeders.movers")) & BREAKOUT_SHAPED


def test_alert_levels_are_decimal_and_ordered() -> None:
    for c in run("breakout.brk"):
        lv = brk.PLUGIN.levels(c)
        assert lv.stop_loss < lv.trigger < lv.t1  # type: ignore[operator]
        assert lv.expiry == date(2026, 9, 28)  # next XNYS session after Fri 2026-09-25
