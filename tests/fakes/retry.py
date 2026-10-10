"""Deterministic stand-ins for the sleep and jitter hooks of the HTTP retry helper (SPEC §21)."""

from __future__ import annotations


class SleepRecorder:
    """A `sleep` callable that records every requested delay instead of sleeping."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


class CapRng:
    """A `random.Random` stand-in: `uniform(a, b)` records (a, b) and returns b.

    Returning the upper bound makes each jittered delay equal its cap, so tests can
    assert the exponential cap sequence exactly.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[float, float]] = []

    def uniform(self, a: float, b: float) -> float:
        self.calls.append((a, b))
        return b
