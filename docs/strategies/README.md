# Strategy specifications

One file per strategy version: `<family>-<name>-v<N>.md`. A spec is frozen once any result
is recorded against it; changes create v<N+1> with a "changes vs previous" section.

Each spec contains: thesis and economic rationale, evidence status (hypothesis / backtested /
paper / live), universe, signal definition, entry and exit rules, sizing, instrument choice,
parameters with ranges tested, data dependencies, known weaknesses, and invalidation criteria.
