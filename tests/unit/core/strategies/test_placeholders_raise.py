"""Every remaining placeholder method raises: nothing silently scans, levels or sizes before
T5 builds the catalyst strategies (the breakouts became real in T4)."""

from __future__ import annotations

from datetime import date

import pytest

from scanner.app.config import load_config
from scanner.app.strategy_loader import load_registry
from scanner.core.strategies.base import Candidate

REG = load_registry(load_config())
PLACEHOLDERS = sorted(k for k in REG.plugins if k.startswith("catalyst."))


@pytest.mark.parametrize("key", PLACEHOLDERS)
@pytest.mark.parametrize("method", ["levels", "checklist", "score_inputs"])
def test_candidate_methods_raise(key: str, method: str) -> None:
    with pytest.raises(NotImplementedError, match=key):
        getattr(REG.plugins[key], method)(Candidate("AAA", key, date(2026, 10, 6)))


@pytest.mark.parametrize("key", PLACEHOLDERS)
def test_management_profile_raises(key: str) -> None:
    with pytest.raises(NotImplementedError, match=key):
        REG.plugins[key].management_profile()
