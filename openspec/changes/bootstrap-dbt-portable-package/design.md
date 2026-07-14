## Context

The tool started as `scripts/cross_database_portability.py`, written against exactly one real project (`dbt_fuel_project`, production on BigQuery, dev/test on DuckDB). Its CLI already exposes `--target`/`--dialect-input`/`--hybrid`, which looks dialect-generic, but the `Rule` bodies in `rules.py`/`contract_consistency.py` hardcode the literal strings `'bigquery'`/`'duckdb'` in their output templates, and detection is regex matched against BigQuery's specific lexical quirks (backticks, `CONCAT(...)`, etc.) — it would find nothing on a Snowflake or Postgres source. `TypeProber`/`FunctionProber` (`probe_base.py`) are the one part of the system that is already genuinely dialect-parametric (`get_pair(source_dialect, target_dialect)`, resolved via `profiles.yml`), but `PROFILE_NAME`/`REPO_ROOT` are hardcoded to this one repo, so even that can't run against another project yet.

Prior empirical work on this codebase (captured in `dbt_fuel_project`'s own `docs/cross_database_portability_learnings.md` and its archived OpenSpec changes) already established several hard-won, non-obvious facts this design builds on directly:
- `sqlglot` does not understand Jinja and will silently corrupt `{{ ... }}`/`{% ... %}` blocks unless they are masked before transpiling.
- "A dbt macro exists for this function" is not the same as "safe to auto-rewrite" — argument order sometimes differs from BigQuery's, and a silent argument swap breaks data, not compilation.
- `dbt compile` succeeding proves Jinja renders; it does not prove the resulting SQL is semantically correct on the target adapter (the `dbt.type_float()` precision bug was only caught by real execution, `dbt show`).
- Network-backed adapters (Trino, Snowflake, ...) need `--no-populate-cache` on `dbt compile` to probe without a live connection — this is a general dbt-core behavior, not Trino-specific.
- A codemod that isn't idempotent is an operational liability; every rewrite rule must no-op safely on already-fixed input.

Stakeholder: solo maintainer (data engineer background) building this for reuse across dbt projects, not just `dbt_fuel_project`. Access to live infrastructure for empirical (run-verified) checks is confirmed for a specific subset of the five target dialects, to be enumerated by the maintainer before probing tasks are scoped (see Open Questions).

## Goals / Non-Goals

**Goals:**
- Ship `dbt-portable` as a real `pip install`-able package, usable against any dbt project (not just this repo), with a governed repo (CI-enforced quality gates, not just documented conventions).
- Support an initial verified core of five dialects — BigQuery, Snowflake, Trino, DuckDB, Postgres — as source *or* target, including non-BigQuery-anchored pairs (e.g. Snowflake→Trino), without hand-writing pairwise mapping tables.
- Make every non-portable-SQL finding carry an explicit, honest confidence tier, so "compiles" is never conflated with "verified correct."
- Split detection (finding non-portable patterns) from rewrite strategy (migrate vs. coexist) as orthogonal concerns.
- Make dialect, project, and connector configuration resolved data, never a hardcoded constant.

**Non-Goals:**
- Full empirical (run-verified) validation of all ordered dialect pairs in this change. Cost is uneven (BigQuery/Snowflake/Trino need live credentials or a cluster; DuckDB/Postgres don't) — this change establishes the mechanism and tiering, not a completed matrix.
- Standing up live infrastructure (a Trino cluster, a Snowflake trial account) this project doesn't already have access to.
- Shipping a companion dbt package for custom macros. Deferred until a concrete gap (a function neither a dbt-core macro nor sqlglot can safely cover) is actually found.
- Migrating `dbt_fuel_project` itself onto the new package. That project keeps using the frozen v0 script; migrating it is a separate, future change.
- True GitOps (continuous reconciliation of live infrastructure state). Not applicable — this is a published package, not deployed infrastructure; the equivalent rigor here is CI/CD + branch protection + semver release automation.

## Decisions

**1. Type/function mappings are indexed by abstract type per dialect, never by dialect pair.**
`{"int64": {"bigquery": ..., "snowflake": ..., "trino": ..., ...}}` — N entries, not N². This is already how `CAST_TYPE_CANDIDATES` works for the BQ/DuckDB pair today (and is the accepted answer of the source project's own `adr-type-mapping-strategy.md`); this change generalizes the same pattern to N dialects. A pairwise table for any tier of this system is a design defect, not a style preference — reject any PR that introduces one.
- *Alternative rejected*: hand-curated per-pair mapping file. Same failure mode the original ADR already rejected: unverified guesses that silently drift.

**2. sqlglot is the canonical transpile engine, used via its shared AST, not pairwise glue code.**
`sqlglot.transpile(sql, read=source, write=target)` works for any two of its ~25 supported dialects without pair-specific code — this is what makes Snowflake→Trino "just work" mechanically. But every SQL string handed to sqlglot must have its Jinja (`{{ }}`/`{% %}`) blocks masked with placeholder identifiers first and restored after — confirmed necessary by a real corruption incident in the source project (a `{{ column_name }}` block parsed as a BigQuery STRUCT literal and silently mis-rendered).

**3. Arbitration order for fixing a non-portable expression is strict and tiered, never "try either":**
   1. dbt cross-database macro — verified by inspecting the actual compiled output to confirm which macro implementation `adapter.dispatch()` resolved (`<adapter>__<macro>` vs. a `default__<macro>` fallback that may compile but render adapter-inappropriate SQL), not by trusting the docs list or a clean exit code alone.
   2. sqlglot transpile — only if no macro exists; verified by compiling and diffing the rendered output on both source and target dialects.
   3. Manual hardcode — last resort only; requires empirical verification via `dbt show`/`dbt run` (real execution) whenever the risk is a runtime value (numeric precision, aggregate semantics), not just syntax.
   A macro whose argument order/arity varies per adapter is reported for manual human application, never auto-rewritten — a silent argument swap breaks data without breaking compilation.

**4. `Finding` carries an explicit `confidence` tier, separate from `support`/`fixable`.**
`confidence: "run-verified" | "compile-verified" | "sqlglot-unverified"`. This replaces the current single ambiguous `support` string, which conflates "can we auto-fix this" with "how sure are we this is correct." A dialect pair only reachable via `dbt compile` (no live credentials) is permanently `compile-verified` at best, and the tool must say so, not imply parity with a `run-verified` pair.

**5. Detection and rewrite strategy are orthogonal, not fused into one `Rule` object.**
Today a `Rule` does both `find()` and an implicit hybrid/non-hybrid `fix()`. Going forward, `pattern-detection` only finds and describes a non-portable expression (dialect-agnostic); `rewrite-strategies` decides, independently, whether the fix is emitted as `migrate` (cutover, no conditional) or `coexist` (an N-way ternary/dispatch keeping every configured dialect working). The same finding can be rewritten either way without detection code knowing which mode is active.

**6. Project/profile/connector resolution is runtime configuration, not constants.**
`PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` are replaced by resolution from a global `--project-dir` flag (default: cwd, matching `dbt`'s own CLI convention) plus the project's own `dbt_project.yml`/`profiles.yml`. Trino's connector (Iceberg/Hive/...) is user-supplied config, not assumed, and becomes part of the Prober's cache key (today: `dialect + adapter_version`, insufficient for Trino where two profiles under the same adapter version can have different connectors).

**7. Custom macro distribution, if ever needed, is a separate dbt package — not generated files copied into a user's `macros/`.**
A copy-pasted macro is frozen text disconnected from this tool's probing/cache-invalidation mechanism and silently drifts. The dbt-native distribution channel (`packages.yml` + `dbt deps`, versioned via git tag) is the only acceptable mechanism if this is ever needed — deferred per Non-Goals until a concrete gap justifies it.

**8. Governance is CI-enforced, not documentation-only.**
PR template requires a linked OpenSpec change; CI runs `openspec validate`, `commitlint` (conventional commits, required for the semver automation), lint/type-check, `bandit`, secret scanning, `pip-audit`, and tests; branch protection on `main` (required reviews + required status checks) is turned on as soon as the CI checks it references exist — not before, since a protection rule requiring a nonexistent check blocks all merges.

**9. Release convention: semver git tags (`vX.Y.Z`, pre-releases `-rc.N`/`-beta.N`) trigger the publish workflow.** A tag push on `main` builds and publishes to PyPI and generates the changelog from conventional commits — no manual version bump or manual PyPI upload.

**10. CLI command surface is expanded and given a stable global option.**
`--project-dir` becomes a global option on every subcommand. New commands: `init` (scaffold config), `doctor` (environment/profile sanity check), `migrate`/`coexist` (explicit rewrite-strategy entry points, replacing the undiscoverable `fix --hybrid/--no-hybrid`), `verify` (CI-friendly recompile-and-diff across all configured dialects, formalizing the source project's manual "validation loop"), `probe` (unifies `probe-types`/`probe-functions`), `dialects list`, `rules list`, and `diff --out <file>` (persists a Markdown source-vs-fixed diff, instead of only a console-rendered diff).

**11. `pattern-detection` also flags non-portable incremental materialization configuration.**
`materialized: incremental` + `incremental_strategy: merge|insert_overwrite|microbatch|...` support varies significantly by adapter (already a real pain point in the source project, which needed a custom hook for DuckDB microbatch behavior). This is a distinct finding category from SQL/YAML syntax — a configuration-level portability warning, not an auto-fixable pattern.

## Risks / Trade-offs

- [Risk] A hardcoded (manual) fallback's correctness can silently drift if `sqlglot` or an adapter package changes behavior on upgrade. → Mitigation: reuse the existing adapter-version cache-invalidation pattern (`probe_base.py::_adapter_version`) to force re-verification of hardcoded fallbacks on version bumps, not just probed mappings.
- [Risk] "Trino" as a target is underspecified without a connector (Iceberg vs. Hive have different type/function support). → Mitigation: connector is a required, explicit config field feeding the cache key; the tool refuses to probe Trino with no connector specified rather than silently assuming one.
- [Risk] Empirical (run-verified) confidence is only achievable for dialects with real infrastructure access, which is uneven across the five targets. → Mitigation: confidence tier is per-(type/function, source, target) and always reported honestly; `analyze`/`fix` output must never present a `compile-verified`-only pair as equivalent to a `run-verified` one.
- [Risk] This is a **BREAKING** CLI change with one existing real consumer (`dbt_fuel_project`). → Mitigation: the v0 script is preserved as-is in this repo's first commit (git history), untouched; `dbt_fuel_project` is not migrated by this change and keeps working exactly as it does today until a dedicated follow-up change addresses it.
- [Trade-off] Deferring the custom-macros companion package means some functions remain `SUPPORT_MANUAL` (reported, not auto-fixed) for longer. Accepted — consistent with the existing "surface for a human rather than guess" philosophy; revisit only when a real gap is found.

## Migration Plan

1. **`cli-packaging` walking skeleton** — minimal `pyproject.toml` + console-script entry point, enough for `pip install -e .` to work end-to-end. Done first and deliberately small, ahead of the deeper rearchitecture, to de-risk packaging mechanics early.
2. **`dialect-config`** — replace hardcoded project/profile/connector constants with resolved configuration; small, unblocks everything else being tested against more than one dialect pair.
3. **`type-function-probing` generalization** — already ~80% dialect-parametric; extend the cache key and confirm `--no-populate-cache` is unconditional.
4. **`pattern-detection` rewrite** — sqlglot-AST detection + Jinja masking + incremental-strategy warnings. The largest piece of work.
5. **`rewrite-strategies`** — split `migrate`/`coexist` out as explicit modes consuming (4)'s findings.
6. **`rule-registry`** — public extension API, once the detection/strategy split has stabilized enough to have a real interface to expose.
7. **Remaining `cli-packaging` governance scaffolding** (full CI matrix, branch protection, release automation) layered in progressively alongside 2–5, not blocking them.

Rollback: every capability lands as its own reviewed PR against a protected `main`; no single big-bang cutover. The v0 baseline commit remains in git history as a reference implementation if any step needs to be re-derived.

## Open Questions

- Exactly which of {BigQuery, Snowflake, Trino, Postgres, DuckDB} the maintainer has real run-verifiable access to (live credentials/cluster) today — needed before `type-function-probing`/`pattern-detection` tasks can be scoped as run-verified vs. compile-only-accepted for each dialect.
- Which concrete Trino connector(s) to verify against for this change's own probing work — "depends on the user" is correct as a general architecture stance, but at least one concrete connector must be chosen to do any real verification now.
- Whether migrating `dbt_fuel_project` onto the new package becomes an immediate follow-up change or stays indefinitely deferred.
