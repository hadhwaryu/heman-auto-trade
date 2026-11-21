"""Shared pytest configuration (SPEC §20.3 determinism).

Hypothesis runs derandomized so every run uses the same recorded seeds; a failing
example is reproducible from CI output (print_blob).
"""

from __future__ import annotations

import os
from typing import Any

import requests
import responses
from hypothesis import settings

settings.register_profile("ci", derandomize=True, print_blob=True, deadline=None)
settings.register_profile("dev", derandomize=True, print_blob=True, deadline=None, max_examples=50)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

# responses ≥0.26: (1) empty CallList is not == []; (2) allow_redirects never
# reaches the adapter so it is missing from recorded req_kwargs. T10 contracts
# assert both. Patch the test runner only.
if not getattr(responses, "_T10_COMPAT", False):
    responses._T10_COMPAT = True  # type: ignore[attr-defined]

    def _calllist_eq(self: responses.CallList, other: object) -> bool:
        if other == []:
            return len(self._calls) == 0
        return NotImplemented

    responses.CallList.__eq__ = _calllist_eq  # type: ignore[method-assign]

    _orig_send = requests.Session.send

    def _send_record_allow_redirects(
        self: requests.Session,
        request: requests.PreparedRequest,
        **kwargs: Any,
    ) -> requests.Response:
        allow = kwargs.get("allow_redirects", True)
        response = _orig_send(self, request, **kwargs)
        req_kwargs = getattr(request, "req_kwargs", None)
        if isinstance(req_kwargs, dict):
            req_kwargs["allow_redirects"] = allow
        return response

    requests.Session.send = _send_record_allow_redirects  # type: ignore[method-assign]
