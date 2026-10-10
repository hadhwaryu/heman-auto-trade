"""scanner/adapters/http.py: retries with exponential backoff + full jitter, 429 aware (SPEC §21).

Delay before retry k (k = 1, 2, ...): rng.uniform(0, min(max_seconds, base * 2**(k-1))).
A 429 with an integer Retry-After waits min(max_seconds, Retry-After), no jitter.
Retried: ConnectionError, Timeout, 429, 500, 502, 503, 504. Anything else returns at once.
"""

from __future__ import annotations

import dataclasses
import random
from collections.abc import Iterator

import pytest
import requests
import responses

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry
from scanner.app.config import load_config
from tests.fakes.retry import CapRng, SleepRecorder

URL = "https://api.example.invalid/v1/x"
POLICY = RetryPolicy(max_attempts=5, base_seconds=1.0, max_seconds=60.0)


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def _call(
    policy: RetryPolicy = POLICY,
    sleep: SleepRecorder | None = None,
    rng: object | None = None,
    **kwargs: object,
) -> requests.Response:
    return request_with_retry(
        requests.Session(),
        "GET",
        URL,
        policy=policy,
        sleep=sleep if sleep is not None else SleepRecorder(),
        rng=rng if rng is not None else CapRng(),
        timeout=7,
        **kwargs,
    )


# =========================================================================== RetryPolicy


def test_policy_from_config_reads_reliability_keys() -> None:
    # config.yaml reliability: retry_max_attempts 5, retry_base_seconds 1, retry_max_seconds 60
    policy = RetryPolicy.from_config(load_config())
    assert policy == RetryPolicy(max_attempts=5, base_seconds=1.0, max_seconds=60.0)


def test_policy_from_config_uses_given_values() -> None:
    cfg = {
        "reliability": {"retry_max_attempts": 3, "retry_base_seconds": 0.5, "retry_max_seconds": 4}
    }
    assert RetryPolicy.from_config(cfg) == RetryPolicy(3, 0.5, 4.0)


def test_policy_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        POLICY.max_attempts = 9  # type: ignore[misc]


# =========================================================================== success paths


def test_first_try_success_no_sleep(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, json={"ok": True}, status=200)
    sleep = SleepRecorder()
    rng = CapRng()
    resp = _call(sleep=sleep, rng=rng)
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert len(rsps.calls) == 1
    assert sleep.delays == []
    assert rng.calls == []


def test_timeout_and_kwargs_are_passed_through(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, json={}, status=200)
    _call(params={"a": "1"}, headers={"X-Test": "h"})
    req = rsps.calls[0].request
    assert req.req_kwargs["timeout"] == 7  # type: ignore[attr-defined]
    assert "a=1" in str(req.url)
    assert req.headers["X-Test"] == "h"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 501])
def test_non_retryable_status_returned_immediately(
    rsps: responses.RequestsMock, status: int
) -> None:
    # Only 429/500/502/503/504 are retried; 501 Not Implemented is a 5xx that is NOT retried.
    rsps.get(URL, json={"error": "x"}, status=status)
    sleep = SleepRecorder()
    resp = _call(sleep=sleep)
    assert resp.status_code == status
    assert len(rsps.calls) == 1
    assert sleep.delays == []


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_retryable_status_then_success(rsps: responses.RequestsMock, status: int) -> None:
    rsps.get(URL, json={"error": "x"}, status=status)
    rsps.get(URL, json={"ok": 1}, status=200)
    sleep = SleepRecorder()
    resp = _call(sleep=sleep)
    assert resp.status_code == 200
    assert len(rsps.calls) == 2
    assert len(sleep.delays) == 1


@pytest.mark.parametrize("exc", [requests.ConnectionError("down"), requests.Timeout("slow")])
def test_connection_error_and_timeout_are_retried(
    rsps: responses.RequestsMock, exc: Exception
) -> None:
    rsps.get(URL, body=exc)
    rsps.get(URL, json={"ok": 1}, status=200)
    sleep = SleepRecorder()
    resp = _call(sleep=sleep)
    assert resp.status_code == 200
    assert len(rsps.calls) == 2
    assert len(sleep.delays) == 1


# =========================================================================== backoff math


def test_exponential_caps_hand_computed(rsps: responses.RequestsMock) -> None:
    # base 1, max 60, 5 attempts, all 503:
    # retry 1 cap = min(60, 1*2^0) = 1; retry 2 = 2; retry 3 = 4; retry 4 = 8. No 5th sleep.
    rsps.get(URL, status=503)
    sleep = SleepRecorder()
    rng = CapRng()
    with pytest.raises(HttpError):
        _call(sleep=sleep, rng=rng)
    assert rng.calls == [(0, 1.0), (0, 2.0), (0, 4.0), (0, 8.0)]
    assert sleep.delays == [1.0, 2.0, 4.0, 8.0]
    assert len(rsps.calls) == 5


def test_exponential_caps_clamped_at_max(rsps: responses.RequestsMock) -> None:
    # base 1, max 3, 6 attempts: caps min(3, 1)=1, min(3, 2)=2, min(3, 4)=3, 3, 3
    rsps.get(URL, status=500)
    rng = CapRng()
    sleep = SleepRecorder()
    with pytest.raises(HttpError):
        _call(policy=RetryPolicy(6, 1.0, 3.0), sleep=sleep, rng=rng)
    assert rng.calls == [(0, 1.0), (0, 2.0), (0, 3.0), (0, 3.0), (0, 3.0)]
    assert sleep.delays == [1.0, 2.0, 3.0, 3.0, 3.0]


