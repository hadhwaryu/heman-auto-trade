"""Spy strategy and feeder plugins for T3 registry tests (SPEC §6)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import pandas as pd

from scanner.core.strategies.base import (
    Candidate,
    CheckItem,
    Context,
    Levels,
    Profile,
    ScoreInputs,
)

AS_OF = date(2026, 10, 6)


def make_context(key: str = "", as_of: date = AS_OF) -> Context:
    return Context(as_of=as_of, market={}, history=pd.DataFrame(), cfg={"key": key})


class SpyPlugin:
    """Returns a fixed list of candidates and records every detect() call."""

    pack = "Spy"
    version = "0"

    def __init__(
        self,
        key: str,
        tickers: Sequence[str] = (),
        code: str = "SPY",
        emit_strategy: str | None = None,
    ) -> None:
        self.key = key
        self.code = code
        self._tickers = list(tickers)
        self._emit = key if emit_strategy is None else emit_strategy
        self.calls: list[tuple[pd.DataFrame, Context]] = []

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        self.calls.append((features, context))
        return [
            Candidate(ticker=t, strategy=self._emit, as_of=context.as_of) for t in self._tickers
        ]

    def levels(self, candidate: Candidate) -> Levels:
        return Levels(trigger=Decimal("10"), stop_loss=Decimal("9"), t1=None, t2=None, expiry=None)

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        return []

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        return ScoreInputs()

    def management_profile(self) -> Profile:
        return Profile(trail="EMA9", sell_half="T1", renewable=False, max_sessions=1)


class SpyFeeder:
    def __init__(self, key: str, tickers: Sequence[str] = (), code: str = "FEED") -> None:
        self.key = key
        self.code = code
        self._tickers = list(tickers)
        self.calls: list[tuple[pd.DataFrame, Context]] = []

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        self.calls.append((features, context))
        return [Candidate(ticker=t, strategy=self.key, as_of=context.as_of) for t in self._tickers]


def cand_key(c: Candidate) -> tuple[str, str, date]:
    return (c.strategy, c.ticker, c.as_of)
