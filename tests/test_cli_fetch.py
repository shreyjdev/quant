import datetime as dt

import pytest

from qtf import cli
from qtf.data.sources import kite as k
from qtf.data.store import CandleStore, InstrumentSnapshots
from tests.test_kite_source import FakeKite


def test_fetch_then_validate_end_to_end(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("QTF_DATA_DIR", str(tmp_path))
    today = dt.datetime.now(k.IST).date()
    InstrumentSnapshots().save(
        [
            {"exchange": "NSE", "tradingsymbol": "NIFTY 50", "instrument_token": 256265},
            {"exchange": "NSE", "tradingsymbol": "INFY", "instrument_token": 408065},
        ],
        today,
    )
    universe = tmp_path / "u.csv"
    universe.write_text("symbol\nNIFTY 50\nINFY\nGONECO\n")
    fake = FakeKite()
    monkeypatch.setattr(k.ReadOnlyKite, "from_saved_session", classmethod(lambda c: c(fake, 0)))

    start = (today - dt.timedelta(days=30)).isoformat()
    assert cli.main(["fetch", "--universe", str(universe), "--from", start]) == 0
    out = capsys.readouterr()
    assert "GONECO" in out.err  # unresolved symbol is reported, not silently dropped
    assert not CandleStore().read("day", "NSE", "INFY", 408065).empty

    # Second run is incremental: it starts from the last stored day.
    n_calls = len(fake.calls)
    assert cli.main(["fetch", "--universe", str(universe), "--from", start]) == 0
    assert all(c[0].date() >= today - dt.timedelta(days=5) for c in fake.calls[n_calls:])

    assert cli.main(["validate", "--universe", str(universe)]) == 0
    assert "0 of 2 series have issues" in capsys.readouterr().out


def test_clean_then_validate_clean_layer(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    test_fetch_then_validate_end_to_end(tmp_path, monkeypatch, capsys)
    universe = tmp_path / "u.csv"
    assert cli.main(["clean", "--universe", str(universe)]) == 0
    assert not CandleStore(layer="clean").read("day", "NSE", "INFY", 408065).empty
    assert cli.main(["validate", "--universe", str(universe), "--layer", "clean"]) == 0
