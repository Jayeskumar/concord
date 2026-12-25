# 3. Money as integer minor units

## Status

Accepted

## Context

Float amounts (ADR-0002) produced rounding errors in invoice totals. Every currency we
support has a fixed number of minor units, so integers are exact.

## Decision

All amounts are `ledgerlite.money.Money`: an integer number of minor units (paise for INR,
cents for USD) plus an ISO 4217 currency code. Parse input with `Money.parse()`, which uses
`Decimal`; never convert an amount with `float()` and never keep an amount in a float.
Adding or subtracting different currencies raises `CurrencyMismatch`.

Scope: `src/**`

```concord-check
forbid: \bfloat\(
in: src/**/*.py
message: Amounts are Money (integer minor units); never use float() on an amount (ADR-0003).
```

## Consequences

JSON carries amounts as decimal strings (`"12.50"`), never numbers; see
`docs/api-conventions.md`.
