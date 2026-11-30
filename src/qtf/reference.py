"""Dated reference tables: taxes, financing terms and contract specifications.

Costs and contract rules change over time (STT rose on 2026-04-01; NIFTY's lot size moved
from 75 to 65 for expiries from 2026-01-06). Backtests must use the rule in force on the
trade date, so every lookup here takes a date and nothing is hard-coded elsewhere.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from qtf.config import DEFAULT_CONFIG_DIR


class ReferenceDataError(LookupError):
    """Raised when no rule covers the requested date or key."""


@dataclass(frozen=True)
class SttRate:
    key: str
    effective_from: dt.date
    rate: float
    payer: str


def _load_yaml(path: Path) -> Any:
    with path.open() as f:
        return yaml.safe_load(f)


def _as_date(value: Any) -> dt.date:
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value))


class SttTable:
    def __init__(self, rates: list[SttRate]) -> None:
        self._by_key: dict[str, list[SttRate]] = {}
        for r in sorted(rates, key=lambda r: r.effective_from):
            self._by_key.setdefault(r.key, []).append(r)

    @classmethod
    def load(cls, path: Path | None = None) -> SttTable:
        raw = _load_yaml(path or DEFAULT_CONFIG_DIR / "costs" / "stt.yaml")
        return cls(
            [
                SttRate(
                    key=row["key"],
                    effective_from=_as_date(row["effective_from"]),
                    rate=float(row["rate"]),
                    payer=row["payer"],
                )
                for row in raw["rates"]
            ]
        )

    def rate(self, key: str, on: dt.date) -> SttRate:
        rows = self._by_key.get(key)
        if not rows:
            raise ReferenceDataError(f"unknown STT key {key!r}")
        applicable = [r for r in rows if r.effective_from <= on]
        if not applicable:
            raise ReferenceDataError(
                f"no STT rule for {key!r} on {on}; earliest is {rows[0].effective_from}"
            )
        return applicable[-1]


class ContractSpecs:
    def __init__(self, raw: dict[str, Any]) -> None:
        self._raw = raw["underlyings"]

    @classmethod
    def load(cls, path: Path | None = None) -> ContractSpecs:
        return cls(_load_yaml(path or DEFAULT_CONFIG_DIR / "contracts" / "index_options.yaml"))

    def lot_size(self, underlying: str, expiry: dt.date) -> int:
        spec = self._raw.get(underlying)
        if spec is None:
            raise ReferenceDataError(f"unknown underlying {underlying!r}")
        rows = sorted(spec["lot_sizes"], key=lambda r: _as_date(r["first_expiry"]))
        applicable = [r for r in rows if _as_date(r["first_expiry"]) <= expiry]
        if not applicable:
            raise ReferenceDataError(f"no lot size for {underlying} expiring {expiry}")
        return int(applicable[-1]["lot_size"])
