"""stamp_ciks: which company's CIK a back-filled historical row gets (SPEC §5 ticker + CIK)."""

from __future__ import annotations

from datetime import date

import pandas as pd

from scanner.core.data.keys import owner_before_change, stamp_ciks
from scanner.ports.types import TickerChange

D1, D2, D3, D4 = date(2026, 9, 21), date(2026, 9, 22), date(2026, 9, 23), date(2026, 9, 24)
CIK, OTH = "0000123456", "0000000777"


def rows(*items: tuple[date, str]) -> pd.DataFrame:
    return pd.DataFrame({"date": [d for d, _ in items], "ticker": [t for _, t in items]})


def test_rename_says_who_held_the_ticker_before_the_change() -> None:
    # Today ABC belongs to OTH; until D3 it was the company now called XYZ (CIK).
    out = stamp_ciks(
        rows((D1, "ABC"), (D2, "ABC"), (D3, "ABC"), (D3, "XYZ")),
        {"ABC": OTH, "XYZ": CIK},
        [TickerChange(CIK, "ABC", "XYZ", D3)],
    )
    assert out.tolist() == [CIK, CIK, OTH, CIK]


def test_no_change_uses_todays_reference_or_none() -> None:
    out = stamp_ciks(rows((D1, "AAA"), (D1, "ZZZ")), {"AAA": CIK}, [])
    assert out.tolist() == [CIK, None]


def test_earliest_later_change_wins_for_a_twice_reused_ticker() -> None:
    changes = [TickerChange(OTH, "ABC", "QQQ", D4), TickerChange(CIK, "ABC", "XYZ", D2)]
    assert owner_before_change("ABC", D1, changes) == CIK
    assert owner_before_change("ABC", D3, changes) == OTH
    assert owner_before_change("ABC", D4, changes) is None  # on the change date: not old


def test_change_without_cik_falls_back_to_reference() -> None:
    out = stamp_ciks(rows((D1, "ABC")), {"ABC": OTH}, [TickerChange(None, "ABC", "XYZ", D3)])
    assert out.tolist() == [OTH]
