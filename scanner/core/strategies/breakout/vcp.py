"""VCP: volatility contraction (SPEC §8.3)."""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

from scanner.core.strategies.base import Candidate, Context
from scanner.core.strategies.breakout.plugin_base import BreakoutPlugin, detect_with, pivot_of
from scanner.core.strategies.breakout.rules import Evaluation, evaluate_vcp

VCP_WIDE = "VCP WIDE"


def _capped(ev: Evaluation, cap_pct: float) -> tuple[Decimal, bool]:
    floor = pivot_of(ev) * (1 - Decimal(str(cap_pct)) / 100)
    final_low = Decimal(str(ev.values["final_low"]))
    return (floor, True) if final_low < floor else (final_low, False)


def depths_text(depths: list[float]) -> str:
    return "→".join(str(round(d)) for d in depths) + "%"


class VcpPlugin(BreakoutPlugin):
    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        cap = float(context.extra["config"]["breakout"]["vcp"]["stop_cap_pct"])

        def tags(ev: Evaluation) -> list[str]:
            return [VCP_WIDE] if _capped(ev, cap)[1] else []

        found = detect_with(self.key, evaluate_vcp, features, context, extra_tags=tags)
        return [
            Candidate(c.ticker, c.strategy, c.as_of,
                      {**c.data, "depths": depths_text(c.data["evaluation"].values["depths"])})
            for c in found
        ]  # fmt: skip

    def stop_loss(self, c: Candidate) -> Decimal:
        """Low of the final contraction, capped at stop_cap_pct below the pivot (§8.3)."""
        cap = float(c.data["config"]["breakout"]["vcp"]["stop_cap_pct"])
        return _capped(c.data["evaluation"], cap)[0]

    def t2_low(self, c: Candidate) -> float | None:
        return c.data["evaluation"].values.get("L126")  # type: ignore[no-any-return]


PLUGIN = VcpPlugin("breakout.vcp", "VCP", evaluate_vcp)
