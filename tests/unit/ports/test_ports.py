"""scanner/ports: Protocol skeletons (SPEC §2.2) and the Clock port (§20.3)."""

from __future__ import annotations

import typing
from datetime import UTC, datetime, timedelta, timezone

import pytest

import scanner.ports as ports
from scanner.ports.clock import Clock
from tests.fakes.clock import FrozenClock

PORT_NAMES = [
    "MarketData",
    "Earnings",
    "Breadth",
    "Broker",
    "Messenger",
    "StateStore",
    "Clock",
    "Classifier",
]


@pytest.mark.parametrize("name", PORT_NAMES)
def test_port_is_exported(name: str) -> None:
    assert hasattr(ports, name), f"scanner.ports does not export {name}"


@pytest.mark.parametrize("name", PORT_NAMES)
def test_port_is_a_runtime_checkable_protocol(name: str) -> None:
    cls = getattr(ports, name)
    assert getattr(cls, "_is_protocol", False) is True, f"{name} is not a typing.Protocol"
    assert getattr(cls, "_is_runtime_protocol", False) is True, f"{name} not @runtime_checkable"
    # isinstance against a runtime-checkable protocol must not raise TypeError
    isinstance(object(), cls)


def test_package_clock_is_the_clock_module_protocol() -> None:
    assert ports.Clock is Clock


def test_clock_now_returns_datetime() -> None:
    hints = typing.get_type_hints(Clock.now)
    assert hints["return"] is datetime


def test_frozen_clock_satisfies_clock() -> None:
    clock = FrozenClock(datetime(2026, 9, 25, 22, 0, tzinfo=UTC))
    assert isinstance(clock, Clock)


def test_object_without_now_is_not_a_clock() -> None:
    assert not isinstance(object(), Clock)


def test_frozen_clock_now_and_advance() -> None:
    start = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)
    clock = FrozenClock(start)
    assert clock.now() == start
    assert clock.now() == start  # frozen: no drift between calls
    clock.advance(timedelta(minutes=5))
    assert clock.now() == datetime(2026, 9, 25, 22, 5, tzinfo=UTC)
    assert clock.now().utcoffset() == timedelta(0)


def test_frozen_clock_rejects_naive_and_non_utc() -> None:
    with pytest.raises(ValueError):
        FrozenClock(datetime(2026, 9, 25, 22, 0))  # noqa: DTZ001
    with pytest.raises(ValueError):
        FrozenClock(datetime(2026, 9, 25, 18, 0, tzinfo=timezone(timedelta(hours=-4))))


def test_frozen_clock_never_goes_backwards() -> None:
    clock = FrozenClock(datetime(2026, 9, 25, 22, 0, tzinfo=UTC))
    with pytest.raises(ValueError):
        clock.advance(timedelta(seconds=-1))
