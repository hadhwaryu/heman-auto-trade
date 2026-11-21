"""SPEC §16.1 boundaries that are not the approved mock: caps, width, escape.

Same view types as ``tests/regression/test_nightly_message_snapshot.py``.
"""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal

from scanner.app.config import load_config
from scanner.core.reporting.render import (
    BreakoutFocus,
    EpFocus,
    FollowUp,
    FormingLine,
    HeaderView,
    LongLine,
    MoverLine,
    NightlyView,
    render_nightly,
)

CFG = load_config()
SECRET = "test-hmac-secret-for-t10"
D = Decimal


def _header(**overrides: object) -> HeaderView:
    fields: dict[str, object] = {
        "session_date": date(2026, 11, 20),
        "breadth50": D("31"),
        "level": "HALF",
        "uptrend_ratio": D("13"),
        "breadth_disagree": False,
        "index_trend": "DOWN",
        "invested_pct": D("0"),
        "open_risk": D("0"),
        "risk_budget": D("1"),
        "brake_on": True,
        "act_now": (),
        "position_action_count": 0,
        "strategy_counts": (),
        "sector_clusters": 0,
        "top_third_sectors": (),
    }
    fields.update(overrides)
    return HeaderView(**fields)  # type: ignore[arg-type]


def _ep(ticker: str, **overrides: object) -> EpFocus:
    fields: dict[str, object] = {
        "ticker": ticker,
        "tier": "High",
        "strategy": "EP2",
        "checks_passed": 8,
        "checks_total": 8,
        "confidence": 80,
        "prior_close": D("10"),
        "open_price": D("11.20"),
        "close": D("12.10"),
        "gap_pct": D("12"),
        "day_pct": D("21"),
        "range_location": "upper third",
        "timeline": "Day 2 of 15",
        "volume_multiple": D("3"),
        "volume_rule": "2×",
        "news": "Firm lifts full year guidance after a very strong first quarter beat",
        "news_source": "Wire",
        "news_age": "2h",
        "news_sentiment": "positive",
        "buy_stop": D("12.40"),
        "limit": D("12.80"),
        "stop_loss": D("11"),
        "shares": 100,
        "risk_dollars": D("140"),
        "t1": D("15.20"),
        "t2": D("16"),
        "reward_to_risk": D("2.5"),
        "binding": "risk",
        "expiry": date(2026, 11, 21),
        "approval_id": f"apr-{ticker}",
    }
    fields.update(overrides)
    return EpFocus(**fields)  # type: ignore[arg-type]


def _brk(ticker: str, **overrides: object) -> BreakoutFocus:
    fields: dict[str, object] = {
        "ticker": ticker,
        "type_code": "BRK",
        "tier_letter": "H",
        "strategy": "BRK",
        "leader": None,
        "checks_passed": 7,
        "checks_total": 7,
        "confidence": 70,
        "what_happened": "prior run",
        "timeline": "Base day 14",
        "volume_multiple": D("1"),
        "volume_rule": "1×",
        "tightening": "tight",
        "news": "No fresh headline",
        "news_source": "Wire",
        "news_age": "1h",
        "news_sentiment": "neutral",
        "buy_stop": D("10"),
        "limit": D("11"),
        "stop_loss": D("9"),
        "shares": 10,
        "risk_dollars": D("10"),
        "t1": D("12"),
        "t2": D("13"),
        "reward_to_risk": D("2"),
        "binding": "risk",
        "expiry": date(2026, 11, 21),
        "approval_id": f"apr-{ticker}",
    }
    fields.update(overrides)
    return BreakoutFocus(**fields)  # type: ignore[arg-type]


def _view(**overrides: object) -> NightlyView:
    fields: dict[str, object] = {
        "header": _header(),
        "episodic": (),
        "breakouts": (),
        "longs": (),
        "forming": (),
        "followups": (),
        "watch": (),
        "movers": (),
        "shadow_count": 0,
    }
    fields.update(overrides)
    return NightlyView(**fields)  # type: ignore[arg-type]


def _text(view: NightlyView, config: dict | None = None) -> str:
    messages = render_nightly(view, config=config or CFG, hmac_secret=SECRET)
    assert len(messages) == 1
    return messages[0].text


def _pre_lines(text: str) -> list[str]:
    lines: list[str] = []
    rest = text
    while "<pre>" in rest:
        rest = rest.split("<pre>", 1)[1]
        body, rest = rest.split("</pre>", 1)
        lines.extend(line for line in body.splitlines() if line)
    return lines


