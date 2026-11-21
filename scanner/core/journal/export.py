"""TradingView watchlist and weekly CSV export (SPEC §15, §18.4, §27). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def tradingview_watchlist(
    *,
    focus: Sequence[str],
    forming: Sequence[str],
    longs: Sequence[str],
    movers: Sequence[str],
    leaders: Sequence[tuple[str, int]],
    config: Mapping[str, Any],
) -> str:
    min_rs = int(config["weekly_export"]["leaders_min_rs_rank"])
    leader_names = [t for t, rs in leaders if rs >= min_rs]
    sections = [
        ("FOCUS", list(focus)),
        ("FORMING", list(forming)),
        ("LONGS", list(longs)),
        ("MOVERS", list(movers)),
        ("LEADERS", leader_names),
    ]
    blocks: list[str] = []
    for title, tickers in sections:
        lines = [f"### {title}", *tickers]
        blocks.append("\n".join(lines))
    return "\n".join(blocks) + "\n"


def _csv_escape(value: object) -> str:
    text = "" if value is None else str(value)
    if any(ch in text for ch in (",", '"', "\n", "\r")):
        return '"' + text.replace('"', '""') + '"'
    return text


def _csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> str:
    lines = [",".join(columns)]
    for row in rows:
        lines.append(",".join(_csv_escape(row.get(col)) for col in columns))
    return "\n".join(lines) + "\n"


def events_csv(events: Sequence[Mapping[str, Any]]) -> str:
    cols = ("event_id", "ts", "actor", "type", "ticker", "strategy", "approval_id")
    return _csv(cols, events)


def trades_csv(trades: Sequence[Mapping[str, Any]]) -> str:
    cols = (
        "ticker",
        "strategy",
        "entry_session",
        "exit_session",
        "r_raw",
        "r_haircut",
        "exit_reason",
    )
    return _csv(cols, trades)
