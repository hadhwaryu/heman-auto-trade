"""Lint the GitHub workflows: ci.yml enforces every §20.1 gate; setup-* per §25; §3/§21
concurrency; secrets only via env (§2.3, §22)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WF_DIR = Path(__file__).resolve().parents[3] / ".github" / "workflows"
REQUIRED = ["ci.yml", "setup-verify-apis.yml", "setup-telegram-discover.yml"]
ALL_WORKFLOWS = sorted({p.name for p in WF_DIR.glob("*.yml")} | set(REQUIRED))

SECRETS_EXPR = re.compile(r"\$\{\{\s*secrets\.([A-Za-z0-9_]+)\s*\}\}")


def _load(name: str) -> dict[str, Any]:
    path = WF_DIR / name
    assert path.exists(), f"missing workflow {path}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _on(wf: dict[str, Any]) -> Any:
    # PyYAML parses the bare key `on` as boolean True.
    return wf["on"] if "on" in wf else wf.get(True)


def _triggers(wf: dict[str, Any]) -> set[str]:
    on = _on(wf)
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return set(on)
    assert isinstance(on, dict), f"bad trigger block: {on!r}"
    return set(on)


def _steps(wf: dict[str, Any]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for job in (wf.get("jobs") or {}).values():
        steps.extend(job.get("steps") or [])
    return steps


def _runs(wf: dict[str, Any]) -> list[str]:
    return [str(s["run"]) for s in _steps(wf) if "run" in s]


def _env_blocks(wf: dict[str, Any]) -> list[dict[str, Any]]:
    blocks = [wf.get("env") or {}]
    for job in (wf.get("jobs") or {}).values():
        blocks.append(job.get("env") or {})
        for step in job.get("steps") or []:
            blocks.append(step.get("env") or {})
    return blocks


def _env_secret_refs(wf: dict[str, Any]) -> set[str]:
    refs: set[str] = set()
    for block in _env_blocks(wf):
        for value in block.values():
            refs.update(SECRETS_EXPR.findall(str(value)))
    return refs


# =========================================================================== every workflow


@pytest.mark.parametrize("name", ALL_WORKFLOWS)
def test_no_secret_expression_in_run_lines(name: str) -> None:
    for run in _runs(_load(name)):
        assert "secrets." not in run, f"{name}: secrets must reach scripts via env:, not run:"


@pytest.mark.parametrize("name", ALL_WORKFLOWS)
def test_top_level_permissions_set(name: str) -> None:
    assert "permissions" in _load(name), f"{name}: set top-level permissions"


@pytest.mark.parametrize("name", ALL_WORKFLOWS)
def test_no_continue_on_error(name: str) -> None:
    wf = _load(name)
    for job_name, job in (wf.get("jobs") or {}).items():
        assert job.get("continue-on-error") is not True, f"{name}:{job_name}"
        for step in job.get("steps") or []:
            assert step.get("continue-on-error") is not True, f"{name}:{step}"


# =========================================================================== ci.yml


def test_ci_triggers_on_pr_and_push_to_main() -> None:
    wf = _load("ci.yml")
    triggers = _triggers(wf)
    assert "pull_request" in triggers
    assert "push" in triggers
    on = _on(wf)
    push = on["push"] if isinstance(on, dict) else None
    assert isinstance(push, dict)
    assert "main" in (push.get("branches") or [])


def test_ci_uses_python_311_via_uv() -> None:
    wf = _load("ci.yml")
    text = (WF_DIR / "ci.yml").read_text(encoding="utf-8")
    uses = [str(s.get("uses", "")) for s in _steps(wf)]
    assert any("setup-uv" in u for u in uses), "install uv with astral-sh/setup-uv"
    assert "3.11" in text
    assert any("uv sync --frozen" in r for r in _runs(wf))


@pytest.mark.parametrize(
    "command",
    [
        "ruff check",
        "mypy",
        "lint-imports",
        "scripts/coverage_gate.py",
        "scripts/test_ratio.py",
        "mutmut run",
        "scripts/mutation_gate.py",
    ],
)
def test_ci_runs_every_gate(command: str) -> None:
    runs = _runs(_load("ci.yml"))
    assert any(command in r for r in runs), f"ci.yml must run `{command}`"


def test_ci_runs_pytest_with_coverage_json() -> None:
    runs = _runs(_load("ci.yml"))
    assert any("pytest" in r and "--cov" in r for r in runs)
    assert any("--cov-report=json" in r or "coverage json" in r for r in runs)


def test_ci_gate_order_tests_before_gates() -> None:
    runs = _runs(_load("ci.yml"))

    def idx(fragment: str) -> int:
        return next(i for i, r in enumerate(runs) if fragment in r)

    pytest_i = next(i for i, r in enumerate(runs) if "pytest" in r and "--cov" in r)
    assert pytest_i < idx("scripts/coverage_gate.py")
    assert idx("mutmut run") < idx("scripts/mutation_gate.py")


def test_ci_scans_full_history_for_secrets() -> None:
    """§22: a committed key fails the PR. Separate from the §20.1 gates."""
    wf = _load("ci.yml")
    job = (wf.get("jobs") or {}).get("secrets")
    assert isinstance(job, dict), "ci.yml must have a secrets job"
    checkouts = [
        step for step in (job.get("steps") or []) if "actions/checkout" in str(step.get("uses", ""))
    ]
    assert checkouts, "secrets job must check out the repo"
    assert checkouts[0].get("with", {}).get("fetch-depth") == 0
    runs = [str(step["run"]) for step in (job.get("steps") or []) if "run" in step]
    scan = next((run for run in runs if "gitleaks detect" in run), "")
    assert "--redact" in scan
    assert "--log-opts" in scan and "--all" in scan
    assert ".gitleaks.toml" in scan


# ====================================================== setup-verify-apis.yml


def test_verify_apis_manual_only() -> None:
    assert _triggers(_load("setup-verify-apis.yml")) == {"workflow_dispatch"}


def _concurrency(wf: dict[str, Any]) -> list[Any]:
    found = [wf.get("concurrency")]
    found += [job.get("concurrency") for job in (wf.get("jobs") or {}).values()]
    return [c for c in found if c is not None]


def test_verify_apis_uses_state_writer_concurrency() -> None:
    # §3/§21: every state-writing workflow shares the group, never cancelling in progress.
    conc = _concurrency(_load("setup-verify-apis.yml"))
    assert {"group": "state-writer", "cancel-in-progress": False} in conc


def test_verify_apis_runs_the_module() -> None:
    runs = _runs(_load("setup-verify-apis.yml"))
    assert any("python -m scanner.app.setup.verify_apis" in r for r in runs)


def test_verify_apis_passes_secrets_via_env() -> None:
    refs = _env_secret_refs(_load("setup-verify-apis.yml"))
    for name in (
        "MASSIVE_API_KEY", "FINNHUB_API_KEY", "ANTHROPIC_API_KEY", "ALPACA_API_KEY_ID",
        "ALPACA_API_SECRET_KEY", "TELEGRAM_BOT_TOKEN", "APPROVAL_HMAC_SECRET",
        "TELEGRAM_WEBHOOK_SECRET", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID",
        "GH_DISPATCH_TOKEN", "TELEGRAM_TEST_CHAT_ID",
    ):  # fmt: skip
        assert name in refs, f"setup-verify-apis.yml must pass {name} via env:"


def test_verify_apis_commits_report_to_state_branch() -> None:
    wf = _load("setup-verify-apis.yml")
    runs = _runs(wf)
    assert any("verify_report.json" in r for r in runs)
    checkout_state = any(str((s.get("with") or {}).get("ref", "")) == "state" for s in _steps(wf))
    git_state = any(
        re.search(r"git\s+(push|checkout|switch|worktree\s+add|fetch)[^\n]*\bstate\b", r)
        for r in runs
    )
    assert checkout_state or git_state, "report must be committed to the `state` branch"
    assert any(re.search(r"git\s+push", r) for r in runs)


def test_verify_apis_can_write_contents() -> None:
    perms = _load("setup-verify-apis.yml")["permissions"]
    assert isinstance(perms, dict)
    assert perms.get("contents") == "write"


# ====================================================== setup-telegram-discover.yml


def test_telegram_discover_manual_only() -> None:
    assert _triggers(_load("setup-telegram-discover.yml")) == {"workflow_dispatch"}


def test_telegram_discover_runs_the_module() -> None:
    runs = _runs(_load("setup-telegram-discover.yml"))
    assert any("python -m scanner.app.setup.telegram_discover" in r for r in runs)


def test_telegram_discover_gets_token_via_env() -> None:
    assert "TELEGRAM_BOT_TOKEN" in _env_secret_refs(_load("setup-telegram-discover.yml"))
