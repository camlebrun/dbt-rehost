## Context

`dialects/<target>.py` goes from a BigQuery expression to the target's SQL. `evidence.json` proves
it. Both are ignored when the source isn't BigQuery: `_verdicts` and `_by_hand` return nothing.

## Goals / Non-Goals

**Goals:** no silent wrong value from any source; then a high automatic rate, measured.

**Non-Goals:** 20 tables of pairs. BigQuery as the target needs its own runs: later. Guessing the
type of a column.

## Decisions

### Executed equivalences, not a reader per source
First idea: `readers/<source>.py`, five parsers written by hand towards BigQuery. Replaced by data:
`conformance/equivalents.yml` lists the same thing as each engine writes it, one line per meaning.
`equivalents.py` executes it and keeps what gives the same values in `dbt_portable/equivalents.json`.

    d in clickhouse: toStartOfMonth(d)   trino: date_trunc('month', d)   postgres: ...::date

`chain.py` compares an expression of the model with these shapes. A column of the case stands for any
argument, everything else has to be the same. Both halves were executed on the same rows, so one can
replace the other, and there is no code to write per function.

- A literal may change only if it has the same kind (`2` isn't `2.0`) and appears once on each side.
- When the type of an argument decides, it has to be known. Otherwise the finding is manual.

### Where the expected values come from
From the source engine: a case `clickhouse: toStartOfMonth(d)` is executed on ClickHouse, then the
converted SQL on each target. DuckDB, Postgres, Trino and ClickHouse are local. Snowflake as a
source only has the emulator: tier `emulator-verified`.

### Cases in the source's own words
The SQL this tool writes (`if(isNull(p), NULL, ...)`) isn't what people write. `conformance/natural.yml`
has the usual functions of each source, and the ones they share. Both sets are measured apart: a good
rate on the first must not hide a poor one on the second.

### Types from the catalog
`target/catalog.json` gives the types. Without it the rate is lower, on purpose: 95 % is asked with
types only.

### Snowflake is an emulator
fakesnow gives a TIMESTAMP for `dateadd(day, 1, d)` on a DATE. The real one is documented to keep a
DATE, but nothing here proves it: with an unknown type, it stays manual.

### Safety first, with the evidence that exists
`evidence.json` says, for each dialect, which SQL gives the values of a BigQuery expression. Read the
other way, it says what a source's SQL means: DuckDB runs `upper(s)` as BigQuery does, so the rule
proven for ClickHouse (`upperUTF8(s)`) applies. For each expression of another source:

1. it is the SQL proven for a BigQuery expression: the rule proven on the target is used;
2. it isn't, and either side is known to differ for that function: reported;
3. nothing is known: as today, sqlglot's translation, compiled.

A function that takes a DATE or a TIMESTAMP under the same name (`date_trunc`, `date_add`) is never
in the first case, because the type of the column isn't in the SQL.

### What was wrong at first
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
SQL: it is reported, unless a cast, a literal or the catalog gives the type.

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
- [sqlglot reads two dialects into the same node with another meaning] → the executed cases decide.
- [An equivalence is right on the rows and wrong elsewhere] → the rows have NULLs, a leap day, accents,
  an empty text and negative numbers. A new trap found is a new row or a new case.
- [The size] → one source per pull request, ClickHouse first.

## Answered Questions

1. Every direction counts, ClickHouse first. The five directions **to** BigQuery come last: they need
   BigQuery, so ask before running them.
2. 0 wrong value on the 20 pairs first. Then 95 % per pair, one source at a time. When the type
   decides (`a / b` from Postgres), it stays manual even if the rate goes down.
