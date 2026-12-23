## Context

`TypeProber`/`FunctionProber` (`probe_base.py`) are already genuinely dialect-parametric (`get_pair(source_dialect, target_dialect)`, resolved via `profiles.yml`), but `PROFILE_NAME`/`REPO_ROOT` are hardcoded to this one repo, so even that can't run against another project yet.

## Goals / Non-Goals

**Goals:**
- Make dialect, project, and connector configuration resolved data, never a hardcoded constant.
- Keep dialect resolution open — any dialect both `sqlglot` and the installed dbt adapter support should work, with confidence tiering (owned by `type-function-probing`) reflecting verification depth, not a refusal to run.

**Non-Goals:**
- Standing up live infrastructure for any specific dialect/connector. This change only makes configuration resolvable; it doesn't provision credentials.

## Decisions

**1. Project/profile/connector resolution is runtime configuration, not constants.**
`PROFILE_NAME`/`REPO_ROOT`/`PROFILES_PATH` are replaced by resolution from a global `--project-dir` flag (default: cwd, matching `dbt`'s own CLI convention) plus the project's own `dbt_project.yml`/`profiles.yml`. Trino's connector (Iceberg/Hive/...) is user-supplied config, not assumed, and becomes part of the Prober's cache key in the `type-function-probing` change (today: `dialect + adapter_version`, insufficient for Trino where two profiles under the same adapter version can have different connectors).

## Risks / Trade-offs

- [Risk] "Trino" as a target is underspecified without a connector (Iceberg vs. Hive have different type/function support). → Mitigation: connector is a required, explicit config field; the tool refuses to probe Trino with no connector specified rather than silently assuming one.

## Migration Plan

Small and foundational — lands before `type-function-probing`/`pattern-detection`/`rewrite-strategies`, all of which need to be tested against more than one dialect pair.
