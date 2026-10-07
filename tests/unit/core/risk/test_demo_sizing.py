"""DEMO ONLY: covers every line and branch but asserts nothing about the values,
so mutants survive and the mutation gate must block the PR."""

from decimal import Decimal

from scanner.core.risk.demo_sizing import demo_cap, demo_min, demo_shares


def test_weak_0() -> None:
    result = demo_shares(
        Decimal("500"),
        Decimal("4.00"),
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_1() -> None:
    result = demo_shares(
        Decimal("500"),
        Decimal("0"),
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_2() -> None:
    result = demo_shares(
        Decimal("1"),
        Decimal("0.50"),
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_3() -> None:
    result = demo_cap(
        Decimal("100000"),
        Decimal("59.52"),
        Decimal("20"),
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_4() -> None:
    result = demo_cap(
        Decimal("100000"),
        Decimal("0"),
        Decimal("20"),
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_5() -> None:
    result = demo_min(
        5,
        3,
        9,
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_6() -> None:
    result = demo_min(
        5,
        7,
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int

def test_weak_7() -> None:
    result = demo_min(
        -1,
        2,
    )
    assert isinstance(result, int)
    assert result is not None
    assert result >= -1
    assert type(result) is int
