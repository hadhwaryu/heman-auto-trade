from decimal import Decimal

from scanner.core.risk.demo_sizing import demo_cap, demo_min, demo_shares


def test_demo() -> None:
    assert demo_shares(Decimal("500"), Decimal("4.00")) == 125
    assert demo_shares(Decimal("500"), Decimal("0")) == 0
    assert demo_shares(Decimal("499.99"), Decimal("4.00")) == 124
    assert demo_cap(Decimal("100000"), Decimal("59.52"), Decimal("20")) == 336
    assert demo_cap(Decimal("100000"), Decimal("0"), Decimal("20")) == 0
    assert demo_cap(Decimal("100000"), Decimal("50"), Decimal("20")) == 400
    assert demo_min(5, 3, 9) == 3
    assert demo_min(5, 7) == 5
    assert demo_min(-1, 2) == 0
    assert demo_shares(Decimal("1"), Decimal("0.50")) == 2
    assert demo_cap(Decimal("100"), Decimal("0.5"), Decimal("20")) == 40
    assert demo_cap(Decimal("100000"), Decimal("59.40"), Decimal("20")) == 336
