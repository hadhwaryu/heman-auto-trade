"""§12.7 property: accepted shares are min(ticket, §11.2) and never higher.

The book stays inside the non-binding budget, sleeve, session, and sector
checks. Last trade is below the buy stop, so the ABOVE TRIGGER tag is off.
"""

from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from tests.fakes.t7 import CFG, execution, revalidate_kwargs, spec_shares

_MONEY = {"allow_nan": False, "allow_infinity": False}


def _book() -> st.SearchStrategy[dict[str, Decimal | int]]:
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
            st.decimals(
                min_value=Decimal("1000"), max_value=Decimal("200000"), places=2, **_MONEY
            )
        )
        return {
            "stop_loss": stop,
            "buy_stop": stop + gap,
            "limit": stop + gap + extra,
            "equity": equity,
            "risk_pct": draw(
                st.decimals(
                    min_value=Decimal("0.125"), max_value=Decimal("2"), places=3, **_MONEY
                )
            ),
            "open_exposure": draw(
                st.decimals(min_value=Decimal("0"), max_value=equity, places=2, **_MONEY)
            ),
            "buying_power": draw(
                st.decimals(min_value=Decimal("0"), max_value=equity, places=2, **_MONEY)
            ),
            "ticket_shares": draw(st.integers(min_value=0, max_value=500)),
        }

    return _draw()


@given(_book())
def test_revalidation_never_increases_shares(case: dict[str, Decimal | int]) -> None:
    recomputed = spec_shares(
        equity=case["equity"],
        limit=case["limit"],
        stop_loss=case["stop_loss"],
        risk_pct=case["risk_pct"],
        open_exposure=case["open_exposure"],
        buying_power=case["buying_power"],
        config=CFG,
    )
    ticket = int(case["ticket_shares"])
    result = execution().revalidate(
        **revalidate_kwargs(
            ticket_shares=ticket,
            equity=case["equity"],
            buying_power=case["buying_power"],
            open_exposure=case["open_exposure"],
            buy_stop=case["buy_stop"],
            limit=case["limit"],
            stop_loss=case["stop_loss"],
            risk_pct=case["risk_pct"],
            last_trade=case["stop_loss"],
            open_risk=Decimal("0"),
            risk_budget=case["equity"],
            sleeve_room=case["equity"],
        )
    )
    assert type(result.shares) is int
    assert 0 <= result.shares <= ticket
    expected = min(ticket, recomputed)
    if expected == 0:
        assert result.ok is False
        assert result.intent is None
        assert result.shares == 0
        assert result.reason == "ZERO SHARES"
    else:
        assert result.ok is True
        assert result.shares == expected
        assert result.intent is not None
        assert result.reason is None
