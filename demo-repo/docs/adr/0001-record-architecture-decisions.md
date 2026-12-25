# 1. Record architecture decisions

## Status

Accepted

## Context

People and coding agents need to find out why ledgerlite looks the way it does, without
re-deriving it from the code or asking the same questions again.

## Decision

We record architecture decisions as ADRs in `docs/adr/`, numbered and never renumbered.
Every accepted ADR is compiled into the project's Meko datapack, and agents cite ADR IDs in
plans, reviews and commit trailers.

## Consequences

A superseded ADR stays in the folder with its status changed, so the history is readable.
