## Why

A maintainer built `examples/retail` on Postgres by hand: 9 models fail. One is a defect, and most of the others have an exact
equivalent that nobody had proven. Reading them also showed a wrong value, common and silent: `n / sum(n) over ()`, the share of
a total, is an integer division on Postgres and Trino. It gives 0.

## What Changes

- Fix: a division by a window is converted, as any other division.
- Fix: `date_diff` by year, quarter or month gives an integer on Postgres, so a contract accepts it.
- Fix: `lag` and `lead` give NULL on ClickHouse when there is no row, even for a column that isn't Nullable. They gave 0.
- Fix: BigQuery's `partition_by={...}` is removed by `migrate` for DuckDB, and kept for BigQuery only by `coexist`. dbt-duckdb
  refused the model, and everything after it. In a `.yml` file, it is reported.
- `lag` and `lead` from ClickHouse are in "Rewritten, but to check", and `array_agg` to or from Snowflake and ClickHouse is reported:
  NULLs are left out there.
- Written now: `generate_date_array` in a `from`, by day or week; `timestamp(text)`; `format` with `%d` and `%s`;
  `string_agg(distinct x order by x)`; the last item of a `split`; the first row of an ordered `array_agg` (DuckDB, Postgres,
  Trino).
- Proven, and no longer reported: `ntile`, `percent_rank`, `cume_dist`, `nth_value`, `countif` over a window, `lag` with an offset, and
  more date formats.

Still by hand, on purpose: `STRUCT` and `to_json_string`, arrays inside JSON, `insert_overwrite`. There, the user has to choose.

Known and not fixed here: on ClickHouse, `select n + 1 as n, n * 10 as m` reads the alias, where the others read the column. The
value differs, and the report says nothing. It needs its own change.

Nothing is **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: the functions above.

## Impact

- `dbt_portable/dialects/`, `sql_detector.py`, `sql_rewriter.py`, `evidence.py`.
- `conformance/cases.yml` (27 cases), and what the campaigns write.
