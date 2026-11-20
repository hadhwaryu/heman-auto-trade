"""§12.3 order intents. Pure plans. No broker call.

See tests/fakes/t7.py for the intent and leg fields. Step "a′" is U+2032.
h = floor(qty/2). qty = 1 has no split and no T1. A failure after a cancel
includes restores_protection at the original stop and quantity.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from tests.fakes.t7 import CFG, execution, spec_client_order_id

BUY = Decimal("58.19")
LIMIT = Decimal("59.34")
STOP = Decimal("55.53")
T1 = Decimal("63.51")
SESSION = date(2026, 10, 13)
STEP_A_PRIME = "a\u2032"


def _entry(**over: object):
    fields = {
        "ticker": "QBRK",
        "strategy": "breakout.brk",
        "session_date": SESSION,
        "buy_stop": BUY,
        "limit": LIMIT,
        "stop_loss": STOP,
        "shares": 125,
        "oto_rejected": False,
        "config": CFG,
    }
    fields.update(over)
    return execution().entry_intents(**fields)


def _id(leg: str, action: str = "entry") -> str:
    return spec_client_order_id(
        ticker="QBRK",
        strategy="breakout.brk",
        pivot=BUY,
        session_date=SESSION,
        action=action,
        leg=leg,
    )


def _leg(intent: object, order_type: str):
    hits = [leg for leg in intent.legs if leg.order_type == order_type]
    assert len(hits) == 1
    return hits[0]


def test_step_a_is_an_oto_stop_limit_with_a_stop_market() -> None:
    intents = _entry()
    assert len(intents) == 1
    intent = intents[0]
    assert intent.step == "a"
    assert intent.order_class == "oto"
    assert intent.time_in_force == "day"
    assert intent.client_order_id == _id("a")
    assert intent.restores_protection is False
    entry = _leg(intent, "stop_limit")
    stop = _leg(intent, "stop")
    assert entry.side == "buy"
    assert entry.qty == 125
    assert entry.stop_price == BUY
    assert entry.limit_price == LIMIT
    assert stop.side == "sell"
    assert stop.qty == 125
    assert stop.stop_price == STOP
    assert stop.limit_price is None
    for price in (entry.stop_price, entry.limit_price, stop.stop_price):
        assert isinstance(price, Decimal)


def test_step_a_prime_is_a_plain_stop_limit_without_the_stop() -> None:
    intents = _entry(oto_rejected=True)
    assert len(intents) == 1
    intent = intents[0]
    assert intent.step == STEP_A_PRIME
    assert intent.order_class is None
    assert intent.time_in_force == "day"
    assert intent.client_order_id == _id("a_prime")
    assert len(intent.legs) == 1
    entry = intent.legs[0]
    assert entry.side == "buy"
    assert entry.order_type == "stop_limit"
    assert entry.stop_price == BUY
    assert entry.limit_price == LIMIT
    assert STOP not in (entry.stop_price, entry.limit_price)
    assert all(leg.order_type != "stop" for leg in intent.legs)


def test_step_a_is_not_used_when_oto_was_rejected() -> None:
    intents = _entry(oto_rejected=True)
    assert all(intent.step != "a" for intent in intents)
    assert all(intent.order_class != "oto" for intent in intents)


@pytest.mark.parametrize("qty", [2, 3, 5])
def test_split_protection_reduces_the_stop_then_places_an_oco(qty: int) -> None:
    h = qty // 2
    intents = execution().split_protection_intents(
        qty=qty,
        stop_loss=STOP,
        t1=T1,
        oco_failed=False,
        ticker="QBRK",
        strategy="breakout.brk",
        session_date=SESSION,
        pivot=BUY,
        config=CFG,
    )
    assert len(intents) == 2
    patch, oco = intents
    assert patch.step == "b"
    assert patch.patch_stop_qty == qty - h
    assert patch.order_class is None
    assert oco.step == "b"
    assert oco.order_class == "oco"
    assert oco.client_order_id == _id("oco", action="protect")
    limit_leg = _leg(oco, "limit")
    stop_leg = _leg(oco, "stop")
    assert limit_leg.side == "sell"
    assert limit_leg.qty == h
    assert limit_leg.limit_price == T1
    assert stop_leg.side == "sell"
    assert stop_leg.qty == h
    assert stop_leg.stop_price == STOP
    assert stop_leg.limit_price is None
    assert all(not item.restores_protection for item in intents)


def test_qty_one_produces_no_split_and_no_t1() -> None:
    intents = execution().split_protection_intents(
        qty=1,
        stop_loss=STOP,
        t1=T1,
        oco_failed=False,
        ticker="QBRK",
        strategy="breakout.brk",
        session_date=SESSION,
        pivot=BUY,
        config=CFG,
    )
    assert len(tuple(intents)) == 0


def test_oco_failure_restores_the_full_stop_qty() -> None:
    qty = 4
    intents = execution().split_protection_intents(
        qty=qty,
        stop_loss=STOP,
        t1=T1,
        oco_failed=True,
        ticker="QBRK",
        strategy="breakout.brk",
        session_date=SESSION,
        pivot=BUY,
        config=CFG,
    )
    restores = [item for item in intents if item.restores_protection]
    assert len(restores) == 1
    assert restores[0].patch_stop_qty == qty
    assert restores[0].patch_stop_price == STOP


def test_breakeven_after_t1_rounds_the_average_fill_up() -> None:
    # 58.184 ceilings to 58.19.
    intent = execution().breakeven_intent(
        avg_fill=Decimal("58.184"), qty=62, config=CFG
    )
    assert intent.step == "c"
    assert intent.patch_stop_price == Decimal("58.19")
    assert isinstance(intent.patch_stop_price, Decimal)


def test_raise_stop_only_when_the_new_stop_is_higher() -> None:
    ex = execution()
    current = Decimal("55.53")
    assert ex.raise_stop_intents(current_stop=current, new_stop=current, qty=10, config=CFG) == ()
    lower = ex.raise_stop_intents(
        current_stop=current, new_stop=current - Decimal("0.01"), qty=10, config=CFG
    )
    assert len(tuple(lower)) == 0
    raised = ex.raise_stop_intents(
        current_stop=current, new_stop=current + Decimal("0.01"), qty=10, config=CFG
    )
    assert len(raised) == 1
    assert raised[0].step == "raise_stop"
    assert raised[0].patch_stop_price == Decimal("55.54")


def test_day3_sell_half_cancels_the_oco_then_sells_and_moves_to_breakeven() -> None:
    qty = 5
    h = qty // 2
    intents = execution().day3_sell_half_intents(
        qty=qty,
        avg_fill=Decimal("58.184"),
        stop_loss=STOP,
        failed_after_cancel=False,
        config=CFG,
    )
    assert any(item.cancel_target == "oco" for item in intents)
    sells = [
        leg
        for item in intents
        for leg in item.legs
        if leg.order_type == "market" and leg.side == "sell"
    ]
    assert len(sells) == 1
    assert sells[0].qty == h
    assert any(item.time_in_force == "day" for item in intents)
    assert any(item.patch_stop_price == Decimal("58.19") for item in intents)
    assert all(not item.restores_protection for item in intents)


def test_day3_failure_after_cancel_restores_protection() -> None:
    qty = 5
    intents = execution().day3_sell_half_intents(
        qty=qty,
        avg_fill=Decimal("58.184"),
        stop_loss=STOP,
        failed_after_cancel=True,
        config=CFG,
    )
    restores = [item for item in intents if item.restores_protection]
    assert len(restores) == 1
    assert restores[0].patch_stop_price == STOP
    assert restores[0].patch_stop_qty == qty


def test_exit_remainder_cancels_working_sells_and_sells_the_position() -> None:
    intents = execution().exit_remainder_intents(
        qty=7, stop_loss=STOP, failed_after_cancel=False, config=CFG
    )
    assert any(item.cancel_target == "working_sells" for item in intents)
    sells = [
        leg
        for item in intents
        for leg in item.legs
        if leg.order_type == "market" and leg.side == "sell"
    ]
    assert len(sells) == 1
    assert sells[0].qty == 7
    assert all(not item.restores_protection for item in intents)


def test_exit_failure_after_cancel_restores_protection() -> None:
    intents = execution().exit_remainder_intents(
        qty=7, stop_loss=STOP, failed_after_cancel=True, config=CFG
    )
    restores = [item for item in intents if item.restores_protection]
    assert len(restores) == 1
    assert restores[0].patch_stop_price == STOP
    assert restores[0].patch_stop_qty == 7


def test_cancel_unfilled_entry_does_not_sell() -> None:
    intents = execution().cancel_entry_intents(ticker="QBRK", config=CFG)
    assert len(intents) == 1
    assert intents[0].cancel_target == "unfilled_entry"
    assert intents[0].restores_protection is False
    assert all(leg.side != "sell" for intent in intents for leg in intent.legs)


def test_halt_blocks_new_entries_and_does_not_cancel_stop_losses() -> None:
    intents = execution().halt_intents(config=CFG)
    assert any(item.block_new_entries for item in intents)
    assert any(item.cancel_target == "unfilled_entry" for item in intents)
    for item in intents:
        assert item.cancel_target in (None, "unfilled_entry")
        assert item.restores_protection is False
        assert item.cancel_target != "stop_loss"
        assert item.cancel_target != "working_sells"
