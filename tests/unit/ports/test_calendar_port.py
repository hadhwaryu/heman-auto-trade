"""The Calendar port (T1): runtime-checkable Protocol exported by scanner.ports."""

from __future__ import annotations

from datetime import date

import scanner.ports as ports
from scanner.ports import Calendar


def test_calendar_is_exported_and_runtime_checkable() -> None:
    assert hasattr(ports, "Calendar")
    assert getattr(Calendar, "_is_protocol", False) is True
    assert getattr(Calendar, "_is_runtime_protocol", False) is True


class _Stub:
    def sessions(self, start: date, end: date) -> list[date]:
        return []

    def is_session(self, d: date) -> bool:
        return False

    def previous_session(self, d: date) -> date:
        return d

    def sessions_before(self, d: date, n: int) -> list[date]:
        return []

    def next_sessions(self, d: date, n: int) -> list[date]:
        return []


class _Partial:
    def sessions(self, start: date, end: date) -> list[date]:
        return []


def test_full_stub_satisfies_calendar() -> None:
    assert isinstance(_Stub(), Calendar)


def test_partial_object_is_not_a_calendar() -> None:
    assert not isinstance(_Partial(), Calendar)
    assert not isinstance(object(), Calendar)
