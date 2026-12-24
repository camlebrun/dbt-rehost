## Context

What the tool knows about dialects is spread over `native.py`, `hardcoded.py`, `_UNRELIABLE_NODES`
and sqlglot. Only DuckDB is executed in the tests. The probe says what compiles, not what value
comes back.

## Goals / Non-Goals

**Goals:**
- Rewrite everything that can be proven, for the six dialects of the verified core.
- Find the rewrites that are automatic today and return another value.
- Make a new function or dialect a matter of data and cases, not of new logic.

**Non-Goals:**
- An option to write unproven SQL.
- 100 %. A UDF, `net.host`, `farm_fingerprint` or a geography function may have no equivalent.
- Sources other than BigQuery in this change. The format allows them.
- Running the engines in CI. That changes the workflows, so it is a separate decision.

## Decisions

### Facts by dialect, never by pair
Each dialect describes its own functions under an abstract name:

| Abstract function | Behaviour | BigQuery | Snowflake |
|---|---|---|---|
| `regex_contains` | match | anywhere | `REGEXP_LIKE`: whole string; `REGEXP_INSTR`: anywhere |
| `string_agg` | only NULLs | NULL | empty string |
| `timestamp_diff` | counts | whole units | boundaries crossed |
| `date_trunc_week` | first day | Sunday | account setting |

The target's entry gives the SQL that has the abstract behaviour. A table of (source, target)
pairs was rejected: six dialects would need 30 of them. These rows are starting points from the
documentation, to be confirmed by the cases.

### Cases are the proof
A case is an input and the value BigQuery returns. Each function has at least the ordinary case,
NULL, and the edges where warehouses are known to differ. The result's type is compared too. The
same cases run on every target.

### Where the evidence comes from

| Dialect | How the cases run | Tier reached |
|---|---|---|
| DuckDB | in the tests | `run-verified` |
| Postgres, ClickHouse | local Docker container | `run-verified` |
| Trino | local Docker container, connector to be chosen | `run-verified` |
| BigQuery (expected values) | documentation, then a real project if approved | `run-verified` if executed |
| Snowflake | a real account; no official local engine | `run-verified` if executed, else unproven |

A Snowflake emulator shows what the emulator does: it gives its own tier, `emulator-verified`.

A run stores the engine's version, the date and each result in a versioned file. Evidence is
stale once the case or the SQL changes.

### Arbitration order is unchanged
dbt macro, then sqlglot, then hand-written, then registered. The cases are a gate on each of the
first three, not a new step. A step whose cases fail is skipped, and the next one is tried.
Functions without cases keep today's behaviour and tier, and are listed as not covered.

## Risks / Trade-offs

- [The rate falls when a current rewrite fails its cases] → Intended. The report names the difference.
- [Cases miss a difference] → Each difference found later becomes a case first, then a fix.
- [Session or account settings change results: time zone, week start] → SQL must not depend on
  them; cases run under two settings where the engine allows it.
- [Docker images are heavy] → One engine at a time, development only.
- [Cost] → 0 €/month for the local engines. BigQuery cases read no table. Snowflake needs an
  account; its price is to be checked before use.

## Migration Plan

One dialect per pull request, DuckDB first as the reference. Each can be reverted alone.

## Answers to the open questions

1. Snowflake: no account. The cases run on fakesnow, as `emulator-verified`. A real account can
   replace it later without changing the format.
2. Trino: Iceberg.
3. BigQuery: yes, the expected values come from a real project. The cases read no table.
