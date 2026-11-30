import datetime as dt

import pytest

from qtf.reference import ContractSpecs, ReferenceDataError, SttTable


@pytest.fixture(scope="module")
def stt() -> SttTable:
    return SttTable.load()


@pytest.mark.parametrize(
    ("on", "expected"),
    [
        (dt.date(2026, 3, 31), 0.0010),  # last day of old rate
        (dt.date(2026, 4, 1), 0.0015),  # Finance Act 2026 rate
        (dt.date(2026, 11, 30), 0.0015),
    ],
)
def test_option_sale_stt_by_date(stt: SttTable, on: dt.date, expected: float) -> None:
    assert stt.rate("option_sale_premium", on).rate == pytest.approx(expected)


def test_futures_stt_change(stt: SttTable) -> None:
    assert stt.rate("futures_sale", dt.date(2026, 3, 31)).rate == pytest.approx(0.0002)
    assert stt.rate("futures_sale", dt.date(2026, 4, 1)).rate == pytest.approx(0.0005)


def test_stt_before_table_start_raises(stt: SttTable) -> None:
    with pytest.raises(ReferenceDataError):
        stt.rate("option_sale_premium", dt.date(2020, 1, 1))


def test_unknown_stt_key_raises(stt: SttTable) -> None:
    with pytest.raises(ReferenceDataError):
        stt.rate("crypto", dt.date(2026, 1, 1))


def test_nifty_lot_size_switch() -> None:
    specs = ContractSpecs.load()
    assert specs.lot_size("NIFTY", dt.date(2025, 12, 30)) == 75
    assert specs.lot_size("NIFTY", dt.date(2026, 1, 6)) == 65
    assert specs.lot_size("BANKNIFTY", dt.date(2026, 12, 29)) == 30
