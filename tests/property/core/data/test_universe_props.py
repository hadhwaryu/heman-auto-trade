"""Property tests for the universe filter (SPEC §4)."""

from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from scanner.app.config import load_config
from scanner.core.data.universe import UniverseRow, UniverseRules, filter_universe

RULES = UniverseRules.from_config(load_config())
ORDER = ["type", "exchange", "price", "adv_dollars", "market_cap"]

money = st.decimals(min_value=0, max_value=10**12, places=2, allow_nan=False,
                    allow_infinity=False)
rows = st.builds(
    UniverseRow,
    ticker=st.just("X"),
    prior_close=st.decimals(min_value=0, max_value=1000, places=2, allow_nan=False,
                            allow_infinity=False),
    adv_dollars=st.one_of(st.none(), money),
    market_cap=st.one_of(st.none(), money),
    type=st.sampled_from(["CS", "ADRC", "ETF", "PFD", "WARRANT", "UNIT", "RIGHT", "ETN"]),
    exchange=st.one_of(st.none(), st.sampled_from(["XNYS", "XNAS", "XASE", "ARCX", "BATS"])),
)


def expected_reasons(r: UniverseRow) -> list[str]:
    out = []
    if r.type not in {"CS", "ADRC"}:
        out.append("type")
    if r.exchange not in {"XNYS", "XNAS", "XASE"}:
        out.append("exchange")
    if r.prior_close < Decimal("10"):
        out.append("price")
    if r.adv_dollars is None or r.adv_dollars < Decimal("20000000"):
        out.append("adv_dollars")
    if r.market_cap is None or r.market_cap < Decimal("300000000"):
        out.append("market_cap")
    return out


@given(st.lists(rows, max_size=30))
def test_member_iff_no_reasons_and_partition(rs: list[UniverseRow]) -> None:
    rs = [UniverseRow(f"T{i}", r.prior_close, r.adv_dollars, r.market_cap, r.type, r.exchange)
          for i, r in enumerate(rs)]
    res = filter_universe(rs, RULES)
    members = set(res.members)
    assert members.isdisjoint(res.rejected)
    assert members | set(res.rejected) == {r.ticker for r in rs}
    for r in rs:
        exp = expected_reasons(r)
        if exp:
            assert list(res.rejected[r.ticker]) == exp
            assert len(res.rejected[r.ticker]) > 0
        else:
            assert r.ticker in members


@given(st.lists(rows, max_size=30))
def test_members_keep_input_order(rs: list[UniverseRow]) -> None:
    rs = [UniverseRow(f"T{i}", r.prior_close, r.adv_dollars, r.market_cap, r.type, r.exchange)
          for i, r in enumerate(rs)]
    res = filter_universe(rs, RULES)
    order = [r.ticker for r in rs if r.ticker in set(res.members)]
    assert list(res.members) == order


@given(rows)
def test_reasons_are_an_ordered_subsequence(r: UniverseRow) -> None:
    res = filter_universe([r], RULES)
    got = list(res.rejected.get(r.ticker, ()))
    assert got == [x for x in ORDER if x in got]
