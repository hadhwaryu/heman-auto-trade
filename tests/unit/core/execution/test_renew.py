"""§12.5 auto-renew. Identical levels, at most 3, never EP2.

renew_entry(*, approval_id, strategy, filled, prior_renewals,
    previous_buy_stop, previous_limit, previous_stop_loss,
    buy_stop, limit, stop_loss, config) -> RenewDecision

RenewDecision: renewed, state, approval_id, renew_count, text.
A renewal is APPROVED and the text contains "Renewed {n}/{cap}".
A one-tick level change is a new PENDING approval. catalyst.ep2 never
renews. prior_renewals >= renew_max_sessions is not a renewal.
"""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from tests.fakes.t7 import CFG, execution, tick

BUY = Decimal("58.19")
LIMIT = Decimal("59.34")
STOP = Decimal("55.53")


def _renew(**over: object):
    cap = int(CFG["execution"]["renew_max_sessions"])
    assert cap == 3
    fields = {
        "approval_id": "A-1",
        "strategy": "breakout.brk",
        "filled": False,
        "prior_renewals": 0,
        "previous_buy_stop": BUY,
        "previous_limit": LIMIT,
        "previous_stop_loss": STOP,
        "buy_stop": BUY,
        "limit": LIMIT,
        "stop_loss": STOP,
        "config": CFG,
    }
    fields.update(over)
    return execution().renew_entry(**fields)


def _with_flag(strategy: str, renewable: bool) -> dict:
    cfg = copy.deepcopy(CFG)
    pack, name = strategy.split(".")
    cfg[pack][name]["renewable"] = renewable
    return cfg


def test_identical_levels_renew_as_approved() -> None:
    decision = _renew()
    assert decision.renewed is True
    assert decision.state == "APPROVED"
    assert decision.renew_count == 1
    assert "Renewed 1/3" in decision.text


def test_second_renewal_is_shown_as_renewed_2_of_3() -> None:
    decision = _renew(prior_renewals=1)
    assert decision.renewed is True
    assert decision.state == "APPROVED"
    assert decision.renew_count == 2
    assert "Renewed 2/3" in decision.text


def test_third_renewal_is_shown_as_renewed_3_of_3() -> None:
    decision = _renew(prior_renewals=2)
    assert decision.renewed is True
    assert decision.renew_count == 3
    assert "Renewed 3/3" in decision.text


def test_fourth_attempt_is_not_a_renewal() -> None:
    # The spec does not say whether this is a new PENDING or a refusal.
    # It is not a fourth renewal.
    decision = _renew(prior_renewals=3)
    assert decision.renewed is False
    assert decision.renew_count <= 3
    assert "Renewed 4/3" not in decision.text


def test_same_cent_with_trailing_zeros_renews() -> None:
    decision = _renew(previous_buy_stop=Decimal("58.190"), buy_stop=Decimal("58.19"))
    assert decision.renewed is True
    assert decision.state == "APPROVED"


def test_dep_renews_when_its_flag_is_true() -> None:
    decision = _renew(strategy="catalyst.dep")
    assert CFG["catalyst"]["dep"]["renewable"] is True
    assert decision.renewed is True
    assert decision.state == "APPROVED"


def test_ep2_is_never_renewed() -> None:
    assert CFG["catalyst"]["ep2"]["renewable"] is False
    decision = _renew(strategy="catalyst.ep2")
    assert decision.renewed is False
    assert decision.state == "PENDING"


def test_ep2_is_never_renewed_even_if_the_flag_is_forced_true() -> None:
    cfg = _with_flag("catalyst.ep2", True)
    decision = _renew(strategy="catalyst.ep2", config=cfg)
    assert decision.renewed is False
    assert decision.state == "PENDING"


def test_a_renewable_strategy_respects_a_false_flag() -> None:
    cfg = _with_flag("breakout.brk", False)
    decision = _renew(config=cfg)
    assert decision.renewed is False
    assert decision.state == "PENDING"


def test_a_filled_entry_is_not_renewed() -> None:
    decision = _renew(filled=True)
    assert decision.renewed is False


@pytest.mark.parametrize(
    "field",
    ["buy_stop", "limit", "stop_loss"],
)
def test_a_one_tick_level_change_is_a_new_pending_approval(field: str) -> None:
    bumped = {"buy_stop": BUY, "limit": LIMIT, "stop_loss": STOP}
    bumped[field] = bumped[field] + tick()
    decision = _renew(**bumped)
    assert decision.renewed is False
    assert decision.state == "PENDING"
    assert decision.approval_id != "A-1"
    assert "Renewed" not in decision.text
