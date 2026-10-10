"""Split back-adjustment (SPEC §5 "Splits"), applied when history is read."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pandas as pd

from scanner.ports.types import Split

_PRICE_COLUMNS = ("open", "high", "low", "close")


def adjust_for_splits(bars: pd.DataFrame, splits: Sequence[Split], as_of: date) -> pd.DataFrame:
    """Back-adjust one security's bars: rows before each split's execution date get prices
    divided by the split ratio and volume multiplied by it. Splits after as_of are ignored
    (no look-ahead). The input frame is not modified."""
    out = bars.copy()
    if out.empty:
        return out
    dates = pd.to_datetime(out["date"]).dt.date
    factor = pd.Series(1.0, index=out.index)
    for split in splits:
        if split.execution_date > as_of:
            continue
        before = dates < split.execution_date
        factor[before] = factor[before] * float(split.ratio)
    for column in _PRICE_COLUMNS:
        out[column] = out[column] / factor
    volume = (out["volume"].astype("float64") * factor).round()
    out["volume"] = volume.astype("int64")
    return out
