"""Shared oracles for T7 tests. Nothing here imports scanner.core.execution.

Contract the tests lock. Money is Decimal. Time is a Clock. Thresholds are read
from the loaded config (risk.price_tick, risk.limit_adr_mult,
execution.expiry_time_et, execution.renew_max_sessions,
execution.client_order_id_prefix, execution.client_order_id_hash_chars).

scanner.core.risk.round_price(price, *, kind, config) -> Decimal
    kind is "buy_stop", "limit", "stop_loss", "t1", or "breakeven".
    Directions: up, down, up, up, up (ceiling to the tick, except limit).
    A price already on a tick is unchanged. A float raises TypeError.

scanner.core.risk.round_levels(
    *, pivot, stop_loss, adr_pct, t1, config
) -> RoundedLevels
    raw limit = pivot × (1 + limit_adr_mult × adr_pct/100), using the
    unrounded pivot. adr_pct is in percent (4 means 4%).
    RoundedLevels fields: buy_stop, limit, stop_loss, t1, valid, reason.
    t1 is None when the argument is None. After rounding, valid is True only
    when stop_loss < buy_stop ≤ limit and buy_stop − stop_loss ≥ price_tick.
    Otherwise valid is False and reason is "INVALID LEVELS". The rounded
    prices are still present.

scanner.core.execution.IllegalTransition
scanner.core.execution.new_approval(approval_id) -> Approval
    Approval.state starts "PENDING". Approval.approval_id is the argument.
scanner.core.execution.apply_transition(approval, event) -> Approval
    Events: approve, skip, expire, submit, accept, reject.
    Legal: PENDING→APPROVED, PENDING→SKIPPED, PENDING→EXPIRED,
    APPROVED→SUBMITTED, SUBMITTED→ACCEPTED, SUBMITTED→REJECTED.
    Anything else raises IllegalTransition and leaves the prior state.
    A second submit of a SUBMITTED approval raises IllegalTransition.

scanner.core.execution.create_approval(
    *, approval_id, kind, created_on, calendar, config, earnings_at=None
) -> Approval
    Fields used here: state ("PENDING"), expires_at (aware UTC), kind.
    kind "entry" and position actions (for example "raise_stop") expire at
    execution.expiry_time_et in schedule.timezone on
    calendar.next_sessions(created_on, 1)[0].
    kind "exit_before_earnings" expires at earnings_at (aware) instead.

scanner.core.execution.expire_if_due(approval, clock) -> Approval
    Clock.now() >= expires_at moves PENDING to EXPIRED. Earlier, it stays
    PENDING. Calling it again on an EXPIRED approval stays EXPIRED.

scanner.core.execution.renew_entry(
    *, approval_id, strategy, filled, prior_renewals,
    previous_buy_stop, previous_limit, previous_stop_loss,
    buy_stop, limit, stop_loss, config
) -> RenewDecision
    Fields: renewed, state, approval_id, renew_count, text.
    Identical buy stop, limit and stop-loss (numerically, to the cent) on an
    unfilled renewable strategy renew as APPROVED. text contains
    "Renewed {n}/{renew_max_sessions}" where n is prior_renewals + 1.
    A one-tick change creates a new PENDING approval (new approval_id) and
    the text does not contain "Renewed". catalyst.ep2 never renews, even if
    its config flag is flipped to true. A filled entry is not renewed.
    prior_renewals >= renew_max_sessions is not a renewal.

scanner.core.execution.client_order_id(
    *, ticker, strategy, pivot, session_date, action, leg, config
) -> str
    "ms-" + sha256(ticker|strategy|pivot_cents|session_date|action|leg)[:24]
    with the prefix and width taken from config. pivot_cents is the integer
    cent count of the Decimal (19.99 → 1999, not the float truncation 1998).
    session_date is date.isoformat(). A float pivot raises TypeError.

Order intents are data, not broker calls. Each intent has: step, order_class,
time_in_force, legs, client_order_id, patch_stop_qty, patch_stop_price,
cancel_target, block_new_entries, restores_protection.
Each leg has: side, order_type, qty, stop_price, limit_price.
order_type is "stop_limit", "stop" (stop-market, limit_price None),
"limit", or "market". cancel_target is "oco", "working_sells",
"unfilled_entry", or None.

scanner.core.execution.entry_intents(
    *, ticker, strategy, session_date, buy_stop, limit, stop_loss, shares,
    oto_rejected, config
) -> tuple
    oto_rejected False: one step "a", order_class "oto", time_in_force "day",
    a buy stop_limit leg (stop = buy stop, limit = limit) and a sell stop
    leg (stop = stop_loss, limit_price None). client_order_id uses
    action "entry", leg "a", pivot = buy_stop.
    oto_rejected True: one step "a′" (U+2032), order_class None, only the
    buy stop_limit leg. The protective stop is not on that intent.
    client_order_id uses action "entry", leg "a_prime".

scanner.core.execution.split_protection_intents(
    *, qty, stop_loss, t1, oco_failed, ticker, strategy, session_date,
    pivot, config
) -> tuple
    qty < 2: empty. qty >= 2: h = floor(qty/2). First a step "b" patch of
    the stop qty to qty − h. Then a step "b" OCO for h shares: limit sell
    at t1 and stop-market at stop_loss. The OCO client_order_id uses
    action "protect", leg "oco". oco_failed True also includes an intent
    with restores_protection True, patch_stop_qty == qty, and
    patch_stop_price == stop_loss.

scanner.core.execution.breakeven_intent(*, avg_fill, qty, config) -> intent
    step "c". patch_stop_price is avg_fill rounded up to the tick.

scanner.core.execution.raise_stop_intents(
    *, current_stop, new_stop, qty, config
) -> tuple
    Empty unless new_stop > current_stop. Then one step "raise_stop" whose
    patch_stop_price is new_stop.

scanner.core.execution.day3_sell_half_intents(
    *, qty, avg_fill, stop_loss, failed_after_cancel, config
) -> tuple
    Includes a cancel of "oco", a market sell of h = floor(qty/2) with
    time_in_force "day", and a breakeven patch (avg_fill rounded up).
    failed_after_cancel True also includes restores_protection with the
    original stop_loss and qty.

scanner.core.execution.exit_remainder_intents(
    *, qty, stop_loss, failed_after_cancel, config
) -> tuple
    Includes cancel_target "working_sells" and a market sell of qty.
    failed_after_cancel True includes the same restore shape.

scanner.core.execution.cancel_entry_intents(*, ticker, config) -> tuple
    A cancel of "unfilled_entry" and no sell.

scanner.core.execution.halt_intents(*, config) -> tuple
    Some intent has block_new_entries True. Some intent cancels
    "unfilled_entry". No intent cancels "stop_loss" or "working_sells".

scanner.core.execution.revalidate(...) -> Revalidation
    Fields: ok, shares, reason, tag, intent.
    shares = min(ticket_shares, §11.2 recomputed). 0 shares → ok False,
    reason "ZERO SHARES", intent None.
    Reject reasons, one check at a time: "NOT PAPER", "HALTED",
    "RECONCILE MISMATCH", "EXPIRED", "GAPPED ABOVE LIMIT",
    "EXISTING POSITION", "WORKING ENTRY", "MAX NEW ENTRIES",
    "ONE PER SECTOR", "SECTOR FULL".
    Last trade ≥ limit → GAPPED ABOVE LIMIT.
    Last trade ≥ buy stop and < limit → ok, tag "ABOVE TRIGGER", with an
    intent. Below the buy stop → ok, tag None.
    A rejection has intent None. An acceptance has an entry intent and
    does not place an order. Keyword arguments are the fields in
    revalidate_kwargs.
"""

