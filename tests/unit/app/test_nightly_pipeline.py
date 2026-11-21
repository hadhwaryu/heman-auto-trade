"""SPEC §3, §16.1, §16.4 and feature R1/R2/R7: persist and post a built nightly view.

Intended API (no production module yet):

    from scanner.app.nightly_pipeline import publish_nightly

    publish_nightly(
        *,
        worktree_root: Path,
        view: NightlyView,
        draft: ReportDraft,
        messages: tuple[RenderedMessage, ...],
        is_session: bool,
        poster: Callable[[tuple[RenderedMessage, ...]], int],
    ) -> NightlyResult

``worktree_root`` is the ``state`` branch worktree root. The report is
``worktree_root / report_relpath(session_date)`` i.e. ``reports/YYYY-MM-DD.json``
at that root (Worker dead-man, SPEC §16.4). It is not ``state/reports/``.

On a session day the helper writes that file from ``draft`` (deduped by
ticker + strategy + pivot) **before** calling ``poster``, then returns
``NightlyResult(posted=True)`` when ``poster`` returns 0.

``poster`` is ``post_nightly`` bound to a session, or a test double. It receives
the ``RenderedMessage`` tuple. HTML means ``parse_mode == "HTML"`` on those
messages and on the Telegram ``sendMessage`` body.

Holiday / non-session (``is_session=False``): do not call ``poster``, write no
report file, return ``NightlyResult(posted=False, skipped_reason="not_a_session")``.
SPEC §16.4: holidays send nothing. Feature R7.

The view and draft below stand in for a fixture scan that already built a
``NightlyView`` (QBRK and QFAI BRK). The prices are glue inputs this helper
must persist; they are not a re-derivation of the §8 hand path.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from scanner.app.nightly import NightlyResult
from scanner.app.nightly_post import post_nightly
from scanner.core.reporting.render import (
    BreakoutFocus,
    HeaderView,
    NightlyView,
    RenderedMessage,
)
from scanner.core.reporting.schema import (
    ReportDraft,
    ReportTicket,
    report_relpath,
    validate_nightly_report,
)

SCAN = date(2026, 9, 25)
Messages = tuple[RenderedMessage, ...]
Poster = Callable[[Messages], int]


def _publish() -> Callable[..., NightlyResult]:
    from scanner.app.nightly_pipeline import publish_nightly

    return publish_nightly


def _breakout(ticker: str, pivot: Decimal, approval_id: str) -> BreakoutFocus:
    return BreakoutFocus(
        ticker=ticker,
        type_code="BRK",
        tier_letter="1",
        strategy="BRK",
        leader=None,
        checks_passed=8,
        checks_total=8,
        confidence=80,
        what_happened="prior run → base",
        timeline="Base day 10 · 6% deep · 1.0% below pivot",
        volume_multiple=Decimal("0.5"),
        volume_rule="dry-up",
        tightening="tight",
        news="none",
        news_source="none",
        news_age="n/a",
        news_sentiment="neutral",
        buy_stop=pivot,
        limit=pivot + Decimal("1.00"),
        stop_loss=pivot - Decimal("1.00"),
        shares=100,
        risk_dollars=Decimal("100.00"),
        t1=pivot + Decimal("2.00"),
        t2=pivot + Decimal("4.00"),
        reward_to_risk=Decimal("2.0"),
        binding="risk",
        expiry=date(2026, 9, 28),
        approval_id=approval_id,
    )


def _ticket(ticker: str, pivot: Decimal) -> ReportTicket:
    return ReportTicket(
        ticker=ticker,
        strategy="BRK",
        pivot=pivot,
        tier="1",
        checklist=(("contraction", True),),
        confidence_total=Decimal("80"),
        confidence_parts=(("shape", Decimal("80")),),
        buy_stop=pivot,
        limit=pivot + Decimal("1.00"),
        stop_loss=pivot - Decimal("1.00"),
        t1=pivot + Decimal("2.00"),
        t2=pivot + Decimal("4.00"),
        reward_to_risk=Decimal("2.0"),
        catalyst="",
        headlines=(),
        finnhub_actual=Decimal("0"),
        finnhub_estimate=Decimal("0"),
        finnhub_growth=None,
    )


def _scan(
    tickets: tuple[ReportTicket, ...] | None = None,
) -> tuple[NightlyView, ReportDraft, Messages]:
    qbrk = Decimal("10.00")
    qfai = Decimal("20.00")
    header = HeaderView(
        session_date=SCAN,
        breadth50=Decimal("55"),
        level="FULL",
        uptrend_ratio=Decimal("40"),
        breadth_disagree=False,
        index_trend="UP",
        invested_pct=Decimal("0"),
        open_risk=Decimal("0"),
        risk_budget=Decimal("500.00"),
        brake_on=False,
        act_now=("QBRK", "QFAI"),
        position_action_count=0,
        strategy_counts=(("BRK", 2),),
        sector_clusters=1,
        top_third_sectors=("Technology",),
    )
    view = NightlyView(
        header=header,
        episodic=(),
        breakouts=(
            _breakout("QBRK", qbrk, "ap-qbrk"),
            _breakout("QFAI", qfai, "ap-qfai"),
        ),
        longs=(),
        forming=(),
        followups=(),
        watch=(),
        movers=(),
        shadow_count=0,
    )
    draft = ReportDraft(
        session_date=SCAN,
        breadth50=header.breadth50,
        level=header.level,
        uptrend_ratio=header.uptrend_ratio,
        index_trend=header.index_trend,
        sector_top=("Technology",),
        sector_middle=(),
        sector_bottom=(),
        open_risk=header.open_risk,
        risk_budget=header.risk_budget,
        tickets=tickets if tickets is not None else (_ticket("QBRK", qbrk), _ticket("QFAI", qfai)),
        forming=(),
        movers=(),
        positions=(),
        actions=(),
        shadow_tonight=0,
    )
    messages: Messages = (
        RenderedMessage(
            text="<b>2026-09-25</b> · QBRK QFAI",
            parse_mode="HTML",
            reply_markup={
                "inline_keyboard": [
                    [{"text": "✅ Approve", "callback_data": "approve:ap-qbrk:ab"}],
                    [{"text": "✅ Approve", "callback_data": "approve:ap-qfai:cd"}],
                ]
            },
            title=None,
        ),
    )
    return view, draft, messages


class _Response:
    status_code = 200

    def json(self) -> dict[str, bool]:
        return {"ok": True}


class _Session:
    """Records Telegram sendMessage bodies. Does not open a socket."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    def post(
        self,
        url: str,
        json: dict[str, Any] | None = None,
        timeout: float | None = None,
        allow_redirects: bool | None = None,
    ) -> _Response:
        assert url.endswith("/sendMessage")
        assert timeout is not None
        assert allow_redirects is False
        assert json is not None
        self.bodies.append(json)
        return _Response()


