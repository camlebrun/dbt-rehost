## Context

The report already has a notice for a value that was executed but depends on the types, "Rewritten, but to check"
(`_to_check`), used from BigQuery for a rounded division. It doesn't count as work by hand.

Measured on 2026-12-26: BigQuery (`NUMERIC`), Postgres 17.12 and Trino 484 agree; DuckDB 2.0.1 differs, and so does the
Snowflake emulator, which runs on DuckDB. Snowflake documents fixed-point division
([arithmetic operators](https://docs.snowflake.com/en/sql-reference/operators-arithmetic)). ClickHouse truncates
([decimal](https://clickhouse.com/docs/reference/data-types/decimal)): another difference. DuckDB documents the floating
division ([numeric functions](https://duckdb.org/docs/2.0/sql/functions/numeric)).

## Goals / Non-Goals

**Goals:** no silent difference for a decimal division or average cut in the same expression.

**Non-Goals:**
- ClickHouse and Snowflake.
- A value cut in another model than the one that divides, or compared with a threshold.
- Rewriting with `decimal_division`: DuckDB 2.0 only, refuses floats, and needs a scale chosen from the types.

## Decisions

- **Say it, don't leave it by hand.** The SQL is what a human would most likely keep, and BigQuery already has this
  treatment. No new step of the arbitration, and no table per pair: each dialect is exact or not.
- **Types only silence.** A `float64` side, or two integers where the source truncates or divides in floating point
  itself, say nothing. An unknown type says it: a notice too many is cheap.

## Risks / Trade-offs

- [More lines to check] → only under four functions, and only towards DuckDB.
- [Not covered: comparisons, values cut downstream] → written in the README.
