"""scanner/app/config.py: config.yaml loader (SPEC §2.1 'Config', CLAUDE.md 'no magic numbers')."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from scanner.app.config import DEFAULT_CONFIG_PATH, ConfigError, load_config

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_default_path_is_the_package_config_yaml() -> None:
    assert DEFAULT_CONFIG_PATH.is_absolute()
    assert (REPO_ROOT / "scanner" / "config.yaml").resolve() == DEFAULT_CONFIG_PATH


def test_load_default_equals_raw_yaml() -> None:
    raw = yaml.safe_load((REPO_ROOT / "scanner" / "config.yaml").read_text(encoding="utf-8"))
    assert load_config() == raw
    assert load_config(None) == raw


def test_load_explicit_path(tmp_path: Path) -> None:
    path = tmp_path / "c.yaml"
    path.write_text("universe:\n  min_price: '10'\n", encoding="utf-8")
    assert load_config(path) == {"universe": {"min_price": "10"}}


def test_missing_file_raises_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


@pytest.mark.parametrize("body", ["- a\n- b\n", "42\n", "just a string\n", ""])
def test_non_mapping_top_level_raises_config_error(tmp_path: Path, body: str) -> None:
    path = tmp_path / "c.yaml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_invalid_yaml_raises_config_error(tmp_path: Path) -> None:
    path = tmp_path / "c.yaml"
    path.write_text("a: [unclosed\n", encoding="utf-8")
    # Fail closed; the interface does not pin the exception type for malformed YAML.
    with pytest.raises((ConfigError, yaml.YAMLError)):
        load_config(path)


def test_config_error_is_an_exception() -> None:
    assert issubclass(ConfigError, Exception)
