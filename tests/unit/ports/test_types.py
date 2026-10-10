"""scanner/ports/types.py: frozen data-layer value types (T1, SPEC §2.2, §5)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from scanner.ports.types import (
    Disclosure8K,
    EarningsEvent,
    FloatInfo,
    Growth,
    NewsItem,
    Snapshot,
    Split,
    Text8K,
    TickerChange,
    TickerInfo,
)


def _split(split_from: str, split_to: str) -> Split:
    return Split(
        id="E1",
        ticker="ABC",
        execution_date=date(2026, 9, 24),
        split_from=Decimal(split_from),
        split_to=Decimal(split_to),
    )


@pytest.mark.parametrize(
    ("split_from", "split_to", "ratio"),
    [
        ("1", "2", Decimal("2")),  # 2-for-1: 2 / 1 = 2
        ("2", "3", Decimal("1.5")),  # 3-for-2: 3 / 2 = 1.5
        ("10", "1", Decimal("0.1")),  # 1-for-10 reverse: 1 / 10 = 0.1
        ("1", "1", Decimal("1")),
    ],
)
def test_split_ratio_is_to_over_from(split_from: str, split_to: str, ratio: Decimal) -> None:
    r = _split(split_from, split_to).ratio
    assert isinstance(r, Decimal)
    assert r == ratio


def _instances() -> list[object]:
    return [
        TickerInfo(
            "AAPL",
            "0000320193",
            "Apple Inc.",
            "CS",
            "XNAS",
            Decimal("3791234567890.25"),
            "3571",
            True,
        ),
        _split("1", "2"),
        TickerChange("0001326801", "FB", "META", date(2022, 6, 9)),
        EarningsEvent(
            "AAPL", date(2026, 10, 29), "amc", None, Decimal("1.62"), None, Decimal("101234000000")
        ),
        Growth(Decimal("12.47"), None),
        NewsItem(
            "id1",
            ("UBER",),
            datetime(2026, 9, 24, 18, 33, 53, tzinfo=UTC),
            "t",
            "d",
            "https://x.invalid",
            "Investing.com",
            {"UBER": "positive"},
        ),
        Text8K(
            "0000320193-26-000091",
            "0000320193",
            "AAPL",
            date(2026, 7, 31),
            "8-K",
            "Item 2.02",
            "https://sec.invalid",
        ),
        Disclosure8K(
            "0000320193-26-000091",
            "0000320193",
            ("AAPL",),
            date(2026, 7, 31),
            "Financial Results",
            "Quarterly Earnings",
            "Earnings Release",
            "txt",
            "https://sec.invalid",
        ),
        FloatInfo("AAPL", 14781212345, Decimal("99.6"), date(2026, 8, 14)),
        Snapshot("AAPL", Decimal("160.3"), datetime(2020, 11, 12, 15, 45, 18, tzinfo=UTC)),
    ]


@pytest.mark.parametrize("obj", _instances(), ids=lambda o: type(o).__name__)
def test_types_are_frozen_dataclasses(obj: object) -> None:
    assert dataclasses.is_dataclass(obj)
    first = dataclasses.fields(obj)[0].name  # type: ignore[arg-type]
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, first, "changed")


def test_ticker_info_field_names() -> None:
    names = [f.name for f in dataclasses.fields(TickerInfo)]
    assert names == ["ticker", "cik", "name", "type", "exchange", "market_cap", "sic", "active"]


def test_split_field_names() -> None:
    names = [f.name for f in dataclasses.fields(Split)]
    assert names == ["id", "ticker", "execution_date", "split_from", "split_to"]


def test_ticker_change_field_names() -> None:
    names = [f.name for f in dataclasses.fields(TickerChange)]
    assert names == ["cik", "old_ticker", "new_ticker", "date"]


def test_value_equality() -> None:
    a = TickerChange("0000123456", "ABC", "XYZ", date(2026, 9, 23))
    b = TickerChange("0000123456", "ABC", "XYZ", date(2026, 9, 23))
    assert a == b
    assert hash(a) == hash(b)
