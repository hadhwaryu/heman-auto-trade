"""Nightly Telegram HTML rendering (SPEC §16.1)."""

from __future__ import annotations

import hashlib
import hmac
import html
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

CALLBACK_HMAC_HEX_LEN = 16

MOVERS_MAX = 5


@dataclass(frozen=True)
class HeaderView:
    session_date: date
    breadth50: Decimal
    level: str
    uptrend_ratio: Decimal | None
    breadth_disagree: bool
    index_trend: str
    invested_pct: Decimal
    open_risk: Decimal
    risk_budget: Decimal
    brake_on: bool
    act_now: tuple[str, ...]
    position_action_count: int
    strategy_counts: tuple[tuple[str, int], ...]
    sector_clusters: int
    top_third_sectors: tuple[str, ...]


@dataclass(frozen=True)
class EpFocus:
    ticker: str
    tier: str
    strategy: str
    checks_passed: int
    checks_total: int
    confidence: int
    prior_close: Decimal
    open_price: Decimal
    close: Decimal
    gap_pct: Decimal
    day_pct: Decimal
    range_location: str
    timeline: str
    volume_multiple: Decimal
    volume_rule: str
    news: str
    news_source: str
    news_age: str
    news_sentiment: str
    buy_stop: Decimal
    limit: Decimal
    stop_loss: Decimal
    shares: int
    risk_dollars: Decimal
    t1: Decimal
    t2: Decimal
    reward_to_risk: Decimal
    binding: str
    expiry: date
    approval_id: str


@dataclass(frozen=True)
class BreakoutFocus:
    ticker: str
    type_code: str
    tier_letter: str
    strategy: str
    leader: str | None
    checks_passed: int
    checks_total: int
    confidence: int
    what_happened: str
    timeline: str
    volume_multiple: Decimal
    volume_rule: str
    tightening: str
    news: str
    news_source: str
    news_age: str
    news_sentiment: str
    buy_stop: Decimal
    limit: Decimal
    stop_loss: Decimal
    shares: int
    risk_dollars: Decimal
    t1: Decimal
    t2: Decimal
    reward_to_risk: Decimal
    binding: str
    expiry: date
    approval_id: str


@dataclass(frozen=True)
class LongLine:
    ticker: str
    action: str
    level: Decimal
    reason: str
    approval_id: str | None


@dataclass(frozen=True)
class FormingLine:
    ticker: str
    strategy: str
    missing: tuple[str, ...]


@dataclass(frozen=True)
class FollowUp:
    ticker: str
    status: str
    sessions_ago: int


@dataclass(frozen=True)
class WatchLine:
    ticker: str
    reason: str


@dataclass(frozen=True)
class MoverLine:
    ticker: str
    change: str


@dataclass(frozen=True)
class NightlyView:
    header: HeaderView
    episodic: tuple[EpFocus, ...]
    breakouts: tuple[BreakoutFocus, ...]
    longs: tuple[LongLine, ...]
    forming: tuple[FormingLine, ...]
    followups: tuple[FollowUp, ...]
    watch: tuple[WatchLine, ...]
    movers: tuple[MoverLine, ...]
    shadow_count: int


@dataclass(frozen=True)
class RenderedMessage:
    text: str
    parse_mode: str
    reply_markup: dict[str, Any] | None
    title: str | None


