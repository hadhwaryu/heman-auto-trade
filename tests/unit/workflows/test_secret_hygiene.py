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
    # Always lock the gitignore negation (works under mutmut's gitignored mutants/ cwd).
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env.*" in text
    assert "!.env.example" in text
    # mutmut runs pytest inside mutants/, which .gitignore ignores entirely, so
    # check-ignore on any path under that cwd is true and this assertion is meaningless.
    if ROOT.name == "mutants":
        return
    _tracked_files()
    ignored = _git("check-ignore", "-q", "--no-index", ".env.example").returncode == 0
    assert not ignored, ".env.example must stay committable"


def test_gitleaks_config_allows_fake_test_keys_only() -> None:
    path = ROOT / ".gitleaks.toml"
    if not path.is_file():
        pytest.skip("gitleaks config not copied into mutmut working tree")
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
