"""Candle validation. Checks report problems; they never repair or fill data."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class ValidationReport:
    rows: int
    issues: dict[str, list[str]] = field(default_factory=dict)
    notes: dict[str, list[str]] = field(default_factory=dict)  # expected, not problems

    def add(self, check: str, detail: str) -> None:
        self.issues.setdefault(check, []).append(detail)

    @property
    def ok(self) -> bool:
        return not self.issues

    def summary(self) -> str:
        notes = "".join(f" (note: {k} {len(v)})" for k, v in sorted(self.notes.items()))
        if self.ok:
            return f"{self.rows} rows, no issues{notes}"
        parts = [f"{k}: {len(v)}" for k, v in sorted(self.issues.items())]
        return f"{self.rows} rows, " + ", ".join(parts) + notes


def _naive_days(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Calendar days in IST, timezone dropped, so aware and naive inputs compare."""
    if idx.tz is not None:
        idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
    return idx.normalize().unique()


def validate_candles(
    df: pd.DataFrame,
    reference_dates: pd.DatetimeIndex | None = None,
    special_dates: pd.DatetimeIndex | None = None,
    max_abs_return: float = 0.25,
    expect_volume: bool = True,
) -> ValidationReport:
    """Validate daily or intraday candles.

    reference_dates: trading days of a reference series (e.g. NIFTY 50) used to detect
    missing sessions. Muhurat sessions on weekends are legitimate and come from it too.
    special_dates: reference dates that most of the universe lacks (special weekend, Budget
    and Muhurat sessions where the index has a candle but stocks do not); a series missing
    one of these is recorded as a note, not an issue. See :func:`special_sessions`.
    max_abs_return: close-to-close moves beyond this are flagged for a corporate-action
    or bad-tick check, not removed.
    """
    rep = ValidationReport(rows=len(df))
    if df.empty:
        rep.add("empty", "no rows")
        return rep

    dup = df["date"].duplicated()
    for d in df.loc[dup, "date"]:
        rep.add("duplicate_timestamp", str(d))
    if not df["date"].is_monotonic_increasing:
        rep.add("unsorted", "dates not increasing")

    price = df[["open", "high", "low", "close"]]
    for d in df.loc[(price <= 0).any(axis=1), "date"]:
        rep.add("non_positive_price", str(d))
    bad_hl = (df["high"] < df[["open", "close", "low"]].max(axis=1)) | (
        df["low"] > df[["open", "close", "high"]].min(axis=1)
    )
    for d in df.loc[bad_hl, "date"]:
        rep.add("ohlc_inconsistent", str(d))
    if expect_volume:
        for d in df.loc[df["volume"] < 0, "date"]:
            rep.add("negative_volume", str(d))

    ret = df["close"].pct_change().abs()
    for d, r in zip(df.loc[ret > max_abs_return, "date"], ret[ret > max_abs_return], strict=True):
        rep.add("large_move", f"{d} {r:.1%}")

    if reference_dates is not None and len(df) > 1:
        days = _naive_days(pd.DatetimeIndex(df["date"]))
        ref = _naive_days(pd.DatetimeIndex(reference_dates))
        window = ref[(ref >= days.min()) & (ref <= days.max())]
        special = _naive_days(special_dates) if special_dates is not None else window[:0]
        for d in window.difference(days):
            if d in special:
                rep.notes.setdefault("missing_special_session", []).append(str(d.date()))
            else:
                rep.add("missing_session", str(d.date()))
    return rep


def special_sessions(
    series: list[pd.DataFrame], reference_dates: pd.DatetimeIndex, min_share_missing: float = 0.8
) -> pd.DatetimeIndex:
    """Reference dates that at least ``min_share_missing`` of the series (among those already
    listed on that date) lack. These are calendar quirks of the reference index, not gaps."""
    ref = _naive_days(pd.DatetimeIndex(reference_dates))
    listed = pd.Series(0, index=ref)
    present = pd.Series(0, index=ref)
    for df in series:
        if df.empty:
            continue
        days = _naive_days(pd.DatetimeIndex(df["date"]))
        alive = (ref >= days.min()) & (ref <= days.max())
        listed[alive] += 1
        present[ref.isin(days)] += 1
    share_missing = 1 - present / listed.where(listed > 0)
    return pd.DatetimeIndex(share_missing[share_missing >= min_share_missing].index)
