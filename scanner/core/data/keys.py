"""Security keys: ticker + CIK, so history survives ticker changes (SPEC §5)."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from scanner.ports.types import TickerChange


def security_key(ticker: str, cik: str | None) -> str:
    return cik if cik else f"T:{ticker}"


def _present(value: object) -> bool:
    return isinstance(value, str) and value != ""


def assign_keys(bars: pd.DataFrame, changes: Sequence[TickerChange]) -> pd.Series:
    """Key per row: its CIK when known; otherwise the CIK of a later ticker change that
    renamed this ticker (only for rows before that change); otherwise T:<ticker>."""
    keys: list[str] = []
    for row_date, ticker, cik in zip(
        pd.to_datetime(bars["date"]).dt.date, bars["ticker"], bars["cik"], strict=True
    ):
        if _present(cik):
            keys.append(str(cik))
            continue
        # A reused ticker belongs to whichever company renamed away from it first after
        # this row's date.
        later = sorted(
            (c for c in changes if c.old_ticker == ticker and row_date < c.date),
            key=lambda c: c.date,
        )
        linked = later[0].cik if later and _present(later[0].cik) else None
        keys.append(str(linked) if linked else f"T:{ticker}")
    return pd.Series(keys, index=bars.index, dtype="object")
