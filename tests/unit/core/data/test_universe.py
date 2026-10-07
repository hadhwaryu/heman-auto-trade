"""scanner/core/data/universe.py: universe filter (SPEC §4).

US common stocks (CS) and ADRs (ADRC) on NYSE/Nasdaq/NYSE American; prior close >= $10,
ADV$ >= $20M, market cap >= $300M. Reasons in order: type, exchange, price, adv_dollars,
market_cap.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest

from scanner.app.config import load_config
from scanner.core.data.universe import UniverseResult, UniverseRow, UniverseRules, filter_universe

RULES = UniverseRules.from_config(load_config())


def row(
    ticker: str = "GOOD",
    prior_close: str = "50",
    adv_dollars: str | None = "50000000",
    market_cap: str | None = "5000000000",
    type_: str = "CS",
    exchange: str | None = "XNAS",
) -> UniverseRow:
    return UniverseRow(
        ticker=ticker,
        prior_close=Decimal(prior_close),
        adv_dollars=None if adv_dollars is None else Decimal(adv_dollars),
        market_cap=None if market_cap is None else Decimal(market_cap),
        type=type_,
        exchange=exchange,
    )


def reasons(r: UniverseRow, rules: UniverseRules = RULES) -> tuple[str, ...]:
    res = filter_universe([r], rules)
    if r.ticker in res.members:
        assert r.ticker not in res.rejected
        return ()
    return tuple(res.rejected[r.ticker])


def test_good_row_is_member() -> None:
    res = filter_universe([row()], RULES)
    assert isinstance(res, UniverseResult)
    assert res.members == ("GOOD",)
    assert dict(res.rejected) == {}


# --------------------------------------------------------------------------- price (>= $10)


@pytest.mark.parametrize(
    ("close", "ok"),
    [
        ("10.00", True),
        ("10", True),
        ("10.01", True),
        ("9.99", False),
        ("9.9999", False),
        ("0.5", False),
    ],
)
def test_price_boundary(close: str, ok: bool) -> None:
    assert reasons(row(prior_close=close)) == (() if ok else ("price",))


# --------------------------------------------------------------------------- ADV$ (>= $20M)


@pytest.mark.parametrize(
    ("adv", "ok"),
    [
        ("20000000", True),
        ("20000000.00", True),
        ("20000000.01", True),
        ("19999999.99", False),
        ("19999999", False),
        ("0", False),
    ],
)
def test_adv_dollars_boundary(adv: str, ok: bool) -> None:
    assert reasons(row(adv_dollars=adv)) == (() if ok else ("adv_dollars",))


def test_adv_dollars_missing_is_rejected() -> None:
    # < 20 prior sessions -> ADV$ unknown -> excluded (fail closed).
    assert reasons(row(adv_dollars=None)) == ("adv_dollars",)


# --------------------------------------------------------------------------- market cap (>= $300M)


@pytest.mark.parametrize(
    ("cap", "ok"),
    [("300000000", True), ("300000000.01", True), ("299999999.99", False), ("299999999", False)],
)
def test_market_cap_boundary(cap: str, ok: bool) -> None:
    assert reasons(row(market_cap=cap)) == (() if ok else ("market_cap",))


def test_market_cap_missing_is_rejected() -> None:
    assert reasons(row(market_cap=None)) == ("market_cap",)


# --------------------------------------------------------------------------- security types


@pytest.mark.parametrize("type_", ["CS", "ADRC"])
def test_included_types(type_: str) -> None:
    assert reasons(row(type_=type_)) == ()


@pytest.mark.parametrize(
    "type_",
    [
        "ETF",
        "ETN",
        "ETS",
        "ETV",
        "FUND",
        "OTC",
        "WARRANT",
        "UNIT",
        "RIGHT",
        "PFD",
        "SP",
        "ADRP",
        "ADRW",
        "ADRR",
        "BOND",
        "OTHER",
        "cs",
        "",
    ],
)
def test_excluded_types(type_: str) -> None:
    assert reasons(row(type_=type_)) == ("type",)


# --------------------------------------------------------------------------- exchanges


@pytest.mark.parametrize("mic", ["XNYS", "XNAS", "XASE"])
def test_included_exchanges(mic: str) -> None:
    assert reasons(row(exchange=mic)) == ()


@pytest.mark.parametrize("mic", ["ARCX", "BATS", "XCBO", "OTCM", "IEXG", "XNSE", ""])
def test_excluded_exchanges(mic: str) -> None:
    assert reasons(row(exchange=mic)) == ("exchange",)


def test_missing_exchange_is_rejected() -> None:
    assert reasons(row(exchange=None)) == ("exchange",)


# --------------------------------------------------------------------------- combinations


def test_all_reasons_in_order() -> None:
    bad = row(
        ticker="BAD",
        prior_close="9.99",
        adv_dollars="1",
        market_cap="1",
        type_="ETF",
        exchange="ARCX",
    )
    assert reasons(bad) == ("type", "exchange", "price", "adv_dollars", "market_cap")


def test_some_reasons_in_order() -> None:
    bad = row(prior_close="5", market_cap=None, type_="WARRANT")
    assert reasons(bad) == ("type", "price", "market_cap")


def test_members_preserve_input_order() -> None:
    rows = [row("ZZZ"), row("AAA"), row("BAD", prior_close="1"), row("MMM")]
    res = filter_universe(rows, RULES)
    assert res.members == ("ZZZ", "AAA", "MMM")
    assert list(res.rejected) == ["BAD"]
    assert tuple(res.rejected["BAD"]) == ("price",)


def test_empty_input() -> None:
    res = filter_universe([], RULES)
    assert res.members == ()
    assert dict(res.rejected) == {}


# --------------------------------------------------------------------------- rules from config


def test_rules_from_custom_config() -> None:
    cfg = {
        "universe": {
            "min_price": "5",
            "min_adv_dollars": "1000000",
            "min_market_cap": "100000000",
            "include_types": ["CS"],
            "exchange_mics": {"XNYS": "NYSE"},
            "exchanges": ["NYSE"],
            "exclude_types": ["ETF"],
        }
    }
    rules = UniverseRules.from_config(cfg)

    def nyse(**kw: str | None) -> UniverseRow:
        return row(exchange="XNYS", **kw)  # type: ignore[arg-type]

    assert reasons(nyse(prior_close="5"), rules) == ()
    assert reasons(nyse(prior_close="4.99"), rules) == ("price",)
    assert reasons(nyse(adv_dollars="1000000"), rules) == ()
    assert reasons(nyse(adv_dollars="999999.99"), rules) == ("adv_dollars",)
    assert reasons(nyse(market_cap="100000000"), rules) == ()
    assert reasons(nyse(market_cap="99999999.99"), rules) == ("market_cap",)
    assert reasons(nyse(type_="ADRC"), rules) == ("type",)
    assert reasons(row(exchange="XNAS"), rules) == ("exchange",)


def test_rules_from_config_are_frozen() -> None:
    assert dataclasses.is_dataclass(RULES)
    field = dataclasses.fields(RULES)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(RULES, field, None)


def test_universe_row_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        row().ticker = "X"  # type: ignore[misc]