def _plain(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _price(value: Decimal) -> str:
    return format(value, ".2f")


def _one(value: Decimal) -> str:
    return format(value, ".1f")


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def _wrap_pre_lines(lines: list[str], width: int) -> list[str]:
    out: list[str] = []
    for line in lines:
        if len(line) <= width:
            out.append(line)
            continue
        start = 0
        while start < len(line):
            out.append(line[start : start + width])
            start += width
    return out


def _pre_block(lines: list[str], width: int) -> str:
    if not lines:
        return ""
    body = "\n".join(_wrap_pre_lines(lines, width))
    return f"<pre>\n{body}\n</pre>"


def _callback_mac(secret: str, approval_id: str) -> str:
    digest = hmac.new(secret.encode(), approval_id.encode(), hashlib.sha256).hexdigest()
    return digest[:CALLBACK_HMAC_HEX_LEN]


def _focus_buttons(approval_id: str, *, secret: str, with_chart: bool) -> list[dict[str, str]]:
    mac = _callback_mac(secret, approval_id)
    row = [
        {"text": "✅ Approve", "callback_data": f"approve:{approval_id}:{mac}"},
        {"text": "⏭ Skip", "callback_data": f"skip:{approval_id}:{mac}"},
    ]
    if with_chart:
        row.append({"text": "📈 Chart", "callback_data": f"chart:{approval_id}"})
    return row


def _header_section(header: HeaderView) -> str:
    d = header.session_date.isoformat()
    lines = [
        f"<b>{d}</b> · Breadth {_plain(header.breadth50)}% · {header.level}",
    ]
    if header.uptrend_ratio is None:
        ur_line = "uptrend n/a"
    else:
        ur_line = f"uptrend {_plain(header.uptrend_ratio)}%"
    if header.breadth_disagree:
        ur_line += " · BREADTH DISAGREE"
    ur_line += f" · QQQ {header.index_trend}"
    lines.append(ur_line)
    brake = "brake on" if header.brake_on else "brake off"
    lines.append(
        f"invested {_plain(header.invested_pct)}% · risk {_plain(header.open_risk)}"
        f"/{_plain(header.risk_budget)} · {brake}"
    )
    act = ", ".join(header.act_now) if header.act_now else "—"
    lines.append(
        f"Act now: {act} · {header.position_action_count} position actions"
    )
    parts = [f"{code} {count}" for code, count in header.strategy_counts]
    clusters = f"clusters {header.sector_clusters}"
    tops = " ".join(header.top_third_sectors) if header.top_third_sectors else "—"
    lines.append(f"{' · '.join(parts)} · {clusters} · top third {tops}")
    return "\n".join(lines)


def _ep_ticket_line(ep: EpFocus) -> str:
    return (
        f"Ticket: buy {_price(ep.buy_stop)} limit {_price(ep.limit)} stop {_price(ep.stop_loss)} "
        f"shares {ep.shares} risk ${_price(ep.risk_dollars)} T1 {_price(ep.t1)} T2 {_price(ep.t2)} "
        f"R:R {_one(ep.reward_to_risk)} binding {ep.binding} expiry {ep.expiry.isoformat()}"
    )


def _ep_section(eps: tuple[EpFocus, ...], width: int) -> str:
    lines = ["🎯 <b>FOCUS — Episodic Pivots</b>"]
    if eps:
        table_lines = ["TKR TIER BUY STOP TARGET R:R"]
        detail_lines: list[str] = []
        for ep in eps:
            table_lines.append(
                f"{ep.ticker} {ep.tier} {_price(ep.buy_stop)} {_price(ep.stop_loss)} "
                f"{_price(ep.t2)} {_one(ep.reward_to_risk)}"
            )
            detail_lines.append(
                f"<b>{_esc(ep.ticker)}</b> · {ep.strategy} · "
                f"checks {ep.checks_passed}/{ep.checks_total} · conf {ep.confidence}"
            )
            detail_lines.append(
                "What happened: "
                f"{_price(ep.prior_close)} → {_price(ep.open_price)} ({_one(ep.gap_pct)}%) → "
                f"{_price(ep.close)} ({_one(ep.day_pct)}%), {ep.range_location}"
            )
            detail_lines.append(f"Timeline: {ep.timeline}")
            detail_lines.append(
                "Volume check: "
                f"{_one(ep.volume_multiple)}× the 20-day average (rule {ep.volume_rule})"
            )
            detail_lines.append(
                "News: "
                f"{_esc(ep.news)} · {_esc(ep.news_source)} · "
                f"{_esc(ep.news_age)} · {_esc(ep.news_sentiment)}"
            )
            detail_lines.append(_ep_ticket_line(ep))
        lines.append(_pre_block(table_lines, width))
        lines.extend(detail_lines)
    return "\n".join(lines)


def _brk_section(brks: tuple[BreakoutFocus, ...], width: int) -> str:
    lines = ["🎯 <b>FOCUS — Breakouts</b>"]
    if brks:
        table_lines = ["TKR TYPE T BUY STOP TGT R:R"]
        detail_lines: list[str] = []
        for brk in brks:
            table_lines.append(
                f"{brk.ticker} {brk.type_code} {brk.tier_letter} {_price(brk.buy_stop)} "
                f"{_price(brk.stop_loss)} {_price(brk.t2)} {_one(brk.reward_to_risk)}"
            )
            leader = f" · LEADER {brk.leader}" if brk.leader else ""
            detail_lines.append(
                f"<b>{_esc(brk.ticker)}</b> · {brk.strategy}{leader} · checks "
                f"{brk.checks_passed}/{brk.checks_total} · conf {brk.confidence}"
            )
            detail_lines.append(f"What happened: {brk.what_happened}")
            detail_lines.append(f"Timeline: {brk.timeline}")
            detail_lines.append(
                "Volume check: "
                f"{_one(brk.volume_multiple)}× the 20-day average (rule {brk.volume_rule})"
            )
            detail_lines.append(f"Tightening: {brk.tightening}")
            detail_lines.append(
                "News: "
                f"{_esc(brk.news)} · {_esc(brk.news_source)} · {_esc(brk.news_age)} · "
                f"{_esc(brk.news_sentiment)}"
            )
            ticket = (
                f"Ticket: buy {_price(brk.buy_stop)} limit {_price(brk.limit)} "
                f"stop {_price(brk.stop_loss)} shares {brk.shares} risk "
                f"${_price(brk.risk_dollars)} T1 {_price(brk.t1)} T2 {_price(brk.t2)} "
                f"R:R {_one(brk.reward_to_risk)} binding {brk.binding} "
                f"expiry {brk.expiry.isoformat()}"
            )
            detail_lines.append(ticket)
        lines.append(_pre_block(table_lines, width))
        lines.extend(detail_lines)
    return "\n".join(lines)


def _longs_section(longs: tuple[LongLine, ...]) -> str:
    lines = ["⚡ <b>LONGS</b>"]
    for item in longs:
        lines.append(
            f"{item.ticker} · {item.action} · {_price(item.level)} · {item.reason}"
        )
    return "\n".join(lines)


def _forming_section(forming: tuple[FormingLine, ...]) -> str:
    lines = ["🧱 <b>FORMING</b>"]
    for item in forming:
        missing = ", ".join(item.missing)
        lines.append(f"{item.ticker} · {item.strategy} · missing {missing}")
    return "\n".join(lines)


def _followup_section(followups: tuple[FollowUp, ...], config: dict[str, Any]) -> str:
    max_sessions = int(config["telegram"]["followup_sessions"])
    max_rows = int(config["telegram"]["followup_max"])
    lines = ["🔁 <b>Follow-up</b>"]
    kept = [
        fu
        for fu in followups
        if 1 <= fu.sessions_ago <= max_sessions
    ][:max_rows]
    for item in kept:
        lines.append(f"{item.ticker} · {item.status}")
    return "\n".join(lines)


def _tail_section(
    watch: tuple[WatchLine, ...],
    movers: tuple[MoverLine, ...],
    shadow_count: int,
) -> str:
    lines = ["<b>Watch only</b>"]
    for watch_item in watch:
        lines.append(f"{watch_item.ticker} · {watch_item.reason}")
    lines.append("<b>MOVERS</b>")
    for mover in movers[:MOVERS_MAX]:
        lines.append(f"{mover.ticker} · {mover.change}")
    lines.append(f"SHADOW alert count tonight: {shadow_count}")
    return "\n".join(lines)


def assemble_messages(
    sections: list[str], *, limit: int
) -> tuple[RenderedMessage, ...]:
    full = "\n\n".join(sections)
    if len(full) <= limit:
        return (
            RenderedMessage(text=full, parse_mode="HTML", reply_markup=None, title=None),
        )
    head = "\n\n".join(sections[:4])
    tail = "More\n" + "\n\n".join(sections[4:])
    return (
        RenderedMessage(text=head, parse_mode="HTML", reply_markup=None, title=None),
        RenderedMessage(text=tail, parse_mode="HTML", reply_markup=None, title="More"),
    )


def render_nightly(
    view: NightlyView,
    *,
    config: dict[str, Any],
    hmac_secret: str,
) -> tuple[RenderedMessage, ...]:
    tg = config["telegram"]
    width = int(tg["table_max_width"])
    limit = int(tg["max_message_chars"])
    ep_max = int(tg["focus_ep_max"])
    brk_max = int(tg["focus_breakout_max"])
    form_max = int(tg["forming_max"])

    sections = [
        _header_section(view.header),
        _ep_section(view.episodic[:ep_max], width),
        _brk_section(view.breakouts[:brk_max], width),
        _longs_section(view.longs),
        _forming_section(view.forming[:form_max]),
        _followup_section(view.followups, config),
        _tail_section(view.watch, view.movers, view.shadow_count),
    ]

    messages = list(assemble_messages(sections, limit=limit))

    keyboard: list[list[dict[str, str]]] = []
    for ep in view.episodic[:ep_max]:
        keyboard.append(_focus_buttons(ep.approval_id, secret=hmac_secret, with_chart=True))
    for brk in view.breakouts[:brk_max]:
        keyboard.append(_focus_buttons(brk.approval_id, secret=hmac_secret, with_chart=True))
    for line in view.longs:
        if line.approval_id:
            keyboard.append(_focus_buttons(line.approval_id, secret=hmac_secret, with_chart=False))

    if keyboard:
        first = messages[0]
        messages[0] = RenderedMessage(
            text=first.text,
            parse_mode=first.parse_mode,
            reply_markup={"inline_keyboard": keyboard},
            title=first.title,
        )

    return tuple(messages)
