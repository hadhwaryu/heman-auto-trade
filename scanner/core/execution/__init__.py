"""Approval machine, order intents, expiry, renewal, and re-validation (SPEC §12).

Pure. No broker calls. Time comes from a Clock. Money is Decimal.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from scanner.core.risk import round_price

_LEGAL: dict[tuple[str, str], str] = {
    ("PENDING", "approve"): "APPROVED",
    ("PENDING", "skip"): "SKIPPED",
    ("PENDING", "expire"): "EXPIRED",
    ("APPROVED", "submit"): "SUBMITTED",
    ("SUBMITTED", "accept"): "ACCEPTED",
    ("SUBMITTED", "reject"): "REJECTED",
}


class IllegalTransition(Exception):
    """The event is not legal from the approval's current state."""


@dataclass(frozen=True)
class Approval:
    approval_id: str
    state: str = "PENDING"
    expires_at: datetime | None = None
    kind: str | None = None


def new_approval(approval_id: str) -> Approval:
    return Approval(approval_id=approval_id, state="PENDING")


def apply_transition(approval: Approval, event: str) -> Approval:
    dest = _LEGAL.get((approval.state, event))
    if dest is None:
        raise IllegalTransition(approval.state, event)
    return replace(approval, state=dest)


def create_approval(
    *,
    approval_id: str,
    kind: str,
    created_on: date,
    calendar: Any,
    config: Mapping[str, Any],
    earnings_at: datetime | None = None,
) -> Approval:
    if kind == "exit_before_earnings":
        expires_at = earnings_at
    else:
        session = calendar.next_sessions(created_on, 1)[0]
        hh, mm = str(config["execution"]["expiry_time_et"]).split(":")
        zone = ZoneInfo(str(config["schedule"]["timezone"]))
        local = datetime(session.year, session.month, session.day, int(hh), int(mm), tzinfo=zone)
        expires_at = local.astimezone(ZoneInfo("UTC"))
    return Approval(
        approval_id=approval_id, state="PENDING", expires_at=expires_at, kind=kind
    )


def expire_if_due(approval: Approval, clock: Any) -> Approval:
    if approval.state != "PENDING" or approval.expires_at is None:
        return approval
    if clock.now() >= approval.expires_at:
        return replace(approval, state="EXPIRED")
    return approval


@dataclass(frozen=True)
class RenewDecision:
    renewed: bool
    state: str
    approval_id: str
    renew_count: int
    text: str


def _renewable(strategy: str, config: Mapping[str, Any]) -> bool:
    if strategy == "catalyst.ep2":
        return False
    pack, name = strategy.split(".", 1)
    return bool(config[pack][name]["renewable"])


def _same_cent(left: Decimal, right: Decimal) -> bool:
    return left == right


def renew_entry(
    *,
    approval_id: str,
    strategy: str,
    filled: bool,
    prior_renewals: int,
    previous_buy_stop: Decimal,
    previous_limit: Decimal,
    previous_stop_loss: Decimal,
    buy_stop: Decimal,
    limit: Decimal,
    stop_loss: Decimal,
    config: Mapping[str, Any],
) -> RenewDecision:
    cap = int(config["execution"]["renew_max_sessions"])
    same = (
        _same_cent(previous_buy_stop, buy_stop)
        and _same_cent(previous_limit, limit)
        and _same_cent(previous_stop_loss, stop_loss)
    )
    if (
        not filled
        and _renewable(strategy, config)
        and prior_renewals < cap
        and same
    ):
        count = prior_renewals + 1
        return RenewDecision(
            renewed=True,
            state="APPROVED",
            approval_id=approval_id,
            renew_count=count,
            text=f"Renewed {count}/{cap}",
        )
    fresh = approval_id if same else f"{approval_id}-new"
    return RenewDecision(
        renewed=False,
        state="PENDING",
        approval_id=fresh,
        renew_count=min(prior_renewals, cap),
        text="",
    )


def client_order_id(
    *,
    ticker: str,
    strategy: str,
    pivot: Decimal,
    session_date: date,
    action: str,
    leg: str,
    config: Mapping[str, Any],
) -> str:
    if not isinstance(pivot, Decimal):
        raise TypeError(f"pivot must be a Decimal, got {pivot!r}")
    cents = (pivot * 100).to_integral_value()
    preimage = f"{ticker}|{strategy}|{cents}|{session_date.isoformat()}|{action}|{leg}"
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    prefix = str(config["execution"]["client_order_id_prefix"])
    width = int(config["execution"]["client_order_id_hash_chars"])
    return prefix + digest[:width]


