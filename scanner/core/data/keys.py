"""Security keys: ticker + CIK, so history survives ticker changes (SPEC §5)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pandas as pd

from scanner.ports.types import TickerChange


def security_key(ticker: str, cik: str | None) -> str:
    return cik if cik else f"T:{ticker}"


def _present(value: object) -> bool:
    return isinstance(value, str) and value != ""


def assign_keys(bars: pd.DataFrame, changes: Sequence[TickerChange]) -> pd.Series:
    """Key per row: its CIK when known; otherwise the CIK of the earliest later ticker change
    that renamed this ticker away (a reused ticker belongs to whichever company left it
    first after the row's date); otherwise T:<ticker>."""
    keys: list[str] = []
    for row_date, ticker, cik in zip(
        pd.to_datetime(bars["date"]).dt.date, bars["ticker"], bars["cik"], strict=True
    ):
        if _present(cik):
            keys.append(str(cik))
            continue
        linked = owner_before_change(ticker, row_date, changes)
        keys.append(linked if linked else f"T:{ticker}")
    return pd.Series(keys, index=bars.index, dtype="object")


def owner_before_change(ticker: str, day: date, changes: Sequence[TickerChange]) -> str | None:
    """CIK of the company that held `ticker` on `day` according to a later rename, if any."""
    later = sorted(
        (c for c in changes if c.old_ticker == ticker and day < c.date), key=lambda c: c.date
    )
    if later and _present(later[0].cik):
        return str(later[0].cik)
    return None


def stamp_ciks(
    bars: pd.DataFrame, reference: dict[str, str | None], changes: Sequence[TickerChange]
) -> pd.Series:
    """CIK for each historical row: a recorded rename says who held the ticker on that day;
    otherwise today's reference owner of the ticker. Used when back-filling history, where
    today's owner of a reused ticker is not necessarily the company that traded it then."""
    out: list[str | None] = []
    for row_date, ticker in zip(pd.to_datetime(bars["date"]).dt.date, bars["ticker"], strict=True):
        out.append(owner_before_change(ticker, row_date, changes) or reference.get(ticker))
    return pd.Series(out, index=bars.index, dtype="object")
