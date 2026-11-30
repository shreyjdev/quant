import datetime as dt

import pandas as pd
import pytest

from qtf.data.store import CandleStore, InstrumentSnapshots
from qtf.data.universe import load_universe
from qtf.data.validate import validate_candles


def candles(dates, close=None):
    n = len(dates)
    close = close or [100.0] * n
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates).tz_localize("Asia/Kolkata"),
            "open": close,
            "high": [c * 1.01 for c in close],
            "low": [c * 0.99 for c in close],
            "close": close,
            "volume": [1000] * n,
            "oi": [0] * n,
        }
    )


def test_upsert_is_idempotent_and_latest_wins(tmp_path) -> None:
    s = CandleStore(tmp_path)
    s.upsert(candles(["2024-01-01", "2024-01-02"]), "day", "NSE", "INFY", 1)
    s.upsert(candles(["2024-01-02", "2024-01-03"], [101.0, 102.0]), "day", "NSE", "INFY", 1)
    s.upsert(candles(["2024-01-02", "2024-01-03"], [101.0, 102.0]), "day", "NSE", "INFY", 1)
    df = s.read("day", "NSE", "INFY", 1)
    assert len(df) == 3
    assert df.loc[1, "close"] == 101.0
    assert s.last_date("day", "NSE", "INFY", 1) == dt.date(2024, 1, 3)


def test_store_path_is_sanitised(tmp_path) -> None:
    p = CandleStore(tmp_path).path("day", "NSE", "NIFTY 50/../x", 256265)
    assert ".." not in p.name and " " not in p.name


def test_instrument_snapshot_point_in_time(tmp_path) -> None:
    snaps = InstrumentSnapshots(tmp_path)
    snaps.save([{"tradingsymbol": "A", "lot_size": 75}], dt.date(2025, 12, 1))
    snaps.save([{"tradingsymbol": "A", "lot_size": 65}], dt.date(2026, 1, 5))
    assert snaps.as_of(dt.date(2025, 12, 31)).loc[0, "lot_size"] == 75
    assert snaps.as_of(dt.date(2026, 2, 1)).loc[0, "lot_size"] == 65
    with pytest.raises(LookupError):
        snaps.as_of(dt.date(2025, 1, 1))


def test_validation_catches_problems() -> None:
    df = candles(["2024-01-01", "2024-01-02", "2024-01-04"], [100.0, 140.0, 141.0])
    df.loc[2, "high"] = 50  # high below close
    ref = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
    rep = validate_candles(df, reference_dates=ref)
    assert set(rep.issues) == {"large_move", "ohlc_inconsistent", "missing_session"}
    assert rep.issues["missing_session"] == ["2024-01-03"]


def test_validation_clean_series() -> None:
    assert validate_candles(candles(["2024-01-01", "2024-01-02"])).ok


def test_universe_accepts_nse_format(tmp_path) -> None:
    p = tmp_path / "u.csv"
    p.write_text("Company Name,Industry,Symbol,Series\nInfosys,IT, infy ,EQ\nTCS,IT,TCS,EQ\n")
    assert load_universe(str(p)) == ["INFY", "TCS"]