def test_fractional_base(rsps: responses.RequestsMock) -> None:
    # base 0.25: caps 0.25, 0.5, 1.0
    rsps.get(URL, status=502)
    rng = CapRng()
    with pytest.raises(HttpError):
        _call(policy=RetryPolicy(4, 0.25, 60.0), rng=rng)
    assert rng.calls == [(0, 0.25), (0, 0.5), (0, 1.0)]


def test_jitter_uses_the_injected_rng(rsps: responses.RequestsMock) -> None:
    # Full jitter: the delay is whatever rng.uniform(0, cap) returns (seeded -> reproducible).
    rsps.get(URL, status=500)
    sleep = SleepRecorder()
    with pytest.raises(HttpError):
        _call(policy=RetryPolicy(4, 1.0, 60.0), sleep=sleep, rng=random.Random(42))
    ref = random.Random(42)
    expected = [ref.uniform(0, 1.0), ref.uniform(0, 2.0), ref.uniform(0, 4.0)]
    assert sleep.delays == pytest.approx(expected)


def test_429_with_integer_retry_after_waits_that_long_without_jitter(
    rsps: responses.RequestsMock,
) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "7"})
    rsps.get(URL, json={"ok": 1}, status=200)
    sleep = SleepRecorder()
    rng = CapRng()
    resp = _call(sleep=sleep, rng=rng)
    assert resp.status_code == 200
    assert sleep.delays == [7]
    assert rng.calls == []


def test_429_retry_after_is_clamped_to_max_seconds(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "3600"})
    rsps.get(URL, json={"ok": 1}, status=200)
    sleep = SleepRecorder()
    _call(sleep=sleep)
    assert sleep.delays == [60.0]


def test_429_retry_after_zero(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "0"})
    rsps.get(URL, json={"ok": 1}, status=200)
    sleep = SleepRecorder()
    _call(sleep=sleep)
    assert sleep.delays == [0]


def test_429_without_retry_after_uses_jitter(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429)
    rsps.get(URL, json={"ok": 1}, status=200)
    rng = CapRng()
    sleep = SleepRecorder()
    _call(sleep=sleep, rng=rng)
    assert rng.calls == [(0, 1.0)]
    assert sleep.delays == [1.0]


def test_429_with_http_date_retry_after_uses_jitter(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    rsps.get(URL, json={"ok": 1}, status=200)
    rng = CapRng()
    sleep = SleepRecorder()
    _call(sleep=sleep, rng=rng)
    assert rng.calls == [(0, 1.0)]
    assert sleep.delays == [1.0]


def test_retry_after_on_503_is_not_special(rsps: responses.RequestsMock) -> None:
    # Only a 429's Retry-After overrides the backoff.
    rsps.get(URL, status=503, headers={"Retry-After": "30"})
    rsps.get(URL, json={"ok": 1}, status=200)
    rng = CapRng()
    sleep = SleepRecorder()
    _call(sleep=sleep, rng=rng)
    assert rng.calls == [(0, 1.0)]
    assert sleep.delays == [1.0]


# =========================================================================== exhaustion


def test_exhausted_5xx_raises_with_last_status(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=500)
    rsps.get(URL, status=502)
    rsps.get(URL, status=503)
    sleep = SleepRecorder()
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(3, 1.0, 60.0), sleep=sleep)
    assert ei.value.status == 503
    assert len(rsps.calls) == 3
    assert len(sleep.delays) == 2


def test_exhausted_429_raises_status_429(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "1"})
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(2, 1.0, 60.0))
    assert ei.value.status == 429
    assert len(rsps.calls) == 2


def test_exhausted_connection_errors_raise_status_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=requests.ConnectionError("refused"))
    sleep = SleepRecorder()
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(3, 1.0, 60.0), sleep=sleep)
    assert ei.value.status is None
    assert len(rsps.calls) == 3
    assert len(sleep.delays) == 2


def test_status_then_connection_error_reports_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=500)
    rsps.get(URL, body=requests.Timeout("slow"))
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(2, 1.0, 60.0))
    assert ei.value.status is None


def test_single_attempt_policy_never_sleeps(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=500)
    sleep = SleepRecorder()
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(1, 1.0, 60.0), sleep=sleep)
    assert ei.value.status == 500
    assert len(rsps.calls) == 1
    assert sleep.delays == []


def test_http_error_is_an_exception() -> None:
    assert issubclass(HttpError, Exception)


def test_http_error_message_has_method_path_status_but_no_secrets(
    rsps: responses.RequestsMock,
) -> None:
    secret_q = "QUERYSECRET123"
    secret_h = "HEADERSECRET456"
    rsps.get(URL, status=500, json={"error": f"echo {secret_q} {secret_h}"})
    with pytest.raises(HttpError) as ei:
        _call(
            policy=RetryPolicy(2, 1.0, 60.0),
            params={"apiKey": secret_q},
            headers={"Authorization": f"Bearer {secret_h}"},
        )
    for text in (str(ei.value), repr(ei.value), *map(str, ei.value.args)):
        assert secret_q not in text
        assert secret_h not in text
        assert "?" not in text
    msg = str(ei.value)
    assert "GET" in msg
    assert "/v1/x" in msg
    assert "500" in msg


def test_http_error_message_for_connection_failure_has_no_secrets(
    rsps: responses.RequestsMock,
) -> None:
    secret_q = "QUERYSECRET789"
    rsps.get(URL, body=requests.ConnectionError(f"failed for {URL}?apiKey={secret_q}"))
    with pytest.raises(HttpError) as ei:
        _call(policy=RetryPolicy(1, 1.0, 60.0), params={"apiKey": secret_q})
    assert secret_q not in str(ei.value)
    assert secret_q not in repr(ei.value)
    assert "/v1/x" in str(ei.value)
