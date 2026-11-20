"""§12.2 stateful: random sequences stay on the legal edges. No double submit.

The machine starts PENDING. Each step applies one event. A legal event
moves to the destination in LEGAL. Any other event raises IllegalTransition
and leaves the state alone. Submitting an already SUBMITTED approval is
one of those illegal events.
"""

from __future__ import annotations

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from tests.fakes.t7 import execution

EVENTS = ("approve", "skip", "expire", "submit", "accept", "reject")
LEGAL = {
    ("PENDING", "approve"): "APPROVED",
    ("PENDING", "skip"): "SKIPPED",
    ("PENDING", "expire"): "EXPIRED",
    ("APPROVED", "submit"): "SUBMITTED",
    ("SUBMITTED", "accept"): "ACCEPTED",
    ("SUBMITTED", "reject"): "REJECTED",
}
STATES = frozenset(
    {"PENDING", "APPROVED", "SUBMITTED", "ACCEPTED", "REJECTED", "SKIPPED", "EXPIRED"}
)


class ApprovalLifecycle(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.execution = execution()
        self.approval = self.execution.new_approval("A-1")

    @rule(event=st.sampled_from(EVENTS))
    def attempt(self, event: str) -> None:
        before = self.approval.state
        dest = LEGAL.get((before, event))
        if dest is None:
            with pytest.raises(self.execution.IllegalTransition):
                self.execution.apply_transition(self.approval, event)
            assert self.approval.state == before
            return
        moved = self.execution.apply_transition(self.approval, event)
        assert moved.state == dest
        self.approval = moved

    @rule()
    def second_submit_fails(self) -> None:
        if self.approval.state != "SUBMITTED":
            return
        before = self.approval.state
        with pytest.raises(self.execution.IllegalTransition):
            self.execution.apply_transition(self.approval, "submit")
        assert self.approval.state == before

    @invariant()
    def state_is_one_of_the_seven(self) -> None:
        assert self.approval.state in STATES


ApprovalLifecycle.TestCase.settings = settings(
    max_examples=20,
    stateful_step_count=16,
    deadline=None,
    derandomize=True,
)
TestApprovalLifecycle = ApprovalLifecycle.TestCase
