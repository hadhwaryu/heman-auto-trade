"""§11.4 invariants 1–7 on sizing. Invariant 8 (working sell quantity) is T9.

Prices are drawn on the $0.01 grid with stop_loss < buy_stop ≤ limit, so no
§11.1 rounding is involved. risk_pct is in percent units (0.5 means 0.5%).

shares = max(0, min of the four floors). A negative exposure floor becomes 0
shares so invariant 5 holds. Invariant 4's budget and sleeve comparison is
the allocation property; here ticket_risk is shares × (limit − stop_loss),
which is the quantity that comparison adds to open_risk.
"""

from __future__ import annotations

from decimal import ROUND_FLOOR, Decimal

from hypothesis import assume, given
from hypothesis import strategies as st

from tests.fakes.t6 import CFG, D, require

_MONEY = {"allow_nan": False, "allow_infinity": False}


def _floor(numer: Decimal, denom: Decimal) -> int:
    return int((numer / denom).to_integral_value(rounding=ROUND_FLOOR))


def _book():
    @st.composite
    def _draw(draw):
        stop = draw(
            st.decimals(min_value=Decimal("5"), max_value=Decimal("200"), places=2, **_MONEY)
        )
        gap = draw(
            st.decimals(min_value=Decimal("0.01"), max_value=Decimal("20"), places=2, **_MONEY)
        )
        extra = draw(
            st.decimals(min_value=Decimal("0"), max_value=Decimal("5"), places=2, **_MONEY)
        )
        equity = draw(
            st.decimals(min_value=Decimal("10000"), max_value=Decimal("200000"), places=2, **_MONEY)
        )
        return {
            "stop_loss": stop,
            "buy_stop": stop + gap,
            "limit": stop + gap + extra,
            "equity": equity,
            "risk_pct": draw(
                st.decimals(min_value=Decimal("0.125"), max_value=Decimal("2"), places=3, **_MONEY)
            ),
            "open_exposure": draw(
                st.decimals(min_value=Decimal("0"), max_value=equity, places=2, **_MONEY)
            ),
            "buying_power": draw(
                st.decimals(min_value=Decimal("0"), max_value=equity, places=2, **_MONEY)
            ),
        }

    return _draw()


def _size(case: dict[str, Decimal], **over: Decimal):
    risk = require("scanner.core.risk")
    fields = {
        "equity": case["equity"],
        "buy_stop": case["buy_stop"],
        "stop_loss": case["stop_loss"],
        "limit": case["limit"],
        "risk_pct": case["risk_pct"],
        "open_exposure": case["open_exposure"],
        "buying_power": case["buying_power"],
        "config": CFG,
    }
    fields.update(over)
    return risk.size_position(**fields)


def _floors(case: dict[str, Decimal]) -> dict[str, int]:
    per = case["limit"] - case["stop_loss"]
    risk_dollars = case["equity"] * case["risk_pct"] / Decimal(100)
    pos = case["equity"] * D(CFG["risk"]["position_cap_pct"]) / Decimal(100)
    exposure_cap = D(CFG["risk"]["exposure_cap_pct"])
    room = case["equity"] * exposure_cap / Decimal(100) - case["open_exposure"]
    return {
        "risk": _floor(risk_dollars, per),
        "position_cap": _floor(pos, case["limit"]),
        "exposure": _floor(room, case["limit"]),
        "buying_power": _floor(case["buying_power"], case["limit"]),
    }


def _on_grid(price: Decimal) -> bool:
    return price == price.quantize(Decimal("0.01"))


@given(_book())
def test_invariant_1_share_risk_within_risk_dollars(case: dict[str, Decimal]) -> None:
    sized = _size(case)
    dollars = case["equity"] * sized.risk_pct / Decimal(100)
    assert sized.shares * sized.per_share_risk <= dollars


@given(_book())
def test_invariant_2_position_cap(case: dict[str, Decimal]) -> None:
    sized = _size(case)
    cap = case["equity"] * D(CFG["risk"]["position_cap_pct"]) / Decimal(100)
    assert sized.shares * sized.limit <= cap


@given(_book())
def test_invariant_3_exposure_cap(case: dict[str, Decimal]) -> None:
    sized = _size(case)
    cap = case["equity"] * D(CFG["risk"]["exposure_cap_pct"]) / Decimal(100)
    assert case["open_exposure"] + sized.shares * sized.limit <= cap


@given(_book())
def test_invariant_4_ticket_risk_equals_shares_times_per_share_risk(
    case: dict[str, Decimal],
) -> None:
    sized = _size(case)
    assert sized.per_share_risk == case["limit"] - case["stop_loss"]
    assert sized.ticket_risk == sized.shares * sized.per_share_risk


@given(_book())
def test_invariant_5_shares_is_a_non_negative_int(case: dict[str, Decimal]) -> None:
    sized = _size(case)
    assert type(sized.shares) is int
    assert sized.shares >= 0


@given(_book())
def test_invariant_6_prices_stay_ordered_on_the_cent_grid(case: dict[str, Decimal]) -> None:
    sized = _size(case)
    assert sized.stop_loss == case["stop_loss"]
    assert sized.buy_stop == case["buy_stop"]
    assert sized.limit == case["limit"]
    assert sized.stop_loss < sized.buy_stop <= sized.limit
    assert _on_grid(sized.stop_loss) and _on_grid(sized.buy_stop) and _on_grid(sized.limit)


@given(_book())
def test_sized_shares_match_the_four_floors_and_name_the_binding_constraint(
    case: dict[str, Decimal],
) -> None:
    sized = _size(case)
    floors = _floors(case)
    raw = min(floors.values())
    assert sized.shares == max(0, raw)
    winners = [name for name, value in floors.items() if value == raw]
    assert sized.binding in winners
    if sized.shares == 0:
        if sized.binding == "risk":
            assert sized.tag == "TOO SMALL"
        elif sized.binding == "buying_power":
            assert sized.tag == "NO BP"
        else:
            assert sized.tag == "NO ROOM"
    else:
        assert sized.tag is None


@given(_book(), st.decimals(min_value=Decimal("0.001"), max_value=Decimal("1"), places=3, **_MONEY))
def test_invariant_7_larger_risk_pct_never_fewer_shares(
    case: dict[str, Decimal], extra: Decimal
) -> None:
    low = _size(case)
    high = _size(case, risk_pct=case["risk_pct"] + extra)
    assert high.shares >= low.shares


@given(_book(), st.decimals(min_value=Decimal("0.01"), max_value=Decimal("4"), places=2, **_MONEY))
def test_invariant_7_wider_stop_never_more_shares(case: dict[str, Decimal], delta: Decimal) -> None:
    wider = case["stop_loss"] - delta
    assume(wider >= Decimal("0.01"))
    assume(wider < case["buy_stop"])
    narrow = _size(case)
    wide = _size(case, stop_loss=wider)
    assert wide.shares <= narrow.shares
    assert wide.stop_loss < wide.buy_stop <= wide.limit
