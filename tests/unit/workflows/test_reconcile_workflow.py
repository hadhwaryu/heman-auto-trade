"""T9 reconcile.yml (SPEC §3, §14, §21)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
WF_DIR = ROOT / ".github" / "workflows"


def _load(name: str) -> tuple[dict[str, Any], str]:
    path = WF_DIR / name
    assert path.is_file(), f"missing workflow {path}"
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    assert isinstance(data, dict)
    return data, text


def _on(wf: dict[str, Any]) -> Any:
    return wf["on"] if "on" in wf else wf.get(True)


def _groups(wf: dict[str, Any]) -> list[Any]:
    found = [wf.get("concurrency")]
    found += [job.get("concurrency") for job in (wf.get("jobs") or {}).values()]
    return [c for c in found if c is not None]


def test_reconcile_yml_uses_state_writer_and_calls_app() -> None:
    wf, text = _load("reconcile.yml")
    on = _on(wf)
    assert isinstance(on, dict)
    assert "schedule" in on or "workflow_dispatch" in on or "repository_dispatch" in on
    assert {"group": "state-writer", "cancel-in-progress": False} in _groups(wf)
    assert "scanner.app.reconcile" in text
    assert "https://api.alpaca.markets" not in text
    assert "ALPACA_BASE_URL" not in text
    assert wf.get("permissions", {}).get("contents") == "write"
