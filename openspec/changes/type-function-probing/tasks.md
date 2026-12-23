## 1. type-function-probing generalization

- [x] 1.1 Extend the `Prober` cache key to `(dialect, adapter_package_version, connector)`, `connector` optional and only meaningful for trino
- [x] 1.2 Confirm `--no-populate-cache` is passed unconditionally in `compile_probe()` for every dialect (already true for the source v0 tool — carry the behavior forward, add a regression test)
- [x] 1.3 Add a `confidence` field (`run-verified` / `compile-verified`) to cached probe entries, defaulting to `compile-verified` unless a real-execution check has been recorded
- [x] 1.4 Confirm `CAST_TYPE_CANDIDATES`-style abstract-type indexing generalizes cleanly to 6 dialects (ClickHouse included) with no pairwise entries introduced
- [x] 1.5 Set the test level of each of {bigquery, snowflake, trino, duckdb, postgres, clickhouse} and the Trino connector to probe against (Iceberg) — see design.md, Resolved Questions
