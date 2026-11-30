"""One-step Kite login: open the browser and capture the redirect locally.

Kite redirects the browser to the app's redirect URL with ``request_token`` in the query
string. If that URL points at this machine (``http://127.0.0.1[:port]/...``), a tiny
one-shot HTTP server catches it, so the only manual step is the Zerodha password and 2FA.

Nothing is automated beyond that: the password and 2FA are always typed by the user.
"""

from __future__ import annotations

import http.server
import threading
import webbrowser
from urllib.parse import parse_qs, urlparse

DEFAULT_REDIRECT = "http://127.0.0.1/"

_PAGE = (
    b"<html><body style='font-family:sans-serif;padding:2em'>"
    b"<h3>Kite login received.</h3><p>You can close this tab and return to the terminal.</p>"
    b"</body></html>"
)


def redirect_port(redirect_url: str) -> int:
    u = urlparse(redirect_url)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"redirect URL {redirect_url!r} is not a local http address")
    return u.port or 80


def capture_request_token(
    login_url: str,
    redirect_url: str = DEFAULT_REDIRECT,
    timeout_s: float = 180.0,
    open_browser: bool = True,
) -> str | None:
    """Open the login page and wait for Kite's redirect. Returns None if it never arrives
    (port unavailable, timeout), so the caller can fall back to pasting the URL."""
    result: dict[str, str] = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            token = parse_qs(urlparse(self.path).query).get("request_token")
            if token:
                result["token"] = token[0]
                done.set()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(_PAGE)

        def log_message(self, *args: object) -> None:  # keep tokens out of the terminal
            return

    try:
        server = http.server.HTTPServer(("127.0.0.1", redirect_port(redirect_url)), Handler)
    except (OSError, ValueError):
        return None
    server.timeout = 0.5
    try:
        if open_browser:
            webbrowser.open(login_url)
        waited = 0.0
        while not done.is_set() and waited < timeout_s:
            server.handle_request()
            waited += server.timeout
    finally:
        server.server_close()
    return result.get("token")
