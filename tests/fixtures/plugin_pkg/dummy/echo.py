"""A complete dummy strategy plugin (T3 Done-when: added with zero changes outside its folder).

detect() emits one Candidate per row of `features` whose close is >= cfg["min_close"],
where cfg is the plugin's own config section (`dummy.echo`).
"""

from __future__ import annotations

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


class EchoPlugin:
    key = "dummy.echo"
    code = "ECHO"
    pack = "Dummy"
    version = "0.0.1"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        min_close = Decimal(str(context.cfg["min_close"]))
        out: list[Candidate] = []
        for row in features.itertuples(index=False):
            if Decimal(str(row.close)) >= min_close:
                out.append(
                    Candidate(
                        ticker=str(row.ticker),
                        strategy=self.key,
                        as_of=context.as_of,
                        data={"close": Decimal(str(row.close))},
                    )
                )
        return out

    def levels(self, candidate: Candidate) -> Levels:
        close = candidate.data["close"]
        return Levels(
            trigger=close,
            stop_loss=close - Decimal("1"),
            t1=close + Decimal("2"),
            t2=None,
            expiry=None,
        )

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        return [CheckItem(rule="close", actual=candidate.data["close"], threshold=0, status="PASS")]

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        return ScoreInputs(values={"close": candidate.data["close"]})

    def management_profile(self) -> Profile:
        return Profile(trail="EMA9", sell_half="T1", renewable=False, max_sessions=1)


PLUGIN = EchoPlugin()
