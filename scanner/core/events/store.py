"""Append-only event buffer helpers (SPEC §15). Pure — no filesystem."""

from __future__ import annotations


def append_line(buffer: list[str], line: str) -> None:
    buffer.append(line)


def read_lines(buffer: list[str]) -> list[str]:
    return list(buffer)
