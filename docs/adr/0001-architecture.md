# ADR 0001: Package architecture and dependency rules

Date: 2026-12-01. Status: accepted (approved by Shrey after the Phase 0 report).

## Decision

One Python package, `qtf`, with a one-way dependency chain:

`data -> analytics -> strategies -> structuring -> portfolio -> risk -> execution`

`ledger` and `reconcile` consume fills from `execution`. Nothing imports upward, and only
`execution` talks to a broker.

## Rules

1. Strategies emit views (direction, magnitude, horizon, confidence), not orders.
2. Backtest, paper and live share code; only the broker adapter and fill model change.
3. All tunable numbers live in `config/`, validated by `qtf.config` at startup.
4. Costs, lot sizes and expiry rules are dated tables looked up by trade date (`qtf.reference`).
5. Every live order requires a per-order approval record. Config cannot disable this.
6. Experiments store config, git SHA, data snapshot hash and seed; strategy versions are
   frozen once results are recorded against them.
7. Storage: Parquet for market data, SQLite for metadata, ledger and experiments.

## Context

The Zerodha MCP provides prices, depth and OI but no IV, Greeks or expired contracts, so
options analytics are computed in `analytics/options` and historical option data comes from
NSE bhavcopy archives.
