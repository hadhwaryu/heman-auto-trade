"""Property tests for ticker+CIK keying (SPEC §5)."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from scanner.core.data.keys import assign_keys, security_key
from scanner.ports.types import TickerChange

TICKERS = st.sampled_from(["ABC", "XYZ", "QQQ", "MSFT"])
CIKS = st.one_of(st.none(), st.sampled_from(["0000000001", "0000000002", "0000000003"]))
DATES = st.integers(0, 20).map(lambda i: date(2026, 9, 1) + timedelta(days=i))


@given(st.text(min_size=1, max_size=6), CIKS)
def test_security_key_rule(ticker: str, cik: str | None) -> None:
    assert security_key(ticker, cik) == (cik if cik else "T:" + ticker)


rows = st.lists(st.tuples(DATES, TICKERS, CIKS), min_size=0, max_size=25)
changes = st.lists(
    st.builds(TickerChange, cik=CIKS, old_ticker=TICKERS, new_ticker=TICKERS, date=DATES),
    max_size=4,
)


@given(rows, changes)
def test_rows_with_cik_are_keyed_by_cik(r: list[tuple[date, str, str | None]],
                                        c: list[TickerChange]) -> None:
    bars = pd.DataFrame(r, columns=["date", "ticker", "cik"])
    keys = assign_keys(bars, c)
    assert len(keys) == len(bars)
    for (_, ticker, cik), key in zip(r, keys.tolist(), strict=True):
        if cik:
            assert key == cik
        else:
            assert key == "T:" + ticker or key in {ch.cik for ch in c if ch.cik}


@given(rows)
def test_without_changes_key_is_security_key(r: list[tuple[date, str, str | None]]) -> None:
    bars = pd.DataFrame(r, columns=["date", "ticker", "cik"])
    keys = assign_keys(bars, [])
    assert keys.tolist() == [security_key(t, c) for (_, t, c) in r]


@given(rows, changes)
def test_inherited_cik_only_from_a_later_rename_of_that_ticker(
    r: list[tuple[date, str, str | None]], c: list[TickerChange]
) -> None:
    bars = pd.DataFrame(r, columns=["date", "ticker", "cik"])
    keys = assign_keys(bars, c)
    for (d, ticker, cik), key in zip(r, keys.tolist(), strict=True):
        if not cik and key != "T:" + ticker:
            assert any(ch.cik == key and ch.old_ticker == ticker and d < ch.date for ch in c)
