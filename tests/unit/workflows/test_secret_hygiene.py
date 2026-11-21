"""§22 hygiene: env and key files stay untracked, and tracked files hold no real tokens.

Fake keys inside tests/ are allowed. This file's own patterns are not scanned.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SELF = Path(__file__).resolve()

ALLOWED_ENV = {".env.example", ".env.sample", ".env.template"}
SECRET_FILE = re.compile(r"(^\.env(\..+)?$)|(\.(pem|key|p12|pfx)$)|(^id_(rsa|dsa|ecdsa|ed25519)$)")
SECRET_PATTERNS = {
    "private key block": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "OpenAI/Anthropic-style key": re.compile(r"\bsk-(ant-|proj-)?[A-Za-z0-9_-]{32,}\b"),
    "Telegram bot token": re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"),
    "Stripe live key": re.compile(r"\b(sk|rk)_live_[A-Za-z0-9]{20,}\b"),
}
SKIP_SUFFIXES = {
    ".lock",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".woff",
    ".woff2",
}


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    return subprocess.run(  # noqa: S603 - git path comes from shutil.which, args are fixed
        [git, *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


def _tracked_files() -> list[Path]:
    result = _git("ls-files", "-z")
    if result.returncode != 0:
        pytest.skip("not a git repository")
    return [ROOT / path for path in result.stdout.split("\0") if path]


def test_no_secret_files_tracked() -> None:
    bad = [
        str(path.relative_to(ROOT))
        for path in _tracked_files()
        if SECRET_FILE.search(path.name) and path.name not in ALLOWED_ENV
    ]
    assert not bad, f"Secret files are tracked (remove them and rotate): {bad}"


@pytest.mark.parametrize(
    "path",
    [".env", ".env.local", ".env.production", "server.pem", "server.key", "id_rsa", "id_ed25519"],
)
def test_gitignore_covers_secret_files(path: str) -> None:
    _tracked_files()
    assert _git("check-ignore", "-q", "--no-index", path).returncode == 0, (
        f".gitignore does not cover {path}"
    )


def test_env_example_not_ignored() -> None:
    """Check from the real repo root.

    Mutmut runs tests with ROOT under ``mutants/``, and that whole tree is
    gitignored, so a cwd there would make every path look ignored.
    """
    _tracked_files()
    top = _git("rev-parse", "--show-toplevel")
    if top.returncode != 0:
        pytest.skip("not a git repository")
    git = shutil.which("git")
    assert git is not None
    # Keep trailing path characters; only drop the newline git prints.
    repo_root = top.stdout.rstrip("\n\r")
    ignored = (
        subprocess.run(  # noqa: S603
            [git, "check-ignore", "-q", "--no-index", ".env.example"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        ).returncode
        == 0
    )
    assert not ignored, ".env.example must stay committable"


def test_gitleaks_config_allows_fake_test_keys_only() -> None:
    """Read from the real repo root — mutmut's ROOT is under ``mutants/``."""
    top = _git("rev-parse", "--show-toplevel")
    if top.returncode != 0:
        pytest.skip("not a git repository")
    # Keep trailing path characters; only drop the newline git prints.
    path = Path(top.stdout.rstrip("\n\r")) / ".gitleaks.toml"
    text = path.read_text(encoding="utf-8")
    assert "useDefault = true" in text
    assert "tests/" in text


def test_no_secret_patterns_in_tracked_files() -> None:
    findings: list[str] = []
    for path in _tracked_files():
        if path.resolve() == SELF or path.suffix.lower() in SKIP_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for name, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                findings.append(f"{path.relative_to(ROOT)}: {name}")
    assert not findings, f"Possible secrets in tracked files (rotate if real): {findings}"
