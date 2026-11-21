"""Preopen job: renewals, expiries at 09:25 ET, missed submissions (SPEC §3, §12.4–§12.5).

Expiry uses the broker clock (Alpaca ``/v2/clock``), not the runner wall clock.
"""

from __future__ import annotations

import json
import os
import random
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import requests

from scanner.adapters.alpaca_paper import AlpacaPaper
from scanner.adapters.http import RetryPolicy
from scanner.adapters.market_calendar import XnysCalendar
from scanner.adapters.system_clock import SystemClock
from scanner.app.config import load_config
from scanner.app.failure_notice import format_scan_failed
from scanner.app.run_keys import claim_run_key
from scanner.app.schedule_guard import should_run_job
from scanner.app.telegram_send import send_message
from scanner.core.execution import Approval, expire_if_due, renew_entry
from scanner.ports.calendar import Calendar
from scanner.ports.clock import Clock


class _Broker(Protocol):
    def clock(self) -> datetime: ...


@dataclass(frozen=True)
class BrokerClock:
    """Clock port backed by the broker's /v2/clock (SPEC §12.4 Done-when)."""

    broker: _Broker

    def now(self) -> datetime:
        return self.broker.clock()


@dataclass
class StoredApproval:
    approval_id: str
    state: str
    kind: str
    expires_at: datetime | None
    strategy: str = ""
    buy_stop: Decimal | None = None
    limit: Decimal | None = None
    stop_loss: Decimal | None = None
    renew_count: int = 0
    filled: bool = False
    # Optional same-cent levels proposed tonight for auto-renew (§12.5).
    proposed_buy_stop: Decimal | None = None
    proposed_limit: Decimal | None = None
    proposed_stop_loss: Decimal | None = None


@dataclass(frozen=True)
class PreopenResult:
    skipped_reason: str | None = None
    expired: int = 0
    renewed: int = 0
    notices: tuple[str, ...] = ()


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    stamp = datetime.fromisoformat(str(value))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC)


def load_approvals(path: Path) -> list[StoredApproval]:
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw if isinstance(raw, list) else raw.get("approvals", [])
    out: list[StoredApproval] = []
    for row in rows:
        out.append(
            StoredApproval(
                approval_id=str(row["approval_id"]),
                state=str(row["state"]),
                kind=str(row.get("kind") or "entry"),
                expires_at=_parse_ts(row.get("expires_at")),
                strategy=str(row.get("strategy") or ""),
                buy_stop=_dec(row.get("buy_stop")),
                limit=_dec(row.get("limit")),
                stop_loss=_dec(row.get("stop_loss")),
                renew_count=int(row.get("renew_count") or 0),
                filled=bool(row.get("filled", False)),
                proposed_buy_stop=_dec(row.get("proposed_buy_stop")),
                proposed_limit=_dec(row.get("proposed_limit")),
                proposed_stop_loss=_dec(row.get("proposed_stop_loss")),
            )
        )
    return out


