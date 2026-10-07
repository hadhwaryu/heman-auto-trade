"""BRK: momentum breakout (SPEC §8.1)."""

from __future__ import annotations

from scanner.core.strategies.breakout.plugin_base import BreakoutPlugin
from scanner.core.strategies.breakout.rules import evaluate_brk

PLUGIN = BreakoutPlugin("breakout.brk", "BRK", evaluate_brk)
