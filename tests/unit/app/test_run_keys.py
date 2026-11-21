"""SPEC §21: the run key per job per day prevents duplicate messages.

claim_run_key(root, job, day) -> bool
  True on the first claim for (job, day); False if already claimed.
  Keys live under root/run_keys/<job>/YYYY-MM-DD (schema_version stamped).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from scanner.app.run_keys import claim_run_key, run_key_path


def test_first_claim_succeeds(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    assert claim_run_key(tmp_path, "nightly", day) is True
    assert run_key_path(tmp_path, "nightly", day).is_file()


def test_second_claim_same_day_is_rejected(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    assert claim_run_key(tmp_path, "nightly", day) is True
    assert claim_run_key(tmp_path, "nightly", day) is False


def test_different_jobs_and_days_are_independent(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    assert claim_run_key(tmp_path, "nightly", day) is True
    assert claim_run_key(tmp_path, "preopen", day) is True
    assert claim_run_key(tmp_path, "nightly", date(2026, 3, 10)) is True


def test_job_name_must_be_a_safe_token(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        claim_run_key(tmp_path, "../evil", date(2026, 3, 9))