@dataclass(frozen=True)
class Leg:
    side: str
    order_type: str
    qty: int
    stop_price: Decimal | None = None
    limit_price: Decimal | None = None


@dataclass(frozen=True)
class Intent:
    step: str
    order_class: str | None = None
    time_in_force: str | None = None
    legs: tuple[Leg, ...] = ()
    client_order_id: str | None = None
    patch_stop_qty: int | None = None
    patch_stop_price: Decimal | None = None
    cancel_target: str | None = None
    block_new_entries: bool = False
    restores_protection: bool = False


def _oid(
    *,
    ticker: str,
    strategy: str,
    pivot: Decimal,
    session_date: date,
    action: str,
    leg: str,
    config: Mapping[str, Any],
) -> str:
    return client_order_id(
        ticker=ticker,
        strategy=strategy,
        pivot=pivot,
        session_date=session_date,
        action=action,
        leg=leg,
        config=config,
    )


def entry_intents(
    *,
    ticker: str,
    strategy: str,
    session_date: date,
    buy_stop: Decimal,
    limit: Decimal,
    stop_loss: Decimal,
    shares: int,
    oto_rejected: bool,
    config: Mapping[str, Any],
) -> tuple[Intent, ...]:
    buy = Leg("buy", "stop_limit", shares, stop_price=buy_stop, limit_price=limit)
    if oto_rejected:
        return (
            Intent(
                step="a\u2032",
                order_class=None,
                time_in_force="day",
                legs=(buy,),
                client_order_id=_oid(
                    ticker=ticker,
                    strategy=strategy,
                    pivot=buy_stop,
                    session_date=session_date,
                    action="entry",
                    leg="a_prime",
                    config=config,
                ),
            ),
        )
    stop = Leg("sell", "stop", shares, stop_price=stop_loss, limit_price=None)
    return (
        Intent(
            step="a",
            order_class="oto",
            time_in_force="day",
            legs=(buy, stop),
            client_order_id=_oid(
                ticker=ticker,
                strategy=strategy,
                pivot=buy_stop,
                session_date=session_date,
                action="entry",
                leg="a",
                config=config,
            ),
        ),
    )


def split_protection_intents(
    *,
    qty: int,
    stop_loss: Decimal,
    t1: Decimal,
    oco_failed: bool,
    ticker: str,
    strategy: str,
    session_date: date,
    pivot: Decimal,
    config: Mapping[str, Any],
) -> tuple[Intent, ...]:
    if qty < 2:
        return ()
    half = qty // 2
    patch = Intent(step="b", patch_stop_qty=qty - half)
    oco = Intent(
        step="b",
        order_class="oco",
        legs=(
            Leg("sell", "limit", half, limit_price=t1),
            Leg("sell", "stop", half, stop_price=stop_loss, limit_price=None),
        ),
        client_order_id=_oid(
            ticker=ticker,
            strategy=strategy,
            pivot=pivot,
            session_date=session_date,
            action="protect",
            leg="oco",
            config=config,
        ),
    )
    intents = [patch, oco]
    if oco_failed:
        intents.append(
            Intent(
                step="b",
                restores_protection=True,
                patch_stop_qty=qty,
                patch_stop_price=stop_loss,
            )
        )
    return tuple(intents)


def breakeven_intent(*, avg_fill: Decimal, qty: int, config: Mapping[str, Any]) -> Intent:
    return Intent(
        step="c",
        patch_stop_price=round_price(avg_fill, kind="breakeven", config=config),
        patch_stop_qty=qty,
    )


def raise_stop_intents(
    *, current_stop: Decimal, new_stop: Decimal, qty: int, config: Mapping[str, Any]
) -> tuple[Intent, ...]:
    del config
    if new_stop <= current_stop:
        return ()
    return (Intent(step="raise_stop", patch_stop_price=new_stop, patch_stop_qty=qty),)


def day3_sell_half_intents(
    *,
    qty: int,
    avg_fill: Decimal,
    stop_loss: Decimal,
    failed_after_cancel: bool,
    config: Mapping[str, Any],
) -> tuple[Intent, ...]:
    half = qty // 2
    intents = [
        Intent(step="day3", cancel_target="oco"),
        Intent(
            step="day3",
            time_in_force="day",
            legs=(Leg("sell", "market", half),),
        ),
        Intent(
            step="day3",
            patch_stop_price=round_price(avg_fill, kind="breakeven", config=config),
        ),
    ]
    if failed_after_cancel:
        intents.append(
            Intent(
                step="day3",
                restores_protection=True,
                patch_stop_qty=qty,
                patch_stop_price=stop_loss,
            )
        )
    return tuple(intents)


