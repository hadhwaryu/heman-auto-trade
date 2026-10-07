"""Trader decision (2026-10-07, T3): on an equal strategy rank, Catalyst beats Base Breakout.

resolve_conflicts keeps its generic deterministic fallback (key order); the trader's rule is
applied by including the pack priority in the rank, so catalyst/breakout ties never reach it.
"""

from __future__ import annotations

from datetime import date

import pytest

from scanner.app.config import load_config
from scanner.core.strategies.base import Candidate
from scanner.core.strategies.registry import StrategyConfigError, pack_priority, resolve_conflicts

ORDER = load_config()["allocation"]["tie_break_pack_order"]
PACKS = {
    "breakout.brk": "Base Breakout",
    "breakout.vcp": "Base Breakout",
    "catalyst.ep2": "Catalyst",
    "catalyst.dep": "Catalyst",
}
D = date(2026, 10, 6)


def test_config_puts_catalyst_first() -> None:
    assert list(ORDER) == ["Catalyst", "Base Breakout"]


def test_priority_values() -> None:
    prio = pack_priority(PACKS, ORDER)
    # higher is preferred: Catalyst (first in order) > Base Breakout
    assert prio(Candidate("X", "catalyst.ep2", D)) > prio(Candidate("X", "breakout.brk", D))
    assert prio(Candidate("X", "catalyst.ep2", D)) == prio(Candidate("X", "catalyst.dep", D))


def test_catalyst_wins_an_equal_confidence_tie() -> None:
    conf = {"breakout.brk": 70, "catalyst.dep": 70}
    prio = pack_priority(PACKS, ORDER)
    cands = [Candidate("AAA", "breakout.brk", D), Candidate("AAA", "catalyst.dep", D)]
    winners, tags = resolve_conflicts(cands, lambda c: (conf[c.strategy], prio(c)))
    assert [w.strategy for w in winners] == ["catalyst.dep"]
    assert tags == {"AAA": ["breakout.brk"]}


def test_higher_confidence_still_beats_pack_priority() -> None:
    conf = {"breakout.brk": 71, "catalyst.dep": 70}
    prio = pack_priority(PACKS, ORDER)
    cands = [Candidate("AAA", "catalyst.dep", D), Candidate("AAA", "breakout.brk", D)]
    winners, _ = resolve_conflicts(cands, lambda c: (conf[c.strategy], prio(c)))
    assert [w.strategy for w in winners] == ["breakout.brk"]


def test_unknown_pack_fails_closed() -> None:
    prio = pack_priority({"x.y": "Mystery"}, ORDER)
    with pytest.raises(StrategyConfigError):
        prio(Candidate("AAA", "x.y", D))
