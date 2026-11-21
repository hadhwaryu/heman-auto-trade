"""Persist nightly report JSON and post rendered messages (SPEC §16).

``publish_nightly`` is the glue between a finished scan (view + draft + messages)
and the state-branch / Telegram side effects. It writes
``{worktree_root}/reports/YYYY-MM-DD.json`` before calling ``poster``, so a
failed post still leaves the report for the Worker dead-man (§21).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from scanner.app.nightly import NightlyResult
from scanner.core.reporting.render import NightlyView, RenderedMessage
from scanner.core.reporting.schema import (
    ReportDraft,
    build_nightly_report,
    dumps_nightly_report,
    report_relpath,
)

Messages = tuple[RenderedMessage, ...]
Poster = Callable[[Messages], int]


def publish_nightly(
    *,
    worktree_root: Path,
    view: NightlyView,
    draft: ReportDraft,
    messages: Messages,
    is_session: bool,
    poster: Poster,
) -> NightlyResult:
    """Write the report (session days only), then post. Holidays are quiet."""
    del view  # view drives message text; draft is the persisted document
    if not is_session:
        return NightlyResult(posted=False, skipped_reason="not_a_session")

    doc = build_nightly_report(draft, is_session=True)
    if doc is None:
        return NightlyResult(posted=False, skipped_reason="not_a_session")

    path = worktree_root / report_relpath(draft.session_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_nightly_report(doc), encoding="utf-8")

    code = poster(messages)
    if code != 0:
        raise RuntimeError(f"nightly post failed with code {code}")
    return NightlyResult(posted=True)
