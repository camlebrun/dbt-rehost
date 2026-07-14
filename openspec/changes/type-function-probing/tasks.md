## 1. type-function-probing generalization

- [ ] 1.1 Extend the `Prober` cache key to `(dialect, adapter_package_version, connector)`, `connector` optional and only meaningful for trino
- [ ] 1.2 Confirm `--no-populate-cache` is passed unconditionally in `compile_probe()` for every dialect (already true for the source v0 tool — carry the behavior forward, add a regression test)
- [ ] 1.3 Add a `confidence` field (`run-verified` / `compile-verified`) to cached probe entries, defaulting to `compile-verified` unless a real-execution check has been recorded
- [ ] 1.4 Confirm `CAST_TYPE_CANDIDATES`-style abstract-type indexing generalizes cleanly to 5 dialects with no pairwise entries introduced
- [ ] 1.5 **[blocked on maintainer input, see design.md Open Questions]** Enumerate which of {bigquery, snowflake, trino, duckdb, postgres} have real run-verifiable access today, and which Trino connector to probe against; scope run-verified vs. compile-only-accepted tasks accordingly
