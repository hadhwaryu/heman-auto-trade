"""Strategy plugin interface (SPEC §6.1). Pure: no I/O."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

import pandas as pd


class State(StrEnum):
    """Lifecycle states (§6.2). LIVE is reserved: no code path in v1."""

    SHADOW = "SHADOW"
    PAPER = "PAPER"
    LIVE = "LIVE"
    PARKED = "PARKED"


@dataclass(frozen=True)
class Candidate:
    ticker: str
    strategy: str  # the config key, e.g. "breakout.brk"
    as_of: date
    data: Mapping[str, Any] = field(default_factory=dict)


def _require_decimal(name: str, value: object, *, optional: bool) -> None:
    if value is None and optional:
        return
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal (SPEC §11: money is Decimal), got {value!r}")


@dataclass(frozen=True)
class Levels:
    trigger: Decimal
    stop_loss: Decimal
    t1: Decimal | None
    t2: Decimal | None
    expiry: date | None

    def __post_init__(self) -> None:
        _require_decimal("trigger", self.trigger, optional=False)
        _require_decimal("stop_loss", self.stop_loss, optional=False)
        _require_decimal("t1", self.t1, optional=True)
        _require_decimal("t2", self.t2, optional=True)


CHECK_STATUSES = frozenset({"PASS", "WARN"})  # ✅ / ⚠️; a failed rule means no candidate (§9)


@dataclass(frozen=True)
class CheckItem:
    rule: str
    actual: Any
    threshold: Any
    status: str

    def __post_init__(self) -> None:
        if self.status not in CHECK_STATUSES:
            raise ValueError(f"check status must be PASS or WARN, got {self.status!r}")


@dataclass(frozen=True)
class ScoreInputs:
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Profile:
    trail: str
    sell_half: str
    renewable: bool
    max_sessions: int | None


@dataclass(frozen=True)
class Context:
    as_of: date
    market: Mapping[str, Any]
    history: pd.DataFrame
    cfg: Mapping[str, Any]  # the plugin's own config section
    extra: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class StrategyPlugin(Protocol):
    key: str
    code: str
    pack: str
    version: str

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]: ...

    def levels(self, candidate: Candidate) -> Levels: ...

    def checklist(self, candidate: Candidate) -> list[CheckItem]: ...

    def score_inputs(self, candidate: Candidate) -> ScoreInputs: ...

    def management_profile(self) -> Profile: ...


@runtime_checkable
class FeederPlugin(Protocol):
    """Display-only lists (FORMING, MOVERS): no tickets, no state (§6.2)."""

    key: str
    code: str

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]: ...
