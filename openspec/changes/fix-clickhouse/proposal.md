## Why

A maintainer built `examples/retail` on ClickHouse by hand. Behind the first refusal, there were values that differ without a word:

| SQL | BigQuery | ClickHouse, converted |
|---|---|---|
| `select n + 1 as n, n * 10 as m`, n = 1 | m = 10 | 20: it reads the alias |
| `cast('1967-03-15' as date)` | 1967-03-15 | 1970-01-01 |
| `date_trunc(d, month)`, `format_date`, `last_day` before 1970 | the date | a date in the 22nd century |
| an empty field of a seed | NULL | an empty text |

33 of the 92 cases that read a date were wrong or refused before 1970.

## What Changes

- A column named as an alias of the same SELECT is written with its table. With several tables, it is reported.
- From DuckDB and Snowflake, where it can be the alias too, it is in "Rewritten, but to check". From ClickHouse, it is reported.
- A column of a join keeps its name: ClickHouse called it `items.id` in a view when two tables have an `id`.
- Dates and timestamps are `Date32` and `DateTime64`. Every case that reads a date also runs 60 years before, on every engine.
- The columns of a seed are Nullable.
- Fix, on every target: a sorted name that is also rewritten, `` order by `n` ``, kept its `nulls first` or its new name, not both.
- BigQuery's `partition_by` is removed, as for DuckDB. With `insert_overwrite`, it is reported.
- An outer join on a range is reported: ClickHouse refuses it with `join_use_nulls`.

Nothing is **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: the rewrites above.
- `dialect-knowledge`: the cases run before 1970 too. This capability is still in the open change `dialect-knowledge`.

## Impact

- `dbt_portable/aliases.py` (new), `partitions.py`, `rules.py`, `sql_detector.py`, `sql_rewriter.py`, `dialects/clickhouse.py`.
- `conformance/run.py`, `queries.py`, and what they write.
