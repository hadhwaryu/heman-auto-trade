"""Auditor gaps for SPEC §13 money logic (added after T10 implementation).

Pins: same-night T1 + trail sells only the remainder; half-sell qty identity;
day-3 refuses qty < 2; every price field rejects float.
"""

from __future__ import annotations

import pytest

from scanner.core.positions.management import ManagedPosition, evaluate_management
from tests.fakes.t10 import CFG, D, quiet_position


def _pos(**overrides: object) -> ManagedPosition:
    return ManagedPosition(**quiet_position(**overrides))


def _rules(actions: tuple[object, ...]) -> list[str]:
    return [action.rule for action in actions]


def test_same_night_t1_and_trail_sell_only_the_remainder() -> None:
    # High reaches T1 and close is under the frozen EMA9. Trail is "exit
    # remainder" (§13), so sell_qty must be qty − floor(qty/2), not full qty.
    actions = evaluate_management(
        _pos(
            qty=125,
            avg_fill=D("58.18"),
            stop=D("55.52"),
            t1=D("63.50"),
            session_high=D("63.50"),
            entry_low=D("55"),
            half_sold=False,
            adr_pct_at_entry=D("6"),
            ema9_at_entry=D("40"),
            last_close=D("39"),
            closes_after_entry=0,
            sessions_to_earnings=None,
        ),
        config=CFG,
    )
    assert _rules(actions) == ["t1_half_sell", "trail_exit"]
    t1, trail = actions
    assert t1.sell_qty == 62
    assert t1.protect_qty == 63
    assert trail.sell_qty == 63
    assert trail.protect_qty == 0
    assert t1.sell_qty + trail.sell_qty == 125


def test_half_sell_protect_qty_plus_sell_qty_equals_position() -> None:
    for qty in (2, 3, 99, 125):
        actions = evaluate_management(
            _pos(
                qty=qty,
                t1=D("56"),
                session_high=D("56"),
                entry_low=D("40"),
                stop=D("40"),
                last_close=D("50"),
                closes_after_entry=0,
                sessions_to_earnings=None,
            ),
            config=CFG,
        )
        t1 = next(a for a in actions if a.rule == "t1_half_sell")
        assert t1.sell_qty + t1.protect_qty == qty
        assert t1.sell_qty == qty // 2


def test_day3_refuses_a_one_share_position() -> None:
    actions = evaluate_management(
        _pos(
            qty=1,
            closes_after_entry=3,
            last_close=D("51"),
            session_high=D("55"),
            entry_low=D("47"),
            stop=D("48"),
        ),
        config=CFG,
    )
    assert "day3_sell_half" not in _rules(actions)


@pytest.mark.parametrize(
    "field",
    [
        "avg_fill",
        "stop",
        "t1",
        "entry_low",
        "last_close",
        "session_high",
        "adr_pct_at_entry",
        "ema9_at_entry",
        "ema21_at_entry",
    ],
)
def test_every_price_field_rejects_float(field: str) -> None:
    kwargs = quiet_position()
    kwargs[field] = 50.0
    with pytest.raises(TypeError):
        ManagedPosition(**kwargs)


def test_trail_after_half_sold_exits_the_current_qty() -> None:
    actions = evaluate_management(
        _pos(
            qty=63,
            half_sold=True,
            stop=D("58.18"),
            entry_low=D("55"),
            adr_pct_at_entry=D("6"),
            ema9_at_entry=D("40"),
            last_close=D("39"),
            session_high=D("51"),
            closes_after_entry=0,
            sessions_to_earnings=None,
        ),
        config=CFG,
    )
    trail = next(a for a in actions if a.rule == "trail_exit")
    assert trail.sell_qty == 63
    assert trail.protect_qty == 0
