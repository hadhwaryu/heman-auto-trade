"""Shared pytest configuration (SPEC §20.3 determinism).

Hypothesis runs derandomized so every run uses the same recorded seeds; a failing
example is reproducible from CI output (print_blob).
"""

from __future__ import annotations

import os

from hypothesis import settings

settings.register_profile("ci", derandomize=True, print_blob=True, deadline=None)
settings.register_profile("dev", derandomize=True, print_blob=True, deadline=None, max_examples=50)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
