"""Local market-data store.

Layout under ``QTF_DATA_DIR`` (default ``./data``):

- ``raw/candles/<interval>/<exchange>/<tradingsymbol>__<token>.parquet``: candles as
  received from the broker, merged idempotently on ``date``.
- ``raw/instruments/<YYYY-MM-DD>.parquet``: one instrument-master snapshot per day, so
  contract details (lot size, expiry, tokens) are known as they were on each date.

Raw files are written only by ingestion. Research reads them and writes to ``clean/`` or
``derived/``.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path

import pandas as pd

_SAFE = re.compile(r"[^A-Za-z0-9_-]")  # no dots or slashes: no path traversal


def data_root() -> Path:
    return Path(os.environ.get("QTF_DATA_DIR", "data")).resolve()


def _safe(name: str) -> str:
    return _SAFE.sub("_", name)


class CandleStore:
    def __init__(self, root: Path | None = None, layer: str = "raw") -> None:
        if layer not in ("raw", "clean"):
            raise ValueError("layer must be 'raw' or 'clean'")
        self.root = (root or data_root()) / layer / "candles"

    def path(self, interval: str, exchange: str, tradingsymbol: str, token: int) -> Path:
        return self.root / interval / _safe(exchange) / f"{_safe(tradingsymbol)}__{token}.parquet"

    def read(self, interval: str, exchange: str, tradingsymbol: str, token: int) -> pd.DataFrame:
        p = self.path(interval, exchange, tradingsymbol, token)
        return pd.read_parquet(p) if p.exists() else pd.DataFrame()

    def last_date(
        self, interval: str, exchange: str, tradingsymbol: str, token: int
    ) -> dt.date | None:
        df = self.read(interval, exchange, tradingsymbol, token)
        return None if df.empty else pd.Timestamp(df["date"].max()).date()

    def write(
        self, df: pd.DataFrame, interval: str, exchange: str, tradingsymbol: str, token: int
    ) -> None:
        """Replace the whole series (used for derived layers, never for raw ingestion)."""
        p = self.path(interval, exchange, tradingsymbol, token)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        df.reset_index(drop=True).to_parquet(tmp, index=False)
        tmp.replace(p)

    def upsert(
        self, df: pd.DataFrame, interval: str, exchange: str, tradingsymbol: str, token: int
    ) -> int:
        """Merge new candles; a re-fetched date replaces the stored one. Returns rows stored."""
        if df.empty:
            return len(self.read(interval, exchange, tradingsymbol, token))
        p = self.path(interval, exchange, tradingsymbol, token)
        p.parent.mkdir(parents=True, exist_ok=True)
        old = self.read(interval, exchange, tradingsymbol, token)
        merged = pd.concat([old, df], ignore_index=True) if not old.empty else df
        merged = merged.drop_duplicates(subset="date", keep="last").sort_values("date")
        tmp = p.with_suffix(".tmp")
        merged.reset_index(drop=True).to_parquet(tmp, index=False)
        tmp.replace(p)  # atomic: a crash never leaves a half-written file
        return len(merged)


class InstrumentSnapshots:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or data_root()) / "raw" / "instruments"

    def save(self, rows: list[dict[str, object]], on: dt.date) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.root / f"{on.isoformat()}.parquet"
        df = pd.DataFrame(rows)
        for col in ("expiry",):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors="coerce")
        df.to_parquet(p, index=False)
        return p

    def available(self) -> list[dt.date]:
        return sorted(dt.date.fromisoformat(p.stem) for p in self.root.glob("*.parquet"))

    def as_of(self, on: dt.date) -> pd.DataFrame:
        """Latest snapshot taken on or before ``on`` (point-in-time view)."""
        dates = [d for d in self.available() if d <= on]
        if not dates:
            raise LookupError(f"no instrument snapshot on or before {on}")
        return pd.read_parquet(self.root / f"{dates[-1].isoformat()}.parquet")
