# Quant Research: QUANT_TRADING

Personal repository for quantitative finance research, now structured as a systematic
trading system.

Systematic research and trading system for Indian markets (NSE equities, MTF, and
defined-risk index/stock options), run as a separate virtual book inside a personal
Zerodha account. Every live order needs explicit human approval.

Status: **Phase 1 setup.** Data layer in progress; no strategy code yet. Laptop setup: `docs/data-setup.md`. See `docs/adr/` for the decisions behind the layout.

## Layout

| Path | Purpose |
| --- | --- |
| `config/` | All tunable numbers: portfolio limits, dated cost and contract tables |
| `src/qtf/data` | Source adapters, storage, point-in-time instruments and universe, validation |
| `src/qtf/analytics` | Pure computation: option pricing/IV/Greeks, vol estimators, factors, stats |
| `src/qtf/strategies` | Strategy specs and logic; emit *views*, never orders |
| `src/qtf/structuring` | View to candidate trade expressions; NO TRADE always a candidate |
| `src/qtf/scanner` | Options Opportunity Scanner (research candidates only) |
| `src/qtf/backtest` | Event-driven engine, fill and cost models |
| `src/qtf/portfolio`, `risk` | Sizing, exposure aggregation, limits, stress, pre-trade checks |
| `src/qtf/ledger`, `reconcile` | QUANT_TRADING book and broker reconciliation |
| `src/qtf/execution` | Broker adapters; approval required; paper by default |
| `src/qtf/monitoring`, `reporting` | Alerts, tear sheets, recommendation cards |
| `research/` | Notebooks (never imported by `src`) and append-only experiment records |
| `docs/` | ADRs and versioned strategy specifications |
| `data/` | Local data root, git-ignored |

## Setup

```bash
uv venv && . .venv/bin/activate
uv pip install -e ".[dev,research]"
pre-commit install          # gitleaks secret scan + ruff on every commit
pytest && ruff check . && mypy
```

Credentials go in a local `.env` (see `.env.example`), which is git-ignored. Never commit
API keys, secrets, access tokens, passwords, PINs or OTPs.
