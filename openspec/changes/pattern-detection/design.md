## Context

Prior empirical work on this codebase established several hard-won, non-obvious facts this design builds on directly:
- `sqlglot` does not understand Jinja and will silently corrupt `{{ ... }}`/`{% ... %}` blocks unless they are masked before transpiling.
- `dbt compile` succeeding proves Jinja renders; it does not prove the resulting SQL is semantically correct on the target adapter (the `dbt.type_float()` precision bug was only caught by real execution, `dbt show`).
- A codemod that isn't idempotent is an operational liability; every rewrite rule must no-op safely on already-fixed input.

## Goals / Non-Goals

**Goals:**
- Make every non-portable-SQL finding carry an explicit, honest confidence tier, so "compiles" is never conflated with "verified correct."
- Split detection (finding non-portable patterns) from rewrite strategy (migrate vs. coexist) as orthogonal concerns.

**Non-Goals:**
- Deciding *how* a finding gets fixed — that's `rewrite-strategies`. This change only finds and describes.

## Decisions

**1. sqlglot is the canonical detection engine, used via its shared AST, not pairwise glue code.**
`sqlglot.parse_one(sql, read=source)` works for any of its ~25 supported dialects without pair-specific code. But every SQL string handed to sqlglot must have its Jinja blocks masked with placeholder identifiers first and restored after — confirmed necessary by a real corruption incident in the source project (a `{{ column_name }}` block parsed as a BigQuery STRUCT literal and silently mis-rendered).

Each call or cast is checked on its own, not as part of a whole parsed statement: with Jinja control flow, a model is often not one valid SQL statement until it is rendered. An expression is portable only if the target reads the source text the same way AND every function/type name survives. This favors a false positive over a miss.

The v0 regex rules stay only as rewriters for the pairs they were written for (BigQuery source, some DuckDB-only), until `rewrite-strategies` replaces them.

**2. `Finding` carries an explicit `confidence` tier, separate from `support`/`fixable`.**
`confidence: "run-verified" | "compile-verified" | "sqlglot-unverified"`. This replaces the current single ambiguous `support` string, which conflates "can we auto-fix this" with "how sure are we this is correct."

**3. Detection and rewrite strategy are orthogonal, not fused into one `Rule` object.**
Today a `Rule` does both `find()` and an implicit hybrid/non-hybrid `fix()`. Going forward, `pattern-detection` only finds and describes a non-portable expression (dialect-agnostic); `rewrite-strategies` decides, independently, whether the fix is emitted as `migrate` or `coexist`. The same finding can be rewritten either way without detection code knowing which mode is active.

**4. Detection also flags non-portable incremental materialization configuration.**
`materialized: incremental` + `incremental_strategy: merge|insert_overwrite|microbatch|...` support varies significantly by adapter (already a real pain point in the source project, which needed a custom hook for DuckDB microbatch behavior). This is a distinct finding category from SQL/YAML syntax — a configuration-level portability warning, not an auto-fixable pattern.

## Risks / Trade-offs

- [Risk] Empirical (run-verified) confidence is only achievable for dialects with real infrastructure access, which is uneven across the six targets. → Mitigation: confidence tier is per-(pattern, dialect) and always reported honestly; `analyze` output must never present a `compile-verified`-only pair as equivalent to a `run-verified` one.

## Migration Plan

Depends on `dialect-config` and `type-function-probing` landing first. Largest piece of work in the overall rearchitecture; lands before `rewrite-strategies`, which consumes its `Finding`s.