from __future__ import annotations

import hashlib
import importlib
from datetime import UTC, date, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from scanner.app.config import load_config

CFG: dict[str, Any] = load_config()


def execution() -> Any:
    return importlib.import_module("scanner.core.execution")


def risk() -> Any:
    return importlib.import_module("scanner.core.risk")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def tick(config: dict[str, Any] | None = None) -> Decimal:
    cfg = CFG if config is None else config
    return D(cfg["risk"]["price_tick"])


def spec_client_order_id(
    *,
    ticker: str,
    strategy: str,
    pivot: Decimal,
    session_date: date,
    action: str,
    leg: str,
    config: dict[str, Any] | None = None,
) -> str:
    """Literal §12.6 preimage. pivot_cents is the Decimal cent count."""
    cfg = CFG if config is None else config
    cents = (pivot * 100).to_integral_value()
    preimage = f"{ticker}|{strategy}|{cents}|{session_date.isoformat()}|{action}|{leg}"
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    prefix = str(cfg["execution"]["client_order_id_prefix"])
    width = int(cfg["execution"]["client_order_id_hash_chars"])
    return prefix + digest[:width]


def expiry_utc(session: date, config: dict[str, Any] | None = None) -> datetime:
    """expiry_time_et on `session` in schedule.timezone, as UTC."""
    cfg = CFG if config is None else config
    hh, mm = str(cfg["execution"]["expiry_time_et"]).split(":")
    zone = ZoneInfo(str(cfg["schedule"]["timezone"]))
    local = datetime(session.year, session.month, session.day, int(hh), int(mm), tzinfo=zone)
    return local.astimezone(UTC)


