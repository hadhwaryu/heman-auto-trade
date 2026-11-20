"""Raises on import: proves PARKED strategies are never imported (T3)."""

raise RuntimeError("dummy.exploding was imported; PARKED strategies must never be imported")
