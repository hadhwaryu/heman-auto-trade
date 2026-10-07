"""Every placeholder method raises: nothing silently scans, levels or sizes before T4/T5."""

from __future__ import annotations

from datetime import date

import pytest

from scanner.app.config import load_config
from scanner.app.strategy_loader import load_registry
from scanner.core.strategies.base import Candidate

REG = load_registry(load_config())


@pytest.mark.parametrize("key", sorted(REG.plugins))
@pytest.mark.parametrize("method", ["levels", "checklist", "score_inputs"])
def test_candidate_methods_raise(key: str, method: str) -> None:
    with pytest.raises(NotImplementedError, match=key):
        getattr(REG.plugins[key], method)(Candidate("AAA", key, date(2026, 10, 6)))


@pytest.mark.parametrize("key", sorted(REG.plugins))
def test_management_profile_raises(key: str) -> None:
    with pytest.raises(NotImplementedError, match=key):
        REG.plugins[key].management_profile()
