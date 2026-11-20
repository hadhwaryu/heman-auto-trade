"""T5 golden candidates are deferred the same way as T4 (TASKS.md T5 Done-when).

Proposing historical goldens needs replay data from bootstrap. tests/golden/ is not
edited and no synthetic historical golden is invented here.
"""

from __future__ import annotations

import pytest


@pytest.mark.skip(
    reason=(
        "T5 golden candidates deferred: historical replay needs the Actions secrets "
        "and bootstrap, same as T4 (PROGRESS open question 10)"
    )
)
def test_golden_ep2_and_dep_candidates_deferred() -> None:
    """TASKS T5: golden candidates proposed as in T4. Not invented in this task."""
    raise AssertionError("goldens are deferred until bootstrap")
