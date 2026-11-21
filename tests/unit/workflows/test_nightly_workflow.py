"""SPEC §3 / §16.4: nightly.yml must commit the state-branch report file.

``reports/YYYY-MM-DD.json`` lives at the state-branch root (Worker dead-man).
The commit step runs inside that worktree. ``git add state`` does not stage
``reports/``. The step must run ``git add reports`` or ``git add reports state``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

WF = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "nightly.yml"
_ADD_REPORTS = re.compile(r"git add reports/?(?:\s|$)")


def _commit_scripts() -> str:
    data = yaml.safe_load(WF.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    scripts: list[str] = []
    jobs: dict[str, Any] = data["jobs"]
    for job in jobs.values():
        for step in job.get("steps") or []:
            run = step.get("run")
            if isinstance(run, str) and "git commit" in run:
                scripts.append(run)
    return "\n".join(scripts)


def _stages_reports(script: str) -> bool:
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if _ADD_REPORTS.search(stripped):
            return True
    return False


def test_nightly_commit_step_git_adds_reports() -> None:
    script = _commit_scripts()
    assert script, "nightly.yml has no git commit step"
    assert _stages_reports(script), script
