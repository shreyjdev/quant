import threading
import time
import urllib.request

import pytest

from qtf.data.sources.kite_login import capture_request_token, redirect_port


def test_redirect_port() -> None:
    assert redirect_port("http://127.0.0.1/") == 80
    assert redirect_port("http://localhost:5005/cb") == 5005
    with pytest.raises(ValueError):
        redirect_port("https://example.com/")


def _hit(url: str) -> None:
    for _ in range(50):
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return
        except OSError:
            time.sleep(0.05)


def test_captures_token_from_redirect() -> None:
    url = "http://127.0.0.1:18765/?action=login&status=success&request_token=tok123"
    threading.Thread(target=_hit, args=(url,), daemon=True).start()
    token = capture_request_token("unused", "http://127.0.0.1:18765/", 10, open_browser=False)
    assert token == "tok123"


def test_times_out_without_redirect() -> None:
    assert capture_request_token("unused", "http://127.0.0.1:18766/", 1, open_browser=False) is None


def test_non_local_redirect_falls_back() -> None:
    assert capture_request_token("unused", "https://example.com/", 1, open_browser=False) is None
