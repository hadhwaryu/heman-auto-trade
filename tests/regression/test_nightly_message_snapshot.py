"""SPEC §16.1 nightly HTML message. The rendered mock is the snapshot file.

Trader approval: ``tests/regression/snapshots/t10_nightly_message.html`` is a
proposal. It is not locked until the trader approves the wording (PROGRESS).

Expected import (module does not exist yet):

    scanner.core.reporting.render.render_nightly
    scanner.core.reporting.render.assemble_messages
    scanner.core.reporting.render.NightlyView
    scanner.core.reporting.render.HeaderView
    scanner.core.reporting.render.EpFocus
    scanner.core.reporting.render.BreakoutFocus
    scanner.core.reporting.render.LongLine
    scanner.core.reporting.render.FormingLine
    scanner.core.reporting.render.FollowUp
    scanner.core.reporting.render.WatchLine
    scanner.core.reporting.render.MoverLine
    scanner.core.reporting.render.RenderedMessage

``render_nightly(view, *, config, hmac_secret) -> tuple[RenderedMessage, ...]``

Layout (this is what the snapshot was built from):
- Seven sections joined by a blank line (``\\n\\n``). No trailing newline.
- ``plain(d)`` = ``format(d, "f")`` with trailing zeros and a trailing dot stripped.
- ``price(d)`` = ``format(d, ".2f")``. ``one(d)`` = ``format(d, ".1f")``.
- Header lines, in order:
  ``<b>{date}</b> · Breadth {plain}% · {LEVEL}``
  ``uptrend {plain}% · BREADTH DISAGREE · QQQ {trend}``
  (drop `` · BREADTH DISAGREE`` when the flag is false; ratio None → ``uptrend n/a``)
  ``invested {plain}% · risk {plain}/{plain} · brake on|off``
  ``Act now: {names or "—"} · {n} position actions``
  ``{CODE n joined by " · "} · clusters {n} · top third {symbols or "—"}``
- Section titles:
  ``🎯 <b>FOCUS — Episodic Pivots</b>``
  ``🎯 <b>FOCUS — Breakouts</b>``
  ``⚡ <b>LONGS</b>``
  ``🧱 <b>FORMING</b>``
  ``🔁 <b>Follow-up</b>``
  ``<b>Watch only</b>`` then watch lines, ``<b>MOVERS</b>``, mover lines,
  ``SHADOW alert count tonight: {n}``
- EP table inside ``<pre>``, header exactly ``TKR TIER BUY STOP TARGET R:R``,
  row ``{ticker} {tier} {price buy} {price stop} {price t2} {one rr}``.
- Breakout table header exactly ``TKR TYPE T BUY STOP TGT R:R``,
  row ``{ticker} {type} {letter} {price buy} {price stop} {price t2} {one rr}``.
- Each logical pre line longer than ``telegram.table_max_width`` is sliced
  into chunks of that width. Every physical pre line is <= that width.
- EP detail: ``<b>{ticker}</b> · {strategy} · checks a/b · conf N``
  then What happened / Timeline / Volume check / News / Ticket.
  What happened:
  ``{price prior} → {price open} ({one gap}%) → {price close} ({one day}%), {location}``
  Volume: ``{one mult}× the 20-day average (rule {rule})``
  News: ``{news} · {source} · {age} · {sentiment}``
  Ticket: buy, limit, stop, shares, risk $, T1, T2, R:R, binding, expiry.
  Prices use ``price``; R:R uses ``one``.
- Breakout detail adds `` · LEADER {tag}`` after the strategy when leader is set,
  plus a ``Tightening:`` line. What happened is the supplied phrase.
- LONGS: ``{ticker} · {action} · {price level} · {reason}``
- FORMING: ``{ticker} · {strategy} · missing {a, b}``
- Follow-up: keep ``1 <= sessions_ago <= followup_sessions``, then the first
  ``followup_max``. Line ``{ticker} · {STATUS}``.
- Caps from config: focus_ep_max, focus_breakout_max, forming_max.
  Movers cap is the spec's 5 (no config key).
- Empty focus omits ``<pre>`` and keeps the heading. Other empty sections keep
  their heading. Watch/movers/shadow lines still render as above.
- Interpolated text is HTML-escaped (``<`` → ``&lt;``, ``&`` → ``&amp;``).
- parse_mode is HTML. Buttons sit on the first message only:
  focus rows ``✅ Approve`` / ``⏭ Skip`` / ``📈 Chart``;
  a long line with an approval id gets Approve and Skip.
  approve/skip callback ``{action}:{id}:{hmac_sha256(secret, id).hexdigest()[:16]}``.
  chart callback ``chart:{id}``. The secret never appears in the payload.
- ``assemble_messages(sections, *, limit)`` joins with ``\\n\\n``. Length <= limit
  stays one message. One over the limit keeps sections 1–4 and puts the rest
  in a second message whose text starts with ``More\\n`` and whose title is ``More``.
  ``render_nightly`` uses ``telegram.max_message_chars`` the same way.
  Length is Python ``len`` of the HTML text.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import date
from decimal import Decimal
from pathlib import Path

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
    WatchLine,
    assemble_messages,
    render_nightly,
)

CFG = load_config()
SECRET = "test-hmac-secret-for-t10"
SNAP = Path(__file__).resolve().parent / "snapshots" / "t10_nightly_message.html"
D = Decimal


def _expected() -> str:
    text = SNAP.read_text(encoding="utf-8")
    assert text.endswith("\n")
    return text[:-1]


def _mac(approval_id: str) -> str:
    digest = hmac.new(SECRET.encode(), approval_id.encode(), hashlib.sha256).hexdigest()
    return digest[:16]


def _mock() -> NightlyView:
    header = HeaderView(
        session_date=date(2026, 11, 20),
        breadth50=D("31"),
        level="HALF",
        uptrend_ratio=D("13"),
        breadth_disagree=True,
        index_trend="UP",
        invested_pct=D("40"),
        open_risk=D("250"),
        risk_budget=D("500"),
        brake_on=False,
        act_now=("QNEG", "QFAI"),
        position_action_count=2,
        strategy_counts=(("EP2", 1), ("BRK", 1)),
        sector_clusters=0,
        top_third_sectors=("XLK",),
    )
    ep = EpFocus(
        ticker="QNEG",
        tier="High",
        strategy="EP2",
        checks_passed=8,
        checks_total=8,
        confidence=80,
        prior_close=D("10"),
        open_price=D("11.20"),
        close=D("12.10"),
        gap_pct=D("12"),
        day_pct=D("21"),
        range_location="upper third",
        timeline="Day 2 of 15",
        volume_multiple=D("3"),
        volume_rule="2×",
        news="Firm lifts full year guidance after a very strong first quarter beat",
        news_source="Wire",
        news_age="2h",
        news_sentiment="positive",
        buy_stop=D("12.40"),
        limit=D("12.80"),
        stop_loss=D("11"),
        shares=100,
        risk_dollars=D("140"),
        t1=D("15.20"),
        t2=D("16"),
        reward_to_risk=D("2.5"),
        binding="risk",
        expiry=date(2026, 11, 21),
        approval_id="apr-qneg",
    )
    brk = BreakoutFocus(
        ticker="QBRK",
        type_code="BRK",
        tier_letter="H",
        strategy="BRK",
        leader="1M·3M",
        checks_passed=7,
        checks_total=7,
        confidence=74,
        what_happened="prior run 40% → base 18 sessions",
        timeline="Base day 14 · 6% deep · 1.5% below pivot",
        volume_multiple=D("0.6"),
        volume_rule="0.8×",
        tightening="4.0% vs 6.0% ADR",
        news="No fresh headline",
        news_source="—",
        news_age="—",
        news_sentiment="neutral",
        buy_stop=D("52.50"),
        limit=D("54"),
        stop_loss=D("47.50"),
        shares=80,
        risk_dollars=D("200"),
        t1=D("62.50"),
        t2=D("70"),
        reward_to_risk=D("3"),
        binding="risk",
        expiry=date(2026, 11, 21),
        approval_id="apr-qbrk",
    )
    return NightlyView(
        header=header,
        episodic=(ep,),
        breakouts=(brk,),
        longs=(
            LongLine(
                ticker="QFAI",
                action="raise stop",
                level=D("49.99"),
                reason="entry-day low above the stop",
                approval_id="apr-qfai-raise",
            ),
            LongLine(
                ticker="QHOT",
                action="sell half",
                level=D("50"),
                reason="third close above entry, T1 not hit",
                approval_id="apr-qhot-day3",
            ),
        ),
        forming=(FormingLine("QFRM", "BRK", ("contraction", "dry-up")),),
        followups=(
            FollowUp("QOLD", "TRIGGERED", 1),
            FollowUp("QWAIT", "WAITING", 2),
            FollowUp("QREN", "RENEWED", 3),
            FollowUp("QEXP", "EXPIRED", 4),
            FollowUp("QFAIL", "FAILED", 5),
        ),
        watch=(WatchLine("QWATCH", "NO ROOM"),),
        movers=(MoverLine("QMOV", "+8%"),),
        shadow_count=2,
    )


def _render(view: NightlyView | None = None) -> tuple[object, ...]:
    return render_nightly(view or _mock(), config=CFG, hmac_secret=SECRET)


def _pre_lines(text: str) -> list[str]:
    lines: list[str] = []
    rest = text
    while "<pre>" in rest:
        rest = rest.split("<pre>", 1)[1]
        body, rest = rest.split("</pre>", 1)
        lines.extend(line for line in body.splitlines() if line)
    return lines


def test_rendered_mock_matches_the_snapshot() -> None:
    # 12-word news is the §16.1 ceiling used in the mock.
    news = "Firm lifts full year guidance after a very strong first quarter beat"
    assert len(news.split()) == 12
    messages = _render()
    assert len(messages) == 1
    message = messages[0]
    assert message.parse_mode == "HTML"
    assert message.title is None
    assert message.text == _expected()
    assert len(message.text) <= int(CFG["telegram"]["max_message_chars"])
    assert "BREADTH DISAGREE" in message.text
    assert "Act now: QNEG, QFAI · 2 position actions" in message.text


def test_snapshot_pre_blocks_are_at_most_36_wide() -> None:
    width = int(CFG["telegram"]["table_max_width"])
    assert width == 36
    lines = _pre_lines(_expected())
    assert lines[0] == "TKR TIER BUY STOP TARGET R:R"
    assert lines[2] == "TKR TYPE T BUY STOP TGT R:R"
    assert all(len(line) <= width for line in lines)


def test_mock_buttons_use_the_approval_hmac_and_hide_the_secret() -> None:
    message = _render()[0]
    rows = message.reply_markup["inline_keyboard"]
    assert [button["text"] for button in rows[0]] == ["✅ Approve", "⏭ Skip", "📈 Chart"]
    assert [button["text"] for button in rows[1]] == ["✅ Approve", "⏭ Skip", "📈 Chart"]
    assert [button["text"] for button in rows[2]] == ["✅ Approve", "⏭ Skip"]
    assert [button["text"] for button in rows[3]] == ["✅ Approve", "⏭ Skip"]
    ids = ("apr-qneg", "apr-qbrk", "apr-qfai-raise", "apr-qhot-day3")
    for row, approval_id in zip(rows, ids, strict=True):
        mac = _mac(approval_id)
        assert row[0]["callback_data"] == f"approve:{approval_id}:{mac}"
        assert row[1]["callback_data"] == f"skip:{approval_id}:{mac}"
        if len(row) == 3:
            assert row[2]["callback_data"] == f"chart:{approval_id}"
        for button in row:
            assert len(button["callback_data"].encode()) <= 64
    blob = str(message.text) + str(message.reply_markup)
    assert SECRET not in blob


def test_overflow_keeps_sections_1_to_4_and_titles_the_rest_more() -> None:
    # The approved mock is 1,590 characters. A 5,000-character watch line pushes
    # the total past 4,096 while sections 1–4 stay as in the snapshot.
    assert len(_expected()) == 1590
    assert int(CFG["telegram"]["max_message_chars"]) == 4096
    view = _mock()
    padded = NightlyView(
        header=view.header,
        episodic=view.episodic,
        breakouts=view.breakouts,
        longs=view.longs,
        forming=view.forming,
        followups=view.followups,
        watch=(*view.watch, WatchLine("PAD", "W" * 5000)),
        movers=view.movers,
        shadow_count=view.shadow_count,
    )
    messages = _render(padded)
    assert len(messages) == 2
    head, _, _tail = _expected().partition("\n\n🧱 <b>FORMING</b>")
    assert messages[0].text == head
    assert len(messages[0].text) <= 4096
    assert messages[0].title is None
    assert messages[1].title == "More"
    assert messages[1].text.startswith("More\n")
    assert "🧱 <b>FORMING</b>" in messages[1].text
    assert "W" * 200 in messages[1].text
    assert "W" * 200 not in messages[0].text
    assert "🧱 <b>FORMING</b>" not in messages[0].text
    assert messages[0].reply_markup["inline_keyboard"]
    assert messages[1].reply_markup is None
    assert messages[0].parse_mode == "HTML"
    assert messages[1].parse_mode == "HTML"


def test_assemble_exactly_4096_characters_stays_one_message() -> None:
    # 6 separators of "\\n\\n" cost 12 characters. 4084 body characters remain.
    # 583 * 6 + 586 = 4084. 4084 + 12 = 4096.
    base, extra = divmod(4096 - 12, 7)
    assert base == 583 and extra == 3
    sections = ["A" * base for _ in range(6)]
    sections.append("G" * (base + extra))
    full = "\n\n".join(sections)
    assert len(full) == 4096
    got = assemble_messages(sections, limit=4096)
    assert len(got) == 1
    assert got[0].text == full
    assert got[0].title is None
    assert got[0].parse_mode == "HTML"


def test_assemble_4097_characters_moves_sections_5_to_7_under_more() -> None:
    base, extra = divmod(4096 - 12, 7)
    sections = ["A" * base for _ in range(6)]
    sections.append("G" * (base + extra) + "Z")
    full = "\n\n".join(sections)
    assert len(full) == 4097
    got = assemble_messages(sections, limit=4096)
    assert len(got) == 2
    assert got[0].text == "\n\n".join(sections[:4])
    assert got[1].text == "More\n" + "\n\n".join(sections[4:])
    assert got[1].title == "More"
    assert len(got[0].text) <= 4096
    assert "Z" in got[1].text
    assert "Z" not in got[0].text