def save_approvals(path: Path, approvals: Sequence[StoredApproval]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = []
    for item in approvals:
        row = asdict(item)
        if item.expires_at is not None:
            row["expires_at"] = item.expires_at.astimezone(UTC).isoformat()
        for key in (
            "buy_stop",
            "limit",
            "stop_loss",
            "proposed_buy_stop",
            "proposed_limit",
            "proposed_stop_loss",
        ):
            if row[key] is not None:
                row[key] = str(row[key])
        payload.append(row)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _to_core(item: StoredApproval) -> Approval:
    return Approval(
        approval_id=item.approval_id,
        state=item.state,
        expires_at=item.expires_at,
        kind=item.kind,
    )


def _with_state(item: StoredApproval, state: str, **over: Any) -> StoredApproval:
    return StoredApproval(
        approval_id=str(over.get("approval_id", item.approval_id)),
        state=state,
        kind=item.kind,
        expires_at=item.expires_at,
        strategy=item.strategy,
        buy_stop=item.buy_stop,
        limit=item.limit,
        stop_loss=item.stop_loss,
        renew_count=int(over.get("renew_count", item.renew_count)),
        filled=item.filled,
        proposed_buy_stop=item.proposed_buy_stop,
        proposed_limit=item.proposed_limit,
        proposed_stop_loss=item.proposed_stop_loss,
    )


def expire_stored_approvals(path: Path, clock: Clock) -> list[str]:
    approvals = load_approvals(path)
    notices: list[str] = []
    updated: list[StoredApproval] = []
    for item in approvals:
        core = expire_if_due(_to_core(item), clock)
        if core.state == "EXPIRED" and item.state != "EXPIRED":
            notices.append(f"⌛ EXPIRED {item.approval_id}")
            updated.append(_with_state(item, "EXPIRED"))
        else:
            updated.append(item)
    save_approvals(path, updated)
    return notices


def renew_stored_approvals(
    path: Path, config: Mapping[str, Any]
) -> tuple[list[StoredApproval], list[str]]:
    approvals = load_approvals(path)
    notices: list[str] = []
    updated: list[StoredApproval] = []
    for item in approvals:
        if (
            item.state != "APPROVED"
            or item.filled
            or item.buy_stop is None
            or item.limit is None
            or item.stop_loss is None
            or item.proposed_buy_stop is None
            or item.proposed_limit is None
            or item.proposed_stop_loss is None
        ):
            updated.append(item)
            continue
        decision = renew_entry(
            approval_id=item.approval_id,
            strategy=item.strategy,
            filled=item.filled,
            prior_renewals=item.renew_count,
            previous_buy_stop=item.buy_stop,
            previous_limit=item.limit,
            previous_stop_loss=item.stop_loss,
            buy_stop=item.proposed_buy_stop,
            limit=item.proposed_limit,
            stop_loss=item.proposed_stop_loss,
            config=config,
        )
        if decision.renewed:
            notices.append(f"♻️ RENEWED {item.approval_id} {decision.text}")
            updated.append(
                _with_state(
                    item,
                    decision.state,
                    approval_id=decision.approval_id,
                    renew_count=decision.renew_count,
                )
            )
        else:
            updated.append(item)
    save_approvals(path, updated)
    return updated, notices


def default_approvals_path(state_root: Path) -> Path:
    return state_root / "approvals" / "pending.json"


def run_preopen(
    *,
    state_root: Path,
    broker: _Broker,
    calendar: Calendar,
    config: Mapping[str, Any],
    now_utc: datetime,
    force: bool = False,
    approvals_path: Path | None = None,
) -> PreopenResult:
    zone = ZoneInfo(str(config["schedule"]["timezone"]))
    local_day = now_utc.astimezone(zone).date()

    if not force:
        if not calendar.is_session(local_day):
            return PreopenResult(skipped_reason="not_a_session")
        if not should_run_job(
            now_utc, job="preopen", calendar=calendar, config=config
        ):
            return PreopenResult(skipped_reason="outside_schedule_window")

    if not force and not claim_run_key(state_root, "preopen", local_day):
        # Preopen has two slots; allow a second claim under a slot suffix when forced
        # by schedule match. Use minute bucket so 08:30 and 09:00 both run once.
        slot_key = now_utc.astimezone(zone).strftime("%H%M")
        if not claim_run_key(state_root, f"preopen-{slot_key}", local_day):
            return PreopenResult(skipped_reason="duplicate_run_key")

    path = approvals_path or default_approvals_path(state_root)
    clock = BrokerClock(broker)
    expired_notices = expire_stored_approvals(path, clock)
    _, renew_notices = renew_stored_approvals(path, config)
    notices = tuple(expired_notices + renew_notices)
    return PreopenResult(
        expired=len(expired_notices),
        renewed=len(renew_notices),
        notices=notices,
    )


def main(argv: list[str] | None = None) -> int:
    del argv
    cfg = load_config()
    force = os.environ.get("PREOPEN_FORCE", "").lower() in {"1", "true", "yes"}
    key_id = os.environ.get("ALPACA_API_KEY_ID", "")
    secret = os.environ.get("ALPACA_API_SECRET_KEY", "")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get(
        "TELEGRAM_TEST_CHAT_ID", ""
    )
    if not key_id or not secret:
        print("missing Alpaca credentials", file=sys.stderr)
        return 1

    state_root = Path(os.environ.get("STATE_ROOT", "state"))
    timeout = float(cfg["data"]["http_timeout_seconds"])
    policy = RetryPolicy.from_config(cfg)
    session = requests.Session()
    broker = AlpacaPaper(
        session,
        key_id,
        secret,
        policy=policy,
        sleep=time.sleep,
        rng=random.Random(),  # noqa: S311 - retry jitter, not security
        timeout=timeout,
    )
    try:
        result = run_preopen(
            state_root=state_root,
            broker=broker,
            calendar=XnysCalendar(),
            config=cfg,
            now_utc=SystemClock().now(),
            force=force,
        )
    except Exception as exc:
        if token and chat_id:
            send_message(
                session,
                token=token,
                chat_id=chat_id,
                text=format_scan_failed("preopen", str(exc)),
                timeout=timeout,
            )
        raise

    if result.skipped_reason:
        print(f"preopen skipped: {result.skipped_reason}")
        return 0
    for notice in result.notices:
        print(notice)
        if token and chat_id:
            send_message(
                session,
                token=token,
                chat_id=chat_id,
                text=notice,
                timeout=timeout,
            )
    print(f"preopen done expired={result.expired} renewed={result.renewed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
