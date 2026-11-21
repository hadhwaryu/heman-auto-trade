"""SPEC §3 / §21: nightly.yml, preopen.yml, weekly.yml.

Cron times are UTC with both DST variants. State writers use state-writer.
Secrets only via env. Nightly supports workflow_dispatch (Done-when: posts to test chat).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WF_DIR = Path(__file__).resolve().parents[3] / ".github" / "workflows"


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


def _crons(wf: dict[str, Any]) -> list[str]:
    on = _on(wf)
    assert isinstance(on, dict)
    schedule = on.get("schedule") or []
    return [str(entry["cron"]) for entry in schedule]


def _assert_state_writer(wf: dict[str, Any], text: str, module: str) -> None:
    assert {"group": "state-writer", "cancel-in-progress": False} in _groups(wf)
    assert wf.get("permissions", {}).get("contents") == "write"
    assert module in text
    assert "https://api.alpaca.markets" not in text
    assert "ALPACA_BASE_URL" not in text
    assert "secrets." not in "\n".join(
        str(step.get("run", ""))
        for job in (wf.get("jobs") or {}).values()
        for step in job.get("steps") or []
    )


def test_nightly_yml_dst_crons_dispatch_and_module() -> None:
    wf, text = _load("nightly.yml")
    on = _on(wf)
    assert isinstance(on, dict)
    assert "workflow_dispatch" in on
    crons = _crons(wf)
    # 18:00 ET → 22:00 UTC (EDT) / 23:00 UTC (EST), weekdays
    assert "0 22 * * 1-5" in crons
    assert "0 23 * * 1-5" in crons
    _assert_state_writer(wf, text, "scanner.app.nightly")
    assert "TELEGRAM_TEST_CHAT_ID" in text
    assert "TELEGRAM_BOT_TOKEN" in text


def test_preopen_yml_dst_crons_and_module() -> None:
    wf, text = _load("preopen.yml")
    on = _on(wf)
    assert isinstance(on, dict)
    assert "workflow_dispatch" in on or "schedule" in on
    crons = _crons(wf)
    # 08:30 / 09:00 ET → 12:30+13:00 UTC (EDT) / 13:30+14:00 UTC (EST)
    assert "30 12 * * 1-5" in crons
    assert "0 13 * * 1-5" in crons
    assert "30 13 * * 1-5" in crons
    assert "0 14 * * 1-5" in crons
    _assert_state_writer(wf, text, "scanner.app.preopen")
    assert "ALPACA_API_KEY_ID" in text
    assert "ALPACA_API_SECRET_KEY" in text


def test_weekly_yml_dst_crons_and_module() -> None:
    wf, text = _load("weekly.yml")
    on = _on(wf)
    assert isinstance(on, dict)
    assert "workflow_dispatch" in on or "schedule" in on
    crons = _crons(wf)
    # Sat 10:00 ET → 14:00 UTC (EDT) / 15:00 UTC (EST)
    assert "0 14 * * 6" in crons
    assert "0 15 * * 6" in crons
    _assert_state_writer(wf, text, "scanner.app.weekly")


def test_t12_workflows_are_listed_for_state_writer_lint() -> None:
    names = {p.name for p in WF_DIR.glob("*.yml")}
    assert {"nightly.yml", "preopen.yml", "weekly.yml"} <= names
