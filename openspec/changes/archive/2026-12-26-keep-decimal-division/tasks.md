## 1. Measure

- [x] 1.1 Run the same literal expressions on DuckDB, Postgres, Trino, ClickHouse, the Snowflake emulator and BigQuery

## 2. Notice

- [x] 2.1 Add failing tests of the four scenarios
- [x] 2.2 Say it in `dbt_portable/sql_rewriter.py`
- [x] 2.3 Write the known limit in the README

## 3. Prove

- [x] 3.1 The whole suite passes, stored measurements included
- [x] 3.2 Convert `examples/retail_native/postgres` to DuckDB: `int_order_items_priced` is listed to check
- [x] 3.3 Run the `verify` skill. The projects weren't built again: the SQL written for `examples/fuel` and
      `examples/retail_native/postgres` is identical before and after
