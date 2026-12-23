## Context

"A dbt macro exists for this function" is not the same as "safe to auto-rewrite" — argument order sometimes differs from BigQuery's, and a silent argument swap breaks data, not compilation. This change formalizes the arbitration procedure that already existed informally in the v0 tool's own rule-by-rule judgment calls.

## Goals / Non-Goals

**Goals:**
- Split detection (owned by `pattern-detection`) from rewrite strategy (migrate vs. coexist) as orthogonal concerns.
- Support non-BigQuery-anchored pairs (e.g. Snowflake→Trino) without hand-writing pairwise mapping tables.

**Non-Goals:**
- Shipping a companion dbt package for custom macros. Deferred (see `rule-registry` change) until a concrete gap is actually found.
- Migrating `dbt_fuel_project` itself onto the new package. That project keeps using the frozen v0 script; migrating it is a separate, future change.

## Decisions

**1. Arbitration order for fixing a non-portable expression is strict and tiered, never "try either":**
   1. dbt cross-database macro — verified by inspecting the actual compiled output to confirm which macro implementation `adapter.dispatch()` resolved (`<adapter>__<macro>` vs. a `default__<macro>` fallback that may compile but render adapter-inappropriate SQL), not by trusting the docs list or a clean exit code alone.
   2. sqlglot transpile — only if no macro exists; verified by compiling and diffing the rendered output on both source and target dialects.
   3. Manual hardcode — last resort only; requires empirical verification via `dbt show`/`dbt run` (real execution) whenever the risk is a runtime value (numeric precision, aggregate semantics), not just syntax.
   A macro whose argument order/arity varies per adapter is reported for manual human application, never auto-rewritten — a silent argument swap breaks data without breaking compilation.

   Step 2's compile check shows that each dialect gets its own version, untouched by Jinja. It does not show that the warehouse accepts it or computes the same value, so such rewrites stay `sqlglot-unverified`.

   A bare `decimal` has a default scale of 0 on Snowflake, Trino and ClickHouse: `float64` is only mapped to it when every dialect of the run keeps a fraction.

**2. Detection and rewrite strategy are orthogonal.** (Shared with `pattern-detection` — see that change's Decision 3.) `rewrite-strategies` decides, independently of detection, whether a finding is emitted as `migrate` or `coexist`.

**3. CLI command surface: `migrate`/`coexist` replace `fix --hybrid/--no-hybrid`.** Explicit, discoverable rewrite-strategy entry points. `verify` formalizes the source project's manual "validation loop" (recompile and diff across all configured dialects, CI-friendly); `diff --out <file>` persists a Markdown diff instead of only a console-rendered one.

## Risks / Trade-offs

- [Risk] This is a **BREAKING** CLI change with one existing real consumer (`dbt_fuel_project`). → Mitigation: the v0 script is preserved as-is in git history, untouched; `dbt_fuel_project` is not migrated by this change and keeps working exactly as it does today until a dedicated follow-up change addresses it.
- [Trade-off] Deferring the custom-macros companion package (see `rule-registry`) means some functions remain reported-but-not-auto-fixed for longer. Accepted — consistent with the existing "surface for a human rather than guess" philosophy.

## Migration Plan

Depends on `pattern-detection` (consumes its `Finding`s, including `confidence` tiers) and `type-function-probing`. Lands before `rule-registry`, which needs a stable detection/strategy interface to expose for extension.
