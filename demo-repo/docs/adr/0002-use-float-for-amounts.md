# 2. Use float for amounts

## Status

Superseded by [ADR-0003](0003-money-as-integer-minor-units.md)

## Context

The first prototype needed amounts quickly.

## Decision

Amounts are Python floats, rounded to two decimals for display.

## Consequences

Invoice totals drifted by a paisa at a time (0.1 + 0.2 is not 0.3). Replaced by ADR-0003.
