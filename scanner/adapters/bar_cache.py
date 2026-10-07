"""Raw daily bar cache on the `state` branch (SPEC §2.1, §21 incremental cache).

One Parquet file per session, written once and never edited: cache/bars/YYYY/MM/DD.parquet.
Splits, ticker changes and reference data live in cache/meta.json; split adjustment is
applied when history is read (core.data.splits).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

META_SCHEMA_VERSION = 1


def default_meta() -> dict[str, Any]:
    return {
        "schema_version": META_SCHEMA_VERSION,
        "splits": [],
        "ticker_changes": [],
        "reference": {},
        "last_split_check": None,
    }


class BarCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._bars = root / "cache" / "bars"
        self._meta = root / "cache" / "meta.json"
        self._staging = root / "cache" / "staging"

    def day_path(self, d: date) -> Path:
        return self._bars / f"{d:%Y}" / f"{d:%m}" / f"{d:%d}.parquet"

    def has_day(self, d: date) -> bool:
        return self.day_path(d).exists()

    def write_day(self, d: date, df: pd.DataFrame) -> None:
        path = self.day_path(d)
        if path.exists():
            raise FileExistsError(f"cached bars for {d} already exist and are immutable")
        path.parent.mkdir(parents=True, exist_ok=True)
        df.reset_index(drop=True).to_parquet(path, index=False)

    def read_days(self, days: Sequence[date]) -> pd.DataFrame:
        frames = []
        for d in sorted(days):
            path = self.day_path(d)
            if not path.exists():
                raise FileNotFoundError(f"no cached bars for {d}")
            frames.append(pd.read_parquet(path))
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    # Staging: bootstrap's fetched-but-not-yet-stamped days. Unlike the cache, it is
    # mutable and is cleared once the days are committed.
    def staging_path(self, d: date) -> Path:
        return self._staging / f"{d.isoformat()}.parquet"

    def stage_day(self, d: date, df: pd.DataFrame) -> None:
        path = self.staging_path(d)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.reset_index(drop=True).to_parquet(path, index=False)

    def staged_days(self) -> list[date]:
        if not self._staging.exists():
            return []
        return sorted(date.fromisoformat(p.stem) for p in self._staging.glob("*.parquet"))

    def read_staged(self, d: date) -> pd.DataFrame:
        return pd.read_parquet(self.staging_path(d))

    def unstage(self, d: date) -> None:
        self.staging_path(d).unlink()

    def day_tickers(self, d: date) -> set[str]:
        """Tickers present on a cached day (reads only the ticker column)."""
        path = self.day_path(d) if self.has_day(d) else self.staging_path(d)
        return set(pd.read_parquet(path, columns=["ticker"])["ticker"])

    def cached_days(self) -> list[date]:
        if not self._bars.exists():
            return []
        days = []
        for path in self._bars.glob("*/*/*.parquet"):
            year, month = path.parent.parent.name, path.parent.name
            days.append(date(int(year), int(month), int(path.stem)))
        return sorted(days)

    def read_meta(self) -> dict[str, Any]:
        if not self._meta.exists():
            return default_meta()
        meta: dict[str, Any] = json.loads(self._meta.read_text(encoding="utf-8"))
        return meta

    def write_meta(self, meta: dict[str, Any]) -> None:
        self._meta.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(meta, indent=2, sort_keys=True, default=str)
        self._meta.write_text(text + "\n", encoding="utf-8")
