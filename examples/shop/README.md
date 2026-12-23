# shop

A small dbt project written for BigQuery, to try dbt-portable on. It has seeds, staging
views, an incremental model with a contract, a macro and a project rule
(`portability_rules.py`).

The `expected_*` seeds hold the right results, worked out by hand. `dbt build` compares every
value with them, so a rewrite that runs but computes something else fails.

## Try it

Work on a copy, to keep this BigQuery version as the starting point:

```
cp -r examples/shop /tmp/shop && cd /tmp/shop
dbt-portable analyze
dbt-portable coexist --yes          # or: migrate --target duckdb --yes
dbt build --target duckdb --profiles-dir .
```

Before the rewrite, `dbt build --target duckdb` fails. After it, everything passes.

## On BigQuery

This creates tables in your project, in the dataset `dbt_portable_shop`:

```
gcloud auth application-default login
export SHOP_BQ_PROJECT=<your project>
dbt build --target bigquery --profiles-dir .
```

Run it before and after `coexist`: both must pass. Each query is capped at 100 MB.
