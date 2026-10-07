"""SPEC §3/§21: every state-writing workflow uses the state-writer concurrency group.

Generic over all workflows (review fix): a workflow that can write contents or pushes to
the `state` branch must declare {group: state-writer, cancel-in-progress: false}.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WF_DIR = Path(__file__).resolve().parents[3] / ".github" / "workflows"
WORKFLOWS = sorted(p.name for p in WF_DIR.glob("*.yml"))
STATE_PUSH = re.compile(r"git\s+push[^\n]*\bstate\b")


def _load(name: str) -> dict[str, Any]:
    data = yaml.safe_load((WF_DIR / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _writes_state(wf: dict[str, Any]) -> bool:
    perms = [wf.get("permissions")]
    perms += [job.get("permissions") for job in (wf.get("jobs") or {}).values()]
    if any(isinstance(p, dict) and p.get("contents") == "write" for p in perms):
        return True
    if any(p == "write-all" for p in perms):
        return True
    for job in (wf.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            if STATE_PUSH.search(str(step.get("run", ""))):
                return True
    return False


def _groups(wf: dict[str, Any]) -> list[Any]:
    found = [wf.get("concurrency")]
    found += [job.get("concurrency") for job in (wf.get("jobs") or {}).values()]
    return [c for c in found if c is not None]


def test_there_are_workflows() -> None:
    assert WORKFLOWS


@pytest.mark.parametrize("name", WORKFLOWS)
def test_state_writers_use_the_state_writer_group(name: str) -> None:
    wf = _load(name)
    if not _writes_state(wf):
        return
    expected = {"group": "state-writer", "cancel-in-progress": False}
    assert expected in _groups(wf), f"{name} writes state but lacks {expected}"


def test_detector_recognizes_a_state_writer() -> None:
    assert _writes_state({"permissions": {"contents": "write"}, "jobs": {}})
    assert _writes_state({"jobs": {"j": {"steps": [{"run": "cd wt\ngit push origin state"}]}}})
    assert not _writes_state({"permissions": {"contents": "read"}, "jobs": {}})
