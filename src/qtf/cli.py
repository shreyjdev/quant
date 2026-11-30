"""Command-line entry point: ``qtf <command>``.

Commands (all read-only towards the broker):

- ``qtf login``: daily Kite login; caches the access token outside the repo.
- ``qtf status``: show whether today's session is valid.
- ``qtf snapshot-instruments``: save today's instrument master (NSE, NFO, BSE indices).
- ``qtf fetch``: download/extend candles for a universe into the local store.
- ``qtf clean``: write research-ready candles (pre-listing rows removed) to data/clean.
- ``qtf validate``: run data checks on stored candles (raw or clean).
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import pandas as pd

from qtf.config import REPO_ROOT
from qtf.data.clean import load_listing_dates, trim_pre_listing
from qtf.data.sources import kite as kite_src
from qtf.data.store import CandleStore, InstrumentSnapshots
from qtf.data.universe import load_universe
from qtf.data.validate import special_sessions, validate_candles

REFERENCE_SYMBOL = ("NSE", "NIFTY 50")


def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Minimal .env reader: KEY=VALUE lines; existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def cmd_login(args: argparse.Namespace) -> int:
    from kiteconnect import KiteConnect

    from qtf.data.sources.kite_login import DEFAULT_REDIRECT, capture_request_token

    api_key, api_secret = kite_src.credentials_from_env()
    client = KiteConnect(api_key=api_key)
    redirect = os.environ.get("KITE_REDIRECT_URL", DEFAULT_REDIRECT)
    token = None
    if not args.manual:
        print("Opening Kite login in your browser. Enter your password and 2FA there.")
        print(f"If no browser opens, visit:\n   {client.login_url()}\n")
        token = capture_request_token(client.login_url(), redirect)
        if token is None:
            print("Did not catch the redirect automatically; falling back to paste.")
    if token is None:
        print("Open this URL, log in, then paste the full URL you land on:\n")
        print("   " + client.login_url() + "\n")
        token = kite_src.request_token_from(input("> "))
    data = client.generate_session(token, api_secret=api_secret)
    session = kite_src.KiteSession(
        api_key=api_key,
        access_token=data["access_token"],
        created_at=dt.datetime.now(kite_src.IST),
    )
    kite_src.save_session(session)
    print(f"Logged in. Session valid until {session.expires_at():%Y-%m-%d %H:%M} IST.")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    try:
        s = kite_src.load_session()
    except kite_src.KiteAuthError as e:
        print(e)
        return 1
    print(f"Session valid until {s.expires_at():%Y-%m-%d %H:%M} IST.")
    return 0


def cmd_snapshot(_: argparse.Namespace) -> int:
    kite = kite_src.ReadOnlyKite.from_saved_session()
    rows: list[dict[str, object]] = []
    for exch in ("NSE", "NFO", "BSE"):
        rows.extend(kite.instruments(exch))
    today = dt.datetime.now(kite_src.IST).date()
    p = InstrumentSnapshots().save(rows, today)
    print(f"Saved {len(rows):,} instruments to {p}")
    return 0


def _resolve(
    symbols: list[str], exchange: str, on: dt.date
) -> tuple[list[tuple[str, int]], list[str]]:
    """Map tradingsymbols to instrument tokens using the instrument snapshot as of ``on``."""
    master = InstrumentSnapshots().as_of(on)
    m = master[(master["exchange"] == exchange) & (master["tradingsymbol"].isin(symbols))]
    m = m.drop_duplicates(subset="tradingsymbol")
    missing = sorted(set(symbols) - set(m["tradingsymbol"]))
    pairs = [
        (str(s), int(t)) for s, t in zip(m["tradingsymbol"], m["instrument_token"], strict=True)
    ]
    return pairs, missing


def cmd_fetch(args: argparse.Namespace) -> int:
    kite = kite_src.ReadOnlyKite.from_saved_session()
    store = CandleStore()
    today = dt.datetime.now(kite_src.IST).date()
    end = dt.date.fromisoformat(args.to) if args.to else today
    start = dt.date.fromisoformat(args.from_)
    symbols = load_universe(args.universe)
    found, missing = _resolve(symbols, args.exchange, today)
    for sym in missing:
        print(f"  not in instrument master (renamed or delisted?): {sym}", file=sys.stderr)
    failures = 0
    for i, (sym, token) in enumerate(found, 1):
        last = store.last_date(args.interval, args.exchange, sym, token)
        # Re-fetch the last stored day so a partial (intraday) candle gets replaced.
        a = max(start, last) if last and not args.full else start
        try:
            df = kite_src.fetch_candles(kite, token, a, end, args.interval, oi=args.oi)
        except RuntimeError as e:
            failures += 1
            print(f"  [{i}/{len(found)}] {sym}: FAILED ({e.__cause__})", file=sys.stderr)
            continue
        n = store.upsert(df, args.interval, args.exchange, sym, token)
        print(f"  [{i}/{len(found)}] {sym}: +{len(df)} fetched, {n} stored")
    print(f"Done: {len(found) - failures} ok, {failures} failed, {len(missing)} unresolved.")
    return 1 if failures else 0


def _reference_dates(store: CandleStore, interval: str, today: dt.date) -> pd.DatetimeIndex | None:
    ref_rows, _ = _resolve([REFERENCE_SYMBOL[1]], REFERENCE_SYMBOL[0], today)
    if not ref_rows:
        return None
    ref_sym, ref_token = ref_rows[0]
    ref = CandleStore(store.root.parents[1], "raw").read(interval, "NSE", ref_sym, ref_token)
    return pd.DatetimeIndex(ref["date"]) if not ref.empty else None


def cmd_clean(args: argparse.Namespace) -> int:
    raw, clean = CandleStore(), CandleStore(layer="clean")
    today = dt.datetime.now(kite_src.IST).date()
    listing = load_listing_dates(args.listing_dates) if args.listing_dates else {}
    found, _ = _resolve(load_universe(args.universe), args.exchange, today)
    changed = 0
    for sym, token in found:
        df = raw.read(args.interval, args.exchange, sym, token)
        out, note = trim_pre_listing(df, listing.get(sym))
        clean.write(out, args.interval, args.exchange, sym, token)
        if note:
            changed += 1
            print(f"  {sym}: {note}")
    print(f"Cleaned {len(found)} series into data/clean; {changed} changed.")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    store = CandleStore(layer=args.layer)
    today = dt.datetime.now(kite_src.IST).date()
    ref_dates = _reference_dates(store, args.interval, today)
    if ref_dates is None:
        print("Reference NIFTY 50 candles not stored; missing-session check skipped.")
    found, _ = _resolve(load_universe(args.universe), args.exchange, today)
    series = {sym: store.read(args.interval, args.exchange, sym, tok) for sym, tok in found}
    special = (
        special_sessions(list(series.values()), ref_dates)
        if ref_dates is not None and len(series) >= 10
        else None
    )
    if special is not None and len(special):
        print(f"{len(special)} special sessions (index-only dates) treated as expected.")
    bad = 0
    for sym, df in series.items():
        is_index = args.exchange == "NSE" and sym.startswith(("NIFTY", "INDIA"))
        rep = validate_candles(df, ref_dates, special, expect_volume=not is_index)
        bad += not rep.ok
        print(f"  {sym}: {rep.summary()}")
        if args.verbose:
            for check, items in rep.issues.items():
                print(f"      {check}: {', '.join(items[:10])}{' ...' if len(items) > 10 else ''}")
    print(f"{bad} of {len(found)} series have issues to review.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qtf", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    lg = sub.add_parser("login", help="daily Kite login (opens the browser)")
    lg.add_argument("--manual", action="store_true", help="paste the redirect URL instead")
    lg.set_defaults(func=cmd_login)
    sub.add_parser("status", help="check the saved session").set_defaults(func=cmd_status)
    sub.add_parser("snapshot-instruments", help="save today's instrument master").set_defaults(
        func=cmd_snapshot
    )
    f = sub.add_parser("fetch", help="download candles for a universe")
    f.add_argument("--universe", required=True, help="name under config/universe or a CSV path")
    f.add_argument("--exchange", default="NSE")
    f.add_argument("--interval", default="day", choices=sorted(kite_src.MAX_DAYS_PER_REQUEST))
    f.add_argument("--from", dest="from_", default="2012-01-01")
    f.add_argument("--to", default=None)
    f.add_argument("--oi", action="store_true", help="include open interest (derivatives)")
    f.add_argument("--full", action="store_true", help="re-download the whole range")
    f.set_defaults(func=cmd_fetch)
    v = sub.add_parser("validate", help="check stored candles")
    v.add_argument("--universe", required=True)
    v.add_argument("--exchange", default="NSE")
    v.add_argument("--interval", default="day")
    v.add_argument("--layer", default="raw", choices=["raw", "clean"])
    v.add_argument("-v", "--verbose", action="store_true")
    v.set_defaults(func=cmd_validate)
    c = sub.add_parser("clean", help="write cleaned candles (pre-listing rows removed)")
    c.add_argument("--universe", required=True)
    c.add_argument("--exchange", default="NSE")
    c.add_argument("--interval", default="day")
    c.add_argument("--listing-dates", help="path to NSE EQUITY_L.csv (listing dates)")
    c.set_defaults(func=cmd_clean)
    return p


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except kite_src.KiteAuthError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
