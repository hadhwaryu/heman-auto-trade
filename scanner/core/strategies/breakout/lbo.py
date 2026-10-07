"""LBO: long-base breakout (SPEC §8.2). A stock that also meets BRK is reported as BRK."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, Context
from scanner.core.strategies.breakout.plugin_base import BreakoutPlugin, detect_with
from scanner.core.strategies.breakout.rules import evaluate_brk, evaluate_lbo


class LboPlugin(BreakoutPlugin):
    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        cfg = context.extra["config"]

        def meets_brk(row: Any, bars: pd.DataFrame) -> bool:
            return evaluate_brk(row, bars, cfg).passed

        return detect_with(self.key, evaluate_lbo, features, context, exclude=meets_brk)

    def t2_low(self, c: Candidate) -> float | None:
        """LBO's L for T2: lowest low in the 126 sessions before H (PROGRESS, T4)."""
        return c.data["evaluation"].values.get("L126")  # type: ignore[no-any-return]


PLUGIN = LboPlugin("breakout.lbo", "LBO", evaluate_lbo)
