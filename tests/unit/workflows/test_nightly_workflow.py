"""SPEC §3 / §16.4: nightly.yml must commit the state-branch report file.

``reports/YYYY-MM-DD.json`` lives at the state-branch root (Worker dead-man).
The commit step runs inside that worktree. ``git add state`` does not stage
``reports/``. The step must run ``git add reports`` or ``git add reports state``.

Until live Massive lands, the Run nightly step must set ``NIGHTLY_FIXTURE_DIR``
and ``APPROVAL_HMAC_SECRET`` so fixture HTML + report JSON are produced.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

WF = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "nightly.yml"
_ADD_REPORTS = re.compile(r"git add reports/?(?:\s|$)")


def _workflow() -> dict[str, Any]:
    data = yaml.safe_load(WF.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _commit_scripts() -> str:
    data = _workflow()
    scripts: list[str] = []
    jobs: dict[str, Any] = data["jobs"]
    for job in jobs.values():
        for step in job.get("steps") or []:
            run = step.get("run")
            if isinstance(run, str) and "git commit" in run:
                scripts.append(run)
    return "\n".join(scripts)


def _run_nightly_env() -> dict[str, Any]:
    data = _workflow()
    jobs: dict[str, Any] = data["jobs"]
    for job in jobs.values():
        for step in job.get("steps") or []:
            run = step.get("run")
            if isinstance(run, str) and "scanner.app.nightly" in run:
                env = step.get("env")
                assert isinstance(env, dict), step
                return env
    raise AssertionError("Run nightly step not found")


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


def test_nightly_run_step_sets_fixture_dir_and_hmac() -> None:
    env = _run_nightly_env()
    fixture = str(env.get("NIGHTLY_FIXTURE_DIR", ""))
    assert "tests/fixtures/synthetic" in fixture, env
    assert "APPROVAL_HMAC_SECRET" in env, env
    assert "NIGHTLY_DRY_RUN" in env, env