def exit_remainder_intents(
    *, qty: int, stop_loss: Decimal, failed_after_cancel: bool, config: Mapping[str, Any]
) -> tuple[Intent, ...]:
    del config
    intents = [
        Intent(step="exit", cancel_target="working_sells"),
        Intent(step="exit", legs=(Leg("sell", "market", qty),)),
    ]
    if failed_after_cancel:
        intents.append(
            Intent(
                step="exit",
                restores_protection=True,
                patch_stop_qty=qty,
                patch_stop_price=stop_loss,
            )
        )
    return tuple(intents)


def cancel_entry_intents(*, ticker: str, config: Mapping[str, Any]) -> tuple[Intent, ...]:
    del ticker, config
    return (Intent(step="cancel", cancel_target="unfilled_entry"),)


def halt_intents(*, config: Mapping[str, Any]) -> tuple[Intent, ...]:
    del config
    return (
        Intent(step="halt", block_new_entries=True, cancel_target="unfilled_entry"),
    )


def _floors(
    *,
    equity: Decimal,
    limit: Decimal,
    stop_loss: Decimal,
    risk_pct: Decimal,
    open_exposure: Decimal,
    buying_power: Decimal,
    config: Mapping[str, Any],
) -> int:
    per = limit - stop_loss
    if per <= 0 or limit <= 0:
        return 0
    risk_cfg = config["risk"]
    risk_dollars = equity * risk_pct / Decimal(100)
    position = equity * Decimal(str(risk_cfg["position_cap_pct"])) / Decimal(100)
    room = equity * Decimal(str(risk_cfg["exposure_cap_pct"])) / Decimal(100) - open_exposure

    def _floor(numer: Decimal, denom: Decimal) -> int:
        # Caller already rejected a non-positive per-share risk or limit.
        return int((numer / denom).to_integral_value(rounding=ROUND_FLOOR))

    return max(
        0,
        min(
            _floor(risk_dollars, per),
            _floor(position, limit),
            _floor(room, limit),
            _floor(buying_power, limit),
        ),
    )


@dataclass(frozen=True)
class Revalidation:
    ok: bool
    shares: int
    reason: str | None
    tag: str | None
    intent: Intent | None


def revalidate(**fields: Any) -> Revalidation:
    """§12.7. Shares may fall to the recomputed size. They never rise."""
    config = fields["config"]
    shares = min(
        int(fields["ticket_shares"]),
        _floors(
            equity=fields["equity"],
            limit=fields["limit"],
            stop_loss=fields["stop_loss"],
            risk_pct=fields["risk_pct"],
            open_exposure=fields["open_exposure"],
            buying_power=fields["buying_power"],
            config=config,
        ),
    )

    def reject(reason: str) -> Revalidation:
        return Revalidation(False, shares, reason, None, None)

    if not fields["is_paper"]:
        return reject("NOT PAPER")
    if fields["halted"]:
        return reject("HALTED")
    if fields["reconcile_mismatch"]:
        return reject("RECONCILE MISMATCH")
    if fields["expired"]:
        return reject("EXPIRED")
    if shares == 0:
        return reject("ZERO SHARES")
    if fields["submitted_entries"] >= int(config["allocation"]["max_new_entries"]):
        return reject("MAX NEW ENTRIES")
    per_sector = int(config["allocation"]["max_new_entries_per_sector"])
    if fields["submitted_in_sector"] >= per_sector:
        return reject("ONE PER SECTOR")
    sector_cap = int(config["allocation"]["max_positions_per_sector"])
    if fields["open_in_sector"] + fields["pending_in_sector"] >= sector_cap:
        return reject("SECTOR FULL")
    last = fields["last_trade"]
    if last >= fields["limit"]:
        return reject("GAPPED ABOVE LIMIT")
    if fields["has_position"]:
        return reject("EXISTING POSITION")
    if fields["has_working_entry"]:
        return reject("WORKING ENTRY")
    tag = "ABOVE TRIGGER" if last >= fields["buy_stop"] else None
    intents = entry_intents(
        ticker=fields["ticker"],
        strategy=fields["strategy"],
        session_date=fields["session_date"],
        buy_stop=fields["buy_stop"],
        limit=fields["limit"],
        stop_loss=fields["stop_loss"],
        shares=shares,
        oto_rejected=bool(fields["oto_rejected"]),
        config=config,
    )
    return Revalidation(True, shares, None, tag, intents[0])
