import datetime as dt

import pandas as pd

from qtf.data.clean import load_listing_dates, trim_pre_listing
from qtf.data.validate import special_sessions, validate_candles
from tests.test_store_validate import candles


def _with_stray_prefix() -> pd.DataFrame:
    stray = ["2017-12-01", "2018-01-02", "2018-03-01", "2018-07-02"]  # monthly junk
    real = pd.bdate_range("2020-10-12", "2020-12-31").strftime("%Y-%m-%d").tolist()
    return candles(stray + real)


def test_trim_with_known_listing_date() -> None:
    out, note = trim_pre_listing(_with_stray_prefix(), dt.date(2020, 10, 12))
    assert out["date"].min().date() == dt.date(2020, 10, 12)
    assert note == "dropped 4 rows before listing 2020-10-12"


def test_trim_heuristic_finds_sparse_prefix() -> None:
    out, note = trim_pre_listing(_with_stray_prefix())
    assert out["date"].min().date() == dt.date(2020, 10, 12)
    assert note and "heuristic" in note


def test_trim_keeps_dense_history_with_a_suspension() -> None:
    days = pd.bdate_range("2019-01-01", "2019-12-31").strftime("%Y-%m-%d").tolist()
    days += pd.bdate_range("2020-06-01", "2020-12-31").strftime("%Y-%m-%d").tolist()
    df = candles(days)
    out, note = trim_pre_listing(df)
    assert note is None and len(out) == len(df)


def test_load_listing_dates(tmp_path) -> None:
    p = tmp_path / "EQUITY_L.csv"
    p.write_text(
        "SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING\nMAZDOCK,Mazagon,EQ,12-OCT-2020\n"
    )
    assert load_listing_dates(str(p)) == {"MAZDOCK": dt.date(2020, 10, 12)}


def test_special_sessions_are_notes_not_issues() -> None:
    ref = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-06", "2024-01-08"])  # 6th: Sat
    stocks = [candles(["2024-01-01", "2024-01-02", "2024-01-08"]) for _ in range(9)]
    stocks.append(candles(["2024-01-01", "2024-01-02", "2024-01-06", "2024-01-08"]))
    special = special_sessions(stocks, ref)
    assert [d.date() for d in special] == [dt.date(2024, 1, 6)]
    rep = validate_candles(stocks[0], ref, special)
    assert rep.ok and rep.notes == {"missing_special_session": ["2024-01-06"]}
