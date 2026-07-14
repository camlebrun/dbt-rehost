## Context

Network-backed adapters (Trino, Snowflake, ...) need `--no-populate-cache` on `dbt compile` to probe without a live connection — this is a general dbt-core behavior, not Trino-specific, and is already how the source v0 tool behaves; this change formalizes and regression-tests it rather than changing it.

## Goals / Non-Goals

**Goals:**
- Support an initial verified core of five dialects — BigQuery, Snowflake, Trino, DuckDB, Postgres — as source *or* target, including non-BigQuery-anchored pairs, without hand-writing pairwise mapping tables.
- Make every probed mapping carry an explicit, honest confidence tier.

**Non-Goals:**
- Full empirical (run-verified) validation of all ordered dialect pairs in this change. Cost is uneven (BigQuery/Snowflake/Trino need live credentials or a cluster; DuckDB/Postgres don't) — this change establishes the mechanism and tiering, not a completed matrix.
- Standing up live infrastructure (a Trino cluster, a Snowflake trial account) this project doesn't already have access to.

## Decisions

**1. Type/function mappings are indexed by abstract type per dialect, never by dialect pair.**
`{"int64": {"bigquery": ..., "snowflake": ..., "trino": ..., ...}}` — N entries, not N². A pairwise table for any tier of this system is a design defect, not a style preference — reject any PR that introduces one.

**2. Probe results carry a `confidence` tier separate from the mapping itself.**
`confidence: "run-verified" | "compile-verified"`. A dialect pair only reachable via `dbt compile` (no live credentials) is permanently `compile-verified` at best, and the tool must say so.

**3. Cache key includes connector.** `(dialect, adapter_package_version, connector)`, `connector` optional and only meaningful for Trino — two profiles under the same adapter version but different connectors must never share a cache entry.

## Risks / Trade-offs

- [Risk] A hardcoded (manual) fallback's correctness can silently drift if `sqlglot` or an adapter package changes behavior on upgrade. → Mitigation: reuse the existing adapter-version cache-invalidation pattern (`probe_base.py::_adapter_version`) to force re-verification on version bumps.
- [Risk] Empirical (run-verified) confidence is only achievable for dialects with real infrastructure access, which is uneven across the five targets. → Mitigation: confidence tier is per-(type/function, source, target) and always reported honestly.

## Open Questions

- Exactly which of {BigQuery, Snowflake, Trino, Postgres, DuckDB} the maintainer has real run-verifiable access to (live credentials/cluster) today — needed before scoping run-verified vs. compile-only-accepted tasks for each dialect. **Do not guess — ask before scoping task 1.5.**
- Which concrete Trino connector(s) to verify against for this change's own probing work.

## Migration Plan

Depends on `dialect-config` landing first (connector needs to be resolvable configuration). Lands before `pattern-detection`/`rewrite-strategies`, which consume its confidence tiers.
