"""PLUGIN.key differs from its config key (T3 loader failure path)."""

from __future__ import annotations

from tests.fixtures.plugin_pkg.dummy.echo import EchoPlugin


class WrongKey(EchoPlugin):
    key = "dummy.something_else"


PLUGIN = WrongKey()
