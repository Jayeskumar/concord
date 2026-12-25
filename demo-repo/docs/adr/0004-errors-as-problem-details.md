# 4. Errors as RFC 9457 problem details

## Status

Accepted

## Context

Clients were parsing three different error shapes. RFC 9457 gives one machine-readable
shape that every HTTP client library understands.

## Decision

Every error response is an RFC 9457 problem details body (`application/problem+json`),
built with `ledgerlite.errors.problem()` or by raising `ProblemError`. The body has `type`,
`title`, `status` and `detail`. Validation failures use status 422 and list each bad field
under `errors`. Never return an ad-hoc error dict.

Scope: `src/**`

```concord-check
forbid: ["']error["']\s*:
in: src/**/*.py
message: Errors are problem+json via errors.problem() or ProblemError, never an "error" key (ADR-0004).
```

## Consequences

Handlers raise `ProblemError`; `PaymentsAPI.handle()` turns it into a response.
