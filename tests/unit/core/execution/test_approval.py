"""§12.2 approval states. Legal edges only. A second submit fails.

scanner.core.execution.new_approval(approval_id) -> Approval
scanner.core.execution.apply_transition(approval, event) -> Approval
scanner.core.execution.IllegalTransition

Events: approve, skip, expire, submit, accept, reject.
PENDING → APPROVED → SUBMITTED → ACCEPTED or REJECTED.
PENDING → SKIPPED. PENDING → EXPIRED. No other edge.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.fakes.t7 import execution

STATES = ("PENDING", "APPROVED", "SUBMITTED", "ACCEPTED", "REJECTED", "SKIPPED", "EXPIRED")
EVENTS = ("approve", "skip", "expire", "submit", "accept", "reject")
LEGAL = {
    ("PENDING", "approve"): "APPROVED",
    ("PENDING", "skip"): "SKIPPED",
    ("PENDING", "expire"): "EXPIRED",
    ("APPROVED", "submit"): "SUBMITTED",
    ("SUBMITTED", "accept"): "ACCEPTED",
    ("SUBMITTED", "reject"): "REJECTED",
}
PATH = {
    "PENDING": (),
    "APPROVED": ("approve",),
    "SKIPPED": ("skip",),
    "EXPIRED": ("expire",),
    "SUBMITTED": ("approve", "submit"),
    "ACCEPTED": ("approve", "submit", "accept"),
    "REJECTED": ("approve", "submit", "reject"),
}


def _drive(ex: Any, target: str) -> Any:
    approval = ex.new_approval("A-1")
    assert approval.state == "PENDING"
    assert approval.approval_id == "A-1"
    for event in PATH[target]:
        approval = ex.apply_transition(approval, event)
    assert approval.state == target
    return approval


def test_new_approval_starts_pending() -> None:
    approval = execution().new_approval("A-1")
    assert approval.state == "PENDING"
    assert approval.approval_id == "A-1"


def test_pending_approved_submitted_accepted() -> None:
    ex = execution()
    approval = _drive(ex, "ACCEPTED")
    assert approval.state == "ACCEPTED"


def test_pending_approved_submitted_rejected() -> None:
    ex = execution()
    approval = _drive(ex, "REJECTED")
    assert approval.state == "REJECTED"


def test_pending_can_be_skipped() -> None:
    approval = _drive(execution(), "SKIPPED")
    assert approval.state == "SKIPPED"


def test_pending_can_expire() -> None:
    approval = _drive(execution(), "EXPIRED")
    assert approval.state == "EXPIRED"


@pytest.mark.parametrize(("state", "event", "dest"), [(s, e, d) for (s, e), d in LEGAL.items()])
def test_legal_transition(state: str, event: str, dest: str) -> None:
    ex = execution()
    approval = _drive(ex, state)
    moved = ex.apply_transition(approval, event)
    assert moved.state == dest


def test_second_submit_of_an_already_submitted_approval_fails() -> None:
    ex = execution()
    approval = _drive(ex, "SUBMITTED")
    with pytest.raises(ex.IllegalTransition):
        ex.apply_transition(approval, "submit")
    assert approval.state == "SUBMITTED"


@pytest.mark.parametrize(
    ("state", "event"),
    [(s, e) for s in STATES for e in EVENTS if (s, e) not in LEGAL],
    ids=[f"{s}-{e}" for s in STATES for e in EVENTS if (s, e) not in LEGAL],
)
def test_illegal_transition_is_rejected(state: str, event: str) -> None:
    ex = execution()
    approval = _drive(ex, state)
    with pytest.raises(ex.IllegalTransition):
        ex.apply_transition(approval, event)
    assert approval.state == state
