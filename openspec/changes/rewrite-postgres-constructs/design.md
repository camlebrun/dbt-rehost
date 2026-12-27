## Context

By hand on 2026-12-27: `::decimal` 9, `a / b` 5, `->>` 3, `to_char` 2, `string_to_array` 2, `json_build_object` 2,
`date_trunc` 2, and single ones. DuckDB is the first target.

## Goals / Non-Goals

**Goals:** every model of the example builds and gives the values of Postgres, or says why on screen.
**Non-Goals:** other sources; a rewrite that compiles but wasn't executed.

## Decisions

- **One construct, one PR**, the most frequent first. The arbitration stays macro, then sqlglot, then hand-written.
- **A mapping is a property of a dialect**, never a table per pair.
- **`numeric` without precision** stays by hand, with the suggested cast (ADR 1). A declared `numeric(p, s)` is written
  as it is. A cast of an integer is measured first: dropping it changes the type of the column.

## Risks / Trade-offs

- [Little is gained on the example, whose numbers are texts] → expected: nothing is assumed.
- [Some functions have no equivalent] → they stay by hand: 100 % is not promised.
