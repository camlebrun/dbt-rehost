## Context

`python conformance/run.py [target]` executes the cases and writes `evidence.json`. What stays
manual is in `BY_HAND`, in `tests/test_conformance.py`.

## Decisions

### The rate
Functions with a step, over all the functions of the target in `evidence.json`. Caveats are not
counted. 95 % is a floor, checked by a test. Adding a hard case can lower the rate: then a rule
is written, unless the floor still holds.

### Order of work
Functions that are manual on the most targets first. The SQL below is a **starting point, never
executed**: the cases decide.

| Function | Targets | To try |
|---|---|---|
| `to_hex(cast(s as bytes))`, `to_base64(...)` | all; Trino has base64 | DuckDB `lower(hex(encode(s)))`, `base64(encode(s))`; Postgres `encode(convert_to(s, 'UTF8'), 'hex')`, and base64 without its line breaks; Trino `lower(to_hex(to_utf8(s)))`; ClickHouse `lower(hex(s))`, `base64Encode(s)`; Snowflake `lower(hex_encode(s))`, `base64_encode(s)` |
| `time_trunc` | all | `date_trunc` on a TIME where it exists; otherwise through a timestamp, cast back to TIME |
| `format_time` | all but Postgres | format a timestamp made of a fixed day and the time |
| `parse_time` | all but DuckDB | parse a timestamp, cast to TIME |
| `time_add`, `time_diff` | ClickHouse, Postgres, Trino | Postgres `t + interval`; Trino `date_add`, `date_diff`. `time_add` wraps at midnight, `time_diff` counts boundaries |
| `safe_cast(... as time)` | all but Trino | BigQuery refuses `2024-01-31`, which DuckDB reads as midnight: test the text first |
| `array_to_string(split(...))` | ClickHouse, Postgres, Snowflake | read both calls together (`_fused`): `replace(p, ',', '|')` when the separators are literals |
| `json_query`, `json_extract` | ClickHouse, Postgres | ClickHouse: `''` back to NULL. Postgres: the spacing of JSON text differs from BigQuery's |
| `json_value_array` | all | only an array of scalars gives a result, anything else NULL |
| `array_agg(... ignore nulls)` | Snowflake | an empty group: NULL, or `[]`? The emulator gives `[null]` |
| `ltrim(s, 'H')`, `repeat` | Snowflake | exist there; see below |
| `repeat` | Trino | builds an array there: `array_join(repeat(s, n), '')`, mind NULL |
| `approx_quantiles` | Trino | `approx_percentile` is approximate: an exact one is `element_at(array_agg(x order by x) filter (...), k)` |

### What is automatic, what stays manual (decided with the user, 2026-12-24)
Everything in the table above is to be automatic, plus `cast(... as bignumeric)` on ClickHouse
(`Decimal(76, 38)`) and Postgres (`numeric`). These stay manual:

| Function | Targets | Why |
|---|---|---|
| `to_json_string(parse_json(j))` | all | the order of the keys changes |
| `cast(... as bignumeric)` | DuckDB, Snowflake, Trino | 38 digits at most |
| `json_query`, `json_extract` | Postgres | the spacing of the JSON text differs |
| `last_value(... ignore nulls)` | Postgres | refused there |
| `cast(t as time)`, `time(t)`, `parse_time`, `safe_cast(... as time)`, `time_add`, `time_trunc` | ClickHouse | they return a TIME |
| `ltrim(s, 'H')`, `repeat`, `parse_datetime`, `safe_cast` to DATETIME and TIMESTAMP | Snowflake | refused by the emulator |

Highest rate if every rule passes: DuckDB and Trino 168 of 170, Postgres 167, ClickHouse and
Snowflake 163. The last two can only miss one more function.

### TIME on ClickHouse
Version 25.8 refuses a TIME column without a setting. 8 of its 15 manual functions are about
TIME. Without changing the setting of a user, a TIME can only be a text or a number of seconds:
another type than BigQuery's. Decided: a TIME that stays inside the expression is automatic, since no
TIME column is created (`format_time(..., cast(t as time))`, `time_diff`). One that comes out stays manual.

### The emulator
When a function exists on Snowflake and only the emulator refuses it, it stays manual, with a
note in `cases.yml` giving the official page. The rate doesn't count it as proven.

## Risks / Trade-offs

- [Rules written only to raise the rate] → each comes with its edge cases, and is executed.
- [Longer SQL, harder to read] → a rule longer than what a person would write is discussed.
- [Trino runs out of memory] → `docker restart dbtp-trino` before a run. Never touch `dp-big-bed-trino`.

## Answered Questions

1. TIME on ClickHouse: automatic inside an expression, manual when it is the result. Never a text.
2. Snowflake: the emulator only. The rate is published as the emulator's.