def test_empty_sections_keep_their_headings() -> None:
    text = _text(_view())
    for heading in (
        "🎯 <b>FOCUS — Episodic Pivots</b>",
        "🎯 <b>FOCUS — Breakouts</b>",
        "⚡ <b>LONGS</b>",
        "🧱 <b>FORMING</b>",
        "🔁 <b>Follow-up</b>",
        "<b>Watch only</b>",
        "<b>MOVERS</b>",
        "SHADOW alert count tonight: 0",
        "Act now: — · 0 position actions",
        "clusters 0 · top third —",
        "brake on",
        "QQQ DOWN",
    ):
        assert heading in text
    assert "<pre>" not in text
    assert "BREADTH DISAGREE" not in text


def test_uptrend_missing_renders_n_a() -> None:
    text = _text(_view(header=_header(uptrend_ratio=None, breadth_disagree=True)))
    assert "uptrend n/a · BREADTH DISAGREE · QQQ DOWN" in text


def test_focus_caps_come_from_config() -> None:
    eps = tuple(_ep(f"QEP{i}") for i in range(1, 5))
    text = _text(_view(episodic=eps))
    assert "QEP1" in text and "QEP2" in text and "QEP3" in text
    assert "QEP4" not in text
    cfg = copy.deepcopy(CFG)
    cfg["telegram"]["focus_ep_max"] = 1
    capped = _text(_view(episodic=eps), cfg)
    assert "QEP1" in capped
    assert "QEP2" not in capped


def test_breakout_cap_and_leader_tag() -> None:
    rows = tuple(_brk(f"QBK{i}") for i in range(1, 6))
    text = _text(_view(breakouts=rows))
    assert "QBK4" in text
    assert "QBK5" not in text
    assert "LEADER" not in text
    led = _text(
        _view(
            breakouts=(
                _brk(
                    "QVCP",
                    type_code="VCP",
                    leader="1M·3M",
                    timeline="Base day 20 · contractions 8%, 5%, 3%",
                ),
            )
        )
    )
    assert "LEADER 1M·3M" in led
    assert "contractions 8%, 5%, 3%" in led


def test_forming_followup_and_mover_caps() -> None:
    forming = tuple(FormingLine(f"QF{i}", "BRK", ("contraction",)) for i in range(6))
    text = _text(_view(forming=forming))
    assert "QF4" in text
    assert "QF5" not in text
    followups = tuple(FollowUp(f"QU{i}", "WAITING", 1) for i in range(6))
    followed = _text(_view(followups=(*followups, FollowUp("QOLD6", "TRIGGERED", 6))))
    assert "QU4" in followed
    assert "QU5" not in followed
    assert "QOLD6" not in followed
    kept = _text(_view(followups=(FollowUp("QEDGE", "EXPIRED", 5),)))
    assert "QEDGE · EXPIRED" in kept
    movers = tuple(MoverLine(f"QM{i}", "+1%") for i in range(6))
    moved = _text(_view(movers=movers))
    assert "QM4" in moved
    assert "QM5" not in moved


def test_pre_line_of_36_stays_intact_and_37_wraps() -> None:
    # "QNEGXXXXX High 12.40 11.00 16.00 2.5" is 36 characters.
    # One more X makes 37, which must wrap so no physical line exceeds 36.
    wide = _ep("QNEGXXXXX")
    lines = _pre_lines(_text(_view(episodic=(wide,))))
    assert "QNEGXXXXX High 12.40 11.00 16.00 2.5" in lines
    wider = _ep("QNEGXXXXXX")
    wrapped = _pre_lines(_text(_view(episodic=(wider,))))
    assert all(len(line) <= 36 for line in wrapped)
    assert "QNEGXXXXXX" in "".join(wrapped)


def test_table_width_comes_from_config() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["telegram"]["table_max_width"] = 10
    lines = _pre_lines(_text(_view(episodic=(_ep("QNEG"),)), cfg))
    assert lines
    assert all(len(line) <= 10 for line in lines)
    assert "QNEG" in "".join(lines)


def test_news_source_is_html_escaped() -> None:
    text = _text(_view(episodic=(_ep("QNEG", news_source="a<b&c"),)))
    assert "a&lt;b&amp;c" in text
    assert "a<b" not in text


def test_long_without_an_approval_id_has_no_button_row() -> None:
    view = _view(
        longs=(LongLine("QFAI", "raise stop", D("49.99"), "entry-day low above the stop", None),)
    )
    messages = render_nightly(view, config=CFG, hmac_secret=SECRET)
    assert messages[0].reply_markup is None
    assert "QFAI · raise stop · 49.99 · entry-day low above the stop" in messages[0].text
