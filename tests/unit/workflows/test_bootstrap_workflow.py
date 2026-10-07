"""Lint .github/workflows/bootstrap.yml (SPEC §3: manual ~600-session bootstrap; §21
state-writer concurrency; §2.3/§22 secrets only via env)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from scanner.app.config import load_config

WF = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "bootstrap.yml"


def _load() -> dict[str, Any]:
    assert WF.exists(), f"missing workflow {WF}"
    data = yaml.safe_load(WF.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _on(wf: dict[str, Any]) -> Any:
    return wf["on"] if "on" in wf else wf.get(True)


def _steps(wf: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for job in (wf.get("jobs") or {}).values():
        out.extend(job.get("steps") or [])
    return out


def _runs(wf: dict[str, Any]) -> list[str]:
    return [str(s["run"]) for s in _steps(wf) if "run" in s]


def _env_values(wf: dict[str, Any]) -> list[str]:
    blocks = [wf.get("env") or {}]
    for job in (wf.get("jobs") or {}).values():
        blocks.append(job.get("env") or {})
        blocks.extend(step.get("env") or {} for step in job.get("steps") or [])
    return [f"{k}={v}" for b in blocks for k, v in b.items()]


def test_manual_trigger_only() -> None:
    on = _on(_load())
    triggers = {on} if isinstance(on, str) else set(on)
    assert triggers == {"workflow_dispatch"}


def test_permissions_contents_write() -> None:
    perms = _load()["permissions"]
    assert isinstance(perms, dict)
    assert perms.get("contents") == "write"


def test_state_writer_concurrency() -> None:
    wf = _load()
    found = [wf.get("concurrency")] + [j.get("concurrency") for j in wf["jobs"].values()]
    assert {"group": "state-writer", "cancel-in-progress": False} in found


def test_runs_bootstrap_module() -> None:
    assert any("python -m scanner.app.data_update bootstrap" in r for r in _runs(_load()))


def test_massive_key_via_env() -> None:
    values = _env_values(_load())
    assert any(
        re.fullmatch(r"MASSIVE_API_KEY=\$\{\{\s*secrets\.MASSIVE_API_KEY\s*\}\}", v)
        for v in values
    )


def test_no_secrets_in_run_lines() -> None:
    for run in _runs(_load()):
        assert "secrets." not in run
        assert "MASSIVE_API_KEY=" not in run


def test_pushes_cache_to_state_branch() -> None:
    runs = _runs(_load())
    assert any(re.search(r"git\s+push[^\n]*\bstate\b", r) for r in runs)


def test_installs_with_frozen_lock() -> None:
    assert any("uv sync --frozen" in r for r in _runs(_load()))


def test_bootstrap_sessions_config_is_about_600() -> None:
    # SPEC §3: ~600 sessions (EMA200 warm-up); the job reads the count from config.
    assert load_config()["schedule"]["bootstrap_sessions"] == 600
