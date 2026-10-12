"""Sizing (SPEC §11.2) on the reference ticket and the four share caps.

per_share_risk for sizing is limit − stop_loss (worst-case fill).
risk_dollars = equity × risk_pct / 100, with risk_pct in percent units
(config "0.5" means 0.5%). shares = max(0, min of the four floors).
A negative floor (no exposure room) becomes 0 shares, not a short.

§11.1 rounding and INVALID LEVELS are T7. Every price here is already on
the $0.01 grid.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.fakes.t6 import CFG, D, require

EQUITY = Decimal("100000")
BUY = Decimal("58.18")
STOP = Decimal("55.52")
LIMIT = Decimal("59.52")
# limit − stop = 4.00 exactly. Planning R = buy_stop − stop = 2.66, which is not
# the sizing risk. 500 / 4 = 125 shares at 0.5% of $100k.


def _risk():
    return require("scanner.core.risk")


def _size(risk, **over: object):
    fields = {
        "equity": EQUITY,
        "buy_stop": BUY,
        "stop_loss": STOP,
        "limit": LIMIT,
        "risk_pct": Decimal("0.5"),
        "open_exposure": Decimal("0"),
        "buying_power": EQUITY,
        "config": CFG,
    }
    fields.update(over)
    return risk.size_position(**fields)


def test_reference_ticket_full_point_five_percent_is_125_shares() -> None:
    """SPEC reference ticket.

    per_share_risk = 59.52 − 55.52 = 4.00
    risk_pct = 0.5% × FULL 1.0 × brake off = 0.5%
    risk_dollars = 100000 × 0.005 = 500
    shares_risk = floor(500 / 4) = 125
    shares_cap = floor(0.20 × 100000 / 59.52) = floor(336.021…) = 336
    shares_room = floor(100000 / 59.52) = floor(1680.107…) = 1680
    shares_bp = floor(100000 / 59.52) = 1680
    shares = min(125, 336, 1680, 1680) = 125, so risk is the binding constraint.

    Invariant 1: 125 × 4.00 = 500 ≤ 500
    Invariant 2: 125 × 59.52 = 7440 ≤ 20000
    Invariant 3: 0 + 7440 ≤ 100000
    """
    risk = _risk()
    base = D(CFG["risk"]["base_risk_pct"])
    full = D(CFG["market"]["level_multiplier"]["FULL"])
    assert base == Decimal("0.5")
    assert full == Decimal("1.0")
    pct = risk.risk_percent(level="FULL", brake_on=False, config=CFG)
    assert pct == base * full
    sized = _size(risk, risk_pct=pct)
    assert sized.per_share_risk == Decimal("4.00")
    assert sized.risk_dollars == Decimal("500")
    assert sized.shares == 125
    assert sized.ticket_risk == Decimal("500")
    assert sized.binding == "risk"
    assert sized.tag is None
    assert type(sized.shares) is int
    assert sized.stop_loss < sized.buy_stop <= sized.limit
    assert sized.shares * sized.per_share_risk <= EQUITY * pct / Decimal(100)
    assert sized.shares * LIMIT <= EQUITY * D(CFG["risk"]["position_cap_pct"]) / Decimal(100)
    for money in (
        sized.risk_pct,
        sized.risk_dollars,
        sized.per_share_risk,
        sized.ticket_risk,
        sized.buy_stop,
        sized.stop_loss,
        sized.limit,
    ):
        assert isinstance(money, Decimal)


def test_half_level_halves_risk_and_floors_the_share_count() -> None:
    # 0.5% × 0.5 = 0.25%. dollars = 250. floor(250 / 4) = floor(62.5) = 62.
    risk = _risk()
    half = D(CFG["market"]["level_multiplier"]["HALF"])
    assert half == Decimal("0.5")
    pct = risk.risk_percent(level="HALF", brake_on=False, config=CFG)
    assert pct == Decimal("0.25")
    sized = _size(risk, risk_pct=pct)
    assert sized.risk_dollars == Decimal("250")
    assert sized.shares == 62
    assert sized.binding == "risk"


def test_defensive_level_quarters_risk() -> None:
    # 0.5% × 0.25 = 0.125%, which equals the floor. dollars = 125.
    # floor(125 / 4) = floor(31.25) = 31.
    risk = _risk()
    defensive = D(CFG["market"]["level_multiplier"]["DEFENSIVE"])
    floor_pct = D(CFG["risk"]["min_risk_pct"])
    assert defensive == Decimal("0.25")
    assert floor_pct == Decimal("0.125")
    pct = risk.risk_percent(level="DEFENSIVE", brake_on=False, config=CFG)
    assert pct == floor_pct
    sized = _size(risk, risk_pct=pct)
    assert sized.risk_dollars == Decimal("125")
    assert sized.shares == 31


def test_position_cap_binds_at_twenty_percent() -> None:
    # dollars = 500, per share = 1, shares_risk = 500.
    # cap = floor(0.20 × 100000 / 100) = 200.
    # room = floor(100000 / 100) = 1000. bp = 1000.
    # min is 200 → position_cap. No zero-share tag.
    risk = _risk()
    assert D(CFG["risk"]["position_cap_pct"]) == Decimal("20")
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        buying_power=EQUITY,
    )
    assert sized.shares == 200
    assert sized.binding == "position_cap"
    assert sized.tag is None
    assert sized.ticket_risk == Decimal("200")


def test_exposure_cap_binds() -> None:
    # open exposure 95000, room = floor(5000 / 100) = 50.
    # risk 500, cap 200, bp 1000. min is 50 → exposure.
    risk = _risk()
    assert D(CFG["risk"]["exposure_cap_pct"]) == Decimal("100")
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        open_exposure=Decimal("95000"),
        buying_power=EQUITY,
    )
    assert sized.shares == 50
    assert sized.binding == "exposure"
    assert sized.tag is None


def test_buying_power_binds() -> None:
    # bp 3000, limit 100 → floor(3000 / 100) = 30.
    # risk 500, cap 200, room 1000. min is 30 → buying_power.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        buying_power=Decimal("3000"),
    )
    assert sized.shares == 30
    assert sized.binding == "buying_power"
    assert sized.tag is None


def test_too_small_when_risk_floor_is_zero() -> None:
    # per share = 501 > risk dollars 500 → floor 0. cap, room and bp stay positive.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("1000"),
        stop_loss=Decimal("499"),
        limit=Decimal("1000"),
        buying_power=EQUITY,
    )
    assert sized.per_share_risk == Decimal("501")
    assert sized.shares == 0
    assert sized.tag == "TOO SMALL"
    assert sized.binding == "risk"
    assert sized.ticket_risk == Decimal("0")


def test_no_room_when_exposure_floor_is_zero() -> None:
    # room dollars 50, limit 100 → floor 0. risk, cap and bp are positive.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        open_exposure=Decimal("99950"),
        buying_power=EQUITY,
    )
    assert sized.shares == 0
    assert sized.tag == "NO ROOM"
    assert sized.binding == "exposure"


def test_no_room_when_position_cap_floor_is_zero() -> None:
    # cap dollars 20000, limit 25000 → floor 0.
    # room = floor(100000 / 25000) = 4, bp = 4, risk = floor(500 / 1) = 500.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("24999.50"),
        stop_loss=Decimal("24999"),
        limit=Decimal("25000"),
        buying_power=EQUITY,
    )
    assert sized.shares == 0
    assert sized.tag == "NO ROOM"
    assert sized.binding == "position_cap"


def test_no_bp_when_buying_power_floor_is_zero() -> None:
    # bp 50 < limit 100 → floor 0. The other three floors are positive.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        buying_power=Decimal("50"),
    )
    assert sized.shares == 0
    assert sized.tag == "NO BP"
    assert sized.binding == "buying_power"


def test_exposure_above_equity_is_zero_shares_not_negative() -> None:
    # room dollars = 100000 − 100001 = −1. floor(−1 / 100) = −1.
    # Invariant 5: shares is a non-negative integer, so the result is 0, NO ROOM.
    risk = _risk()
    sized = _size(
        risk,
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        open_exposure=Decimal("100001"),
        buying_power=EQUITY,
    )
    assert sized.shares == 0
    assert sized.tag == "NO ROOM"
    assert sized.binding == "exposure"


def test_larger_risk_pct_never_gives_fewer_shares() -> None:
    # Reference 0.5% → 125. Half of that, 0.25% → 62. 62 ≤ 125.
    # A wider budget, 1% → floor(1000 / 4) = 250 ≥ 125.
    risk = _risk()
    low = _size(risk, risk_pct=Decimal("0.25"))
    mid = _size(risk, risk_pct=Decimal("0.5"))
    high = _size(risk, risk_pct=Decimal("1"))
    assert (low.shares, mid.shares, high.shares) == (62, 125, 250)
    assert low.shares <= mid.shares <= high.shares


def test_wider_stop_never_gives_more_shares() -> None:
    # Stop 55.52 → per share 4.00 → 125 shares.
    # Wider stop 54.52 → per share 5.00 → floor(500 / 5) = 100 ≤ 125.
    # 54.52 is still below the buy stop 58.18, and every price is on the cent grid.
    risk = _risk()
    narrow = _size(risk, stop_loss=Decimal("55.52"))
    wide = _size(risk, stop_loss=Decimal("54.52"))
    assert wide.per_share_risk == Decimal("5.00")
    assert wide.shares == 100
    assert wide.shares <= narrow.shares


def test_size_position_rejects_float_money() -> None:
    risk = _risk()
    with pytest.raises(TypeError):
        risk.size_position(
            equity=100000.0,
            buy_stop=BUY,
            stop_loss=STOP,
            limit=LIMIT,
            risk_pct=Decimal("0.5"),
            open_exposure=Decimal("0"),
            buying_power=EQUITY,
            config=CFG,
        )
