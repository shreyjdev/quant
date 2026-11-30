# ADR 0002: Project P&L comes only from the project's own fills

Date: 2026-12-01. Status: accepted.

## Decision

The QUANT_TRADING ledger computes realised and unrealised P&L from the entry and exit fills
of tagged project orders (plus charges and MTF interest), lot by lot per trade ID.

It never uses Zerodha's holdings `average_price`, which blends the core portfolio's
purchases with project purchases of the same stock.

## Consequences

- Overlap with core holdings is allowed. Reconciliation works on the difference between the
  broker quantity and a frozen snapshot of core quantities.
- Project orders carry a Kite `tag` (prefix `QT`); untagged trades are treated as core.
- MTF positions appear under holdings with a nested `mtf` object; the ledger reconciles
  against `mtf.quantity`, not total quantity.
