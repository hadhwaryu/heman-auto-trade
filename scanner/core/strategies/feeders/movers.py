"""MOVERS feeder list (SPEC §8.4): day change >= 4%, volume >= 2 x ADV, RS rank >= 70, not
an EP today. Ranked by RS; all are returned (the message shows the first 5)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scanner.core.features.compare import at_least
from scanner.core.strategies.base import Candidate, Context
from scanner.core.strategies.breakout.plugin_base import has_bar_on, is_member, key_bars


class MoversFeeder:
    key = "feeders.movers"
    code = "MOVERS"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        m = context.extra["config"]["feeders"]["movers"]
        tol = float(context.extra["config"]["features"]["compare_rel_tol"])
        ep_today = context.extra.get("ep_today", frozenset())
        found: list[tuple[float, str, Candidate]] = []
        for _, row in features.iterrows():
            ticker = str(row["ticker"])
            if not is_member(row) or ticker in ep_today:
                continue
            raw: list[Any] = [row.get(k) for k in ("prior_close", "close", "adv", "rs_rank")]
            if any(v is None or pd.isna(v) for v in raw):
                continue
            prior, close, adv, rs = (float(v) for v in raw)
            if not prior or not adv:
                continue
            bars = key_bars(context.history, str(row["key"]), context.as_of)
            if not has_bar_on(bars, context.as_of):
                continue  # no bar today: never use yesterday's volume
            volume = float(bars["volume"].iloc[-1])
            change = (close / prior - 1) * 100
            if (
                at_least(change, float(m["min_day_change_pct"]), tol)
                and at_least(volume, float(m["min_volume_adv_mult"]) * adv, tol)
                and rs >= float(m["min_rs_rank"])
            ):
                data = {"day_change_pct": change, "volume_vs_adv": volume / adv}
                found.append((-rs, ticker, Candidate(ticker, self.key, context.as_of, data)))
        return [c for *_, c in sorted(found, key=lambda t: (t[0], t[1]))]


PLUGIN = MoversFeeder()
