"""Done-when (T1): the live smoke test is skipped when the API keys are absent."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / "tests" / "live" / "test_live_smoke.py"


def test_live_smoke_is_skipped_without_keys() -> None:
    assert LIVE.exists()
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"MASSIVE_API_KEY", "FINNHUB_API_KEY"} and not k.startswith("COV_CORE")
    }
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "pytest",
            str(LIVE),
            "-q",
            "-rs",
            "-p",
            "no:cacheprovider",
            "--no-cov",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert "2 skipped" in out, out
    assert "passed" not in out
    assert "MASSIVE_API_KEY not set" in out
    assert "FINNHUB_API_KEY not set" in out


def test_live_tests_are_marked_live() -> None:
    text = LIVE.read_text(encoding="utf-8")
    assert "pytest.mark.live" in text
    assert "pytest.mark.enable_socket" in text
