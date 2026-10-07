"""PLUGIN without detect(): fails the FeederPlugin protocol (T3 loader failure path)."""


class NotFeeder:
    key = "feeders.notfeeder"
    code = "NOPE"


PLUGIN = NotFeeder()
