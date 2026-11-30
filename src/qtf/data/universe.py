"""Trading universes.

A universe file is a CSV under ``config/universe/`` with at least a ``symbol`` column
(NSE tradingsymbol). NSE's index constituent downloads (column ``Symbol``) are accepted
as-is.

Survivorship: NSE publishes *current* constituents only. A universe built from today's
list and used for past dates is biased toward survivors. Until point-in-time membership is
reconstructed from NSE index-change notices, any backtest on such a universe must say so.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from qtf.config import DEFAULT_CONFIG_DIR

UNIVERSE_DIR = DEFAULT_CONFIG_DIR / "universe"


def load_universe(name_or_path: str) -> list[str]:
    p = Path(name_or_path)
    if not p.suffix:
        p = UNIVERSE_DIR / f"{name_or_path}.csv"
    df = pd.read_csv(p)
    cols = {c.strip().lower(): c for c in df.columns}
    if "symbol" not in cols:
        raise ValueError(f"{p} has no 'symbol' column")
    symbols = df[cols["symbol"]].astype(str).str.strip().str.upper()
    out = sorted(set(symbols[symbols != ""]))
    if not out:
        raise ValueError(f"{p} lists no symbols")
    return out
