"""Nightly report JSON schema (SPEC §16.4)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

SCHEMA_VERSION = 1

_VALID_LEVELS = frozenset({"FULL", "HALF", "DEFENSIVE"})
_VALID_TRENDS = frozenset({"UP", "DOWN"})
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "date",
        "breadth50",
        "level",
        "uptrend_ratio",
        "index_trend",
        "sector_thirds",
        "open_risk",
        "risk_budget",
        "tickets",
        "forming",
        "movers",
        "positions",
        "actions",
        "shadow_counts",
    }
)


class ReportValidationError(Exception):
    """The nightly report document failed validation."""


def report_relpath(session_date: date) -> str:
    return f"reports/{session_date.isoformat()}.json"


def _money_str(value: Decimal) -> str:
    return format(value, "f")


def _dedupe_key(ticker: str, strategy: str, pivot: Decimal) -> tuple[str, str, Decimal]:
    return ticker, strategy, pivot


@dataclass(frozen=True)
class ReportTicket:
    ticker: str
    strategy: str
    pivot: Decimal
    tier: str
    checklist: tuple[tuple[str, bool], ...]
    confidence_total: Decimal
    confidence_parts: tuple[tuple[str, Decimal], ...]
    buy_stop: Decimal
    limit: Decimal
    stop_loss: Decimal
    t1: Decimal
    t2: Decimal
    reward_to_risk: Decimal
    catalyst: str
    headlines: tuple[tuple[str, str], ...]
    finnhub_actual: Decimal
    finnhub_estimate: Decimal
    finnhub_growth: Decimal | None

    def __post_init__(self) -> None:
        for name, value in (
            ("pivot", self.pivot),
            ("confidence_total", self.confidence_total),
            ("buy_stop", self.buy_stop),
            ("limit", self.limit),
            ("stop_loss", self.stop_loss),
            ("t1", self.t1),
            ("t2", self.t2),
            ("reward_to_risk", self.reward_to_risk),
            ("finnhub_actual", self.finnhub_actual),
            ("finnhub_estimate", self.finnhub_estimate),
        ):
            if not isinstance(value, Decimal):
                raise TypeError(f"{name} must be Decimal, got {value!r}")
        if self.finnhub_growth is not None and not isinstance(self.finnhub_growth, Decimal):
            raise TypeError(f"finnhub_growth must be Decimal or None, got {self.finnhub_growth!r}")
        for _, part in self.confidence_parts:
            if not isinstance(part, Decimal):
                raise TypeError("confidence_parts values must be Decimal")


@dataclass(frozen=True)
class ReportDraft:
    session_date: date
    breadth50: Decimal
    level: str
    uptrend_ratio: Decimal | None
    index_trend: str
    sector_top: tuple[str, ...]
    sector_middle: tuple[str, ...]
    sector_bottom: tuple[str, ...]
    open_risk: Decimal
    risk_budget: Decimal
    tickets: tuple[ReportTicket, ...]
    forming: tuple[tuple[str, str, tuple[str, ...]], ...]
    movers: tuple[tuple[str, Decimal], ...]
    positions: tuple[tuple[str, int, Decimal], ...]
    actions: tuple[tuple[str, str, str, Decimal | str], ...]
    shadow_tonight: int


def _ticket_doc(ticket: ReportTicket) -> dict[str, Any]:
    return {
        "ticker": ticket.ticker,
        "strategy": ticket.strategy,
        "pivot": _money_str(ticket.pivot),
        "tier": ticket.tier,
        "checklist": [{"name": name, "ok": ok} for name, ok in ticket.checklist],
        "confidence": {
            "total": _money_str(ticket.confidence_total),
            **{name: _money_str(val) for name, val in ticket.confidence_parts},
        },
        "levels": {
            "buy_stop": _money_str(ticket.buy_stop),
            "limit": _money_str(ticket.limit),
            "stop_loss": _money_str(ticket.stop_loss),
            "t1": _money_str(ticket.t1),
            "t2": _money_str(ticket.t2),
            "reward_to_risk": _money_str(ticket.reward_to_risk),
        },
        "catalyst": ticket.catalyst,
        "headlines": [{"text": text, "url": url} for text, url in ticket.headlines],
        "finnhub": {
            "actual": _money_str(ticket.finnhub_actual),
            "estimate": _money_str(ticket.finnhub_estimate),
            "growth": None if ticket.finnhub_growth is None else _money_str(ticket.finnhub_growth),
        },
    }


def build_nightly_report(draft: ReportDraft, *, is_session: bool) -> dict[str, Any] | None:
    if not is_session:
        return None

    seen: set[tuple[str, str, Decimal]] = set()
    ticket_docs: list[dict[str, Any]] = []
    for ticket in draft.tickets:
        key = _dedupe_key(ticket.ticker, ticket.strategy, ticket.pivot)
        if key in seen:
            continue
        seen.add(key)
        ticket_docs.append(_ticket_doc(ticket))

    return {
        "schema_version": SCHEMA_VERSION,
        "date": draft.session_date.isoformat(),
        "breadth50": _money_str(draft.breadth50),
        "level": draft.level,
        "uptrend_ratio": None if draft.uptrend_ratio is None else _money_str(draft.uptrend_ratio),
        "index_trend": draft.index_trend,
        "sector_thirds": {
            "top": list(draft.sector_top),
            "middle": list(draft.sector_middle),
            "bottom": list(draft.sector_bottom),
        },
        "open_risk": _money_str(draft.open_risk),
        "risk_budget": _money_str(draft.risk_budget),
        "tickets": ticket_docs,
        "forming": [
            {"ticker": t, "strategy": s, "missing": list(missing)}
            for t, s, missing in draft.forming
        ],
        "movers": [
            {"ticker": t, "change_pct": _money_str(pct)} for t, pct in draft.movers
        ],
        "positions": [
            {"ticker": t, "qty": qty, "stop": _money_str(stop)} for t, qty, stop in draft.positions
        ],
        "actions": [
            {
                "ticker": t,
                "rule": rule,
                "approval": approval,
                "level": level if isinstance(level, str) else _money_str(level),
            }
            for t, rule, approval, level in draft.actions
        ],
        "shadow_counts": {"tonight": draft.shadow_tonight},
    }


def dumps_nightly_report(doc: dict[str, Any]) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _require_money_str(value: object, field: str) -> None:
    if isinstance(value, float):
        raise ReportValidationError(f"{field}: float money")
    if not isinstance(value, str):
        raise ReportValidationError(f"{field}: expected money string")


def validate_nightly_report(doc: object) -> None:
    if not isinstance(doc, dict):
        raise ReportValidationError("document must be a mapping")

    extra = set(doc) - _TOP_LEVEL_KEYS
    if extra:
        raise ReportValidationError(f"unknown top-level keys: {sorted(extra)}")

    version = doc.get("schema_version")
    if version is None:
        raise ReportValidationError("missing schema_version")
    if not isinstance(version, int) or version != SCHEMA_VERSION:
        raise ReportValidationError("unsupported schema_version")

    date_s = doc.get("date")
    if not isinstance(date_s, str) or not _DATE_RE.match(date_s):
        raise ReportValidationError("invalid date")
    try:
        date.fromisoformat(date_s)
    except ValueError as exc:
        raise ReportValidationError("invalid date") from exc

    level = doc.get("level")
    if level not in _VALID_LEVELS:
        raise ReportValidationError("invalid level")

    trend = doc.get("index_trend")
    if trend not in _VALID_TRENDS:
        raise ReportValidationError("invalid index_trend")

    for field in ("breadth50", "open_risk", "risk_budget"):
        _require_money_str(doc.get(field), field)

    uptrend = doc.get("uptrend_ratio")
    if uptrend is not None:
        _require_money_str(uptrend, "uptrend_ratio")

    for name in ("tickets", "forming", "movers", "positions", "actions"):
        if not isinstance(doc.get(name), list):
            raise ReportValidationError(f"{name} must be a list")

    sector = doc.get("sector_thirds")
    if not isinstance(sector, dict):
        raise ReportValidationError("sector_thirds must be a mapping")
    for key in ("top", "middle", "bottom"):
        if not isinstance(sector.get(key), list):
            raise ReportValidationError(f"sector_thirds.{key} must be a list")

    shadow = doc.get("shadow_counts")
    if not isinstance(shadow, dict):
        raise ReportValidationError("shadow_counts must be a mapping")
    tonight = shadow.get("tonight")
    if not isinstance(tonight, int) or tonight < 0:
        raise ReportValidationError("shadow_counts.tonight must be a non-negative int")

    seen: set[tuple[str, str, str]] = set()
    for ticket in doc["tickets"]:
        if not isinstance(ticket, dict):
            raise ReportValidationError("ticket must be a mapping")
        pivot = ticket.get("pivot")
        _require_money_str(pivot, "ticket.pivot")
        dedupe = (str(ticket.get("ticker")), str(ticket.get("strategy")), str(pivot))
        if dedupe in seen:
            raise ReportValidationError("duplicate ticket dedupe key")
        seen.add(dedupe)
        levels = ticket.get("levels")
        if isinstance(levels, dict):
            for lv in levels.values():
                if isinstance(lv, float):
                    raise ReportValidationError("float money in levels")
