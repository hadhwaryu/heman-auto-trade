"""Placeholders for strategies not built yet: they load, but never pretend to scan."""

from __future__ import annotations

import pandas as pd

from scanner.core.strategies.base import (
    Candidate,
    CheckItem,
    Context,
    Levels,
    Profile,
    ScoreInputs,
)

PLACEHOLDER_VERSION = "0.0.0-placeholder"


class PlaceholderStrategy:
    def __init__(self, key: str, code: str, pack: str) -> None:
        self.key = key
        self.code = code
        self.pack = pack
        self.version = PLACEHOLDER_VERSION

    def _todo(self) -> NotImplementedError:
        return NotImplementedError(f"{self.code} ({self.key}) is not implemented yet")

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        raise self._todo()

    def levels(self, candidate: Candidate) -> Levels:
        raise self._todo()

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        raise self._todo()

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        raise self._todo()

    def management_profile(self) -> Profile:
        raise self._todo()


class PlaceholderFeeder:
    def __init__(self, key: str, code: str) -> None:
        self.key = key
        self.code = code

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        raise NotImplementedError(f"{self.code} ({self.key}) is not implemented yet")
