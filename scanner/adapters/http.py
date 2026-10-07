"""HTTP with retries: exponential backoff, full jitter, 429-aware (SPEC §21)."""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import requests

_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int
    base_seconds: float
    max_seconds: float

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> RetryPolicy:
        rel = cfg["reliability"]
        return cls(
            max_attempts=int(rel["retry_max_attempts"]),
            base_seconds=float(rel["retry_base_seconds"]),
            max_seconds=float(rel["retry_max_seconds"]),
        )


class HttpError(Exception):
    """A request failed for good. The message names only method, path and status."""

    def __init__(self, method: str, url: str, status: int | None) -> None:
        self.status = status
        path = urlsplit(url).path
        super().__init__(
            f"{method} {path} failed: {'HTTP ' + str(status) if status else 'no response'}"
        )


def _retry_after(response: requests.Response) -> float | None:
    value = response.headers.get("Retry-After", "")
    return float(value) if value.strip().isdigit() else None


def request_with_retry(
    session: requests.Session,
    method: str,
    url: str,
    *,
    policy: RetryPolicy,
    sleep: Callable[[float], None],
    rng: random.Random,
    timeout: float,
    **kwargs: Any,
) -> requests.Response:
    last_status: int | None = None
    for attempt in range(1, policy.max_attempts + 1):
        delay: float | None = None
        try:
            response = session.request(method, url, timeout=timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout):
            last_status = None
        else:
            if response.status_code not in _RETRY_STATUSES:
                return response
            last_status = response.status_code
            if response.status_code == 429:
                after = _retry_after(response)
                if after is not None:
                    delay = min(policy.max_seconds, after)
        if attempt == policy.max_attempts:
            break
        if delay is None:
            cap = min(policy.max_seconds, policy.base_seconds * 2 ** (attempt - 1))
            delay = rng.uniform(0, cap)
        sleep(delay)
    raise HttpError(method, url, last_status)
