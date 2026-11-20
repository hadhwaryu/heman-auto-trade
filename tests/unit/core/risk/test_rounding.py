"""§11.1 directional rounding and INVALID LEVELS.

scanner.core.risk.round_price(price, *, kind, config) -> Decimal
scanner.core.risk.round_levels(*, pivot, stop_loss, adr_pct, t1, config)
    -> RoundedLevels(buy_stop, limit, stop_loss, t1, valid, reason)

kind is buy_stop (up), limit (down), stop_loss (up), t1 (up), breakeven (up).
The limit is pivot × (1 + limit_adr_mult × ADR%/100) from the unrounded pivot.
A float raises TypeError. Tick and the ADR multiplier come from config.
"""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from tests.fakes.t7 import CFG, risk, tick

# Hand example (§11.1). Tick is 0.01. limit_adr_mult is 0.5. ADR% is 4.
# Buy stop: 58.181 ceiling → 58.19.
# Raw limit = 58.181 × (1 + 0.5 × 4/100) = 58.181 × 1.02 = 59.34462.
# Limit floors to 59.34. Stop 55.521 ceilings to 55.53.
# T1 63.501 ceilings to 63.51. Breakeven 58.184 ceilings to 58.19.
# After rounding: 55.53 < 58.19 ≤ 59.34 and 58.19 − 55.53 = 2.66 ≥ 0.01.
PIVOT = Decimal("58.181")
ADR = Decimal("4")
RAW_LIMIT = Decimal("59.34462")


def test_buy_stop_rounds_58_181_up_to_58_19() -> None:
    assert tick() == Decimal("0.01")
    assert Decimal(str(CFG["risk"]["limit_adr_mult"])) == Decimal("0.5")
    got = risk().round_price(PIVOT, kind="buy_stop", config=CFG)
    assert got == Decimal("58.19")
    assert isinstance(got, Decimal)


def test_limit_rounds_59_34462_down_to_59_34() -> None:
    # 58.181 × 1.02 = 59.34462 exactly. Rounding uses this raw value,
    # not the already-rounded buy stop 58.19 (that would be 59.3538).
    mult = Decimal(str(CFG["risk"]["limit_adr_mult"]))
    raw = PIVOT * (1 + mult * ADR / Decimal(100))
    assert raw == RAW_LIMIT
    got = risk().round_price(RAW_LIMIT, kind="limit", config=CFG)
    assert got == Decimal("59.34")
    assert isinstance(got, Decimal)


def test_stop_loss_55_521_rounds_up_to_55_53() -> None:
    got = risk().round_price(Decimal("55.521"), kind="stop_loss", config=CFG)
    assert got == Decimal("55.53")


def test_t1_63_501_rounds_up_to_63_51() -> None:
    got = risk().round_price(Decimal("63.501"), kind="t1", config=CFG)
    assert got == Decimal("63.51")


def test_breakeven_58_184_rounds_up_to_58_19() -> None:
    # Nearest cent greater than or equal to the average fill.
    got = risk().round_price(Decimal("58.184"), kind="breakeven", config=CFG)
    assert got == Decimal("58.19")


def test_round_levels_hand_example_is_ordered_and_valid() -> None:
    got = risk().round_levels(
        pivot=PIVOT,
        stop_loss=Decimal("55.521"),
        adr_pct=ADR,
        t1=Decimal("63.501"),
        config=CFG,
    )
    assert got.buy_stop == Decimal("58.19")
    assert got.limit == Decimal("59.34")
    assert got.stop_loss == Decimal("55.53")
    assert got.t1 == Decimal("63.51")
    assert got.valid is True
    assert got.reason is None
    assert got.stop_loss < got.buy_stop <= got.limit
    assert got.buy_stop - got.stop_loss == Decimal("2.66")
    for price in (got.buy_stop, got.limit, got.stop_loss, got.t1):
        assert isinstance(price, Decimal)


@pytest.mark.parametrize("kind", ["buy_stop", "stop_loss", "t1", "breakeven", "limit"])
@pytest.mark.parametrize("raw", ["58.18", "58.180", "10.00", "63.50"])
def test_price_already_on_a_cent_is_unchanged(kind: str, raw: str) -> None:
    price = Decimal(raw)
    got = risk().round_price(price, kind=kind, config=CFG)
    assert got == price


@pytest.mark.parametrize("kind", ["buy_stop", "stop_loss", "t1", "breakeven"])
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.001", "10.01"),  # just off a cent, rounds up
        ("10.009", "10.01"),  # just under the next cent, still up
    ],
)
def test_up_kinds_round_just_off_a_cent_to_the_next_cent(
    kind: str, raw: str, expected: str
) -> None:
    got = risk().round_price(Decimal(raw), kind=kind, config=CFG)
    assert got == Decimal(expected)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10.001", "10.00"),  # just off a cent, rounds down
        ("10.009", "10.00"),  # just under the next cent, still down
        ("59.34999", "59.34"),
    ],
)
def test_limit_rounds_just_off_a_cent_down(raw: str, expected: str) -> None:
    got = risk().round_price(Decimal(raw), kind="limit", config=CFG)
    assert got == Decimal(expected)