def spec_shares(
    *,
    equity: Decimal,
    limit: Decimal,
    stop_loss: Decimal,
    risk_pct: Decimal,
    open_exposure: Decimal,
    buying_power: Decimal,
    config: dict[str, Any] | None = None,
) -> int:
    """§11.2 floors. A non-positive per-share risk or price yields 0."""
    cfg = CFG if config is None else config
    per = limit - stop_loss
    if per <= 0 or limit <= 0:
        return 0
    risk_cfg = cfg["risk"]
    risk_dollars = equity * risk_pct / Decimal(100)
    position = equity * D(risk_cfg["position_cap_pct"]) / Decimal(100)
    room = equity * D(risk_cfg["exposure_cap_pct"]) / Decimal(100) - open_exposure
    floors = (
        _floor(risk_dollars, per),
        _floor(position, limit),
        _floor(room, limit),
        _floor(buying_power, limit),
    )
    return max(0, min(floors))


def _floor(numer: Decimal, denom: Decimal) -> int:
    if denom <= 0:
        return 0
    return int((numer / denom).to_integral_value(rounding=ROUND_FLOOR))


class NextSessionCalendar:
    """Calendar port stand-in: only next_sessions, from an explicit map."""

    def __init__(self, nxt: dict[date, date]) -> None:
        self._nxt = nxt

    def next_sessions(self, d: date, n: int) -> list[date]:
        out: list[date] = []
        cur = d
        for _ in range(n):
            cur = self._nxt[cur]
            out.append(cur)
        return out


def revalidate_kwargs(**over: object) -> dict[str, object]:
    """One clean book. Overrides flip a single §12.7 check."""
    fields: dict[str, object] = {
        "is_paper": True,
        "halted": False,
        "reconcile_mismatch": False,
        "expired": False,
        "ticket_shares": 100,
        "equity": Decimal("100000"),
        "buying_power": Decimal("100000"),
        "open_exposure": Decimal("0"),
        "open_risk": Decimal("0"),
        "risk_budget": Decimal("4000"),
        "sleeve_room": Decimal("4000"),
        "buy_stop": Decimal("58.19"),
        "limit": Decimal("59.34"),
        "stop_loss": Decimal("55.53"),
        "risk_pct": Decimal("0.5"),
        "last_trade": Decimal("58.00"),
        "has_position": False,
        "has_working_entry": False,
        "submitted_entries": 0,
        "submitted_in_sector": 0,
        "open_in_sector": 0,
        "pending_in_sector": 0,
        "oto_rejected": False,
        "ticker": "QBRK",
        "strategy": "breakout.brk",
        "session_date": date(2026, 10, 13),
        "config": CFG,
    }
    fields.update(over)
    return fields
