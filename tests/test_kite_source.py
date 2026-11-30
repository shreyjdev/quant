import datetime as dt
import stat

import pandas as pd
import pytest

from qtf.data.sources import kite as k


class FakeKite:
    """Returns one candle per weekday in the requested window; records calls."""

    def __init__(self, fail_times: int = 0) -> None:
        self.calls: list[tuple[dt.datetime, dt.datetime, str]] = []
        self.fail_times = fail_times

    def historical_data(self, token, from_date, to_date, interval, continuous=False, oi=False):
        self.calls.append((from_date, to_date, interval))
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionError("boom")
        days = pd.bdate_range(from_date.date(), to_date.date())
        return [
            {
                "date": d.to_pydatetime(),
                "open": 1,
                "high": 2,
                "low": 0.5,
                "close": 1.5,
                "volume": 10,
            }
            for d in days
        ]

    def place_order(self, **kw):  # must never be reachable through ReadOnlyKite
        raise AssertionError("order placed")


def test_windows_respect_interval_limits() -> None:
    w = list(k.date_windows(dt.date(2024, 1, 1), dt.date(2024, 12, 31), "minute"))
    assert all((b - a).days + 1 <= 60 for a, b in w)
    assert w[0][0] == dt.date(2024, 1, 1) and w[-1][1] == dt.date(2024, 12, 31)
    # contiguous, no overlap
    assert all(w[i][1] + dt.timedelta(days=1) == w[i + 1][0] for i in range(len(w) - 1))


def test_windows_reject_bad_input() -> None:
    with pytest.raises(ValueError):
        list(k.date_windows(dt.date(2024, 1, 2), dt.date(2024, 1, 1), "day"))
    with pytest.raises(ValueError):
        list(k.date_windows(dt.date(2024, 1, 1), dt.date(2024, 1, 2), "2minute"))


def test_fetch_stitches_windows_without_duplicates() -> None:
    fake = FakeKite()
    df = k.fetch_candles(fake, 1, dt.date(2024, 1, 1), dt.date(2024, 6, 30), "minute")
    assert len(fake.calls) == 4
    assert df["date"].is_unique and df["date"].is_monotonic_increasing
    assert str(df["date"].dt.tz) == "Asia/Kolkata"
    assert list(df.columns) == k.CANDLE_COLUMNS


def test_fetch_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    df = k.fetch_candles(FakeKite(fail_times=2), 1, dt.date(2024, 1, 1), dt.date(2024, 1, 5))
    assert len(df) == 5


def test_fetch_gives_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        k.fetch_candles(FakeKite(fail_times=5), 1, dt.date(2024, 1, 1), dt.date(2024, 1, 5))


def test_read_only_facade_blocks_trading_calls() -> None:
    ro = k.ReadOnlyKite(FakeKite(), min_interval_s=0)
    assert ro.historical_data(1, dt.datetime(2024, 1, 1), dt.datetime(2024, 1, 1), "day")
    for name in ("place_order", "modify_order", "cancel_order", "place_gtt", "generate_session"):
        with pytest.raises(PermissionError):
            getattr(ro, name)


@pytest.mark.parametrize(
    ("created", "expires"),
    [
        (dt.datetime(2026, 12, 1, 8, 30), dt.datetime(2026, 12, 2, 6, 0)),
        (dt.datetime(2026, 12, 1, 23, 0), dt.datetime(2026, 12, 2, 6, 0)),
        (dt.datetime(2026, 12, 1, 2, 0), dt.datetime(2026, 12, 1, 6, 0)),
    ],
)
def test_session_expiry(created: dt.datetime, expires: dt.datetime) -> None:
    s = k.KiteSession("key", "tok", created.replace(tzinfo=k.IST))
    assert s.expires_at() == expires.replace(tzinfo=k.IST)


def test_session_roundtrip_is_owner_only(tmp_path) -> None:
    p = tmp_path / "s" / "session.json"
    now = dt.datetime(2026, 12, 1, 9, 0, tzinfo=k.IST)
    k.save_session(k.KiteSession("key", "tok", now), p)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert k.load_session(p, now=now).access_token == "tok"
    with pytest.raises(k.KiteAuthError):
        k.load_session(p, now=now + dt.timedelta(days=1))


def test_request_token_parsing() -> None:
    url = "http://127.0.0.1/?action=login&type=login&status=success&request_token=abc123XYZ"
    assert k.request_token_from(url) == "abc123XYZ"
    assert k.request_token_from(" abc123XYZ ") == "abc123XYZ"
    with pytest.raises(ValueError):
        k.request_token_from("http://127.0.0.1/?status=fail")
