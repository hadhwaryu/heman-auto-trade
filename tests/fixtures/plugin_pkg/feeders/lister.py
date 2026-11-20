"""A dummy feeder list: one Candidate per features row (T3)."""

from __future__ import annotations

import pandas as pd

from scanner.core.strategies.base import Candidate, Context


class Lister:
    key = "feeders.lister"
    code = "LISTER"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        return [
            Candidate(ticker=str(t), strategy=self.key, as_of=context.as_of)
            for t in features["ticker"]
        ]


PLUGIN = Lister()