def _report_path(worktree_root: Path) -> Path:
    # reports/2026-09-25.json at the state-branch root (schema.report_relpath).
    return worktree_root / report_relpath(SCAN)


def test_session_view_writes_report_and_returns_posted(tmp_path: Path) -> None:
    publish = _publish()
    view, draft, messages = _scan()
    calls: list[Messages] = []

    def poster(rendered: Messages) -> int:
        assert _report_path(tmp_path).is_file()
        calls.append(rendered)
        return 0

    result = publish(
        worktree_root=tmp_path,
        view=view,
        draft=draft,
        messages=messages,
        is_session=True,
        poster=poster,
    )
    assert result == NightlyResult(posted=True)
    path = _report_path(tmp_path)
    assert path.is_file()
    assert not (tmp_path / "state" / "reports").exists()
    doc = json.loads(path.read_text(encoding="utf-8"))
    validate_nightly_report(doc)
    assert doc["date"] == "2026-09-25"
    assert doc["schema_version"] == 1
    got = {(row["ticker"], row["strategy"]) for row in doc["tickets"]}
    assert got == {("QBRK", "BRK"), ("QFAI", "BRK")}
    assert calls == [messages]
    assert all(message.parse_mode == "HTML" for message in calls[0])


def test_html_messages_reach_post_nightly_with_parse_mode_html(
    tmp_path: Path, monkeypatch: Any
) -> None:
    publish = _publish()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-telegram-token")
    monkeypatch.setenv("TELEGRAM_TEST_CHAT_ID", "-100555")
    view, draft, messages = _scan()
    session = _Session()

    def poster(rendered: Messages) -> int:
        assert all(message.parse_mode == "HTML" for message in rendered)
        return post_nightly(
            rendered,
            dry_run=True,
            is_session=True,
            session=session,  # type: ignore[arg-type]
        )

    result = publish(
        worktree_root=tmp_path,
        view=view,
        draft=draft,
        messages=messages,
        is_session=True,
        poster=poster,
    )
    assert result.posted is True
    assert len(session.bodies) == 1
    body = session.bodies[0]
    assert body["parse_mode"] == "HTML"
    assert body["text"] == messages[0].text
    assert body["reply_markup"] == messages[0].reply_markup


def test_holiday_and_non_session_write_no_report(tmp_path: Path) -> None:
    publish = _publish()
    view, draft, messages = _scan()
    calls: list[Messages] = []

    def poster(rendered: Messages) -> int:
        calls.append(rendered)
        return 0

    result = publish(
        worktree_root=tmp_path,
        view=view,
        draft=draft,
        messages=messages,
        is_session=False,
        poster=poster,
    )
    assert result == NightlyResult(posted=False, skipped_reason="not_a_session")
    assert calls == []
    assert list(tmp_path.rglob("*.json")) == []
    assert not _report_path(tmp_path).exists()


def test_duplicate_ticker_strategy_pivot_is_written_once(tmp_path: Path) -> None:
    """SPEC §16.4 dedupe key = ticker + strategy + pivot.

    Two QBRK / BRK tickets share pivot 10.00. The report stores one of them.
    QFAI / BRK / 20.00 is a different key and stays.
    """
    publish = _publish()
    qbrk = Decimal("10.00")
    qfai = Decimal("20.00")
    tickets = (_ticket("QBRK", qbrk), _ticket("QBRK", qbrk), _ticket("QFAI", qfai))
    view, draft, messages = _scan(tickets)

    result = publish(
        worktree_root=tmp_path,
        view=view,
        draft=draft,
        messages=messages,
        is_session=True,
        poster=lambda _rendered: 0,
    )
    assert result.posted is True
    doc = json.loads(_report_path(tmp_path).read_text(encoding="utf-8"))
    validate_nightly_report(doc)
    keys = [(row["ticker"], row["strategy"], row["pivot"]) for row in doc["tickets"]]
    assert keys == [("QBRK", "BRK", "10.00"), ("QFAI", "BRK", "20.00")]
