"""Per-job per-day run keys (SPEC §21). Prevents duplicate Telegram messages."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

_SAFE_JOB = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SCHEMA_VERSION = 1


def run_key_path(root: Path, job: str, day: date) -> Path:
    if not _SAFE_JOB.fullmatch(job):
        raise ValueError("job must be a safe path token")
    return root / "run_keys" / job / day.isoformat()


def claim_run_key(root: Path, job: str, day: date) -> bool:
    """Claim ``(job, day)``. Return True on first claim, False if already claimed."""
    path = run_key_path(root, job, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = path.open("x", encoding="utf-8")
    except FileExistsError:
        return False
    with fd:
        payload = {"schema_version": SCHEMA_VERSION, "job": job, "day": day.isoformat()}
        fd.write(json.dumps(payload, indent=2) + "\n")
    return True
