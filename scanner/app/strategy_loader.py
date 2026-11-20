"""Loads strategy and feeder plugins from config (SPEC §6.2).

Key `<pack>.<name>` -> module `<base_package>.<pack>.<name>`, attribute `PLUGIN`.
Adding a strategy needs only its module and a config entry.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from typing import Any

from scanner.core.strategies.base import FeederPlugin, State, StrategyPlugin
from scanner.core.strategies.registry import Registry, StrategyConfigError, parse_states

DEFAULT_BASE = "scanner.core.strategies"


def _import_plugin(module_name: str, label: str) -> Any:
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise StrategyConfigError(f"{label}: cannot import {module_name}: {exc}") from exc
    if not hasattr(module, "PLUGIN"):
        raise StrategyConfigError(f"{label}: {module_name} has no PLUGIN")
    return module.PLUGIN


def plugin_config(cfg: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    node: Any = cfg
    for part in key.split("."):
        if not isinstance(node, Mapping) or part not in node:
            raise StrategyConfigError(f"{key}: no config section at {key}")
        node = node[part]
    if not isinstance(node, Mapping):
        raise StrategyConfigError(f"{key}: config section is not a mapping")
    return node


def load_registry(cfg: Mapping[str, Any], base_package: str = DEFAULT_BASE) -> Registry:
    states = parse_states(cfg["strategies"])  # unknown/LIVE states fail before any import
    plugins: dict[str, StrategyPlugin] = {}
    for key, state in states.items():
        if state is State.PARKED:
            continue  # not run; never imported (§6.2)
        pack, _, name = key.partition(".")
        if not pack or not name:
            raise StrategyConfigError(f"strategy {key}: key must be <pack>.<name>")
        plugin = _import_plugin(f"{base_package}.{pack}.{name}", f"strategy {key}")
        if not isinstance(plugin, StrategyPlugin):
            raise StrategyConfigError(f"strategy {key}: PLUGIN is not a StrategyPlugin")
        if plugin.key != key:
            raise StrategyConfigError(f"strategy {key}: PLUGIN.key is {plugin.key!r}")
        plugins[key] = plugin
    feeders: dict[str, FeederPlugin] = {}
    for name in cfg.get("feeders") or {}:
        feeder = _import_plugin(f"{base_package}.feeders.{name}", f"feeder {name}")
        if not isinstance(feeder, FeederPlugin):
            raise StrategyConfigError(f"feeder {name}: PLUGIN is not a FeederPlugin")
        feeders[f"feeders.{name}"] = feeder
    return Registry(plugins=plugins, states=states, feeders=feeders)
