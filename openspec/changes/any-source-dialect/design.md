## Context

`dialects/<target>.py` goes from a BigQuery expression to the target's SQL. `evidence.json` proves
it. Both are ignored when the source isn't BigQuery: `_verdicts` and `_by_hand` return nothing.

## Goals / Non-Goals

**Goals:** no silent wrong value from any source; then a high automatic rate, measured.

**Non-Goals:** 20 tables of pairs. BigQuery as the target needs its own runs: later. Guessing the
type of a column.

## Decisions

### A reader per source, not a table per pair
`readers/<source>.py` turns the source's SQL into the BigQuery expression that means the same:

    ClickHouse  toStartOfMonth(d)      -> date_trunc(d, month)   -> rules of the target, proven
    Trino       date_diff('hour', u, t) -> timestamp_diff(t, u, hour)

Five readers instead of 20 pairs. A reader is proven when the source's SQL and the BigQuery
expression give the same values on the same rows. The chain is then executed too: two proven
halves can still be joined wrongly.

A reader returns None when the meaning depends on something unseen. Then the finding is manual.

### Where the expected values come from
From the source engine: a case `clickhouse: toStartOfMonth(d)` is executed on ClickHouse, then the
converted SQL on each target. DuckDB, Postgres, Trino and ClickHouse are local. Snowflake as a
source only has the emulator: tier `emulator-verified`.

### Cases in the source's own words
`conformance/pairs.py` starts from SQL this tool wrote (`if(isNull(p), NULL, ...)`). Nobody writes that:
its rates for ClickHouse are pessimistic, and it misses the usual functions (`toStartOfMonth`,
`formatDateTime`, `uniqExact`, `argMax`, `countIf`). Each source gets `cases_<source>.yml`: at least
60 functions as its documentation writes them.

### Safety first, with the evidence that exists
`evidence.json` says, for each dialect, which SQL gives the values of a BigQuery expression. Read the
other way, it says what a source's SQL means: DuckDB runs `upper(s)` as BigQuery does, so the rule
proven for ClickHouse (`upperUTF8(s)`) applies. For each expression of another source:

1. it is the SQL proven for a BigQuery expression: the rule proven on the target is used;
2. it isn't, and either side is known to differ for that function: reported;
3. nothing is known: as today, sqlglot's translation, compiled.

A function that takes a DATE or a TIMESTAMP under the same name (`date_trunc`, `date_add`) is never
in the first case, because the type of the column isn't in the SQL.

### Safety before the reader
A name can be the same and the value not. Seen in the 255:

| Case | From -> to | Status today |
|---|---|---|
| `a / b` on integers | DuckDB, Snowflake, ClickHouse -> Postgres, Trino, and the reverse | silent |
| `a = b`, `in`, `between`, `like`, `is null` as a column | any -> ClickHouse | silent |
| `lower`, `upper`, `left`, `substr`, `reverse`, `lpad` (bytes) | any -> ClickHouse | silent |
| `date_diff('hour', ...)`: whole units on Trino, boundaries elsewhere | Trino -> others | silent |
| `date_trunc('month', d)` on a DATE: becomes a TIMESTAMP | Snowflake, Trino -> DuckDB, Postgres | silent |
| `date_add('day', 1, d)`: becomes a TIMESTAMP | Trino -> DuckDB and others | written |
| `substr(s, -2)` | others -> Postgres | silent |
| `ltrim(s, 'H')` | others -> Snowflake | silent, maybe the emulator |

The fact "ClickHouse counts bytes" is about the target, whatever the source: `portable: false` in
the evidence is used from every source as soon as sqlglot reads the same node.

### Division from Postgres or Trino
There, `a / b` drops the decimals of integers and keeps those of a float. The types aren't in the
SQL: it is reported with both versions, unless a cast or a literal gives the type.

### What the documentation says, and what the engines do
Checked on 2026-12-24 by executing them (Trino 484, DuckDB 2.0.1, PostgreSQL 17.12, ClickHouse 25.8).

| Fact | Documentation |
|---|---|
| `7 / 2` is 3 on Postgres and Trino, 3.5 elsewhere | [Postgres](https://www.postgresql.org/docs/18/functions-math.html), [Trino](https://trino.io/docs/current/appendix/from-hive.html) |
| ClickHouse: `lower`, `substring` work on bytes, `lowerUTF8`, `substringUTF8` on characters | [ClickHouse](https://clickhouse.com/docs/sql-reference/functions/string-functions) |
| `date_diff('hour', 01:59, 02:01)` is 0 on Trino, 1 elsewhere | [Trino](https://trino.io/docs/current/functions/datetime.html) doesn't say it: executed only |
| ClickHouse: a comparison is a UInt8, not a Bool | executed only |
| `date_trunc` on a DATE stays a DATE on Trino, becomes a TIMESTAMP on DuckDB and Postgres | executed only |

Experience reports name the same traps, and the order of NULLs too:
[Snowflake to Trino with dbt](https://www.dataminded.com/resources/7-lessons-learned-migrating-dbt-code-from-snowflake-to-trino).

## Risks / Trade-offs

- [Many findings become manual at first] → intended: they were wrong or unknown.
- [sqlglot reads two dialects into the same node with another meaning] → the reader decides, and
  the cases check it.
- [The size] → one source per pull request, ClickHouse first.

## Answered Questions

1. Every direction counts, ClickHouse first. The five directions **to** BigQuery come last: they need
   BigQuery, so ask before running them.
2. 0 wrong value on the 20 pairs first. Then 95 % per pair, one source at a time. When the type
   decides (`a / b` from Postgres), it stays manual even if the rate goes down.
