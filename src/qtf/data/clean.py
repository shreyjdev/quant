"""Cleaning rules applied when turning raw candles into research data.

Raw files are never modified. Each rule returns the cleaned frame plus a note of what it
removed, so every change is visible in reports.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd


def trim_pre_listing(
    df: pd.DataFrame,
    listing_date: dt.date | None = None,
    max_gap_days: int = 60,
    min_prefix_density: float = 0.5,
) -> tuple[pd.DataFrame, str | None]:
    """Drop candles from before a security's listing.

    Kite can return scattered candles dated before a company listed (seen for MAZDOCK,
    SBICARD and 360ONE in Dec 2026), most likely from an instrument token previously used
    by another security. Those rows are not this company's prices.

    If ``listing_date`` is known (NSE ``EQUITY_L.csv``), everything before it is dropped,
    unless the rows before it are dense trading history: NSE resets the listed date after
    an ISIN change (e.g. a face-value split), so a dense prefix means the date is not a
    true first listing and is ignored.
    Otherwise a heuristic finds the last gap longer than ``max_gap_days`` that is preceded by
    sparse data (fewer than ``min_prefix_density`` of business days covered) and cuts there.
    """
    if df.empty:
        return df, None
    dates = pd.to_datetime(df["date"])
    if listing_date is not None:
        cut = pd.Timestamp(listing_date)
        if dates.dt.tz is not None:
            cut = cut.tz_localize(dates.dt.tz)
        keep = dates >= cut
        dropped = int((~keep).sum())
        if not dropped:
            return df, None
        # Density of the ~3 months just before the listing date: a real new listing has
        # (almost) nothing there; a re-dated old listing trades normally.
        window_start = cut - pd.Timedelta(days=90)
        recent = int(((dates >= window_start) & (dates < cut)).sum())
        span = len(pd.bdate_range(window_start.date(), (cut - pd.Timedelta(days=1)).date()))
        if span and recent / span >= min_prefix_density:
            # Dense trading history before the "listing" date means the date was reset
            # (NSE re-dates EQUITY_L after an ISIN change, e.g. NESTLEIND's 2023 split),
            # not that the company was unlisted. Keep the history; fall through to the
            # sparse-prefix heuristic, which still catches stray candles.
            out, note = trim_pre_listing(df, None, max_gap_days, min_prefix_density)
            ignored = f"listing date {listing_date} ignored: dense history before it"
            return out, f"{ignored}; {note}" if note else ignored
        note = f"dropped {dropped} rows before listing {listing_date}"
        return df.loc[keep].reset_index(drop=True), note

    gaps = dates.diff().dt.days
    for i in reversed(gaps.index[gaps > max_gap_days].tolist()):
        prefix = dates.iloc[:i]
        span_bdays = len(pd.bdate_range(prefix.min().date(), prefix.max().date()))
        if span_bdays and len(prefix) / span_bdays < min_prefix_density:
            note = (
                f"dropped {len(prefix)} sparse rows before {dates.iloc[i].date()} "
                f"(heuristic; listing date unknown)"
            )
            return df.iloc[i:].reset_index(drop=True), note
    return df, None


def load_listing_dates(path: str) -> dict[str, dt.date]:
    """Read NSE's EQUITY_L.csv (columns ``SYMBOL`` and ``DATE OF LISTING``)."""
    raw = pd.read_csv(path)
    raw.columns = [c.strip().upper() for c in raw.columns]
    listed = pd.to_datetime(raw["DATE OF LISTING"].str.strip(), format="%d-%b-%Y", errors="coerce")
    out: dict[str, dt.date] = {}
    for sym, d in zip(raw["SYMBOL"].str.strip().str.upper(), listed, strict=True):
        if pd.notna(d):
            out[sym] = d.date()
    return out
