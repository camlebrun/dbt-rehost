## Context

Measured on 2026-12-27 on `decimal(18, 2)`: `2.00 / 3` is 0.33 on ClickHouse against 0.3333 elsewhere, `sum(x / 3)` 2.66
against 2.6667, and `avg(x)` 2.67 on Trino against 2.666667.

## Goals / Non-Goals

**Goals:** a lost decimal is never silent for a division on ClickHouse, nor for an average on Trino.
**Non-Goals:** a rewrite with a cast: the number of decimals is a choice, see `rewrite-postgres-constructs`.

## Decisions

- **A notice, not the README only:** the values are off by 1 %, and the examples hold a few dozen divisions at most.
- **Types only silence:** floats and integers say nothing, an unknown type is said.

## Risks / Trade-offs

- [A notice on a division whose result is exact, such as `/ 4`] → a line to read.
