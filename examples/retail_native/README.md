# `retail`, written natively

[`examples/retail`](../retail) is written for BigQuery. Here is the same project as someone would write it on another
warehouse, to try a conversion from there. Only Postgres is written so far. The seeds are those of `examples/retail`.

## Try it from Postgres

You need a Postgres that matches the `postgres` output of `profiles.yml`, and `dbt-core<2` with `dbt-postgres`.
`conformance/engines.sh` starts one.

```bash
cp -r examples/retail_native/postgres /tmp/retail_pg
cp examples/retail/seeds/raw/*.csv /tmp/retail_pg/seeds/raw/
cd /tmp/retail_pg
export RETAIL_SCHEMA=native_postgres

dbt seed --target postgres    # first: the models read the seeds as sources
dbt build --target postgres
dbt-portable migrate --dialect-input postgres --target duckdb --dry-run --report report.md
```

`migrate` reads the types of the columns in Postgres, so build first. Remove `--dry-run` for `--yes` to write the files.

## What to expect

Much is left to you: this project uses `::numeric`, `->>`, `to_char`, JSON functions and arrays, which are often never
executed from Postgres. Measured on 2026-12-26 with `v2.0.0`:

| From Postgres to | SQL expressions with nothing to do by hand | Tables built without any edit, of 19 |
|---|---|---|
| DuckDB | 87.7 % | 8 |
| ClickHouse | 91.2 % | 1 |

**Read the report before you trust a table that builds.** A line left to you can be accepted by the target and give
another value: `::numeric` keeps 3 decimals on DuckDB, so amounts differ in `fct_orders` until you write the precision.
