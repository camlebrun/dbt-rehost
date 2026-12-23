## Why

Every abstract type/function mapping the tool uses is resolved by compiling, never hand-typed — a hard-won architectural decision (see the archived `duckdb-contract-type-portability` ADR). But the current `Prober` cache key (`dialect + adapter_version`) can't distinguish two Trino profiles that share a dialect and adapter version but use different connectors (Iceberg vs. Hive), and probe results don't yet distinguish "confirmed by compiling" from "confirmed by real execution."

## What Changes

- The `Prober` cache key extends to `(dialect, adapter_package_version, connector)`, connector optional and only meaningful for Trino.
- `--no-populate-cache` is confirmed unconditional in `compile_probe()` for every dialect, with a regression test.
- Cached probe entries gain a `confidence` field (`run-verified` / `compile-verified`), defaulting to `compile-verified` unless a real-execution check has been recorded.
- `CAST_TYPE_CANDIDATES`-style abstract-type indexing is confirmed to generalize cleanly to six dialects (ClickHouse included), with no pairwise entries introduced anywhere.

## Capabilities

### New Capabilities
- `type-function-probing`: generalizes `TypeProber`/`FunctionProber` to arbitrary dialects and connectors, with an enriched cache key, confidence-tiered results, and unconditional `--no-populate-cache`.

## Impact

- `probe_base.py::Prober` cache schema changes (new `connector`/`confidence` fields) — existing cached `type_map.json`/`function_map.json` entries are re-probed, not migrated in place.
- Depends on `dialect-config` (needs connector to be resolvable configuration first).
