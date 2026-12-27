## Context

`_arrows` only watched `->` and `->>`, outside of a call.

## Goals / Non-Goals

**Goals:** no operator measured to differ is silent, from Postgres.
**Non-Goals:** the other sources, not measured; rewriting them.

## Decisions

- **Each target lists the operators it runs as Postgres does.** A property of a dialect, no table per pair.
- **An expression written again from a case is left alone**: it was executed as a whole.

## Risks / Trade-offs

- [A warning on an operator that would work, towards BigQuery] → measure it there, with an approval.
