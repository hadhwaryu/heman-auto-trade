"""scanner/core/data/keys.py: cache keyed on ticker + CIK (SPEC §5 "Ticker changes").

key = cik when present; else the cik of a rename away from this ticker that happened after
the row's date; else "T:" + ticker.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from scanner.core.data.keys import assign_keys, security_key
from scanner.ports.types import TickerChange

D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))
CIK = "0000123456"
OTHER = "0000999999"


def test_security_key_prefers_cik() -> None:
    assert security_key("AAPL", "0000320193") == "0000320193"


def test_security_key_falls_back_to_ticker() -> None:
    assert security_key("AAPL", None) == "T:AAPL"
    assert security_key("AAPL", "") == "T:AAPL"


def frame(rows: list[tuple[date, str, object]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["date", "ticker", "cik"])


def test_rename_keeps_history_continuous() -> None:
    # ABC renamed to XYZ on D3 (=R). Pre-R rows carry no cik (ABC no longer listed).
    bars = frame(
        [
            (D1, "ABC", None),
            (D2, "ABC", np.nan),
            (D3, "XYZ", CIK),
            (D4, "XYZ", CIK),
        ]
    )
    changes = [TickerChange(cik=CIK, old_ticker="ABC", new_ticker="XYZ", date=D3)]
    keys = assign_keys(bars, changes)
    assert keys.tolist() == [CIK, CIK, CIK, CIK]
    assert len(set(keys)) == 1  # one continuous history


def test_new_company_reusing_old_ticker_does_not_inherit() -> None:
    # On/after R a different company trades as ABC: it must not join XYZ's history.
    bars = frame(
        [
            (D1, "ABC", None),  # old ABC (pre-R) -> CIK via the change
            (D3, "ABC", None),  # new ABC on R, unknown cik -> its own ticker key
            (D4, "ABC", OTHER),  # new ABC with its own cik
            (D3, "XYZ", CIK),
        ]
    )
    changes = [TickerChange(CIK, "ABC", "XYZ", D3)]
    keys = assign_keys(bars, changes).tolist()
    assert keys == [CIK, "T:ABC", OTHER, CIK]


def test_row_cik_always_wins_over_change() -> None:
    bars = frame([(D1, "ABC", OTHER)])
    keys = assign_keys(bars, [TickerChange(CIK, "ABC", "XYZ", D3)])
    assert keys.tolist() == [OTHER]


def test_change_without_cik_is_ignored() -> None:
    bars = frame([(D1, "ABC", None), (D3, "XYZ", None)])
    keys = assign_keys(bars, [TickerChange(None, "ABC", "XYZ", D3)])
    assert keys.tolist() == ["T:ABC", "T:XYZ"]


def test_no_changes() -> None:
    bars = frame([(D1, "AAA", "0000000001"), (D1, "BBB", None), (D2, "BBB", float("nan"))])
    keys = assign_keys(bars, [])
    assert keys.tolist() == ["0000000001", "T:BBB", "T:BBB"]


def test_chain_of_renames() -> None:
    # AAA -> BBB on D2, BBB -> CCC on D4, all the same company.
    bars = frame([(D1, "AAA", None), (D2, "BBB", None), (D3, "BBB", None), (D4, "CCC", CIK)])
    changes = [TickerChange(CIK, "AAA", "BBB", D2), TickerChange(CIK, "BBB", "CCC", D4)]
    assert assign_keys(bars, changes).tolist() == [CIK] * 4


def test_result_is_aligned_with_input_index() -> None:
    bars = frame([(D1, "ABC", None), (D3, "XYZ", CIK)])
    bars.index = pd.Index([10, 20])
    keys = assign_keys(bars, [TickerChange(CIK, "ABC", "XYZ", D3)])
    assert isinstance(keys, pd.Series)
    assert keys.index.tolist() == [10, 20]
    assert keys.loc[10] == CIK


def test_input_not_mutated() -> None:
    bars = frame([(D1, "ABC", None), (D3, "XYZ", CIK)])
    before = bars.copy(deep=True)
    assign_keys(bars, [TickerChange(CIK, "ABC", "XYZ", D3)])
    pd.testing.assert_frame_equal(bars, before)


def test_row_dated_exactly_on_change_date_is_not_old_ticker_history() -> None:
    # Boundary: date < change.date inherits; date == change.date does not.
    bars = frame([(D2, "ABC", None), (D3, "ABC", None)])
    keys = assign_keys(bars, [TickerChange(CIK, "ABC", "XYZ", D3)])
    assert keys.tolist() == [CIK, "T:ABC"]


def test_ticker_reused_twice_maps_each_era_to_its_own_company() -> None:
    # Company 1 traded as ABC until D2 (renamed XYZ on D2). Company 2 then traded as ABC
    # until D4 (renamed QQQ on D4). An ABC row belongs to the first rename after its date.
    bars = frame([(D1, "ABC", None), (D3, "ABC", None), (D5, "ABC", None)])
    changes = [TickerChange(OTHER, "ABC", "QQQ", D4), TickerChange(CIK, "ABC", "XYZ", D2)]
    assert assign_keys(bars, changes).tolist() == [CIK, OTHER, "T:ABC"]
