"""T8 workflows (SPEC §3, §12.2, §21, §25). The YAML files are not created here.

A missing file is the correct failure. ``smoke.yml`` is required to be
``workflow_dispatch``. §3 also says weekly, and names no cron, so none is required.
"""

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
    # PyYAML parses the bare key `on` as boolean True.
    return wf["on"] if "on" in wf else wf.get(True)


def _triggers(wf: dict[str, Any]) -> set[str]:
    on = _on(wf)
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return set(on)
    assert isinstance(on, dict), on
    return set(on)


def _groups(wf: dict[str, Any]) -> list[Any]:
    found = [wf.get("concurrency")]
    found += [job.get("concurrency") for job in (wf.get("jobs") or {}).values()]
    return [c for c in found if c is not None]


def _no_live_broker_url(text: str, name: str) -> None:
    assert "https://api.alpaca.markets" not in text, name
    assert "ALPACA_BASE_URL" not in text, name


def test_approve_yml_dispatches_on_approval_in_the_state_writer_group() -> None:
    wf, text = _load("approve.yml")
    on = _on(wf)
    assert isinstance(on, dict)
    types = on["repository_dispatch"]["types"]
    if isinstance(types, str):
        types = [types]
    assert "approval" in types
    assert {"group": "state-writer", "cancel-in-progress": False} in _groups(wf)
    assert "scanner.app.approve_dispatch" in text
    assert "ALPACA" not in text
    _no_live_broker_url(text, "approve.yml")


def test_smoke_yml_is_a_manual_workflow() -> None:
    wf, text = _load("smoke.yml")
    assert "workflow_dispatch" in _triggers(wf)
    assert "scanner.app.paper_smoke" in text
    _no_live_broker_url(text, "smoke.yml")


def test_setup_deploy_worker_yml_is_manual_and_uses_the_cloudflare_secret() -> None:
    wf, text = _load("setup-deploy-worker.yml")
    assert "workflow_dispatch" in _triggers(wf)
    assert "wrangler deploy" in text.lower()
    assert "secrets.CLOUDFLARE_API_TOKEN" in text
    assert "TELEGRAM_TEST_CHAT_ID" in text
    assert "ALPACA" not in text
    _no_live_broker_url(text, "setup-deploy-worker.yml")


def test_setup_set_webhook_yml_is_manual_and_confirms_setup() -> None:
    wf, text = _load("setup-set-webhook.yml")
    assert "workflow_dispatch" in _triggers(wf)
    assert "Setup complete" in text
    assert "scanner.app.setup.set_webhook" in text
    assert "worker_url" in text
    assert "TELEGRAM_WEBHOOK_SECRET" in text
    assert "TELEGRAM_BOT_TOKEN" in text
    _no_live_broker_url(text, "setup-set-webhook.yml")


def test_config_yaml_has_no_broker_url() -> None:
    text = (ROOT / "scanner" / "config.yaml").read_text(encoding="utf-8")
    assert "alpaca.markets" not in text
    assert "ALPACA_BASE_URL" not in text
    assert "broker_url" not in text
