"""Property tests for request_with_retry (SPEC §21): bounded attempts and delays."""

from __future__ import annotations

import random

import requests
import responses
from hypothesis import given
from hypothesis import strategies as st

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry
from tests.fakes.retry import SleepRecorder

URL = "https://api.example.invalid/v1/p"
RETRYABLE = [429, 500, 502, 503, 504]
OUTCOMES = st.one_of(
    st.sampled_from([*RETRYABLE, 200, 201, 400, 404, 501]),
    st.just("conn"),
    st.tuples(st.just(429), st.integers(min_value=0, max_value=100_000)),  # 429 + Retry-After
)


def _run(policy: RetryPolicy, outcomes: list[object], seed: int) -> tuple[object, int, list[float]]:
    queue = list(outcomes)
    sleep = SleepRecorder()

    def cb(_req: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        item = queue.pop(0) if queue else 503
        if item == "conn":
            raise requests.ConnectionError("down")
        if isinstance(item, tuple):
            return item[0], {"Retry-After": str(item[1])}, "{}"
        assert isinstance(item, int)
        return item, {}, "{}"

    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add_callback(responses.GET, URL, callback=cb)
        try:
            result: object = request_with_retry(
                requests.Session(),
                "GET",
                URL,
                policy=policy,
                sleep=sleep,
                rng=random.Random(seed),
                timeout=5,
            )
        except HttpError as exc:
            result = exc
        n_calls = len(rsps.calls)
    return result, n_calls, sleep.delays


def _status(item: object) -> int | None:
    if item == "conn":
        return None
    if isinstance(item, tuple):
        return int(item[0])
    assert isinstance(item, int)
    return item


policies = st.builds(
    RetryPolicy,
    max_attempts=st.integers(min_value=1, max_value=7),
    base_seconds=st.floats(min_value=0.001, max_value=30, allow_nan=False),
    max_seconds=st.floats(min_value=0.001, max_value=120, allow_nan=False),
)


@given(policies, st.lists(OUTCOMES, min_size=0, max_size=10), st.integers(0, 2**32))
def test_attempts_and_delays_are_bounded(
    policy: RetryPolicy, outcomes: list[object], seed: int
) -> None:
    _result, n_calls, delays = _run(policy, outcomes, seed)
    assert 1 <= n_calls <= policy.max_attempts
    assert len(delays) == n_calls - 1  # exactly one sleep between consecutive attempts
    for d in delays:
        assert 0 <= d <= policy.max_seconds


@given(policies, st.lists(OUTCOMES, min_size=1, max_size=10), st.integers(0, 2**32))
def test_stops_at_first_non_retryable_response(
    policy: RetryPolicy, outcomes: list[object], seed: int
) -> None:
    result, n_calls, _ = _run(policy, outcomes, seed)
    statuses = [_status(o) for o in outcomes]
    padded = statuses + [503] * policy.max_attempts
    first_final = next(
        (i for i, s in enumerate(padded) if s is not None and s not in RETRYABLE), None
    )
    if first_final is not None and first_final < policy.max_attempts:
        assert isinstance(result, requests.Response)
        assert result.status_code == padded[first_final]
        assert n_calls == first_final + 1
    else:
        assert isinstance(result, HttpError)
        assert n_calls == policy.max_attempts
        assert result.status == padded[policy.max_attempts - 1]


@given(
    st.integers(min_value=2, max_value=7),
    st.floats(min_value=0.001, max_value=10, allow_nan=False),
    st.floats(min_value=0.001, max_value=100, allow_nan=False),
    st.integers(0, 2**32),
)
def test_jitter_delay_never_exceeds_exponential_cap(
    attempts: int, base: float, cap: float, seed: int
) -> None:
    policy = RetryPolicy(attempts, base, cap)
    _, _, delays = _run(policy, [500] * attempts, seed)
    for k, d in enumerate(delays, start=1):
        assert 0 <= d <= min(cap, base * 2 ** (k - 1)) + 1e-12
