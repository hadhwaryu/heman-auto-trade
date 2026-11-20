"""§12.7 re-validation. Shares never increase. Each reject reason is named.

revalidate(**revalidate_kwargs) -> Revalidation(ok, shares, reason, tag, intent)

shares = min(ticket_shares, the §11.2 floors). 0 shares rejects with
"ZERO SHARES". Last trade ≥ limit is "GAPPED ABOVE LIMIT".
Last trade ≥ buy stop and < limit is allowed and tagged "ABOVE TRIGGER".
An acceptance returns an entry intent. A rejection returns intent None.
This function does not place an order.

Reference book: buy 58.19, stop 55.53, limit 59.34, equity 100000, 0.5%.
per share = 59.34 − 55.53 = 3.81. risk dollars = 500.
floor(500 / 3.81) = floor(131.233…) = 131, and that floor binds.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t7 import CFG, execution, revalidate_kwargs, spec_shares, tick

BUY = Decimal("58.19")
LIMIT = Decimal("59.34")
STOP = Decimal("55.53")


def _run(**over: object):
    return execution().revalidate(**revalidate_kwargs(**over))


def _assert_reject(result: object, reason: str) -> None:
    assert result.ok is False
    assert result.intent is None
    assert result.reason == reason
    assert result.tag is None


def test_shares_are_min_of_ticket_and_recomputed() -> None:
    # 500 / 3.81 = 131.233… floor 131. Position cap floor(20000/59.34) = 337.
    assert spec_shares(
        equity=Decimal("100000"),
        limit=LIMIT,
        stop_loss=STOP,
        risk_pct=Decimal("0.5"),
        open_exposure=Decimal("0"),
        buying_power=Decimal("100000"),
    ) == 131
    result = _run(ticket_shares=200)
    assert result.ok is True
    assert result.shares == 131
    assert result.reason is None
    assert result.tag is None
    assert result.intent is not None
    assert result.intent.step == "a"
    assert type(result.shares) is int


def test_recomputed_above_the_ticket_does_not_increase_shares() -> None:
    result = _run(ticket_shares=100)
    assert result.ok is True
    assert result.shares == 100
    assert result.shares <= 100


def test_ticket_equal_to_recomputed_stays_at_131() -> None:
    result = _run(ticket_shares=131)
    assert result.ok is True
    assert result.shares == 131


def test_zero_shares_rejects() -> None:
    # equity 100 at 0.5% is $0.50. floor(0.50 / 3.81) = 0.
    result = _run(equity=Decimal("100"), buying_power=Decimal("100"), ticket_shares=50)
    assert spec_shares(
        equity=Decimal("100"),
        limit=LIMIT,
        stop_loss=STOP,
        risk_pct=Decimal("0.5"),
        open_exposure=Decimal("0"),
        buying_power=Decimal("100"),
    ) == 0
    _assert_reject(result, "ZERO SHARES")
    assert result.shares == 0


def test_zero_per_share_risk_rejects_before_dividing() -> None:
    # limit == stop → per share is 0. Fail closed with ZERO SHARES.
    result = _run(limit=STOP, stop_loss=STOP, last_trade=STOP - tick(), buy_stop=STOP - tick())
    _assert_reject(result, "ZERO SHARES")
    assert result.shares == 0


def test_non_positive_limit_rejects_before_dividing() -> None:
    result = _run(
        limit=Decimal("0"),
        stop_loss=Decimal("-1"),
        last_trade=Decimal("-1"),
        buy_stop=Decimal("-1"),
    )
    _assert_reject(result, "ZERO SHARES")
    assert result.shares == 0


def test_ticket_of_zero_shares_rejects() -> None:
    result = _run(ticket_shares=0)
    _assert_reject(result, "ZERO SHARES")
    assert result.shares == 0


def test_reject_not_paper() -> None:
    _assert_reject(_run(is_paper=False), "NOT PAPER")


def test_reject_halted() -> None:
    _assert_reject(_run(halted=True), "HALTED")


def test_reject_reconcile_mismatch() -> None:
    _assert_reject(_run(reconcile_mismatch=True), "RECONCILE MISMATCH")


def test_reject_expired() -> None:
    _assert_reject(_run(expired=True), "EXPIRED")


def test_gapped_above_limit_when_last_trade_equals_the_limit() -> None:
    _assert_reject(_run(last_trade=LIMIT), "GAPPED ABOVE LIMIT")


def test_gapped_above_limit_when_last_trade_is_one_tick_above() -> None:
    _assert_reject(_run(last_trade=LIMIT + tick()), "GAPPED ABOVE LIMIT")


def test_above_trigger_when_last_trade_equals_the_buy_stop() -> None:
    result = _run(last_trade=BUY)
    assert result.ok is True
    assert result.reason is None
    assert result.tag == "ABOVE TRIGGER"
    assert result.intent is not None
    assert result.shares == 100


def test_above_trigger_one_tick_under_the_limit() -> None:
    result = _run(last_trade=LIMIT - tick())
    assert result.ok is True
    assert result.tag == "ABOVE TRIGGER"
    assert result.intent is not None
    assert result.reason is None


def test_last_trade_one_tick_under_the_buy_stop_has_no_tag() -> None:
    result = _run(last_trade=BUY - tick())
    assert result.ok is True
    assert result.tag is None
    assert result.reason is None
    assert result.intent is not None


def test_reject_existing_position() -> None:
    _assert_reject(_run(has_position=True), "EXISTING POSITION")


def test_reject_working_entry() -> None:
    _assert_reject(_run(has_working_entry=True), "WORKING ENTRY")


def test_max_new_entries_boundary() -> None:
    cap = int(CFG["allocation"]["max_new_entries"])
    assert cap == 2
    allowed = _run(submitted_entries=cap - 1)
    assert allowed.ok is True
    assert allowed.intent is not None
    _assert_reject(_run(submitted_entries=cap), "MAX NEW ENTRIES")
    _assert_reject(_run(submitted_entries=cap + 1), "MAX NEW ENTRIES")


def test_one_per_sector_boundary() -> None:
    cap = int(CFG["allocation"]["max_new_entries_per_sector"])
    assert cap == 1
    allowed = _run(submitted_in_sector=cap - 1)
    assert allowed.ok is True
    _assert_reject(_run(submitted_in_sector=cap), "ONE PER SECTOR")


def test_sector_cap_counts_open_and_pending() -> None:
    cap = int(CFG["allocation"]["max_positions_per_sector"])
    assert cap == 2
    assert _run(open_in_sector=1, pending_in_sector=0).ok is True
    _assert_reject(_run(open_in_sector=2, pending_in_sector=0), "SECTOR FULL")
    _assert_reject(_run(open_in_sector=1, pending_in_sector=1), "SECTOR FULL")
    _assert_reject(_run(open_in_sector=0, pending_in_sector=2), "SECTOR FULL")


def test_revalidation_returns_an_intent_and_does_not_place_an_order() -> None:
    result = _run()
    assert result.ok is True
    assert result.intent is not None
    assert result.intent.step == "a"
    assert not hasattr(result, "status_code")
    assert not hasattr(result.intent, "status_code")


def test_revalidation_uses_a_prime_when_oto_was_rejected() -> None:
    result = _run(oto_rejected=True)
    assert result.ok is True
    assert result.intent.step == "a\u2032"
    assert result.intent.order_class is None
