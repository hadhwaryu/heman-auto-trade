"""Alert simulation on daily bars (SPEC §18.1). Pure. Money is Decimal."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from scanner.core.risk import round_price, t1_after_fill, trade_result_r


@dataclass(frozen=True)
class Bar:
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class AlertPlan:
    ticker: str
    strategy: str
    buy_stop: Decimal
    limit: Decimal
    stop_loss: Decimal
    shares: int
    renewable: bool
    adr_pct: Decimal
    trail_ema: Decimal | None = None
    t2: Decimal | None = None
    sessions_to_earnings: int | None = None


@dataclass(frozen=True)
class SimFill:
    session: date
    kind: str
    qty: int
    price: Decimal
    price_haircut: Decimal


@dataclass(frozen=True)
class SimResult:
    filled: bool
    expired: bool
    entry_price: Decimal | None
    entry_price_haircut: Decimal | None
    entry_session: date | None
    fills: tuple[SimFill, ...]
    r_raw: Decimal | None
    r_haircut: Decimal | None
    reached_t1: bool
    reached_t2: bool
    exit_reason: str | None
    half_sold: bool


def plan_fill_price(kind: str, *, open: Decimal, level: Decimal) -> Decimal:
    if kind in ("entry", "t1"):
        return max(open, level)
    if kind == "stop":
        return min(open, level)
    if kind == "market":
        return open
    raise ValueError(f"unknown fill kind: {kind}")


def apply_haircut(price: Decimal, *, side: str, config: Mapping[str, Any]) -> Decimal:
    if not isinstance(price, Decimal):
        raise TypeError(f"price must be a Decimal, got {price!r}")
    bps = Decimal(str(config["journal"]["slippage_bps"]))
    frac = bps / Decimal(10000)
    if side == "buy":
        return price * (Decimal(1) + frac)
    if side == "sell":
        return price * (Decimal(1) - frac)
    raise ValueError(f"side must be buy or sell, got {side!r}")


def _haircut_for(kind: str, price: Decimal, config: Mapping[str, Any]) -> Decimal:
    if kind == "t1":
        return price
    side = "buy" if kind == "entry" else "sell"
    return apply_haircut(price, side=side, config=config)


def _exit_label(*, reached_t1: bool, half_via: str | None, final: str) -> str:
    if half_via == "t1" and final == "stop":
        return "t1_and_stop"
    if half_via == "t1" and final == "trail":
        return "t1_and_trail"
    if half_via == "day3" and final == "trail":
        return "day3_and_trail"
    if half_via == "day3" and final == "stop":
        return "day3_and_stop"
    return final


def simulate(
    plan: AlertPlan, bars: Sequence[Bar], *, config: Mapping[str, Any]
) -> SimResult:
    renew_max = int(config["execution"]["renew_max_sessions"])
    window = 1 if not plan.renewable else 1 + renew_max
    day3_n = int(config["positions"]["sell_half_close_number"])
    earn_n = int(config["positions"]["exit_before_earnings_sessions"])

    fills: list[SimFill] = []
    filled = False
    expired = False
    entry_price: Decimal | None = None
    entry_session: date | None = None
    qty = 0
    stop = plan.stop_loss
    t1_level: Decimal | None = None
    half_sold = False
    half_via: str | None = None
    pending_be = False
    pending: tuple[str, int] | None = None  # kind, qty at next open
    attempts = 0
    closes_after = 0
    reached_t1 = False
    reached_t2 = False
    exit_reason: str | None = None
    earn_left = plan.sessions_to_earnings

    def add_fill(session: date, kind: str, n: int, price: Decimal) -> None:
        fills.append(
            SimFill(
                session=session,
                kind=kind,
                qty=n,
                price=price,
                price_haircut=_haircut_for(kind, price, config),
            )
        )

    def close_out(reason: str) -> None:
        nonlocal qty, exit_reason
        qty = 0
        exit_reason = _exit_label(reached_t1=reached_t1, half_via=half_via, final=reason)

    for bar in bars:
        # Pending market exit at the open.
        if pending is not None and qty > 0:
            kind, n = pending
            pending = None
            px = plan_fill_price("market", open=bar.open, level=Decimal(0))
            sell_qty = min(n, qty)
            add_fill(bar.date, kind, sell_qty, px)
            qty -= sell_qty
            if kind == "day3":
                half_sold = True
                half_via = "day3"
                stop = round_price(entry_price, kind="breakeven", config=config)  # type: ignore[arg-type]
            if qty == 0:
                close_out(kind if kind != "day3" else "day3")
                break
            # After day3, same-bar stop possible at the new BE.
            if bar.low <= stop and qty > 0:
                sp = plan_fill_price("stop", open=bar.open, level=stop)
                add_fill(bar.date, "stop", qty, sp)
                close_out("stop")
                break

        if not filled:
            if attempts >= window:
                continue
            attempts += 1
            if bar.high >= plan.buy_stop:
                raw = plan_fill_price("entry", open=bar.open, level=plan.buy_stop)
                if raw <= plan.limit:
                    filled = True
                    entry_price = raw
                    entry_session = bar.date
                    qty = plan.shares
                    add_fill(bar.date, "entry", qty, raw)
                    r_real = raw - plan.stop_loss
                    t1_level = round_price(
                        t1_after_fill(avg_fill=raw, stop_loss=plan.stop_loss, config=config),
                        kind="t1",
                        config=config,
                    )
                    # Same-bar stop (worst case before T1).
                    if bar.low <= stop:
                        sp = plan_fill_price("stop", open=bar.open, level=stop)
                        add_fill(bar.date, "stop", qty, sp)
                        close_out("stop")
                        break
                    # Same-bar T1 after fill (§18.1; resting T1 in §12.3 / PDT note).
                    if (
                        not half_sold
                        and t1_level is not None
                        and plan.shares >= 2
                        and bar.high >= t1_level
                    ):
                        half = plan.shares // 2
                        px = plan_fill_price("t1", open=bar.open, level=t1_level)
                        add_fill(bar.date, "t1", half, px)
                        qty -= half
                        half_sold = True
                        half_via = "t1"
                        reached_t1 = True
                        pending_be = True
                        if qty <= 0:
                            close_out("t1")
                            break
                    if plan.t2 is not None and bar.high >= plan.t2:
                        reached_t2 = True
                    # Nightly management on the entry close (§13), but do not
                    # count this session toward day-3 (closes after entry only).
                    if pending is None and qty > 0:
                        if (
                            half_sold
                            and plan.trail_ema is not None
                            and bar.close < plan.trail_ema
                        ):
                            pending = ("trail", qty)
                        elif (
                            earn_left is not None
                            and earn_left <= earn_n
                            and entry_price is not None
                            and (not half_sold or stop < entry_price)
                        ):
                            pending = ("exit_earnings", qty)
                    continue
            if attempts >= window and not filled:
                expired = True
            continue

        if qty <= 0:
            break

        if pending_be:
            stop = round_price(entry_price, kind="breakeven", config=config)  # type: ignore[arg-type]
            pending_be = False

        # Stop before T1 (worst case same bar).
        if bar.low <= stop:
            sp = plan_fill_price("stop", open=bar.open, level=stop)
            add_fill(bar.date, "stop", qty, sp)
            close_out("stop")
            break

        if (
            not half_sold
            and t1_level is not None
            and plan.shares >= 2
            and bar.high >= t1_level
        ):
            half = plan.shares // 2
            px = plan_fill_price("t1", open=bar.open, level=t1_level)
            add_fill(bar.date, "t1", half, px)
            qty -= half
            half_sold = True
            half_via = "t1"
            reached_t1 = True
            pending_be = True

        if plan.t2 is not None and bar.high >= plan.t2:
            reached_t2 = True

        if qty <= 0:
            close_out("t1")
            break

        # Management on the close.
        closes_after += 1
        if earn_left is not None:
            earn_left = max(0, earn_left - 1)

        if pending is None and qty > 0:
            if half_sold and plan.trail_ema is not None and bar.close < plan.trail_ema:
                pending = ("trail", qty)
            elif (
                not half_sold
                and closes_after >= day3_n
                and bar.close > entry_price  # type: ignore[operator]
            ):
                pending = ("day3", plan.shares // 2)
            elif (
                earn_left is not None
                and earn_left <= earn_n
                and (not half_sold or stop < entry_price)  # type: ignore[operator]
            ):
                pending = ("exit_earnings", qty)

    if not filled and attempts >= window:
        expired = True

    r_raw: Decimal | None = None
    r_haircut: Decimal | None = None
    if filled and entry_price is not None:
        r_real = entry_price - plan.stop_loss
        entry_qty = plan.shares
        raw_entry_val = entry_price * Decimal(entry_qty)
        cut_entry_val = _haircut_for("entry", entry_price, config) * Decimal(entry_qty)
        raw_exit = Decimal(0)
        cut_exit = Decimal(0)
        for f in fills:
            if f.kind == "entry":
                continue
            raw_exit += f.price * Decimal(f.qty)
            cut_exit += f.price_haircut * Decimal(f.qty)
        # Only compute R when fully flat (all shares exited).
        sold = sum(f.qty for f in fills if f.kind != "entry")
        if sold == entry_qty and r_real != 0:
            r_raw = trade_result_r(
                entry_value=raw_entry_val,
                exit_value=raw_exit,
                entry_qty=entry_qty,
                r_real=r_real,
            )
            r_haircut = trade_result_r(
                entry_value=cut_entry_val,
                exit_value=cut_exit,
                entry_qty=entry_qty,
                r_real=r_real,
            )

    return SimResult(
        filled=filled,
        expired=expired and not filled,
        entry_price=entry_price,
        entry_price_haircut=(
            None if entry_price is None else _haircut_for("entry", entry_price, config)
        ),
        entry_session=entry_session,
        fills=tuple(fills),
        r_raw=r_raw,
        r_haircut=r_haircut,
        reached_t1=reached_t1,
        reached_t2=reached_t2,
        exit_reason=exit_reason,
        half_sold=half_sold,
    )
