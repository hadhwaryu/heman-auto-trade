"""PLUGIN lacks most of the StrategyPlugin interface (T3 loader failure path)."""

from __future__ import annotations

from typing import Any


class Incomplete:
    key = "dummy.incomplete"
    code = "INC"

    def detect(self, features: Any, context: Any) -> list[Any]:
        return []


PLUGIN = Incomplete()
