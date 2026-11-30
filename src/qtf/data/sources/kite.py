"""Read-only Kite Connect access: daily login and historical candles.

Only data methods are exposed. :class:`ReadOnlyKite` wraps the SDK client and refuses
anything else, so code in the data layer cannot place, modify or cancel orders, GTTs or
alerts even by mistake. Order placement will live in ``qtf.execution`` behind an approval
record.

Credentials: ``KITE_API_KEY`` and ``KITE_API_SECRET`` come from the environment (a local,
git-ignored ``.env``). The daily access token is cached outside the repository at
``~/.qtf/kite_session.json`` with owner-only permissions.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import stat
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
SESSION_FILE = Path.home() / ".qtf" / "kite_session.json"

# Maximum span of one historical request, in calendar days, by interval (Kite limits).
MAX_DAYS_PER_REQUEST: dict[str, int] = {
    "minute": 60,
    "3minute": 100,
    "5minute": 100,
    "10minute": 100,
    "15minute": 200,
    "30minute": 200,
    "60minute": 400,
    "day": 2000,
}

CANDLE_COLUMNS = ["date", "open", "high", "low", "close", "volume", "oi"]


class KiteAuthError(RuntimeError):
    """No valid session: run ``qtf login``."""


class _KiteClient(Protocol):
    def historical_data(
        self,
        instrument_token: int,
        from_date: dt.datetime,
        to_date: dt.datetime,
        interval: str,
        continuous: bool = ...,
        oi: bool = ...,
    ) -> list[dict[str, Any]]: ...

    def instruments(self, exchange: str | None = ...) -> list[dict[str, Any]]: ...


# --------------------------------------------------------------------------- session


@dataclass(frozen=True)
class KiteSession:
    api_key: str
    access_token: str
    created_at: dt.datetime  # IST

    def expires_at(self) -> dt.datetime:
        """Kite tokens expire around 06:00 IST on the day after login."""
        nxt = (self.created_at + dt.timedelta(days=1)).date()
        if self.created_at.time() < dt.time(6, 0):
            nxt = self.created_at.date()
        return dt.datetime.combine(nxt, dt.time(6, 0), tzinfo=IST)

    def is_valid(self, now: dt.datetime | None = None) -> bool:
        now = now or dt.datetime.now(IST)
        return now < self.expires_at()


def credentials_from_env() -> tuple[str, str]:
    key, secret = os.environ.get("KITE_API_KEY"), os.environ.get("KITE_API_SECRET")
    if not key or not secret:
        raise KiteAuthError("KITE_API_KEY and KITE_API_SECRET must be set (see .env.example)")
    return key, secret


def request_token_from(redirect: str) -> str:
    """Accept either the full redirect URL or the bare request_token."""
    if "request_token=" not in redirect:
        token = redirect.strip()
        if not token.isalnum():
            raise ValueError("expected the redirect URL or the request_token value")
        return token
    values = parse_qs(urlparse(redirect.strip()).query).get("request_token")
    if not values:
        raise ValueError("no request_token in the URL")
    return values[0]


def save_session(session: KiteSession, path: Path = SESSION_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, stat.S_IRWXU)
    payload = {
        "api_key": session.api_key,
        "access_token": session.access_token,
        "created_at": session.created_at.isoformat(),
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w") as f:
        json.dump(payload, f)


def load_session(path: Path = SESSION_FILE, now: dt.datetime | None = None) -> KiteSession:
    if not path.exists():
        raise KiteAuthError("no saved Kite session; run `qtf login`")
    raw = json.loads(path.read_text())
    session = KiteSession(
        api_key=raw["api_key"],
        access_token=raw["access_token"],
        created_at=dt.datetime.fromisoformat(raw["created_at"]),
    )
    if not session.is_valid(now):
        raise KiteAuthError("Kite session expired (tokens end ~06:00 IST); run `qtf login`")
    return session


# --------------------------------------------------------------------------- client


class ReadOnlyKite:
    """Facade over the Kite SDK exposing data calls only."""

    _ALLOWED = frozenset({"historical_data", "instruments", "quote", "ltp", "ohlc", "profile"})

    def __init__(self, client: Any, min_interval_s: float = 0.35) -> None:
        self._client = client
        self._min_interval_s = min_interval_s  # Kite historical API: about 3 requests/second
        self._last_call = 0.0

    @classmethod
    def from_saved_session(cls) -> ReadOnlyKite:
        from kiteconnect import KiteConnect  # optional dependency: pip install -e ".[broker]"

        session = load_session()
        client = KiteConnect(api_key=session.api_key)
        client.set_access_token(session.access_token)
        return cls(client)

    def __getattr__(self, name: str) -> Callable[..., Any]:
        if name not in self._ALLOWED:
            raise PermissionError(f"{name!r} is not a read-only data call")
        method: Callable[..., Any] = getattr(self._client, name)

        def throttled(*args: Any, **kwargs: Any) -> Any:
            wait = self._min_interval_s - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
            return method(*args, **kwargs)

        return throttled


def date_windows(start: dt.date, end: dt.date, interval: str) -> Iterator[tuple[dt.date, dt.date]]:
    """Split [start, end] into non-overlapping windows within Kite's per-request limit."""
    if interval not in MAX_DAYS_PER_REQUEST:
        raise ValueError(f"unknown interval {interval!r}")
    if end < start:
        raise ValueError("end before start")
    span = dt.timedelta(days=MAX_DAYS_PER_REQUEST[interval] - 1)
    cur = start
    while cur <= end:
        stop = min(cur + span, end)
        yield cur, stop
        cur = stop + dt.timedelta(days=1)


def fetch_candles(
    kite: Any,
    instrument_token: int,
    start: dt.date,
    end: dt.date,
    interval: str = "day",
    oi: bool = False,
    continuous: bool = False,
    retries: int = 3,
) -> pd.DataFrame:
    """Fetch candles over any span, stitching windows and dropping boundary duplicates.

    Missing candles stay missing: nothing is filled or interpolated here.
    """
    frames: list[pd.DataFrame] = []
    for a, b in date_windows(start, end, interval):
        rows: list[dict[str, Any]] = []
        for attempt in range(retries):
            try:
                rows = kite.historical_data(
                    instrument_token,
                    dt.datetime.combine(a, dt.time(0, 0)),
                    dt.datetime.combine(b, dt.time(23, 59, 59)),
                    interval,
                    continuous=continuous,
                    oi=oi,
                )
                break
            except Exception as exc:  # network errors and HTTP 429 from the SDK
                if attempt == retries - 1:
                    raise RuntimeError(
                        f"historical fetch failed for {instrument_token} {a}..{b}"
                    ) from exc
                time.sleep(2**attempt)
        if rows:
            frames.append(pd.DataFrame(rows))
    if not frames:
        return pd.DataFrame(columns=CANDLE_COLUMNS)
    df = pd.concat(frames, ignore_index=True)
    if "oi" not in df.columns:
        df["oi"] = 0
    df["date"] = pd.to_datetime(df["date"])
    if df["date"].dt.tz is None:
        df["date"] = df["date"].dt.tz_localize(IST)
    else:
        df["date"] = df["date"].dt.tz_convert(IST)
    df = df[CANDLE_COLUMNS].drop_duplicates(subset="date").sort_values("date")
    return df.reset_index(drop=True)
