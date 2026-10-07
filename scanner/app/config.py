"""Loads scanner/config.yaml: every threshold, risk and strategy-state setting (SPEC §2.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH: Path = (Path(__file__).resolve().parent.parent / "config.yaml").resolve()


class ConfigError(Exception):
    """config.yaml is missing or malformed."""


def load_config(path: Path | None = None) -> dict[str, Any]:
    target = DEFAULT_CONFIG_PATH if path is None else path
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {target}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"config file is not valid YAML: {target}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"config top level must be a mapping: {target}")
    return data
