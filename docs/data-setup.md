# Data setup on your laptop

Everything here is read-only towards Zerodha. The data layer can only call
`historical_data`, `instruments`, `quote`, `ltp`, `ohlc` and `profile`; any other call
raises `PermissionError`.

## One-time setup

```bash
git clone https://github.com/shreyjdev/quant && cd quant
python3.13 -m venv ~/.venvs/quant && source ~/.venvs/quant/bin/activate
# macOS: keep the venv outside ~/Documents. Files there can get the "hidden" flag, and
# Python 3.13 skips hidden .pth files, so `qtf` fails with "No module named 'qtf'".
pip install -e ".[dev,broker,research]"
cp .env.example .env                        # then edit .env
```

In `.env` fill in `KITE_API_KEY` and `KITE_API_SECRET` from the Kite developer console.
`.env` is git-ignored. Never paste these values into chat, code or commits.

In the developer console, the app's redirect URL can be `http://127.0.0.1/`. After login the
browser lands on a local page that `qtf login` serves while it waits, so nothing needs copying.

## Every trading day (tokens expire around 06:00 IST)

```bash
qtf login                    # opens the Kite login in your browser; do password + 2FA there
                             # (`qtf login --manual` to paste the redirect URL instead)
qtf status                   # confirms the session and its expiry
qtf snapshot-instruments     # today's instrument master (keeps a point-in-time history)
```

The access token is cached at `~/.qtf/kite_session.json`, outside the repo, readable only
by you.

## First download

```bash
qtf fetch --universe indices --from 2005-01-01          # NIFTY 50 (reference calendar), BANK, VIX
qtf fetch --universe nifty200 --from 2012-01-01         # see "Universe" below
qtf validate --universe nifty200 -v
```

`fetch` is incremental: run it again any day and it only pulls new candles (re-fetching the
last stored day so a partial intraday candle is replaced). `--full` re-downloads the range.
Daily candles come in 2,000-day windows and 1-minute candles in 60-day windows; the tool
splits and stitches them and paces requests to about 3 per second.

## Cleaning

Raw candles are never edited. `qtf clean` writes research-ready copies to `data/clean/`:

```bash
qtf clean --universe nifty200 --listing-dates config/universe/EQUITY_L.csv
qtf validate --universe nifty200 --layer clean -v
```

`EQUITY_L.csv` is NSE's equity master (with listing dates), downloadable from
nsearchives.nseindia.com/content/equities/EQUITY_L.csv. Without it, a heuristic drops a sparse
prefix of stray candles before a long gap. Kite has returned such pre-listing candles for
some newer listings (MAZDOCK, SBICARD, 360ONE), likely from a reused instrument token.

Special sessions (Saturday Budget days, Muhurat) where NIFTY 50 has a candle but at least 80%
of listed stocks do not are reported as notes, not missing sessions.

## Universe

Download the current Nifty 200 constituents CSV from niftyindices.com and save it as
`config/universe/nifty200.csv` (the NSE file's `Symbol` column is read as-is).

Limitation: this is today's membership. Using it for 2012 onward is survivorship-biased.
Point-in-time membership (from NSE index change notices) is a separate task before any
backtest result is trusted.

## Known data facts (verified 2026-11-30)

- Index candles have volume 0; `validate` skips the volume check for them.
- Muhurat trading sessions appear on weekends; the NIFTY 50 series is used as the trading
  calendar so they are not flagged.
- Corporate-action handling of Kite equity candles (split/bonus adjustment) is to be
  verified against known events in the next step; `validate` flags moves above 25% for
  review rather than altering them.