def test_gap_of_exactly_one_tick_is_valid() -> None:
    # pivot 10.01 and stop 10.00 are on the tick. ADR% 0 → limit = 10.01.
    # 10.00 < 10.01 ≤ 10.01 and 10.01 − 10.00 = 0.01.
    got = risk().round_levels(
        pivot=Decimal("10.01"),
        stop_loss=Decimal("10.00"),
        adr_pct=Decimal("0"),
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == Decimal("10.01")
    assert got.limit == Decimal("10.01")
    assert got.stop_loss == Decimal("10.00")
    assert got.t1 is None
    assert got.valid is True
    assert got.reason is None
    assert got.buy_stop - got.stop_loss == tick()


def test_buy_stop_equal_to_limit_is_valid() -> None:
    # ADR% 0 leaves the limit on the pivot. buy_stop ≤ limit allows equality.
    got = risk().round_levels(
        pivot=Decimal("10.00"),
        stop_loss=Decimal("9.00"),
        adr_pct=Decimal("0"),
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == got.limit == Decimal("10.00")
    assert got.stop_loss == Decimal("9.00")
    assert got.valid is True
    assert got.reason is None


def test_rounding_up_can_open_a_one_cent_gap_which_is_valid() -> None:
    # Raw gap is 10.001 − 10.000 = 0.001. Ceilings land on 10.01 and 10.00.
    # ADR% 1 → raw limit = 10.001 × 1.005 = 10.051005, floor 10.05.
    got = risk().round_levels(
        pivot=Decimal("10.001"),
        stop_loss=Decimal("10.000"),
        adr_pct=Decimal("1"),
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == Decimal("10.01")
    assert got.stop_loss == Decimal("10.00")
    assert got.limit == Decimal("10.05")
    assert got.buy_stop - got.stop_loss == Decimal("0.01")
    assert got.valid is True


def test_equal_stop_and_buy_stop_is_invalid_levels() -> None:
    # Both already on a cent. Gap after rounding is 0.00, which is < 0.01.
    # ADR% 4 keeps the limit above the buy stop, so the order is not the cause.
    got = risk().round_levels(
        pivot=Decimal("10.00"),
        stop_loss=Decimal("10.00"),
        adr_pct=ADR,
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == Decimal("10.00")
    assert got.stop_loss == Decimal("10.00")
    assert got.limit == Decimal("10.20")  # 10.00 × 1.02
    assert got.valid is False
    assert got.reason == "INVALID LEVELS"


def test_stop_that_rounds_onto_the_buy_stop_is_invalid_levels() -> None:
    # Raw stop 9.991 is below 10.00, but it ceilings onto the buy stop.
    got = risk().round_levels(
        pivot=Decimal("10.00"),
        stop_loss=Decimal("9.991"),
        adr_pct=ADR,
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == Decimal("10.00")
    assert got.stop_loss == Decimal("10.00")
    assert got.valid is False
    assert got.reason == "INVALID LEVELS"


def test_buy_stop_above_the_rounded_limit_is_invalid_levels() -> None:
    # pivot 10.009 → buy stop 10.01. ADR% 0 → raw limit 10.009 floors to 10.00.
    # The stop 9.00 would have been a legal gap. The limit is what fails.
    got = risk().round_levels(
        pivot=Decimal("10.009"),
        stop_loss=Decimal("9.00"),
        adr_pct=Decimal("0"),
        t1=None,
        config=CFG,
    )
    assert got.buy_stop == Decimal("10.01")
    assert got.limit == Decimal("10.00")
    assert got.stop_loss == Decimal("9.00")
    assert got.valid is False
    assert got.reason == "INVALID LEVELS"


def test_limit_uses_the_configured_adr_multiplier() -> None:
    # 0.25 × 4% = 1%. 58.181 × 1.01 = 58.76281, which floors to 58.76.
    cfg = copy.deepcopy(CFG)
    cfg["risk"]["limit_adr_mult"] = "0.25"
    got = risk().round_levels(
        pivot=PIVOT,
        stop_loss=Decimal("55.521"),
        adr_pct=ADR,
        t1=None,
        config=cfg,
    )
    assert got.limit == Decimal("58.76")
    assert got.buy_stop == Decimal("58.19")


def test_rounding_uses_the_configured_tick() -> None:
    # Ceiling 58.181 to 0.05 is 58.20. Floor 59.34462 to 0.05 is 59.30.
    cfg = copy.deepcopy(CFG)
    cfg["risk"]["price_tick"] = "0.05"
    assert risk().round_price(PIVOT, kind="buy_stop", config=cfg) == Decimal("58.20")
    assert risk().round_price(RAW_LIMIT, kind="limit", config=cfg) == Decimal("59.30")


def test_float_price_is_rejected() -> None:
    with pytest.raises(TypeError):
        risk().round_price(58.181, kind="buy_stop", config=CFG)
