## Context

Each wrong value has its own cause, but two of them are general.

1. **Silence from BigQuery.** Between the five other dialects, `never_executed()` (`reading.py`) reports a function that no
   case has. `_check_expression` only calls it when the source isn't BigQuery. From BigQuery, SQL that reads the same on the
   target, without evidence, gives no finding: `extract(week from d)`. SQL that sqlglot translates is written as
   `sqlglot-unverified`: `format_date('%U', d)`.
2. **Evidence that says too much.**
   - `greatest(n, m)` is proven "unchanged" on Postgres and ClickHouse, but the only row with a NULL is NULL everywhere.
   - `substr(s, 0, 2)` and `substr(s, 2, 3)` have the same key, `Substring length number`.

## Goals / Non-Goals

**Goals:**
- From BigQuery, no value differs in silence because a function or a shape was never executed.
- The five examples of the proposal are right, or reported.
- An installation uses a `sqlglot` that was measured.

**Non-Goals:**
- Towards BigQuery: nothing is executed there (`real-project-coverage`, 4.x).
- Proving every function of BigQuery: what isn't proven is reported.
- A real Snowflake account.
- The display of `analyze` in a narrow terminal, and the diff that pairs the wrong lines: another change.

## Decisions

### 1. The same rule for BigQuery as for the others

A function without evidence on the target becomes a manual finding: `never executed from bigquery to postgres`. When
sqlglot has a translation, the report proposes it. It is looked up by function per target, in `evidence.json`: no table by
pair.

The arbitration order stays macro, sqlglot, hand-written. What changes is that the first two also need an execution.
A strategy registered by the user is still written: they vouch for it.

Rejected:
- *Fix only the five examples*: the next function nobody tried would be silent again.
- *Write it and list it in "Rewritten, but to check"*: the value can be wrong in a build that passes, and the rate would
  still count it as done.

**What it costs**, counted on `v1.0.0` with a script that reads the calls of the models:

| Project | Calls | Without evidence | Which |
|---|---|---|---|
| `examples/fuel` | 103 | 13 | `min`, `max`, `count` and their windows, one `date_sub` |
| `examples/shop` | 36 | 2 | `count`, one `date_sub` |
| a real project | 42 read | 3 | `count` |

So a few cases for common functions, added first, keep the noise low. Two files of the real project could not be read
by the script: they are not in this count.

### 2. NULL next to a value

Rows are added to `cases.yml` where a column is NULL and the others aren't, so that each column is NULL at least once next
to a value. A test checks it, so that a new column can't forget it. Rows, rather than a case for `greatest`: every function
with two arguments has the same blind spot.

### 3. A shape that changes the result has its own key

`function_key` gives `zero` for a start of 0 in `Substring`, apart from `number`. A computed start is already apart.

### 4. The rewrites

All are step 3, hand-written, `run-verified` once executed (`emulator-verified` on Snowflake). Without that they stay manual.

| Function | Idea |
|---|---|
| `extract(week)` | Weeks start on Sunday, and week 0 is before the first one. From the day of the year and of the week: `floor((doy + 6 - dow) / 7)`, with Sunday = 0 |
| `greatest`, `least` on Postgres and ClickHouse | `CASE WHEN a IS NULL OR b IS NULL THEN NULL ELSE GREATEST(a, b) END`, as on DuckDB |
| `substr(s, 0, n)` | Start at 1, as BigQuery's documentation says |
| `x in unnest([a, b])` | `x in (a, b)` for a list written there. An array column stays manual |
| `format_date('%U', d)` | The same number, on two digits, on Postgres, Trino and ClickHouse |
| `from unnest([a, b]) as x` | `UNNEST(...) AS _x(x)` on Trino and DuckDB (1.x gives a row for `as x`), a subquery on ClickHouse and Snowflake for a list of literals |
| `round(f)` | Through a NUMERIC on Postgres and ClickHouse: a float is rounded to the even number there |
| `first_value`, `last_value` on ClickHouse | `first_value_respect_nulls`, `last_value_respect_nulls` |
| `approx_quantiles` on ClickHouse | `quantileExactWeighted(q)(x, 1)`, which takes BigQuery's rank |
| `array_agg(a order by b)` on ClickHouse | Pairs sorted by a tuple that says where NULL goes |

Reported, not written: `unnest(...) with offset`, `last_value` without a frame to or from Snowflake, a part of a date divided
between Trino and Postgres, and any function where no step was right, even if the target reads the same text.

### 5. `sqlglot~=30.41.0`

The campaigns were run with 30.41.0. The tests of the rules, with other versions:

| Version | Result |
|---|---|
| 28.0.0, 29.0.0 | fails when it starts |
| 30.0.0 | 34 tests fail |
| 30.20.0, 30.30.0 | 8 fail |
| 30.40.0 | 2 fail, 1 of them only because of how it was installed. The other: from DuckDB to ClickHouse, a stored result differs |
| 30.41.0 | 1 fails, for the same reason of installation |

Even the version just before gives another result, so a minimum alone (`>=30.41`) would accept future versions nobody
measured. Raising it means running the campaigns again.

## Risks / Trade-offs

- [More lines are manual, and a direction can go under 95 %] → Add the cases first, measure, then decide with the numbers.
  The floor is never reached by accepting a wrong value.
- [New rows show other wrong values] → That is their purpose. Each one is corrected or left manual.
- [`sqlglot~=30.41.0` conflicts with another tool in the same environment] → pip says so when installing. The README advises an
  environment of its own.
- [BigQuery's documentation and its real values differ] → `run.py --bigquery` decides, before any rule is written.

## Migration Plan

Released as a minor version, with the change of behaviour in the notes: people who run `migrate` again get more manual lines.
Nothing changes in files already converted. For those, the README lists the functions to look at.

## Open Questions

- Should a function that was never executed stop at "manual" in `coexist` too? Proposed: yes, wrong values are forbidden in
  both modes.
