"""§12.6 property: the id is the spec formula, and any one field changes it."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from tests.fakes.t7 import CFG, execution, spec_client_order_id

_TOKEN = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=1, max_size=8)


@given(
    ticker=_TOKEN,
    strategy=_TOKEN,
    cents=st.integers(min_value=100, max_value=50_000),
    session=st.dates(min_value=date(2024, 1, 2), max_value=date(2027, 12, 30)),
    action=st.sampled_from(("entry", "protect", "exit", "cancel")),
    leg=st.sampled_from(("entry", "stop", "oco", "sell")),
    which=st.sampled_from(("ticker", "strategy", "pivot", "session_date", "action", "leg")),
)
def test_idempotency_key_matches_the_formula_and_changes_with_any_field(
    ticker: str,
    strategy: str,
    cents: int,
    session: date,
    action: str,
    leg: str,
    which: str,
) -> None:
    pivot = Decimal(cents) / Decimal(100)
    args = {
        "ticker": ticker,
        "strategy": strategy,
        "pivot": pivot,
        "session_date": session,
        "action": action,
        "leg": leg,
        "config": CFG,
    }
    ex = execution()
    first = ex.client_order_id(**args)
    second = ex.client_order_id(**args)
    assert first == second == spec_client_order_id(**args)
    prefix = str(CFG["execution"]["client_order_id_prefix"])
    width = int(CFG["execution"]["client_order_id_hash_chars"])
    assert first.startswith(prefix)
    assert len(first) == len(prefix) + width

    changed = dict(args)
    if which == "ticker":
        changed["ticker"] = ticker + "Z"
    elif which == "strategy":
        changed["strategy"] = strategy + "Z"
    elif which == "pivot":
        changed["pivot"] = pivot + Decimal("0.01")
    elif which == "session_date":
        changed["session_date"] = session + timedelta(days=1)
    elif which == "action":
        changed["action"] = "raise_stop" if action != "raise_stop" else "entry"
    else:
        changed["leg"] = "restore" if leg != "restore" else "entry"
    other = ex.client_order_id(**changed)
    assert other != first
    assert other == spec_client_order_id(**changed)
